"""Tier-2 launch templates: exact ports of runtime.js / shots_{more,kinetic,hero,space}.js
onto ``keepframe.scene/2`` primitives (filter, blend, backdrop_blur, svg, text_steps, tracking).
Layout/motion arithmetic mirrors the JS templates; sound cues call ``b.ev`` in the same order
so ``events.json`` matches the Chromium ``__events`` probe exactly.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import lower as L


# --------------------------------------------------------------------------------------------------
# small arithmetic helpers matching JS semantics
# --------------------------------------------------------------------------------------------------
def _clamp(v, a, b):
    return max(a, min(b, v))


def _jsround(x: float) -> int:
    return int(math.floor(x + 0.5))


def _jsfixed(v: float, digits: int = 1) -> str:
    f = 10 ** digits
    x = float(v) * f
    n = math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)
    return f"{n / f:.{digits}f}"


def _pow2out(u):
    return 1.0 - (1.0 - u) ** 2


def _pow2in(u):
    return u ** 2


def _pow3out(u):
    return 1.0 - (1.0 - u) ** 3


def _pow1out(u):
    return u


def _pow1inout(u):
    return u


def _sineout(u):
    return math.sin((u * math.pi) / 2)


def _sineinout(u):
    return -(math.cos(math.pi * u) - 1) / 2


def _backout(s: float):
    c1, c3 = s, s + 1.0
    return lambda u: 1 + c3 * (u - 1) ** 3 + c1 * (u - 1) ** 2


def _rgb6(colour) -> str:
    r, g, b, _ = L._parse_colour(colour)
    return L._hex8(r, g, b, 1.0)


def _hex(colour) -> str:
    return L._to_hex8(colour)


def _alpha(colour, a: float) -> str:
    return L._rgba_hex(colour, a)


def _ease(name):
    return L._ease(name)


def _kf(name, motion):
    return L._kf(name, motion)


# --------------------------------------------------------------------------------------------------
# asset / sprite helpers (all saved inside out_dir/assets as PNG, relative POSIX paths)
# --------------------------------------------------------------------------------------------------
def _resolve_uri(uri) -> Path | None:
    if not uri:
        return None
    p = urlparse(str(uri))
    if p.scheme == "file":
        raw = unquote(p.path)
        if re.match(r"^/[A-Za-z]:", raw):
            raw = raw[1:]
        return Path(raw)
    return Path(str(uri))


def _open_image(low, uri, stem: str):
    if not uri:
        return None
    path = _resolve_uri(uri)
    key = ("srcimg", str(path.resolve()) if path is not None else str(uri))
    if key in low.img_cache:
        return low.img_cache[key]
    try:
        with Image.open(path) as im:
            im.load()
            img = im.convert("RGBA")
    except Exception:   # noqa: BLE001
        low.messages.append({"code": "asset_missing",
                             "message": f"{stem} asset unreadable: {path.name if path else uri}"})
        img = None
    low.img_cache[key] = img
    return img


def _save_asset(low, key, stem: str, img) -> str:
    if key in low.assets:
        return low.assets[key]
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-") or "asset"
    rel = f"assets/{safe}-{len(low.assets):02d}.png"
    img.save(low.out_dir / rel, optimize=False)
    low.assets[key] = rel
    return rel


def _round_mask(w: int, h: int, radius: float, *, bottom_only: bool = False) -> Image.Image:
    scale = 2
    m = Image.new("L", (w * scale, h * scale), 0)
    d = ImageDraw.Draw(m)
    r = max(0.0, min(radius, w / 2, h / 2)) * scale
    if bottom_only:
        d.rectangle([0, 0, w * scale, h * scale], fill=255)
        # cut top corners square, round bottom corners
        d.rectangle([0, 0, w * scale, r], fill=255)
        mask = Image.new("L", (w * scale, h * scale), 255)
        md = ImageDraw.Draw(mask)
        md.rectangle([0, 0, w * scale, h * scale], fill=255)
        # draw transparent outside rounded rect then restore top strip
        rr = Image.new("L", (w * scale, h * scale), 0)
        rd = ImageDraw.Draw(rr)
        rd.rounded_rectangle([0, 0, w * scale - 1, h * scale - 1], radius=r, fill=255)
        rd.rectangle([0, 0, w * scale, max(1, h * scale // 2)], fill=255)
        mask = rr
        return mask.resize((w, h), Image.LANCZOS)
    d.rounded_rectangle([0, 0, w * scale - 1, h * scale - 1], radius=r, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def _apply_round(img: Image.Image, radius: float, *, bottom_only: bool = False) -> Image.Image:
    if radius <= 0:
        return img
    mask = _round_mask(img.width, img.height, radius, bottom_only=bottom_only)
    alpha = img.getchannel("A")
    img.putalpha(Image.composite(alpha, Image.new("L", img.size, 0), mask))
    return img


def _width_crop_asset(low, uri, w: float, view_h: float, stem: str, *, y_frac: float = 0.0,
                      round_bottom: float = 0.0):
    """Scale an image to width ``w`` (height auto) and crop ``view_h`` rows from the top at
    ``y_frac`` of the vertical overflow (emulates .winview overflow hidden; the runtime scrolls
    the inner img by 25% of the overflow — a single crop cannot animate without a moving clip)."""
    W, H = max(1, int(round(w))), max(1, int(round(view_h)))
    key = ("widthcrop", str(uri), W, H, round(y_frac, 4), round(round_bottom, 2))
    if key in low.assets:
        return low.assets[key]
    img = _open_image(low, uri, stem)
    if img is None:
        return None
    iw, ih = img.size
    if iw <= 0 or ih <= 0:
        return None
    ih_s = max(1, int(round(ih * W / iw)))
    im = img.resize((W, ih_s), Image.LANCZOS)
    off = int(round(max(0, ih_s - H) * y_frac))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.paste(im, (0, -off), im)
    if round_bottom > 0:
        out = _apply_round(out, round_bottom, bottom_only=True)
    return _save_asset(low, key, stem, out)


def _cover_asset(low, uri, w: float, h: float, stem: str, *, round_all: float = 0.0,
                 round_bottom: float = 0.0, border=None, border_w: float = 0.0):
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    key = ("cover", str(uri), W, H, round(round_all, 2), round(round_bottom, 2),
           _hex(border) if border else None, round(border_w, 2))
    if key in low.assets:
        return low.assets[key]
    img = _open_image(low, uri, stem)
    if img is None:
        return None
    iw, ih = img.size
    if iw <= 0 or ih <= 0:
        return None
    s = max(W / iw, H / ih)
    sw, sh = max(W, int(round(iw * s))), max(H, int(round(ih * s)))
    im = img.resize((sw, sh), Image.LANCZOS)
    left, top = (sw - W) // 2, (sh - H) // 2
    out = im.crop((left, top, left + W, top + H))
    if round_all > 0:
        out = _apply_round(out, round_all)
    elif round_bottom > 0:
        out = _apply_round(out, round_bottom, bottom_only=True)
    if border and border_w > 0:
        d = ImageDraw.Draw(out)
        br, bg_, bb, ba = L._parse_colour(border)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=max(0, round_all or 0),
                            outline=(round(br * 255), round(bg_ * 255), round(bb * 255), round(ba * 255)),
                            width=max(1, int(round(border_w))))
    return _save_asset(low, key, stem, out)


def _plate(low, w, h, radius, fill, border=None, border_w=1.0):
    return L._plate_sprite(low, w, h, radius, fill, border, border_w)


def _swatch(low, colour):
    return L._swatch_sprite(low, colour)


def _gradient_plate_sprite(low, w: float, h: float, radius: float, stops, angle: float,
                           border=None, border_w: float = 0.0) -> str:
    """A rounded plate filled with a CSS linear-gradient(angle, stops...)."""
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    key = ("gradplate", W, H, round(radius, 2), tuple((o, _hex(c)) for o, c in stops), round(angle, 3),
           _hex(border) if border else None, round(border_w, 2))
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = math.radians(angle)
    dx, dy = math.sin(a), -math.cos(a)
    cx, cy = W / 2.0, H / 2.0
    half = (abs(W * dx) + abs(H * dy)) / 2.0
    t = ((xx + 0.5 - cx) * dx + (yy + 0.5 - cy) * dy) / max(1e-6, 2 * half) + 0.5
    t = np.clip(t, 0.0, 1.0)
    parsed = [(o, L._parse_colour(c)) for o, c in stops]
    rgba = np.zeros((H, W, 4), np.float32)
    for i in range(len(parsed) - 1):
        o0, c0 = parsed[i]
        o1, c1 = parsed[i + 1]
        mask = (t >= o0) & (t <= o1)
        u = np.where(o1 > o0, (t - o0) / max(1e-9, o1 - o0), 0.0)
        for ch in range(4):
            rgba[..., ch] = np.where(mask, c0[ch] + (c1[ch] - c0[ch]) * u, rgba[..., ch])
    if len(parsed) == 1:
        c0 = parsed[0][1]
        for ch in range(4):
            rgba[..., ch] = c0[ch]
    img = Image.fromarray(np.clip(rgba * 255, 0, 255).astype(np.uint8), "RGBA")
    mask = _round_mask(W, H, radius)
    img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (W, H), 0), mask))
    if border and border_w > 0:
        d = ImageDraw.Draw(img)
        br, bg_, bb, ba = L._parse_colour(border)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=min(radius, W / 2, H / 2),
                            outline=(round(br * 255), round(bg_ * 255), round(bb * 255), round(ba * 255)),
                            width=max(1, int(round(border_w))))
    return _save_asset(low, key, "grad", img)


def _ellipse_glow_sprite(low, colour, w: float, h: float, stop: float, blur_px: float = 0.0) -> str:
    """radial-gradient(ellipse, colour 0%, transparent stop%) + optional Gaussian blur."""
    import cv2
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    key = ("ellglow", _hex(colour), W, H, round(stop, 4), round(blur_px, 2))
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx + 0.5 - W / 2) / (W / 2)
    ny = (yy + 0.5 - H / 2) / (H / 2)
    d = np.hypot(nx, ny) / math.sqrt(2.0)
    alpha = np.clip(1.0 - d / max(1e-6, stop), 0.0, 1.0)
    if blur_px > 0:
        alpha = cv2.GaussianBlur(alpha, (0, 0), blur_px / 2.0)
    r, g, b, a = L._parse_colour(colour)
    arr = np.dstack([np.full((H, W), r * 255), np.full((H, W), g * 255), np.full((H, W), b * 255),
                     alpha * a * 255]).astype(np.uint8)
    rel = f"assets/glow-{len(low.assets):02d}.png"
    Image.fromarray(arr, "RGBA").save(low.out_dir / rel, optimize=False)
    low.assets[key] = rel
    return rel


def _dim_hole_sprite(low, W: int, H: int, hole, radius: float, colour, alpha: float,
                     margin: int = 0) -> str:
    """Stage-bounded dim overlay with a rounded-rect transparent hole (replaces 9999px shadow)."""
    x, y, w, h = hole
    key = ("dimhole", W, H, round(x, 2), round(y, 2), round(w, 2), round(h, 2),
           round(radius, 2), _hex(colour), round(alpha, 4), int(margin))
    if key in low.assets:
        return low.assets[key]
    FW, FH = W + 2 * margin, H + 2 * margin
    img = Image.new("RGBA", (FW, FH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r, g, b, _ = L._parse_colour(colour)
    fill = (round(r * 255), round(g * 255), round(b * 255), round(alpha * 255))
    d.rectangle([0, 0, FW - 1, FH - 1], fill=fill)
    hole_img = Image.new("RGBA", (FW, FH), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hole_img)
    hx, hy = x + margin, y + margin
    hd.rounded_rectangle([hx, hy, hx + w, hy + h], radius=max(0.0, min(radius, w / 2, h / 2)),
                         fill=(255, 255, 255, 255))
    mask = hole_img.getchannel("A")
    arr = np.array(img)
    arr[..., 3] = np.where(np.array(mask) > 127, 0, arr[..., 3])
    img = Image.fromarray(arr, "RGBA")
    return _save_asset(low, key, "dimhole", img)


def _rounded_rect_path(x: float, y: float, w: float, h: float, r: float) -> str:
    r = max(0.0, min(r, w / 2, h / 2))
    if r <= 0:
        return f"M {x} {y} L {x + w} {y} L {x + w} {y + h} L {x} {y + h} Z"
    return (f"M {x + r} {y} L {x + w - r} {y} Q {x + w} {y} {x + w} {y + r} "
            f"L {x + w} {y + h - r} Q {x + w} {y + h} {x + w - r} {y + h} "
            f"L {x + r} {y + h} Q {x} {y + h} {x} {y + h - r} "
            f"L {x} {y + r} Q {x} {y} {x + r} {y} Z")


def _circle_path(cx: float, cy: float, r: float) -> str:
    return (f"M {cx + r} {cy} A {r} {r} 0 1 0 {cx - r} {cy} "
            f"A {r} {r} 0 1 0 {cx + r} {cy} Z")


def _ellipse_path(cx: float, cy: float, rx: float, ry: float) -> str:
    return (f"M {cx} {cy - ry} A {rx} {ry} 0 1 1 {cx} {cy + ry} "
            f"A {rx} {ry} 0 1 1 {cx} {cy - ry} Z")


def _make_svg(b, eid, x, y, w, h, view_box, paths, *, anchor=(0.5, 0.5), group=None,
              role="secondary", shadow=None, blend=None, z=None):
    e = b.el(eid, "svg", x, y, w, h, anchor=anchor, group=group, role=role, **({"z": z} if z is not None else {}))
    e.svg = {"view_box": [float(v) for v in view_box], "paths": paths}
    if shadow:
        e.shadow = shadow
    if blend:
        e.blend = blend
    return e


def _reorigin(e, ox: float, oy: float):
    """Make (ox, oy) the element's anchor point so scale/rotation/translation pivot there."""
    left = e.x - e.anchor[0] * e.w
    top = e.y - e.anchor[1] * e.h
    ax = (ox - left) / e.w if e.w else 0.5
    ay = (oy - top) / e.h if e.h else 0.5
    e.anchor = (ax, ay)
    e.x = ox
    e.y = oy


def _hidden(e):
    e.ops["opacity"].base = 0.0
    e.ops["opacity"].initial = 0.0


def _blink(e, t0: float, t1: float):
    """shots_more.js blink(): opacity 1 at t0, toggles every 0.53s while t + 0.53 < t1."""
    e.ops["opacity"].base = 0.0
    e.ops["opacity"].initial = 0.0
    e.set("opacity", t0, 1.0)
    period = 0.53
    on, t = True, t0
    while t1 > t0 and t + period < t1:
        t += period
        on = not on
        e.set("opacity", t, 1.0 if on else 0.0)


def _masked_words(b, eid, text, size, family, weight, colour, hl, max_w, line_h, tracking,
                  reveal_t, reveal_dur, *, stagger=0.055, rot=4.0, exit_t=None, cx=None, top=None):
    """L._word_masks with wrapping, placed centred at cx with block top at top."""
    lines: list[str] = []
    for src in str(text or "").split("\n"):
        lines.extend(L.wrap(src, max_w, lambda t: L.adv(t, family, weight, size, tracking)) or [""])
    cx = b.low.W / 2 if cx is None else cx
    if top is None:
        top = (b.low.H - len(lines) * line_h) / 2
    before = len(b.elements)
    L._word_masks(b, eid, lines, size, family, weight, colour, hl, line_h,
                  reveal_t=reveal_t, reveal_dur=reveal_dur, stagger=stagger, rot=rot,
                  tracking=tracking, exit_t=exit_t)
    els = b.elements[before:]
    for e in els:
        L._move_el(e, cx, top)
    return lines, els, len(lines) * line_h


def _typing_steps(text: str, frames: list[int], local_at, start: float, duration: float):
    """Text steps for a linear ``none`` tween of a character count (JS Math.round)."""
    steps, prev = [], None
    n = len(text)
    for k in frames:
        loc = local_at(k)
        if loc < start:
            m = 0
        elif duration <= 0:
            m = n
        else:
            m = _jsround(n * _clamp((loc - start) / duration, 0.0, 1.0))
        txt = text[:m]
        if txt != prev:
            steps.append({"t": float(k), "text": txt})
            prev = txt
    if not steps:
        steps = [{"t": float(frames[0] if frames else 0), "text": ""}]
    return steps


# --------------------------------------------------------------------------------------------------
# 1. blur_title (shots_more.js:117-143)
# --------------------------------------------------------------------------------------------------
def _tpl_blur_title(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    text = str(p.get("text") or "")
    shown = b.cased(text)
    base = 196 if len(text) <= 6 else 168 if len(text) <= 10 else 124 if len(text) <= 16 else 86
    fs = (base * 0.78 if low.portrait else base) * U
    max_w = 0.92 * W
    lines = L.wrap(shown, max_w, lambda t: L.adv(t, fh, hw, fs, -0.035)) or [""]
    line_h = fs * 1.02
    main_h = len(lines) * line_h
    sub_text = str(p.get("sub") or "")
    sub_fs = (38 if low.portrait else 46) * U
    sub_h = max(1.5 * sub_fs, 1.3 * sub_fs)
    gap = 28 * U
    total = main_h + gap + sub_h
    top = (H - total) / 2
    main_cy = top + main_h / 2
    sub_cy = top + main_h + gap + sub_h / 2

    main = b.text_el(f"{b.sid}-main", W / 2, main_cy, max_w, main_h, "\n".join(lines), fh, hw, fs,
                     b.pal()["fg"] or low.theme["fg"], anchor=(0.5, 0.5), tracking=-0.035)
    main.text = "\n".join(lines)
    main.filter_kf("blur", 0.05, 0.9, 26 * U, 0.0, "kfOut")
    main.kf("opacity", 0.05, 0.9, 0.0, 1.0, "kfOut")
    main.kf("sx", 0.05, 0.9, 1.05, 1.0, "kfOut")
    main.kf("sy", 0.05, 0.9, 1.05, 1.0, "kfOut")
    main.tracking = 0.0
    main.tracking_kf(0.05, 0.9, 0.10, -0.035, "kfOut")

    start = _clamp(b.dur * 0.42, 0.3, 1.05)
    avail = max(0.2, b.dur - start - 0.35)
    char_dur = _clamp(avail / max(1, len(sub_text)), 0.03, 0.085)
    a, bb = b.span_frames()
    if sub_text:
        sub = b.text_el(f"{b.sid}-sub", 0.0, sub_cy, max(1.0, L.adv(sub_text, fb, 400, sub_fs)), 1.3 * sub_fs,
                        sub_text, fb, 400, sub_fs, b.pal()["muted"] or low.theme["muted"],
                        anchor=(0.0, 0.5), tracking=0.0)
        sub.text_steps = _typing_steps(sub_text, list(range(a, bb + 1)), b.local_at, start,
                                       char_dur * len(sub_text))
        for k in range(a, bb + 1):
            loc = b.local_at(k)
            m = _jsround(len(sub_text) * _clamp((loc - start) / max(1e-9, char_dur * len(sub_text)), 0.0, 1.0)) \
                if loc >= start else 0
            sub.override("x", k, W / 2 - L.adv(sub_text[:m], fb, 400, sub_fs) / 2)
    caret_w, caret_h = 0.075 * sub_fs, 0.82 * sub_fs
    caret = b.el(f"{b.sid}-caret", "sprite", 0.0, sub_cy, caret_w, caret_h, anchor=(0.0, 0.5))
    caret.texture = _plate(low, caret_w, caret_h, 2 * U, b.pal()["primary"] or low.theme["primary"])
    _hidden(caret)
    for k in range(a, bb + 1):
        loc = b.local_at(k)
        m = _jsround(len(sub_text) * _clamp((loc - start) / max(1e-9, char_dur * len(sub_text)), 0.0, 1.0)) \
            if (loc >= start and sub_text) else 0
        caret.override("x", k, W / 2 + L.adv(sub_text[:m], fb, 400, sub_fs) / 2 - 0.0025 * sub_fs)
    _blink(caret, start, b.dur)

    b.ev(0.22, "shimmer", -12)
    for i in range(0, len(sub_text), 3):
        b.ev(start + i * char_dur, "type", -11, 0)
    b.drift(0.02)


# --------------------------------------------------------------------------------------------------
# 2. kinetic_sentence (shots_kinetic.js:90-171)
# --------------------------------------------------------------------------------------------------
_K_COLORS_RE = re.compile(r"^(#[0-9a-f]{3,8}|rgba?\([\d\s.,%]+\)|var\(--[\w-]+\)|linear-gradient\()", re.I)


def _k_col(v, d):
    return v.strip() if isinstance(v, str) and _K_COLORS_RE.match(v.strip()) else d


def _strip(s):
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _tpl_kinetic_sentence(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    dur = max(0.8, b.dur or 3.0)
    raw_lines = p.get("lines") if isinstance(p.get("lines"), list) else [p.get("text") or p.get("title") or ""]
    lines = []
    for s in raw_lines:
        for part in str(s).split("\n"):
            if part.strip():
                lines.append(part.strip())
    if not lines:
        lines = [""]
    emph_raw = p.get("emphasis")
    emph = [str(x) for x in emph_raw] if isinstance(emph_raw, list) else ([str(emph_raw)] if emph_raw else [])
    style = p.get("style") if p.get("style") in ("serif", "color", "script", "weight") else "serif"
    huge = p.get("size") == "huge"
    accent_kind = "none" if p.get("accent") == "none" else ("cursor" if p.get("accent") == "cursor" else "icon")
    step = dur / len(lines)
    avail_w = W * (0.94 if huge else (0.80 if low.portrait else 0.86))
    accent_fs = min(W, H) * 0.13
    accent_name = p.get("icon") or "spark"
    accent_col = "#ffffff"

    def word_style(wi, em_idx):
        if wi != em_idx:
            return {"family": fh, "weight": hw, "size": fs, "tracking": -0.025, "colour": None,
                    "style": None, "rot": 0.0, "pad": 0.0}
        if style == "color":
            return {"family": fh, "weight": hw, "size": fs * 1.07, "tracking": -0.025, "colour": None,
                    "style": {"fill": {"kind": "linear", "stops": [
                        {"offset": 0.0, "color": _rgb6(b.pal()["primary"])},
                        {"offset": 1.0, "color": _rgb6(low.theme["accent"])}], "angle": 92.0}},
                    "rot": 0.0, "pad": 0.0}
        if style == "weight":
            return {"family": fh, "weight": 850, "size": fs * 1.09, "tracking": -0.04, "colour": None,
                    "style": None, "rot": 0.0, "pad": 0.0}
        if style == "script":
            fam = L._resolve_family("Fraunces")
            return {"family": fam, "weight": 560, "size": fs * 1.22, "tracking": -0.01,
                    "colour": b.pal()["primary"] or low.theme["primary"],
                    "style": {"shear_deg": 12.0}, "rot": -3.0, "pad": 0.05 * fs * 1.22}
        fam = L._resolve_family("Fraunces")
        return {"family": fam, "weight": 500, "size": fs * 1.16, "tracking": -0.01, "colour": None,
                "style": {"shear_deg": 12.0}, "rot": 0.0, "pad": 0.04 * fs * 1.16}

    for li, line in enumerate(lines):
        words = [w for w in line.split() if w]
        if not words:
            continue
        em_word = _strip(emph[li]) if li < len(emph) and str(emph[li]).strip() else ""
        em_idx = next((i for i, w in enumerate(words) if _strip(w) == em_word), -1) if em_word else -1
        units = 0.0
        for wi, w in enumerate(words):
            cjk = sum(1 for ch in w if "\uac00" <= ch <= "\ud7af" or "\u3000" <= ch <= "\u9fff")
            wl = (len(w) - cjk) + cjk * 1.75
            units += wl * (1.18 if wi == em_idx else 1.0)
        units += max(0, len(words) - 1) * 0.32
        if huge:
            base = W * 0.36 if low.portrait else H * 0.30
            fs = _clamp(avail_w / max(1.0, units * 0.56), base * 0.34, base * 1.65)
        else:
            base = (80 if low.portrait else 94) * U
            per_line = units / 2.0 if units > 30 else units
            fs = _clamp(min(base, avail_w / max(1.0, per_line * 0.55)), 30 * U, base)
        line_h = fs * 1.14
        styles = [word_style(wi, em_idx) for wi in range(len(words))]
        shown = [b.cased(w) for w in words]
        widths = [L.adv(shown[i], styles[i]["family"], styles[i]["weight"], styles[i]["size"],
                        styles[i]["tracking"]) + styles[i]["pad"] for i in range(len(words))]
        space_w = L.adv(" ", fh, hw, fs, -0.025)
        accent = None
        if huge and accent_kind != "none":
            if accent_kind == "cursor":
                acc_w, acc_h, acc_ml = 1.5 * accent_fs, 1.5 * accent_fs, 0.22 * accent_fs
            else:
                acc_w, acc_h, acc_ml = 1.15 * accent_fs, 1.15 * accent_fs, 0.28 * accent_fs
            accent = {"kind": accent_kind, "w": acc_w, "h": acc_h, "ml": acc_ml}
        # wrap non-huge lines at avail_w (greedy, like inline wrapping inside max-width)
        if huge:
            rows = [list(range(len(words)))]
        else:
            rows, cur, cur_w = [], [], 0.0
            for wi in range(len(words)):
                add = widths[wi] if not cur else space_w + widths[wi]
                if cur and cur_w + add > avail_w:
                    rows.append(cur)
                    cur, cur_w = [wi], widths[wi]
                else:
                    cur.append(wi)
                    cur_w += add
            if cur:
                rows.append(cur)
        block_h = len(rows) * line_h
        block_top = H / 2 - block_h / 2
        t0 = li * step + (0.05 if li else 0.06)
        stagger = _clamp(min(0.085, max(0.055, (step - 0.7) / max(1, len(words) - 1))), 0.045, 0.09)

        track_grp = None
        if huge:
            pan = W * 0.03
            track_grp = L.Group(W / 2, H / 2, low.theme["motion"])
            track_grp.kf("x", t0 - (0.05 if li else 0.06), step, pan, -pan, "sine.inOut")
            track_grp.kf("scale", t0 - (0.05 if li else 0.06), step, 1.0, 1.04, "sine.inOut")

        line_elements = []
        accent_pop = None
        for ri, row in enumerate(rows):
            row_w = sum(widths[wi] for wi in row) + space_w * max(0, len(row) - 1)
            total_w = row_w + ((accent["ml"] + accent["w"]) if (accent and ri == len(rows) - 1) else 0.0)
            x = W / 2 - total_w / 2
            cy = block_top + ri * line_h + line_h / 2
            for wi in row:
                st = styles[wi]
                tw = t0 + wi * stagger
                e = b.text_el(f"{b.sid}-l{li}-w{wi}", x, cy, widths[wi] - st["pad"], line_h,
                              shown[wi], st["family"], st["weight"], st["size"],
                              st["colour"] or b.pal()["fg"] or low.theme["fg"],
                              anchor=(0.0, 0.5), tracking=st["tracking"], group=track_grp,
                              bleed=huge)
                if st["style"]:
                    e.style = dict(st["style"])
                if st["colour"]:
                    e.color = _hex(st["colour"])
                if st["rot"]:
                    e.ops["rot"].base = st["rot"]
                e.filter_kf("blur", tw, 0.55, 12 * U, 0.0, "kfOut")
                e.kf("opacity", tw, 0.55, 0.0, 1.0, "kfOut")
                e.kf("y", tw, 0.55, fs * 0.30, 0.0, "kfOut")
                if wi >= 2 and wi % 3 == 2:
                    b.ev(tw + 0.1, "tick", -13, _clamp((wi - len(words) / 2.0) / 6.0, -0.4, 0.4))
                line_elements.append(e)
                x += widths[wi] + space_w
            if accent and ri == len(rows) - 1:
                ax = x - space_w + accent["ml"] + accent["w"] / 2
                at = t0 + (em_idx if em_idx >= 0 else len(words) - 1) * stagger + 0.22
                if accent["kind"] == "cursor":
                    ae = _make_svg(b, f"{b.sid}-l{li}-acc", ax, cy, accent["w"], accent["h"],
                                   [0, 0, 24, 24], L._cursor_svg_payload()["paths"],
                                   anchor=(0.5, 0.5), group=track_grp,
                                   shadow=[{"dx": 0.0, "dy": round(8 * U, 2), "blur": round(16 * U, 2),
                                            "spread": 0.0, "color": "#000000", "inset": False, "opacity": 0.40}])
                    ae.ops["rot"].base = -4.0
                    ae.kf("rot", at, 0.5, -14.0, -4.0, _backout(1.9))
                    ae.kf("sx", at, 0.5, 0.0, 1.0, _backout(1.9))
                    ae.kf("sy", at, 0.5, 0.0, 1.0, _backout(1.9))
                    ae.kf("opacity", at, 0.5, 0.0, 1.0, _backout(1.9))
                    line_elements.append(ae)
                else:
                    plate = b.el(f"{b.sid}-l{li}-accp", "sprite", ax, cy, accent["w"], accent["h"],
                                 anchor=(0.5, 0.5), group=track_grp)
                    plate.texture = _gradient_plate_sprite(
                        low, accent["w"], accent["h"], accent["h"] / 2,
                        [(0.0, b.pal()["primary"] or low.theme["primary"]),
                         (1.0, low.theme["accent"] or b.pal()["primary"] or low.theme["primary"])], 135.0)
                    plate.shadow = [{"dx": 0.0, "dy": round(10 * U, 2), "blur": round(26 * U, 2),
                                     "spread": 0.0, "color": "#000000", "inset": False, "opacity": 0.35}]
                    plate.kf("sx", at, 0.5, 0.0, 1.0, _backout(1.9))
                    plate.kf("sy", at, 0.5, 0.0, 1.0, _backout(1.9))
                    plate.kf("opacity", at, 0.5, 0.0, 1.0, _backout(1.9))
                    ic = L._make_icon(b, f"{b.sid}-l{li}-acci", accent_name, ax, cy,
                                      accent["w"] * 0.58, accent["h"] * 0.58, accent_col, group=track_grp)
                    ic.kf("sx", at, 0.5, 0.0, 1.0, _backout(1.9))
                    ic.kf("sy", at, 0.5, 0.0, 1.0, _backout(1.9))
                    ic.kf("opacity", at, 0.5, 0.0, 1.0, _backout(1.9))
                    line_elements.extend([plate, ic])
                accent_pop = at
        b.ev(t0, "swoosh", -7, 0.25 if li % 2 else -0.25)
        if accent_pop is not None:
            b.ev(accent_pop, "pop", -10, 0.3)
        if li < len(lines) - 1:
            t_out = max(t0 + 0.3, (li + 1) * step - 0.26)
            for e in line_elements:
                e.kf("opacity", t_out, 0.24, 1.0, 0.0, "power2.in", immediate=False)
                e.kf("y", t_out, 0.24, 0.0, -fs * 0.16, "power2.in", immediate=False)
                e.filter_kf("blur", t_out, 0.24, 0.0, 10 * U, "power2.in", immediate=False)
    if not huge:
        b.drift(0.012, 0.35, dur=dur)


# --------------------------------------------------------------------------------------------------
# 3. prompt (runtime.js:278-319)
# --------------------------------------------------------------------------------------------------
def _tpl_prompt(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    pal = b.pal()
    motion = low.theme["motion"]
    kfo = _kf("kfOut", motion)
    panel_w = (W * 0.88) if low.portrait else min(1320 * U, 0.9 * W)
    panel_left = W / 2 - panel_w / 2
    field_fs = (52 if low.portrait else 46) * U
    field_lh = field_fs * (1.25 if low.portrait else 1.21)
    icon_sz = 46 * U
    go_sz = 46 * U
    pad_x, pad_y, gap = 30 * U, 28 * U, 20 * U
    prow_h = max(icon_sz, go_sz, field_lh) + 2 * pad_y
    field_left = panel_left + pad_x + icon_sz + gap
    text = str(p.get("text") or "")
    placeholder = str(p.get("placeholder") or "Ask anything\u2026")
    answer = str(p.get("answer") or "")
    res = [str(x) for x in (p.get("results") or [])][: (4 if low.portrait else 5)]
    ans_fs = (34 if low.portrait else 26) * U
    item_fs = (40 if low.portrait else 32) * U
    item_lh = item_fs * 1.21
    ans_lh = ans_fs * 1.21
    ans_h = (ans_lh + 6 * U) if answer else 0.0
    item_h = max(14 * U, item_lh) + 24 * U
    n_children = (1 if answer else 0) + len(res)
    content_h = ans_h + len(res) * item_h + max(0, n_children - 1) * 14 * U
    grow_total = content_h + 18 * U + 26 * U
    final_panel_h = prow_h + 1.0 + grow_total
    panel_top_final = H / 2 - final_panel_h / 2
    prow_cy_final = panel_top_final + prow_h / 2
    go_cx = panel_left + panel_w - pad_x - go_sz / 2

    t_type = min(0.45, b.dur * 0.12)
    cps = max(22.0, len(text) / max(0.6, b.dur * 0.45))
    t_end = t_type + len(text) / cps
    t_grow = t_end + 0.25
    a, bb = b.span_frames()
    frames = list(range(a, bb + 1))

    def grow_p(loc):
        return kfo(_clamp((loc - t_grow) / 0.5, 0.0, 1.0))

    def panel_h_at(loc):
        return prow_h + 1.0 + grow_total * grow_p(loc)

    def ent_y(loc):
        return 60 * U * (1.0 - kfo(_clamp(loc / 0.8, 0.0, 1.0)))

    def prow_dy(loc):
        cur = H / 2 - panel_h_at(loc) / 2 + prow_h / 2
        return (cur - prow_cy_final) + ent_y(loc)

    def typed_n(loc):
        if not text or loc < t_type:
            return 0
        return _jsround(len(text) * _clamp((loc - t_type) / max(1e-9, len(text) / cps), 0.0, 1.0))

    # panel glass plate: grows about stage centre via sy; backdrop blur 20px
    plate = b.el(f"{b.sid}-pbox", "sprite", W / 2, H / 2, panel_w, final_panel_h, anchor=(0.5, 0.5))
    plate.texture = _plate(low, panel_w, final_panel_h, 26 * U, pal["surface"] or low.theme["surface"],
                           pal["line"] or low.theme["line"])
    plate.shadow = [
        {"dx": 0.0, "dy": round(50 * U, 2), "blur": round(120 * U, 2), "spread": 0.0,
         "color": "#000000", "inset": False, "opacity": 0.45},
        {"dx": 0.0, "dy": 0.0, "blur": round(80 * U, 2), "spread": 0.0,
         "color": _rgb6(pal["primary"] or low.theme["primary"]), "inset": False, "opacity": 0.22}]
    plate.backdrop_blur = 20.0
    plate.kf("rx", 0.0, 0.8, 18.0, 6.0, "kfOut")
    plate.to("rx", 0.8, b.dur - 0.8, 0.0, "sine.inOut")
    plate.kf("opacity", 0.0, 0.8, 0.0, 1.0, "kfOut")
    for k in frames:
        loc = b.local_at(k)
        plate.override("sy", k, panel_h_at(loc) / max(1e-6, final_panel_h))
        plate.override("y", k, ent_y(loc))

    def panelize(e, y_delta=None, x_delta=None, *, opacity_t=None, opacity_dur=0.8,
                 opacity_peak=1.0, rx=True):
        _reorigin(e, W / 2, H / 2)
        if rx:
            e.kf("rx", 0.0, 0.8, 18.0, 6.0, "kfOut")
            e.to("rx", 0.8, b.dur - 0.8, 0.0, "sine.inOut")
        if opacity_t is None:
            e.kf("opacity", 0.0, opacity_dur, 0.0, opacity_peak, "kfOut")
        else:
            e.kf("opacity", opacity_t, opacity_dur, 0.0, opacity_peak, "kfOut")
        if y_delta is not None:
            for k in frames:
                e.override("y", k, y_delta(b.local_at(k)))
        if x_delta is not None:
            for k in frames:
                e.override("x", k, x_delta(b.local_at(k)))
        return e

    picon = L._make_icon(b, f"{b.sid}-picon", p.get("icon") or "spark",
                         panel_left + pad_x + icon_sz / 2, prow_cy_final, icon_sz, icon_sz,
                         pal["primary"] or low.theme["primary"])
    panelize(picon, y_delta=prow_dy)

    typed = b.text_el(f"{b.sid}-ptext", field_left, prow_cy_final - field_lh / 2,
                      max(1.0, L.adv(text, fb, 400, field_fs)), field_lh, text, fb, 400, field_fs,
                      pal["fg"] or low.theme["fg"], anchor=(0.0, 0.0), tracking=0.0)
    typed.text_steps = _typing_steps(text, frames, b.local_at, t_type, len(text) / cps) if text \
        else [{"t": float(a), "text": ""}]
    panelize(typed, y_delta=prow_dy)

    ph = b.text_el(f"{b.sid}-pph", field_left + 3 * U + 2.0, prow_cy_final - field_lh / 2,
                   max(1.0, L.adv(placeholder, fb, 400, field_fs)), field_lh, placeholder, fb, 400,
                   field_fs, pal["muted"] or low.theme["muted"], anchor=(0.0, 0.0), tracking=0.0)
    first_k = next((k for k in frames if typed_n(b.local_at(k)) > 0), None)
    if text and first_k is not None:
        ph.text_steps = [{"t": float(a), "text": placeholder}, {"t": float(first_k), "text": ""}]
    else:
        ph.text_steps = [{"t": float(a), "text": placeholder}]
    panelize(ph, y_delta=prow_dy)

    caret = b.el(f"{b.sid}-caret", "sprite", field_left, prow_cy_final - 0.55 * field_fs,
                 3 * U, 1.1 * field_fs, anchor=(0.0, 0.0))
    caret.texture = _swatch(low, pal["primary"] or low.theme["primary"])
    for i in range(9):
        t = t_end + 0.25 + i * 0.27
        caret.ops["opacity"].from_to(t, 0.01, 1.0, 1.0 if i % 2 else 0.0, None, immediate=False)
    panelize(caret, y_delta=prow_dy,
             x_delta=lambda loc: L.adv(text[:typed_n(loc)], fb, 400, field_fs) + 2.0)

    go_grp = L.Group(go_cx, prow_cy_final, motion)
    go_grp.kf("scale", t_end + 0.15, 0.08, 1.0, 0.85, None, immediate=False)
    go_grp.kf("scale", t_end + 0.23, 0.08, 0.85, 1.0, None, immediate=False)
    go_plate = b.el(f"{b.sid}-pgo", "sprite", go_cx, prow_cy_final, go_sz, go_sz,
                    anchor=(0.5, 0.5), group=go_grp)
    go_plate.texture = _plate(low, go_sz, go_sz, go_sz / 2, pal["primary"] or low.theme["primary"])
    go_plate.kf("rx", 0.0, 0.8, 18.0, 6.0, "kfOut")
    go_plate.to("rx", 0.8, b.dur - 0.8, 0.0, "sine.inOut")
    go_plate.kf("opacity", 0.0, 0.8, 0.0, 1.0, "kfOut")
    for k in frames:
        go_plate.override("y", k, prow_dy(b.local_at(k)))
    go_ic = L._make_icon(b, f"{b.sid}-pgoi", "check", go_cx, prow_cy_final, go_sz * 0.55,
                         go_sz * 0.55, "#ffffff", group=go_grp)
    go_ic.kf("rx", 0.0, 0.8, 18.0, 6.0, "kfOut")
    go_ic.to("rx", 0.8, b.dur - 0.8, 0.0, "sine.inOut")
    go_ic.kf("opacity", 0.0, 0.8, 0.0, 1.0, "kfOut")
    for k in frames:
        go_ic.override("y", k, prow_dy(b.local_at(k)))

    # results list children
    child_heights = ([ans_h] if answer else []) + [item_h] * len(res)
    list_left = panel_left + pad_x
    list_content_w = panel_w - 2 * pad_x
    dot_colors = [pal["primary"] or low.theme["primary"], low.theme["accent"], "#f5a524", "#22c55e",
                  pal["muted"] or low.theme["muted"]]

    def list_child_top(loc, idx, p_g=None):
        p_g = grow_p(loc) if p_g is None else p_g
        panel_top = H / 2 - (prow_h + 1.0 + grow_total * p_g) / 2
        y = panel_top + prow_h + 1.0 + 18 * U * p_g
        for j in range(idx):
            y += child_heights[j] + 14 * U
        return y

    def list_dy(loc, idx):
        return list_child_top(loc, idx) - list_child_top(0.0, idx, p_g=1.0)

    if answer:
        t_a = t_end + 0.35
        a_el = b.text_el(f"{b.sid}-pans", list_left, list_child_top(0.0, 0, p_g=1.0),
                         max(1.0, L.adv(answer, fb, 400, ans_fs)), ans_lh, answer, fb, 400, ans_fs,
                         pal["muted"] or low.theme["muted"], anchor=(0.0, 0.0), tracking=0.0)
        panelize(a_el, y_delta=lambda loc, idx=0: list_dy(loc, idx) +
                 12 * U * (1.0 - kfo(_clamp((loc - t_a) / 0.4, 0.0, 1.0))),
                 opacity_t=t_a, opacity_dur=0.4)

    for i, r in enumerate(res):
        t = t_end + 0.5 + i * 0.12
        cidx = i + (1 if answer else 0)
        final_top = list_child_top(0.0, cidx, p_g=1.0)
        final_cy = final_top + item_h / 2
        plate_i = b.el(f"{b.sid}-pi{i}p", "sprite", list_left + list_content_w / 2, final_cy,
                       list_content_w, item_h, anchor=(0.5, 0.5))
        plate_i.texture = _plate(low, list_content_w, item_h, 12 * U, pal["line"] or low.theme["line"])
        dot_i = b.el(f"{b.sid}-pi{i}d", "sprite", list_left + 23 * U, final_cy, 14 * U, 14 * U,
                     anchor=(0.5, 0.5))
        dot_i.texture = _plate(low, 14 * U, 14 * U, 7 * U, dot_colors[i % 5])
        text_i = b.text_el(f"{b.sid}-pi{i}t", list_left + 46 * U, final_cy,
                           max(1.0, L.adv(r, fb, 400, item_fs)), item_lh, r, fb, 400, item_fs,
                           pal["fg"] or low.theme["fg"], anchor=(0.0, 0.5), tracking=0.0)
        for e in (plate_i, dot_i, text_i):
            panelize(e, y_delta=lambda loc, cidx=cidx: list_dy(loc, cidx),
                     x_delta=lambda loc, t=t: -24 * U * (1.0 - kfo(_clamp((loc - t) / 0.45, 0.0, 1.0))),
                     opacity_t=t, opacity_dur=0.45)

    for k in range(0, len(text), 3):
        b.ev(t_type + k / cps, "type", -12, 0.1)
    b.ev(t_end + 0.15, "click", -4)
    for i in range(min(3, len(res))):
        b.ev(t_end + 0.5 + i * 0.12, "tick", -14)
    b.drift(0.04)


# --------------------------------------------------------------------------------------------------
# browser window helper (runtime.js:54-66) shared by ui_hero / ui_zoom / ui_clip / split
# --------------------------------------------------------------------------------------------------
def _browser_geom(shot: dict, w: float, U: float):
    sw = float(shot.get("w") or 16)
    sh = float(shot.get("h") or 9)
    ratio = min(sh / sw if (shot.get("h") and shot.get("w")) else 0.5625, 0.62)
    return w, w * ratio + 38 * U, w * ratio


def _browser_chrome(b, eid: str, left: float, top: float, w: float, h: float, view_h: float,
                    origin, *, shot_uri=None, texture=None, clip_round_bottom=0.0, y_frac: float = 0.0,
                    product: dict | None = None, group=None):
    """Browser chrome + winview image. Every child is re-origined to ``origin`` so shared
    transform ops pivot about the window's top-centre (transform-origin: 50% 0%)."""
    low, U = b.low, b.low.U
    pal = b.pal()
    W, H = b.low.W, b.low.H
    els = []
    win_cx = left + w / 2
    radius = low.theme["radius_px"]
    plate = b.el(f"{eid}-win", "sprite", win_cx, top + h / 2, w, h, anchor=(0.5, 0.5), group=group)
    plate.texture = _plate(low, w, h, radius, pal["surface"] or low.theme["surface"],
                           pal["line"] or low.theme["line"])
    plate.shadow = [{"dx": 0.0, "dy": round(40 * U, 2), "blur": round(120 * U, 2), "spread": 0.0,
                     "color": "#000000", "inset": False, "opacity": 0.45}]
    _reorigin(plate, origin[0], origin[1])
    els.append(plate)
    sep = b.el(f"{eid}-sep", "sprite", win_cx, top + 38 * U, w, 1.0, anchor=(0.5, 0.5), group=group)
    sep.texture = _swatch(low, pal["line"] or low.theme["line"])
    _reorigin(sep, origin[0], origin[1])
    els.append(sep)
    for i in range(3):
        dot = b.el(f"{eid}-dot{i}", "sprite", left + 16 * U + 6 * U + i * 20 * U, top + 19 * U,
                   12 * U, 12 * U, anchor=(0.5, 0.5), group=group)
        dot.texture = _plate(low, 12 * U, 12 * U, 6 * U, pal["line"] or low.theme["line"])
        _reorigin(dot, origin[0], origin[1])
        els.append(dot)
    url = str((product or {}).get("url") or "")
    url = re.sub(r"^https?://", "", url)
    if url.endswith("/"):
        url = url[:-1]
    if url:
        ufs = 15 * U
        u_adv = L.adv(url, low.theme["font_body"], 400, ufs)
        u_w, u_h = u_adv + 2 * 40 * U, ufs * 1.2 + 2 * 4 * U
        pill = b.el(f"{eid}-urlp", "sprite", win_cx, top + 19 * U, u_w, u_h, anchor=(0.5, 0.5),
                    group=group)
        pill.texture = _plate(low, u_w, u_h, 99 * U, pal["line"] or low.theme["line"])
        _reorigin(pill, origin[0], origin[1])
        els.append(pill)
        ut = b.text_el(f"{eid}-url", win_cx, top + 19 * U, u_adv, ufs * 1.2, url,
                       low.theme["font_body"], 400, ufs, pal["muted"] or low.theme["muted"],
                       anchor=(0.5, 0.5), tracking=0.0, group=group,
                       exempt_small=True, exempt_seen=True)
        _reorigin(ut, origin[0], origin[1])
        els.append(ut)
    # winview image
    view_top = top + 38 * U
    tex = texture
    if tex is None and shot_uri:
        tex = _width_crop_asset(low, shot_uri, w, view_h, f"{eid}-shot", y_frac=y_frac,
                                round_bottom=clip_round_bottom)
    if tex:
        img = b.el(f"{eid}-img", "sprite", win_cx, view_top + view_h / 2, w, view_h,
                   anchor=(0.5, 0.5), group=group)
        img.texture = tex
        _reorigin(img, origin[0], origin[1])
        els.append(img)
    return els, plate


def _tpl_ui_hero(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    pal = b.pal()
    shot = p.get("shot") or {}
    ratio = min((float(shot.get("h") or 9)) / float(shot.get("w") or 16), 0.62)
    w = min(W * (0.9 if low.portrait else 0.66), (H * (0.66 if p.get("headline") else 0.8)) / ratio)
    _, win_h, view_h = _browser_geom(shot, w, U)
    # glow behind the window (appended before the headline/window, as the runtime does)
    glow_w, glow_h = W * 0.7, H * 0.6
    glow = b.el(f"{b.sid}-glow", "sprite", W / 2, H * 0.55, glow_w, glow_h, anchor=(0.5, 0.5))
    glow.texture = _ellipse_glow_sprite(low, pal["primary"] or low.theme["primary"], glow_w, glow_h,
                                        0.70, 80 * U)
    glow.kf("opacity", 0.2, 1.4, 0.0, 0.75, "kfOut")
    glow.kf("sx", 0.2, 1.4, 0.6, 1.0, "kfOut")
    glow.kf("sy", 0.2, 1.4, 0.6, 1.0, "kfOut")
    # stack: optional headline + window
    children = []
    if p.get("headline"):
        hl = [x for x in str(p.get("highlight") or "").split() if x]
        hsize = 84 * U
        lines = []
        for src in str(p["headline"]).split("\n"):
            lines.extend(L.wrap(src, 0.86 * W, lambda t: L.adv(t, fh, hw, hsize, -0.025)) or [""])
        head_h = len(lines) * hsize * 1.08 + 8 * U
        children.append((head_h, "headline", lines, hsize))
    children.append((win_h, "window", None, 0))
    gap = 28 * U
    total = sum(h for h, *_ in children) + gap * (len(children) - 1)
    y = (H - total) / 2
    win_top = win_cy = 0.0
    for h, kind, lines, hsize in children:
        if kind == "headline":
            top = y
            hl = [x for x in str(p.get("highlight") or "").split() if x]
            _masked_words(b, f"{b.sid}-head", p["headline"], hsize, fh, hw,
                          pal["fg"] or low.theme["fg"], hl, 0.86 * W, hsize * 1.08, -0.025,
                          0.05, 0.6, cx=W / 2, top=top)
        else:
            win_top = y
            win_cy = y + h / 2
        y += h + gap

    origin = (W / 2, win_top)
    win_els, _ = _browser_chrome(b, b.sid, W / 2 - w / 2, win_top, w, win_h, view_h, origin,
                                 shot_uri=shot.get("path"), product=b.low.board.get("product"),
                                 y_frac=0.15)
    for e in win_els:
        e.kf("y", 0.12, 1.25, H * 0.45, 0.0, "kfOut")
        e.kf("sx", 0.12, 1.25, 0.86, 1.0, "kfOut")
        e.kf("sy", 0.12, 1.25, 0.86, 1.0, "kfOut")
        e.kf("rx", 0.12, 1.25, 38.0, 10.0, "kfOut")
        e.kf("opacity", 0.12, 1.25, 0.0, 1.0, "kfOut")
        e.to("rx", 1.2, b.dur - 1.2, 0.0, "power1.inOut")
    b.ev(0.12, "whoosh", -4)
    b.ev(1.0, "shimmer", -14)
    b.drift(0.05)


# --------------------------------------------------------------------------------------------------
# 5. ui_zoom (runtime.js:156-190)
# --------------------------------------------------------------------------------------------------
def _tpl_ui_zoom(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fb = low.theme["font_body"]
    pal = b.pal()
    shot = p.get("shot") or {}
    w = W * (0.94 if low.portrait else 0.8)
    ih = (float(shot.get("h") or 9) / float(shot.get("w") or 16)) * w
    _, win_h, view_h = _browser_geom(shot, w, U)
    focus = p.get("focus") if isinstance(p.get("focus"), list) and len(p.get("focus")) == 4 else [0.3, 0.2, 0.4, 0.3]
    fx, fy, fw, fh_ = (float(v) for v in focus)
    zoom = min(2.6, max(1.4, (W * 0.55) / max(1e-6, fw * w)))
    cx = (fx + fw / 2) * w
    cy = (fy + fh_ / 2) * ih
    rect_x = w / 2 - cx
    rect_y = win_h / 2 - (cy + 38 * U)
    left = (W - w) / 2
    top = (H - win_h) / 2
    view_x, view_y = left, top + 38 * U

    # camera push (the .cam center element)
    tz = 0.45
    b.cam.kf("scale", tz, 1.0, 1.0, zoom, "kfInOut")
    b.cam.kf("x", tz, 1.0, 0.0, rect_x * zoom, "kfInOut")
    b.cam.kf("y", tz, 1.0, 0.0, rect_y * zoom, "kfInOut")

    origin = (W / 2, top)
    win_grp = L.Group(origin[0], origin[1], low.theme["motion"])
    win_grp.kf("y", 0.0, 0.7, H * 0.15, 0.0, "kfOut")
    win_grp.kf("scale", 0.0, 0.7, 0.94, 1.0, "kfOut")
    win_grp.kf("opacity", 0.0, 0.7, 0.0, 1.0, "kfOut")
    win_els, _ = _browser_chrome(b, b.sid, left, top, w, win_h, view_h, origin,
                                 shot_uri=shot.get("path"), product=b.low.board.get("product"),
                                 group=win_grp)

    # stage-bounded dim overlay (inside .winview, clipped by its overflow hidden) with hole at focus
    tc = min(b.dur - 1.0, tz + 1.15)
    rx = view_x + fx * w
    ry = view_y + fy * ih
    rw, rh = fw * w, fh_ * ih
    dim = b.el(f"{b.sid}-dim", "sprite", view_x + w / 2, view_y + view_h / 2, w, view_h,
               anchor=(0.5, 0.5), group=win_grp)
    dim.texture = _dim_hole_sprite(low, int(round(w)), int(round(view_h)),
                                   (fx * w, fy * ih, rw, rh), 10 * U, "#000000", 0.35)
    dim.kf("opacity", tc + 0.02, 0.4, 0.0, 1.0, "kfOut")
    # focus ring (border 3U primary radius 10U + 30U glow) drawn as an SVG stroke so the glow
    # follows the outline rather than a filled rect
    ring_w = 3 * U
    ring = _make_svg(b, f"{b.sid}-ring", rx + rw / 2, ry + rh / 2, rw, rh,
                     [0, 0, rw, rh],
                     [{"d": _rounded_rect_path(ring_w / 2, ring_w / 2, rw - ring_w, rh - ring_w,
                                               max(0.0, 10 * U - ring_w / 2)),
                       "stroke": _hex(pal["primary"] or low.theme["primary"]),
                       "stroke_width": ring_w, "fill": "none", "line_cap": "round", "line_join": "round"}],
                     anchor=(0.5, 0.5), group=win_grp,
                     shadow=[{"dx": 0.0, "dy": 0.0, "blur": round(30 * U, 2), "spread": 0.0,
                              "color": _rgb6(pal["primary"] or low.theme["primary"]), "inset": False,
                              "opacity": 1.0}])
    _hidden(ring)
    ring.kf("opacity", tc + 0.02, 0.4, 0.0, 1.0, "kfOut")
    ring.kf("sx", tc + 0.02, 0.4, 1.08, 1.0, "kfOut")
    ring.kf("sy", tc + 0.02, 0.4, 1.08, 1.0, "kfOut")

    # ripple (inside winview, centred on the focus centre)
    rip_r = 20 * U
    rip = _make_svg(b, f"{b.sid}-rip", view_x + cx, view_y + cy, 2 * rip_r, 2 * rip_r,
                    [0, 0, 2 * rip_r, 2 * rip_r],
                    [{"d": _circle_path(rip_r, rip_r, rip_r - 1.5 * U),
                      "stroke": _hex(pal["primary"] or low.theme["primary"]),
                      "stroke_width": 3 * U, "fill": "none"}],
                    anchor=(0.5, 0.5), group=win_grp)
    tc = min(b.dur - 1.0, tz + 1.15)
    rip.kf("opacity", tc, 0.6, 0.7, 0.0, "power2.out")
    rip.kf("sx", tc, 0.6, 0.0, 3.0, "power2.out")
    rip.kf("sy", tc, 0.6, 0.0, 3.0, "power2.out")

    # cursor: 34U pointer, transform-origin 10% 10%, drop-shadow(0 4px 8px rgba(0,0,0,.4))
    cur_sz = 34 * U
    cur = _make_svg(b, f"{b.sid}-cur", view_x + (-4.0 + 0.1 * cur_sz), view_y + (-2.0 + 0.1 * cur_sz),
                    cur_sz, cur_sz, [0, 0, 24, 24], L._cursor_svg_payload()["paths"],
                    anchor=(0.1, 0.1), group=win_grp,
                    shadow=[{"dx": 0.0, "dy": 4.0, "blur": 8.0, "spread": 0.0,
                             "color": "#000000", "inset": False, "opacity": 0.40}])
    cur_start_x = view_x - 4.0 + (cx + w * 0.25)
    cur_start_y = view_y - 2.0 + (cy + ih * 0.3)
    cur_end_x = view_x - 4.0 + cx
    cur_end_y = view_y - 2.0 + cy
    cur.kf("x", tc - 0.6, 0.6, cur_start_x - cur.x, cur_end_x - cur.x, "power3.out")
    cur.kf("y", tc - 0.6, 0.6, cur_start_y - cur.y, cur_end_y - cur.y, "power3.out")
    cur.kf("opacity", tc - 0.6, 0.6, 0.0, 1.0, "power3.out")
    # click press: scale 0.82 yoyo repeat 1 over 0.07s each way
    cur.kf("sx", tc, 0.07, 1.0, 0.82, "power1.inOut", immediate=False)
    cur.kf("sy", tc, 0.07, 1.0, 0.82, "power1.inOut", immediate=False)
    cur.kf("sx", tc + 0.07, 0.07, 0.82, 1.0, "power1.inOut", immediate=False)
    cur.kf("sy", tc + 0.07, 0.07, 0.82, 1.0, "power1.inOut", immediate=False)

    if p.get("label"):
        label = str(p["label"])
        cfs = 18 * U
        cpad_x, cpad_y, cgap = 0.9 * cfs, 0.5 * cfs, 0.5 * cfs
        dot_d = 0.55 * cfs
        c_adv = L.adv(label, fb, 600, cfs)
        chip_w = cpad_x * 2 + dot_d + cgap + c_adv
        chip_h = cfs * 1.2 + 2 * cpad_y
        if (fx + fw) > 0.62:
            chip_left = view_x + fx * w - 14 * U - chip_w
        else:
            chip_left = view_x + (fx + fw) * w + 14 * U
        chip_top = view_y + fy * ih
        chip_origin = (chip_left, chip_top + chip_h / 2)
        chip_grp = L.Group(chip_origin[0], chip_origin[1], low.theme["motion"])
        chip_grp.kf("scale", tc + 0.15, 0.45, 0.6, (1.0 / zoom) * 1.6, _backout(2.0))
        chip_grp.kf("opacity", tc + 0.15, 0.45, 0.0, 1.0, _backout(2.0))
        cplate = b.el(f"{b.sid}-chip", "sprite", chip_left + chip_w / 2, chip_top + chip_h / 2,
                      chip_w, chip_h, anchor=(0.5, 0.5), group=chip_grp)
        cplate.texture = _plate(low, chip_w, chip_h, 99 * U, pal["fg"] or low.theme["fg"])
        cplate.shadow = [{"dx": 0.0, "dy": round(10 * U, 2), "blur": round(30 * U, 2), "spread": 0.0,
                          "color": "#000000", "inset": False, "opacity": 0.35}]
        cdot = b.el(f"{b.sid}-chipd", "sprite", chip_left + cpad_x + dot_d / 2,
                    chip_top + chip_h / 2, dot_d, dot_d, anchor=(0.5, 0.5), group=chip_grp)
        cdot.texture = _plate(low, dot_d, dot_d, dot_d / 2, pal["primary"] or low.theme["primary"])
        ctext = b.text_el(f"{b.sid}-chipt", chip_left + cpad_x + dot_d + cgap,
                          chip_top + chip_h / 2, c_adv, cfs * 1.2, label, fb, 600, cfs,
                          pal["bg"] or low.theme["bg"], anchor=(0.0, 0.5), tracking=0.0,
                          group=chip_grp, exempt_unsafe=True, exempt_small=True)
    b.ev(tz + 0.1, "whoosh", -6, 0.2)
    b.ev(tc, "click", -2, 0.3)
    if p.get("label"):
        b.ev(tc + 0.15, "pop", -7, 0.3)


# --------------------------------------------------------------------------------------------------
# 6. ui_clip (shots_hero.js:345-388)
# --------------------------------------------------------------------------------------------------
def _tpl_ui_clip(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, hw = low.theme["font_heading"], low.theme["heading_weight"]
    pal = b.pal()
    dur = max(0.8, b.dur or 3.0)
    clip = p.get("clip") or {}
    frames = clip.get("frames") if isinstance(clip.get("frames"), list) and clip.get("frames") else [clip.get("poster") or ""]
    cw, ch = float(clip.get("w") or 1280), float(clip.get("h") or 720)
    ratio = min(ch / max(1.0, cw), 0.62)
    w = min(W * (0.90 if low.portrait else 0.72), (H * (0.62 if p.get("headline") else 0.78)) / ratio)
    win_h = w * ratio + 38 * U
    view_h = w * ratio
    glow_w, glow_h = W * 0.7, H * 0.6
    glow = b.el(f"{b.sid}-glow", "sprite", W / 2, H * 0.55, glow_w, glow_h, anchor=(0.5, 0.5))
    glow.texture = _ellipse_glow_sprite(low, pal["primary"] or low.theme["primary"], glow_w, glow_h,
                                        0.70, 80 * U)
    glow.base_opacity = 0.6
    children = []
    if p.get("headline"):
        hsize = 84 * U
        lines = []
        for src in str(p["headline"]).split("\n"):
            lines.extend(L.wrap(src, 0.86 * W, lambda t: L.adv(t, fh, hw, hsize, -0.025)) or [""])
        children.append((len(lines) * hsize * 1.08 + 8 * U, "headline"))
    children.append((win_h, "window"))
    gap = 28 * U
    total = sum(h for h, _ in children) + gap * (len(children) - 1)
    y = (H - total) / 2
    win_top = win_cy = 0.0
    for h, kind in children:
        if kind == "headline":
            hl = [x for x in str(p.get("highlight") or "").split() if x]
            _masked_words(b, f"{b.sid}-head", p["headline"], hsize, fh, hw,
                          pal["fg"] or low.theme["fg"], hl, 0.86 * W, hsize * 1.08, -0.025,
                          0.04, 0.55, cx=W / 2, top=y)
        else:
            win_top = y
            win_cy = y + h / 2
        y += h + gap
    origin = (W / 2, win_top)
    left = W / 2 - w / 2
    a, bb = b.span_frames()
    frs = list(range(a, bb + 1))
    # pre-crop the frame sequence; each frame shows for the frames where round(idx) selects it
    baked = []
    for fi, uri in enumerate(frames):
        tex = _cover_asset(low, uri, w, view_h, f"{b.sid}-frame{fi}", round_bottom=low.theme["radius_px"])
        baked.append(tex)
    # build chrome without an image, then emit the frame sprites inside the same origin transform
    win_els, _ = _browser_chrome(b, b.sid, left, win_top, w, win_h, view_h, origin,
                                 shot_uri=None, product=b.low.board.get("product"))
    n = len(frames)
    runs = []
    if n <= 1:
        runs = [(0, a, bb)]
    else:
        cur_k, start_k = None, None
        for k in frs:
            loc = b.local_at(k)
            idx = _jsround(_clamp(loc / dur, 0.0, 1.0) * (n - 1))
            idx = max(0, min(n - 1, idx))
            if idx != cur_k:
                if cur_k is not None:
                    runs.append((cur_k, start_k, k - 1))
                cur_k, start_k = idx, k
        if cur_k is not None:
            runs.append((cur_k, start_k, bb))
    for idx, fa, fb in runs:
        if baked[idx] is None:
            continue
        fe = b.el(f"{b.sid}-clip{idx}", "sprite", W / 2, win_top + 38 * U + view_h / 2, w, view_h,
                  anchor=(0.5, 0.5))
        fe.texture = baked[idx]
        _reorigin(fe, origin[0], origin[1])
        fe.visible = (fa, fb)
        win_els.append(fe)
    dur_ent = min(0.95, dur * 0.45)
    chip_els = []
    if p.get("label"):
        label = str(p["label"])
        fb = low.theme["font_body"]
        cfs = 18 * U
        cpad_x, cpad_y, cgap = 0.9 * cfs, 0.5 * cfs, 0.5 * cfs
        dot_d = 0.55 * cfs
        c_adv = L.adv(label, fb, 600, cfs)
        chip_w = cpad_x * 2 + dot_d + cgap + c_adv
        chip_h = cfs * 1.2 + 2 * cpad_y
        chip_left = left + w - 22 * U - chip_w
        chip_top = win_top + 38 * U + view_h - 22 * U - chip_h
        chip_grp = L.Group(chip_left + chip_w / 2, chip_top + chip_h / 2, low.theme["motion"])
        t_chip = min(dur * 0.32, 0.50)
        chip_grp.kf("scale", t_chip, 0.45, 0.6, 1.0, _backout(1.8))
        chip_grp.kf("opacity", t_chip, 0.45, 0.0, 1.0, _backout(1.8))
        cplate = b.el(f"{b.sid}-chip", "sprite", chip_left + chip_w / 2, chip_top + chip_h / 2,
                      chip_w, chip_h, anchor=(0.5, 0.5), group=chip_grp)
        cplate.texture = _plate(low, chip_w, chip_h, 99 * U, pal["fg"] or low.theme["fg"])
        cplate.shadow = [{"dx": 0.0, "dy": round(10 * U, 2), "blur": round(30 * U, 2), "spread": 0.0,
                          "color": "#000000", "inset": False, "opacity": 0.35}]
        cdot = b.el(f"{b.sid}-chipd", "sprite", chip_left + cpad_x + dot_d / 2,
                    chip_top + chip_h / 2, dot_d, dot_d, anchor=(0.5, 0.5), group=chip_grp)
        cdot.texture = _plate(low, dot_d, dot_d, dot_d / 2, pal["primary"] or low.theme["primary"])
        ctext = b.text_el(f"{b.sid}-chipt", chip_left + cpad_x + dot_d + cgap, chip_top + chip_h / 2,
                          c_adv, cfs * 1.2, label, fb, 600, cfs, pal["bg"] or low.theme["bg"],
                          anchor=(0.0, 0.5), tracking=0.0, group=chip_grp,
                          exempt_unsafe=True, exempt_small=True)
        chip_els = [cplate, cdot, ctext]
        win_els.extend(chip_els)
        b.ev(t_chip, "pop", -7, 0.25)
    for e in win_els:
        e.kf("y", 0.04, dur_ent, H * 0.28, 0.0, "kfOut")
        e.kf("sx", 0.04, dur_ent, 0.90, 1.0, "kfOut")
        e.kf("sy", 0.04, dur_ent, 0.90, 1.0, "kfOut")
        e.kf("rx", 0.04, dur_ent, 24.0, 5.0, "kfOut")
        e.kf("opacity", 0.04, dur_ent, 0.0, 1.0, "kfOut")
        if dur > 1.05:
            e.to("rx", 0.95, dur - 0.95, 0.0, "power1.inOut")
    b.ev(0.06, "whoosh", -5, 0)
    b.drift(0.025, dur=dur)


# --------------------------------------------------------------------------------------------------
# 7. split (runtime.js:230-258)
# --------------------------------------------------------------------------------------------------
def _tpl_split(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    pal = b.pal()
    shot = p.get("shot") or {}
    hsize = 84 * U
    w = W * (0.86 if low.portrait else 0.5)
    _, win_h, view_h = _browser_geom(shot, w, U)
    # left column words + body
    if low.portrait:
        max_w = 0.86 * W
        lines = []
        for src in str(p.get("title") or "").split("\n"):
            lines.extend(L.wrap(src, max_w, lambda t: L.adv(t, fh, hw, hsize, -0.025)) or [""])
        title_h = len(lines) * hsize * 1.08
        body_lines = []
        bsize = 38 * U
        if p.get("body"):
            for src in str(p["body"]).split("\n"):
                body_lines.extend(L.wrap(src, max_w, lambda t: L.adv(t, fb, 400, bsize)) or [""])
        body_h = len(body_lines) * bsize * 1.35 if body_lines else 0.0
        gap_col = 26 * U
        left_h = title_h + (gap_col + body_h if body_h else 0.0)
        total_h = left_h + 50 * U + win_h
        y0 = (H - total_h) / 2
        title_top = y0
        body_top = y0 + title_h + gap_col
        right_top = y0 + left_h + 50 * U
        right_x = (W - w) / 2
        left_x = W / 2
        text_cx = W / 2
        body_cx = W / 2
    else:
        inner_w = 0.88 * W
        lw = 0.36 * inner_w
        gap = 0.05 * inner_w
        total_w = lw + gap + w
        start_x = (W - total_w) / 2
        left_x = start_x
        right_x = start_x + lw + gap
        text_cx = left_x + lw / 2
        lines = []
        for src in str(p.get("title") or "").split("\n"):
            lines.extend(L.wrap(src, lw, lambda t: L.adv(t, fh, hw, hsize, -0.025)) or [""])
        title_h = len(lines) * hsize * 1.08
        body_lines = []
        bsize = 38 * U
        if p.get("body"):
            for src in str(p["body"]).split("\n"):
                body_lines.extend(L.wrap(src, lw, lambda t: L.adv(t, fb, 400, bsize)) or [""])
        body_h = len(body_lines) * bsize * 1.35 if body_lines else 0.0
        gap_col = 26 * U
        left_h = title_h + (gap_col + body_h if body_h else 0.0)
        row_h = max(left_h, win_h)
        left_top = (H - row_h) / 2 + (row_h - left_h) / 2
        title_top = left_top
        body_top = left_top + title_h + gap_col
        right_top = (H - win_h) / 2
        body_cx = left_x + lw / 2
    hl = [x for x in str(p.get("highlight") or "").split() if x]
    ws_lines, ws_els, _ = _masked_words(b, f"{b.sid}-h2", p.get("title") or "", hsize, fh, hw,
                                        pal["fg"] or low.theme["fg"], hl, (0.86 * W if low.portrait else 0.36 * 0.88 * W),
                                        hsize * 1.08, -0.025, 0.05, 0.65,
                                        cx=text_cx, top=title_top,
                                        exit_t=(b.dur - 0.36 if b.exit else None))
    if body_lines:
        bw = max(L.adv(ln, fb, 400, bsize) for ln in body_lines)
        be = b.text_el(f"{b.sid}-body", body_cx, body_top, bw, body_h, "\n".join(body_lines),
                       fb, 400, bsize, pal["muted"] or low.theme["muted"], anchor=(0.5, 0.0),
                       tracking=0.0)
        be.kf("opacity", 0.4, 0.6, 0.0, 1.0, "kfOut")
        be.kf("y", 0.4, 0.6, 20 * U, 0.0, "kfOut")
    # browser window with rotationY -18 -> -8 -> -3 about its top-centre
    origin = (right_x + w / 2, right_top)
    win_els, _ = _browser_chrome(b, b.sid, right_x, right_top, w, win_h, view_h, origin,
                                 shot_uri=shot.get("path"), product=b.low.board.get("product"))
    for e in win_els:
        e.kf("x", 0.1, 1.0, 120 * U, 0.0, "kfOut")
        e.kf("ry", 0.1, 1.0, -18.0, -8.0, "kfOut")
        e.kf("opacity", 0.1, 1.0, 0.0, 1.0, "kfOut")
        e.to("ry", 1.1, b.dur - 1.1, -3.0, "sine.inOut")
    b.ev(0.1, "swoosh", -6, 0.3)
    ih = (float(shot.get("h") or 9) / float(shot.get("w") or 16)) * w
    s = 1.25
    for i, r in enumerate((p.get("crops") or [])[:3]):
        if not isinstance(r, list) or len(r) != 4:
            continue
        cxr, cyr, cwr, chr_ = (float(v) for v in r)
        fw_ = cwr * w * s
        fh_ = chr_ * ih * s
        # crop the scaled screenshot (matches background-size w*s × ih*s + background-position)
        key = ("floatcrop", str(shot.get("path")), round(cxr, 4), round(cyr, 4), round(cwr, 4),
               round(chr_, 4), round(w, 2), round(ih, 2), round(s, 3))
        if key in low.assets:
            tex = low.assets[key]
        else:
            img = _open_image(low, shot.get("path"), f"{b.sid}-float")
            if img is None:
                continue
            iw, ihh = img.size
            if iw <= 0 or ihh <= 0:
                continue
            big = img.resize((max(1, int(round(w * s))), max(1, int(round(ih * s)))), Image.LANCZOS)
            x0 = max(0, int(round(cxr * w * s)))
            y0 = max(0, int(round(cyr * ih * s)))
            x1 = min(big.width, x0 + max(1, int(round(fw_))))
            y1 = min(big.height, y0 + max(1, int(round(fh_))))
            crop = big.crop((x0, y0, x1, y1))
            crop = _apply_round(crop, 14 * U)
            tex = _save_asset(low, key, f"{b.sid}-float", crop)
        fl_left = right_x + ((58 if i % 2 else -6) / 100.0) * w
        fl_top = right_top + ((18 + i * 26) / 100.0) * win_h
        fe = b.el(f"{b.sid}-fl{i}", "sprite", fl_left + fw_ / 2, fl_top + fh_ / 2, fw_, fh_,
                  anchor=(0.5, 0.5))
        fe.texture = tex
        fe.shadow = [{"dx": 0.0, "dy": round(24 * U, 2), "blur": round(60 * U, 2), "spread": 0.0,
                      "color": "#000000", "inset": False, "opacity": 0.45},
                     {"dx": 0.0, "dy": 0.0, "blur": 0.0, "spread": 1.0,
                      "color": _hex(pal["line"] or low.theme["line"]), "inset": False, "opacity": 1.0}]
        t = 0.65 + i * 0.2
        fe.kf("opacity", t, 0.68, 0.0, 1.0, _backout(1.5))
        fe.kf("sx", t, 0.68, 0.7, 1.0, _backout(1.5))
        fe.kf("sy", t, 0.68, 0.7, 1.0, _backout(1.5))
        tail = b.dur - t - 0.68
        if tail > 0:
            fe.to("y", t + 0.68, tail, (12 if i % 2 else -12) * U, "sine.inOut")
        b.ev(t, "pop", -8, 0.4)


# --------------------------------------------------------------------------------------------------
# 8. mobile (runtime.js:260-276)
# --------------------------------------------------------------------------------------------------
def _tpl_mobile(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, hw = low.theme["font_heading"], low.theme["heading_weight"]
    pal = b.pal()
    shot = p.get("shot") or {}
    ph_h = H * (0.6 if (p.get("title") and low.portrait) else 0.78)
    ph_w = ph_h * 0.47
    if p.get("title"):
        hsize = 84 * U
        if low.portrait:
            max_w = 0.86 * W
            lines = []
            for src in str(p["title"]).split("\n"):
                lines.extend(L.wrap(src, max_w, lambda t: L.adv(t, fh, hw, hsize, -0.025)) or [""])
            title_h = len(lines) * hsize * 1.08
            total = title_h + 28 * U + ph_h
            y0 = (H - total) / 2
            title_top = y0
            ph_cx, ph_cy = W / 2, y0 + title_h + 28 * U + ph_h / 2
            text_cx = W / 2
        else:
            inner_w = 0.88 * W
            lw = 0.36 * inner_w
            gap = 0.05 * inner_w
            total = lw + gap + ph_w
            start_x = (W - total) / 2
            lines = []
            for src in str(p["title"]).split("\n"):
                lines.extend(L.wrap(src, lw, lambda t: L.adv(t, fh, hw, hsize, -0.025)) or [""])
            title_h = len(lines) * hsize * 1.08
            title_top = (H - title_h) / 2
            text_cx = start_x + lw / 2
            ph_cx, ph_cy = start_x + lw + gap + ph_w / 2, H / 2
        hl = [x for x in str(p.get("highlight") or "").split() if x]
        _masked_words(b, f"{b.sid}-h2", p["title"], hsize, fh, hw, pal["fg"] or low.theme["fg"],
                      hl, (0.86 * W if low.portrait else 0.36 * 0.88 * W), hsize * 1.08, -0.025,
                      0.05, 0.65, cx=text_cx, top=title_top)
    else:
        ph_cx, ph_cy = W / 2, H / 2

    origin = (ph_cx, ph_cy)
    pad = 14 * U
    bezel = b.el(f"{b.sid}-phone", "sprite", ph_cx, ph_cy, ph_w, ph_h, anchor=(0.5, 0.5))
    bezel.texture = _plate(low, ph_w, ph_h, 64 * U, "#0a0a0a")
    bezel.shadow = [
        {"dx": 0.0, "dy": round(40 * U, 2), "blur": round(100 * U, 2), "spread": 0.0,
         "color": "#000000", "inset": False, "opacity": 0.50},
        {"dx": 0.0, "dy": 0.0, "blur": 0.0, "spread": round(3 * U, 2),
         "color": "#333333", "inset": True, "opacity": 1.0}]
    # screen: bake the viewport (surface background + screenshot scaled to screen width)
    sw, sh = ph_w - 2 * pad, ph_h - 2 * pad
    aspect = float(shot.get("h") or 9) / float(shot.get("w") or 16)
    scroll = max(0.0, aspect * ph_w - ph_h) * 0.6
    tex_key = ("mobilescreen", str(shot.get("path")), round(sw, 2), round(sh, 2), round(scroll, 2), 52.0)
    if tex_key in low.assets:
        stex = low.assets[tex_key]
    else:
        img = _open_image(low, shot.get("path"), f"{b.sid}-screen")
        canvas = Image.new("RGBA", (max(1, int(round(sw))), max(1, int(round(sh)))),
                           tuple(round(v * 255) for v in L._parse_colour(pal["surface"] or low.theme["surface"])))
        if img is not None and img.size[0] > 0:
            SW, SH = canvas.size
            ih_s = max(1, int(round(img.size[1] * SW / img.size[0])))
            im = img.resize((SW, ih_s), Image.LANCZOS)
            # single-crop approximation of the inner scroll (IR has no moving clip): settle offset
            off = int(round(scroll * 0.5))
            canvas.paste(im, (0, -off), im)
        canvas = _apply_round(canvas, 52 * U)
        stex = _save_asset(low, tex_key, f"{b.sid}-screen", canvas)
    screen = b.el(f"{b.sid}-scr", "sprite", ph_cx, ph_cy, sw, sh, anchor=(0.5, 0.5))
    screen.texture = stex
    notch_w, notch_h = 0.28 * ph_w, 30 * U
    notch = b.el(f"{b.sid}-notch", "sprite", ph_cx, ph_cy - ph_h / 2 + 26 * U + notch_h / 2,
                 notch_w, notch_h, anchor=(0.5, 0.5))
    notch.texture = _plate(low, notch_w, notch_h, 99 * U, "#000000")
    for e in (bezel, screen, notch):
        _reorigin(e, origin[0], origin[1])
        e.kf("y", 0.05, 1.1, H * 0.6, 0.0, "kfOut")
        e.kf("rot", 0.05, 1.1, 8.0, 0.0, "kfOut")
        e.kf("ry", 0.05, 1.1, -25.0, -10.0, "kfOut")
        e.to("ry", 1.1, b.dur - 1.1, 6.0, "sine.inOut")
    b.ev(0.05, "whoosh", -5, -0.2)


# --------------------------------------------------------------------------------------------------
# 9. spotlight (shots_hero.js:193-283)
# --------------------------------------------------------------------------------------------------
def _spot_clone_asset(low, uri, pw, ph, fx, fy, fw, fh, bw, radius, border_colour):
    key = ("spotclone", str(uri), round(pw, 2), round(ph, 2), round(fx, 4), round(fy, 4),
           round(fw, 4), round(fh, 4), round(bw, 2), round(radius, 2), _hex(border_colour))
    if key in low.assets:
        return low.assets[key]
    img = _open_image(low, uri, "spot-clone")
    if img is None:
        return None
    PW, PH = max(1, int(round(pw))), max(1, int(round(ph)))
    scaled = img.resize((PW, PH), Image.LANCZOS)
    x0 = max(0, int(round(fx * PW)))
    y0 = max(0, int(round(fy * PH)))
    x1 = min(PW, x0 + max(1, int(round(fw * PW))))
    y1 = min(PH, y0 + max(1, int(round(fh * PH))))
    crop = scaled.crop((x0, y0, x1, y1))
    BW = int(round(bw))
    W, H = crop.width + 2 * BW, crop.height + 2 * BW
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.paste(crop, (BW, BW))
    out = _apply_round(out, radius)
    if BW > 0:
        d = ImageDraw.Draw(out)
        br, bg_, bb, ba = L._parse_colour(border_colour)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=min(radius, W / 2, H / 2),
                            outline=(round(br * 255), round(bg_ * 255), round(bb * 255), round(ba * 255)),
                            width=BW)
    return _save_asset(low, key, "spotclone", out)


def _num_str(v: float) -> str:
    s = repr(float(v))
    return s[:-2] if s.endswith(".0") else s


def _tpl_spotlight(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    pal = b.pal()
    motion = low.theme["motion"]
    dur = b.dur or 3.2
    shot = p.get("shot") if isinstance(p.get("shot"), dict) and p.get("shot", {}).get("path") else {"path": "", "w": 16, "h": 9}
    aspect = (float(shot.get("w") or 16) / float(shot.get("h") or 9)) if (shot.get("w") and shot.get("h")) else 16.0 / 9.0
    fr = p.get("focus") if isinstance(p.get("focus"), list) and len(p.get("focus")) == 4 and all(isinstance(v, (int, float)) for v in p.get("focus")) else [0.3, 0.25, 0.4, 0.3]
    fx = _clamp(float(fr[0]), 0.0, 0.92)
    fy = _clamp(float(fr[1]), 0.0, 0.92)
    fw = _clamp(float(fr[2]), 0.06, 1.0 - fx)
    fh_ = _clamp(float(fr[3]), 0.06, 1.0 - fy)
    card_w = W * 0.84 if low.portrait else min(420 * U, W * 0.24)
    gap = 40 * U
    if low.portrait:
        side = "below"
        pw = W * 0.86
        ph = pw / aspect
        max_ph = H * 0.44
        if ph > max_ph:
            ph = max_ph
            pw = ph * aspect
        est_card_h = 250 * U
        panel_x = (W - pw) / 2
        panel_y = max(72 * U, (H - ph - est_card_h - 64 * U) / 2)
        card_x = (W - card_w) / 2
        card_y = panel_y + ph + 64 * U
    else:
        pw = W * 0.58
        ph = pw / aspect
        max_ph = H * 0.78
        if ph > max_ph:
            ph = max_ph
            pw = ph * aspect
        total_w = pw + gap + card_w
        group_x = max(W * 0.06, (W - total_w) / 2)
        side = "left" if (fx + fw / 2.0) > 0.58 else "right"
        if side == "right":
            panel_x = group_x
            card_x = panel_x + pw + gap
        else:
            card_x = group_x
            panel_x = card_x + card_w + gap
        panel_y = (H - ph) / 2
        card_y = panel_y + fy * ph + fh_ * ph / 2 - 120 * U

    bar_w, bar_h = 48 * U, 6 * U
    label_fs, body_fs = 40 * U, 28 * U
    pad_card_x, pad_card_y = 34 * U, 32 * U
    card_border = 1.0
    content_w = card_w - 2 * card_border - 2 * pad_card_x
    label = str(p.get("label") or "")
    body = str(p.get("body") or "")
    lab_lines = []
    for src in label.split("\n"):
        lab_lines.extend(L.wrap(src, content_w, lambda t: L.adv(t, fh, hw, label_fs, -0.02)) or [""])
    lab_h = len(lab_lines) * label_fs * 1.14
    body_lines = []
    if body:
        for src in body.split("\n"):
            body_lines.extend(L.wrap(src, content_w, lambda t: L.adv(t, fb, 400, body_fs)) or [""])
    body_h = len(body_lines) * body_fs * 1.45 if body_lines else 0.0
    content_h = bar_h + 20 * U + lab_h + ((14 * U + body_h) if body else 0.0)
    card_h = 2 * card_border + 2 * pad_card_y + content_h
    if not low.portrait:
        card_y = _clamp(panel_y + fy * ph + fh_ * ph / 2 - card_h / 2, 64 * U, H - card_h - 64 * U)

    panel_cx, panel_cy = panel_x + pw / 2, panel_y + ph / 2
    pgrp = L.Group(panel_cx, panel_cy, motion)
    pgrp.kf("y", 0.0, 0.65, 44 * U, 0.0, "kfOut")
    pgrp.kf("scale", 0.0, 0.65, 0.97, 1.0, "kfOut")
    pgrp.kf("opacity", 0.0, 0.65, 0.0, 1.0, "kfOut")

    panel = b.el(f"{b.sid}-panel", "sprite", panel_cx, panel_cy, pw, ph, anchor=(0.5, 0.5),
                 group=pgrp)
    panel.texture = _plate(low, pw, ph, 20 * U, pal["surface"] or low.theme["surface"],
                           pal["line"] or low.theme["line"])
    panel.shadow = [{"dx": 0.0, "dy": round(46 * U, 2), "blur": round(110 * U, 2), "spread": 0.0,
                     "color": "#000000", "inset": False, "opacity": 0.42}]
    tex = _cover_asset(low, shot.get("path"), pw, ph, f"{b.sid}-panelimg", round_all=20 * U)
    if tex:
        img = b.el(f"{b.sid}-img", "sprite", panel_cx, panel_cy, pw, ph, anchor=(0.5, 0.5),
                   group=pgrp)
        img.texture = tex

    hole_cx = panel_x + (fx + fw / 2) * pw
    hole_cy = panel_y + (fy + fh_ / 2) * ph
    hole_w, hole_h = fw * pw, fh_ * ph
    t_hole = _clamp(dur * 0.22, 0.4, 0.85)
    t_clone = t_hole + 0.3
    t_card = t_clone + 0.28
    margin = int(round(0.08 * max(W, H)))
    dim = b.el(f"{b.sid}-dim", "sprite", W / 2, H / 2, W + 2 * margin, H + 2 * margin,
               anchor=(0.5, 0.5), group=pgrp)
    dim.texture = _dim_hole_sprite(low, W, H, (panel_x + fx * pw, panel_y + fy * ph, hole_w, hole_h),
                                   16 * U, "#07080b", 0.64, margin=margin)
    dim.kf("opacity", t_hole, 0.55, 0.0, 1.0, "kfOut")

    bw = max(1.0, 2 * U)
    hole = _make_svg(b, f"{b.sid}-hole", hole_cx, hole_cy, hole_w, hole_h, [0, 0, hole_w, hole_h],
                     [{"d": _rounded_rect_path(bw / 2, bw / 2, hole_w - bw, hole_h - bw,
                                               max(0.0, 16 * U - bw / 2)),
                       "stroke": _hex(pal["primary"] or low.theme["primary"]), "stroke_width": bw,
                       "fill": "none", "line_cap": "round", "line_join": "round"}],
                     anchor=(0.5, 0.5), group=pgrp,
                     shadow=[{"dx": 0.0, "dy": 0.0, "blur": round(38 * U, 2), "spread": 0.0,
                              "color": _rgb6(pal["primary"] or low.theme["primary"]), "inset": False,
                              "opacity": 1.0}])
    hole.kf("opacity", t_hole, 0.55, 0.0, 1.0, "kfOut")
    hole.kf("sx", t_hole, 0.55, 0.985, 1.0, "kfOut")
    hole.kf("sy", t_hole, 0.55, 0.985, 1.0, "kfOut")

    clone_tex = _spot_clone_asset(low, shot.get("path"), pw, ph, fx, fy, fw, fh_, bw, 16 * U,
                                  pal["primary"] or low.theme["primary"])
    if clone_tex:
        cimg = b.el(f"{b.sid}-clone", "sprite", hole_cx, hole_cy, hole_w + 2 * bw, hole_h + 2 * bw,
                    anchor=(0.5, 0.5), group=pgrp)
        cimg.texture = clone_tex
        cimg.shadow = [
            {"dx": 0.0, "dy": 0.0, "blur": round(46 * U, 2), "spread": 0.0,
             "color": _rgb6(pal["primary"] or low.theme["primary"]), "inset": False, "opacity": 1.0},
            {"dx": 0.0, "dy": round(26 * U, 2), "blur": round(54 * U, 2), "spread": 0.0,
             "color": "#000000", "inset": False, "opacity": 0.45}]
        cimg.kf("opacity", t_clone, 0.7, 0.0, 1.0, _backout(1.25))
        cimg.kf("sx", t_clone, 0.7, 1.0, 1.15, _backout(1.25))
        cimg.kf("sy", t_clone, 0.7, 1.0, 1.15, _backout(1.25))

    c_plate = b.el(f"{b.sid}-card", "sprite", card_x + card_w / 2, card_y + card_h / 2, card_w, card_h,
                   anchor=(0.5, 0.5))
    c_plate.texture = _plate(low, card_w, card_h, 20 * U, pal["surface"] or low.theme["surface"],
                             pal["line"] or low.theme["line"])
    c_plate.shadow = [{"dx": 0.0, "dy": round(34 * U, 2), "blur": round(84 * U, 2), "spread": 0.0,
                       "color": "#000000", "inset": False, "opacity": 0.42}]
    c_left = card_x + card_border + pad_card_x
    c_top = card_y + card_border + pad_card_y
    bar = b.el(f"{b.sid}-bar", "sprite", c_left, c_top, bar_w, bar_h, anchor=(0.0, 0.0))
    bar.texture = _plate(low, bar_w, bar_h, 99 * U, pal["primary"] or low.theme["primary"])
    lab_top = c_top + bar_h + 20 * U
    lab_w = max(1.0, max((L.adv(ln, fh, hw, label_fs, -0.02) for ln in lab_lines), default=1.0))
    c_lab = b.text_el(f"{b.sid}-lab", c_left, lab_top, lab_w, lab_h, "\n".join(lab_lines), fh, hw,
                      label_fs, pal["fg"] or low.theme["fg"], anchor=(0.0, 0.0), tracking=-0.02)
    card_els = [c_plate, bar, c_lab]
    if body_lines:
        b_top = lab_top + lab_h + 14 * U
        b_w = max(1.0, max((L.adv(ln, fb, 400, body_fs) for ln in body_lines), default=1.0))
        c_body = b.text_el(f"{b.sid}-cbody", c_left, b_top, b_w, body_h, "\n".join(body_lines), fb, 400,
                           body_fs, pal["muted"] or low.theme["muted"], anchor=(0.0, 0.0), tracking=0.0)
        card_els.append(c_body)
    if low.portrait:
        for e in card_els:
            e.kf("opacity", t_card, 0.65, 0.0, 1.0, "kfOut")
            e.kf("y", t_card, 0.65, 44 * U, 0.0, "kfOut")
    else:
        dx0 = (32 if side == "right" else -32) * U
        for e in card_els:
            e.kf("opacity", t_card, 0.65, 0.0, 1.0, "kfOut")
            e.kf("x", t_card, 0.65, dx0, 0.0, "kfOut")

    fcx = panel_x + (fx + fw / 2) * pw
    fcy = panel_y + (fy + fh_ / 2) * ph
    if low.portrait:
        x1, y1 = fcx, panel_y + (fy + fh_) * ph
        x2, y2 = fcx, card_y
    elif side == "right":
        x1, y1 = panel_x + (fx + fw) * pw, fcy
        x2, y2 = card_x, card_y + card_h / 2
    else:
        x1, y1 = panel_x + fx * pw, fcy
        x2, y2 = card_x + card_w, card_y + card_h / 2
    seg_len = math.hypot(x2 - x1, y2 - y1)
    d_path = f"M {_num_str(x1)} {_num_str(y1)} L {_num_str(x2)} {_num_str(y2)}"
    a, bb = b.span_frames()
    t_line = t_card + 0.08
    off_keys = []
    for k in range(a, bb + 1):
        loc = b.local_at(k)
        u = _clamp((loc - t_line) / 0.5, 0.0, 1.0)
        off_keys.append(seg_len * (1.0 - _pow2out(u)))
    keep = L._simplify(off_keys, 0.1)
    dash_track = {"keys": [{"t": a + ki, "v": round(off_keys[ki], 2)} for ki in keep]}
    conn = _make_svg(b, f"{b.sid}-conn", 0.0, 0.0, W, H, [0, 0, W, H],
                     [{"d": d_path, "stroke": _hex(pal["primary"] or low.theme["primary"]),
                       "stroke_width": max(2.0, 2.5 * U), "line_cap": "round", "fill": "none",
                       "dash": {"len": round(seg_len, 3), "offset": dash_track}}],
                     anchor=(0.0, 0.0))
    dot_r = max(4.0, 6 * U)
    dot = _make_svg(b, f"{b.sid}-dot", x1, y1, 2 * dot_r, 2 * dot_r, [0, 0, 2 * dot_r, 2 * dot_r],
                    [{"d": _circle_path(dot_r, dot_r, dot_r),
                      "fill": _hex(pal["primary"] or low.theme["primary"])}],
                    anchor=(0.5, 0.5))
    dot.kf("opacity", t_card + 0.45, 0.25, 0.0, 1.0, "power1.out")

    b.ev(t_hole + 0.12, "blip", -9, 0.15)
    b.ev(t_clone + 0.05, "blip", -7, 0.2)
    b.ev(t_card + 0.05, "swoosh", -7, 0.3 if side == "right" else -0.3)
    b.drift(0.008, dur=dur)


# --------------------------------------------------------------------------------------------------
# 10. orbit (shots_hero.js:286-342)
# --------------------------------------------------------------------------------------------------
def _tpl_orbit(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, hw = low.theme["font_heading"], low.theme["heading_weight"]
    pal = b.pal()
    motion = low.theme["motion"]
    dur = b.dur or 3.4
    raw_items = p.get("items") if isinstance(p.get("items"), list) else []
    items = raw_items[:8] if raw_items else [{"title": "", "icon": "spark"}]
    n = len(items)
    rx = W * (0.30 if low.portrait else 0.335)
    ry = H * 0.255 if low.portrait else rx * 0.40
    glow_w, glow_h = W * 0.62, H * 0.52
    glow = b.el(f"{b.sid}-glow", "sprite", W / 2, H / 2, glow_w, glow_h, anchor=(0.5, 0.5))
    glow.texture = _ellipse_glow_sprite(low, pal["primary"] or low.theme["primary"], glow_w, glow_h,
                                        0.66, 80 * U)
    glow.base_opacity = 0.30
    line_col = pal["line"] or low.theme["line"]
    ring = _make_svg(b, f"{b.sid}-ring", W / 2, H / 2, rx * 2, ry * 2, [0, 0, rx * 2, ry * 2],
                     [{"d": _ellipse_path(rx, ry, rx, ry), "stroke": _hex(line_col),
                       "stroke_width": max(1.0, 1.5 * U), "fill": "none",
                       "dash": {"len": float(_jsfixed(10 * U, 1)), "gap": float(_jsfixed(12 * U, 1))}}],
                     anchor=(0.5, 0.5))
    center_name = str(p.get("center") or "")
    clen = max(1, len(center_name))
    cfs = (116 if clen <= 6 else 94 if clen <= 10 else 74 if clen <= 16 else 58) * U * (0.8 if low.portrait else 1.0)
    hl = [x for x in str(p.get("highlight") or "").split() if x]
    if center_name:
        line_h = cfs * 1.08
        before = len(b.elements)
        L._word_masks(b, f"{b.sid}-center", [center_name], cfs, fh, hw,
                      pal["fg"] or low.theme["fg"], hl, line_h, reveal_t=0.08, reveal_dur=0.65,
                      stagger=0.055, rot=4.0, tracking=-0.025)
        for e in b.elements[before:]:
            L._move_el(e, W / 2, H / 2 - line_h / 2)
    total = math.pi * 0.9 * _clamp(dur / 3.5, 0.45, 1.25)
    a, bb = b.span_frames()
    frames = list(range(a, bb + 1))
    base_z = 1000 * (b.i + 1) + 100
    for i, it in enumerate(items):
        title = str(it.get("title") or it.get("name") or "") if isinstance(it, dict) else str(it)
        icon_name = (it.get("icon") if isinstance(it, dict) else None) or "spark"
        fs = (28 if len(title) > 16 else 29 if len(title) > 12 else 30) * U
        content_h = max(30 * U, fs * 1.21)
        ph = content_h + 36 * U
        adv = L.adv(title, fh, 600, fs, -0.01)
        pw = 28 * U * 2 + 30 * U + 14 * U + adv
        base_ang = -math.pi / 2 + i * 2 * math.pi / n
        t_in = 0.3 + i * 0.09
        grp = L.Group(0.0, 0.0, motion)
        plate = b.el(f"{b.sid}-p{i}", "sprite", 0.0, 0.0, pw, ph, anchor=(0.5, 0.5), group=grp)
        plate.texture = _plate(low, pw, ph, ph / 2, pal["surface"] or low.theme["surface"], line_col)
        plate.shadow = [{"dx": 0.0, "dy": round(18 * U, 2), "blur": round(44 * U, 2), "spread": 0.0,
                         "color": "#000000", "inset": False, "opacity": 0.30}]
        ic = L._make_icon(b, f"{b.sid}-p{i}i", icon_name, -pw / 2 + 28 * U + 15 * U, 0.0,
                          30 * U, 30 * U, pal["primary"] or low.theme["primary"], group=grp)
        te = b.text_el(f"{b.sid}-p{i}t", -pw / 2 + 28 * U + 30 * U + 14 * U, 0.0, max(1.0, adv),
                       fs * 1.21, title, fh, 600, fs, pal["fg"] or low.theme["fg"],
                       anchor=(0.0, 0.5), tracking=-0.01, group=grp)
        children = [plate, ic, te]
        for k in frames:
            loc = b.local_at(k)
            prog = _clamp(loc / dur, 0.0, 1.0)
            ang = total * prog + base_ang
            px = rx * math.cos(ang)
            py = ry * math.sin(ang)
            depth = (math.sin(ang) + 1.0) / 2.0
            oscale = 0.86 + 0.22 * depth
            zidx = 10 + _jsround(depth * 20.0)
            u = _clamp((loc - t_in) / 0.55, 0.0, 1.0)
            e_in = _backout(1.6)(u)
            iscale = 0.55 + 0.45 * e_in
            iop = _clamp(e_in, 0.0, 1.0)
            dop = 0.66 + 0.34 * depth
            blur = (1.0 - depth) * 3.0 * U
            bval = blur if blur > 0.4 else 0.0
            grp.override("x", k, W / 2 + px)
            grp.override("y", k, H / 2 + py)
            grp.override("scale", k, oscale)
            for slot, e in enumerate(children):
                e.override("sx", k, iscale)
                e.override("sy", k, iscale)
                e.override("opacity", k, _clamp(iop * dop, 0.0, 1.0))
                e.filter_frame("blur", k, bval)
                e.z_frame(k, base_z + zidx * 10 + slot)
        for e in children:
            e.z = base_z + 100
    b.ev(0.35, "shimmer", -12)
    b.drift(0.016, dur=dur)


# --------------------------------------------------------------------------------------------------
# 11. network (shots_space.js:175-307)
# --------------------------------------------------------------------------------------------------
def _quad_lut(p0, p1, p2, n=512):
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        pts.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                    mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    return pts, cum


def _quad_at(lut, u: float):
    pts, cum = lut
    total = cum[-1] or 1.0
    target = (((u % 1.0) + 1.0) % 1.0) * total
    lo, hi = 0, len(cum) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if cum[mid] < target:
            lo = mid + 1
        else:
            hi = mid
    k = max(1, lo)
    seg = (cum[k] - cum[k - 1]) or 1.0
    f = (target - cum[k - 1]) / seg
    a, b = pts[k - 1], pts[k]
    return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f


def _tpl_network(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    pal = b.pal()
    motion = low.theme["motion"]
    dur = b.dur or 3.6
    name = str(p.get("center") or (low.board.get("product") or {}).get("name") or "Keepframe")
    raw = [str(x).strip() for x in (p.get("nodes") if isinstance(p.get("nodes"), list) else []) if str(x).strip()]
    nodes = (raw if raw else ["Students", "Staff", "Faculty", "Researchers"])[:8]
    while len(nodes) < 3:
        nodes.append(["Students", "Staff", "Faculty"][len(nodes)])
    n = len(nodes)
    caption = "" if p.get("caption") is None else str(p.get("caption"))
    cx, cy = W / 2, H * ((0.45 if low.portrait else 0.43) if caption else 0.5)
    max_len = max((len(s) for s in nodes), default=1)
    node_fs_u = 38 if max_len <= 8 else 34 if max_len <= 12 else 30 if max_len <= 15 else 26
    est_pill = max_len * node_fs_u * U * 0.62 + 2 * 22 * U
    rx = _clamp(W * 0.5 - est_pill / 2 - W * 0.07, W * 0.19, W * (0.33 if low.portrait else 0.34))
    ry = H * (0.235 if caption else 0.25) if low.portrait else rx * 0.40
    for _ in range(5):
        perim = math.pi * (3 * (rx + ry) - math.sqrt((3 * rx + ry) * (rx + 3 * ry)))
        if est_pill <= perim / n * 0.86 or node_fs_u <= 22:
            break
        node_fs_u -= 2
        est_pill = max_len * node_fs_u * U * 0.62 + 2 * 22 * U
        rx = _clamp(W * 0.5 - est_pill / 2 - W * 0.07, W * 0.19, W * (0.33 if low.portrait else 0.34))
        ry = H * (0.235 if caption else 0.25) if low.portrait else rx * 0.40
    STEPS = 720
    per = []
    acc = 0.0
    prev = (cx + rx, cy)
    for k in range(STEPS + 1):
        a = k / STEPS * math.pi * 2
        pt = (cx + rx * math.cos(a), cy + ry * math.sin(a))
        if k:
            acc += math.hypot(pt[0] - prev[0], pt[1] - prev[1])
        per.append(acc)
        prev = pt
    total_len = acc or 1.0

    def point_at(u):
        target = (((u % 1.0) + 1.0) % 1.0) * total_len
        lo, hi = 0, STEPS
        while lo < hi:
            mid = (lo + hi) >> 1
            if per[mid] < target:
                lo = mid + 1
            else:
                hi = mid
        k = max(1, lo)
        seg = (per[k] - per[k - 1]) or 1.0
        f = (target - per[k - 1]) / seg
        a0 = (k - 1) / STEPS * math.pi * 2
        a1 = k / STEPS * math.pi * 2
        ang = a0 + (a1 - a0) * f
        return cx + rx * math.cos(ang), cy + ry * math.sin(ang)

    geo = []
    for i, lab in enumerate(nodes):
        u = 0.75 + 0.5 / n + i / n
        x, y = point_at(u)
        ang = math.atan2(y - cy, x - cx)
        off = (16 * U if i % 2 else -16 * U)
        x += math.cos(ang) * off
        y += math.sin(ang) * off
        mx, my = (cx + x) / 2, (cy + y) / 2
        dx, dy = x - cx, y - cy
        dist = math.hypot(dx, dy) or 1.0
        bend = (dist * 0.12 if i % 2 else -dist * 0.12)
        qx = mx - dy / dist * bend
        qy = my + dx / dist * bend
        p0 = (float(_jsfixed(cx, 1)), float(_jsfixed(cy, 1)))
        p1 = (float(_jsfixed(qx, 1)), float(_jsfixed(qy, 1)))
        p2 = (float(_jsfixed(x, 1)), float(_jsfixed(y, 1)))
        d = f"M {_jsfixed(cx, 1)} {_jsfixed(cy, 1)} Q {_jsfixed(qx, 1)} {_jsfixed(qy, 1)} {_jsfixed(x, 1)} {_jsfixed(y, 1)}"
        lut = _quad_lut(p0, p1, p2)
        geo.append({"x": x, "y": y, "d": d, "lut": lut, "len": lut[1][-1] or 1.0})

    base_z = 1000 * (b.i + 1)
    glow_w, glow_h = W * 0.70, H * 0.56
    glow = b.el(f"{b.sid}-glow", "sprite", W / 2, H / 2, glow_w, glow_h, anchor=(0.5, 0.5),
                z=base_z + 10)
    glow.texture = _ellipse_glow_sprite(low, _alpha(pal["primary"] or low.theme["primary"], 0.30),
                                        glow_w, glow_h, 0.66, 60 * U)
    glow.base_opacity = 0.38

    line_col = pal["line"] or low.theme["line"]
    ghost = _make_svg(b, f"{b.sid}-ghost", 0.0, 0.0, W, H, [0, 0, W, H],
                      [{"d": g["d"], "stroke": _hex(line_col), "stroke_width": 1.2 * U,
                        "fill": "none"} for g in geo], anchor=(0.0, 0.0), z=base_z + 20)
    a, bb = b.span_frames()
    frames = list(range(a, bb + 1))
    line_paths = []
    for i, g in enumerate(geo):
        t0 = 0.16 + i * 0.07
        vals = []
        for k in frames:
            loc = b.local_at(k)
            u = _clamp((loc - t0) / 0.6, 0.0, 1.0)
            vals.append(g["len"] * (1.0 - _pow2out(u)))
        keep = L._simplify(vals, 0.05)
        offset = {"keys": [{"t": frames[ki], "v": round(vals[ki], 2)} for ki in keep]}
        line_paths.append({"d": g["d"], "stroke": _hex(pal["primary"] or low.theme["primary"]),
                           "stroke_width": 2.2 * U, "line_cap": "round", "fill": "none",
                           "dash": {"len": round(g["len"], 3), "offset": offset}})
    lines = _make_svg(b, f"{b.sid}-lines", 0.0, 0.0, W, H, [0, 0, W, H], line_paths,
                      anchor=(0.0, 0.0), z=base_z + 21,
                      shadow=[{"dx": 0.0, "dy": 0.0, "blur": round(6 * U, 2), "spread": 0.0,
                               "color": _rgb6(pal["primary"] or low.theme["primary"]),
                               "inset": False, "opacity": 0.70}])

    dot_r = 5.5 * U
    for i in range(n):
        lut = geo[i]["lut"]
        dot = _make_svg(b, f"{b.sid}-dot{i}", 0.0, 0.0, 2 * dot_r, 2 * dot_r,
                        [0, 0, 2 * dot_r, 2 * dot_r],
                        [{"d": _circle_path(dot_r, dot_r, dot_r),
                          "fill": _hex(low.theme["accent"])}],
                        anchor=(0.5, 0.5), z=base_z + 22 + i,
                        shadow=[{"dx": 0.0, "dy": 0.0, "blur": round(8 * U, 2), "spread": 0.0,
                                 "color": _rgb6(low.theme["accent"]), "inset": False, "opacity": 1.0}])
        for k in frames:
            loc = b.local_at(k)
            t_eff = _clamp(loc, 0.0, dur)
            u = ((t_eff * (0.45 + 0.06 * (i % 3)) + i / max(1, n)) % 1.0 + 1.0) % 1.0
            px, py = _quad_at(lut, u)
            op = min(1.0, t_eff / 0.4) * min(1.0, math.sin(math.pi * u) * 1.6)
            dot.override("x", k, px)
            dot.override("y", k, py)
            dot.override("opacity", k, op)

    fs_u = 46 if len(name) <= 5 else 40 if len(name) <= 9 else 34 if len(name) <= 14 else 29
    cfs = fs_u * U
    c_adv = L.adv(name, fh, hw, cfs, -0.02)
    core_w = c_adv + 2 * 34 * U
    core_h = cfs * 1.21 + 2 * 18 * U
    core_grp = L.Group(cx, cy, motion)
    core_grp.kf("scale", 0.04, 0.7, 0.6, 1.0, _backout(1.7))
    core_grp.kf("opacity", 0.04, 0.7, 0.0, 1.0, _backout(1.7))
    core = b.el(f"{b.sid}-core", "sprite", cx, cy, core_w, core_h, anchor=(0.5, 0.5),
                group=core_grp, z=base_z + 60)
    core.texture = _core_pill_sprite(low, core_w, core_h, pal["primary"] or low.theme["primary"])
    core.shadow = [{"dx": 0.0, "dy": round(22 * U, 2), "blur": round(52 * U, 2), "spread": 0.0,
                    "color": "#000000", "inset": False, "opacity": 0.32}]
    ctext = b.text_el(f"{b.sid}-ctext", cx, cy, c_adv, cfs * 1.21, name, fh, hw, cfs, "#ffffff",
                      anchor=(0.5, 0.5), tracking=-0.02, group=core_grp)
    ctext.z = base_z + 61
    ring = b.el(f"{b.sid}-cring", "sprite", cx, cy, core_w, core_h, anchor=(0.5, 0.5),
                z=base_z + 62)
    ring.texture = _plate(low, core_w, core_h, core_h / 2, "#00000000",
                          pal["primary"] or low.theme["primary"], 2 * U)
    _hidden(ring)
    ring.kf("opacity", 0.12, 1.1, 0.55, 0.0, "power2.out")
    ring.kf("sx", 0.12, 1.1, 0.9, 1.9, "power2.out")
    ring.kf("sy", 0.12, 1.1, 0.9, 1.9, "power2.out")

    nfs = node_fs_u * U
    dot_d = 0.5 * nfs
    gap_n = 0.5 * nfs
    for i, lab in enumerate(nodes):
        g = geo[i]
        adv = L.adv(lab, fh, 600, nfs, -0.01)
        pill_w = 22 * U * 2 + dot_d + gap_n + adv
        pill_h = max(dot_d, nfs * 1.21) + 2 * 13 * U
        t_in = 0.18 + i * 0.1
        grp = L.Group(g["x"], g["y"], motion)
        grp.kf("scale", t_in, 0.55, 0.5, 1.0, _backout(1.8))
        grp.kf("opacity", t_in, 0.55, 0.0, 1.0, _backout(1.8))
        plate = b.el(f"{b.sid}-n{i}", "sprite", g["x"], g["y"], pill_w, pill_h, anchor=(0.5, 0.5),
                     group=grp, z=base_z + 50 + i * 4)
        plate.texture = _plate(low, pill_w, pill_h, pill_h / 2, pal["surface"] or low.theme["surface"],
                               line_col)
        plate.shadow = [{"dx": 0.0, "dy": round(14 * U, 2), "blur": round(34 * U, 2), "spread": 0.0,
                         "color": "#000000", "inset": False, "opacity": 0.22}]
        dot_x = g["x"] - pill_w / 2 + 22 * U + dot_d / 2
        ndot = _make_svg(b, f"{b.sid}-nd{i}", dot_x, g["y"], dot_d, dot_d, [0, 0, dot_d, dot_d],
                         [{"d": _circle_path(dot_d / 2, dot_d / 2, dot_d / 2),
                           "fill": _hex(pal["primary"] or low.theme["primary"])}],
                         anchor=(0.5, 0.5), group=grp, z=base_z + 51 + i * 4,
                         shadow=[{"dx": 0.0, "dy": 0.0, "blur": round(10 * U, 2), "spread": 0.0,
                                  "color": _rgb6(pal["primary"] or low.theme["primary"]),
                                  "inset": False, "opacity": 1.0}])
        nt = b.text_el(f"{b.sid}-nt{i}", g["x"] - pill_w / 2 + 22 * U + dot_d + gap_n, g["y"],
                       max(1.0, adv), nfs * 1.21, lab, fh, 600, nfs, pal["fg"] or low.theme["fg"],
                       anchor=(0.0, 0.5), tracking=-0.01, group=grp)
        nt.z = base_z + 52 + i * 4

    if caption:
        cap_fs = (34 if low.portrait else 32) * U
        cap_hl = [x for x in str(p.get("captionHighlight") or "").split() if x]
        cap_t = _clamp(0.8, 0.4, max(0.4, dur - 0.8))
        lines_cap = []
        for src in caption.split("\n"):
            lines_cap.extend(L.wrap(src, 0.80 * W, lambda t: L.adv(t, fb, 500, cap_fs, 0.0)) or [""])
        cap_h = len(lines_cap) * cap_fs * 1.3
        before = len(b.elements)
        L._word_masks(b, f"{b.sid}-cap", lines_cap, cap_fs, fb, 500,
                      pal["muted"] or low.theme["muted"], cap_hl, cap_fs * 1.3,
                      reveal_t=cap_t, reveal_dur=0.6, stagger=0.05, rot=4.0, tracking=0.0)
        for e in b.elements[before:]:
            L._move_el(e, W / 2, 0.89 * H - cap_h)
            e.z = base_z + 70
    else:
        cap_t = 0.0

    b.cam.kf("scale", 0.0, dur, 1.0, 1.045, "sine.inOut")
    b.cam.kf("x", 0.0, dur, 0.0, -W * 0.006, "sine.inOut")
    b.cam.kf("y", 0.0, dur, 0.0, -H * 0.005, "sine.inOut")

    b.ev(0.06, "pop", -8, 0)
    for i in range(n):
        if i < 5:
            t = 0.18 + i * 0.1
            b.ev(t + 0.04, "pop", -10, _clamp((geo[i]["x"] / W - 0.5) * 1.6, -0.5, 0.5))
    for i in range(n):
        if i < 4:
            b.ev(0.2 + i * 0.07, "tick", -14, _clamp((geo[i]["x"] / W - 0.5) * 1.2, -0.4, 0.4))
    if caption:
        b.ev(cap_t, "shimmer", -14, 0.1)


# --------------------------------------------------------------------------------------------------
# 12. cards_dof (shots_more.js:146-212)
# --------------------------------------------------------------------------------------------------
def _tpl_cards_dof(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    pal = b.pal()
    motion = low.theme["motion"]
    items = (p.get("items") or [])[:7] if isinstance(p.get("items"), list) else []
    lst = items if items else [{"title": "", "icon": "spark"}]
    card_w = W * 0.64 if low.portrait else min(520 * U, W * 0.30)
    card_h = min(H * 0.26, 480 * U) if low.portrait else 440 * U
    gap_px = 36 * U
    stride = card_w + gap_px
    STEP, MOVE = 0.65, 0.42
    start_idx = 1 if len(lst) > 2 else 0
    focus_count = max(1, min(len(lst) - start_idx, math.floor(b.dur / STEP) or 1))

    def centre_x(f):
        return W / 2 - (f * stride + card_w / 2)

    def pan(f):
        return _clamp((f - (len(lst) - 1) / 2.0) / max(1, len(lst) - 1), -0.5, 0.5)

    row_x = L.Ops(centre_x(start_idx))
    row_x.set(0.0, centre_x(start_idx))
    groups = [L.Group(i * stride + card_w / 2, H / 2, motion) for i in range(len(lst))]
    rings = []
    a, bb = b.span_frames()
    frames = list(range(a, bb + 1))
    radius = low.theme["radius_px"]
    content_left_off = 1.0 + 42 * U
    content_w = card_w - 2 * 1.0 - 2 * 42 * U
    card_left0 = -card_w / 2
    card_top0 = H / 2 - card_h / 2
    content_top = card_top0 + content_left_off
    icon_sz = 88 * U
    title_top_off = content_top + icon_sz + 34 * U

    for i, it in enumerate(lst):
        grp = groups[i]
        cx0 = i * stride + card_w / 2
        grp.kf("opacity", 0.0, 0.4, 0.0, 1.0, "power1.out")
        for k in frames:
            grp.override("x", k, row_x.value(b.local_at(k)))
        title = str(it.get("title") or "") if isinstance(it, dict) else str(it)
        body = str(it.get("body") or "") if isinstance(it, dict) else ""
        icon_name = (it.get("icon") if isinstance(it, dict) else None) or "spark"
        t_fs = ((40 if low.portrait else 44) * U) if len(title) > 13 else 50 * U
        t_lines = L.wrap(title, content_w, lambda t: L.adv(t, fh, hw, t_fs, -0.02)) if title else [""]
        t_h = len(t_lines) * t_fs * 1.12
        b_lines = []
        b_fs = 26 * U
        if body:
            b_lines = L.wrap(body, content_w, lambda t: L.adv(t, fb, 400, b_fs))
        b_h = len(b_lines) * b_fs * 1.5 if b_lines else 0.0
        elems = []
        plate = b.el(f"{b.sid}-c{i}", "sprite", cx0, H / 2, card_w, card_h, anchor=(0.5, 0.5),
                     group=grp)
        plate.texture = _plate(low, card_w, card_h, radius, pal["surface"] or low.theme["surface"],
                               pal["line"] or low.theme["line"])
        plate.shadow = [{"dx": 0.0, "dy": round(34 * U, 2), "blur": round(80 * U, 2), "spread": 0.0,
                         "color": "#000000", "inset": False, "opacity": 0.28}]
        elems.append(plate)
        tile_cx = cx0 - card_w / 2 + content_left_off + icon_sz / 2
        tile_cy = H / 2 - card_h / 2 + content_top + icon_sz / 2
        tile = b.el(f"{b.sid}-c{i}i", "sprite", tile_cx, tile_cy, icon_sz, icon_sz, anchor=(0.5, 0.5),
                    group=grp)
        tile.texture = _plate(low, icon_sz, icon_sz, 22 * U, pal["primary"] or low.theme["primary"])
        elems.append(tile)
        ic = L._make_icon(b, f"{b.sid}-c{i}svg", icon_name, tile_cx, tile_cy, icon_sz * 0.55,
                          icon_sz * 0.55, pal["fg"] or low.theme["fg"], group=grp)
        elems.append(ic)
        t_left = cx0 - card_w / 2 + content_left_off
        t_top = H / 2 - card_h / 2 + title_top_off
        t_w = max(1.0, max((L.adv(ln, fh, hw, t_fs, -0.02) for ln in t_lines), default=1.0))
        te = b.text_el(f"{b.sid}-c{i}t", t_left, t_top, t_w, t_h, "\n".join(t_lines), fh, hw, t_fs,
                       pal["fg"] or low.theme["fg"], anchor=(0.0, 0.0), tracking=-0.02, group=grp,
                       bleed=True)
        elems.append(te)
        if b_lines:
            b_top = t_top + t_h + 16 * U
            b_w = max(1.0, max((L.adv(ln, fb, 400, b_fs) for ln in b_lines), default=1.0))
            be = b.text_el(f"{b.sid}-c{i}b", t_left, b_top, b_w, b_h, "\n".join(b_lines), fb, 400, b_fs,
                           pal["muted"] or low.theme["muted"], anchor=(0.0, 0.0), tracking=0.0,
                           group=grp, bleed=True)
            elems.append(be)
            skel_top = b_top + b_h + 36 * U
        else:
            skel_top = t_top + t_h + 36 * U
        for j, pct in enumerate((82, 58, 70)):
            bw_ = content_w * pct / 100.0
            bar = b.el(f"{b.sid}-c{i}sk{j}", "sprite", t_left, skel_top + j * (11 * U + 13 * U),
                       bw_, 11 * U, anchor=(0.0, 0.0), group=grp)
            bar.texture = _plate(low, bw_, 11 * U, 99 * U, pal["line"] or low.theme["line"])
            elems.append(bar)
        ring_w, ring_h = card_w + 20 * U, card_h + 20 * U
        ring = _make_svg(b, f"{b.sid}-c{i}r", cx0, H / 2, ring_w, ring_h, [0, 0, ring_w, ring_h],
                         [{"d": _rounded_rect_path(1.5 * U, 1.5 * U, ring_w - 3 * U, ring_h - 3 * U,
                                                   radius + 12 * U - 1.5 * U),
                           "stroke": _hex(pal["primary"] or low.theme["primary"]),
                           "stroke_width": 3 * U, "fill": "none", "line_cap": "round",
                           "line_join": "round"}],
                         anchor=(0.5, 0.5), group=grp,
                         shadow=[{"dx": 0.0, "dy": 0.0, "blur": round(30 * U, 2), "spread": 0.0,
                                  "color": _rgb6(pal["primary"] or low.theme["primary"]),
                                  "inset": False, "opacity": 1.0}])
        _hidden(ring)
        ring.ops["sx"].base = 1.0
        ring.ops["sy"].base = 1.0
        elems.append(ring)
        rings.append(ring)
        for k in frames:
            loc = b.local_at(k)
            rx_now = row_x.value(loc)
            d = abs(rx_now + i * stride + card_w / 2 - W / 2)
            blur = _clamp((d - 170 * U) * 0.02, 0.0, max(6.0, 15 * U))
            bright = 1.0 - _clamp(d / (W * 2.2), 0.0, 0.32)
            bval = blur if blur > 0.3 else 0.0
            brval = bright if bright < 0.99 else 1.0
            for e in elems:
                e.filter_frame("blur", k, bval)
                e.filter_frame("brightness", k, brval)

    last_arrival = 0.0
    for k in range(focus_count):
        f = start_idx + k
        arrival = 0.12 if k == 0 else k * STEP + MOVE
        last_arrival = arrival
        if k > 0:
            move_start = k * STEP
            row_x.to(move_start, MOVE, centre_x(f), _kf("kfInOut", motion))
            groups[f - 1].to("scale", move_start, 0.3, 1.0, "power2.out")
            b.ev(move_start + 0.05, "tick", -12, pan(f))
            rings[f - 1].to("opacity", arrival, 0.2, 0.0, "power2.in")
            rings[f - 1].to("sx", arrival, 0.2, 1.1, "power2.in")
            rings[f - 1].to("sy", arrival, 0.2, 1.1, "power2.in")
        groups[f].to("scale", arrival, 0.38, 1.08, "back.out(1.7)")
        rings[f].ops["opacity"].from_to(arrival, 0.38, 0.0, 1.0, _backout(1.8))
        rings[f].ops["sx"].from_to(arrival, 0.38, 1.16, 1.0, _backout(1.8))
        rings[f].ops["sy"].from_to(arrival, 0.38, 1.16, 1.0, _backout(1.8))
        b.ev(arrival, "pop", -8, pan(f))
    tail_start = last_arrival + 0.38
    remaining = b.dur - tail_start
    if remaining > 0.25:
        delta = float(_jsfixed(min(320 * U, remaining * 90 * U), 1))
        v0 = row_x.value(tail_start)
        row_x.from_to(tail_start, remaining, v0, v0 - delta, None, immediate=False)


# --------------------------------------------------------------------------------------------------
# 13. macro_ui (shots_kinetic.js:174-351)
# --------------------------------------------------------------------------------------------------
def _ghost_sprite(low, gw, gh, radius, surface, line, fg, primary):
    W, H = max(1, int(round(gw))), max(1, int(round(gh)))
    key = ("ghost", W, H, round(radius, 2), _hex(surface), _hex(line), _hex(fg), _hex(primary))
    if key in low.assets:
        return low.assets[key]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sr, sg, sb, sa = L._parse_colour(surface)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=min(radius, W / 2, H / 2),
                        fill=(round(sr * 255), round(sg * 255), round(sb * 255), round(sa * 255)))
    lr, lg, lb, la = L._parse_colour(line)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=min(radius, W / 2, H / 2),
                        outline=(round(lr * 255), round(lg * 255), round(lb * 255), round(la * 255)),
                        width=1)
    pad_x, pad_y = 0.08 * W, 0.09 * H
    content_w = W - 2 * pad_x
    mix = L._parse_colour(L.color_mix_srgb(fg, 14, "transparent", 86))
    mfill = (round(mix[0] * 255), round(mix[1] * 255), round(mix[2] * 255), round(mix[3] * 255))
    pr, pg, pb, pa = L._parse_colour(primary)
    pfill = (round(pr * 255), round(pg * 255), round(pb * 255), round(pa * 255))
    gap_y = 0.07 * H
    gap_x = 0.05 * content_w
    y = pad_y
    d_c = 0.12 * content_w
    row_h = max(d_c, 14.0)
    d.ellipse([pad_x, y + (row_h - d_c) / 2, pad_x + d_c, y + (row_h + d_c) / 2], fill=mfill)
    d.rectangle([pad_x + d_c + gap_x, y + (row_h - 14) / 2,
                 pad_x + d_c + gap_x + 0.46 * content_w, y + (row_h + 14) / 2], fill=mfill)
    y += row_h + gap_y
    d.rectangle([pad_x, y, pad_x + 0.72 * content_w, y + 14], fill=mfill)
    y += 14 + gap_y
    sq = 0.16 * content_w
    row_h2 = max(sq, 14.0)
    d.rounded_rectangle([pad_x, y + (row_h2 - sq) / 2, pad_x + sq, y + (row_h2 + sq) / 2],
                        radius=0.18 * sq, fill=pfill)
    d.rectangle([pad_x + sq + gap_x, y + (row_h2 - 14) / 2,
                 pad_x + sq + gap_x + 0.44 * content_w, y + (row_h2 + 14) / 2], fill=mfill)
    y += row_h2 + gap_y
    d.rectangle([pad_x, y, pad_x + 0.58 * content_w, y + 14], fill=mfill)
    y += 14 + gap_y + 0.06 * content_w
    d.rectangle([pad_x, y, pad_x + 0.34 * content_w, y + 14], fill=mfill)
    mask = _round_mask(W, H, radius)
    img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (W, H), 0), mask))
    return _save_asset(low, key, "ghost", img)


def _vig_sprite(low, bg_colour):
    W, H = low.W, low.H
    key = ("kvig", W, H, _hex(bg_colour))
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx + 0.5 - W / 2) / (W / 2)
    ny = (yy + 0.5 - H / 2) / (H / 2)
    t = np.hypot(nx, ny) / math.sqrt(2.0)
    alpha = np.where(t <= 0.42, 0.0, 0.72 * np.clip((t - 0.42) / 0.58, 0.0, 1.0))
    r, g, b, _ = L._parse_colour(bg_colour)
    arr = np.dstack([np.full((H, W), r * 255), np.full((H, W), g * 255),
                     np.full((H, W), b * 255), alpha * 255]).astype(np.uint8)
    return _save_asset(low, key, "kvig", Image.fromarray(arr, "RGBA"))


def _tpl_macro_ui(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    pal = b.pal()
    motion = low.theme["motion"]
    dur = max(1.2, b.dur or 3.5)
    target = "button" if p.get("target") == "button" else "input"
    ui = p.get("ui") if isinstance(p.get("ui"), dict) else {}
    nodes = [nd for nd in (ui.get("nodes") if isinstance(ui.get("nodes"), list) else [])
             if isinstance(nd, dict) and isinstance(nd.get("box"), list) and len(nd.get("box")) == 4]
    node = next((nd for nd in nodes if nd.get("type") == target), None) \
        or next((nd for nd in nodes if nd.get("type") == ("button" if target == "input" else "input")), None)
    icon_name = p.get("icon") or (node.get("icon") if node else None) or "spark"
    text = str(p.get("text") if p.get("text") is not None else ((node.get("text") if node else None) or ""))
    S = min(W, H) / 1080.0
    floor_fs = 26 * S * 1.06
    t_click = _clamp(dur * 0.34, 0.65, 1.5)
    t_arrive = t_click - 0.22
    t_glide = max(0.12, t_arrive - 0.7)

    b.cam.kf("scale", 0.0, dur, 1.035, 1.09, "sine.inOut")
    b.cam.kf("x", 0.0, dur, -10 * U, 10 * U, "sine.inOut")

    gw, gh = (W * 0.94, H * 0.52) if low.portrait else (W * 0.9, H * 0.68)
    ghost = b.el(f"{b.sid}-ghost", "sprite", W / 2, H / 2, gw, gh, anchor=(0.5, 0.5))
    ghost.texture = _ghost_sprite(low, gw, gh, low.theme["radius_px"] * 1.4,
                                  pal["surface"] or low.theme["surface"], pal["line"] or low.theme["line"],
                                  pal["fg"] or low.theme["fg"], pal["primary"] or low.theme["primary"])
    ghost.shadow = [{"dx": 0.0, "dy": round(30 * U, 2), "blur": round(80 * U, 2), "spread": 0.0,
                     "color": "#000000", "inset": False, "opacity": 0.30}]
    ghost.filter_kf("blur", 0.0, 1.1, 26 * U, 15 * U, "power1.out")
    ghost.filter_kf("brightness", 0.0, 1.1, 0.72, 0.88, "power1.out")
    ghost.kf("opacity", 0.0, 1.1, 0.45, 0.9, "power1.out")

    glow_w, glow_h = W * 0.66, H * 0.56
    glow = b.el(f"{b.sid}-glow", "sprite", W / 2, H / 2, glow_w, glow_h, anchor=(0.5, 0.5))
    glow.texture = _ellipse_glow_sprite(low, pal["primary"] or low.theme["primary"], glow_w, glow_h,
                                        0.68, 70 * U)
    glow.base_opacity = 0.38
    vig = b.el(f"{b.sid}-vig", "sprite", 0.0, 0.0, W, H, anchor=(0.0, 0.0))
    vig.texture = _vig_sprite(low, pal["bg"] or low.theme["bg"])

    ctrl_grp = L.Group(W / 2, H / 2, motion)
    ctrl_grp.kf("scale", 0.04, 0.65, 0.92, 1.0, "kfOut")
    ctrl_grp.kf("opacity", 0.04, 0.65, 0.0, 1.0, "kfOut")
    ctrl_grp.kf("y", 0.04, 0.65, 26 * U, 0.0, "kfOut")
    ctrl_grp.kf("scale", t_click, 0.07, 1.0, 0.985, "power1.inOut", immediate=False)
    ctrl_grp.kf("scale", t_click + 0.07, 0.07, 0.985, 1.0, "power1.inOut", immediate=False)

    input_state = None
    a_sp, b_sp = b.span_frames()
    frames = list(range(a_sp, b_sp + 1))
    if target == "input":
        pill_w = W * 0.86 if low.portrait else W * 0.74
        ph_text = str(p.get("placeholder") or (node.get("placeholder") if node else None) or "Ask anything\u2026")
        longest = max(len(text), len(ph_text), 1)
        icon_area = 96 * U
        font_px = _clamp((pill_w - icon_area - 70 * U) / (longest * 0.52), floor_fs, 58 * U)
        pill_h = _clamp(font_px * 2.65, 110 * U, H * 0.30)
        radius = pill_h / 2
        if node and isinstance(node.get("box"), list) and node["box"][2] > 0:
            sc = pill_w / node["box"][2]
            pill_h = _clamp(node["box"][3] * sc, font_px * 2.9, H * 0.32)
            try:
                nr = float(node.get("radius", pill_h / 2))
            except (TypeError, ValueError):
                nr = pill_h / 2
            radius = _clamp(nr * sc, 6 * U, pill_h / 2)
        pill_left = W / 2 - pill_w / 2
        fill = _k_col(node.get("fill"), pal["surface"] or low.theme["surface"]) if node else (pal["surface"] or low.theme["surface"])
        border = _k_col(node.get("border"), pal["line"] or low.theme["line"]) if node else (pal["line"] or low.theme["line"])
        border_w = max(2.0, 2 * U) if node else 2.0
        primary = pal["primary"] or low.theme["primary"]
        base_color = _k_col(node.get("color"), primary) if node else primary
        plate = b.el(f"{b.sid}-pill", "sprite", W / 2, H / 2, pill_w, pill_h, anchor=(0.5, 0.5),
                     group=ctrl_grp)
        plate.texture = _plate(low, pill_w, pill_h, radius, fill, border, border_w)
        plate.shadow = [
            {"dx": 0.0, "dy": round(26 * U, 2), "blur": round(70 * U, 2), "spread": 0.0,
             "color": "#000000", "inset": False, "opacity": 0.42},
            {"dx": 0.0, "dy": 0.0, "blur": 0.0, "spread": 1.0, "color": _hex(pal["line"] or low.theme["line"]),
             "inset": False, "opacity": 1.0}]
        active = b.el(f"{b.sid}-pill-on", "sprite", W / 2, H / 2, pill_w, pill_h, anchor=(0.5, 0.5),
                      group=ctrl_grp)
        active.texture = _plate(low, pill_w, pill_h, radius, fill, primary, border_w)
        active.shadow = [
            {"dx": 0.0, "dy": round(26 * U, 2), "blur": round(70 * U, 2), "spread": 0.0,
             "color": "#000000", "inset": False, "opacity": 0.42},
            {"dx": 0.0, "dy": 0.0, "blur": round(44 * U, 2), "spread": 0.0,
             "color": _rgb6(primary), "inset": False, "opacity": 0.55}]
        for k in frames:
            loc = b.local_at(k)
            active.override("opacity", k, 1.0 if loc >= t_click + 0.01 else 0.0)
        ic_x = pill_left + 0.55 * font_px + 0.525 * font_px
        ic_size = font_px * 1.05
        ic = L._make_icon(b, f"{b.sid}-mic", icon_name, ic_x, H / 2, ic_size, ic_size, base_color,
                          group=ctrl_grp)
        ic_on = _make_svg(b, f"{b.sid}-micon", ic_x, H / 2, ic_size, ic_size, [0, 0, 24, 24],
                          [{"d": L.ICONS.get(icon_name) or L.ICONS["spark"], "stroke": _hex(primary),
                            "stroke_width": 2.0, "line_cap": "round", "line_join": "round",
                            "fill": _hex(primary)}],
                          anchor=(0.5, 0.5), group=ctrl_grp)
        for k in frames:
            loc = b.local_at(k)
            ic_on.override("opacity", k, 1.0 if loc >= t_click + 0.01 else 0.0)
        mtext_left = pill_left + 2.0 * font_px
        ph_el = b.text_el(f"{b.sid}-mph", mtext_left, H / 2, max(1.0, L.adv(ph_text, fb, 400, font_px)),
                          font_px * 1.21, ph_text, fb, 400, font_px, pal["muted"] or low.theme["muted"],
                          anchor=(0.0, 0.5), tracking=0.0, group=ctrl_grp)
        if text:
            t_type = t_click + 0.28
            avail = max(0.35, dur - t_type - 0.55)
            type_dur = min(len(text) * 0.055, avail)
            dur_eff = max(0.2, type_dur)
            typed_el = b.text_el(f"{b.sid}-mtext", mtext_left, H / 2, max(1.0, L.adv(text, fb, 400, font_px)),
                                 font_px * 1.21, text, fb, 400, font_px,
                                 _k_col(node.get("color"), pal["fg"] or low.theme["fg"]) if node else (pal["fg"] or low.theme["fg"]),
                                 anchor=(0.0, 0.5), tracking=0.0, group=ctrl_grp)
            typed_el.text_steps = _typing_steps(text, frames, b.local_at, t_type, dur_eff)
            first_k = next((k for k in frames if b.local_at(k) >= t_type and
                            _jsround(len(text) * _clamp((b.local_at(k) - t_type) / dur_eff, 0.0, 1.0)) > 0), None)
            if first_k is not None:
                ph_el.text_steps = [{"t": float(a_sp), "text": ph_text}, {"t": float(first_k), "text": ""}]
            else:
                ph_el.text_steps = [{"t": float(a_sp), "text": ph_text}]
        else:
            t_type, type_dur, dur_eff = t_click + 0.28, 0.0, 0.2
        caret_w = max(3.0, 0.09 * font_px)
        caret_h = 1.02 * font_px
        caret = b.el(f"{b.sid}-mcaret", "sprite", mtext_left, H / 2, caret_w, caret_h, anchor=(0.0, 0.5),
                     group=ctrl_grp)
        caret.texture = _plate(low, caret_w, caret_h, 2.0, primary)
        for k in frames:
            loc = b.local_at(k)
            n = _jsround(len(text) * _clamp((loc - t_type) / dur_eff, 0.0, 1.0)) if (text and loc >= t_type) else 0
            w_txt = L.adv(text[:n], fb, 400, font_px) if n > 0 else L.adv(ph_text, fb, 400, font_px)
            caret.override("x", k, mtext_left + w_txt + 0.08 * font_px)
        if text:
            _blink(caret, t_click, min(dur - 0.12, t_type + type_dur + 0.35))
        else:
            _blink(caret, t_click, dur - 0.1)
        click_pt = [pill_left + font_px * 0.55 + font_px * 1.05 + font_px * 0.5, H / 2]
        input_state = {"font_px": font_px, "t_type": t_type, "type_dur": type_dur}
    else:
        node_round = (not node) or (float(node.get("radius") or 0) >= min(node["box"][2], node["box"][3]) * 0.42)
        primary = pal["primary"] or low.theme["primary"]
        if node_round:
            D = _clamp(min(W, H) * (0.46 if low.portrait else 0.44), 180 * U, H * 0.52)
            fill_bg = _k_col(node.get("fill"), "") if node else ""
            plate = b.el(f"{b.sid}-round", "sprite", W / 2, H / 2, D, D, anchor=(0.5, 0.5),
                         group=ctrl_grp)
            if fill_bg:
                plate.texture = _plate(low, D, D, D / 2, fill_bg)
            else:
                plate.texture = _gradient_plate_sprite(
                    low, D, D, D / 2, [(0.0, primary), (1.0, low.theme["accent"] or primary)], 140.0)
            plate.shadow = [
                {"dx": 0.0, "dy": round(30 * U, 2), "blur": round(80 * U, 2), "spread": 0.0,
                 "color": "#000000", "inset": False, "opacity": 0.45},
                {"dx": 0.0, "dy": 0.0, "blur": round(60 * U, 2), "spread": 0.0,
                 "color": _rgb6(primary), "inset": False, "opacity": 0.45}]
            ic_col = _k_col(node.get("color"), "#ffffff") if node else "#ffffff"
            ic = L._make_icon(b, f"{b.sid}-ricon", icon_name, W / 2, H / 2, D * 0.44, D * 0.44,
                              ic_col, group=ctrl_grp)
            for e in (plate, ic):
                e.filter_set("brightness", t_click + 0.01, 1.18)
                e.filter_set("saturate", t_click + 0.01, 1.1)
            click_pt = [W / 2, H / 2]
            font_px = D * 0.44
            if text:
                cap_fs = 34 * U
                cap_el = b.text_el(f"{b.sid}-cap", W / 2, H / 2 + D / 2 + 34 * U,
                                   max(1.0, L.adv(text, fb, 400, cap_fs)), cap_fs * 1.21, text, fb, 400,
                                   cap_fs, pal["muted"] or low.theme["muted"], anchor=(0.5, 0.0),
                                   tracking=0.0)
                cap_el.kf("opacity", t_click + 0.12, 0.4, 0.0, 1.0, "kfOut")
                cap_el.kf("y", t_click + 0.12, 0.4, 10 * U, 0.0, "kfOut")
        else:
            bw = W * 0.66 if low.portrait else W * 0.44
            sc = bw / max(1.0, node["box"][2])
            bh = _clamp(node["box"][3] * sc, 96 * U, H * 0.3)
            brad = _clamp(float(node.get("radius", 16) or 16) * sc, 8 * U, bh / 2)
            font_px = _clamp(float(node.get("size", 20) or 20) * sc, floor_fs, 52 * U)
            fill_bg = _k_col(node.get("fill"), "") or (pal["surface"] or low.theme["surface"])
            border = _k_col(node.get("border"), "")
            bw_border = max(2.0, 2 * U) if border else 0.0
            plate = b.el(f"{b.sid}-rect", "sprite", W / 2, H / 2, bw, bh, anchor=(0.5, 0.5),
                         group=ctrl_grp)
            plate.texture = _plate(low, bw, bh, brad, fill_bg, border or None, bw_border or 1.0)
            plate.shadow = [{"dx": 0.0, "dy": round(26 * U, 2), "blur": round(70 * U, 2), "spread": 0.0,
                             "color": "#000000", "inset": False, "opacity": 0.42}]
            ic_col = _k_col(node.get("color"), "#ffffff") if node else "#ffffff"
            label = text or str(node.get("text") or "")
            ic_w = font_px * 1.15
            margin_r = font_px * 0.45
            adv = L.adv(label, fb, 400, font_px) if label else 0.0
            total_w = ic_w + (margin_r + adv if label else 0.0)
            ic_x = W / 2 - total_w / 2 + ic_w / 2
            ic = L._make_icon(b, f"{b.sid}-ricon", icon_name, ic_x, H / 2, ic_w, ic_w, ic_col,
                              group=ctrl_grp)
            elems = [plate, ic]
            if label:
                t_el = b.text_el(f"{b.sid}-rtext", W / 2 - total_w / 2 + ic_w + margin_r, H / 2,
                                 max(1.0, adv), font_px * 1.21, label, fb, 400, font_px, ic_col,
                                 anchor=(0.0, 0.5), tracking=0.0, group=ctrl_grp)
                elems.append(t_el)
            for e in elems:
                e.filter_set("brightness", t_click + 0.01, 1.15)
            click_pt = [W / 2, H / 2]

    rip_sz = 46 * U
    ripple = _make_svg(b, f"{b.sid}-ripple", click_pt[0], click_pt[1], rip_sz, rip_sz,
                       [0, 0, rip_sz, rip_sz],
                       [{"d": _circle_path(rip_sz / 2, rip_sz / 2, rip_sz / 2 - 2 * U),
                         "stroke": _hex(pal["primary"] or low.theme["primary"]),
                         "stroke_width": 4 * U, "fill": "none"}], anchor=(0.5, 0.5))
    ripple.kf("opacity", t_click, 0.55, 0.85, 0.0, "power2.out")
    ripple.kf("sx", t_click, 0.55, 0.3, 3.2, "power2.out")
    ripple.kf("sy", t_click, 0.55, 0.3, 3.2, "power2.out")

    cur_size = 158 * U
    cursor = _make_svg(b, f"{b.sid}-cursor", 0.08 * cur_size, 0.08 * cur_size, cur_size, cur_size,
                       [0, 0, 24, 24], L._cursor_svg_payload()["paths"], anchor=(0.08, 0.08),
                       shadow=[{"dx": 0.0, "dy": round(10 * U, 2), "blur": round(20 * U, 2),
                                "spread": 0.0, "color": "#000000", "inset": False, "opacity": 0.45}])
    tip_x = click_pt[0] - cur_size * 0.10
    tip_y = click_pt[1] - cur_size * 0.06
    start_x, start_y = W * 0.84, H * 0.82
    mid_x, mid_y = W * 0.74, H * 0.30
    d1 = max(0.2, (t_arrive - t_glide) * 0.55)
    d2 = max(0.2, (t_arrive - t_glide) * 0.45)
    cursor.kf("x", t_glide, d1, start_x, mid_x, "power2.out")
    cursor.kf("y", t_glide, d1, start_y, mid_y, "power2.out")
    cursor.kf("x", t_glide + d1, d2, mid_x, tip_x, "power3.out")
    cursor.kf("y", t_glide + d1, d2, mid_y, tip_y, "power3.out")
    cursor.kf("opacity", t_glide, 0.16, 0.0, 1.0, "power1.out")
    cursor.set("sx", t_click, 0.92)
    cursor.set("sy", t_click, 0.92)
    cursor.kf("sx", t_click + 0.09, 0.16, 0.92, 1.0, "power2.out", immediate=False)
    cursor.kf("sy", t_click + 0.09, 0.16, 0.92, 1.0, "power2.out", immediate=False)
    t_fade = t_click + 0.75
    if target == "input" and input_state is not None:
        font_px = input_state["font_px"]
        if text:
            t_type = input_state["t_type"]
            type_dur = input_state["type_dur"]
            dur_eff = max(0.2, type_dur)
            cursor.to("x", t_click + 0.22, 0.45, tip_x - cur_size * 0.5, "power2.out")
            cursor.to("y", t_click + 0.22, 0.45, tip_y + font_px * 1.15, "power2.out")
            t_fade = t_type + dur_eff + 0.3
        else:
            t_fade = min(dur - 0.35, t_click + 1.1)
    if t_fade < dur - 0.2:
        cursor.to("opacity", t_fade, 0.3, 0.0, "power1.out")

    b.ev(0.06, "whoosh", -5, -0.2)
    b.ev(t_glide + 0.03, "swoosh", -9, 0.25)
    b.ev(t_click, "click", -3, 0.2)
    if target == "input" and text and input_state is not None:
        t_type = input_state["t_type"]
        type_dur = input_state["type_dur"]
        dur_eff = max(0.2, type_dur)
        cps = len(text) / max(0.2, dur_eff)
        for i in range(0, len(text), 3):
            b.ev(t_type + i / cps, "type", -12, 0.1)


# --------------------------------------------------------------------------------------------------
# 14. orbs (shots_space.js:89-172)
# --------------------------------------------------------------------------------------------------
def _sphere_sprite(low, size, sph_hi, sph_mid, sph_lo, sph_edge):
    D = max(1, int(round(size)))
    key = ("sphere", D, _hex(sph_hi), _hex(sph_mid), _hex(sph_lo), _hex(sph_edge))
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:D, 0:D].astype(np.float32)
    cx = (xx + 0.5) / D
    cy = (yy + 0.5) / D

    def radial(cx0, cy0):
        rx = max(cx0, 1.0 - cx0) * D
        ry = max(cy0, 1.0 - cy0) * D
        rad = math.hypot(rx, ry)
        d = np.hypot((cx - cx0) * D, (cy - cy0) * D)
        return np.clip(d / max(1e-6, rad), 0.0, 1.0)

    def interp_stops(t, stops):
        out = np.zeros((D, D, 4), np.float32)
        for i in range(len(stops) - 1):
            o0, c0 = stops[i]
            o1, c1 = stops[i + 1]
            mask = (t >= o0) & (t <= o1)
            u = np.where(o1 > o0, (t - o0) / max(1e-9, o1 - o0), 0.0)
            for ch in range(4):
                out[..., ch] = np.where(mask, c0[ch] + (c1[ch] - c0[ch]) * u, out[..., ch])
        return out

    t3 = radial(0.40, 0.34)
    base = interp_stops(t3, [(0.0, L._parse_colour(sph_hi)), (0.38, L._parse_colour(sph_mid)),
                             (0.74, L._parse_colour(sph_lo)), (1.0, L._parse_colour(sph_edge))])
    rgb = base[..., :3].copy()

    def over(rgb, layer):
        a = layer[..., 3:4]
        return rgb * (1 - a) + layer[..., :3] * a

    t2 = radial(0.68, 0.82)
    l2a = 0.34 * np.clip(1.0 - t2 / 0.40, 0.0, 1.0)
    rgb = over(rgb, np.dstack([np.zeros((D, D, 3), np.float32), l2a]))
    t1 = radial(0.31, 0.26)
    l1a = np.interp(t1, [0.0, 0.05, 0.15, 0.33, 1.0], [0.96, 0.55, 0.14, 0.0, 0.0])
    rgb = over(rgb, np.dstack([np.ones((D, D, 3), np.float32), l1a]))
    t4 = radial(0.70, 0.76)
    a4 = 0.34 * np.clip(1.0 - t4 / 0.30, 0.0, 1.0)
    t5 = radial(0.20, 0.60)
    a5 = 0.10 * np.clip(1.0 - t5 / 0.38, 0.0, 1.0)
    a_screen = np.clip(1.0 - (1.0 - a4) * (1.0 - a5), 0.0, 1.0)
    rgb = 1.0 - (1.0 - rgb) * (1.0 - a_screen[..., None])
    dcen = np.hypot(cx - 0.5, cy - 0.5) * D
    mask = np.clip(D / 2.0 - dcen + 0.5, 0.0, 1.0)
    arr = np.dstack([rgb * 255.0, mask * 255.0]).clip(0, 255).astype(np.uint8)
    return _save_asset(low, key, "sphere", Image.fromarray(arr, "RGBA"))


def _sheen_sprite(low, w, h):
    import cv2
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    key = ("sheen", W, H)
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx + 0.5 - W / 2) / (W / 2)
    ny = (yy + 0.5 - H / 2) / (H / 2)
    t = np.hypot(nx, ny) / math.sqrt(2.0)
    alpha = np.interp(t, [0.0, 0.46, 0.72, 1.0], [0.92, 0.28, 0.0, 0.0])
    alpha = cv2.GaussianBlur(alpha.astype(np.float32), (0, 0), 3.0)
    arr = np.dstack([np.full((H, W), 255.0), np.full((H, W), 255.0), np.full((H, W), 255.0),
                     alpha * 255.0]).clip(0, 255).astype(np.uint8)
    return _save_asset(low, key, "sheen", Image.fromarray(arr, "RGBA"))


def _shadow_sprite(low, w, h):
    import cv2
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    key = ("orbshadow", W, H)
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx + 0.5 - W / 2) / (W / 2)
    ny = (yy + 0.5 - H / 2) / (H / 2)
    t = np.hypot(nx, ny) / math.sqrt(2.0)
    alpha = np.interp(t, [0.0, 0.46, 0.72, 1.0], [0.42, 0.16, 0.0, 0.0])
    alpha = cv2.GaussianBlur(alpha.astype(np.float32), (0, 0), 7.0)
    arr = np.dstack([np.zeros((H, W)), np.zeros((H, W)), np.zeros((H, W)),
                     alpha * 255.0]).clip(0, 255).astype(np.uint8)
    return _save_asset(low, key, "orbshadow", Image.fromarray(arr, "RGBA"))


def _halo_sprite(low, d, sph_colour):
    D = max(1, int(round(d)))
    key = ("halo", D, _hex(sph_colour))
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:D, 0:D].astype(np.float32)
    nx = (xx + 0.5 - D / 2) / (D / 2)
    ny = (yy + 0.5 - D / 2) / (D / 2)
    t = np.hypot(nx, ny) / math.sqrt(2.0)
    g = np.interp(t, [0.0, 0.47, 0.62, 0.84, 1.0], [0.0, 0.0, 0.22, 0.0, 0.0])
    m = np.interp(t, [0.0, 0.52, 0.60, 0.76, 0.88, 1.0], [0.0, 0.0, 1.0, 1.0, 0.0, 0.0])
    alpha = g * m
    r, gg, b, _ = L._parse_colour(sph_colour)
    arr = np.dstack([np.full((D, D), r * 255), np.full((D, D), gg * 255),
                     np.full((D, D), b * 255), alpha * 255]).clip(0, 255).astype(np.uint8)
    return _save_asset(low, key, "halo", Image.fromarray(arr, "RGBA"))


def _core_pill_sprite(low, w, h, primary):
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    c1 = L.color_mix_srgb(primary, 88, "#ffffff", 12)
    c2 = L.color_mix_srgb(primary, 74, "#000000", 26)
    key = ("corepill", W, H, _hex(primary))
    if key in low.assets:
        return low.assets[key]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = math.radians(140.0)
    dx, dy = math.sin(a), -math.cos(a)
    cx, cy = W / 2.0, H / 2.0
    half = (abs(W * dx) + abs(H * dy)) / 2.0
    t = np.clip(((xx + 0.5 - cx) * dx + (yy + 0.5 - cy) * dy) / max(1e-6, 2 * half) + 0.5, 0.0, 1.0)
    p0, p1 = L._parse_colour(c1), L._parse_colour(c2)
    rgb = np.zeros((H, W, 3), np.float32)
    for ch in range(3):
        rgb[..., ch] = p0[ch] + (p1[ch] - p0[ch]) * t
    rx = max(0.32, 0.68) * W
    ry = max(0.22, 0.78) * H
    rad = math.hypot(rx, ry)
    d = np.hypot((xx + 0.5 - 0.32 * W), (yy + 0.5 - 0.22 * H)) / max(1e-6, rad)
    ga = 0.55 * np.clip(1.0 - d / 0.38, 0.0, 1.0)
    rgb = rgb * (1 - ga[..., None]) + ga[..., None]
    top_l = 0.30 * np.clip((0.18 - yy / max(1, H)) / 0.18, 0.0, 1.0)
    bot_d = 0.22 * np.clip((yy / max(1, H) - 0.62) / 0.38, 0.0, 1.0)
    rgb = rgb * (1 - top_l[..., None]) + top_l[..., None]
    rgb = rgb * (1 - bot_d[..., None])
    img = Image.fromarray(np.clip(np.dstack([rgb * 255, np.full((H, W), 255)]), 0, 255).astype(np.uint8), "RGBA")
    mask = _round_mask(W, H, H / 2)
    img.putalpha(mask)
    return _save_asset(low, key, "corepill", img)


def _tpl_orbs(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, hw = low.theme["font_heading"], low.theme["heading_weight"]
    pal = b.pal()
    motion = low.theme["motion"]
    dur = b.dur or 3.4
    base_z = 1000 * (b.i + 1)
    primary = pal["primary"] or low.theme["primary"]
    glow_w, glow_h = W * 0.86, H * 0.74
    glow = b.el(f"{b.sid}-glow", "sprite", W / 2, H / 2, glow_w, glow_h, anchor=(0.5, 0.5),
                z=base_z + 10)
    glow.texture = _ellipse_glow_sprite(low, _alpha(primary, 0.34), glow_w, glow_h, 0.64, 70 * U)
    glow.base_opacity = 0.42

    text = "" if p.get("text") is None else str(p.get("text"))
    tgrp = L.Group(W / 2, H / 2, motion)
    tgrp.kf("x", 0.0, dur, 0.0, -W * 0.0072, "sine.inOut")
    tgrp.kf("y", 0.0, dur, 0.0, H * 0.0048, "sine.inOut")
    tgrp.kf("scale", 0.0, dur, 1.0, 1.02, "sine.inOut")
    if text:
        len_t = max(1, len(re.sub(r"\s+", " ", text)))
        base = 170 if len_t <= 6 else 148 if len_t <= 10 else 124 if len_t <= 16 else 100 if len_t <= 24 else 84 if len_t <= 34 else 72
        fs = (base * 0.74 if low.portrait else base) * U
        hl = [x for x in str(p.get("highlight") or "").split() if x]
        hl_set = {w.lower() for w in hl}
        max_w = 0.84 * W
        lines = []
        for src in text.split("\n"):
            lines.extend(L.wrap(src, max_w, lambda t: L.adv(t, fh, hw, fs, -0.03)) or [""])
        line_h = fs * 1.04
        block_h = len(lines) * line_h
        before = len(b.elements)
        L._word_masks(b, f"{b.sid}-line", lines, fs, fh, hw, pal["fg"] or low.theme["fg"], hl, line_h,
                      reveal_t=0.1, reveal_dur=0.85, stagger=0.07, rot=4.0, tracking=-0.03,
                      exit_t=(dur - 0.36 if b.exit else None))
        for e in b.elements[before:]:
            L._move_el(e, W / 2, H / 2 - block_h / 2)
            if e.kind == "text":
                key = L._word_key(e.text or "")
                if key in hl_set:
                    e.font["weight"] = 500
                    e.color = _hex(primary)
                    e.style = {"shear_deg": 12.0}
            e.group = tgrp
            e.z = base_z + 140

    count_raw = p.get("count")
    try:
        cv = float(count_raw) if count_raw not in (None, "") else 0.0
    except (TypeError, ValueError):
        cv = 0.0
    if not cv:
        cv = 5.0
    count = int(_clamp(_jsround(cv), 3, 7))
    seed = [20261209]

    def rnd():
        seed[0] = (seed[0] * 1664525 + 1013904223) & 0xffffffff
        return seed[0] / 4294967296.0

    anchors = [[0.18, 0.30], [0.82, 0.24], [0.22, 0.74], [0.80, 0.70], [0.50, 0.12], [0.10, 0.52], [0.90, 0.50]]
    for i in range(len(anchors) - 1, 0, -1):
        j = int(math.floor(rnd() * (i + 1)))
        anchors[i], anchors[j] = anchors[j], anchors[i]
    lst = []
    for i in range(count):
        dval = 0.14 + 0.84 * (0.0 if count == 1 else i / (count - 1))
        lst.append({"d": dval, "anchor": anchors[i % len(anchors)]})
    lst.sort(key=lambda s: s["d"])
    max_size = min(W, H) * 0.34
    sph_hi = L.color_mix_srgb(primary, 30, "#ffffff", 70)
    sph_mid = L.color_mix_srgb(primary, 88, "#ffffff", 12)
    sph_lo = L.color_mix_srgb(primary, 72, "#000000", 28)
    sph_edge = L.color_mix_srgb(primary, 42, "#000000", 58)
    a, bb = b.span_frames()
    frames = list(range(a, bb + 1))
    for idx, s in enumerate(lst):
        dval = s["d"]
        cross = bool(text) and idx == len(lst) - 1
        size = min((90 + 220 * dval) * U * (1.05 if cross else 1.0), max_size)
        rt_z = 10 if cross else 1 + _jsround(dval * 5.0)
        blur = (1.0 - dval) ** 2 * 7 * U
        wrap_op = 0.55 + 0.45 * dval
        x0 = float(s["anchor"][0])
        y0 = 0.56 if cross else float(s["anchor"][1])
        ax = 0.012 + rnd() * 0.03
        ay = 0.008 + rnd() * 0.02
        wf = 0.5 + rnd() * 0.6
        ph = rnd() * math.pi * 2
        par = 0.25 + dval * 1.1
        t0 = 0.04 + idx * 0.09
        zbase = base_z + 100 + rt_z * 10

        halo_tex = _halo_sprite(low, size * 1.18, primary)
        shadow_tex = _shadow_sprite(low, size * 0.88, size * 0.34)
        body_tex = _sphere_sprite(low, size, sph_hi, sph_mid, sph_lo, sph_edge)
        sheen_tex = _sheen_sprite(low, size * 0.36, size * 0.23)

        halo = b.el(f"{b.sid}-o{idx}h", "sprite", 0.0, 0.0, size * 1.18, size * 1.18,
                    anchor=(0.5, 0.5), z=zbase + 0)
        halo.texture = halo_tex
        shadow = b.el(f"{b.sid}-o{idx}s", "sprite", 0.0, 0.0, size * 0.88, size * 0.34,
                      anchor=(0.5, 0.5), z=zbase + 1)
        shadow.texture = shadow_tex
        body = b.el(f"{b.sid}-o{idx}b", "sprite", 0.0, 0.0, size, size, anchor=(0.5, 0.5),
                    z=zbase + 2)
        body.texture = body_tex
        body.shadow = [
            {"dx": round(-16 * U, 2), "dy": round(-22 * U, 2), "blur": round(46 * U, 2), "spread": 0.0,
             "color": "#000000", "inset": True, "opacity": 0.35},
            {"dx": round(10 * U, 2), "dy": round(12 * U, 2), "blur": round(26 * U, 2), "spread": 0.0,
             "color": "#ffffff", "inset": True, "opacity": 0.28},
            {"dx": 0.0, "dy": round(28 * U, 2), "blur": round(64 * U, 2), "spread": 0.0,
             "color": "#000000", "inset": False, "opacity": 0.24}]
        sheen = b.el(f"{b.sid}-o{idx}n", "sprite", 0.0, 0.0, size * 0.36, size * 0.23,
                     anchor=(0.5, 0.5), z=zbase + 3)
        sheen.texture = sheen_tex
        sheen.blend = "screen"
        sheen.ops["rot"].base = -16.0
        for e in (halo, shadow, body, sheen):
            if blur > 0.25:
                e.filter_base("blur", blur)
        sheen.filter_base("blur", math.hypot(blur, 6 * U) if blur > 0.25 else 6 * U)

        for k in frames:
            loc = b.local_at(k)
            t_eff = _clamp(loc, 0.0, dur)
            e_cam = _sineinout(_clamp(t_eff / dur, 0.0, 1.0)) if dur > 0 else 0.0
            cam_x = -W * 0.018 * e_cam
            cam_y = H * 0.012 * e_cam
            if cross:
                u_c = _clamp((t_eff - dur * 0.52) / (dur * 0.30), 0.0, 1.0)
                e_c = u_c * u_c * (3.0 - 2.0 * u_c)
                cx_t = W * (0.16 + 0.68 * e_c)
                cy_t = H * 0.56 + math.sin(t_eff * 0.6) * H * 0.01
            else:
                cx_t = (x0 + ax * math.sin(t_eff * wf + ph)) * W + cam_x * par
                cy_t = (y0 + ay * math.cos(t_eff * wf * 0.83 + ph * 1.7)) * H + cam_y * par
            u = _clamp((t_eff - t0) / 0.95, 0.0, 1.0)
            be = _backout(1.4)(u)
            bscale = dval * 0.4 + dval * 0.6 * be
            bop = _clamp(be, 0.0, 1.0)
            body.override("x", k, cx_t)
            body.override("y", k, cy_t)
            body.override("sx", k, bscale)
            body.override("sy", k, bscale)
            body.override("opacity", k, _clamp(wrap_op * bop, 0.0, 1.0))
            sheen.override("x", k, cx_t + (-0.15 * size) * bscale)
            sheen.override("y", k, cy_t + (-0.275 * size) * bscale)
            sheen.override("sx", k, bscale)
            sheen.override("sy", k, bscale)
            sheen.override("opacity", k, _clamp(wrap_op * bop, 0.0, 1.0))
            us = _clamp((t_eff - (t0 + 0.05)) / 0.8, 0.0, 1.0)
            se = _kf("kfOut", motion)(us)
            shadow.override("x", k, cx_t)
            shadow.override("y", k, cy_t + 0.41 * size)
            shadow.override("sx", k, 0.6 + 0.4 * se)
            shadow.override("sy", k, 0.6 + 0.4 * se)
            shadow.override("opacity", k, _clamp(wrap_op * _clamp(se, 0.0, 1.0), 0.0, 1.0))
            uh = _clamp((t_eff - t0) / 1.0, 0.0, 1.0)
            he = _pow1out(uh)
            halo.override("x", k, cx_t)
            halo.override("y", k, cy_t)
            halo.override("opacity", k, _clamp(wrap_op * he, 0.0, 1.0))

    if text:
        b.ev(0.08, "shimmer", -12, 0.1)
    b.ev(0.02, "whoosh", -8, -0.15)


# --------------------------------------------------------------------------------------------------
# 15. ux_focus (shots_focus.js): one large control that changes state under a click
# --------------------------------------------------------------------------------------------------
_UX_ARROW_PATH = "M4.5 2.5L22.5 13.2l-7.8 1.8 4.4 8.2-3.4 1.8-4.4-8.3-6.8 5.3z"


def _frame_at(b, t: float, frames: list[int]) -> int:
    return next((k for k in frames if b.local_at(k) >= t - 1e-9), frames[-1])


def _tpl_ux_focus(b, p):
    low, W, H, U = b.low, b.low.W, b.low.H, b.low.U
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    pal = b.pal()
    motion = low.theme["motion"]
    dur = max(1.2, b.dur or 2.4)
    kind = p.get("control") if p.get("control") in ("button", "search", "toggle", "metric", "toast") else "button"
    m = min(W, H)
    fs = (54 if low.portrait else 72) * U
    pad_x, pad_y, gap_in, radius = 44 * U, 30 * U, 22 * U, 30 * U
    primary = pal["primary"] or low.theme["primary"]
    fg = pal["fg"] or low.theme["fg"]
    muted = pal["muted"] or low.theme["muted"]
    surface = pal["surface"] or low.theme["surface"]
    line = pal["line"] or low.theme["line"]
    label = str(p.get("label") or "")
    after = str(p.get("after") or "")
    caption = str(p.get("caption") or "")
    icon_name = p.get("icon") or ("search" if kind == "search" else "bolt")
    metric = p.get("metric") if isinstance(p.get("metric"), dict) else {}
    raw_val = metric.get("value")
    val = float(raw_val) if isinstance(raw_val, (int, float)) else 0.0
    dec = 0 if float(val).is_integer() else len(str(val).split(".")[1])
    suffix = str(metric.get("suffix") or "")
    query = str(p.get("query") or label)
    track = -0.02
    is_btn = kind in ("button", "toast")

    def adv(text, size, weight=hw, tr=track):
        return L.adv(text, fh, weight, size, tr)

    a, bb = b.span_frames()
    frames = list(range(a, bb + 1))
    t_click = _clamp(dur * 0.36, 0.45, dur - 0.7)
    t_out = t_click + 0.12
    if kind == "search":
        t_out = t_click + 0.05 + min(0.9, dur * 0.28) + 0.08
    elif kind == "toggle":
        t_out = t_click + 0.22
    elif kind == "metric":
        t_out = t_click + 0.6
    t_out = min(t_out, dur - 0.25)

    # ---- measure the flex column (fx-stage: centred, gap 30U, padding 7%) ---------------------------
    show_icon = kind not in ("metric", "toggle")
    icon_sz = 1.05 * fs
    lh = fs * 1.12
    label_w = max(1.0, adv(label, fs))
    if kind == "button" and after:
        label_w = max(label_w, adv(after, fs))
    if kind == "search":
        label_w = max(label_w, adv(query, fs))
    num_fs = 2.1 * fs
    if kind == "metric":
        num_text0 = f"{0:.{dec}f}{suffix}"
        num_w = max(1.0, adv(f"{val:.{dec}f}{suffix}", num_fs), adv(num_text0, num_fs))
        inner_w = max(num_w, label_w)
        ctrl_h = num_fs + 8 * U + lh + 2 * pad_y
    elif kind == "toggle":
        sw_w, sw_h = 2.3 * fs, 1.3 * fs
        inner_w = label_w + gap_in + sw_w
        ctrl_h = max(sw_h, lh) + 2 * pad_y
    else:
        inner_w = (icon_sz + gap_in if show_icon else 0.0) + label_w
        ctrl_h = max(icon_sz if show_icon else 0.0, lh) + 2 * pad_y
    ctrl_w = _clamp(inner_w + 2 * pad_x, 0.56 * m, W * (0.86 if low.portrait else 0.8))

    chip = None
    chip_fs = 44 * U
    if kind != "button" and after:
        chip_icon_w = 1.05 * chip_fs
        chip_gap = 14 * U
        cpad_x, cpad_y = (34 * U, 22 * U) if kind == "toast" else (30 * U, 16 * U)
        chip_text_w = max(1.0, L.adv(after, fh, 600, chip_fs, 0.0))
        chip = {"w": chip_icon_w + chip_gap + chip_text_w + 2 * cpad_x,
                "h": max(chip_icon_w, chip_fs * 1.12) + 2 * cpad_y,
                "pad_x": cpad_x, "icon_w": chip_icon_w, "gap": chip_gap, "text_w": chip_text_w,
                "fs": chip_fs}
    cap_fs = 32 * U
    cap_lines = L.wrap(caption, 0.86 * W, lambda t: L.adv(t, fb, 400, cap_fs, 0.0)) if caption else []
    cap_h = len(cap_lines) * cap_fs * 1.3 if cap_lines else 0.0
    stack_gap = 30 * U
    total_h = ctrl_h + (stack_gap + chip["h"] if chip else 0.0) + (stack_gap + cap_h if cap_lines else 0.0)
    y = (H - total_h) / 2
    ctrl_cy = y + ctrl_h / 2
    y += ctrl_h
    chip_cy = cap_cy = 0.0
    if chip:
        y += stack_gap
        chip_cy = y + chip["h"] / 2
        y += chip["h"]
    if cap_lines:
        y += stack_gap
        cap_cy = y + cap_h / 2

    # ---- control: entrance, click pulse, state change ---------------------------------------------
    cont = b.s.get("continuity") or {}
    g_ctrl = L.Group(W / 2, ctrl_cy, motion)
    if cont.get("mode") == "object_morph":
        g_ctrl.kf("opacity", max(0.0, b.beat0 - 0.001), 0.001, 0.0, 1.0, "none")
    else:
        g_ctrl.kf("opacity", 0.02, 0.5, 0.0, 1.0, "power2.out")
        g_ctrl.kf("scale", 0.02, 0.5, 0.86, 1.0, "back.out(1.5)")
        g_ctrl.kf("y", 0.02, 0.5, 24 * U, 0.0, "back.out(1.5)")
    g_ctrl.kf("scale", t_click, 0.08, 1.0, 0.94, "power2.inOut", immediate=False)
    g_ctrl.kf("scale", t_click + 0.08, 0.08, 0.94, 1.0, "power2.inOut", immediate=False)

    fill = primary if is_btn else surface
    border = None if is_btn else L.color_mix_srgb(primary, 45, line)
    ctrl = b.el(f"{b.sid}-ctrl", "sprite", W / 2, ctrl_cy, ctrl_w, ctrl_h, anchor=(0.5, 0.5), group=g_ctrl)
    ctrl.texture = _plate(low, ctrl_w, ctrl_h, radius, fill, border, 2.0 if border else 1.0)
    ctrl.shadow = [{"dx": 0.0, "dy": round(30 * U, 2), "blur": round((70 if is_btn else 80) * U, 2), "spread": 0.0,
                    "color": _rgb6(primary) if is_btn else "#000000", "inset": False,
                    "opacity": 0.4 if is_btn else 0.35}]
    if kind == "button":
        on = b.el(f"{b.sid}-ctrl-on", "sprite", W / 2, ctrl_cy, ctrl_w, ctrl_h, anchor=(0.5, 0.5), group=g_ctrl)
        on.texture = _plate(low, ctrl_w, ctrl_h, radius, L.color_mix_srgb(primary, 78, "#000000"))
        _hidden(on)
        on.set("opacity", t_click, 1.0)

    left = W / 2 - inner_w / 2
    if show_icon:
        ic_x = left + icon_sz / 2
        ic_col = "#ffffff" if is_btn else (muted if kind == "search" else fg)
        ic = L._make_icon(b, f"{b.sid}-ic", icon_name, ic_x, ctrl_cy, icon_sz, icon_sz, ic_col, group=g_ctrl)
        if kind == "button" and after:
            chk = L._make_icon(b, f"{b.sid}-ic-on", "check", ic_x, ctrl_cy, icon_sz, icon_sz, "#ffffff", group=g_ctrl)
            _hidden(chk)
            chk.set("opacity", t_click, 1.0)
            ic.set("opacity", t_click, 0.0)

    if kind == "metric":
        num_y = ctrl_cy - ctrl_h / 2 + pad_y + num_fs / 2
        num = b.text_el(f"{b.sid}-num", W / 2, num_y, max(1.0, num_w), num_fs, num_text0, fh, hw, num_fs,
                        primary, anchor=(0.5, 0.5), tracking=track, group=g_ctrl)
        steps, prev = [], None
        for k in frames:
            u = _clamp((b.local_at(k) - t_click) / 0.7, 0.0, 1.0)
            txt = f"{val * _pow3out(u):.{dec}f}{suffix}"
            if txt != prev:
                steps.append({"t": float(k), "text": txt})
                prev = txt
        num.text_steps = steps or [{"t": float(a), "text": num_text0}]
        lbl_y = ctrl_cy + ctrl_h / 2 - pad_y - lh / 2
        b.text_el(f"{b.sid}-lbl", W / 2, lbl_y, max(1.0, label_w), lh, label, fh, hw, fs, fg,
                  anchor=(0.5, 0.5), tracking=track, group=g_ctrl)
    elif kind == "toggle":
        b.text_el(f"{b.sid}-lbl", left, ctrl_cy, max(1.0, label_w), lh, label, fh, hw, fs, fg,
                  anchor=(0.0, 0.5), tracking=track, group=g_ctrl)
        sw_cx = left + label_w + gap_in + sw_w / 2
        sw = b.el(f"{b.sid}-sw", "sprite", sw_cx, ctrl_cy, sw_w, sw_h, anchor=(0.5, 0.5), group=g_ctrl)
        sw.texture = _plate(low, sw_w, sw_h, sw_h / 2, line)
        sw_on = b.el(f"{b.sid}-sw-on", "sprite", sw_cx, ctrl_cy, sw_w, sw_h, anchor=(0.5, 0.5), group=g_ctrl)
        sw_on.texture = _plate(low, sw_w, sw_h, sw_h / 2, primary)
        _hidden(sw_on)
        sw_on.set("opacity", t_click, 1.0)
        knob = b.el(f"{b.sid}-knob", "sprite", sw_cx - sw_w / 2 + 0.15 * fs + 0.5 * fs, ctrl_cy, fs, fs,
                    anchor=(0.5, 0.5), group=g_ctrl)
        knob.texture = _plate(low, fs, fs, fs / 2, "#ffffff")
        knob.shadow = [{"dx": 0.0, "dy": round(0.08 * fs, 2), "blur": round(0.2 * fs, 2), "spread": 0.0,
                        "color": "#000000", "inset": False, "opacity": 0.35}]
        knob.kf("x", t_click, 0.3, 0.0, 1.0 * fs, "back.out(1.8)", immediate=False)
    else:
        tx = left + (icon_sz + gap_in if show_icon else 0.0)
        if kind == "search":
            hint = b.text_el(f"{b.sid}-hint", tx, ctrl_cy, max(1.0, label_w), lh, label, fh, hw, fs, muted,
                             anchor=(0.0, 0.5), tracking=track, group=g_ctrl)
            hint.set("opacity", t_click + 0.05, 0.0)
            typed = b.text_el(f"{b.sid}-typed", tx, ctrl_cy, max(1.0, label_w), lh, query, fh, hw, fs, fg,
                              anchor=(0.0, 0.5), tracking=track, group=g_ctrl)
            _hidden(typed)
            typed.set("opacity", t_click + 0.05, 1.0)
            typed.text_steps = _typing_steps(query, frames, b.local_at, t_click + 0.05, min(0.9, dur * 0.28))
        else:
            lbl = b.text_el(f"{b.sid}-lbl", tx, ctrl_cy, max(1.0, label_w), lh, label, fh, hw, fs,
                            "#ffffff" if is_btn else fg, anchor=(0.0, 0.5), tracking=track, group=g_ctrl)
            if kind == "button" and after:
                lbl.text_steps = [{"t": float(a), "text": label},
                                  {"t": float(_frame_at(b, t_click, frames)), "text": after}]

    # ---- chip (outcome) and caption ----------------------------------------------------------------
    if chip:
        g_chip = L.Group(W / 2, chip_cy, motion)
        c_fill = surface if kind == "toast" else primary
        c_border = L.color_mix_srgb(primary, 50, line) if kind == "toast" else None
        c_rad = 22 * U if kind == "toast" else chip["h"] / 2
        cp = b.el(f"{b.sid}-chip", "sprite", W / 2, chip_cy, chip["w"], chip["h"], anchor=(0.5, 0.5), group=g_chip)
        cp.texture = _plate(low, chip["w"], chip["h"], c_rad, c_fill, c_border, 1.5 if c_border else 1.0)
        if kind == "toast":
            cp.shadow = [{"dx": 0.0, "dy": round(30 * U, 2), "blur": round(70 * U, 2), "spread": 0.0,
                          "color": _rgb6(primary), "inset": False, "opacity": 0.4}]
        c_ic_name = (p.get("icon") or "bell") if kind == "toast" else "check"
        c_ic_x = W / 2 - chip["w"] / 2 + chip["pad_x"] + chip["icon_w"] / 2
        L._make_icon(b, f"{b.sid}-chip-ic", c_ic_name, c_ic_x, chip_cy, chip["icon_w"], chip["icon_w"],
                   primary if kind == "toast" else "#ffffff", group=g_chip)
        c_tx = W / 2 - chip["w"] / 2 + chip["pad_x"] + chip["icon_w"] + chip["gap"]
        b.text_el(f"{b.sid}-chip-t", c_tx, chip_cy, max(1.0, chip["text_w"]), chip["fs"] * 1.12, after,
                  fh, 600, chip["fs"], fg if kind == "toast" else "#ffffff", anchor=(0.0, 0.5), tracking=0.0,
                  group=g_chip)
        g_chip.kf("opacity", t_out, 0.36, 0.0, 1.0, "power2.out")
        g_chip.kf("scale", t_out, 0.36, 0.9, 1.0, "back.out(1.7)")
        g_chip.kf("y", t_out, 0.36, 22 * U, 0.0, "back.out(1.7)")

    if cap_lines:
        cap = b.text_el(f"{b.sid}-cap", W / 2, cap_cy, 0.86 * W, cap_h, "\n".join(cap_lines), fb, 400, cap_fs,
                        muted, anchor=(0.5, 0.5), tracking=0.0)
        cap.kf("opacity", 0.22, 0.45, 0.0, 1.0, "kfOut")
        cap.kf("y", 0.22, 0.45, 14 * U, 0.0, "kfOut")

    # ponytail: a per-shot pointer glide stands in for the runtime's global protagonist actor timeline
    # (hand cursor, ripple pool, cross-shot handoffs); upgrade by lowering buildActorTimeline.
    cur_sz = 42 * U
    tip_x, tip_y = W / 2, ctrl_cy
    arrow = [{"d": _UX_ARROW_PATH, "fill": "#111216", "stroke": "#ffffff", "stroke_width": 2.1,
              "line_cap": "butt", "line_join": "round"}]
    cursor = _make_svg(b, f"{b.sid}-cursor", tip_x, tip_y, cur_sz, cur_sz, [0, 0, 28, 28], arrow,
                       anchor=(4.5 / 28, 2.5 / 28))
    t_glide = max(0.10, t_click - 0.55)
    sx = _clamp(tip_x + 0.12 * W, 0.06 * W, 0.94 * W)
    sy = _clamp(tip_y + 0.16 * H, 0.08 * H, 0.92 * H)
    cursor.kf("x", t_glide, 0.5, sx, tip_x, "power3.out")
    cursor.kf("y", t_glide, 0.5, sy, tip_y, "power3.out")
    cursor.kf("opacity", t_glide, 0.15, 0.0, 1.0, "power1.out")
    cursor.kf("sx", t_click, 0.065, 1.0, 0.84, "power2.in", immediate=False)
    cursor.kf("sy", t_click, 0.065, 1.0, 0.84, "power2.in", immediate=False)
    cursor.kf("sx", t_click + 0.065, 0.15, 0.84, 1.0, "back.out(2.1)", immediate=False)
    cursor.kf("sy", t_click + 0.065, 0.15, 0.84, 1.0, "back.out(2.1)", immediate=False)
    t_fade = min(dur - 0.2, t_click + 0.85)
    if t_fade > t_click:
        cursor.to("opacity", t_fade, 0.3, 0.0, "power1.out")
    rip_sz = 48 * U
    ripple = _make_svg(b, f"{b.sid}-ripple", tip_x, tip_y, rip_sz, rip_sz, [0, 0, rip_sz, rip_sz],
                       [{"d": _circle_path(rip_sz / 2, rip_sz / 2, rip_sz / 2 - 2 * U),
                         "stroke": "#ffffff", "stroke_width": 2 * U, "fill": "none"}], anchor=(0.5, 0.5))
    ripple.kf("opacity", t_click, 0.45, 0.6, 0.0, "power2.out")
    ripple.kf("sx", t_click, 0.45, 0.4, 1.8, "power2.out")
    ripple.kf("sy", t_click, 0.45, 0.4, 1.8, "power2.out")

    b.ev(0.04, "swoosh", -8)
    b.ev(t_click, "pop", -6)
    if chip:
        b.ev(t_out, "pop", -8)
    b.drift(0.012, 0.25, dur)


# --------------------------------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------------------------------
TEMPLATES = {
    "blur_title": _tpl_blur_title,
    "kinetic_sentence": _tpl_kinetic_sentence,
    "prompt": _tpl_prompt,
    "ui_hero": _tpl_ui_hero,
    "ui_zoom": _tpl_ui_zoom,
    "ui_clip": _tpl_ui_clip,
    "split": _tpl_split,
    "mobile": _tpl_mobile,
    "spotlight": _tpl_spotlight,
    "orbit": _tpl_orbit,
    "network": _tpl_network,
    "cards_dof": _tpl_cards_dof,
    "macro_ui": _tpl_macro_ui,
    "orbs": _tpl_orbs,
    "ux_focus": _tpl_ux_focus,
}
