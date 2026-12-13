"""Deterministic polish checks computed straight from the scene graph: no VLM, no rendering.

Each check encodes a published motion-quality rule (rubric source in its docstring). Findings are advisory and the
whole module fails soft: odd scene data skips a check, it never raises. Only invalid arguments raise ValueError.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

import cv2
import numpy as np
from pydantic import BaseModel

from ..ir.colour import hex_to_rgb8, rgb8_to_hex
from ..ir.gradient import gradient_at
from ..ir.schema import Background, Ease, Element, Keyframe, Scene, Track
from ..ir.tracks import PRESET_EASES, element_bbox, eval_props, eval_track
from ..log import get
from ..verify.matrix import extract_motions

log = get(__name__)

Severity = Literal["critical", "high", "medium", "info"]
_SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "info": 3}
MAX_FINDINGS = 50

_EASE_NAMES = {tuple(v): k for k, v in PRESET_EASES.items()}
_EPS = 1e-6
_OP_EPS = 1e-4
_SPATIAL = ("x", "y", "sx", "sy")

# Thresholds; the rubric behind each lives in the check's docstring.
_LINEAR_MIN_S = 0.1         # a linear spatial move longer than this reads robotic
_STAGGER_WAVE_S = 0.5       # a reveal wave longer than 500ms feels slow
_WAVE_GAP_S = 1.0           # a full second between entrances starts a new wave
_FAST_S = 0.07             # under ~2 frames at 30fps a UI move reads as a jump
_SLOW_S = 1.0             # over a second a UI move reads as sluggish
_FAST_PX, _FAST_SCALE = 2.0, 0.02   # a change below these is noise, not motion
_TEXT_CPS = 17.0           # subtitle reading speed, characters per second
_TEXT_MIN_S = 0.83         # even a two-word title needs a minimum hold
_SAMPLE = 5                # simultaneous_movers samples every 5th frame
_MOVER_FRACTION = 1 / 3
_OVERLAP_FRACTION = 0.10
_LARGE_TEXT_PX = 24.0
_CONTRAST_LARGE, _CONTRAST_SMALL = 3.0, 4.5   # WCAG 1.4.3


class Finding(BaseModel):
    code: str
    severity: Literal["critical", "high", "medium", "info"]
    element: Optional[str] = None
    detail: str = ""
    value: Optional[float] = None


def finding_identity(finding: Finding) -> tuple[str, ...]:
    """Stable identity of a finding for multiset comparison (review #18): the code plus the
    element for ordinary findings, and the code plus the SORTED element pair for rest_overlap
    (whose detail names both elements as "<a> overlaps <b> by ...") and duplicate_copy
    ("<a> duplicates <b> for ..."). Two findings with the same code but different elements/pairs
    have different identities, so counting by code alone can no longer swap one defect for
    another within a cap."""
    if finding.code == "rest_overlap":
        left, sep, right = (finding.detail or "").partition(" overlaps ")
        if sep:
            pair = sorted((left.strip(), right.split(" by ", 1)[0].strip()))
            return ("rest_overlap", pair[0], pair[1])
    if finding.code == "duplicate_copy":
        left, sep, right = (finding.detail or "").partition(" duplicates ")
        if sep:
            pair = sorted((left.strip(), right.split(" for ", 1)[0].strip()))
            return ("duplicate_copy", pair[0], pair[1])
    return (finding.code, finding.element or "")


# --------------------------------------------------------------------------- helpers

def _sec(frames: float, fps: float) -> float:
    return frames / fps if fps > 0 else 0.0


def _segments(track: Track) -> list[tuple[Keyframe, Keyframe]]:
    return list(zip(track.keys, track.keys[1:]))


def _ease_name(ease: Ease | None) -> str:
    if ease is None:
        return "linear"
    return _EASE_NAMES.get(tuple(ease), "custom")


def _entrance(el: Element) -> tuple[Keyframe, Keyframe] | None:
    """The first opacity rise that starts at (near) zero: the element's entrance segment."""
    track = el.tracks.get("opacity")
    if track is None:
        return None
    for a, b in _segments(track):
        if b.v - a.v > _OP_EPS and a.v <= _OP_EPS:
            return a, b
    return None


def _exit_span(el: Element) -> tuple[Keyframe, Keyframe] | None:
    """The first opacity fall after the entrance: its first key and the key where opacity reaches ~0."""
    track = el.tracks.get("opacity")
    if track is None:
        return None
    entrance = _entrance(el)
    floor = entrance[1].t if entrance else -10 ** 9
    keys = [k for k in track.keys if k.t >= floor]
    for i, (a, b) in enumerate(zip(keys, keys[1:])):
        if a.v - b.v > _OP_EPS and a.v > 0.5:
            end = next((k for k in keys[i + 1:] if k.v <= _OP_EPS), b)
            return a, end
    return None


def _exiting(el: Element, f: int) -> bool:
    if f >= el.visible[1]:
        return True
    track = el.tracks.get("opacity")
    if track is None:
        return False
    return eval_track(track, f + 1) < eval_track(track, f) - _OP_EPS


def _rest_frame(el: Element) -> int:
    """Two frames after the entrance ramp completes, clamped to the visible range: a frame where the element sits."""
    entrance = _entrance(el)
    t = (entrance[1].t if entrance else el.visible[0]) + 2
    return int(min(max(t, el.visible[0]), el.visible[1]))


def _area(box: tuple[float, float, float, float]) -> float:
    x0, y0, x1, y1 = box
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _overlap_area(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _luminance(colour: str) -> float | None:
    """WCAG relative luminance of an sRGB hex colour; None when the colour is not a hex string."""
    try:
        r, g, b = hex_to_rgb8(colour)
    except (ValueError, IndexError):
        return None

    def lin(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast(a: str, b: str) -> float | None:
    la, lb = _luminance(a), _luminance(b)
    if la is None or lb is None:
        return None
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


_ASPECT_RATIO_MAX = 1.15
_CLIP_TOL_PX = 2.0
_DUP_MIN_LEN = 4
_DUP_OVERLAP_FRAMES = 3
_FONT_SOUP_MAX = 3
_GENERIC_FAMILIES = frozenset({"", "sans-serif", "serif", "monospace", "cursive", "fantasy", "system-ui"})


def _sample_image_bg(scene_dir: Path | None, bg_value: str | None,
                     box: tuple[float, float, float, float],
                     cache: dict[Path, np.ndarray | None] | None = None) -> str | None:
    """Sample median RGB behind `box` from an image background; None when file is unavailable."""
    if scene_dir is None or not bg_value:
        return None
    raw = Path(bg_value)
    path = raw if raw.is_absolute() else (Path(scene_dir) / raw)
    if cache is not None and path in cache:
        rgb_img = cache[path]
    else:
        rgb_img = None
        try:
            if path.is_file():
                bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
                if bgr is not None and bgr.size > 0:
                    rgb_img = bgr[:, :, ::-1]
        except Exception:
            rgb_img = None
        if cache is not None:
            cache[path] = rgb_img
    if rgb_img is None or rgb_img.size == 0:
        return None
    h, w = rgb_img.shape[:2]
    x0 = max(0, min(w - 1, int(round(box[0]))))
    y0 = max(0, min(h - 1, int(round(box[1]))))
    x1 = max(x0 + 1, min(w, int(round(box[2]))))
    y1 = max(y0 + 1, min(h, int(round(box[3]))))
    patch = rgb_img[y0:y1, x0:x1]
    if patch.size == 0:
        return None
    med = np.median(patch.reshape(-1, 3), axis=0)
    return rgb8_to_hex([int(round(float(v))) for v in med])


def _background_colour(bg: Background, f: int, centre_y: float, height: int) -> str | None:
    """The background colour behind a point at frame f: a colour directly, a gradient's nearest stop (mean for
    radial). Image and video backgrounds are unknown -> None."""
    if bg.kind == "color":
        return bg.value
    if bg.kind != "gradient":
        return None
    gradient = gradient_at(bg, f)
    if gradient is None or not gradient.stops:
        return None
    if gradient.kind == "radial":   # no single position along the stops: the mean colour is the honest guess
        cols = [hex_to_rgb8(s.color) for s in gradient.stops]
        mean = [int(round(sum(c[i] for c in cols) / len(cols))) for i in range(3)]
        return rgb8_to_hex(mean)
    u = min(max(centre_y / height, 0.0), 1.0) if height > 0 else 0.0
    return min(gradient.stops, key=lambda s: abs(s.offset - u)).color


def _font_size(el: Element) -> float:
    return float(el.canonical.font.size_px) if el.canonical.font else 32.0


# --------------------------------------------------------------------------- checks

def _check_linear_spatial(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """Linear spatial moves are robotic (LottieFiles motion-design quality checklist; Carbon motion guidelines).

    Threshold: a segment (a, b) with a change > 1e-6 over more than 0.1s whose ease is None. Rotation, skew,
    opacity and reveal are exempt: a linear opacity fade is acceptable, a linear position move is not.
    """
    out: list[Finding] = []
    for el in scene.elements:
        for prop in _SPATIAL:
            track = el.tracks.get(prop)
            if track is None:
                continue
            for a, b in _segments(track):
                dur = _sec(b.t - a.t, scene.fps)
                if abs(b.v - a.v) > _EPS and a.ease is None and dur > _LINEAR_MIN_S:
                    out.append(Finding(code="linear_spatial", severity="critical", element=el.id,
                                       detail=f"{prop} moves {b.v - a.v:g} linearly over {dur:.2f}s", value=dur))
    return out


def _check_easing_class(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """Entrances decelerate (out_*), exits accelerate (in_*) (Carbon/Material motion guidance; nakkash).

    Threshold: an entrance whose ease is an in_* preset or linear, or an exit whose ease is an out_* preset.
    One finding per element, the entrance checked before the exit. Custom eases are not judged.
    """
    out: list[Finding] = []
    for el in scene.elements:
        detail = ""
        entrance = _entrance(el)
        if entrance is not None:
            name = _ease_name(entrance[0].ease)
            if name == "linear" or name.startswith("in_"):
                detail = f"entrance 0->1 uses {name}"
        if not detail:
            exit_span = _exit_span(el)
            if exit_span is not None:
                name = _ease_name(exit_span[0].ease)
                if name.startswith("out_"):
                    detail = f"exit 1->0 uses {name}"
        if detail:
            out.append(Finding(code="easing_class", severity="high", element=el.id, detail=detail))
    return out


def _check_exit_longer(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """Exits should be shorter than entrances (LottieFiles motion-design quality checklist).

    Threshold: with both an entrance and an exit, the exit duration exceeds the entrance duration.
    """
    out: list[Finding] = []
    for el in scene.elements:
        entrance, exit_span = _entrance(el), _exit_span(el)
        if entrance is None or exit_span is None:
            continue
        e_dur = _sec(entrance[1].t - entrance[0].t, scene.fps)
        x_dur = _sec(exit_span[1].t - exit_span[0].t, scene.fps)
        if x_dur > e_dur + _EPS:
            out.append(Finding(code="exit_longer", severity="high", element=el.id,
                               detail=f"exit {x_dur:.2f}s is longer than entrance {e_dur:.2f}s", value=x_dur))
    return out


def _check_stagger_total(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """A reveal wave should land within 500ms (LottieFiles motion-design quality checklist: stagger discipline).

    Threshold: a wave of two or more distinct entrance starts (visible[0]) whose span exceeds 0.5s. A gap of
    1.0s or more between starts begins a new wave. (The spec's example treats 0.6s gaps as one wave; the
    clustering hint's 0.5s gap rule contradicts it, so waves are split at a full second.)
    """
    starts = sorted({el.visible[0] for el in scene.elements})
    if len(starts) < 2:
        return []
    waves: list[list[int]] = [[starts[0]]]
    for start in starts[1:]:
        if _sec(start - waves[-1][-1], scene.fps) < _WAVE_GAP_S:
            waves[-1].append(start)
        else:
            waves.append([start])
    span = max((_sec(w[-1] - w[0], scene.fps) for w in waves if len(w) >= 2), default=0.0)
    if span > _STAGGER_WAVE_S:
        return [Finding(code="stagger_total", severity="high",
                        detail=f"entrance wave spans {span:.2f}s (> {_STAGGER_WAVE_S:g}s)", value=span)]
    return []


def _check_duration_band(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """UI-scale moves live between ~70ms and 1s (NN/g, Carbon, Material; nakkash duration bands).

    Threshold: a translation/scale segment changing more than 2px or 0.02 scale whose duration is under 0.07s
    ("too fast") or over 1.0s ("too slow"). A slow move travelling more than 2/3 of the frame width is exempt:
    full-frame moves may legitimately need more time.
    """
    out: list[Finding] = []
    for el in scene.elements:
        for prop in _SPATIAL:
            track = el.tracks.get(prop)
            if track is None:
                continue
            for a, b in _segments(track):
                change = abs(b.v - a.v)
                if change <= (_FAST_PX if prop in ("x", "y") else _FAST_SCALE):
                    continue
                dur = _sec(b.t - a.t, scene.fps)
                if dur <= 0:
                    continue
                if dur < _FAST_S:
                    out.append(Finding(code="duration_band", severity="high", element=el.id,
                                       detail=f"{prop} moves {change:g} in {dur:.3f}s (too fast)", value=dur))
                elif dur > _SLOW_S:
                    if prop in ("x", "y") and size[0] > 0 and change > 2 * size[0] / 3:
                        continue
                    out.append(Finding(code="duration_band", severity="high", element=el.id,
                                       detail=f"{prop} moves {change:g} in {dur:.2f}s (too slow)", value=dur))
    return out


def _check_text_hold(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """Text needs enough hold to be read (subtitle reading-speed standard: ~17 characters per second).

    Threshold: the visible span after the opacity ramp completes is under max(0.83s, non-space chars / 17).
    An element visible to the scene's end counts its full remaining span.
    """
    out: list[Finding] = []
    for el in scene.elements:
        if el.kind != "text" or not el.canonical.text:
            continue
        chars = len("".join(el.canonical.text.split()))
        entrance = _entrance(el)
        ramp_end = entrance[1].t if entrance else el.visible[0]
        span = _sec(max(0, el.visible[1] - ramp_end), scene.fps)
        need = max(_TEXT_MIN_S, chars / _TEXT_CPS)
        if span < need:
            out.append(Finding(code="text_hold", severity="medium", element=el.id,
                               detail=f"{chars} chars need {need:.2f}s, holds {span:.2f}s", value=span))
    return out


def _check_simultaneous_movers(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """Most of what is on screen should not move at once (the 1/3 simultaneity rule; nakkash).

    Threshold: sampled every 5th frame, with at least 6 visible elements, more than 1/3 of them moving
    (> 1px position or > 0.01 scale between samples). One finding, value = the worst ratio.
    """
    worst = (0.0, -1, 0, 0)   # ratio, frame, movers, visible
    for f in range(0, max(0, scene.frames - _SAMPLE), _SAMPLE):
        visible = [el for el in scene.elements if el.visible[0] <= f <= el.visible[1]]
        if len(visible) < 6:
            continue
        movers = 0
        for el in visible:
            try:
                p0, p1 = eval_props(el, f), eval_props(el, f + _SAMPLE)
            except Exception as exc:   # odd track data: count it as still
                log.warning("simultaneous_movers skipped %s: %s", el.id, exc)
                continue
            if (abs(p1["x"] - p0["x"]) > 1.0 or abs(p1["y"] - p0["y"]) > 1.0
                    or abs(p1["sx"] - p0["sx"]) > 0.01 or abs(p1["sy"] - p0["sy"]) > 0.01):
                movers += 1
        ratio = movers / len(visible)
        if ratio > worst[0]:
            worst = (ratio, f, movers, len(visible))
    if worst[0] > _MOVER_FRACTION:
        return [Finding(code="simultaneous_movers", severity="medium",
                        detail=f"{worst[2]}/{worst[3]} visible elements move at frame {worst[1]}", value=worst[0])]
    return []


def _check_rest_overlap(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """Elements resting on top of each other are a layout bug, not a composition (LottieFiles quality checklist).

    Threshold: two non-background elements that share a visible frame, whose boxes at the later element's
    entrance+2 frame intersect by more than 10% of the smaller box's area while neither is exiting. One
    finding per pair, largest overlap first; check_scene's cap bounds display (the creation gate
    calls uncapped — review #18).
    """
    els = [el for el in scene.elements
           if el.role != "background" and el.kind != "background"
           and el.canonical.width > 0 and el.canonical.height > 0]
    hits: list[tuple[float, Element, Element, int]] = []
    for i, a in enumerate(els):
        for b in els[i + 1:]:
            lo = max(a.visible[0], b.visible[0])
            hi = min(a.visible[1], b.visible[1])
            if lo > hi:
                continue
            later = b if b.visible[0] >= a.visible[0] else a
            rest = min(max(later.visible[0] + 2, lo), hi)
            if _exiting(a, rest) or _exiting(b, rest):
                continue
            try:
                box_a, box_b = element_bbox(a, rest, size), element_bbox(b, rest, size)
            except Exception as exc:   # odd transform data: skip the pair
                log.warning("rest_overlap skipped %s/%s: %s", a.id, b.id, exc)
                continue
            small = min(_area(box_a), _area(box_b))
            if small <= 0:
                continue
            ratio = _overlap_area(box_a, box_b) / small
            if ratio > _OVERLAP_FRACTION:
                hits.append((ratio, a, b, rest))
    hits.sort(key=lambda h: (-h[0], h[1].id, h[2].id))
    return [Finding(code="rest_overlap", severity="critical",
                    element=(b.id if b.visible[0] >= a.visible[0] else a.id),
                    detail=f"{a.id} overlaps {b.id} by {ratio * 100:.0f}% at frame {rest}", value=ratio)
            for ratio, a, b, rest in hits]


def _check_text_contrast(scene: Scene, size: tuple[int, int], *,
                         scene_dir: Path | None = None) -> list[Finding]:
    """Text must read against its background (WCAG 1.4.3 contrast).

    Threshold: contrast under 3.0 for text 24px or larger, under 4.5 below that. The background is the colour,
    the gradient's stop nearest the text's centre y (mean for radial), or when `scene_dir` is provided and
    background.kind == "image", the median pixel colour behind the element box at its rest frame.
    """
    out: list[Finding] = []
    img_cache: dict[Path, np.ndarray | None] = {}
    for el in scene.elements:
        if el.kind != "text":
            continue
        fg = el.canonical.color or "#ffffff"
        rest = _rest_frame(el)
        try:
            box = element_bbox(el, rest, size)
        except Exception as exc:   # odd transform data: skip the element
            log.warning("text_contrast skipped %s: %s", el.id, exc)
            continue
        if scene.background.kind == "image":
            bg = _sample_image_bg(scene_dir, scene.background.value, box, img_cache)
        else:
            bg = _background_colour(scene.background, rest, (box[1] + box[3]) / 2, size[1])
        if bg is None:
            continue
        ratio = _contrast(fg, bg)
        if ratio is None:
            continue
        need = _CONTRAST_LARGE if _font_size(el) >= _LARGE_TEXT_PX else _CONTRAST_SMALL
        if ratio < need:
            out.append(Finding(code="text_contrast", severity="high", element=el.id,
                               detail=f"{fg} on {bg}: contrast {ratio:.2f} < {need:g}", value=ratio))
    return out


def _check_opacity_only(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """The largest text should do more than fade: a state change needs motion beyond opacity
    (LottieFiles motion-design quality checklist). Needs at least one motion, all of it opacity."""
    texts = [el for el in scene.elements if el.kind == "text"]
    if not texts:
        return []
    biggest = max(texts, key=lambda e: e.canonical.width * e.canonical.height)
    try:
        motions = [m for m in extract_motions(scene) if m.element == biggest.id]
    except Exception as exc:
        log.warning("opacity_only skipped: %s", exc)
        return []
    if motions and all(m.type == "opacity" for m in motions):
        return [Finding(code="opacity_only", severity="medium", element=biggest.id,
                        detail="the largest text animates only its opacity")]
    return []


def _text_scale_sample_frames(el: Element) -> list[int]:
    lo, hi = el.visible
    frames = {lo, (lo + hi) // 2, hi}
    for prop in ("sx", "sy"):
        track = el.tracks.get(prop)
        if track is not None:
            for k in track.keys:
                if lo <= k.t <= hi:
                    frames.add(int(k.t))
    return sorted(frames)


def _check_text_aspect_distortion(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """Text glyphs must never be stretched anisotropically (sx/sy aspect ratio > 1.15)."""
    out: list[Finding] = []
    for el in scene.elements:
        if el.kind != "text":
            continue
        worst_ratio = 1.0
        worst_frame = el.visible[0]
        for f in _text_scale_sample_frames(el):
            try:
                props = eval_props(el, f)
            except Exception:
                continue
            sx, sy = abs(float(props["sx"])), abs(float(props["sy"]))
            if sx <= 0.01 or sy <= 0.01:
                continue
            ratio = max(sx / sy, sy / sx)
            if ratio > worst_ratio:
                worst_ratio = ratio
                worst_frame = f
        if worst_ratio > _ASPECT_RATIO_MAX:
            out.append(Finding(
                code="text_aspect_distortion",
                severity="critical",
                element=el.id,
                detail=f"anisotropic scale sx/sy ratio {worst_ratio:.2f} at frame {worst_frame}",
                value=worst_ratio,
            ))
    return out


def _check_text_clipped(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """Text bounding box at its rest frame must remain inside the stage frame."""
    out: list[Finding] = []
    w, h = size
    for el in scene.elements:
        if el.kind != "text" or not el.canonical.text or not el.canonical.text.strip():
            continue
        rest = _rest_frame(el)
        try:
            x0, y0, x1, y1 = element_bbox(el, rest, size)
        except Exception:
            continue
        over = max(-x0, -y0, x1 - w, y1 - h)
        if over > _CLIP_TOL_PX:
            out.append(Finding(
                code="text_clipped",
                severity="critical",
                element=el.id,
                detail=f"bbox [{x0:.0f},{y0:.0f},{x1:.0f},{y1:.0f}] exceeds {w}x{h} by {over:.1f}px at f{rest}",
                value=over,
            ))
    return out


def _check_duplicate_copy(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """Two text elements on screen together should not repeat identical normalized copy."""
    texts = [
        (el, " ".join((el.canonical.text or "").split()).casefold())
        for el in scene.elements
        if el.kind == "text" and el.canonical.text
    ]
    out: list[Finding] = []
    for i, (a, norm_a) in enumerate(texts):
        if len(norm_a) < _DUP_MIN_LEN:
            continue
        for b, norm_b in texts[i + 1:]:
            if norm_a != norm_b:
                continue
            overlap = min(a.visible[1], b.visible[1]) - max(a.visible[0], b.visible[0]) + 1
            if overlap >= _DUP_OVERLAP_FRAMES:
                out.append(Finding(
                    code="duplicate_copy",
                    severity="high",
                    element=(b.id if b.visible[0] >= a.visible[0] else a.id),
                    detail=f"{a.id} duplicates {b.id} for {overlap}f",
                    value=float(overlap),
                ))
    return out


def _check_font_soup(scene: Scene, size: tuple[int, int]) -> list[Finding]:
    """A cohesive motion piece uses at most 3 distinct named font families."""
    families: set[str] = set()
    for el in scene.elements:
        if el.kind != "text" or el.canonical.font is None:
            continue
        fam = (el.canonical.font.family_guess or "").strip().casefold()
        if fam not in _GENERIC_FAMILIES:
            families.add(fam)
    if len(families) > _FONT_SOUP_MAX:
        return [Finding(
            code="font_soup",
            severity="medium",
            detail=f"{len(families)} distinct font families exceed {_FONT_SOUP_MAX}",
            value=float(len(families)),
        )]
    return []


_CHECKS = (
    _check_linear_spatial,
    _check_text_aspect_distortion,
    _check_text_clipped,
    _check_easing_class,
    _check_exit_longer,
    _check_stagger_total,
    _check_duration_band,
    _check_duplicate_copy,
    _check_text_hold,
    _check_simultaneous_movers,
    _check_rest_overlap,
    _check_text_contrast,
    _check_opacity_only,
    _check_font_soup,
)


# --------------------------------------------------------------------------- public API

def check_scene(scene: Scene, *, size: tuple[int, int] | None = None,
                cap: int | None = MAX_FINDINGS,
                scene_dir: Path | None = None) -> list[Finding]:
    """Every deterministic polish finding for `scene`, capped at `cap` findings (default
    MAX_FINDINGS; `cap=None` returns the UNCAPPED list for gates that must not lose a finding
    to the display cap — review #18), ordered critical > high > medium > info, then by element
    id. `size` defaults to scene.size. Never raises on scene data."""
    if not isinstance(scene, Scene):
        raise ValueError("scene must be a Scene")
    if cap is not None and cap < 0:
        raise ValueError("cap must be >= 0 or None")
    dims = scene.size if size is None else size
    try:
        width, height = dims
        width, height = float(width), float(height)
    except (TypeError, ValueError) as exc:
        raise ValueError("size must be a numeric (width, height) pair") from exc
    if not (width > 0 and height > 0):
        raise ValueError("size must be positive")
    size_wh = (int(width), int(height))

    findings: list[Finding] = []
    for check in _CHECKS:
        try:
            if check is _check_text_contrast and scene_dir is not None:
                findings.extend(check(scene, size_wh, scene_dir=scene_dir))
            else:
                findings.extend(check(scene, size_wh))
        except Exception as exc:   # fail soft: one bad scene shape skips a check, never the analysis
            log.warning("polish check %s skipped: %s", check.__name__, exc)
    findings.sort(key=lambda f: (_SEVERITY_RANK[f.severity], f.element or ""))
    return findings if cap is None else findings[:cap]


def _keep_failed(scene: Scene) -> Optional[frozenset[str]]:
    """The set of FAILED keep-predicate strings, or None when evaluation is unavailable. An ease
    change moves the displacement profile a motion is detected from, so it can shift detected
    `dur`/`before` facts — autofix must not break locked keep facts, and it must FAIL CLOSED:
    unevaluable locked facts block every fix (review #8; the user decides, never silence)."""
    from ..verify.predicates import build_context, eval_pred

    try:
        ctx = build_context(scene)
    except Exception as exc:
        log.warning("polish autofix: keep context unavailable (%s); fixes blocked", exc)
        return None
    failed = set()
    for c in scene.constraints:
        if not c.keep:
            continue
        try:
            if not eval_pred(c.pred, ctx):
                failed.add(c.pred)
        except Exception:
            return None   # an exception mid-evaluation means we cannot prove the fix safe
    return frozenset(failed)


def autofix(scene: Scene) -> tuple[Scene, list[str]]:
    """Apply the mechanical fixes only, on a deep copy of `scene`, and describe them:
    linear spatial segments -> out_cubic when they end at the final/rest value, in_out_cubic otherwise;
    entrance easing offenders -> out_quad, exit offenders -> in_quad. Never touches timing, positions or text.
    Each fix is applied greedily and REVERTED when it would break a keep predicate the scene passed
    before (reported as `fix:conflict:<id> ...`); fixes can never introduce new keep failures.
    Idempotent: a second run on the result reports no fixes."""
    if not isinstance(scene, Scene):
        raise ValueError("scene must be a Scene")
    out = scene.model_copy(deep=True)
    fixes: list[str] = []
    baseline = _keep_failed(out)
    if baseline is None:
        return out, ["fix:conflict:* keep predicates are not evaluable; no fix applied (fail closed)"]

    def gated(el_id: str, description: str) -> bool:
        """True when the fix may stand: it introduces no keep failure the scene did not already have.
        None (unevaluable) blocks the fix — fail closed."""
        now = _keep_failed(out)
        if now is None or not now <= baseline:
            return False
        fixes.append(description)
        return True

    for el in out.elements:
        for prop in _SPATIAL:
            track = el.tracks.get(prop)
            if track is None:
                continue
            for a, b in _segments(track):
                if a.ease is not None or abs(b.v - a.v) <= _EPS:
                    continue
                if _sec(b.t - a.t, out.fps) <= _LINEAR_MIN_S:
                    continue
                ends_rest = b.t == track.keys[-1].t or b.t == el.visible[1]
                ease = PRESET_EASES["out_cubic"] if ends_rest else PRESET_EASES["in_out_cubic"]
                old = a.ease
                a.ease = ease
                description = f"{el.id} {prop} f{a.t}-f{b.t} linear -> {_ease_name(ease)}"
                if not gated(el.id, description):
                    a.ease = old
                    fixes.append(f"fix:conflict:{el.id} {description}")

    for el in out.elements:
        entrance = _entrance(el)
        if entrance is not None:
            name = _ease_name(entrance[0].ease)
            if name == "linear" or name.startswith("in_"):
                old = entrance[0].ease
                entrance[0].ease = PRESET_EASES["out_quad"]
                description = f"{el.id} opacity f{entrance[0].t}-f{entrance[1].t} {name} -> out_quad"
                if not gated(el.id, description):
                    entrance[0].ease = old
                    fixes.append(f"fix:conflict:{el.id} {description}")
        exit_span = _exit_span(el)
        if exit_span is not None:
            name = _ease_name(exit_span[0].ease)
            if name.startswith("out_"):
                old = exit_span[0].ease
                exit_span[0].ease = PRESET_EASES["in_quad"]
                description = f"{el.id} opacity f{exit_span[0].t}-f{exit_span[1].t} {name} -> in_quad"
                if not gated(el.id, description):
                    exit_span[0].ease = old
                    fixes.append(f"fix:conflict:{el.id} {description}")

    distorted = {f.element for f in _check_text_aspect_distortion(out, out.size) if f.element}
    for el in out.elements:
        if el.id not in distorted:
            continue
        had_sx = "sx" in el.tracks
        old_sx = el.tracks["sx"].model_copy(deep=True) if had_sx else None
        sy_track = el.tracks.get("sy")
        if sy_track is not None:
            el.tracks["sx"] = Track(keys=[k.model_copy(deep=True) for k in sy_track.keys])
        else:
            el.tracks["sx"] = Track(keys=[Keyframe(t=el.visible[0], v=1.0)])
        description = f"{el.id} sx locked to sy (aspect)"
        if not gated(el.id, description):
            if had_sx and old_sx is not None:
                el.tracks["sx"] = old_sx
            else:
                el.tracks.pop("sx", None)
            fixes.append(f"fix:conflict:{el.id} {description}")

    return out, fixes
