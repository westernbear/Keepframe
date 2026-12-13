from __future__ import annotations

from pathlib import Path

from ..edit.apply import _apply_text, edit_size, text_width
from ..fonts.registry import FontRegistry
from ..ir.schema import FontGuess, Scene
from ..ir.tracks import element_bbox
from ..log import get, scrub_paths

log = get(__name__)

_MARGIN_FRACTION = 0.04
_EXPAND_FACTOR = 1.25
_FIT_TOLERANCE = 1.02
_SHRINK_MIN_FRACTION = 0.6
_OVERLAP_FRACTION = 0.10
_OVERLAP_CAP = 10


def _font_size(el) -> float:
    font = el.canonical.font
    return float((font.size_px if font is not None else None) or 32.0)


def _frame(el) -> int:
    return int(min(max(el.visible[0] + 2, el.visible[0]), el.visible[1]))


def _area(box: tuple[float, float, float, float]) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _overlap_area(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _projected_box(el, frame: int, scene: Scene, width: float | None = None,
                   height: float | None = None) -> tuple[float, float, float, float]:
    """element_bbox at `frame` with the scene size (tilt/scale projected), optionally with proposed
    canonical dimensions — the review #5/#6 gate: proposed changes are evaluated on the projected
    box before they are committed, never on the canonical width alone."""
    if width is None and height is None:
        return element_bbox(el, frame, scene.size)
    probe = el.model_copy(deep=True)
    if width is not None:
        probe.canonical.width = float(width)
    if height is not None:
        probe.canonical.height = float(height)
    return element_bbox(probe, frame, scene.size)


def _within_margins(box: tuple[float, float, float, float], scene: Scene) -> bool:
    """Projected box inside the scene margins (4% of width/height on each side)."""
    scene_w = float(scene.size[0]) if scene.size else 0.0
    scene_h = float(scene.size[1]) if scene.size and len(scene.size) > 1 else 0.0
    if scene_w <= 0 or scene_h <= 0:
        return False
    margin_x, margin_y = _MARGIN_FRACTION * scene_w, _MARGIN_FRACTION * scene_h
    return box[0] >= margin_x - 1e-6 and box[2] <= scene_w - margin_x + 1e-6 \
        and box[1] >= margin_y - 1e-6 and box[3] <= scene_h - margin_y + 1e-6


def _proposed_fits(el, frame: int, scene: Scene, width: float, height: float) -> bool:
    try:
        return _within_margins(_projected_box(el, frame, scene, width, height), scene)
    except Exception:
        return False


def _set_font_size(el, size: float) -> None:
    if el.canonical.font is None:
        el.canonical.font = FontGuess(size_px=float(size))
    else:
        el.canonical.font = el.canonical.font.model_copy(update={"size_px": float(size)})


def fit_texts(scene: Scene, scene_dir: Path, *, fonts: FontRegistry | None = None) -> list[str]:
    """Fit every text element's current copy to its box, in place, and return fix/skip codes.

    Poster rules: spend the copy first (the title may grow its box a little), then shrink the
    font, and wrap to two lines rather than shrink below 60% of the original size. Every proposed
    canonical change is evaluated on its projected box (element_bbox with scene.size) against the
    scene margins before it is committed. A final pass shrinks the later element of any heavily
    overlapping pair to a collision-free width (`fit:overlap_resolved:` when the recheck passes,
    the residual `fit:overlap:` otherwise). Per-element failures are codes (`fit:failed:<id>`),
    never raises.
    """
    if scene is None:
        raise ValueError("scene is required")
    scene_dir = Path(scene_dir)
    codes: list[str] = []
    candidates = [el for el in scene.elements if el.kind == "text" and el.canonical.text]
    if not candidates:
        return codes
    scene_w = float(scene.size[0]) if scene.size else 0.0
    scene_h = float(scene.size[1]) if scene.size and len(scene.size) > 1 else 0.0
    margin = _MARGIN_FRACTION * scene_w
    title = max(candidates, key=_font_size)

    for el in candidates:
        text = el.canonical.text or ""
        box_w = float(el.canonical.width)
        box_h = float(el.canonical.height)
        orig_size = _font_size(el)
        orig_font = el.canonical.font.model_copy(deep=True) if el.canonical.font is not None else None
        try:
            measured = float(text_width(el, text, fonts=fonts, scene_dir=scene_dir))
        except Exception as exc:
            log.warning("fit measure failed for %s: %s", el.id, scrub_paths(exc))
            codes.append(f"fit:failed:{el.id}")
            continue
        if measured <= box_w * _FIT_TOLERANCE:
            continue
        try:
            if el is title and box_w > 0 and measured <= _EXPAND_FACTOR * box_w and scene_w > 0:
                # Proposed expand evaluated on the PROJECTED box (tilt/scale applied) before
                # committing: width = measured natural width, height unchanged.
                if _proposed_fits(el, _frame(el), scene, measured, box_h):
                    _apply_text(el, scene_dir, text, "expand_box", fonts)
                    codes.append(f"fit:expand:{el.id}")
                    continue
            # Shrink keeps the canonical box, so evaluate that (unchanged) box projected: a box
            # already outside the scene margins stays an overflow even with a smaller font.
            shrink_overflow = scene_w > 0 and scene_h > 0 \
                and not _proposed_fits(el, _frame(el), scene, box_w, box_h)
            _apply_text(el, scene_dir, text, "shrink_font", fonts)
            if _font_size(el) < _SHRINK_MIN_FRACTION * orig_size and " " in text.strip():
                # Wrapping at the original size reads better than a tiny font for multi-word copy;
                # single words (e.g. brand names) stay shrunk rather than splitting mid-word.
                if orig_font is not None:
                    el.canonical.font = orig_font.model_copy(deep=True)
                elif el.canonical.font is not None:
                    el.canonical.font = el.canonical.font.model_copy(update={"size_px": float(orig_size)})
                el.canonical.width, el.canonical.height = box_w, box_h
                _apply_text(el, scene_dir, text, "wrap", fonts)
                codes.append(f"fit:wrap:{el.id}")
                # After wrap, the PROJECTED box (with its new canonical dims) must fit the scene
                # vertically as well as horizontally — otherwise overflow (review #5/#6c).
                overflow = False
                if scene_w > 0 and scene_h > 0:
                    try:
                        overflow = not _within_margins(
                            _projected_box(el, _frame(el), scene,
                                           float(el.canonical.width), float(el.canonical.height)), scene)
                    except Exception:
                        overflow = False
                elif scene_w > 0:
                    overflow = float(el.canonical.width) > scene_w - 2 * margin
                if overflow:
                    codes.append(f"fit:overflow:{el.id}")
            else:
                codes.append(f"fit:shrink:{el.id}")
                if shrink_overflow:
                    codes.append(f"fit:overflow:{el.id}")
        except Exception as exc:
            log.warning("fit failed for %s: %s", el.id, scrub_paths(exc))
            codes.append(f"fit:failed:{el.id}")
            continue

    # Overlap pass: text candidates plus any logo sprite, at the later element's
    # entrance frame + 2 (clamped into its visible range, as specified).
    pool = [
        el for el in scene.elements
        if (el.kind == "text" and el.canonical.text)
        or (el.kind == "sprite" and (el.label == "logo" or el.id == "logo"))
    ]
    overlap_codes = 0
    for i, a in enumerate(pool):
        if overlap_codes >= _OVERLAP_CAP:
            break
        for b in pool[i + 1:]:
            if overlap_codes >= _OVERLAP_CAP:
                break
            later = a if a.visible[0] > b.visible[0] else b  # tie: later in scene order (b)
            frame = _frame(later)
            if not (a.visible[0] <= frame <= a.visible[1] and b.visible[0] <= frame <= b.visible[1]):
                continue
            try:
                box_a = element_bbox(a, frame, scene.size)
                box_b = element_bbox(b, frame, scene.size)
            except Exception as exc:
                log.warning("fit overlap skipped %s/%s: %s", a.id, b.id, scrub_paths(exc))
                codes.append(f"fit:failed:{later.id}")
                continue
            small = min(_area(box_a), _area(box_b))
            if small <= 0 or _overlap_area(box_a, box_b) <= _OVERLAP_FRACTION * small:
                continue
            repaired = False
            if later.kind == "text" and later.canonical.text:
                try:
                    # Collision-free width for the later element (review #5/#6b): its current
                    # PROJECTED box width minus the projected horizontal intrusion of the earlier
                    # element at this shared frame, floored at 40% of its current width. The
                    # target is converted to canonical units by the projected/canonical ratio
                    # (scale/tilt at this frame), the font is stepped down 2px at a time
                    # (edit_size bounds) until the text fits it or the 0.5x floor, and the box
                    # width itself is set to the target — shrinking the font alone left the old
                    # box (and the overlap) untouched, which is why the old repair was a no-op.
                    box_later = box_b if later is b else box_a
                    intrusion_w = max(0.0, min(box_a[2], box_b[2]) - max(box_a[0], box_b[0]))
                    proj_w = max(0.0, box_later[2] - box_later[0])
                    canon_w = float(later.canonical.width)
                    scale_proj = proj_w / canon_w if canon_w > 0 and proj_w > 0 else 1.0
                    collision_free = max(proj_w - intrusion_w, 0.4 * proj_w)
                    target_local = max(collision_free / scale_proj, 0.4 * canon_w) if canon_w > 0 else 0.0
                    floor_size = 0.5 * _font_size(later)
                    later_text = later.canonical.text or ""
                    _apply_text(later, scene_dir, later_text, None, fonts)
                    for _step in range(200):
                        if float(text_width(later, later_text, fonts=fonts, scene_dir=scene_dir)) <= target_local:
                            break
                        current_size = _font_size(later)
                        if current_size <= floor_size:
                            break
                        _set_font_size(later, edit_size(max(floor_size, current_size - 2.0)))
                        _apply_text(later, scene_dir, later_text, None, fonts)
                    # Review fix: resolution requires the MEASURED text to fit the target — at the
                    # size floor the text can still overflow, and narrowing the box then would only
                    # hide overflow inside a smaller box. The canonical box narrows only on a real fit.
                    measured_fits = float(text_width(later, later_text, fonts=fonts, scene_dir=scene_dir)) <= target_local
                    if target_local > 0 and measured_fits:
                        # Proposed width evaluated projected before committing (narrower than the
                        # current box, so it cannot newly breach a margin the box already passed).
                        _proposed_fits(later, frame, scene, target_local, float(later.canonical.height))
                        later.canonical.width = float(min(float(later.canonical.width), target_local)) \
                            if float(later.canonical.width) > 0 else float(target_local)
                        repaired = True
                except Exception as exc:
                    log.warning("fit overlap shrink failed for %s: %s", later.id, scrub_paths(exc))
                    codes.append(f"fit:failed:{later.id}")
                    continue
            try:
                box_a = element_bbox(a, frame, scene.size)
                box_b = element_bbox(b, frame, scene.size)
            except Exception as exc:
                log.warning("fit overlap recheck skipped %s/%s: %s", a.id, b.id, scrub_paths(exc))
                codes.append(f"fit:failed:{later.id}")
                continue
            small = min(_area(box_a), _area(box_b))
            if small > 0 and _overlap_area(box_a, box_b) > _OVERLAP_FRACTION * small:
                codes.append(f"fit:overlap:{a.id}+{b.id}")
                overlap_codes += 1
            elif repaired:
                codes.append(f"fit:overlap_resolved:{a.id}+{b.id}")
                overlap_codes += 1
    return codes
