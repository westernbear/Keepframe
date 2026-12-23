"""Tier-3 launch templates: ``ui_native`` (shots_ui.js), ``device3d`` and ``layers`` (shots_hero.js).

Each template is a deterministic port of its runtime JS layout/choreography onto
``keepframe.scene/2`` primitives.  Sound cues are emitted in the exact build order of the
runtime so ``events.json`` matches the Chromium ``__events`` probe.  Sprites (UI plates,
pre-cropped node images, the pre-baked laptop scenery, layer crops and radial glows) are
baked to PNGs inside ``out_dir/assets`` and referenced with relative POSIX paths.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import lower as L
from . import lower_tier2 as T2


# --------------------------------------------------------------------------------------------------
# JS-semantics helpers
# --------------------------------------------------------------------------------------------------
def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _num(v, d: float) -> float:
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)) and math.isfinite(v):
        return float(v)
    if isinstance(v, str):
        try:
            f = float(v.strip())
            return f if math.isfinite(f) else float(d)
        except ValueError:
            return float(d)
    return float(d)


def _js_string(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _js_len(s: str) -> int:
    """JavaScript String.length (UTF-16 code units)."""
    return len(s.encode("utf-16-le")) // 2


def _box4(b):
    if isinstance(b, (list, tuple)) and len(b) == 4 and all(_is_num(v) for v in b) and b[2] > 0 and b[3] > 0:
        return [float(v) for v in b]
    return None


def _inter(a, b):
    x = max(a[0], b[0])
    y = max(a[1], b[1])
    r = min(a[0] + a[2], b[0] + b[2])
    d = min(a[1] + a[3], b[1] + b[3])
    return [x, y, r - x, d - y] if r > x and d > y else None


def _union(boxes):
    acc = None
    for b in boxes:
        if not b:
            continue
        if acc is None:
            acc = list(b[:4])
            continue
        nx0 = min(acc[0], b[0])
        ny0 = min(acc[1], b[1])
        nx1 = max(acc[0] + acc[2], b[0] + b[2])
        ny1 = max(acc[1] + acc[3], b[1] + b[3])
        acc = [nx0, ny0, nx1 - nx0, ny1 - ny0]
    return acc


def _clamp(v, a, b):
    return max(a, min(b, v))


_COLORS_RE = re.compile(r"^(?:#[0-9a-f]{3,8}|rgba?\([\d\s.,%]+\)|var\(--[\w-]+\))$", re.I)
_HEX6_RE = re.compile(r"^#([0-9a-f]{6})$", re.I)


def _col(v, d):
    """shots_ui.js ``col``: returns the trimmed valid CSS colour/Var string or the raw default."""
    if isinstance(v, str) and _COLORS_RE.match(v.strip()):
        return v.strip()
    return d


def _js_lum(hex_: str) -> float:
    """shots_ui.js ``lum``: only 6-digit hex has a non-zero luminance."""
    m = _HEX6_RE.match(hex_ or "")
    if not m:
        return 0.0
    n = int(m.group(1), 16)
    return (0.2126 * ((n >> 16) & 255) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255)) / 255.0


def _css_colour(low, pal: dict, value, default=None):
    """Resolve a CSS colour/value (hex, rgba, var(--theme))) to an opaque/alpha #hex8."""
    raw = _col(value, default)
    if not raw:
        return None
    raw = str(raw).strip()
    if raw.startswith("var(--"):
        name = raw[6:-1]
        theme = low.theme
        mapping = {
            "--fg": pal.get("fg") or theme["fg"],
            "--bg": pal.get("bg") or theme["bg"],
            "--muted": pal.get("muted") or theme["muted"],
            "--primary": pal.get("primary") or theme["primary"],
            "--brand": pal.get("primary") or theme["primary"],
            "--accent": pal.get("accent") or theme["accent"],
            "--surface": pal.get("surface") or theme["surface"],
            "--line": pal.get("line") or theme["line"],
        }
        c = mapping.get(name)
        return L._to_hex8(c) if c else L._to_hex8(raw)
    if not _COLORS_RE.match(raw):
        return None
    return L._to_hex8(raw)


def _align_of(n: dict) -> str:
    al = n.get("align")
    if al in ("right", "end"):
        return "right"
    if al == "center":
        return "center"
    return "left"


def _mix(c1: str, c2: str, u: float) -> str:
    """Linear mix of two colours (premultiplied alpha, CSS color-mix semantics)."""
    return L.color_mix_srgb(c1, 1.0 - u, c2, u)


def _chip_metrics(label: str, W: float, U: float):
    """Chip font size and solver estimates (shots_ui.js label branch)."""
    cfs = 24.0 * U
    est_w = _js_len(label) * cfs * 0.62 + 68 * U
    est_h = cfs * 2.3
    if est_w > W * 0.5:
        cfs = max(22.6 * U, cfs * (W * 0.5) / est_w)
        est_w = _js_len(label) * cfs * 0.62 + 68 * U
        est_h = cfs * 2.3
    return cfs, est_w, est_h


def _pick_chip(fx, fy, fw, fh, est_w, est_h, text_rects, to_screen, W, H, U):
    """Six-candidate chip placement solver (shots_ui.js): returns (pick, left, top)."""
    row_rects = sorted(
        [r for r in text_rects if r["x"] + r["w"] > fx and r["x"] < fx + fw
         and r["y"] + r["h"] > fy and r["y"] < fy + fh],
        key=lambda r: r["x"])
    gaps = []
    gx = fx
    for r in row_rects:
        if r["x"] > gx:
            gaps.append([gx, r["x"]])
        gx = max(gx, r["x"] + r["w"])
    if fx + fw > gx:
        gaps.append([gx, fx + fw])
    wide_list = sorted([g for g in gaps if g[1] - g[0] >= est_w], key=lambda g: -(g[1] - g[0]))
    wide = wide_list[0] if wide_list else None
    cand = []
    if wide is not None:
        cand.append({"x": wide[0] + ((wide[1] - wide[0]) - est_w) / 2.0,
                     "y": fy + (fh - est_h) / 2.0, "o": (0.5, 0.5)})
    cand.extend([
        {"x": fx + fw + 14 * U, "y": fy + (fh - est_h) / 2.0, "o": (0.0, 0.5)},
        {"x": fx + fw - est_w - 10 * U, "y": fy - est_h - 8 * U, "o": (1.0, 1.0)},
        {"x": fx + 10 * U, "y": fy + fh + 8 * U, "o": (0.0, 0.0)},
        {"x": fx + fw - est_w - 10 * U, "y": fy + fh + 4 * U, "o": (1.0, 0.0)},
        {"x": fx + 10 * U, "y": fy - est_h - 4 * U, "o": (0.0, 1.0)},
    ])
    text_rects_s = [to_screen(r["x"], r["y"], r["w"], r["h"]) for r in text_rects]

    def worst(c):
        pt_s = to_screen(c["x"], c["y"], 0.0, 0.0)
        s = {"x": pt_s["x"], "y": pt_s["y"], "w": est_w, "h": est_h}
        m = 0.9 if (s["x"] < W * 0.04 or s["y"] < H * 0.04
                    or s["x"] + s["w"] > W * 0.96 or s["y"] + s["h"] > H * 0.96) else 0.0
        for r in text_rects_s:
            ix = min(s["x"] + s["w"], r["x"] + r["w"]) - max(s["x"], r["x"])
            iy = min(s["y"] + s["h"], r["y"] + r["h"]) - max(s["y"], r["y"])
            if ix > 0 and iy > 0:
                m = max(m, (ix * iy) / min(s["w"] * s["h"], r["w"] * r["h"]))
        return m

    pick = cand[0]
    pick_worst = worst(pick)
    for c in cand:
        wv = worst(c)
        if wv < pick_worst:
            pick = c
            pick_worst = wv
        if pick_worst <= 0.25:
            break
    sp = to_screen(pick["x"], pick["y"], est_w, est_h)
    left = _clamp(sp["x"], W * 0.04, W * 0.96 - est_w)
    top = _clamp(sp["y"], H * 0.04, H * 0.96 - est_h)
    return pick, left, top


def _patch_qc_size_only(e, low, display_px: float):
    """Record the DOM-visible font size in the QC manifest while keeping the render size."""
    val = round(float(display_px), 1)
    if e.qc is not None:
        e.qc["size_px"] = val
    for q in reversed(low.qc):
        if q.get("id") == e.id:
            q["size_px"] = val
            break


# --------------------------------------------------------------------------------------------------
# baked-sprite helpers (tier-3 only)
# --------------------------------------------------------------------------------------------------
def _linear_rgba(w: int, h: int, angle: float, stops) -> np.ndarray:
    """CSS linear-gradient(angle, stops...) sampled per pixel as float RGBA (0..1)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = math.radians(float(angle))
    dx, dy = math.sin(a), -math.cos(a)
    cx, cy = w / 2.0, h / 2.0
    half = (abs(w * dx) + abs(h * dy)) / 2.0
    t = ((xx + 0.5 - cx) * dx + (yy + 0.5 - cy) * dy) / max(1e-6, 2 * half) + 0.5
    t = np.clip(t, 0.0, 1.0)
    parsed = [(float(o), L._parse_colour(c)) for o, c in stops]
    rgba = np.zeros((h, w, 4), np.float32)
    if len(parsed) == 1:
        c0 = parsed[0][1]
        for ch in range(4):
            rgba[..., ch] = c0[ch]
        return rgba
    for i in range(len(parsed) - 1):
        o0, c0 = parsed[i]
        o1, c1 = parsed[i + 1]
        mask = (t >= o0) & (t <= o1)
        u = np.where(o1 > o0, (t - o0) / max(1e-9, o1 - o0), 0.0)
        for ch in range(4):
            rgba[..., ch] = np.where(mask, c0[ch] + (c1[ch] - c0[ch]) * u, rgba[..., ch])
    return rgba


def _radial_stops_array(w: int, h: int, stops, blur_px: float = 0.0) -> np.ndarray:
    """CSS radial-gradient(ellipse at center, stop...) with optional Gaussian blur (RGBA float)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx + 0.5 - w / 2.0) / (w / 2.0)
    ny = (yy + 0.5 - h / 2.0) / (h / 2.0)
    d = np.hypot(nx, ny) / math.sqrt(2.0)
    offs = np.array([float(o) for o, _ in stops], np.float32)
    cols = [L._parse_colour(c) for _, c in stops]
    rgba = np.zeros((h, w, 4), np.float32)
    for ch in range(4):
        vals = np.array([c[ch] for c in cols], np.float32)
        rgba[..., ch] = np.interp(d, offs, vals)
    if blur_px > 0:
        import cv2
        sigma = blur_px / 2.0
        # premultiplied blur of the colour channels + alpha
        a = rgba[..., 3]
        for ch in range(3):
            rgba[..., ch] = cv2.GaussianBlur(rgba[..., ch] * a, (0, 0), sigma)
        a = cv2.GaussianBlur(a, (0, 0), sigma)
        rgba[..., 3] = a
        rgba[..., :3] = np.where(a[..., None] > 1e-6, rgba[..., :3] / np.maximum(a[..., None], 1e-6), 0.0)
    return rgba


def _radial_stops_sprite(low, w: float, h: float, stops, blur_px: float = 0.0, stem: str = "glow") -> str:
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    key = ("radstops", W, H, tuple((round(o, 4), L._hex8(*L._parse_colour(c))) for o, c in stops),
           round(blur_px, 2))
    if key in low.assets:
        return low.assets[key]
    rgba = _radial_stops_array(W, H, stops, blur_px)
    arr = np.clip(np.dstack([rgba[..., 0] * 255, rgba[..., 1] * 255, rgba[..., 2] * 255,
                             rgba[..., 3] * 255]), 0, 255).astype(np.uint8)
    return T2._save_asset(low, key, stem, Image.fromarray(arr, "RGBA"))


def _apply_alpha_mask(rgba: np.ndarray, mask: Image.Image) -> np.ndarray:
    m = np.asarray(mask.convert("L"), np.float32) / 255.0
    out = rgba.copy()
    out[..., 3] *= m
    return out


def _to_image(rgba: np.ndarray) -> Image.Image:
    arr = np.clip(np.dstack([rgba[..., 0] * 255, rgba[..., 1] * 255, rgba[..., 2] * 255,
                             rgba[..., 3] * 255]), 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _bake_lid_sprite(low, w: float, h: float, bg: str, primary: str, stem: str) -> str:
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    U = low.U
    key = ("d3lid", W, H, round(20 * U, 2), L._to_hex8(bg), L._to_hex8(primary))
    if key in low.assets:
        return low.assets[key]
    radius = min(20 * U, W / 2.0, H / 2.0)
    bezel = 15 * U
    # layered lid gradient (CSS linear-gradient(148deg, #33363d, #141519 42%, #23252b 72%, #101114))
    # tinted very slightly with the shot's primary so the cache key matches the scenery contract
    stops = [(0.0, _mix("#33363d", primary, 0.04)), (0.42, _mix("#141519", primary, 0.04)),
             (0.72, _mix("#23252b", primary, 0.04)), (1.0, _mix("#101114", primary, 0.04))]
    rgba = _linear_rgba(W, H, 148.0, stops)
    mask = T2._round_mask(W, H, radius)
    rgba = _apply_alpha_mask(rgba, mask)
    img = _to_image(rgba)

    # screen background (#0b0b0d) + inset ring, rounded 10U
    sw = max(1.0, W - 2 * bezel)
    sh = max(1.0, H - 2 * bezel)
    sr = min(10 * U, sw / 2.0, sh / 2.0)
    screen = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(screen)
    sd.rounded_rectangle([bezel, bezel, bezel + sw - 1, bezel + sh - 1], radius=sr,
                         fill=(11, 11, 13, 255), outline=(0, 0, 0, 204), width=1)
    img = Image.alpha_composite(img, screen)

    det = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(det)
    # camera dot (.h-cam-dot): 7U circle at top 4U, centered
    dr = 3.5 * U
    dcx, dcy = W / 2.0, 4 * U + dr
    dd.ellipse([dcx - dr, dcy - dr, dcx + dr, dcy + dr], fill=(69, 75, 84, 255), outline=(0, 0, 0, 160), width=max(1, int(round(1 * U))))
    # bottom bar (::after): left/right 12%, bottom 4U, height 5U
    bar_h = 5 * U
    bar_y0 = H - 4 * U - bar_h
    dd.rounded_rectangle([0.12 * W, bar_y0, 0.88 * W, bar_y0 + bar_h], radius=bar_h / 2.0,
                         fill=(255, 255, 255, 26))
    # outer inset hairline (inset 0 0 0 1px rgba(255,255,255,.16))
    dd.rounded_rectangle([0, 0, W - 1, H - 1], radius=radius, outline=(255, 255, 255, 41), width=1)
    img = Image.alpha_composite(img, det)

    # top inset highlight (inset 0 2U 3U rgba(255,255,255,.18))
    yy = np.arange(H, dtype=np.float32)[:, None]
    top_a = np.clip(1.0 - yy / max(1.0, 5 * U), 0.0, 1.0) * 0.18 * np.ones((1, W), np.float32)
    top_a *= np.asarray(mask, np.float32) / 255.0
    hi = np.zeros((H, W, 4), np.float32)
    hi[..., :3] = 1.0
    hi[..., 3] = top_a
    img = Image.alpha_composite(img, _to_image(hi))
    return T2._save_asset(low, key, stem, img)


def _bake_base_sprite(low, w: float, h: float, bg: str, primary: str, stem: str) -> str:
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    U = low.U
    key = ("d3base", W, H, round(16 * U, 2), L._to_hex8(bg), L._to_hex8(primary))
    if key in low.assets:
        return low.assets[key]
    radius = min(16 * U, W / 2.0, H / 2.0)
    # metallic base gradient (CSS) + top sheen + soft theme tint
    stops = [(0.0, _mix("#d4d7dd", primary, 0.04)), (0.48, _mix("#a9adb6", primary, 0.04)),
             (0.82, _mix("#9298a1", primary, 0.04)), (1.0, _mix("#7e848e", primary, 0.04))]
    rgba = _linear_rgba(W, H, 180.0, stops)
    mask = T2._round_mask(W, H, radius, bottom_only=True)
    rgba = _apply_alpha_mask(rgba, mask)
    img = _to_image(rgba)

    # top highlight linear-gradient(180deg, rgba(255,255,255,.55) 0%, transparent 26%)
    yy = np.arange(H, dtype=np.float32)[:, None]
    sh_a = np.clip(1.0 - yy / max(1.0, 0.26 * H), 0.0, 1.0) * 0.55 * np.ones((1, W), np.float32)
    sh_a *= np.asarray(mask, np.float32) / 255.0
    sheen = np.zeros((H, W, 4), np.float32)
    sheen[..., :3] = 1.0
    sheen[..., 3] = sh_a
    img = Image.alpha_composite(img, _to_image(sheen))

    det = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(det)
    # keyboard area (::before): left/right 5%, top 15%, height 42%, rounded 10U,
    # repeating dark key stripes + soft horizontal shade
    kx0, kx1 = 0.05 * W, 0.95 * W
    ky0, ky1 = 0.15 * H, 0.57 * H
    kr = min(10 * U, (kx1 - kx0) / 2.0, (ky1 - ky0) / 2.0)
    kmask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(kmask).rounded_rectangle([kx0, ky0, kx1, ky1], radius=kr, fill=255)
    keyed = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    kd = ImageDraw.Draw(keyed)
    kd.rounded_rectangle([kx0, ky0, kx1, ky1], radius=kr, fill=(20, 22, 26, 12))
    step = 26 * U
    bar_w = 18 * U
    x = kx0 + 2 * U
    while x < kx1:
        kd.rectangle([x, ky0, min(kx1, x + bar_w), ky1], fill=(20, 22, 26, 18))
        x += step
    kd.rounded_rectangle([kx0, ky0, kx1, ky1], radius=kr, outline=(20, 22, 26, 16), width=1)
    ka = np.asarray(kmask, np.float32)[..., None] / 255.0
    karr = np.array(keyed, np.float32)
    karr[..., 3] *= ka[..., 0]
    keyed = Image.fromarray(np.clip(karr, 0, 255).astype(np.uint8), "RGBA")
    img = Image.alpha_composite(img, keyed)

    # trackpad (::after): left/right 38%, bottom 9%, height 20%
    tx0, tx1 = 0.38 * W, 0.62 * W
    ty0, ty1 = H * 0.71, H * 0.91
    tr = min(8 * U, (tx1 - tx0) / 2.0, (ty1 - ty0) / 2.0)
    dd.rounded_rectangle([tx0, ty0, tx1, ty1], radius=tr, fill=(20, 22, 26, 28),
                         outline=(20, 22, 26, 31), width=1)
    # notch (.h-lap-notch): bottom center, width 120U, height 9U, rounded bottom 10U
    nw = min(120 * U, W * 0.6)
    nh = min(9 * U, H)
    nx0, nx1 = W / 2.0 - nw / 2.0, W / 2.0 + nw / 2.0
    ny0 = H - nh
    nmask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(nmask).rounded_rectangle([nx0, ny0, nx1, ny0 + nh * 2], radius=min(10 * U, nw / 2.0), fill=255)
    narr = np.zeros((H, W, 4), np.float32)
    narr[..., :3] = np.array([30, 32, 38]) / 255.0
    narr[..., 3] = (0.35 * np.asarray(nmask, np.float32) / 255.0) * (np.asarray(mask, np.float32) / 255.0)
    # clip notch to the base mask area
    ymask = np.zeros((H, W), np.float32)
    ymask[max(0, int(ny0)):, :] = 1.0
    narr[..., 3] *= ymask
    img = Image.alpha_composite(img, _to_image(narr))
    # bottom inner shadow
    yy2 = np.arange(H, dtype=np.float32)[:, None]
    bot_a = np.clip((yy2 - (H - 3 * U)) / max(1.0, 3 * U), 0.0, 1.0) * 0.28 * np.ones((1, W), np.float32)
    bot_a *= np.asarray(mask, np.float32) / 255.0
    bot = np.zeros((H, W, 4), np.float32)
    bot[..., 3] = bot_a
    img = Image.alpha_composite(img, _to_image(bot))
    return T2._save_asset(low, key, stem, img)


def _layers_board_asset(low, uri, w: float, h: float, radius: float, brightness: float, stem: str):
    W, H = max(1, int(round(w))), max(1, int(round(h)))
    key = ("layersboard", str(uri), W, H, round(radius, 2), round(brightness, 3))
    if key in low.assets:
        return low.assets[key]
    img = T2._open_image(low, uri, stem)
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
    if abs(brightness - 1.0) > 1e-6:
        arr = np.array(out, np.float32)
        arr[..., :3] = np.clip(arr[..., :3] * brightness, 0, 255)
        out = Image.fromarray(arr.astype(np.uint8), "RGBA")
    if radius > 0:
        out = T2._apply_round(out, radius)
    return T2._save_asset(low, key, stem, out)


def _layer_crop_asset(low, uri, pw: float, ph: float, r, radius: float, stem: str):
    x, y, cw_n, ch_n = r
    W = max(1, int(round(cw_n * pw)))
    H = max(1, int(round(ch_n * ph)))
    key = ("layercrop", str(uri), round(pw, 2), round(ph, 2), round(x, 4), round(y, 4),
           round(cw_n, 4), round(ch_n, 4), round(radius, 2))
    if key in low.assets:
        return low.assets[key]
    img = T2._open_image(low, uri, stem)
    if img is not None and img.size[0] > 0 and img.size[1] > 0:
        PW, PH = max(1, int(round(pw))), max(1, int(round(ph)))
        scaled = img.resize((PW, PH), Image.LANCZOS)
        x0 = max(0, int(round(x * pw)))
        y0 = max(0, int(round(y * ph)))
        x1 = min(PW, x0 + W)
        y1 = min(PH, y0 + H)
        crop = scaled.crop((x0, y0, max(x0 + 1, x1), max(y0 + 1, y1)))
        if crop.size != (W, H):
            crop = crop.resize((W, H), Image.LANCZOS)
        out = crop
    else:
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if radius > 0:
        out = T2._apply_round(out, radius)
    # CSS border 1px rgba(255,255,255,.75) + inset 1px rgba(255,255,255,.20)
    d = ImageDraw.Draw(out)
    rr = min(radius, W / 2.0, H / 2.0)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=rr, outline=(255, 255, 255, 191), width=1)
    if W > 2 and H > 2:
        d.rounded_rectangle([1, 1, W - 2, H - 2], radius=max(0.0, rr - 1.0), outline=(255, 255, 255, 51), width=1)
    return T2._save_asset(low, key, stem, out)


# --------------------------------------------------------------------------------------------------
# 1. ui_native (shots_ui.js)
# --------------------------------------------------------------------------------------------------
def _tpl_ui_native(b, p: dict):
    low = b.low
    W, H = low.W, low.H
    U = min(W, H) / 1080.0                       # shots_ui.js local U (removes the portrait 1.3 boost)
    pal = b.pal()
    motion = low.theme["motion"]

    ui = p.get("ui") if isinstance(p.get("ui"), dict) else None
    nodes = []
    if ui is not None and isinstance(ui.get("nodes"), list):
        for raw in ui["nodes"]:
            if isinstance(raw, dict) and _box4(raw.get("box")):
                n = dict(raw)
                n["box"] = [float(v) for v in raw["box"][:4]]
                nodes.append(n)
    if ui is None or not nodes:
        low.messages.append({"code": "ui_empty", "shot": b.sid, "message": "ui_native: no spec nodes"})
        return

    static_mode = p.get("static") is True
    dur = max(0.8, b.dur or 4.0)
    a_span, b_span = b.span_frames()
    frames_span = list(range(a_span, b_span + 1))

    by_id = {}
    for n in nodes:
        if n.get("id") is not None:
            by_id[str(n["id"])] = n
    groups_raw = ui.get("groups") if isinstance(ui.get("groups"), list) else []
    groups = [g for g in groups_raw if isinstance(g, dict) and g.get("id") is not None]
    group_by_id = {str(g["id"]): g for g in groups}

    def resolve_members(gid, seen):
        s = str(gid)
        if s in seen:
            return []
        seen.add(s)
        g = group_by_id.get(s)
        if g is None:
            return [s] if s in by_id else []
        out = []
        for m in (g.get("members") if isinstance(g.get("members"), list) else []):
            out.extend(resolve_members(m, seen))
        return out

    def group_box(g):
        bb = _box4(g.get("box"))
        if bb:
            return bb
        boxes = [by_id[i]["box"] if i in by_id else None for i in resolve_members(g["id"], set())]
        return _union(boxes)

    src = ui.get("src") if isinstance(ui.get("src"), dict) else {}
    src_w = _num(src.get("w"), max(n["box"][0] + n["box"][2] for n in nodes))
    src_h = _num(src.get("h"), max(n["box"][1] + n["box"][3] for n in nodes))
    if src_w <= 0 or src_h <= 0:
        low.messages.append({"code": "ui_empty", "shot": b.sid,
                             "message": "ui_native: source size must be positive"})
        return
    src_box = [0.0, 0.0, src_w, src_h]

    # ---- focus box ----
    focus_box = None
    focus_id = None
    pf = p.get("focus")
    uf = ui.get("focus")
    focus_ref = pf if (isinstance(pf, str) and pf) else (uf if (isinstance(uf, str) and uf) else None)
    if isinstance(pf, list) and len(pf) == 4 and all(_is_num(v) for v in pf):
        f = [float(v) for v in pf]
        if all(0 <= v <= 1 for v in f):
            focus_box = [f[0] * src_w, f[1] * src_h, f[2] * src_w, f[3] * src_h]
        else:
            focus_box = _box4(f)
    elif focus_ref:
        focus_id = str(focus_ref)
        g = group_by_id.get(focus_id)
        if g is not None:
            focus_box = group_box(g)
        elif focus_id in by_id:
            focus_box = list(by_id[focus_id]["box"][:4])
    row_groups = [g for g in groups if g.get("type") == "row"]
    if not focus_box and row_groups:
        g = row_groups[0]
        focus_id = str(g["id"])
        focus_box = group_box(g)
    if not focus_box:
        inp0 = next((n for n in nodes if n.get("type") == "input"), None)
        btn = inp0 or next((n for n in nodes if n.get("type") == "button"), None)
        if btn is not None:
            focus_box = list(btn["box"][:4])

    # ---- region (crop) and scale ----
    region = list(src_box)
    explicit_crop = False
    crop_raw = p.get("crop")
    if isinstance(crop_raw, list) and len(crop_raw) == 4 and all(_is_num(v) for v in crop_raw):
        cr = [float(v) for v in crop_raw]
        cb = [cr[0] * src_w, cr[1] * src_h, cr[2] * src_w, cr[3] * src_h] if all(0 <= v <= 1 for v in cr) else cr[:4]
        ci = _inter(cb, src_box)
        if ci and ci[2] > 8 and ci[3] > 8:
            region = ci
            explicit_crop = True
    max_w, max_h = 0.78 * W, 0.8 * H
    fit = p.get("fit")
    if _is_num(fit) and 0 < fit <= 1:
        max_w, max_h = float(fit) * W, float(fit) * H
    elif _is_num(fit) and fit > 1:
        max_w, max_h = float(fit), 0.92 * H
    elif isinstance(fit, list) and len(fit) == 2 and all(_is_num(v) for v in fit):
        max_w, max_h = float(fit[0]) * W, float(fit[1]) * H
    ui_font = ui.get("font") if isinstance(ui.get("font"), dict) else {}
    font_scale = _num(ui_font.get("scale"), 1.0) or 1.0
    fam_raw = str(ui_font.get("family") or "")
    family = L._resolve_family(fam_raw) if re.fullmatch(r"[A-Za-z][\w -]{0,40}", fam_raw) else low.theme["font_body"]

    def in_region(n):
        ov = _inter(n["box"], region)
        if not ov:
            return False
        if n.get("type") == "panel":
            return True
        area = n["box"][2] * n["box"][3]
        return area > 0 and ov[2] * ov[3] >= 0.3 * area

    sizes = []
    for n in nodes:
        if in_region(n) and n.get("type") in ("text", "input", "button"):
            s = _num(n.get("size"), 14 if n.get("type") == "text" else 13)
            if s >= 8:
                sizes.append(s)
    sizes.sort()
    rep_size = sizes[int(math.floor(0.2 * (len(sizes) - 1)))] if sizes else 13.0
    needed = _clamp(22 * U * 1.03 / max(6.0, rep_size * font_scale), 0.2, 6.0)
    scale = min(max_w / region[2], max_h / region[3])
    safe_w, safe_h = 0.92 * W, 0.92 * H
    if needed > scale:
        if region[2] * needed <= safe_w and region[3] * needed <= safe_h:
            scale = needed
        elif not explicit_crop:
            inp_n0 = next((n for n in nodes if n.get("type") == "input" and in_region(n)), None)
            inp_box = inp_n0["box"] if (inp_n0 is not None and focus_box is not None
                                        and inp_n0["box"][1] < focus_box[1] + focus_box[3]) else None
            anchor = _union([focus_box, inp_box]) or region
            crop_w = min(region[2], safe_w / needed)
            crop_h = min(region[3], safe_h / needed)
            ax = _clamp(anchor[0] - crop_w * 0.04, region[0], region[0] + region[2] - crop_w)
            ay = _clamp(anchor[1] - crop_h * 0.05, region[1], region[1] + region[3] - crop_h)
            region = [ax, ay, crop_w, crop_h]
            scale = needed
    scale = _clamp(scale, 0.05, 8.0)
    disp_w, disp_h = region[2] * scale, region[3] * scale
    wrap_l, wrap_t = (W - disp_w) / 2.0, (H - disp_h) / 2.0

    def font_px(n):
        s = _num(n.get("size"), 14 if n.get("type") == "text" else 13) * font_scale
        return _clamp(max(s * scale, min(22.6 * U, s * scale * 1.6)), 4.0, 220.0)

    def rad_of(n, w, h):
        return min(_num(n.get("radius"), 0.0) * scale, min(w, h) / 2.0)

    type_str = p.get("type") if isinstance(p.get("type"), str) else ""
    inp_node = next((n for n in nodes if n.get("type") == "input" and in_region(n)), None)
    do_type = (not static_mode) and inp_node is not None and len(type_str) > 0
    pal_primary = pal["primary"] or low.theme["primary"]
    pal_fg = pal["fg"] or low.theme["fg"]
    ui_bg = _css_colour(low, pal, ui.get("bg"), None)

    # ---- DOM -> scene elements ----
    glow_w, glow_h = 0.70 * W, 0.60 * H
    glow = b.el(f"{b.sid}-uin-glow", "sprite", W / 2.0, 0.55 * H, glow_w, glow_h,
                anchor=(0.5, 0.5), role="secondary")
    glow.texture = T2._ellipse_glow_sprite(low, pal_primary, glow_w, glow_h, 0.70, 80 * U)
    glow.base_opacity = 0.6
    if ui_bg:
        bg_el = b.el(f"{b.sid}-uin-bg", "sprite", wrap_l + disp_w / 2.0, wrap_t + disp_h / 2.0,
                     disp_w, disp_h, anchor=(0.5, 0.5), role="secondary")
        bg_el.texture = L._swatch_sprite(low, ui_bg)

    node_group: dict[str, L.Group] = {}
    node_els: dict[str, list] = {}
    node_tin: dict[str, object] = {}
    uin: dict[str, dict] = {}
    node_pos: dict[str, dict] = {}

    ph_light_col = L._to_hex8("rgba(0,0,0,.45)")
    ph_dark_col = L._to_hex8("rgba(255,255,255,.45)")

    for n in nodes:
        if n.get("id") is None or not in_region(n):
            continue
        nid = str(n["id"])
        ov = _inter(n["box"], region)
        clipped = bool(ov and (ov[0] != n["box"][0] or ov[1] != n["box"][1]
                               or ov[2] != n["box"][2] or ov[3] != n["box"][3]))
        bb = ov or n["box"]
        x = (bb[0] - region[0]) * scale
        y = (bb[1] - region[1]) * scale
        w = max(1.0, bb[2] * scale)
        h = max(1.0, bb[3] * scale)
        left = wrap_l + x
        top = wrap_t + y
        cx = left + w / 2.0
        cy = top + h / 2.0
        grp = L.Group(cx, cy, motion)
        node_group[nid] = grp
        node_els[nid] = []
        node_pos[nid] = {"x": x, "y": y, "w": w, "h": h, "left": left, "top": top,
                         "cx": cx, "cy": cy, "clipped": clipped}
        ntype = n.get("type")
        if ntype == "panel":
            fill = _css_colour(low, pal, n.get("fill"), None)
            border = _css_colour(low, pal, n.get("border"), None)
            radius = rad_of(n, w, h)
            bw = max(1.0, scale) if border else 0.0
            e = b.el(f"{b.sid}-{nid}", "sprite", cx, cy, w, h, anchor=(0.5, 0.5), group=grp)
            e.texture = L._plate_sprite(low, w, h, radius, fill or "transparent", border, bw)
            if n.get("shadow"):
                e.shadow = [{"dx": 0.0, "dy": round(34 * U, 2), "blur": round(90 * U, 2), "spread": 0.0,
                             "color": "#000000", "inset": False, "opacity": 0.45}]
            node_els[nid].append(e)
        elif ntype == "text":
            text = re.sub(r"\r?\n", " ", str(n.get("text") or ""))
            fs = font_px(n)
            weight = int(_num(n.get("weight"), 400))
            colour = _css_colour(low, pal, n.get("color"), "var(--fg)") or pal_fg
            align = _align_of(n)
            t_adv = max(1.0, L.adv(text, family, weight, fs, 0.0))
            el_h = fs * 1.18
            if align == "center":
                ax, tx = 0.5, left + w / 2.0
            elif align == "right":
                ax, tx = 1.0, left + w
            else:
                ax, tx = 0.0, left
            te = b.text_el(f"{b.sid}-{nid}", tx, top, t_adv, el_h, text, family, weight, fs, colour,
                           anchor=(ax, 0.0), tracking=0.0, group=grp)
            node_els[nid].append(te)
            node_tin[nid] = te
        elif ntype == "input":
            fs = font_px(n)
            weight = int(_num(n.get("weight"), 400))
            fill = _css_colour(low, pal, n.get("fill"), None)
            border = _css_colour(low, pal, n.get("border"), None)
            radius = rad_of(n, w, h)
            bw = max(1.0, scale) if border else 0.0
            plate = b.el(f"{b.sid}-{nid}", "sprite", cx, cy, w, h, anchor=(0.5, 0.5), group=grp)
            plate.texture = L._plate_sprite(low, w, h, radius, fill or "transparent", border, bw)
            node_els[nid].append(plate)
            light = _js_lum(_col(n.get("fill"), (ui.get("bg") or ""))) > 0.5
            txt_colour = _css_colour(low, pal, n.get("color"),
                                     "#2f2c28" if light else "var(--fg)") or pal_fg
            ph_colour = ph_light_col if light else ph_dark_col
            pad_left = fs * 0.45
            raw_text = str(n.get("text") or "")
            ph_text = str(n.get("placeholder") or "")
            initial = (type_str or raw_text) if static_mode else ("" if do_type else raw_text)
            ph_el = None
            if initial == "" and ph_text:
                ph_w = max(1.0, L.adv(ph_text, family, weight, fs, 0.0))
                ph_el = b.text_el(f"{b.sid}-{nid}-ph", left + pad_left, cy, ph_w, fs * 1.18, ph_text,
                                  family, weight, fs, ph_colour, anchor=(0.0, 0.5), tracking=0.0, group=grp)
                node_els[nid].append(ph_el)
            txt_text = type_str if (not static_mode and do_type) else initial
            txt_el = None
            if txt_text != "" or do_type:
                probe_text = txt_text if txt_text != "" else type_str
                tw = max(1.0, L.adv(probe_text, family, weight, fs, 0.0))
                txt_el = b.text_el(f"{b.sid}-{nid}-txt", left + pad_left, cy, tw, fs * 1.18, probe_text,
                                   family, weight, fs, txt_colour, anchor=(0.0, 0.5), tracking=0.0, group=grp)
                node_els[nid].append(txt_el)
                node_tin[nid] = txt_el
            caret_w = max(2.0, 0.08 * fs)
            caret_h = 0.92 * fs
            base_prefix = initial if (static_mode or not do_type) else ""
            caret_local_x = x + pad_left + (L.adv(base_prefix, family, weight, fs, 0.0) if base_prefix else 0.0) + 0.07 * fs
            caret = b.el(f"{b.sid}-{nid}-caret", "sprite", wrap_l + caret_local_x, cy, caret_w, caret_h,
                         anchor=(0.0, 0.5), group=grp)
            caret.texture = L._plate_sprite(low, caret_w, caret_h, 2.0, pal_primary)
            caret.ops["opacity"].base = 1.0 if static_mode else 0.0
            caret.ops["opacity"].initial = 1.0 if static_mode else 0.0
            node_els[nid].append(caret)
            uin[nid] = {"txt": txt_el, "ph": ph_el, "caret": caret, "node": n, "fs": fs,
                        "weight": weight, "pad_left": pad_left, "x": x, "y": y, "h": h, "w": w,
                        "initial": initial, "ph_text": ph_text}
        elif ntype == "button":
            fs = font_px(n)
            weight = int(_num(n.get("weight"), 600))
            fill = _css_colour(low, pal, n.get("fill"), None)
            border = _css_colour(low, pal, n.get("border"), None)
            radius = rad_of(n, w, h)
            bw = max(1.0, scale) if border else 0.0
            plate = b.el(f"{b.sid}-{nid}", "sprite", cx, cy, w, h, anchor=(0.5, 0.5), group=grp)
            plate.texture = L._plate_sprite(low, w, h, radius, fill or "transparent", border, bw)
            node_els[nid].append(plate)
            light = _js_lum(_col(n.get("fill"), "")) > 0.5
            colour = _css_colour(low, pal, n.get("color"), "#2f2c28" if light else "#ffffff") or pal_fg
            btext = re.sub(r"\r?\n", " ", str(n.get("text") or ""))
            if btext != "":
                tw = max(1.0, L.adv(btext, family, weight, fs, 0.0))
                te = b.text_el(f"{b.sid}-{nid}-t", cx, cy, tw, fs * 1.18, btext, family, weight, fs,
                               colour, anchor=(0.5, 0.5), tracking=0.0, group=grp)
                node_els[nid].append(te)
        elif ntype in ("image", "icon"):
            radius = rad_of(n, w, h)
            crop_uri = n.get("crop")
            if isinstance(crop_uri, str) and crop_uri:
                rel = L._copy_asset(low, crop_uri, f"{b.sid}-{nid}")
                e = b.el(f"{b.sid}-{nid}", "sprite", cx, cy, w, h, anchor=(0.5, 0.5), group=grp)
                e.texture = rel if rel else L._plate_sprite(low, w, h, radius, "transparent")
                node_els[nid].append(e)
            else:
                fill = _css_colour(low, pal, n.get("fill"), None)
                plate = b.el(f"{b.sid}-{nid}", "sprite", cx, cy, w, h, anchor=(0.5, 0.5), group=grp)
                plate.texture = L._plate_sprite(low, w, h, radius, fill or "transparent")
                node_els[nid].append(plate)
                colr = _css_colour(low, pal, n.get("color"), "var(--primary)") or pal_primary
                ic = L._make_icon(b, f"{b.sid}-{nid}-i", n.get("icon") or "spark", cx, cy,
                                  w * 0.68, h * 0.68, colr, group=grp)
                node_els[nid].append(ic)
        else:
            fill = _css_colour(low, pal, n.get("fill"), None)
            radius = rad_of(n, w, h)
            e = b.el(f"{b.sid}-{nid}", "sprite", cx, cy, w, h, anchor=(0.5, 0.5), group=grp)
            e.texture = L._plate_sprite(low, w, h, radius, fill or "transparent")
            node_els[nid].append(e)

    # ---- row metadata ----
    def node_text(n):
        return str(n.get("text") or "") if n is not None else ""

    row_info = []
    for g in row_groups:
        mids = [i for i in resolve_members(g["id"], set()) if i in node_group]
        mnodes = [by_id[i] for i in mids]
        prim = next((n for n in mnodes if n.get("type") == "text" and n.get("role") in ("title", "label")), None) \
            or next((n for n in mnodes if n.get("type") == "text"), None)
        row_info.append({
            "id": str(g["id"]), "g": g, "member_ids": mids, "box": group_box(g),
            "prim_id": str(prim["id"]) if prim is not None and prim.get("id") is not None else None,
            "prim_text": node_text(prim),
            "all_text": " ".join(node_text(m) for m in mnodes).strip(),
        })
    row_info.sort(key=lambda r: ((r["box"][1] if r["box"] else 0.0), (r["box"][0] if r["box"] else 0.0)))
    row_of_node = {}
    for g in row_groups:
        for mid in resolve_members(g["id"], set()):
            row_of_node[mid] = str(g["id"])

    # ---- highlight overlay (inserted before the focus row's first content member) ----
    hl = None
    focus_row = next((r for r in row_info if r["id"] == focus_id), None) if focus_id else None
    has_focus = focus_box is not None and _inter(focus_box, region) is not None
    if not static_mode and has_focus:
        fb = _inter(focus_box, region) or focus_box
        hl_w, hl_h = fb[2] * scale, fb[3] * scale
        hl_r = min(8.0 * scale, min(hl_w, hl_h) / 2.0)
        mix_col = L.color_mix_srgb(pal_primary, 22, "transparent", 78)
        hl = b.el(f"{b.sid}-uin-hl", "sprite",
                  wrap_l + (fb[0] - region[0]) * scale + hl_w / 2.0,
                  wrap_t + (fb[1] - region[1]) * scale + hl_h / 2.0,
                  hl_w, hl_h, anchor=(0.5, 0.5))
        hl.texture = L._plate_sprite(low, hl_w, hl_h, hl_r, mix_col)
        hl.ops["opacity"].base = 0.0
        hl.ops["opacity"].initial = 0.0
        target_id = None
        if focus_row and focus_row["member_ids"]:
            target_id = next((mid for mid in focus_row["member_ids"]
                              if (by_id.get(mid) or {}).get("type") != "panel"), None)
            if target_id is None:
                target_id = focus_row["member_ids"][0]
        if target_id and node_els.get(target_id):
            target_el = node_els[target_id][0]
            b.elements.remove(hl)
            b.elements.insert(b.elements.index(target_el), hl)

    if static_mode:
        for i, e in enumerate(b.elements):
            e.z = 1000 * (b.i + 1) + i + 1
        return

    # ---- entrance choreography ----
    step_for = lambda count: _clamp((dur * 0.3) / max(1, count), 0.03, 0.085)
    in_row = set(row_of_node.keys())

    def text_reveal(node_id, t):
        te = node_tin.get(node_id)
        if te is None:
            return
        n = by_id.get(node_id)
        if n is None or n.get("type") != "text":
            return
        te.kf("y", t, 0.38, 1.2 * te.h, 0.0, "kfOut")

    root_panels = [n for n in nodes if n.get("type") == "panel" and not n.get("parent")
                   and n.get("id") is not None and str(n["id"]) in node_group]
    for n in root_panels:
        grp = node_group[str(n["id"])]
        grp.kf("opacity", 0.0, 0.55, 0.0, 1.0, "kfOut")
        grp.kf("scale", 0.0, 0.55, 0.96, 1.0, "kfOut")
    b.ev(0.05, "swoosh", -6)

    child_panels = [n for n in nodes if n.get("type") == "panel" and n.get("parent")
                    and n.get("id") is not None and str(n["id"]) in node_group
                    and str(n["id"]) not in in_row]
    child_panels.sort(key=lambda n: (n["box"][1], n["box"][0], str(n.get("parent"))))
    panel_t = {}
    for i, n in enumerate(child_panels):
        nid = str(n["id"])
        t = 0.14 + i * step_for(len(child_panels))
        panel_t[nid] = t
        grp = node_group[nid]
        grp.kf("opacity", t, 0.45, 0.0, 1.0, "kfOut")
        grp.kf("y", t, 0.45, 12 * U, 0.0, "kfOut")

    for i, r in enumerate(row_info):
        t = 0.24 + i * step_for(len(row_info))
        for mid in r["member_ids"]:
            grp = node_group[mid]
            grp.kf("opacity", t, 0.45, 0.0, 1.0, "kfOut")
            grp.kf("y", t, 0.45, 12 * U, 0.0, "kfOut")
        for mid in resolve_members(r["id"], set()):
            text_reveal(mid, t + 0.1)
        if i < 4:
            box = r["box"]
            cx_box = (box[0] + box[2] / 2.0) if box else 0.0
            pan = _clamp(((cx_box - region[0]) / max(1.0, region[2]) - 0.5), -0.5, 0.5)
            b.ev(t + 0.05, "tick", -13, pan)

    covered = {str(n["id"]) for n in root_panels} | {str(n["id"]) for n in child_panels}
    row_node_values = set(row_of_node.values())
    rest = []
    for n in nodes:
        nid = str(n["id"]) if n.get("id") is not None else None
        if nid is None or nid not in node_group:
            continue
        if nid in covered or nid in in_row:
            continue
        if n.get("type") == "text" and nid in row_node_values:
            continue
        rest.append(n)
    rest.sort(key=lambda n: (n["box"][1], n["box"][0]))
    for i, n in enumerate(rest):
        nid = str(n["id"])
        parent = n.get("parent")
        if parent and str(parent) in panel_t:
            t = panel_t[str(parent)] + 0.08
        else:
            t = 0.24 + i * step_for(len(rest))
        grp = node_group[nid]
        grp.kf("opacity", t, 0.45, 0.0, 1.0, "kfOut")
        grp.kf("y", t, 0.45, 12 * U, 0.0, "kfOut")
        text_reveal(nid, t + 0.08)

    # ---- beat schedule ----
    raw_results = p.get("results") if isinstance(p.get("results"), list) else []
    results = [r for r in (_js_string(x) for x in raw_results) if len(r) > 0]
    has_results = len(results) > 0
    type_dur = _clamp(len(type_str) * 0.055, 0.45, max(0.5, dur * 0.34)) if do_type else 0.0

    def schedule(td):
        cam_start = _clamp(dur * 0.14, 0.35, 0.8)
        cam_dur = _clamp(dur * 0.18, 0.6, 0.95)
        click_in_t = cam_start + cam_dur * 0.55 + 0.72
        type_start = click_in_t + 0.06
        type_end = type_start + td
        res_start = type_end + 0.2
        if has_results:
            row_move_start = res_start + 0.55
        elif do_type:
            row_move_start = type_end + 0.12
        else:
            row_move_start = cam_start + cam_dur + 0.2
        click_row_t = row_move_start + 0.65
        return {"camStart": cam_start, "camDur": cam_dur, "clickInT": click_in_t,
                "typeStart": type_start, "typeEnd": type_end, "resStart": res_start,
                "rowMoveStart": row_move_start, "clickRowT": click_row_t,
                "labelT": click_row_t + 0.16}

    S = schedule(type_dur)
    if S["labelT"] > dur - 0.45 and do_type:
        type_dur = max(0.3, type_dur - (S["labelT"] - (dur - 0.45)))
        S = schedule(type_dur)

    # ---- camera push toward the focus box (safe-area clamped) ----
    cam_final = {"z": 1.0, "x": 0.0, "y": 0.0}
    if has_focus:
        fb = _inter(focus_box, region)
        fw_px = max(1.0, fb[2] * scale)
        fh_px = max(1.0, fb[3] * scale)
        zoom = _clamp((W * 0.72) / fw_px, 1.3, 1.6)
        zoom = min(zoom, max(1.05, safe_w / fw_px), max(1.05, safe_h / fh_px))
        fcx = wrap_l + (fb[0] + fb[2] / 2.0 - region[0]) * scale
        fcy = wrap_t + (fb[1] + fb[3] / 2.0 - region[1]) * scale
        s_l, s_r = W * 0.04 + 2, W * 0.96 - 2
        s_t, s_b = H * 0.04 + 2, H * 0.96 - 2
        t_boxes = []
        for n in nodes:
            if not in_region(n) or n.get("type") not in ("text", "input", "button"):
                continue
            b2 = _inter(n["box"], region)
            if not b2:
                continue
            bx, bw = b2[0], b2[2]
            is_clipped = (b2[0] != n["box"][0] or b2[1] != n["box"][1]
                          or b2[2] != n["box"][2] or b2[3] != n["box"][3])
            if n.get("type") == "text" and not is_clipped:
                extra = b2[2] * 0.35
                al = _align_of(n)
                if al == "right":
                    bx -= extra
                elif al == "center":
                    bx -= extra / 2.0
                bw += extra
            t_boxes.append({"x": wrap_l + (bx - region[0]) * scale,
                            "y": wrap_t + (b2[1] - region[1]) * scale,
                            "w": bw * scale, "h": b2[3] * scale})

        def spread(get, size):
            wh = "w" if size == "x" else "h"
            lo_b = (s_l - 3) if size == "x" else (s_t - 3)
            hi_b = (s_r + 3) if size == "x" else (s_b + 3)
            inside = [t for t in t_boxes if get(t) >= lo_b and get(t) + t[wh] <= hi_b]
            if not inside:
                return 0.0
            return max(get(t) + t[wh] for t in inside) - min(get(t) for t in inside)

        sp_x = spread(lambda t: t["x"], "x")
        sp_y = spread(lambda t: t["y"], "y")
        if sp_x > 0:
            zoom = max(1.0, min(zoom, (s_r - s_l) * 0.995 / sp_x))
        if sp_y > 0:
            zoom = max(1.0, min(zoom, (s_b - s_t) * 0.995 / sp_y))
        tx = -zoom * (fcx - W / 2.0)
        ty = -zoom * (fcy - H / 2.0)
        x_lo, x_hi = -math.inf, math.inf
        y_lo, y_hi = -math.inf, math.inf
        for t in t_boxes:
            if t["x"] >= s_l - 3 and t["x"] + t["w"] <= s_r + 3:
                x_lo = max(x_lo, s_l - (W / 2.0 + zoom * (t["x"] - W / 2.0)))
                x_hi = min(x_hi, s_r - (W / 2.0 + zoom * (t["x"] + t["w"] - W / 2.0)))
            if t["y"] >= s_t - 3 and t["y"] + t["h"] <= s_b + 3:
                y_lo = max(y_lo, s_t - (H / 2.0 + zoom * (t["y"] - H / 2.0)))
                y_hi = min(y_hi, s_b - (H / 2.0 + zoom * (t["y"] + t["h"] - H / 2.0)))
        tx = _clamp(tx, x_lo, x_hi) if x_lo <= x_hi else (x_lo + x_hi) / 2.0
        ty = _clamp(ty, y_lo, y_hi) if y_lo <= y_hi else (y_lo + y_hi) / 2.0
        if not math.isfinite(tx):
            tx = -zoom * (fcx - W / 2.0)
        if not math.isfinite(ty):
            ty = -zoom * (fcy - H / 2.0)
        cam_final = {"z": zoom, "x": tx, "y": ty}
        b.cam.kf("scale", S["camStart"], S["camDur"], 1.0, zoom, "kfInOut")
        b.cam.kf("x", S["camStart"], S["camDur"], 0.0, tx, "kfInOut")
        b.cam.kf("y", S["camStart"], S["camDur"], 0.0, ty, "kfInOut")
    else:
        b.drift(0.02, dur=dur)

    # ---- cursor + ripple ----
    def spec_pt(box):
        cx = _clamp(box[0] + box[2] / 2.0, region[0], region[0] + region[2])
        cy = _clamp(box[1] + box[3] / 2.0, region[1], region[1] + region[3])
        return [(cx - region[0]) * scale, (cy - region[1]) * scale]

    want_cursor = do_type or has_focus
    cursor = None
    ripple = None
    if want_cursor:
        rip_sz = 40.0 * low.U
        ripple = b.el(f"{b.sid}-uin-ripple", "svg", wrap_l, wrap_t, rip_sz, rip_sz, anchor=(0.5, 0.5))
        ripple.svg = {"view_box": [0.0, 0.0, rip_sz, rip_sz], "paths": [{
            "d": T2._circle_path(rip_sz / 2.0, rip_sz / 2.0, rip_sz / 2.0 - 1.5 * low.U),
            "stroke": L._to_hex8(pal_primary), "stroke_width": 3.0 * low.U, "fill": "none"}]}
        ripple.ops["opacity"].base = 0.0
        ripple.ops["opacity"].initial = 0.0
        cur_sz = 34.0 * low.U
        cursor = b.el(f"{b.sid}-uin-cursor", "svg", wrap_l - 4.0 + 0.1 * cur_sz, wrap_t - 2.0 + 0.1 * cur_sz,
                      cur_sz, cur_sz, anchor=(0.1, 0.1))
        cursor.svg = L._cursor_svg_payload()
        cursor.shadow = [{"dx": 0.0, "dy": 4.0, "blur": 8.0, "spread": 0.0,
                          "color": "#000000", "inset": False, "opacity": 0.40}]
        cursor.ops["opacity"].base = 0.0
        cursor.ops["opacity"].initial = 0.0

    def move_cursor(target, t_start, move_dur, first):
        if cursor is None:
            return
        tx, ty = target[0], target[1]
        if first:
            fx = tx + disp_w * 0.16
            fy = ty + disp_h * 0.30
            cursor.kf("x", t_start, move_dur, fx, tx, "power3.out")
            cursor.kf("y", t_start, move_dur, fy, ty, "power3.out")
            cursor.kf("opacity", t_start, move_dur, 0.0, 1.0, "power3.out")
        else:
            cursor.to("x", t_start, move_dur, tx, "power3.out")
            cursor.to("y", t_start, move_dur, ty, "power3.out")
            cursor.to("opacity", t_start, move_dur, 1.0, "power3.out")

    def click_at(t, pt):
        if cursor is None:
            return
        ripple.ops["x"].set(t, pt[0])
        ripple.ops["y"].set(t, pt[1])
        cursor.kf("sx", t, 0.07, 1.0, 0.82, "power1.inOut", immediate=False)
        cursor.kf("sy", t, 0.07, 1.0, 0.82, "power1.inOut", immediate=False)
        cursor.kf("sx", t + 0.07, 0.07, 0.82, 1.0, "power1.inOut", immediate=False)
        cursor.kf("sy", t + 0.07, 0.07, 0.82, 1.0, "power1.inOut", immediate=False)
        ripple.kf("sx", t, 0.6, 0.0, 3.0, "power2.out")
        ripple.kf("sy", t, 0.6, 0.0, 3.0, "power2.out")
        ripple.kf("opacity", t, 0.6, 0.7, 0.0, "power2.out")
        b.ev(t, "click", -3, 0.2)

    # ---- typing ----
    caret_node = None
    inp_rec = uin.get(str(inp_node["id"])) if (inp_node is not None and inp_node.get("id") is not None) else None
    if inp_rec is not None:
        caret_node = inp_rec["caret"]
        if do_type:
            pt = [(inp_node["box"][0] - region[0]) * scale + max(16 * U, inp_node["box"][2] * scale * 0.07),
                  (inp_node["box"][1] + inp_node["box"][3] / 2.0 - region[1]) * scale]
            move_cursor(pt, S["clickInT"] - 0.7, 0.48, True)
            click_at(S["clickInT"], pt)
            if inp_rec["txt"] is not None:
                inp_rec["txt"].text_steps = T2._typing_steps(type_str, frames_span, b.local_at,
                                                             S["typeStart"], type_dur)

            def typed_count(loc):
                if loc < S["typeStart"]:
                    return 0
                return T2._jsround(len(type_str) * _clamp((loc - S["typeStart"]) / max(1e-9, type_dur), 0.0, 1.0))

            for k in frames_span:
                m = typed_count(b.local_at(k))
                prefix = type_str[:m]
                caret_node.override("x", k, L.adv(prefix, family, inp_rec["weight"], inp_rec["fs"], 0.0) if prefix else 0.0)
            ph_el = inp_rec["ph"]
            if ph_el is not None:
                steps = []
                prev = None
                for k in frames_span:
                    txt = "" if typed_count(b.local_at(k)) > 0 else inp_rec["ph_text"]
                    if txt != prev:
                        steps.append({"t": float(k), "text": txt})
                        prev = txt
                ph_el.text_steps = steps or [{"t": float(a_span), "text": inp_rec["ph_text"]}]
            T2._blink(caret_node, S["clickInT"], min(dur, S["clickRowT"] - 0.4))
            cps = len(type_str) / max(0.1, type_dur)
            for k in range(0, len(type_str), 3):
                b.ev(S["typeStart"] + k / cps, "type", -12, 0.1)
        else:
            T2._blink(caret_node, 0.4, dur)

    # ---- results filter / relabel ----
    if has_results and row_info:
        def norm(s):
            return _js_string(s or "").lower().strip()

        res_norm = [norm(r) for r in results]
        matched = [r for r in row_info
                   if norm(r["prim_text"]) in res_norm
                   or any(x and norm(r["all_text"]).find(x) >= 0 for x in res_norm)]
        relabel = len(matched) == 0
        show_rows = row_info[:len(results)] if relabel else matched
        show_ids = {id(r) for r in show_rows}
        if relabel:
            pairs = []
            for i, r in enumerate(show_rows):
                tin_el = node_tin.get(str(r["prim_id"])) if r["prim_id"] is not None else None
                pairs.append((tin_el, r["prim_text"], results[i]))
            for tin_el, orig, nxt in pairs:
                if tin_el is None:
                    continue
                steps = []
                prev = None
                for k in frames_span:
                    loc = b.local_at(k)
                    swap = _clamp((loc - S["resStart"]) / 0.02, 0.0, 1.0)
                    txt = nxt if swap > 0.5 else orig
                    if txt != prev:
                        steps.append({"t": float(k), "text": txt})
                        prev = txt
                tin_el.text_steps = steps or [{"t": float(a_span), "text": orig}]
        for r in row_info:
            if not r["member_ids"]:
                continue
            if id(r) in show_ids:
                idx = next(j for j, rr in enumerate(show_rows) if rr is r)
                t = S["resStart"] + idx * 0.07
                for mid in r["member_ids"]:
                    grp = node_group[mid]
                    grp.kf("opacity", t, 0.4, 0.0, 1.0, "kfOut", immediate=False)
                    grp.kf("y", t, 0.4, 12 * U, 0.0, "kfOut", immediate=False)
            else:
                for mid in r["member_ids"]:
                    grp = node_group[mid]
                    grp.to("opacity", S["resStart"], 0.3, 0.0, "power2.in")
                    grp.to("y", S["resStart"], 0.3, -10 * U, "power2.in")
        if show_rows:
            b.ev(S["resStart"] + 0.05, "tick", -12, 0)

    # ---- focus row click, highlight and label chip ----
    if has_focus and cursor is not None:
        pt = spec_pt(focus_box)
        move_cursor(pt, S["rowMoveStart"], 0.45, not do_type)
        click_at(S["clickRowT"], pt)
        if hl is not None:
            hl.kf("opacity", S["clickRowT"], 0.4, 0.0, 1.0, "power2.out")
        if caret_node is not None and do_type:
            caret_node.set("opacity", S["clickRowT"], 0.0)
        label_raw = p.get("label")
        if isinstance(label_raw, str) and label_raw:
            label = label_raw
            fb = _inter(focus_box, region)
            fx = (fb[0] - region[0]) * scale
            fw = fb[2] * scale
            fy = (fb[1] - region[1]) * scale
            fh_ = fb[3] * scale
            cfs, est_w, est_h = _chip_metrics(label, W, U)

            def to_screen(x, y, w, h):
                return {"x": W / 2.0 + cam_final["z"] * ((wrap_l + x) - W / 2.0) + cam_final["x"],
                        "y": H / 2.0 + cam_final["z"] * ((wrap_t + y) - H / 2.0) + cam_final["y"],
                        "w": w * cam_final["z"], "h": h * cam_final["z"]}

            text_rects = []
            for n in nodes:
                if not in_region(n) or n.get("type") not in ("text", "input", "button"):
                    continue
                r = _inter(n["box"], region)
                if not r:
                    continue
                bx, bw = r[0], r[2]
                is_clipped = (r[0] != n["box"][0] or r[1] != n["box"][1]
                              or r[2] != n["box"][2] or r[3] != n["box"][3])
                if n.get("type") == "text" and not is_clipped:
                    extra = r[2] * 0.35
                    al = _align_of(n)
                    if al == "right":
                        bx -= extra
                    elif al == "center":
                        bx -= extra / 2.0
                    bw += extra
                text_rects.append({"x": (bx - region[0]) * scale, "y": (r[1] - region[1]) * scale,
                                   "w": bw * scale, "h": r[3] * scale})
            pick, left_s, top_s = _pick_chip(fx, fy, fw, fh_, est_w, est_h, text_rects,
                                             to_screen, W, H, U)
            origin = pick["o"]

            # the chip is screen-fixed in the runtime (outside the zoomed wrap): build it in
            # pre-camera space through the inverse of the final camera similarity so b.cam's
            # camera push places it at the exact screen rect.
            cam_z, cam_x, cam_y = cam_final["z"], cam_final["x"], cam_final["y"]

            def pre_point(sx_, sy_):
                return (W / 2.0 + (sx_ - W / 2.0 - cam_x) / cam_z,
                        H / 2.0 + (sy_ - H / 2.0 - cam_y) / cam_z)

            def pre_len(v):
                return v / cam_z

            body_family = low.theme["font_body"]
            chip_w = 2.85 * cfs + L.adv(label, body_family, 600, cfs, 0.0)
            chip_h = 2.2 * cfs
            ox_p, oy_p = pre_point(left_s + origin[0] * chip_w, top_s + origin[1] * chip_h)
            chip_grp = L.Group(ox_p, oy_p, motion)
            chip_grp.kf("scale", S["labelT"], 0.45, 0.6, 1.0, "back.out(2)")
            chip_grp.kf("opacity", S["labelT"], 0.45, 0.0, 1.0, "back.out(2)")
            pcx_p, pcy_p = pre_point(left_s + chip_w / 2.0, top_s + chip_h / 2.0)
            plate = b.el(f"{b.sid}-uin-chip", "sprite", pcx_p, pcy_p, pre_len(chip_w), pre_len(chip_h),
                         anchor=(0.5, 0.5), group=chip_grp)
            plate.texture = L._plate_sprite(low, chip_w, chip_h, chip_h / 2.0, pal_fg)
            plate.shadow = [{"dx": 0.0, "dy": pre_len(10.0), "blur": pre_len(30.0), "spread": 0.0,
                             "color": "#000000", "inset": False, "opacity": 0.35}]
            dot_d = 0.55 * cfs
            dot_px, dot_py = pre_point(left_s + 0.9 * cfs + dot_d / 2.0, top_s + chip_h / 2.0)
            dot = b.el(f"{b.sid}-uin-chipdot", "sprite", dot_px, dot_py, pre_len(dot_d), pre_len(dot_d),
                       anchor=(0.5, 0.5), group=chip_grp)
            dot.texture = L._plate_sprite(low, dot_d, dot_d, dot_d / 2.0, pal_primary)
            txt_px, txt_py = pre_point(left_s + 0.9 * cfs + dot_d + 0.5 * cfs, top_s + chip_h / 2.0)
            pre_fs = cfs / cam_z
            tw_s = L.adv(label, body_family, 600, cfs, 0.0)
            chip_text = b.text_el(f"{b.sid}-uin-chipt", txt_px, txt_py, pre_len(tw_s), pre_len(1.2 * cfs),
                                  label, body_family, 600, pre_fs,
                                  pal["bg"] or low.theme["bg"], anchor=(0.0, 0.5), tracking=0.0, group=chip_grp)
            _patch_qc_size_only(chip_text, low, cfs)
            b.ev(S["labelT"], "pop", -7, 0.3)
        cursor.to("opacity", min(dur - 0.05, S["clickRowT"] + 0.45), 0.3, 0.0, "power1.out")
    elif cursor is not None and do_type:
        cursor.to("opacity", min(dur - 0.05, S["typeEnd"] + 0.4), 0.3, 0.0, "power1.out")

    for i, e in enumerate(b.elements):
        e.z = 1000 * (b.i + 1) + i + 1


# --------------------------------------------------------------------------------------------------
# placement helpers (mirror aes-comp eval.rs Homography, used to clip tilted sweeps)
# --------------------------------------------------------------------------------------------------
def _eval_el_state(e, ctx, k: int) -> dict:
    """The placement values the lowerer's _emit will bake for element ``e`` on frame ``k``."""
    low = ctx.low
    loc = ctx.local_at(k)
    sec_k, sec_x, sec_y, _ = low._sec_state(ctx.i, k / low.fps)
    cam_k = ctx.cam.ops["scale"].value(loc)
    cam_bx = ctx.cam.ops["x"].value(loc) + (low.W / 2.0) * (1 - cam_k)
    cam_by = ctx.cam.ops["y"].value(loc) + (low.H / 2.0) * (1 - cam_k)

    def ev(prop):
        m = e.overrides.get(prop)
        if m is not None and k in m:
            return m[k]
        return e.ops[prop].value(loc)

    ex = e.x + ev("x")
    ey = e.y + ev("y")
    sx = e.base_scale * ev("sx")
    sy = e.base_scale * ev("sy")
    if e.group is not None:
        grp = e.group

        def gv(prop, default):
            m = grp.frame_overrides.get(prop)
            if m is not None and k in m:
                return m[k]
            return grp.ops[prop].value(loc)

        gk = gv("scale", 1.0)
        gx = grp.ox * (1 - gk) + gv("x", 0.0)
        gy = grp.oy * (1 - gk) + gv("y", 0.0)
        kt = sec_k * cam_k * gk
        bx = sec_k * (cam_k * gx + cam_bx) + sec_x
        by = sec_k * (cam_k * gy + cam_by) + sec_y
        out = {"x": kt * ex + bx, "y": kt * ey + by, "sx": kt * sx, "sy": kt * sy,
               "rot": ev("rot"), "skx": ev("skx"),
               "rx": gv("rx", 0.0) + ev("rx"), "ry": gv("ry", 0.0) + ev("ry")}
    else:
        kt = sec_k * cam_k
        bx = sec_k * cam_bx + sec_x
        by = sec_k * cam_by + sec_y
        out = {"x": kt * ex + bx, "y": kt * ey + by, "sx": kt * sx, "sy": kt * sy,
               "rot": ev("rot"), "skx": ev("skx"), "rx": ev("rx"), "ry": ev("ry")}
    return out


def _homography_bbox(st: dict, w: float, h: float, anchor, frame_w: float, frame_h: float):
    """Smallbox of canonical rect corners under aes-comp's Place::Tilted homography, or None."""
    rx = math.radians(st["rx"])
    ry = math.radians(st["ry"])
    rot = math.radians(st["rot"])
    skx = math.tan(math.radians(st["skx"]))
    sx, sy = st["sx"], st["sy"]
    # flat = rotate(rot) * skew(skx, 0) * scale(sx, sy)
    # Kurbo Affine([a, b, c, d, e, f]): (x, y) -> (a*x + c*y + e, b*x + d*y + f)
    c, s = math.cos(rot), math.sin(rot)
    m00 = c * sx
    m01 = c * skx * sy - s * sy
    m10 = s * sx
    m11 = s * skx * sy + c * sy
    d = frame_w * (50.0 / 36.0)
    cx, cy = frame_w / 2.0, frame_h / 2.0
    ax0 = [math.cos(ry), math.sin(rx) * math.sin(ry), -math.cos(rx) * math.sin(ry)]
    ax1 = [0.0, math.cos(rx), math.sin(rx)]

    def axis(along, down):
        u = ax0[0] * along + ax1[0] * down
        v = ax0[1] * along + ax1[1] * down
        z = ax0[2] * along + ax1[2] * down
        return [u - cx * z / d, v - cy * z / d, -z / d]

    i = axis(m00, m10)
    j = axis(m01, m11)
    x0, y0 = -anchor[0] * w, -anchor[1] * h
    x1, y1 = (1 - anchor[0]) * w, (1 - anchor[1]) * h
    pts = []
    for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        wd = i[2] * px + j[2] * py + 1.0
        if not math.isfinite(wd) or wd <= 1e-9:
            return None
        px_s = (i[0] * px + j[0] * py + st["x"]) / wd
        py_s = (i[1] * px + j[1] * py + st["y"]) / wd
        if not (math.isfinite(px_s) and math.isfinite(py_s)):
            return None
        pts.append((px_s, py_s))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _element_clip_bbox(e, ctx, frames) -> list[float] | None:
    """Union stage bbox of element ``e`` over ``frames`` under its own placement homography."""
    x0 = y0 = math.inf
    x1 = y1 = -math.inf
    for k in frames:
        st = _eval_el_state(e, ctx, k)
        box = _homography_bbox(st, e.w, e.h, e.anchor, ctx.low.W, ctx.low.H)
        if box is None:
            continue
        x0, y0 = min(x0, box[0]), min(y0, box[1])
        x1, y1 = max(x1, box[2]), max(y1, box[3])
    if not (math.isfinite(x0) and math.isfinite(y0) and math.isfinite(x1) and math.isfinite(y1)):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return [x0 - 1.0, y0 - 1.0, (x1 - x0) + 2.0, (y1 - y0) + 2.0]


# --------------------------------------------------------------------------------------------------
# 2. device3d (shots_hero.js:94-137)
# --------------------------------------------------------------------------------------------------
def _tpl_device3d(b, p: dict):
    low = b.low
    W, H, U = low.W, low.H, low.U
    pal = b.pal()
    motion = low.theme["motion"]
    dur = b.dur or 3.0
    shot_raw = p.get("shot")
    shot = shot_raw if (isinstance(shot_raw, dict) and shot_raw.get("path")) else {"path": "", "w": 16, "h": 9}
    sw, sh = shot.get("w"), shot.get("h")
    aspect = (float(sw) / float(sh)) if (sw and sh) else 16.0 / 9.0
    fh, fb, hw = low.theme["font_heading"], low.theme["font_body"], low.theme["heading_weight"]
    pal_fg = pal["fg"] or low.theme["fg"]
    pal_primary = pal["primary"] or low.theme["primary"]

    bezel = 30 * U
    max_w = W * (0.9 if low.portrait else 0.78)
    max_h = H * (0.5 if p.get("title") else 0.66)
    lid_w = max_w
    lid_h = lid_w / aspect + bezel
    if lid_h > max_h:
        lid_h = max_h
        lid_w = max(280 * U, (lid_h - bezel) * aspect)
    base_depth = lid_w * 0.64
    base_proj = base_depth * 0.34

    title = p.get("title")
    title_lines = []
    title_fs = (60 if low.portrait else 72) * U
    if title:
        for src in str(title).split("\n"):
            title_lines.extend(L.wrap(src, 0.86 * W, lambda t: L.adv(t, fh, hw, title_fs, -0.025)) or [""])
    title_h = len(title_lines) * title_fs * 1.08 if title else 0.0
    gap = 28 * U
    total = title_h + (gap if title else 0.0) + lid_h
    stack_top = (H - total) / 2.0
    title_top = stack_top
    scene_top = stack_top + title_h + (gap if title else 0.0)
    scene_left = (W - lid_w) / 2.0

    # glow behind the laptop
    glow_w, glow_h = W * 0.76, H * 0.70
    glow = b.el(f"{b.sid}-glow", "sprite", W / 2.0, 0.52 * H, glow_w, glow_h, anchor=(0.5, 0.5))
    glow.texture = T2._ellipse_glow_sprite(low, pal_primary, glow_w, glow_h, 0.68, 70 * U)
    glow.base_opacity = 0.34

    # optional title (words mask reveal at 0.12, dur 0.7, exit on cut)
    if title:
        hl = [w for w in str(p.get("highlight") or "").split() if w]
        T2._masked_words(b, f"{b.sid}-title", title, title_fs, fh, hw, pal_fg, hl, 0.86 * W,
                         title_fs * 1.08, -0.025, 0.12, 0.7, stagger=0.055, rot=4.0,
                         exit_t=(b.dur - 0.36 if b.exit else None), cx=W / 2.0, top=title_top)

    move_dur = _clamp(dur * 0.42, 0.9, 1.5)
    tail = max(0.0, dur - move_dur - 0.1)

    # floor shadow (inside scene, not in the laptop's 3D group)
    sh_w, sh_h = lid_w * 0.94, 52 * U
    sh_cx = scene_left + lid_w / 2.0
    sh_cy = scene_top + lid_h + base_proj * 0.42 + sh_h / 2.0
    shadow = b.el(f"{b.sid}-shadow", "sprite", sh_cx, sh_cy, sh_w, sh_h, anchor=(0.5, 0.5))
    shadow.texture = _radial_stops_sprite(
        low, sh_w, sh_h, [(0.0, "rgba(0,0,0,.55)"), (0.45, "rgba(0,0,0,.28)"), (0.72, "rgba(0,0,0,0)")],
        14 * U, stem=f"{b.sid}-shadow")
    shadow.kf("opacity", 0.05, move_dur, 0.0, 0.85, "kfOut")
    shadow.kf("sx", 0.05, move_dur, 0.7, 1.0, "kfOut")
    shadow.kf("sy", 0.05, move_dur, 0.7, 1.0, "kfOut")

    # laptop group: transform-origin 50% 55% of the scene box
    ox = scene_left + 0.5 * lid_w
    oy = scene_top + 0.55 * lid_h
    grp = L.Group(ox, oy, motion)
    grp.kf("opacity", 0.05, move_dur, 0.0, 1.0, "kfOut")
    grp.kf("scale", 0.05, move_dur, 0.74, 1.0, "kfOut")
    grp.kf("y", 0.05, move_dur, 64 * U, 0.0, "kfOut")
    grp.kf("rx", 0.05, move_dur, 20.0, 11.0, "kfOut")
    grp.kf("ry", 0.05, move_dur, -35.0, -17.0, "kfOut")
    if tail > 0.3:
        grp.to("ry", 0.05 + move_dur, tail, -13.0, "sine.inOut")
        grp.to("rx", 0.05 + move_dur, tail, 9.0, "sine.inOut")

    lid_cx = scene_left + lid_w / 2.0
    lid_cy = scene_top + lid_h / 2.0
    lid_tex = _bake_lid_sprite(low, lid_w, lid_h, pal.get("bg") or low.theme["bg"], pal_primary,
                               f"{b.sid}-lid")
    lid = b.el(f"{b.sid}-lid", "sprite", lid_cx, lid_cy, lid_w, lid_h, anchor=(0.5, 0.5), group=grp)
    lid.texture = lid_tex
    lid.shadow = [{"dx": 0.0, "dy": round(36 * U, 2), "blur": round(90 * U, 2), "spread": 0.0,
                   "color": "#000000", "inset": False, "opacity": 0.45}]
    lid.set("rx", 0.0, -8.0)

    screen = None
    pad = 15 * U
    scr_w, scr_h = max(1.0, lid_w - 2 * pad), max(1.0, lid_h - 2 * pad)
    if shot.get("path"):
        tex = T2._cover_asset(low, shot.get("path"), scr_w, scr_h, f"{b.sid}-shot", round_all=10 * U)
        if tex:
            screen = b.el(f"{b.sid}-screen", "sprite", lid_cx, lid_cy, scr_w, scr_h,
                          anchor=(0.5, 0.5), group=grp)
            screen.texture = tex
            screen.set("rx", 0.0, -8.0)

    # specular sweep across the screen (blend screen, pan + skew, clipped to the projected screen)
    sweep_w = scr_w * 0.52
    sweep_h = scr_h * 1.5
    sweep_stops = [
        (0.0, "rgba(255,255,255,0)"),
        (0.34, "rgba(255,255,255,.13)"),
        (0.50, "rgba(255,255,255,.36)"),
        (0.66, "rgba(255,255,255,.13)"),
        (1.0, "rgba(255,255,255,0)"),
    ]
    sweep = b.el(f"{b.sid}-sweep", "sprite", lid_cx, scene_top + pad + scr_h / 2.0,
                 sweep_w, sweep_h, anchor=(0.5, 0.5), group=grp)
    sweep.texture = T2._gradient_plate_sprite(low, sweep_w, sweep_h, 0.0, sweep_stops, 100.0)
    sweep.blend = "screen"
    sweep.set("skx", 0.0, -12.0)
    sweep.set("rx", 0.0, -8.0)
    sweep.kf("x", 0.72, 1.05, -lid_w * 0.6 * 1.15, lid_w * 1.3, "power2.inOut")
    b.drift(0.018, dur=dur)
    # stage-space inset clip covering the projected screen over the whole shot (the IR clip is
    # stage-space; clip only the sweep so it cannot spill past the laptop bezel)
    a_sp, b_sp = b.span_frames()
    anchor_el = lid if screen is None else screen
    clip_box = _element_clip_bbox(anchor_el, b, list(range(a_sp, b_sp + 1)))
    if clip_box is not None:
        sweep.clip = {"kind": "inset", "rect": [round(clip_box[0], 2), round(clip_box[1], 2),
                                               round(clip_box[2], 2), round(clip_box[3], 2)]}

    # base plate (pre-baked metallic plate, foreshortened; shares the laptop tilt group)
    base_w = lid_w * 0.97
    base_tex = _bake_base_sprite(low, base_w, base_proj, pal.get("bg") or low.theme["bg"], pal_primary,
                                 f"{b.sid}-base")
    base = b.el(f"{b.sid}-base", "sprite", scene_left + lid_w * 0.015 + base_w / 2.0,
                scene_top + lid_h + base_proj / 2.0, base_w, base_proj, anchor=(0.5, 0.5), group=grp)
    base.texture = base_tex

    b.ev(0.08, "whoosh", -4, -0.2)
    b.ev(0.74, "shimmer", -13, 0.1)


# --------------------------------------------------------------------------------------------------
# 3. layers (shots_hero.js:140-190)
# --------------------------------------------------------------------------------------------------
def _tpl_layers(b, p: dict):
    low = b.low
    W, H, U = low.W, low.H, low.U
    pal = b.pal()
    motion = low.theme["motion"]
    dur = b.dur or 3.4
    shot_raw = p.get("shot")
    shot = shot_raw if (isinstance(shot_raw, dict) and shot_raw.get("path")) else {"path": "", "w": 16, "h": 9}
    sw, sh = shot.get("w"), shot.get("h")
    aspect = (float(sw) / float(sh)) if (sw and sh) else 16.0 / 9.0
    raw_crops = p.get("crops") if isinstance(p.get("crops"), list) else []
    crops = []
    for r in raw_crops[:5]:
        if isinstance(r, list) and len(r) == 4 and all(_is_num(v) for v in r):
            crops.append([_clamp(float(r[0]), 0.0, 0.95), _clamp(float(r[1]), 0.0, 0.95),
                          _clamp(float(r[2]), 0.03, 1.0), _clamp(float(r[3]), 0.03, 1.0)])

    pw = W * (0.82 if low.portrait else 0.66)
    ph = pw / aspect
    max_ph = H * 0.62
    if ph > max_ph:
        ph = max_ph
        pw = ph * aspect
    board_cx, board_cy = W / 2.0, H / 2.0
    radius = 20 * U

    board = b.el(f"{b.sid}-board", "sprite", board_cx, board_cy, pw, ph, anchor=(0.5, 0.5))
    if shot.get("path"):
        tex = _layers_board_asset(low, shot.get("path"), pw, ph, radius, 1.1, f"{b.sid}-board")
        board.texture = tex if tex else L._plate_sprite(low, pw, ph, radius,
                                                        pal["surface"] or low.theme["surface"])
    else:
        board.texture = L._plate_sprite(low, pw, ph, radius, pal["surface"] or low.theme["surface"])
    board.shadow = [
        {"dx": 0.0, "dy": 0.0, "blur": 0.0, "spread": 1.0,
         "color": T2._hex(pal["line"] or low.theme["line"]), "inset": False, "opacity": 1.0},
        {"dx": 0.0, "dy": round(46 * U, 2), "blur": round(110 * U, 2), "spread": 0.0,
         "color": "#000000", "inset": False, "opacity": 0.42},
    ]

    t_tilt = _clamp(dur * 0.16, 0.35, 0.65)
    tilt_dur = 0.85
    lift_dur = 0.55 if dur < 3 else 0.75
    lift_start0 = t_tilt + tilt_dur + 0.08
    settle_start = max(lift_start0 + len(crops) * 0.16 + lift_dur * 0.5, dur - 1.1)

    board.kf("opacity", 0.0, 0.5, 0.0, 1.0, "power2.out")
    board.kf("sx", 0.0, 0.5, 0.96, 1.0, "power2.out")
    board.kf("sy", 0.0, 0.5, 0.96, 1.0, "power2.out")
    board.to("sx", t_tilt, 0.85, 1.06, "kfInOut")
    board.to("sy", t_tilt, 0.85, 1.06, "kfInOut")
    board.to("rx", t_tilt, 0.85, 55.0, "kfInOut")
    board.to("rot", t_tilt, 0.85, -35.0, "kfInOut")
    board.to("rx", settle_start, 0.95, 0.0, "kfInOut")
    board.to("rot", settle_start, 0.95, 0.0, "kfInOut")
    board.to("sx", settle_start, 0.95, 1.0, "kfInOut")
    board.to("sy", settle_start, 0.95, 1.0, "kfInOut")

    b.ev(t_tilt + 0.06, "whoosh", -5, -0.15)

    # drift the stage before projecting crop tracks: _eval_el_state then reflects the exact
    # camera-folded board placement that aes will draw
    b.drift(0.012, dur=dur)
    a_sp, b_sp = b.span_frames()
    frames_span = list(range(a_sp, b_sp + 1))
    d_persp = W * (50.0 / 36.0)
    cx, cy = W / 2.0, H / 2.0
    n_layers = len(crops)
    for i, r in enumerate(crops):
        rx_n, ry_n, rw_n, rh_n = r
        cw, ch = rw_n * pw, rh_n * ph
        crop_tex = None
        if shot.get("path"):
            crop_tex = _layer_crop_asset(low, shot.get("path"), pw, ph, r, 14 * U, f"{b.sid}-crop{i}")
        if crop_tex is None:
            crop_tex = L._plate_sprite(low, cw, ch, 14 * U, "transparent",
                                       "rgba(255,255,255,.75)", 1.0)
        crop_el = b.el(f"{b.sid}-crop{i}", "sprite", 0.0, 0.0, cw, ch, anchor=(0.5, 0.5))
        crop_el.texture = crop_tex
        crop_el.shadow = [{"dx": 0.0, "dy": round(36 * U, 2), "blur": round(68 * U, 2), "spread": 0.0,
                           "color": "#000000", "inset": False, "opacity": 0.48}]

        t_in = lift_start0 + i * 0.16
        lift_px = (150 + i * 48) * U
        y_disp = -(26 + i * 9) * U
        settle_t = settle_start + (n_layers - 1 - i) * 0.07

        lift_ops = L.Ops(0.0)
        lift_ops.from_to(t_in, lift_dur, 0.0, lift_px, "back.out(1.35)")
        lift_ops.to(settle_t, 0.7, 0.0, "power2.inOut")
        y_ops = L.Ops(0.0)
        y_ops.from_to(t_in, lift_dur, 0.0, y_disp, "back.out(1.35)")
        y_ops.to(settle_t, 0.7, 0.0, "power2.inOut")
        sc_ops = L.Ops(1.0)
        sc_ops.from_to(t_in, lift_dur, 1.0, 1.04, "back.out(1.35)")
        sc_ops.to(settle_t, 0.7, 1.0, "power2.inOut")
        op_ops = L.Ops(0.0)
        op_ops.from_to(t_in, lift_dur, 0.0, 1.0, "back.out(1.35)")
        op_ops.to(settle_start + 0.5, 0.3, 0.0, "power1.out")

        local_cx = rx_n * pw + cw / 2.0 - pw / 2.0
        local_cy = ry_n * ph + ch / 2.0 - ph / 2.0
        for k in frames_span:
            loc = b.local_at(k)
            tau = k / low.fps
            ks, sec_x, sec_y, _ = low._sec_state(b.i, tau)
            cam_k = b.cam.ops["scale"].value(loc)
            bcx = b.cam.ops["x"].value(loc) + (W / 2.0) * (1 - cam_k)
            bcy = b.cam.ops["y"].value(loc) + (H / 2.0) * (1 - cam_k)
            kt = ks * cam_k
            bx_tot = ks * bcx + sec_x
            by_tot = ks * bcy + sec_y
            # board's baked placement on this frame (includes camera drift / section ops)
            st = _eval_el_state(board, b, k)
            sx_a, sy_a = st["sx"], st["sy"]
            x_a, y_a = st["x"], st["y"]
            ang = math.radians(st["rx"])
            rot_b = math.radians(st["rot"])
            lift = lift_ops.value(loc)
            dy = y_ops.value(loc)
            s_c = sc_ops.value(loc)
            px_l = local_cx
            py_l = local_cy + dy
            cr, sr = math.cos(rot_b), math.sin(rot_b)
            along = sx_a * cr * px_l - sy_a * sr * py_l
            down = sx_a * sr * px_l + sy_a * cr * py_l
            ca, sa = math.cos(ang), math.sin(ang)
            # board's tilted homography extended by the child's translateZ lift (ry = 0)
            u0 = along
            v0 = ca * down - sa * lift
            z0 = sa * down + ca * lift
            s_den = 1.0 - z0 / d_persp
            if abs(s_den) < 1e-6:
                s_den = 1e-6
            x_emit = (x_a + u0 - cx * z0 / d_persp) / s_den
            y_emit = (y_a + v0 - cy * z0 / d_persp) / s_den
            sx_d = s_c * sx_a / s_den
            sy_d = s_c * sy_a / s_den
            # inverse of _emit's camera/section folding, so aes lands on the exact tracks
            if abs(kt) > 1e-9:
                crop_el.override("x", k, (x_emit - bx_tot) / kt)
                crop_el.override("y", k, (y_emit - by_tot) / kt)
                crop_el.override("sx", k, sx_d / kt)
                crop_el.override("sy", k, sy_d / kt)
            else:
                crop_el.override("x", k, x_emit)
                crop_el.override("y", k, y_emit)
                crop_el.override("sx", k, sx_d)
                crop_el.override("sy", k, sy_d)
            crop_el.override("rx", k, st["rx"])
            crop_el.override("ry", k, st["ry"])
            crop_el.override("rot", k, st["rot"])
            crop_el.override("opacity", k, op_ops.value(loc))
        b.ev(t_in + 0.05, "pop", -9, (i / max(1, n_layers - 1) - 0.5) * 0.7)


# --------------------------------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------------------------------
TEMPLATES = {
    "ui_native": _tpl_ui_native,
    "device3d": _tpl_device3d,
    "layers": _tpl_layers,
}
