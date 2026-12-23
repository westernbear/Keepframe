"""Launch Lowerer: compiles a launch ``storyboard`` dict into a self-contained ``keepframe.scene/2``
folder (``scene.json``, ``events.json``, ``launch_qc.json``, copied/baked ``assets/``) that ``aes
render`` / ``aes inspect`` consume browser-free.

Timing — spans, transition windows, sound cues — is a faithful port of the retired GSAP runtime
(``runtime/runtime.js``, ``runtime/shots_more.js``; same expressions, same float order), so
``events.json`` matches the former Chromium ``__events`` probe exactly.  Geometry follows each
template's CSS arithmetic; motion is
baked per frame (section ∘ camera ∘ group ∘ element transforms composed in Python) and simplified
with sub-pixel Douglas–Peucker tolerance, because GSAP eases that are not exact cubic-Béziers
(``back.out``, ``expo.out``, ``sine.inOut``, ``power1..4`` composed with camera drift) are baked as
linear key runs at ``fps`` (CLAUDE.md §2: numbers from measurement, meaning from the read).

Fail-soft: a shot whose template is not in ``TIER1_TEMPLATES`` (or that raises while lowering) is
recorded in ``messages`` as ``shot_unlowered`` and lowered as a plain fallback title card.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

from ..fonts.raster import natural_box, resolve_fonts
from ..ir.schema import FontGuess
from ..ir.tracks import bezier_y


def _norm_font(name: str) -> str:
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


def _resolve_family(name: str) -> str:
    """Resolve a theme font name to the bundled family that will draw it (first normalized match)."""
    manifest = json.loads((Path(__file__).parents[1] / "fonts" / "manifest.json").read_text(encoding="utf-8"))
    norm = _norm_font(name)
    for fam in manifest["families"]:
        if _norm_font(fam["family"]) == norm:
            return fam["family"]
    return name

TIER1_TEMPLATES = ("title", "words", "stat", "features", "flash", "typewriter_hero", "logo", "grid_reveal")
TIER2_TEMPLATES = ("blur_title", "kinetic_sentence", "prompt", "ui_hero", "ui_zoom", "ui_clip",
                   "split", "mobile", "spotlight", "orbit", "network", "cards_dof", "macro_ui", "orbs",
                   "ux_focus")
TIER3_TEMPLATES = ("ui_native", "device3d", "layers")
SUPPORTED_TEMPLATES = TIER1_TEMPLATES + TIER2_TEMPLATES + TIER3_TEMPLATES
TIER1_TRANSITIONS = ("cut", "fade", "whip", "zoom", "slide", "panel")
GRAIN_SEED = 1234567

# Literal SVG glyphs from runtime.js:67-74 (viewBox 0 0 24 24).
CURSOR_PATH = "M4 2l15 9.5-6.6 1.4 4 7.6-3 1.5-4-7.7L4 19z"
ICONS = {
    "bolt": "M13 2L4 14h7l-1 8 9-12h-7z", "chart": "M4 20V10m6 10V4m6 16v-7m4 7H2",
    "lock": "M6 10V7a6 6 0 0112 0v3M5 10h14v11H5z",
    "spark": "M12 2l2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4z",
    "users": "M9 11a4 4 0 100-8 4 4 0 000 8zm-7 10a7 7 0 0114 0m1-10a3 3 0 100-6m2 16a6 6 0 00-3-5",
    "clock": "M12 22a10 10 0 100-20 10 10 0 000 20zm0-15v5l3 3",
    "link": "M10 14a5 5 0 007 0l3-3a5 5 0 00-7-7l-1 1m-1 9a5 5 0 01-7 0 5 5 0 010-7l3-3a5 5 0 017 0",
    "check": "M4 12l5 5L20 6",
    "globe": "M12 22a10 10 0 100-20 10 10 0 000 20zM2 12h20M12 2a15 15 0 010 20 15 15 0 010-20",
}


# --------------------------------------------------------------------------------------------------
# result
# --------------------------------------------------------------------------------------------------
@dataclass
class LowerResult:
    scene_dir: Path
    scene_path: Path
    events_path: Path
    qc_path: Path
    events: list[dict]
    qc: list[dict]
    messages: list[dict]
    scene: dict


# --------------------------------------------------------------------------------------------------
# colours (CSS #hex / rgba() / color-mix(in srgb, …) → #rrggbbaa)
# --------------------------------------------------------------------------------------------------
_HEX_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_RGBA_RE = re.compile(r"^rgba?\(\s*([\d.]+%?)\s*[,\s]\s*([\d.]+%?)\s*[,\s]\s*([\d.]+%?)\s*(?:[,/]\s*([\d.]+%?)\s*)?\)$")


def _split_top(text: str) -> list[str]:
    """Split a CSS function argument list on commas outside parentheses."""
    parts, depth, cur = [], 0, []
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return parts


def _parse_colour(c) -> tuple[float, float, float, float]:
    """Any theme colour string as (r, g, b, a), each 0..1; black-opaque when unusable."""
    if not isinstance(c, str):
        return (0.0, 0.0, 0.0, 1.0)
    c = c.strip()
    if c.lower() == "transparent":
        return (0.0, 0.0, 0.0, 0.0)
    if (m := _HEX_RE.match(c)) is not None:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(ch * 2 for ch in h)
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return (r, g, b, a)
    if (m := _RGBA_RE.match(c)) is not None:

        def chan(v: str, scale: float) -> float:
            return float(v[:-1]) / 100 if v.endswith("%") else float(v) / scale

        r, g, b = (chan(m.group(i), 255.0) for i in (1, 2, 3))
        a = 1.0 if m.group(4) is None else chan(m.group(4), 1.0)
        return (min(max(r, 0), 1), min(max(g, 0), 1), min(max(b, 0), 1), min(max(a, 0), 1))
    if c.lower().startswith("color-mix(") and c.endswith(")"):
        parts = _split_top(c[c.index("(") + 1:-1])
        if len(parts) == 3 and parts[0].strip().lower() == "in srgb":
            def part(v: str) -> tuple[str, float | None]:
                v = v.strip()
                pm = re.match(r"^(.*?)\s+([\d.]+)%$", v)
                return (pm.group(1).strip(), float(pm.group(2))) if pm else (v, None)

            c1s, q1 = part(parts[1])
            c2s, q2 = part(parts[2])
            if q1 is None and q2 is None:
                q1 = q2 = 50.0
            elif q1 is None:
                q1 = 100.0 - q2
            elif q2 is None:
                q2 = 100.0 - q1
            return _parse_colour(color_mix_srgb(c1s, q1, c2s, q2))
    return (0.0, 0.0, 0.0, 1.0)


def color_mix_srgb(c1, p1: float, c2=None, p2: float | None = None) -> str:
    """CSS ``color-mix(in srgb, c1 p1, c2 p2)`` resolved to ``#rrggbbaa``.

    ``p1``/``p2`` are fractions (0..1) or percentages (>1); ``p2`` defaults to the
    remainder (100% − p1).  CSS Color 5 interpolates in premultiplied alpha, then
    scales the result alpha by the sum when the two weights total under 100%.
    """
    r1, g1, b1, a1 = _parse_colour(c1)
    r2, g2, b2, a2 = _parse_colour(c2 if c2 is not None else "#00000000")
    q1 = float(p1)
    if p2 is None:
        q2 = (100.0 - q1) if q1 > 1.0 else (1.0 - q1)
    else:
        q2 = float(p2)
    if q1 > 1.0 or q2 > 1.0:
        q1 /= 100.0
        q2 /= 100.0
    total = q1 + q2
    if total <= 0.0:
        return "#00000000"
    alpha_mult = total if total < 1.0 else 1.0
    w1, w2 = q1 / total, q2 / total
    pr = w1 * (r1 * a1) + w2 * (r2 * a2)
    pg = w1 * (g1 * a1) + w2 * (g2 * a2)
    pb = w1 * (b1 * a1) + w2 * (b2 * a2)
    a = w1 * a1 + w2 * a2
    if a > 0.0:
        r, g, b = pr / a, pg / a, pb / a
    else:
        r = g = b = 0.0
    return _hex8(min(max(r, 0.0), 1.0), min(max(g, 0.0), 1.0),
                 min(max(b, 0.0), 1.0), min(max(a * alpha_mult, 0.0), 1.0))


def _hex8(r: float, g: float, b: float, a: float = 1.0) -> str:
    if a >= 1.0:
        return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}{round(a * 255):02x}"


def _to_hex8(c) -> str:
    r, g, b, a = _parse_colour(c)
    return _hex8(r, g, b, a)


def _lum(c) -> float:
    r, g, b, _ = _parse_colour(c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _rgba_hex(colour, alpha: float) -> str:
    r, g, b, _ = _parse_colour(colour)
    return _hex8(r, g, b, alpha)


# --------------------------------------------------------------------------------------------------
# eases (GSAP semantics; kfOut/kfInOut/kfIn are exact cubic-Béziers via ir.tracks.bezier_y)
# --------------------------------------------------------------------------------------------------
KF_OUT = (0.16, 1.0, 0.3, 1.0)       # CustomEase "M0,0 C0.16,1 0.3,1 1,1"
KF_INOUT = (0.7, 0.0, 0.2, 1.0)      # "M0,0 C0.7,0 0.2,1 1,1"
KF_IN = (0.6, 0.0, 0.9, 0.4)         # "M0,0 C0.6,0 0.9,0.4 1,1"
_PATH_RE = re.compile(
    r"^M\s*0\s*,\s*0\s+C\s*([\d.eE+-]+)\s*,\s*([\d.eE+-]+)\s+([\d.eE+-]+)\s*,\s*([\d.eE+-]+)\s+1\s*,\s*1$")


def _bezier(e):
    return lambda u: bezier_y(u, e)


def _pow_in(n):
    return lambda u: u ** n


def _pow_out(n):
    return lambda u: 1.0 - (1.0 - u) ** n


def _pow_inout(n):
    return lambda u: ((2 * u) ** n) / 2 if u < 0.5 else 1 - ((2 * (1 - u)) ** n) / 2


def _sine_inout(u):
    return -(math.cos(math.pi * u) - 1) / 2


def _expo_out(u):
    return 1.0 if u >= 1.0 else 1 - 2 ** (-10 * u)


def _back_out(s):
    c1, c3 = s, s + 1.0
    return lambda u: 1 + c3 * (u - 1) ** 3 + c1 * (u - 1) ** 2


def _kf_curve(motion: dict, key: str, default: tuple) -> tuple:
    p = (motion or {}).get(key)
    if isinstance(p, str) and (m := _PATH_RE.match(p.strip())):
        return tuple(float(v) for v in m.groups())
    return default


def _ease(name) -> object | None:
    """A GSAP ease name → u→y callable (theme motion overrides resolved by the lowerer)."""
    if callable(name):
        return name
    if name in (None, "none", "linear", ""):
        return None
    if name == "sine.inOut":
        return _sine_inout
    if name == "sine.out":
        return lambda u: math.sin((u * math.pi) / 2)
    if name == "expo.out":
        return _expo_out
    m = re.fullmatch(r"power([1-4])\.(in|out|inOut)", str(name))
    if m:
        return {"in": _pow_in, "out": _pow_out, "inOut": _pow_inout}[m.group(2)](int(m.group(1)))
    m = re.fullmatch(r"back\.out\(([\d.]+)\)", str(name))
    if m:
        return _back_out(float(m.group(1)))
    return None


# --------------------------------------------------------------------------------------------------
# a tiny GSAP-alike op engine: per (target, prop) writes, seek-evaluated last-writer-wins
# --------------------------------------------------------------------------------------------------
class Op:
    __slots__ = ("t0", "t1", "v0", "v1", "ease")

    def __init__(self, t0, t1, v0, v1, ease=None):
        self.t0, self.t1, self.v0, self.v1, self.ease = t0, t1, v0, v1, ease


class Ops:
    """One property's write history. ``from_to`` mirrors GSAP immediateRender (the from state is the
    pre-timeline initial value, the last build-time render wins); ``to`` captures at its start."""

    def __init__(self, base: float = 0.0):
        self.base = base
        self.initial = base
        self.ops: list[Op] = []

    def from_to(self, t0: float, dur: float, v0: float, v1: float, ease=None, immediate: bool = True):
        if dur < 0:
            t0, dur = t0 + dur, -dur
        self.ops.append(Op(t0, t0 + dur, v0, v1, _fn(ease)))
        if immediate:
            self.initial = v0

    def to(self, t0: float, dur: float, v1: float, ease=None):
        v0 = self.value(t0)
        self.from_to(t0, dur, v0, v1, ease, immediate=False)

    def set(self, t0: float, v: float):
        self.ops.append(Op(t0, t0, v, v, None))

    def value(self, tau: float) -> float:
        cover = None
        held_v, held_t = self.initial, -math.inf
        for op in self.ops:                      # insertion order; later writes win
            if op.t0 <= tau:
                if tau <= op.t1:
                    cover = op
                elif op.t1 >= held_t:
                    held_v, held_t = op.v1, op.t1
        if cover is not None:
            if cover.t1 > cover.t0:
                u = (tau - cover.t0) / (cover.t1 - cover.t0)
                e = cover.ease(u) if cover.ease else u
                return cover.v0 + (cover.v1 - cover.v0) * e
            return cover.v0
        return held_v


def _fn(ease):
    return ease if callable(ease) else _ease(ease) if isinstance(ease, str) else None


def _kf(name, motion: dict):
    """The CustomEase curves, resolved once per board against theme motion overrides."""
    if callable(name):
        return name
    if name == "kfOut":
        return _bezier(_kf_curve(motion, "ease_out", KF_OUT))
    if name == "kfInOut":
        return _bezier(_kf_curve(motion, "ease_inout", KF_INOUT))
    if name == "kfIn":
        return _bezier(_kf_curve(motion, "ease_in", KF_IN))
    return _ease(name)


# --------------------------------------------------------------------------------------------------
# text measurement (Keepframe's own font stack: the manifest compose.py reads + fonts/raster rules)
# --------------------------------------------------------------------------------------------------
_MEAS: dict[tuple, tuple[float, float]] = {}


def _est_measure(text: str, size: float, tracking_em: float) -> tuple[float, float]:
    w = 0.0
    for ch in text.replace("\n", ""):
        if "\uac00" <= ch <= "\ud7a3" or "\u3000" <= ch <= "\u9fff":
            w += 1.0
        else:
            w += 0.3 if ch == " " else 0.55
    return (w * size + max(0, len(text) - 1) * tracking_em * size, size * 1.21)


def measure(text: str, family: str, weight: int, size: float, tracking_em: float = 0.0) -> tuple[float, float]:
    """Advance width and natural box height of ``text`` (fails soft to a constant-width estimate)."""
    key = (text, family, int(weight), round(size, 3), round(tracking_em, 4))
    if key in _MEAS:
        return _MEAS[key]
    try:
        fonts = resolve_fonts(FontGuess(family_guess=family, weight=int(weight), size_px=size), text)
        if fonts is not None and text:
            w, h = natural_box(str(text).split("\n"), size, fonts, tracking_em=tracking_em)
            out = (float(w), float(h))
        else:
            out = _est_measure(str(text), size, tracking_em)
    except Exception:   # noqa: BLE001 — a missing/unreadable face must never fail the lowering
        out = _est_measure(str(text), size, tracking_em)
    _MEAS[key] = out
    return out


def adv(text: str, family: str, weight: int, size: float, tracking_em: float = 0.0) -> float:
    return measure(text, family, weight, size, tracking_em)[0]


def wrap(text: str, max_w: float, adv_fn) -> list[str]:
    """Greedy CSS-like wrap of ``text`` at ``max_w``; single lines stay single."""
    words = str(text).split()
    if not words:
        return [""]
    lines, cur, cur_w = [], [], 0.0
    for w in words:
        a = adv_fn(w)
        sp = adv_fn(" ") if cur else 0.0
        if cur and cur_w + sp + a > max_w:
            lines.append(" ".join(cur))
            cur, cur_w = [w], a
        else:
            cur.append(w)
            cur_w += sp + a
    if cur:
        lines.append(" ".join(cur))
    return lines


def _word_key(w: str) -> str:
    """runtime.js: ``w.toLowerCase().replace(/[^\\p{L}\\p{N}]/gu, '')``."""
    return "".join(ch for ch in w.lower() if ch.isalnum())


# --------------------------------------------------------------------------------------------------
# baked-sprite helpers (deterministic PNGs in out_dir/assets)
# --------------------------------------------------------------------------------------------------
def _save_pil(img, path: Path):
    img.save(path, optimize=False)


def _blob_sprite(low, colour, w: int, h: int, blur_px: float) -> str:
    """Radial-gradient(circle, colour 0%, transparent 65%) blurred like ``filter: blur(60px·U)``."""
    import numpy as np
    from PIL import Image
    key = ("blob", colour, w, h, round(blur_px, 2))
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot(xx - w / 2, yy - h / 2)
    r = np.hypot(w / 2, h / 2)                                  # circle() → farthest-corner
    alpha = np.clip(1 - d / (0.65 * r), 0, 1)
    cr, cg, cb, _ = _parse_colour(colour)
    if blur_px > 0:
        import cv2
        alpha = cv2.GaussianBlur(alpha, (0, 0), blur_px / 2)
    arr = np.dstack([np.full((h, w), cr * 255), np.full((h, w), cg * 255), np.full((h, w), cb * 255),
                     alpha * 255]).astype(np.uint8)
    rel = f"assets/blob-{len(low.assets):02d}.png"
    _save_pil(Image.fromarray(arr, "RGBA"), low.out_dir / rel)
    low.assets[key] = rel
    return rel


def _grid_sprite(low, line_colour, w: int, h: int, cell: float) -> str:
    """Repeating 1px gridlines masked by a radial ellipse (page.html .gridlines)."""
    import numpy as np
    from PIL import Image
    key = ("grid", line_colour, w, h, round(cell, 2))
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx, ny = (xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)
    d = np.hypot(nx, ny)
    mask = np.clip((0.75 - d) / (0.75 - 0.2), 0, 1)              # #000 20% → transparent 75%
    r, g, b, a = _parse_colour(line_colour)
    base = np.zeros((h, w, 4), np.float32)
    step = max(2, int(round(cell)))
    for x in range(0, w, step):
        base[:, x, :] = [r * 255, g * 255, b * 255, 1]
    for y in range(0, h, step):
        base[y, :, :] = [r * 255, g * 255, b * 255, 1]
    base[..., 3] = a * 255 * mask
    rel = f"assets/gridlines-{len(low.assets):02d}.png"
    _save_pil(Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGBA"), low.out_dir / rel)
    low.assets[key] = rel
    return rel


def _plate_sprite(low, w: int, h: int, radius: float, fill, border=None, border_w: float = 1.0) -> str:
    """A rounded plate (surface fill + hairline border), as .card/.m-pill CSS draws them."""
    key = ("plate", round(w), round(h), round(radius, 2), _to_hex8(fill),
           _to_hex8(border) if border else None, round(border_w, 2))
    if key in low.assets:
        return low.assets[key]
    from PIL import Image, ImageDraw
    w, h = max(1, round(w)), max(1, round(h))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fr, fg, fb, fa = _parse_colour(fill)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=min(radius, w / 2, h / 2),
                        fill=(round(fr * 255), round(fg * 255), round(fb * 255), round(fa * 255)))
    if border:
        br, bg_, bb, ba = _parse_colour(border)
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=min(radius, w / 2, h / 2),
                            outline=(round(br * 255), round(bg_ * 255), round(bb * 255), round(ba * 255)),
                            width=max(1, round(border_w)))
    rel = f"assets/plate-{len(low.assets):02d}.png"
    _save_pil(img, low.out_dir / rel)
    low.assets[key] = rel
    return rel


def _swatch_sprite(low, colour) -> str:
    key = ("swatch", _to_hex8(colour))
    if key in low.assets:
        return low.assets[key]
    from PIL import Image
    r, g, b, a = _parse_colour(colour)
    img = Image.new("RGBA", (8, 8), (round(r * 255), round(g * 255), round(b * 255), round(a * 255)))
    rel = f"assets/swatch-{len(low.assets):02d}.png"
    _save_pil(img, low.out_dir / rel)
    low.assets[key] = rel
    return rel


def _radial_sprite(low, colour, w: int, h: int, stop: float) -> str:
    """radial-gradient(circle, colour 0%, transparent stop%) — the .burst."""
    import numpy as np
    from PIL import Image
    key = ("radial", colour, w, h, round(stop, 3))
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot(xx - w / 2, yy - h / 2)
    r = np.hypot(w / 2, h / 2)
    alpha = np.clip(1 - d / (stop * r), 0, 1)
    cr, cg, cb, _ = _parse_colour(colour)
    arr = np.dstack([np.full((h, w), cr * 255), np.full((h, w), cg * 255), np.full((h, w), cb * 255),
                     alpha * 255]).astype(np.uint8)
    rel = f"assets/radial-{len(low.assets):02d}.png"
    _save_pil(Image.fromarray(arr, "RGBA"), low.out_dir / rel)
    low.assets[key] = rel
    return rel


def _scrim_sprite(low) -> str:
    """page.html .bgscrim: radial-gradient(ellipse at 50% 45%, rgba(0,0,0,.05), rgba(0,0,0,.45))."""
    import numpy as np
    from PIL import Image
    key = ("scrim", low.W, low.H)
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:low.H, 0:low.W].astype(np.float32)
    nx = (xx / max(1, low.W) - 0.5) / 0.5
    ny = (yy / max(1, low.H) - 0.45) / 0.55
    d = np.hypot(nx, ny) / math.sqrt(2.0)
    alpha = 0.05 + 0.40 * np.clip(d, 0, 1)
    arr = np.zeros((low.H, low.W, 4), np.float32)
    arr[..., 3] = alpha * 255
    rel = f"assets/scrim-{len(low.assets):02d}.png"
    _save_pil(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA"), low.out_dir / rel)
    low.assets[key] = rel
    return rel


def _icon_svg_payload(name: str, colour: str, stroke_width: float = 2.0) -> dict:
    """runtime.js icon(): 24x24 stroke glyph, currentColor resolved to a concrete hex."""
    return {"view_box": [0, 0, 24, 24], "paths": [{
        "d": ICONS.get(name) or ICONS["spark"], "stroke": _to_hex8(colour),
        "stroke_width": float(stroke_width), "line_cap": "round", "line_join": "round", "fill": "none"}]}


def _cursor_svg_payload() -> dict:
    """runtime.js CURSOR: 24x24 filled pointer with a dark outline."""
    return {"view_box": [0, 0, 24, 24], "paths": [{
        "d": CURSOR_PATH, "fill": "#ffffff", "stroke": "#111111", "stroke_width": 1.3,
        "line_cap": "butt", "line_join": "round"}]}


def _make_icon(b, eid, name, x, y, w, h, colour, *, group=None, stroke_width: float = 2.0,
               anchor=(0.5, 0.5), role="secondary"):
    e = b.el(eid, "svg", x, y, w, h, anchor=anchor, group=group, role=role)
    e.svg = _icon_svg_payload(name, colour, stroke_width)
    return e


def _copy_asset(low, uri, stem: str) -> str | None:
    """Copy a file:// URI or plain path into out_dir/assets; None (with a message) when missing."""
    if not uri:
        return None
    p = urlparse(str(uri))
    if p.scheme == "file":
        raw = unquote(p.path)
        if re.match(r"^/[A-Za-z]:", raw):          # file:///C:/… → C:/…
            raw = raw[1:]
        path = Path(raw)
    else:
        path = Path(str(uri))
    resolved = str(path.resolve())
    key = ("copy", resolved)
    if key in low.assets:
        return low.assets[key]
    try:
        data = path.read_bytes()
    except OSError:
        low.messages.append({"code": "asset_missing", "message": f"{stem} asset unreadable: {path.name}"})
        return None
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-") or "asset"
    rel = f"assets/{safe}-{len(low.assets):02d}{path.suffix.lower() or '.png'}"
    (low.out_dir / rel).write_bytes(data)
    low.assets[key] = rel
    return rel


# --------------------------------------------------------------------------------------------------
# element / group model
# --------------------------------------------------------------------------------------------------
class Group:
    """A shared transform layer (a card, a tilted grid, the shot camera): scale/translate about
    ``origin`` in scene px, additive rx/ry, multiplicative opacity — composed innermost."""

    def __init__(self, ox: float, oy: float, motion: dict | None = None):
        self.ox, self.oy = ox, oy
        self.motion = motion or {}
        self.ops = {"x": Ops(0.0), "y": Ops(0.0), "scale": Ops(1.0), "opacity": Ops(1.0),
                    "rx": Ops(0.0), "ry": Ops(0.0)}
        self.frame_overrides: dict[str, dict[int, float]] = {}

    def kf(self, prop, t0, dur, v0, v1, ease, immediate=True):
        self.ops[prop].from_to(t0, dur, v0, v1, _kf(ease, self.motion), immediate)

    def to(self, prop, t0, dur, v1, ease):
        self.ops[prop].to(t0, dur, v1, _kf(ease, self.motion))

    def override(self, prop, k: int, v: float):
        self.frame_overrides.setdefault(prop, {})[k] = v


class El:
    def __init__(self, ctx, eid: str, kind: str, x: float, y: float, w: float, h: float, *,
                 anchor=(0.5, 0.5), z: int | None = None, group: Group | None = None, role="secondary"):
        self.ctx, self.id, self.kind = ctx, eid, kind
        self.x, self.y, self.w, self.h = x, y, w, h
        self.anchor = anchor
        self.z = z if z is not None else (ctx.next_z() if ctx is not None else 0)
        self.group = group
        self.role = role
        self.text: str | None = None
        self.font: dict | None = None
        self.color: str | None = None
        self.tracking = 0.0
        self.texture: str | None = None
        self.text_steps: list[dict] | None = None
        self.shadow: list[dict] | None = None
        self.clip: dict | None = None
        self.base_opacity = 1.0
        self.base_scale = 1.0
        self.qc: dict | None = None
        self.parent: str | None = None
        self.bleed = False
        self.exempt_unsafe = False
        self.exempt_small = False
        self.exempt_seen = False
        self.blend: str | None = None
        self.backdrop_blur: float | None = None
        self.svg: dict | None = None
        self.style: dict | None = None
        self.tracking_ops: Ops | None = None
        self.filter_ops = {"blur": Ops(0.0), "brightness": Ops(1.0), "saturate": Ops(1.0)}
        self.overrides: dict[str, dict[int, float]] = {}
        self.filter_overrides: dict[str, dict[int, float]] = {}
        self.z_series: dict[int, int] | None = None
        self.ops = {p: Ops({"x": 0.0, "y": 0.0, "sx": 1.0, "sy": 1.0, "rot": 0.0, "skx": 0.0,
                            "opacity": 1.0, "rx": 0.0, "ry": 0.0}[p])
                    for p in ("x", "y", "sx", "sy", "rot", "skx", "opacity", "rx", "ry")}
        self.visible: tuple[int, int] | None = None
        if ctx is not None:
            ctx.elements.append(self)

    # -- GSAP-shaped helpers (times in the shot's local seconds, values: x/y deltas, absolute scale)
    def kf(self, prop, t0, dur, v0, v1, ease, immediate=True):
        self.ops[prop].from_to(t0, dur, v0, v1, _kf(ease, self.ctx.low.theme["motion"]) if self.ctx else _fn(ease), immediate)

    def to(self, prop, t0, dur, v1, ease=None):
        self.ops[prop].to(t0, dur, v1, _kf(ease, self.ctx.low.theme["motion"]) if self.ctx else _fn(ease))

    def set(self, prop, t0, v):
        self.ops[prop].set(t0, v)

    def override(self, prop, k: int, v: float):
        self.overrides.setdefault(prop, {})[k] = v

    def filter_kf(self, name, t0, dur, v0, v1, ease, immediate=True):
        self.filter_ops[name].from_to(t0, dur, v0, v1,
                                      _kf(ease, self.ctx.low.theme["motion"]) if self.ctx else _fn(ease), immediate)

    def filter_to(self, name, t0, dur, v1, ease=None):
        self.filter_ops[name].to(t0, dur, v1,
                                 _kf(ease, self.ctx.low.theme["motion"]) if self.ctx else _fn(ease))

    def filter_set(self, name, t0, v):
        self.filter_ops[name].set(t0, v)

    def filter_base(self, name, v):
        self.filter_ops[name].base = float(v)
        self.filter_ops[name].initial = float(v)

    def filter_frame(self, name, k: int, v: float):
        self.filter_overrides.setdefault(name, {})[k] = float(v)

    def z_frame(self, k: int, v: int):
        if self.z_series is None:
            self.z_series = {}
        self.z_series[int(k)] = int(v)

    def tracking_kf(self, t0, dur, v0, v1, ease, immediate=True):
        if self.tracking_ops is None:
            self.tracking_ops = Ops(0.0)
        self.tracking_ops.from_to(t0, dur, v0, v1,
                                  _kf(ease, self.ctx.low.theme["motion"]) if self.ctx else _fn(ease), immediate)

    def text_qc(self, size_px: float):
        copy = (self.text or "").strip()
        words = len(copy.split())
        self.qc = {"text": True, "words": words, "size_px": round(size_px, 1)}
        entry = {"id": self.id, "shot": self.ctx.sid, "words": words,
                 "size_px": round(size_px, 1), "copy": copy[:200]}
        if self.parent:
            entry["parent"] = self.parent
        if self.bleed:
            entry["bleed"] = True
        if self.exempt_unsafe:
            entry["exempt_unsafe"] = True
        if self.exempt_small:
            entry["exempt_small"] = True
        if self.exempt_seen:
            entry["exempt_seen"] = True
        self.ctx.low.qc.append(entry)


class ShotCtx:
    """One shot's lowering context: the runtime's ``c`` (t0/beat0/beat/dur/exit/ev) plus palette."""

    def __init__(self, low, i: int, s: dict):
        self.low, self.i, self.s = low, i, s
        self.sid = s.get("id") or f"shot{i}"
        self.show, self.hide = low.spans[i]
        self.t0 = self.show
        self.lead = max(0.0, s.get("lead") or 0.0)
        self.dur = s["start"] + s["dur"] - self.t0 + self.lead
        self.beat0 = s["start"] - self.t0 + self.lead
        self.beat = low.board.get("beat") or 0.5
        nxt = low.shots[i + 1] if i + 1 < len(low.shots) else None
        self.exit = bool(nxt) and (nxt.get("in") or "cut") == "cut"
        m = s.get("motion") or {}
        cs = m.get("camera_share") if isinstance(m, dict) else None
        self.drift_factor = (max(0.35, min(1.6, cs / 0.22))
                             if isinstance(cs, (int, float)) and math.isfinite(cs) else 1.0)
        self.cam = Group(low.W / 2, low.H / 2, low.theme["motion"])
        self.sec = low.sec_ops[i]
        self.iris = low.iris.get(i)
        self.elements: list[El] = []
        self._z = 0

    def pal(self) -> dict:
        """Effective colours for this shot: the stage theme plus the per-shot palette overrides
        (runtime.js build's ``pal`` CSS vars — falsy palette entries keep the stage value)."""
        low = self.low
        t = low.theme
        pal = self.s.get("theme")
        if pal is None:
            pal = low.shot_bgs[self.i % len(low.shot_bgs)] if low.shot_bgs else None
        if not isinstance(pal, dict):
            pal = {}
        photo = bool(low.theme.get("photo")) and bool((self.s.get("params") or {}).get("photo"))
        fg_default = "#ffffff" if photo else t["fg"]
        muted_default = "rgba(255,255,255,.78)" if photo else t["muted"]
        return {"bg": pal.get("bg") or None, "fg": pal.get("fg") or fg_default,
                "muted": pal.get("muted") or muted_default, "surface": pal.get("surface") or t["surface"],
                "line": pal.get("line") or t["line"],
                "primary": pal.get("primary") or pal.get("hl") or t["primary"],
                "accent": t["accent"], "transparent_bg": bool(pal.get("transparent_bg"))}

    def next_z(self) -> int:
        self._z += 1
        return 1000 * (self.i + 1) + self._z

    def ev(self, t: float, kind: str, gain_db=0, pan=0):
        """runtime.js:527 — c.ev: local times below the lead never fire; global t = t0 + t − lead."""
        if t >= self.lead:
            self.low.events.append({"t": round(self.t0 + t - self.lead, 4), "kind": kind,
                                    "gain_db": gain_db, "pan": pan, "shot": self.sid})

    def cased(self, s) -> str:
        return str(s).upper() if self.low.theme.get("case") == "upper" else str(s)

    def span_frames(self) -> tuple[int, int]:
        return self.low.span_frames(self.i)

    def local_at(self, k: int) -> float:
        return self.lead + (k / self.low.fps - self.t0)

    def drift(self, amt: float = 0.035, pan_scale: float = 1.0, dur: float | None = None):
        """runtime.js drift(): alternating glide, strength theme.drift × the shot's camera share."""
        low = self.low
        k = low.drift_k * self.drift_factor
        if k <= 0.05:
            return
        low.glide_dir = -low.glide_dir
        pan = low.W * 0.025 * k * pan_scale * (0.6 if low.portrait else 1)
        dur = self.dur if dur is None else float(dur)
        self.cam.kf("x", 0, dur, low.glide_dir * pan, -low.glide_dir * pan, "sine.inOut")
        self.cam.kf("y", 0, dur, low.H * 0.008 * k, -low.H * 0.008 * k, "sine.inOut")
        self.cam.kf("scale", 0, dur, 1.0, 1.0 + amt * max(1.0, k), "sine.inOut")

    def el(self, eid, kind, x, y, w, h, **kw) -> El:
        return El(self, eid, kind, x, y, w, h, **kw)

    def text_el(self, eid, x, y, w, h, text, family, weight, size, colour, *, anchor=(0.5, 0.5),
                tracking=0.0, group=None, role="text", parent: str | None = None,
                exempt_unsafe: bool = False, exempt_small: bool = False, exempt_seen: bool = False,
                bleed: bool = False) -> El:
        e = self.el(eid, "text", x, y, w, h, anchor=anchor, group=group, role=role)
        e.text = str(text)
        e.font = {"family_guess": family, "weight": int(weight), "size_px": round(size, 2)}
        e.color = _to_hex8(colour)
        e.tracking = float(tracking)
        e.parent = parent
        e.exempt_unsafe = exempt_unsafe
        e.exempt_small = exempt_small
        e.exempt_seen = exempt_seen
        e.bleed = bleed
        e.text_qc(size)
        return e

    def stack(self, children):
        """`.cam.center` flex column: children stacked with the 28U gap, centred in the frame.
        ``children``: list of (height, build(cx, cy))."""
        gap = 28 * self.low.U
        total = sum(h for h, _ in children) + gap * (len(children) - 1)
        y = (self.low.H - total) / 2
        for h, build in children:
            build(self.low.W / 2, y + h / 2)
            y += h + gap


def _set_inset_clip(e: El, pad_x_em: float, pad_top_em: float, pad_bottom_em: float,
                    size: float, slack_x: float = 0.0):
    """Stage-space inset clip around ``e``'s resting box (aes clips in canvas pixels, not element
    space), padded for CSS mask overflow and a margin for camera drift."""
    left = e.x - e.anchor[0] * e.w
    top = e.y - e.anchor[1] * e.h
    px, pt, pb = pad_x_em * size + slack_x, pad_top_em * size, pad_bottom_em * size
    e.clip = {"kind": "inset",
              "rect": [round(left - px, 2), round(top - pt, 2),
                       round(e.w + 2 * px, 2), round(e.h + pt + pb, 2)]}


def _move_el(e: El, dx: float, dy: float):
    """Shift a placed element (and its static stage-space inset clip) by (dx, dy)."""
    e.x += dx
    e.y += dy
    if e.clip and e.clip.get("kind") == "inset":
        r = e.clip["rect"]
        r[0] = round(r[0] + dx, 2)
        r[1] = round(r[1] + dy, 2)


# --------------------------------------------------------------------------------------------------
# word masks (runtime.js words()/revealWords()/hideWords() — title and headings)
# --------------------------------------------------------------------------------------------------
def _word_masks(b: ShotCtx, eid, lines, size, family, weight, colour, hl, line_h, *,
                reveal_t, reveal_dur=0.75, stagger=0.055, rot=4.0, tracking=-0.025,
                exit_t=None, uline_at=None) -> tuple[int, int]:
    """Per-word text elements with static inset clips + y/rot reveal (and optional exit/uline).
    Elements are placed relative to a block whose top-left is (0, 0); the caller shifts them."""
    sp = adv(" ", family, weight, size, tracking)
    hl_set = {w.lower() for w in hl}
    idx = 0
    first_hl = -1
    boxes = []
    for line in lines:
        words = [w for w in line.split() if w]
        widths = [adv(b.cased(w), family, weight, size, tracking) for w in words]
        boxes.append((words, widths, sum(widths) + sp * max(0, len(words) - 1)))
    y = 0.0
    for li, (words, widths, lw) in enumerate(boxes):
        x = -lw / 2
        for w, ww in zip(words, widths):
            is_hl = _word_key(w) in hl_set if hl_set else False
            if is_hl and first_hl < 0:
                first_hl = idx
            e = b.el(f"{eid}-w{idx}", "text", x, y, ww, line_h, anchor=(0.0, 0.0), role="text")
            e.text = b.cased(w)
            e.font = {"family_guess": family, "weight": int(weight), "size_px": round(size, 2)}
            e.color = _to_hex8(colour if not is_hl else b.pal()["primary"] or colour)
            e.tracking = float(tracking)
            e.text_qc(size)
            _set_inset_clip(e, 0.02, 0.08, 0.12, size, slack_x=0.06 * b.low.W)
            t = reveal_t + stagger * idx
            e.kf("y", t, reveal_dur, 1.15 * line_h, 0.0, "kfOut")
            if rot:
                e.kf("rot", t, reveal_dur, rot, 0.0, "kfOut")
            if exit_t is not None:
                e.to("y", exit_t + 0.025 * idx, 0.32, -1.15 * line_h, "kfIn")
            if is_hl and uline_at is not None:
                u = b.el(f"{eid}-u{idx}", "sprite", x, y + line_h - 0.095 * size, ww, 0.07 * size,
                         anchor=(0.0, 0.5), role="secondary")
                u.texture = _swatch_sprite(b.low, b.pal()["primary"] or colour)
                u.kf("sx", uline_at, 0.55, 0.0, 1.0, "kfOut")
            x += ww + sp
            idx += 1
        y += line_h
    return first_hl, idx


def _heading_lines(text, family, weight, size, W: float) -> list[str]:
    lines: list[str] = []
    for src in str(text or "").split("\n"):
        lines.extend(wrap(src, 0.86 * W, lambda t: adv(t, family, weight, size, -0.025)) or [""])
    return lines


def _first_hl_index(lines: list[str], hl: list[str]) -> int:
    hl_set = {w.lower() for w in hl}
    if not hl_set:
        return -1
    idx = 0
    for line in lines:
        for w in [w for w in line.split() if w]:
            if _word_key(w) in hl_set:
                return idx
            idx += 1
    return -1


def _heading(b: ShotCtx, eid, text, size, family, weight, colour, hl, reveal_t, reveal_dur=0.6,
             exit_t=None, uline_at=None) -> tuple[int, float]:
    """A `.words` heading wrapped at 86% width; returns (first_hl_index, block_height)."""
    W = b.low.W
    lines = _heading_lines(text, family, weight, size, W)
    line_h = size * 1.08
    before = len(b.elements)
    first_hl, _ = _word_masks(b, eid, lines, size, family, weight, colour, hl, line_h,
                              reveal_t=reveal_t, reveal_dur=reveal_dur, exit_t=exit_t,
                              uline_at=uline_at)
    return first_hl, len(lines) * line_h, before


# --------------------------------------------------------------------------------------------------
# templates (ports of runtime.js / shots_more.js; layout from page.html CSS arithmetic)
# --------------------------------------------------------------------------------------------------
def _tpl_title(b: ShotCtx, p: dict):
    low, W, U = b.low, b.low.W, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    children = []
    state = {"hl": -1}

    if p.get("kicker"):
        txt = b.cased(p["kicker"]).upper()
        k_size = 30 * U
        k_adv = adv(txt, fb, 600, k_size, 0.14)
        k_h = k_size * 1.2

        def build_k(_, cy, k_size=k_size, k_adv=k_adv, k_h=k_h, txt=txt):
            e = b.text_el(f"{b.sid}-kicker", W / 2, cy, k_adv, k_h, txt, fb, 600, k_size,
                          b.pal()["primary"] or low.theme["primary"], tracking=0.14)
            e.kf("opacity", 0.05, 0.5, 0.0, 1.0, "kfOut")
            e.kf("y", 0.05, 0.5, 20 * U, 0.0, "kfOut")

        children.append((k_h, build_k))

    size = 150 * U
    hl = [w for w in str(p.get("highlight") or "").split() if w]
    block_h = _head_block_size(b, p.get("text"), size, fh, hw)
    first_hl = _first_hl_index(_heading_lines(p.get("text"), fh, hw, size, W), hl)
    uline_t = 0.1 + 0.055 * first_hl + 0.35 if first_hl >= 0 else None

    def build_w(cx, cy, size=size, block_h=block_h, hl=hl, uline_t=uline_t):
        before = len(b.elements)
        first, _, _ = _heading(b, f"{b.sid}-h1", p.get("text"), size, fh, hw,
                               b.pal()["fg"] or low.theme["fg"], hl, reveal_t=0.1,
                               reveal_dur=0.75, exit_t=(b.dur - 0.36 if b.exit else None),
                               uline_at=uline_t)
        for e in b.elements[before:]:
            _move_el(e, W / 2, cy - block_h / 2)
        state["hl"] = first

    children.append((block_h, build_w))

    if p.get("sub"):
        size_s = 38 * U
        sub_lines = wrap(str(p["sub"]), 0.7 * W, lambda t: adv(t, fb, 400, size_s))
        sub_h = len(sub_lines) * size_s * 1.35

        def build_s(_, cy, size_s=size_s, sub_lines=sub_lines, sub_h=sub_h):
            lw = max(adv(ln, fb, 400, size_s) for ln in sub_lines)
            e = b.text_el(f"{b.sid}-sub", W / 2, cy - sub_h / 2, lw, sub_h, "\n".join(sub_lines), fb, 400, size_s,
                          b.pal()["muted"] or low.theme["muted"], anchor=(0.5, 0.0))
            e.kf("opacity", 0.45, 0.6, 0.0, 1.0, "kfOut")
            e.kf("y", 0.45, 0.6, 24 * U, 0.0, "kfOut")

        children.append((sub_h, build_s))

    b.stack(children)
    b.ev(0.08, "swoosh", -6)                      # runtime.js:101
    if state["hl"] >= 0:
        b.ev(0.1 + 0.055 * state["hl"] + 0.35, "pop", -8)   # runtime.js:104-106
    b.drift(0.035)


def _tpl_words(b: ShotCtx, p: dict):
    low, W = b.low, b.low.W
    fh, hw = low.theme["font_heading"], low.theme["heading_weight"]
    size = 150 * low.U
    line_h = size * 1.08
    words = [str(w) for w in (p.get("words") or [])]
    if not words:
        words = [""]
    n = len(words)
    step = b.dur / n
    prefix = b.cased(p.get("prefix") or "")
    prefix_adv = adv(prefix + "\u00a0", fh, hw, size, -0.03) if prefix else 0.0
    slot_w = max(len(w) for w in words) * 0.58 * size
    row_w = prefix_adv + slot_w
    x0, top = (W - row_w) / 2, (low.H - line_h) / 2
    if prefix:
        b.text_el(f"{b.sid}-pre", x0, top, prefix_adv, line_h, prefix + "\u00a0", fh, hw, size,
                  b.pal()["fg"] or low.theme["fg"], anchor=(0.0, 0.0), tracking=-0.03)
    for i, w in enumerate(words):
        last = i == n - 1
        e = b.text_el(f"{b.sid}-slot{i}", x0 + prefix_adv, top, slot_w, line_h, b.cased(w), fh, hw, size,
                      b.pal()["primary"] if last else b.pal()["fg"] or low.theme["fg"],
                      anchor=(0.0, 0.0), tracking=-0.03)
        _set_inset_clip(e, 0.02, 0.08, 0.12, size, slack_x=0.06 * W)
        e.kf("y", (0.02 if not i else i * step - 0.04), 0.45, 1.15 * line_h, 0.0, "kfOut")
        if not last:
            e.to("y", i * step + step - 0.12, 0.3, -1.15 * line_h, "kfIn")
        b.ev(i * step + 0.02, "pop" if last else "tick", -6)
    b.drift(0.05)


def _tpl_stat(b: ShotCtx, p: dict):
    low, W, U = b.low, b.low.W, b.low.U
    fh, hw = low.theme["font_heading"], low.theme["heading_weight"]
    size = 260 * U
    value = float(p.get("value") or 0)
    dec = 1 if "." in str(p.get("value")) else 0
    prefix, suffix = str(p.get("prefix") or ""), str(p.get("suffix") or "")

    def fmt(v: float) -> str:
        return prefix + f"{v:.{dec}f}" + suffix

    final = fmt(value)
    num_h, num_w = size, adv(final, fh, hw, size, -0.04)
    a, bb = b.span_frames()

    def build_num(_, cy):
        e = b.text_el(f"{b.sid}-num", W / 2, cy - num_h / 2, num_w, num_h, final, fh, hw, size,
                      b.pal()["fg"] or low.theme["fg"], anchor=(0.5, 0.0), tracking=-0.04)
        steps, prev = [], None
        for k in range(a, bb + 1):
            tau = b.local_at(k)
            u = (tau - 0.1) / 1.3
            if tau < 0.1:
                v = 0.0
            elif u >= 1.0:
                v = value
            else:
                v = value * _expo_out(u)
            txt = fmt(v)
            if txt != prev:
                steps.append({"t": float(k), "text": txt})
                prev = txt
        e.text_steps = steps or [{"t": float(a), "text": fmt(0)}]
        e.kf("sx", 0.05, 0.7, 0.7, 1.0, _back_out(1.6))
        e.kf("sy", 0.05, 0.7, 0.7, 1.0, _back_out(1.6))
        e.kf("opacity", 0.05, 0.7, 0.0, 1.0, _back_out(1.6))

    children = [("num", num_h, build_num)]
    label = str(p.get("label") or "")
    if label:
        size_l = 38 * U
        lab_lines = wrap(label, 0.7 * W, lambda t: adv(t, low.theme["font_body"], 400, size_l))
        lab_h = len(lab_lines) * size_l * 1.35

        def build_lab(_, cy):
            lw = max(adv(ln, low.theme["font_body"], 400, size_l) for ln in lab_lines)
            e = b.text_el(f"{b.sid}-lab", W / 2, cy - lab_h / 2, lw, lab_h, "\n".join(lab_lines),
                          low.theme["font_body"], 400, size_l, b.pal()["muted"] or low.theme["muted"],
                          anchor=(0.5, 0.0))
            e.kf("opacity", 0.5, 0.6, 0.0, 1.0, "kfOut")
            e.kf("y", 0.5, 0.6, 20 * U, 0.0, "kfOut")

        children.append(("lab", lab_h, build_lab))
    b.stack([(h, fn) for _, h, fn in children])
    for k in range(6):                     # runtime.js:224 tick cascade
        b.ev(0.1 + k * k * 0.03, "tick", -12 - k)
    b.ev(1.2, "pop", -6)
    b.drift(0.04)


def _tpl_features(b: ShotCtx, p: dict):
    low, W, U = b.low, b.low.W, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    children = []
    if p.get("title"):
        size = 84 * U
        block_h = _head_block_size(b, p["title"], size, fh, hw) + 8 * U       # .above margin-bottom 8U

        def build_head(cx, cy, size=size, block_h=block_h):
            before = len(b.elements)
            # runtime.js:196 calls words(cam, p.title, "h2 above") — no highlight argument
            _heading(b, f"{b.sid}-h2", p["title"], size, fh, hw, b.pal()["fg"] or low.theme["fg"],
                     [], reveal_t=0.0, reveal_dur=0.6)
            for e in b.elements[before:]:
                _move_el(e, W / 2, cy - block_h / 2)

        children.append((block_h, build_head))
    items = list(p.get("items") or [])[: 3 if low.portrait else 4]
    grid_h = 0.0
    if items:
        content_w, pad, icon = 380 * U, 34 * U, 60 * U
        border = 1.0
        card_w = content_w + 2 * pad + 2 * border             # CSS .card is content-box
        radius = low.theme["radius_px"]
        t_size, b_size = 34 * U, 22 * U
        cards = []
        for it in items:
            t_lines = wrap(str(it.get("title") or ""), content_w,
                           lambda t: adv(t, fh, hw, t_size, -0.01))
            b_lines = (wrap(str(it.get("body") or ""), content_w,
                           lambda t: adv(t, fb, 400, b_size))
                       if str(it.get("body") or "") else [])
            t_h = len(t_lines) * t_size * 1.15
            b_h = len(b_lines) * b_size * 1.4 if b_lines else 0.0
            cards.append(2 * border + pad + icon + 22 * U + t_h + 10 * U + b_h + pad)
        gap = 28 * U
        rows, cur, cur_w = [], [], 0.0
        for idx, h in enumerate(cards):
            add = card_w if not cur else card_w + gap
            if cur and cur_w + add > 0.9 * W:
                rows.append(cur)
                cur, cur_w = [idx], card_w
            else:
                cur.append(idx)
                cur_w += add
        if cur:
            rows.append(cur)
        grid_h = sum(max(cards[i] for i in row) for row in rows) + gap * (len(rows) - 1)

        def build_grid(cx, cy, rows=rows, cards=cards, card_w=card_w, content_w=content_w,
                       border=border, pad=pad, icon=icon, radius=radius, t_size=t_size,
                       b_size=b_size, grid_h=grid_h, gap=gap):
            y = cy - grid_h / 2
            for row in rows:
                row_h = max(cards[i] for i in row)
                row_w = len(row) * card_w + gap * (len(row) - 1)
                x = cx - row_w / 2
                for idx in row:
                    _build_card(b, idx, items[idx], x, y, card_w, row_h, pad, icon, radius,
                                0.26 + idx * 0.12, t_size, b_size, fh, fb, hw, border, content_w)
                    x += card_w + gap
                y += row_h + gap

        children.append((grid_h, build_grid))
    b.stack(children)
    for i in range(len(items)):             # runtime.js:208 panned pops (0.26 + i*0.12, master)
        b.ev(0.26 + i * 0.12 + 0.05, "pop", -9,
             (i / max(1, len(items) - 1) - 0.5) * 0.6)
    b.drift(0.025)


def _head_block_size(b: ShotCtx, text, size, family, weight) -> float:
    lines = _heading_lines(text, family, weight, size, b.low.W)
    return len(lines) * size * 1.08


def _build_card(b: ShotCtx, idx, it, x, y, card_w, card_h, pad, icon, radius, t, t_size, b_size,
                fh, fb, hw, border=1.0, content_w=None):
    low, U = b.low, b.low.U
    if content_w is None:
        content_w = card_w - 2 * pad - 2 * border
    ix, iy = x + border + pad, y + border + pad
    grp = Group(x + card_w / 2, y + card_h, low.theme["motion"])          # transform-origin: 50% 100%
    # ponytail: rx here tilts about the IR's stage centre, not the CSS card origin — pixel parity
    # for tilted cards lands with PR-A5's homography fit; values and timing are exact already.
    grp.kf("y", t, 0.75, 80 * U, 0.0, _back_out(1.3))
    grp.kf("opacity", t, 0.75, 0.0, 1.0, _back_out(1.3))
    grp.kf("rx", t, 0.75, -20.0, 0.0, _back_out(1.3))
    grp.kf("scale", t, 0.75, 0.93, 1.0, _back_out(1.3))
    tail = b.dur - t - 0.75
    if tail > 0:
        grp.to("y", t + 0.75, tail, -8 * U * (1 if idx % 2 else -1), "sine.inOut")
    plate = b.el(f"{b.sid}-c{idx}", "sprite", x, y, card_w, card_h, anchor=(0.0, 0.0), group=grp)
    plate.texture = _plate_sprite(low, card_w, card_h, radius, b.pal()["surface"] or low.theme["surface"],
                                  b.pal()["line"] or low.theme["line"])
    plate.shadow = [{"dx": 0.0, "dy": round(30 * U, 1), "blur": round(60 * U, 1), "spread": 0.0,
                     "color": "#000000", "inset": False, "opacity": 0.25}]
    tile = b.el(f"{b.sid}-c{idx}i", "sprite", ix, iy, icon, icon, anchor=(0.0, 0.0), group=grp)
    tile.texture = _plate_sprite(low, icon, icon, 16 * U, b.pal()["primary"] or low.theme["primary"])
    _make_icon(b, f"{b.sid}-c{idx}svg", it.get("icon") or "spark", ix + icon / 2, iy + icon / 2,
               icon * 0.55, icon * 0.55, "#ffffff", group=grp)
    t_lines = wrap(str(it.get("title") or ""), content_w, lambda s: adv(s, fh, hw, t_size, -0.01))
    t_h = len(t_lines) * t_size * 1.15
    tw = max(adv(ln, fh, hw, t_size, -0.01) for ln in t_lines)
    b.text_el(f"{b.sid}-c{idx}t", ix, iy + icon + 22 * U, tw, t_h, "\n".join(t_lines),
              fh, hw, t_size, b.pal()["fg"] or low.theme["fg"], anchor=(0.0, 0.0), tracking=-0.01,
              group=grp)
    body = str(it.get("body") or "")
    if body:
        b_lines = wrap(body, content_w, lambda s: adv(s, fb, 400, b_size))
        bh = len(b_lines) * b_size * 1.4
        bw = max(adv(ln, fb, 400, b_size) for ln in b_lines)
        b.text_el(f"{b.sid}-c{idx}b", ix, iy + icon + 22 * U + t_h + 10 * U, bw, bh,
                  "\n".join(b_lines), fb, 400, b_size, b.pal()["muted"] or low.theme["muted"],
                  anchor=(0.0, 0.0), group=grp)


def _tpl_flash(b: ShotCtx, p: dict):
    low, W, H, U, FPS = b.low, b.low.W, b.low.H, b.low.U, b.low.fps
    fh, hw = low.theme["font_heading"], low.theme["heading_weight"]
    mono = "JetBrains Mono"
    plate = b.el(f"{b.sid}-bg", "sprite", 0.0, 0.0, W, H, anchor=(0.0, 0.0))
    plate.texture = _swatch_sprite(low, b.pal()["bg"] or low.theme["bg"])
    items = [str(i) for i in (p.get("items") or []) if str(i)]
    items = items or [""]
    n = len(items)
    step = b.dur / n
    label = b.cased(p.get("label") or "NEW").upper()
    l_size = 25 * U
    l_h = l_size * 1.15
    l_adv = adv(label, mono, 600, l_size, 0.18)
    label_h = l_h + 2 * 12 * U
    label_w = l_adv + 2 * 22 * U
    gap = 28 * U if low.portrait else 44 * U

    def cjk(s: str) -> int:
        return sum(1 for ch in s if "\uac00" <= ch <= "\ud7a3" or "\u3000" <= ch <= "\u9fff")

    max_len = max(max(((len(s) - cjk(s)) + cjk(s) * 1.7 for s in items), default=0), 1)
    if low.portrait:
        fs = (86 if max_len <= 12 else 70 if max_len <= 18 else 58 if max_len <= 26 else 46) * U
    else:
        fs = (108 if max_len <= 12 else 92 if max_len <= 18 else 76 if max_len <= 26 else 62) * U
    items_h = fs * 1.25
    seg_h, seg_w = 4 * U, 46 * U
    right_h = items_h + 24 * U + seg_h
    if low.portrait:
        row_w, row_h = 0.82 * W, label_h + gap + 1 + gap + right_h
        x0, y0 = (W - row_w) / 2, (H - row_h) / 2
        pill_x, pill_y = x0, y0
        dv_x, dv_y, dv_w, dv_h = x0, y0 + label_h + gap, row_w, 1.0
        rx0, ry0 = x0, y0 + label_h + 2 * gap + 1
    else:
        row_w = min(1420 * U, 0.86 * W)
        row_h = max(label_h, right_h)
        x0, y0 = (W - row_w) / 2, (H - row_h) / 2
        pill_x, pill_y = x0, y0 + (row_h - label_h) / 2
        dv_x, dv_y, dv_w, dv_h = x0 + label_w + gap, y0, 1.0, row_h
        rx0, ry0 = x0 + label_w + 2 * gap, y0 + (row_h - right_h) / 2
    pill = b.el(f"{b.sid}-lp", "sprite", pill_x, pill_y, label_w, label_h, anchor=(0.0, 0.0))
    pill.texture = _plate_sprite(low, label_w, label_h, 999 * U, b.pal()["surface"] or low.theme["surface"],
                                 b.pal()["line"] or low.theme["line"])
    b.text_el(f"{b.sid}-lt", pill_x + 22 * U, pill_y + (label_h - l_h) / 2, l_adv, l_h, label, mono, 600,
              l_size, b.pal()["primary"] or low.theme["primary"], anchor=(0.0, 0.0), tracking=0.18)
    dv = b.el(f"{b.sid}-dv", "sprite", dv_x, dv_y, dv_w, dv_h, anchor=(0.0, 0.0))
    dv.texture = _swatch_sprite(low, b.pal()["line"] or low.theme["line"])
    for i, txt in enumerate(items):
        t = i * step
        off = (1 if not i % 2 else -1) * 12 * U
        e = b.text_el(f"{b.sid}-it{i}", rx0, ry0, adv(txt, fh, hw, fs, -0.03), items_h, txt, fh, hw, fs,
                      b.pal()["fg"] or low.theme["fg"], anchor=(0.0, 0.0), tracking=-0.03)
        if i:
            e.ops["opacity"].base = 0.0
            e.ops["opacity"].initial = 0.0
        e.set("opacity", t, 1.0)
        e.set("x", t, off)
        e.set("x", t + 1 / FPS, 0.0)
        if i < n - 1:
            e.set("opacity", t + step, 0.0)
            e.set("x", t + step, 0.0)
        b.ev(t, "tick", -9 if i else -12, 0)
    for i in range(n):
        t = i * step
        sx = rx0 + i * (seg_w + 8 * U)
        sy = ry0 + items_h + 24 * U
        seg = b.el(f"{b.sid}-sg{i}", "sprite", sx, sy, seg_w, seg_h, anchor=(0.0, 0.0))
        seg.texture = _swatch_sprite(low, b.pal()["line"] or low.theme["line"])
        fill = b.el(f"{b.sid}-sf{i}", "sprite", sx, sy + seg_h / 2, seg_w, seg_h, anchor=(0.0, 0.5))
        fill.texture = _swatch_sprite(low, b.pal()["primary"] or low.theme["primary"])
        fill.ops["sx"].base = 0.0
        fill.ops["sx"].initial = 0.0
        fill.set("sx", t, 1.0)
    b.drift(0.025)


def _tpl_typewriter(b: ShotCtx, p: dict):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, hw = low.theme["font_heading"], low.theme["heading_weight"]
    text = str(p.get("text") or "")
    cjk = sum(1 for ch in text if "\uac00" <= ch <= "\ud7a3" or "\u3000" <= ch <= "\u9fff")
    visual_len = max(1, (len(text) - cjk) + cjk * 1.85)
    length = max(1, len(text))
    n_chars = len(text)
    max_fs = (104 if low.portrait else 148) * U
    fs = min(max_fs, (W * 0.8) / (visual_len * 0.50))
    wrap_w = min(W * 0.84, fs * visual_len * 0.52)
    h = fs * 1.12
    x0, top = (W - wrap_w) / 2, (H - h) / 2
    tracking = -0.03
    start = 0.35
    avail = max(0.3, b.dur - start - 0.7)
    char_dur = min(max(avail / length, 0.015), 0.085)
    hl_text = str(p.get("highlight") or "").lower()
    hl_start = text.lower().find(hl_text) if hl_text else -1
    hl_words = {w.lower() for w in hl_text.split() if w}
    ranges = []
    if hl_start >= 0:
        ranges.append([hl_start, hl_start + len(hl_text)])
    for m in re.finditer(r"\S+", text):
        if _word_key(m.group(0)) in hl_words and hl_words:
            ranges.append([m.start(), m.end()])
    ranges.sort()
    merged: list[list[int]] = []
    for s0, s1 in ranges:
        if merged and s0 <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], s1)
        else:
            merged.append([s0, s1])

    def revealed(tau: float) -> int:
        if n_chars == 0 or tau < start:
            return 0
        return min(n_chars, max(0, int(round(min(float(n_chars), (tau - start) / char_dur)))))

    a, bb = b.span_frames()
    base = b.text_el(f"{b.sid}-tw", x0, top, wrap_w, h, text, fh, hw, fs,
                     b.pal()["fg"] or low.theme["fg"], anchor=(0.0, 0.0), tracking=tracking)
    steps, prev = [], -1
    for k in range(a, bb + 1):
        n = revealed(b.local_at(k))
        if n != prev:
            steps.append({"t": float(k), "text": text[:n]})
            prev = n
    base.text_steps = steps or [{"t": float(a), "text": ""}]
    for s0, s1 in merged:
        if s1 <= s0:
            continue
        sub = text[s0:s1]
        pre = adv(text[:s0], fh, hw, fs, tracking)
        e = b.text_el(f"{b.sid}-hl{s0}", x0 + pre, top, adv(sub, fh, hw, fs, tracking), h, sub, fh,
                      hw, fs, b.pal()["primary"] or low.theme["primary"], anchor=(0.0, 0.0),
                      tracking=tracking, parent=base.id)
        esteps, prev = [], -1
        for k in range(a, bb + 1):
            m = min(max(revealed(b.local_at(k)) - s0, 0), s1 - s0)
            if m != prev:
                esteps.append({"t": float(k), "text": sub[:m]})
                prev = m
        e.text_steps = esteps or [{"t": float(a), "text": ""}]
    # caret: steps forward per revealed character and blinks on 0.53s sets (shots_more.js blink)
    cw, ch = 0.075 * fs, 0.82 * fs
    caret = b.el(f"{b.sid}-caret", "sprite", x0, top + 0.15 * fs, cw, ch, anchor=(0.0, 0.0))
    # ponytail: the caret's vertical-align: -.1em is approximated by a fixed 0.15em top offset;
    # exact baseline-relative placement moves with the text_steps raster in PR-K2.
    caret.texture = _plate_sprite(low, cw, ch, 2 * U, b.pal()["primary"] or low.theme["primary"])
    caret.base_opacity = 0.0
    caret.set("opacity", 0.0, 1.0)
    tt, on = 0.0, True
    while tt + 0.53 < b.dur:
        tt += 0.53
        on = not on
        caret.set("opacity", tt, 1.0 if on else 0.0)
    caret.set("x", 0.0, 0.07 * fs)
    prev = -1
    for k in range(a, bb + 1):
        n = revealed(b.local_at(k))
        if n != prev:
            caret.set("x", b.local_at(k), adv(text[:n], fh, hw, fs, tracking) + 0.07 * fs)
            prev = n
    for i in range(2, n_chars, 3):          # shots_more.js:250 type cues
        b.ev(start + i * char_dur, "type", -10, 0)
    b.drift(0.05, 0.25)


def _tpl_logo(b: ShotCtx, p: dict):
    low, W, U = b.low, b.low.W, b.low.U
    fh, hw = low.theme["font_heading"], low.theme["heading_weight"]
    hit = max(0.3, b.beat0 + b.beat)        # runtime.js:376
    mark_rel = _copy_asset(low, p.get("logo") or "", "logo") if p.get("logo") else None
    mark_native = (1, 1)
    if mark_rel:
        try:
            from PIL import Image
            with Image.open(low.out_dir / mark_rel) as im:
                mark_native = (im.width, im.height)
        except Exception:   # noqa: BLE001
            mark_rel = None
    raw = b.cased(p.get("name") or "")
    cjk = sum(1 for ch in raw if "\uac00" <= ch <= "\ud7a3" or "\u3000" <= ch <= "\u9fff")
    vis_len = max(1, (len(raw) - cjk) + cjk * 1.65)
    show_name = not (mark_rel and p.get("wordmark")) and len(raw) > 0
    stacked = low.portrait and bool(mark_rel) and show_name and vis_len > 7
    max_lock_w = W * 0.78
    base_fs = (96 if low.portrait else 130) * U
    mark_budget = min(150 * U, W * 0.16) + 28 * U if (mark_rel and show_name and not stacked) else 0.0
    fit_fs = min(base_fs, max(40 * U, (max_lock_w - mark_budget) / (vis_len * 0.62))) \
        if show_name else base_fs
    tracking = -0.035
    mark_w = mark_h = 0.0
    if mark_rel:
        mh = min(150 * U, (W * 0.22) if stacked else fit_fs * 1.15)
        mw = W * (0.72 if p.get("wordmark") else 0.36)
        s = min(mh / max(1, mark_native[1]), mw / max(1, mark_native[0]))
        mark_w, mark_h = mark_native[0] * s, mark_native[1] * s
    name_adv = adv(raw, fh, hw, fit_fs, tracking) if show_name else 0.0
    gap = 0.0 if stacked else 30 * U
    lock_w = max(mark_w, (mark_w + gap + name_adv) if show_name else 0.0)
    if mark_rel and show_name and lock_w > max_lock_w:   # the scrollWidth fit (runtime.js:371-375)
        k = max_lock_w / max(1.0, lock_w)
        fit_fs *= k
        mark_w, mark_h = mark_w * k, mark_h * k
        name_adv = adv(raw, fh, hw, fit_fs, tracking)
    brand_h = fit_fs * 1.17 if show_name else 0.0
    lock_h = (mark_h + 22 * U + brand_h) if stacked else max(mark_h, brand_h)
    if not mark_rel and not show_name:
        lock_h = 0.0

    size = 400 * U
    burst = b.el(f"{b.sid}-burst", "sprite", W / 2, low.H / 2, size, size, anchor=(0.5, 0.5))
    burst.texture = _radial_sprite(low, b.pal()["primary"] or low.theme["primary"], round(size),
                                   round(size), 0.70)
    burst.kf("sx", hit, 1.1, 0.0, 4.0, _expo_out)
    burst.kf("sy", hit, 1.1, 0.0, 4.0, _expo_out)
    burst.kf("opacity", hit, 1.1, 0.9, 0.0, _expo_out)

    def build_lockup(cx, cy, lock_h=lock_h, mark_rel=mark_rel, stacked=stacked, mark_w=mark_w,
                     mark_h=mark_h, lock_w=lock_w, gap=gap, show_name=show_name, name_adv=name_adv,
                     brand_h=brand_h, raw=raw, fit_fs=fit_fs, tracking=tracking):
        top = cy - lock_h / 2
        if mark_rel:
            if stacked:
                mx, my = cx - mark_w / 2, top
            else:
                mx, my = cx - lock_w / 2, top + (lock_h - mark_h) / 2
            m = b.el(f"{b.sid}-mark", "sprite", mx + mark_w / 2, my + mark_h / 2, mark_w, mark_h,
                     anchor=(0.5, 0.5))
            m.texture = mark_rel
            a0 = max(0.0, b.beat0)
            span = max(0.15, hit - a0)
            m.kf("sx", a0, span, 0.72, 0.9, _pow_in(2))
            m.kf("sy", a0, span, 0.72, 0.9, _pow_in(2))
            m.kf("rot", a0, span, -18.0, -6.0, _pow_in(2))
            m.kf("opacity", a0, span, 0.85, 1.0, _pow_in(2))
            m.to("sx", hit, 0.7, 1.0, _back_out(2.2))
            m.to("sy", hit, 0.7, 1.0, _back_out(2.2))
            m.to("rot", hit, 0.7, 0.0, _back_out(2.2))
        if show_name:
            char_t = min(hit + 0.1, 0.55) if mark_rel else max(0.0, b.beat0)
            if stacked:
                bx, by = cx - name_adv / 2, top + mark_h + 22 * U
            else:
                bx = cx - lock_w / 2 + (mark_w + gap if mark_rel else 0.0)
                by = top + (lock_h - brand_h) / 2
            cum = 0.0
            for ci, chch in enumerate(raw):
                cadv = adv(chch, fh, hw, fit_fs, tracking)
                e = b.el(f"{b.sid}-ch{ci}", "text", bx + cum, by, cadv, brand_h, anchor=(0.0, 0.0),
                         role="text")
                e.text = chch if chch != " " else "\u00a0"
                e.font = {"family_guess": fh, "weight": int(hw), "size_px": round(fit_fs, 2)}
                e.color = _to_hex8(b.pal()["fg"] or low.theme["fg"])
                e.tracking = float(tracking)
                _set_inset_clip(e, 0.0, 0.05, 0.12, fit_fs, slack_x=0.06 * W)
                e.kf("y", char_t + 0.03 * ci, 0.55, brand_h, 0.0, "kfOut")
                e.kf("opacity", char_t + 0.03 * ci, 0.55, 0.0, 1.0, "kfOut")
                e.text_qc(fit_fs)
                cum += cadv

    children = []
    if lock_h > 0:
        children.append((lock_h, build_lockup))
    if p.get("tagline"):
        tag_size = 38 * U
        tag_lines = wrap(str(p["tagline"]), 0.7 * W,
                         lambda t: adv(t, low.theme["font_body"], 400, tag_size))
        tag_h = len(tag_lines) * tag_size * 1.35

        def build_tag(_, cy, tag_size=tag_size, tag_lines=tag_lines, tag_h=tag_h):
            lw = max(adv(ln, low.theme["font_body"], 400, tag_size) for ln in tag_lines)
            e = b.text_el(f"{b.sid}-tag", W / 2, cy - tag_h / 2, lw, tag_h, "\n".join(tag_lines),
                          low.theme["font_body"], 400, tag_size, b.pal()["muted"] or low.theme["muted"],
                          anchor=(0.5, 0.0))
            e.kf("opacity", hit + 0.55, 0.6, 0.0, 1.0, "kfOut")
            e.kf("y", hit + 0.55, 0.6, 20 * U, 0.0, "kfOut")

        children.append((tag_h, build_tag))
    cta = str(p.get("cta") or "") or str((low.board.get("product") or {}).get("url") or "") \
        .replace("https://", "").replace("http://", "").rstrip("/")
    if cta:
        cta_size = 30 * U
        cta_w = adv(cta, low.theme["font_body"], 600, cta_size) + 2 * 1.4 * cta_size
        cta_h = cta_size * 2.1

        def build_cta(_, cy, cta_size=cta_size, cta_w=cta_w, cta_h=cta_h, cta=cta):
            pill = b.el(f"{b.sid}-cp", "sprite", W / 2, cy, cta_w, cta_h, anchor=(0.5, 0.5))
            pill.texture = _plate_sprite(low, cta_w, cta_h, 99 * U, b.pal()["primary"] or low.theme["primary"])
            pill.kf("sx", hit + 0.85, 0.5, 0.6, 1.0, _back_out(2))
            pill.kf("sy", hit + 0.85, 0.5, 0.6, 1.0, _back_out(2))
            pill.kf("opacity", hit + 0.85, 0.5, 0.0, 1.0, _back_out(2))
            e = b.text_el(f"{b.sid}-ct", W / 2, cy - cta_h / 2 + (cta_h - cta_size * 1.15) / 2,
                          cta_w - 2 * 1.4 * cta_size, cta_size * 1.15, cta, low.theme["font_body"], 600,
                          cta_size, "#ffffff", anchor=(0.5, 0.0))
            e.kf("opacity", hit + 0.85, 0.5, 0.0, 1.0, _back_out(2))

        children.append((cta_h, build_cta))
    b.stack(children)
    b.ev(hit, "riser", -8)
    b.ev(hit, "impact", -2)
    b.ev(hit + 0.2, "shimmer", -12)
    if cta:
        b.ev(hit + 0.85, "blip", -10)
    b.drift(0.03)


def _tpl_grid(b: ShotCtx, p: dict):
    low, W, U = b.low, b.low.W, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    children = []
    if p.get("kicker"):
        txt = b.cased(p["kicker"]).upper()
        k_size = 30 * U
        k_adv = adv(txt, fb, 600, k_size, 0.14)
        k_h = k_size * 1.2

        def build_k(_, cy, k_size=k_size, k_adv=k_adv, k_h=k_h, txt=txt):
            e = b.text_el(f"{b.sid}-k", W / 2, cy, k_adv, k_h, txt, fb, 600, k_size,
                          b.pal()["primary"] or low.theme["primary"], tracking=0.14)
            e.kf("opacity", 0.02, 0.5, 0.0, 1.0, "kfOut")
            e.kf("y", 0.02, 0.5, 16 * U, 0.0, "kfOut")

        children.append((k_h, build_k))
    if p.get("title"):
        t_size = 84 * U
        hl = [w for w in str(p.get("highlight") or "").split() if w]
        t_block_h = _head_block_size(b, p["title"], t_size, fh, hw) + 10 * U

        def build_t(cx, cy, t_size=t_size, t_block_h=t_block_h, hl=hl):
            before = len(b.elements)
            _heading(b, f"{b.sid}-h2", p["title"], t_size, fh, hw, b.pal()["fg"] or low.theme["fg"], hl,
                     reveal_t=0.05, reveal_dur=0.6)
            for e in b.elements[before:]:
                _move_el(e, W / 2, cy - t_block_h / 2)

        children.append((t_block_h, build_t))
    raw = list(p.get("items") or [])[:12]
    items = [({"name": str(it)} if isinstance(it, str) else
              {"name": str(it.get("name") or it.get("title") or ""), "icon": it.get("icon")}) for it in raw]
    # master shots_more.js grid_reveal: at most 4 cards (3 portrait), panned pops at 0.12 + i*0.08
    for i in range(min(len(raw) if raw else 1, 3 if low.portrait else 4)):
        b.ev(0.08 + i * 0.08 + 0.04, "pop", -10, 0.25 if i % 2 else -0.25)
    if items:
        cols = max(1, len(items)) if len(items) <= 3 else (3 if (low.portrait or W <= 1200) else 4)
        rows = max(1, math.ceil(len(items) / cols))
        gap = (20 if low.portrait else 24) * U
        grid_w = min(1440 * U, (0.88 if low.portrait else 0.84) * W)
        cell_w = (grid_w - (cols - 1) * gap) / cols
        min_h = (128 if low.portrait else 112) * U
        p_size = (30 if low.portrait else 34) * U
        pills = []
        for it in items:
            name = it["name"]
            s = p_size
            if len(name) > 16:
                s = (24 if low.portrait else 26) * U
            elif len(name) > 11:
                s = (27 if low.portrait else 30) * U
            pills.append((name, s, adv(name, fh, 600, s, -0.01), max(min_h, s * 1.15 + 2 * 18 * U)))
        row_hs = [max(pz[3] for pz in pills[r * cols:(r + 1) * cols]) for r in range(rows)]
        grid_h = sum(row_hs) + gap * (rows - 1)
        centre_col, centre_row = (cols - 1) / 2, (rows - 1) / 2

        def build_grid(cx, cy):
            grp = Group(cx, cy, low.theme["motion"])   # .m-grid-wrap perspective origin ≈ the grid centre
            # ponytail: the grid tilt rides each pill as additive rx/ry (stage-centre perspective);
            # a per-pill homography fit is the PR-A5 upgrade if the parity gate ever demands it.
            grp.kf("rx", 0, 1.15, 16.0, 0.0, "kfOut")
            grp.kf("ry", 0, 1.15, -10.0, 0.0, "kfOut")
            grp.kf("scale", 0, 1.15, 0.94, 1.0, "kfOut")
            if b.dur > 1.4:
                grp.to("ry", 1.15, b.dur - 1.15, 2.5, "sine.inOut")
            y = cy - grid_h / 2
            for r in range(rows):
                x = cx - grid_w / 2
                for c in range(cols):
                    i = r * cols + c
                    if i >= len(pills):
                        break
                    name, s, na, ph = pills[i]
                    dist = math.hypot(c - centre_col, r - centre_row)
                    t = 0.18 + dist * 0.16
                    plate = b.el(f"{b.sid}-p{i}", "sprite", x + cell_w / 2, y + ph / 2, cell_w, ph,
                                 anchor=(0.5, 0.5), group=grp)
                    plate.texture = _plate_sprite(low, cell_w, ph, low.theme["radius_px"],
                                                  b.pal()["surface"] or low.theme["surface"],
                                                  b.pal()["line"] or low.theme["line"])
                    plate.shadow = [{"dx": 0.0, "dy": round(18 * U, 1), "blur": round(44 * U, 1),
                                     "spread": 0.0, "color": "#000000", "inset": False, "opacity": 0.22}]
                    plate.kf("sx", t, 0.55, 0.6, 1.0, _back_out(1.6))
                    plate.kf("sy", t, 0.55, 0.6, 1.0, _back_out(1.6))
                    plate.kf("opacity", t, 0.55, 0.0, 1.0, _back_out(1.6))
                    plate.kf("y", t, 0.55, 24 * U, 0.0, _back_out(1.6))
                    icon_name = items[i].get("icon")
                    icon_w = 30 * U if icon_name else 0.0
                    gap_icon = 14 * U if icon_name else 0.0
                    content_w = icon_w + gap_icon + na
                    left_x = x + (cell_w - content_w) / 2
                    if icon_name:
                        ie = _make_icon(b, f"{b.sid}-pi{i}", icon_name, left_x + icon_w / 2, y + ph / 2,
                                        icon_w, icon_w, b.pal()["primary"] or low.theme["primary"],
                                        group=grp)
                        ie.kf("sx", t, 0.55, 0.6, 1.0, _back_out(1.6))
                        ie.kf("sy", t, 0.55, 0.6, 1.0, _back_out(1.6))
                        ie.kf("opacity", t, 0.55, 0.0, 1.0, _back_out(1.6))
                        ie.kf("y", t, 0.55, 24 * U, 0.0, _back_out(1.6))
                    te = b.text_el(f"{b.sid}-pt{i}", left_x + icon_w + gap_icon + na / 2, y + ph / 2, na, s * 1.15, name, fh,
                                   600, s, b.pal()["fg"] or low.theme["fg"], anchor=(0.5, 0.5),
                                   tracking=-0.01, group=grp)
                    te.kf("sx", t, 0.55, 0.6, 1.0, _back_out(1.6))
                    te.kf("sy", t, 0.55, 0.6, 1.0, _back_out(1.6))
                    te.kf("opacity", t, 0.55, 0.0, 1.0, _back_out(1.6))
                    te.kf("y", t, 0.55, 24 * U, 0.0, _back_out(1.6))
                    x += cell_w + gap
                y += row_hs[r] + gap

        children.append((grid_h, build_grid))
    b.stack(children)
    b.drift(0.025)


def _fallback_title_params(p: dict, product: dict) -> dict:
    text = p.get("text") or p.get("title") or p.get("headline") or p.get("label") or p.get("name") \
        or (product.get("name") or "")
    return {"kicker": p.get("kicker") or (product.get("name") or None),
            "text": text or "Untitled", "highlight": p.get("highlight"),
            "sub": p.get("sub") or p.get("body") or p.get("tagline") or None}


TEMPLATES = {"title": _tpl_title, "words": _tpl_words, "stat": _tpl_stat, "features": _tpl_features,
             "flash": _tpl_flash, "typewriter_hero": _tpl_typewriter, "logo": _tpl_logo,
             "grid_reveal": _tpl_grid}

_TIER23_TEMPLATES: dict | None = None


def _all_templates() -> dict:
    """Merge Tier-2/3 templates lazily: those modules import this one for its helpers, so a
    module-level import here would be circular."""
    global _TIER23_TEMPLATES
    if _TIER23_TEMPLATES is None:
        from . import lower_tier2, lower_tier3
        _TIER23_TEMPLATES = {**lower_tier2.TEMPLATES, **lower_tier3.TEMPLATES}
    return {**TEMPLATES, **_TIER23_TEMPLATES}


# --------------------------------------------------------------------------------------------------
# transitions (runtime.js TRANS, verbatim; cues carry no shot tag — they use the global ev())
# --------------------------------------------------------------------------------------------------
def _transitions(low):
    """Reproduces master runtime.js computeSpans/scheduleTransition: spans + section tweens +
    transition cues (collected in ``trans_events``; the runtime schedules transitions after all shots,
    so ``run`` appends them after the shot cues)."""
    n = len(low.shots)
    low.spans = [[0.0, low.duration + 1.0] for _ in low.shots]
    for i in range(1, n):
        s = low.shots[i]
        t_in = s.get("in")
        cont = s.get("continuity") or {}
        mode = cont.get("mode") or ""
        td = 0.0 if t_in == "cut" else (s["td"] if s.get("td") is not None else 0.3)
        if t_in == "cut" and mode in ("portal_zoom", "shared_morph", "object_morph"):
            td = float(cont.get("bridge_s") or 0.22)
        t = max(0.02, float(s["start"]) - td)
        d = td
        kind = t_in if t_in in ("cut", "fade", "whip", "zoom", "slide", "iris", "panel") else "cut"
        if kind == "cut":
            low.trans_events.append({"t": round(float(s["start"]), 4), "kind": "tick", "gain_db": -16, "pan": 0})
            show = hide = float(s["start"])
            if td > 0:
                show, hide = t + td * 0.48, t + td
        elif kind == "fade":
            if i >= 1:
                low.sec_ops[i - 1]["opacity"].from_to(t, d * 0.45, 1.0, 0.0, _ease("power1.in"), False)
            low.sec_ops[i]["opacity"].from_to(t + d * 0.38, d * 0.62, 0.0, 1.0, _ease("power1.out"), False)
            show, hide = t + d * 0.38, t + d
        elif kind == "whip":
            axis_y = s.get("dir") in ("up", "down")
            span = low.H if axis_y else low.W
            sign = 1.0 if s.get("dir") in ("right", "down") else -1.0
            ax = "y" if axis_y else "x"
            if i >= 1:
                low.sec_ops[i - 1][ax].from_to(t, d, 0.0, sign * span, _ease("power2.in"), False)
            low.sec_ops[i][ax].from_to(t + d * 0.52, d * 1.6, -sign * span, 0.0, _ease("power3.out"), False)
            low.trans_events.append({"t": round(t + d * 0.55, 4), "kind": "whoosh", "gain_db": -3, "pan": 0})
            show, hide = t + d * 0.52, t + d
        elif kind == "zoom":
            zoom_out = s.get("dir") == "out"
            if i >= 1:
                low.sec_ops[i - 1]["scale"].from_to(t, d, 1.0, 0.58 if zoom_out else 1.8,
                                                    _ease("power3.in"), False)
                low.sec_ops[i - 1]["opacity"].from_to(t, d, 1.0, 0.0, _ease("power3.in"), False)
            low.sec_ops[i]["scale"].from_to(t + d * 0.55, d * 1.4, 1.5 if zoom_out else 0.6, 1.0,
                                            _ease("power3.out"), False)
            low.sec_ops[i]["opacity"].from_to(t + d * 0.55, d * 1.4, 0.0, 1.0, _ease("power3.out"), False)
            low.trans_events.append({"t": round(t + d * 0.55, 4), "kind": "swoosh", "gain_db": -4, "pan": 0})
            show, hide = t + d * 0.55, t + d
        elif kind == "slide":
            if s.get("dir") in ("left", "right"):
                sg = 1.0 if s.get("dir") == "right" else -1.0
                if i >= 1:
                    low.sec_ops[i - 1]["x"].from_to(t, d, 0.0, sg * low.W * 0.25, _ease("power3.in"), False)
                    low.sec_ops[i - 1]["opacity"].from_to(t, d, 1.0, 0.0, _ease("power3.in"), False)
                low.sec_ops[i]["x"].from_to(t + d * 0.3, d * 1.5, -sg * low.W, 0.0, _ease("power4.out"), False)
            else:
                sg = 1.0 if s.get("dir") == "down" else -1.0
                if i >= 1:
                    low.sec_ops[i - 1]["y"].from_to(t, d, 0.0, sg * low.H * 0.25, _ease("power3.in"), False)
                    low.sec_ops[i - 1]["opacity"].from_to(t, d, 1.0, 0.0, _ease("power3.in"), False)
                low.sec_ops[i]["y"].from_to(t + d * 0.3, d * 1.5, -sg * low.H, 0.0, _ease("power4.out"), False)
            low.trans_events.append({"t": round(t + d * 0.3, 4), "kind": "swoosh", "gain_db": -5, "pan": 0})
            show, hide = t + d * 0.3, t + d
        elif kind == "iris":
            low.iris[i] = (t, 2.0 * d)
            low.trans_events.append({"t": round(t + 0.1, 4), "kind": "swoosh", "gain_db": -6, "pan": 0})
            show, hide = t, t + 2.0 * d
        else:  # panel
            low.panels.append((t, d))
            low.trans_events.append({"t": round(t + d, 4), "kind": "whoosh", "gain_db": -4, "pan": 0})
            show, hide = t + d, t + d
        low.spans[i][0] = show
        low.spans[i - 1][1] = hide


# --------------------------------------------------------------------------------------------------
# simplification
# --------------------------------------------------------------------------------------------------
def _simplify(vs: list[float], eps: float) -> list[int]:
    """Douglas–Peucker keep-set over a uniform frame series (first/last always kept)."""
    n = len(vs)
    if n <= 2:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, c = stack.pop()
        v0, v1 = vs[a], vs[c]
        dx = c - a
        worst, wi = -1.0, -1
        for k in range(a + 1, c):
            d = abs(vs[k] - (v0 + (v1 - v0) * ((k - a) / dx))) if dx else abs(vs[k] - v0)
            if d > worst:
                worst, wi = d, k
        if worst > eps and wi > 0:
            keep[wi] = True
            stack.append((a, wi))
            stack.append((wi, c))
    return [k for k in range(n) if keep[k]]


_EPS = {"x": 0.04, "y": 0.04, "sx": 3e-5, "sy": 3e-5, "rot": 0.008, "skx": 0.008,
        "opacity": 8e-4, "rx": 0.008, "ry": 0.008}
_RND = {"x": 3, "y": 3, "sx": 6, "sy": 6, "rot": 4, "skx": 4, "opacity": 4, "rx": 4, "ry": 4}


# --------------------------------------------------------------------------------------------------
# the lowerer
# --------------------------------------------------------------------------------------------------
class _Lower:
    def __init__(self, board: dict, out_dir: Path):
        self.board = board
        self.out_dir = Path(out_dir)
        self.shots = list(board.get("shots") or [])
        W, H = board["size"]
        self.W, self.H = int(W), int(H)
        self.portrait = self.H > self.W
        self.fps = float(board.get("fps", 30) or 30)
        self.duration = float(board.get("duration") or 0.0)
        self.frames = max(1, int(round(self.duration * self.fps)))
        self.U = round(min(W, H) / 1080.0 * (1.3 if self.portrait else 1.0), 4)
        t = dict(board.get("theme") or {})
        bg = t.get("bg") or "#0d0d0d"
        dark = _lum(bg) < 0.5
        self.theme = {
            "bg": bg, "fg": t.get("fg") or "#f5f6f7",
            "muted": t.get("muted") or _rgba_hex(t.get("fg") or "#f5f6f7", 0.62),
            "primary": t.get("primary") or "#5b6cff",
            "accent": t.get("accent") or t.get("primary") or "#5b6cff",
            "surface": t.get("surface") or (_rgba_hex("#ffffff", 0.06) if dark else "#ffffff"),
            "line": t.get("line") or _rgba_hex(t.get("fg") or "#f5f6f7", 0.12),
            "radius_px": float(t.get("radius", 18) or 18) * self.U,
            "font_heading": _resolve_family(t.get("font_heading") or "Inter"),
            "font_body": _resolve_family(t.get("font_body") or "Inter"),
            "heading_weight": int(t.get("heading_weight", 700) or 700),
            "case": t.get("case"),
            "background": t.get("background"),
            "grain": float(t.get("grain") or 0.0),
            "vignette": float(t.get("vignette", 0.35 if dark else 0.08) or 0.0),
            "blob_opacity": float(t.get("blob_opacity", 0.28) or 0.0),
            "drift": t.get("drift") if t.get("drift") is not None else 1.0,
            "blobs": t.get("blobs"),
            "photo": t.get("photo"),
            "motion": t.get("motion") or {},
        }
        self.shot_bgs = t.get("shot_bgs") or None
        self.drift_k = self.theme["drift"] if isinstance(self.theme["drift"], (int, float)) else 1.0
        self.glide_dir = 1.0
        self.events: list[dict] = []
        self.trans_events: list[dict] = []
        self.messages: list[dict] = []
        self.qc: list[dict] = []
        self.assets: dict[tuple, str] = {}
        self.img_cache: dict = {}
        self.spans: list[list[float]] = []
        self.sec_ops = [{"x": Ops(0.0), "y": Ops(0.0), "scale": Ops(1.0), "opacity": Ops(1.0)}
                        for _ in self.shots]
        self.iris: dict[int, tuple[float, float]] = {}
        self.panels: list[tuple[float, float]] = []

    # ---- stage globals ------------------------------------------------------------------------
    def span_frames(self, i: int) -> tuple[int, int]:
        """Inclusive frame range a shot's section is on screen ([show, hide) in time)."""
        show, hide = self.spans[i]
        a = min(max(0, math.ceil(show * self.fps - 1e-9)), max(0, self.frames - 2))
        b = min(self.frames - 1, math.ceil(hide * self.fps - 1e-9) - 1)
        b = max(b, a + 1)
        b = min(b, self.frames - 1)
        a = min(a, b - 1)
        return a, b

    def stage_elements(self) -> list[El]:
        """Background blobs / gridlines (runtime.js:455-464): pre-baked sprites, sine drift."""
        out = []
        t = self.theme
        if t["background"] in ("mesh", "grid"):
            cols = t["blobs"] or [t["primary"], t["accent"] or t["primary"], t["primary"]]
            bw, bh = 0.7 * self.W, 0.9 * self.H
            from_p = ([-30, 40, 10], [-20, 10, 50])
            to_p = ([20, -10, -30], [10, -30, 0])
            nb = min(3, len(cols)) if not isinstance(cols, list) else len(cols)
            for i in range(nb):
                col = cols[i]
                rel = _blob_sprite(self, col, round(bw), round(bh), 60 * self.U)
                e = El(None, f"bg-blob{i}", "sprite", 0.25 * self.W, 0.2 * self.H, bw, bh,
                       anchor=(0.0, 0.0), z=-100 - (nb - i))
                e.texture = rel
                e.base_opacity = t["blob_opacity"]
                e.ops["x"].from_to(0, self.duration, from_p[0][i % 3] / 100 * bw,
                                   to_p[0][i % 3] / 100 * bw, _sine_inout)
                e.ops["y"].from_to(0, self.duration, from_p[1][i % 3] / 100 * bh,
                                   to_p[1][i % 3] / 100 * bh, _sine_inout)
                e.visible = (0, self.frames - 1)
                out.append(e)
            if t["background"] == "grid":
                rel = _grid_sprite(self, t["line"], self.W, self.H, 96 * self.U)
                e = El(None, "bg-gridlines", "sprite", 0.0, 0.0, self.W, self.H,
                       anchor=(0.0, 0.0), z=-100)
                e.texture = rel
                e.visible = (0, self.frames - 1)
                out.append(e)
        return out

    def panel_elements(self) -> list[dict]:
        """Full-frame brand panels (TRANS.panel): scaleX 0→1 (origin left) then 1→0 (origin
        right), emulated as sx + a compensating x track about the left-anchored element."""
        out: list[dict] = []
        for idx, (t, d) in enumerate(self.panels):
            a = min(max(0, math.ceil(t * self.fps - 1e-9)), max(0, self.frames - 2))
            b = min(self.frames - 1, math.ceil((t + 2.2 * d) * self.fps - 1e-9) - 1)
            b = max(b, a + 1)
            xs, offs = [], []
            for k in range(a, b + 1):
                tau = k / self.fps
                if tau <= t + d:
                    u = min(max((tau - t) / max(1e-9, d), 0.0), 1.0)
                    xs.append(_pow_in(3)(u))
                    offs.append(0.0)
                else:
                    u = min(max((tau - t - d) / max(1e-9, 1.2 * d), 0.0), 1.0)
                    s = 1.0 - _pow_out(3)(u)
                    xs.append(s)
                    offs.append(self.W * (1.0 - s))
            sk = _simplify(xs, _EPS["sx"])
            ok = _simplify(offs, _EPS["x"])
            z = max(50000, 1000 * (len(self.shots) + 2) + idx)
            out.append({"id": f"panel-{idx}", "kind": "sprite", "role": "secondary",
                        "canonical": {"width": float(self.W), "height": float(self.H),
                                      "anchor": [0.0, 0.0],
                                      "texture": _swatch_sprite(self, self.theme["primary"])},
                        "visible": [a, b], "z": {"keys": [{"t": 0, "v": z}]},
                        "tracks": {
                            "sx": {"keys": [{"t": a + ki, "v": round(xs[ki], 6)} for ki in sk]},
                            "x": {"keys": [{"t": a + ki, "v": round(offs[ki], 3)} for ki in ok]}}})
        return out

    # ---- per-frame composition ----------------------------------------------------------------
    def _sec_state(self, i: int, tau: float):
        o = self.sec_ops[i]
        k = o["scale"].value(tau)
        cx, cy = self.W / 2, self.H / 2
        return k, o["x"].value(tau) + cx * (1 - k), o["y"].value(tau) + cy * (1 - k), o["opacity"].value(tau)

    def _grp_state(self, grp: Group, loc: float, k: int | None = None):
        def val(prop, default):
            if k is not None:
                m = grp.frame_overrides.get(prop)
                if m is not None and k in m:
                    return m[k]
            return grp.ops[prop].value(loc)

        ks = val("scale", 1.0)
        return (ks, grp.ox * (1 - ks) + val("x", 0.0), grp.oy * (1 - ks) + val("y", 0.0),
                val("opacity", 1.0), val("rx", 0.0), val("ry", 0.0))

    def _photo_ground(self, ctx: ShotCtx):
        """runtime.js:492-497: licensed photo ground with a slow push and a radial scrim."""
        photo = self.theme.get("photo")
        if not photo:
            return
        rel = _copy_asset(self, photo, "photo")
        if not rel:
            return
        W, H = self.W, self.H
        aspect = W / max(1, H)
        try:
            from PIL import Image
            with Image.open(self.out_dir / rel) as im:
                if im.height > 0:
                    aspect = im.width / im.height
        except Exception:   # noqa: BLE001
            pass
        if aspect > W / max(1, H):
            disp_h, disp_w = float(H), H * aspect
        else:
            disp_w, disp_h = float(W), W / max(1e-6, aspect)
        top = (H - disp_h) / 2
        ay = (0.6 * H - top) / max(1e-6, disp_h)
        e = ctx.el(f"{ctx.sid}-bgphoto", "sprite", 0.5 * W, 0.6 * H, disp_w, disp_h,
                   anchor=(0.5, ay), role="background")
        e.texture = rel
        s = ctx.s
        g0 = max(0.0, float(s["start"]) - 0.5)
        tloc = g0 - ctx.t0 + ctx.lead
        dur = float(s["dur"]) + 1.0
        e.kf("sx", tloc, dur, 1.12, 1.0, "sine.out")
        e.kf("sy", tloc, dur, 1.12, 1.0, "sine.out")
        scrim = ctx.el(f"{ctx.sid}-bgscrim", "sprite", 0.0, 0.0, W, H, anchor=(0.0, 0.0),
                       role="background")
        scrim.texture = _scrim_sprite(self)

    def _emit(self, e: El, ctx: ShotCtx | None) -> dict:
        if e.visible is not None:
            a, b = e.visible
        elif ctx is not None:
            a, b = self.span_frames(ctx.i)
        else:
            a, b = 0, self.frames - 1
        a = min(max(0, a), max(0, self.frames - 2))
        b = min(max(b, a + 1), self.frames - 1)
        frames = list(range(a, b + 1))
        vals: dict[str, list[float]] = {p: [] for p in ("x", "y", "sx", "sy", "opacity")}
        extra = [p for p in ("rot", "skx", "rx", "ry") if e.ops[p].ops or e.overrides.get(p)]
        grp = e.group

        def has(p):
            if p in extra or e.overrides.get(p):
                return True
            if grp is not None:
                return bool(grp.ops[p].ops) or bool(grp.frame_overrides.get(p))
            return False

        for k in frames:
            tau = k / self.fps

            def ev(prop, loc=None):
                m = e.overrides.get(prop)
                if m is not None and k in m:
                    return m[k]
                return e.ops[prop].value(loc if loc is not None else tau)

            if ctx is not None:
                loc = ctx.local_at(k)
                ks, bsx, bsy, op_s = self._sec_state(ctx.i, tau)
                kc = ctx.cam.ops["scale"].value(loc)
                bcx = ctx.cam.ops["x"].value(loc) + (self.W / 2) * (1 - kc)
                bcy = ctx.cam.ops["y"].value(loc) + (self.H / 2) * (1 - kc)
                el_x = e.x + ev("x", loc)
                el_y = e.y + ev("y", loc)
                sx = e.base_scale * ev("sx", loc)
                sy = e.base_scale * ev("sy", loc)
                op = e.base_opacity * ev("opacity", loc)
                if e.group is not None:
                    gk, gbx, gby, gop, grx, gry = self._grp_state(e.group, loc, k)
                    kt = ks * kc * gk
                    bx = ks * (kc * gbx + bcx) + bsx
                    by = ks * (kc * gby + bcy) + bsy
                    vals["x"].append(kt * el_x + bx)
                    vals["y"].append(kt * el_y + by)
                    vals["sx"].append(kt * sx)
                    vals["sy"].append(kt * sy)
                    vals["opacity"].append(op_s * gop * op)
                    if has("rx"):
                        vals.setdefault("rx", []).append(grx + ev("rx", loc))
                    if has("ry"):
                        vals.setdefault("ry", []).append(gry + ev("ry", loc))
                    for p in ("rot", "skx"):
                        if p in extra:
                            vals.setdefault(p, []).append(ev(p, loc))
                else:
                    kt = ks * kc
                    bx = ks * bcx + bsx
                    by = ks * bcy + bsy
                    vals["x"].append(kt * el_x + bx)
                    vals["y"].append(kt * el_y + by)
                    vals["sx"].append(kt * sx)
                    vals["sy"].append(kt * sy)
                    vals["opacity"].append(op_s * op)
                    for p in ("rot", "skx", "rx", "ry"):
                        if p in extra:
                            vals.setdefault(p, []).append(ev(p, loc))
            else:
                vals["x"].append(e.x + ev("x"))
                vals["y"].append(e.y + ev("y"))
                vals["sx"].append(e.base_scale * ev("sx"))
                vals["sy"].append(e.base_scale * ev("sy"))
                vals["opacity"].append(e.base_opacity * ev("opacity"))
                for p in extra:
                    vals.setdefault(p, []).append(ev(p))
        tracks = {}
        for p, series in vals.items():
            if p in ("sx", "sy") and all(abs(v - 1.0) <= 1e-9 for v in series):
                continue
            if p == "opacity" and all(abs(v - 1.0) <= 1e-9 for v in series):
                continue
            keep = _simplify(series, _EPS.get(p, 0.01))
            rnd = _RND.get(p, 3)
            tracks[p] = {"keys": [{"t": frames[ki], "v": round(series[ki], rnd)} for ki in keep]}
        canon = {"width": round(e.w, 2), "height": round(e.h, 2),
                 "anchor": [round(e.anchor[0], 6), round(e.anchor[1], 6)]}
        if e.texture:
            canon["texture"] = e.texture
        if e.text is not None:
            canon["text"] = e.text
            if e.font:
                canon["font"] = e.font
            if e.color:
                canon["color"] = e.color
        if e.tracking_ops is not None and e.tracking_ops.ops:
            series = []
            for k in frames:
                loc = ctx.local_at(k) if ctx is not None else k / self.fps
                series.append(e.tracking_ops.value(loc))
            keep = _simplify(series, 1e-4)
            canon["tracking"] = {"keys": [{"t": frames[ki], "v": round(series[ki], 6)} for ki in keep]}
        elif e.tracking:
            canon["tracking"] = {"keys": [{"t": 0, "v": float(e.tracking)}]}
        if e.text_steps:
            canon["text_steps"] = e.text_steps
        if e.style:
            canon["style"] = e.style
        if e.z_series:
            zkeys, prev = [], None
            for k in sorted(e.z_series):
                v = int(e.z_series[k])
                if v != prev:
                    zkeys.append({"t": int(k), "v": v})
                    prev = v
            z_track = {"keys": zkeys or [{"t": 0, "v": int(e.z)}]}
        else:
            z_track = {"keys": [{"t": 0, "v": int(e.z)}]}
        out = {"id": e.id, "kind": e.kind, "role": e.role, "canonical": canon,
               "visible": [int(a), int(b)], "tracks": tracks, "z": z_track}
        if e.shadow:
            out["shadow"] = e.shadow
        if e.clip:
            out["clip"] = e.clip
        if e.svg is not None:
            out["svg"] = e.svg
        if e.blend and e.blend != "normal":
            out["blend"] = e.blend
        if e.backdrop_blur is not None and e.backdrop_blur > 0:
            out["backdrop_blur"] = round(float(e.backdrop_blur), 3)
        filt = {}
        for name in ("blur", "brightness", "saturate"):
            default = 0.0 if name == "blur" else 1.0
            series = []
            for k in frames:
                m = e.filter_overrides.get(name)
                if m is not None and k in m:
                    v = m[k]
                else:
                    loc = ctx.local_at(k) if ctx is not None else k / self.fps
                    v = e.filter_ops[name].value(loc)
                series.append(max(0.0, float(v)))
            if any(abs(v - default) > 1e-9 for v in series):
                if max(series) - min(series) <= (1e-3 if name == "blur" else 1e-4):
                    filt[name] = {"keys": [{"t": int(a), "v": round(series[0], 4)}]}
                else:
                    keep = _simplify(series, 0.01 if name == "blur" else 1e-4)
                    rnd = 3 if name == "blur" else 4
                    filt[name] = {"keys": [{"t": frames[ki], "v": round(series[ki], rnd)} for ki in keep]}
        if filt:
            out["filter"] = filt
        if e.qc:
            out["qc"] = e.qc
        if ctx is not None and ctx.iris and not e.clip:
            t, dd = ctx.iris
            radius = []
            for k in range(a, b + 1):
                u = min(max((k / self.fps - t) / max(1e-9, dd), 0.0), 1.0)
                radius.append(bezier_y(u, KF_INOUT) * 0.75 * math.hypot(self.W, self.H) / math.sqrt(2))
            keep = _simplify(radius, 0.5)
            out["clip"] = {"kind": "circle", "cx": round(self.W / 2, 1), "cy": round(self.H / 2, 1),
                           "radius": {"keys": [{"t": a + ki, "v": round(radius[ki], 2)} for ki in keep]}}
        return out

    # ---- main ---------------------------------------------------------------------------------
    def run(self, samples: int, shutter: float) -> LowerResult:
        (self.out_dir / "assets").mkdir(parents=True, exist_ok=True)
        _transitions(self)
        scene_els = [self._emit(e, None) for e in self.stage_elements()]
        for i, s in enumerate(self.shots):
            ctx = ShotCtx(self, i, s)
            pal = ctx.pal()
            if pal.get("bg") and not pal.get("transparent_bg") and s.get("template") != "flash":
                plate = ctx.el(f"{ctx.sid}-bg", "sprite", 0.0, 0.0, self.W, self.H, anchor=(0.0, 0.0))
                plate.texture = _swatch_sprite(self, pal["bg"])
            if self.theme.get("photo") and (s.get("params") or {}).get("photo"):
                self._photo_ground(ctx)
            tmpl = s.get("template") or "title"
            fn = _all_templates().get(tmpl)
            qc_mark = len(self.qc)
            el_mark = len(ctx.elements)             # keep the shot's background plate across a fail-soft fallback
            try:
                if fn is None:
                    self.messages.append({"code": "shot_unlowered", "shot": ctx.sid, "template": tmpl,
                                          "message": f"template '{tmpl}' not lowered; using fallback title card"})
                    _tpl_title(ctx, _fallback_title_params(s.get("params") or {},
                                                           self.board.get("product") or {}))
                else:
                    fn(ctx, s.get("params") or {})
            except Exception as exc:   # noqa: BLE001 — fail soft, like runtime.js's shot_failed
                self.messages.append({"code": "shot_unlowered", "shot": ctx.sid, "template": tmpl,
                                      "message": f"template '{tmpl}' failed to lower ({exc}); "
                                                 f"using fallback title card"})
                del ctx.elements[el_mark:]
                del self.qc[qc_mark:]
                try:
                    _tpl_title(ctx, _fallback_title_params(s.get("params") or {},
                                                           self.board.get("product") or {}))
                except Exception:   # noqa: BLE001
                    del ctx.elements[el_mark:]
                    del self.qc[qc_mark:]
            for e in ctx.elements:
                scene_els.append(self._emit(e, ctx))
        self.events.extend(self.trans_events)   # master runtime: shots first, transitions after
        for panel in self.panel_elements():
            scene_els.append(panel)
        product = self.board.get("product") or {}
        scene = {"schema": "keepframe.scene/2",
                 "id": re.sub(r"[^a-z0-9-]+", "-", str(product.get("name") or "launch").lower()).strip("-")
                 or "launch",
                 "size": [self.W, self.H], "fps": self.fps, "frames": self.frames,
                 "background": {"kind": "color", "value": _to_hex8(self.theme["bg"])},
                 "elements": scene_els}
        if self.theme["grain"] > 0 or self.theme["vignette"] > 0:
            post = {}
            if self.theme["grain"] > 0:
                post["grain"] = {"amount": self.theme["grain"], "seed": GRAIN_SEED,
                                 "variants": 6, "blend": "overlay"}
            if self.theme["vignette"] > 0:
                post["vignette"] = {"amount": self.theme["vignette"]}
            scene["post"] = post
        if samples > 1 and shutter > 0:
            scene["motion_blur"] = {"shutter": float(shutter), "max_samples": int(samples),
                                    "start_threshold": 0.002, "split_threshold": 0.004}
        scene_path = self.out_dir / "scene.json"
        events_path = self.out_dir / "events.json"
        qc_path = self.out_dir / "launch_qc.json"
        scene_path.write_text(json.dumps(scene, indent=1, sort_keys=True, ensure_ascii=False),
                              encoding="utf-8")
        events_path.write_text(json.dumps(self.events, indent=1, sort_keys=True, ensure_ascii=False),
                               encoding="utf-8")
        qc_path.write_text(json.dumps(self.qc, indent=1, sort_keys=True, ensure_ascii=False),
                          encoding="utf-8")
        return LowerResult(scene_dir=self.out_dir, scene_path=scene_path, events_path=events_path,
                           qc_path=qc_path, events=self.events, qc=self.qc, messages=self.messages,
                           scene=scene)


def lower(board: dict, out_dir: Path, *, samples: int = 16, shutter: float = 0.5) -> LowerResult:
    """Compile a launch storyboard into a self-contained keepframe.scene/2 folder."""
    return _Lower(board, Path(out_dir)).run(samples=samples, shutter=shutter)
