"""Screenshot -> native UI spec (``keepframe.ui/1``), static renderer and fidelity check.

The product shot is the reference: OCR lines become text nodes, flat-colour regions and
rectangle contours become panels, and the small special cases (inputs, buttons, icons,
image crops) are classified from geometry and colour. Numbers come from the pixels; the
roles (title / body / list ...) are the only guesses and stay in a closed vocabulary.

Public API
----------
``recreate(png_path, out_json, assets_dir)``
    Analyse a capture, write ``ui.json`` (and crop files into ``assets_dir``), return the dict.
``render_static(ui, out_html, scale=1.0)``
    Write an absolutely-positioned HTML rebuild of the spec, return its path.
``fidelity(ui, png)``
    Render the spec with Playwright at the source size, compare it with the capture and
    write a ``source | render | diff`` sheet next to the JSON. Returns
    ``{"l1", "regions_bad", "sheet"}``.

Fail soft: analysis stages that cannot run are skipped with a logged message; no
exception escapes ``recreate`` / ``fidelity``.
"""
from __future__ import annotations

import html
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from ..ir.colour import delta_e, srgb8_to_lab
from ..log import describe, get

log = get("keepframe.launch")

SCHEMA = "keepframe.ui/1"
FONT_FAMILY = "Inter"

# Text metrics (px at source scale).
TEXT_SIZE_RATIO = 0.78      # OCR line height -> font size (fallback when the ink is unusable)
WEIGHT_REGULAR = 0.190     # stroke width / font size below this is regular
WEIGHT_SEMIBOLD = 0.260    # below this is semibold, above bold

# Panel segmentation.
PANEL_MIN_AREA = 0.0015     # share of the image
PANEL_MIN_W, PANEL_MIN_H = 10, 8
PANEL_RECT = 0.55          # contour area / bbox area
PANEL_DEDUPE_IOU = 0.80
PANEL_SAME_DE = 4.0
PANEL_MAX = 48

# Inputs / buttons / icons / images.
INPUT_ASPECT = 3.2
INPUT_MAX_H = 64
BUTTON_MAX_W, BUTTON_MAX_H = 260, 52
ICON_MAX = 44
IMAGE_MIN_AREA = 0.0012

PLACEHOLDER_WORDS = re.compile(
    r"(?i)\b(search|type|ask|filter|find|message|enter|command|quick ?link|prompt|query)")
CJK = re.compile(r"[\u3000-\u9fff\uac00-\ud7af]")

# --------------------------------------------------------------------------- I/O

def _read_rgb(path) -> np.ndarray:
    data = np.fromfile(str(path), dtype=np.uint8)
    bgr = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if bgr is None or bgr.size == 0:
        raise ValueError(f"cannot decode image: {path}")
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _write_png(path, rgb: np.ndarray) -> None:
    ok, buf = cv2.imencode(".png", cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2BGR))
    if not ok:
        raise ValueError(f"cannot encode png: {path}")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    buf.tofile(str(path))


# --------------------------------------------------------------------- colours

def _hex(rgb) -> str:
    r, g, b = (int(round(float(v))) for v in np.clip(np.asarray(rgb), 0, 255))
    return f"#{r:02x}{g:02x}{b:02x}"


def _rgb(color: str) -> tuple[int, int, int]:
    s = color.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _median_colour(pixels: np.ndarray) -> np.ndarray:
    return np.median(pixels.reshape(-1, pixels.shape[-1]), axis=0)


def _dominant_colour(pixels: np.ndarray, bins: int = 8) -> np.ndarray:
    px = pixels.reshape(-1, 3)
    q = (px // bins).astype(np.int32)
    codes = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    counts = np.bincount(codes, minlength=32768)
    mode = int(counts.argmax())
    return np.median(px[codes == mode], axis=0)


def _de(a, b) -> float:
    return float(delta_e(srgb8_to_lab(np.uint8(np.reshape(a, (1, 1, 3)))), srgb8_to_lab(np.uint8(np.reshape(b, (1, 1, 3)))))[0, 0])


def _luma(rgb) -> float:
    r, g, b = (float(v) for v in np.asarray(rgb)[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _saturation(rgb) -> float:
    r, g, b = (float(v) / 255.0 for v in np.asarray(rgb)[:3])
    hi, lo = max(r, g, b), min(r, g, b)
    return 0.0 if hi <= 0 else (hi - lo) / hi


# ----------------------------------------------------------------------- boxes

def _box(x0, y0, x1, y1) -> list[int]:
    return [int(round(x0)), int(round(y0)), int(max(0, x1 - x0)), int(max(0, y1 - y0))]


def _area(box) -> int:
    return int(box[2]) * int(box[3])


def _inter(a, b) -> int:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return max(0, min(ax + aw, bx + bw) - max(ax, bx)) * max(0, min(ay + ah, by + bh) - max(ay, by))


def _iou(a, b) -> float:
    inter = _inter(a, b)
    union = _area(a) + _area(b) - inter
    return inter / union if union > 0 else 0.0


def _contains(outer, inner, pad: int = 1) -> bool:
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return ix >= ox - pad and iy >= oy - pad and ix + iw <= ox + ow + pad and iy + ih <= oy + oh + pad


def _centre(box) -> tuple[float, float]:
    return box[0] + box[2] / 2, box[1] + box[3] / 2


def _union(boxes) -> list[int]:
    xs0 = min(b[0] for b in boxes)
    ys0 = min(b[1] for b in boxes)
    xs1 = max(b[0] + b[2] for b in boxes)
    ys1 = max(b[1] + b[3] for b in boxes)
    return _box(xs0, ys0, xs1, ys1)


def _under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


# ------------------------------------------------------------------------- OCR

def _join(a: str, b: str, gap: float, height: float) -> str:
    if not a:
        return b
    if not b:
        return a
    if CJK.search(a[-1]) or CJK.search(b[0]) or gap < 0.15 * height:
        return a + b
    return a + " " + b


def _merge_ocr(boxes) -> list[dict]:
    """Merge OCR boxes that sit on one line and touch into lines; keep columns apart."""
    items = sorted(({"text": t.strip(), "box": tuple(int(v) for v in b), "conf": float(c)}
                    for t, b, c in boxes if t.strip()), key=lambda d: (d["box"][1], d["box"][0]))
    lines: list[dict] = []
    for it in items:
        x0, y0, x1, y1 = it["box"]
        h = y1 - y0
        placed = False
        for line in lines:
            lx0, ly0, lx1, ly1 = line["box"]
            lh = ly1 - ly0
            overlap = max(0, min(y1, ly1) - max(y0, ly0))
            if overlap < 0.55 * min(h, lh) or not (0.5 <= h / max(lh, 1) <= 2.0):
                continue
            gap = x0 - lx1
            if -0.3 * h <= gap <= 0.6 * max(h, lh):
                line["text"] = _join(line["text"], it["text"], max(gap, 0), max(h, lh))
                line["box"] = (min(lx0, x0), min(ly0, y0), max(lx1, x1), max(ly1, y1))
                line["conf"] = (line["conf"] + it["conf"]) / 2
                placed = True
                break
        if not placed:
            lines.append(dict(it))
    return lines


def _keep_line(line: dict, shape) -> bool:
    x0, y0, x1, y1 = line["box"]
    w, h = x1 - x0, y1 - y0
    if w < 3 or h < 5 or line["conf"] < 0.35:
        return False
    if w * h > 0.5 * shape[0] * shape[1]:
        return False
    return bool(re.search(r"[0-9A-Za-z\u00c0-\uffff]", line["text"]))


def _ocr_lines(rgb: np.ndarray, ocr) -> list[dict]:
    result = ocr(rgb)
    return [ln for ln in _merge_ocr(result) if _keep_line(ln, rgb.shape[:2])]


# ------------------------------------------------------------------ text style

def _ring(crop: np.ndarray, pad: int) -> np.ndarray:
    h, w = crop.shape[:2]
    mask = np.ones((h, w), bool)
    mask[pad:h - pad, pad:w - pad] = False
    return crop[mask]


def _text_style(rgb: np.ndarray, box) -> dict:
    """Size, weight and colour of one OCR line, measured on its glyph mask."""
    H, W = rgb.shape[:2]
    x0, y0, x1, y1 = (max(0, box[0] - 2), max(0, box[1] - 2), min(W, box[2] + 2), min(H, box[3] + 2))
    crop = rgb[y0:y1, x0:x1]
    bg = _ring_colour(crop, 3) if min(crop.shape[:2]) > 7 else np.median(crop.reshape(-1, 3), 0)
    lab = srgb8_to_lab(crop)
    dist = np.linalg.norm(lab - srgb8_to_lab(np.uint8(bg).reshape(1, 1, 3))[0, 0], axis=2)
    dm = np.clip(dist * (255.0 / max(dist.max(), 1e-6)), 0, 255).astype(np.uint8)
    thr, _ = cv2.threshold(dm, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = dm > max(thr, 12)
    mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)).astype(bool)
    inside = np.zeros_like(mask)
    inside[max(0, box[1] - y0):max(0, box[3] - y0), max(0, box[0] - x0):max(0, box[2] - x0)] = True
    mask &= inside
    box_h = max(1, box[3] - box[1])
    size = float(np.clip(box_h * TEXT_SIZE_RATIO, 6.0, 160.0))
    out = {"size": size, "weight": 400, "color": _hex(np.clip(bg + (255 - bg) * 0.6, 0, 255)),
           "ink": (box[0], box[1], box[2], box[3]), "bg": _hex(bg)}
    if not mask.any():
        return out
    px = crop[mask].astype(np.float32)
    d = np.linalg.norm(px - bg.astype(np.float32), axis=1)
    core = px[d >= np.percentile(d, 55)]
    colour = np.median(core, axis=0)
    if len(px) >= 24:
        try:
            crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5)
            cv2.setRNGSeed(0)
            _, labels, centres = cv2.kmeans(px, 2, None, crit, 2, cv2.KMEANS_PP_CENTERS)
            dd = np.linalg.norm(centres - bg.astype(np.float32), axis=1)
            if abs(dd[0] - dd[1]) > 12 and min(np.bincount(labels.ravel())) >= 6:
                colour = centres[int(dd.argmax())]
        except cv2.error:
            pass
    dt = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
    ridge = (dt >= cv2.dilate(dt, np.ones((3, 3), np.float32)) - 1e-4) & (dt > 0.2)
    stroke = 2.0 * float(np.median(dt[ridge])) if ridge.any() else 0.0
    ratio = stroke / max(size, 1.0)
    weight = 400 if ratio < WEIGHT_REGULAR else (600 if ratio < WEIGHT_SEMIBOLD else 700)
    ys, xs = np.nonzero(mask)
    ink = (int(x0 + xs.min()), int(y0 + ys.min()), int(x0 + xs.max() + 1), int(y0 + ys.max() + 1))
    out.update(color=_hex(colour), weight=weight, ink=ink, stroke=stroke, ratio=ratio)
    return out


def _ring_colour(crop: np.ndarray, pad: int) -> np.ndarray:
    """Dominant colour of the ring around the inner box (the local background)."""
    ring = _ring(crop, pad)
    return _dominant_colour(ring) if len(ring) else _median_colour(crop)


def _size_from_ink(ink_h: float, text: str) -> float:
    """Font size from the ink height and the glyphs present (Inter-like em metrics)."""
    has_desc = any(ch in "gjpqy,;()[]{}|/" for ch in text)
    has_asc = any(ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZbdfhklt0123456789" for ch in text)
    top = 0.75 if has_asc else 0.545
    return float(np.clip(ink_h / max(top + (0.24 if has_desc else 0.0), 0.3), 6.0, 160.0))


# ---------------------------------------------------------------------- panels

def _quantize(rgb: np.ndarray, k: int) -> np.ndarray:
    h, w = rgb.shape[:2]
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    step = max(1, int(math.sqrt(h * w / 40000)))
    sample = lab[::step, ::step].reshape(-1, 3)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5)
    cv2.setRNGSeed(0)
    _, _, centres = cv2.kmeans(sample, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    # fold near-identical clusters together so a gradient does not split one panel
    keep: list[np.ndarray] = []
    for c in centres:
        if not any(np.linalg.norm(c - o) < 5.0 for o in keep):
            keep.append(c)
    centres = np.stack(keep).astype(np.float32)
    flat = lab.reshape(-1, 3)
    labels = np.empty(len(flat), np.int32)
    step = 1_000_000
    for i in range(0, len(flat), step):
        chunk = flat[i:i + step]
        d = ((chunk[:, None, :] - centres[None, :, :]) ** 2).sum(-1)
        labels[i:i + step] = d.argmin(1)
    return labels.reshape(h, w), centres


def _edge_colour(rgb: np.ndarray, box) -> tuple[np.ndarray | None, int]:
    """Colour of a 1-2 px border running along the panel's edges, and its width."""
    x, y, w, h = box
    H, W = rgb.shape[:2]
    if w < 8 or h < 8:
        return None, 0
    x1, y1 = min(W, x + w), min(H, y + h)
    inner = rgb[y + 3:y1 - 3, x + 3:x1 - 3]
    if inner.size == 0:
        return None, 0
    fill = _median_colour(inner)
    strips = []
    for i in range(1, 4):
        strips.append(rgb[y + i, x + w // 4:x1 - w // 4])
        strips.append(rgb[y1 - 1 - i, x + w // 4:x1 - w // 4])
        strips.append(rgb[y + h // 4:y1 - h // 4, x + i])
        strips.append(rgb[y + h // 4:y1 - h // 4, x1 - 1 - i])
    edge = np.concatenate(strips).reshape(-1, 3).astype(np.float32)
    med = np.median(edge, axis=0)
    if _de(med, fill) < 6:
        return None, 0
    width = 0
    for i in range(1, 4):
        row = rgb[y + i, x + w // 4:x1 - w // 4].astype(np.float32)
        if _de(np.median(row, axis=0), med) <= 6:
            width = i
        else:
            break
    return med, max(1, width)


def _radius(rgb: np.ndarray, box, fill) -> int:
    x, y, w, h = box
    H, W = rgb.shape[:2]
    x1, y1 = min(W, x + w), min(H, y + h)
    if x1 - x < 4 or y1 - y < 4:
        return 0
    pad = 3
    outside = rgb[max(0, y - pad):y, x:x1].reshape(-1, 3) if y >= pad else None
    if outside is None or len(outside) == 0:
        outside = rgb[y:y1, max(0, x - pad):x].reshape(-1, 3)
    if len(outside) == 0:
        return 0
    bg = np.median(outside, axis=0)
    k = int(min(24, (x1 - x) // 3, (y1 - y) // 3))
    if k < 3:
        return 0
    corners = [(x, y), (x1 - k, y), (x, y1 - k), (x1 - k, y1 - k)]
    counts = []
    for cx, cy in corners:
        block = rgb[cy:cy + k, cx:cx + k]
        lab = srgb8_to_lab(block)
        d_fill = np.linalg.norm(lab - srgb8_to_lab(np.uint8(fill).reshape(1, 1, 3))[0, 0], axis=2)
        d_bg = np.linalg.norm(lab - srgb8_to_lab(np.uint8(bg).reshape(1, 1, 3))[0, 0], axis=2)
        counts.append(int((d_bg < d_fill).sum()))
    n = float(np.median(counts))
    r = math.sqrt(n / (1 - math.pi / 4)) if n > 4 else 0.0
    r = int(np.clip(round(r), 0, min(w, h) // 2))
    return r if r >= 2 else 0


def _panel_candidates(rgb: np.ndarray) -> list[dict]:
    h, w = rgb.shape[:2]
    k = int(np.clip(round(h * w / 60000) + 5, 6, 12))
    labels, centres = _quantize(rgb, k)
    out: list[dict] = []
    for ki in range(len(centres)):
        mask = (labels == ki).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            x, y, cw, ch = cv2.boundingRect(c)
            if cw < PANEL_MIN_W or ch < PANEL_MIN_H or cw * ch < PANEL_MIN_AREA * h * w:
                continue
            if cv2.contourArea(c) / max(1, cw * ch) < PANEL_RECT:
                continue
            region = rgb[y:y + ch, x:x + cw]
            sub = mask[y:y + ch, x:x + cw] > 0
            fill = _median_colour(region[sub]) if sub.any() else _median_colour(region)
            out.append({"box": _box(x, y, x + cw, y + ch), "fill": fill, "level": ki})
    return out


def _dedupe_panels(cands: list[dict]) -> list[dict]:
    kept: list[dict] = []
    for c in sorted(cands, key=lambda d: -_area(d["box"])):
        drop = False
        for k in kept:
            iou = _iou(c["box"], k["box"])
            if iou > PANEL_DEDUPE_IOU:
                drop = True
                break
            if _contains(k["box"], c["box"]) and _de(c["fill"], k["fill"]) < PANEL_SAME_DE:
                drop = True
                break
        if not drop:
            kept.append(c)
    return kept[:PANEL_MAX]


def _merge_bands(kept: list[dict]) -> list[dict]:
    """A gradient splits one panel into adjacent bands: merge same-colour pieces that tile their union."""
    changed = True
    while changed:
        changed = False
        for i in range(len(kept)):
            for j in range(i + 1, len(kept)):
                a, b = kept[i], kept[j]
                if _de(a["fill"], b["fill"]) > 6 or _inter(a["box"], b["box"]) > 0:
                    continue
                ax, ay, aw, ah = a["box"]
                bx, by, bw, bh = b["box"]
                gap = max(bx - (ax + aw), ax - (bx + bw), by - (ay + ah), ay - (by + bh))
                if gap > 2:
                    continue
                union = _union([a["box"], b["box"]])
                if _area(union) <= 1.12 * (_area(a["box"]) + _area(b["box"])):
                    kept[i] = {"box": union, "fill": (a["fill"] + b["fill"]) / 2, "level": a["level"]}
                    kept.pop(j)
                    changed = True
                    break
            if changed:
                break
    return kept


def _build_panels(rgb: np.ndarray, bg: np.ndarray) -> list[dict]:
    H, W = rgb.shape[:2]
    cands = _panel_candidates(rgb)
    # the window itself: the background colour as one panel (first, so it wins ties)
    cands.insert(0, {"box": [0, 0, W, H], "fill": bg, "level": -1})
    kept = _merge_bands(_dedupe_panels(cands))
    panels: list[dict] = []
    for i, c in enumerate(kept):
        box = c["box"]
        x, y, w, h = box
        region = rgb[y:y + h, x:x + w]
        fill = bg if w * h >= 0.98 * W * H else (_median_colour(region) if region.size else c["fill"])
        border, _ = _edge_colour(rgb, box)
        panels.append({
            "id": f"p{i + 1}", "type": "panel", "box": box, "fill": _hex(fill),
            "_fill": fill, "border": _hex(border) if border is not None else None,
            "radius": _radius(rgb, box, fill), "shadow": False, "parent": None, "role": None,
        })
    for p in panels:
        best = None
        for q in panels:
            if q is p or not _contains(q["box"], p["box"], pad=1) or _area(q["box"]) <= _area(p["box"]):
                continue
            if best is None or _area(q["box"]) < _area(best["box"]):
                best = q
        p["parent"] = best["id"] if best else None
    return panels


# -------------------------------------------------------------- content nodes

def _crop_name(stem: str, kind: str, index: int) -> str:
    return f"{stem}_{kind}{index}.png"


def _save_crop(rgb: np.ndarray, box, assets: Path, base: Path, stem: str, kind: str, index: int) -> str:
    x, y, w, h = box
    H, W = rgb.shape[:2]
    crop = rgb[max(0, y):min(H, y + h), max(0, x):min(W, x + w)]
    name = _crop_name(stem, kind, index)
    _write_png(assets / name, crop)
    try:
        return (assets / name).relative_to(base).as_posix()
    except ValueError:
        return (assets / name).as_posix()


def _text_mask(shape, lines, pad: int = 2) -> np.ndarray:
    mask = np.zeros(shape[:2], bool)
    for ln in lines:
        x0, y0, x1, y1 = ln["box"]
        mask[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad] = True
    return mask


def _busy_mask(rgb: np.ndarray, exclude: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    mean = cv2.boxFilter(gray, -1, (15, 15))
    sq = cv2.boxFilter(gray * gray, -1, (15, 15))
    var = np.maximum(0, sq - mean * mean)
    busy = (var > 260) & ~exclude
    busy = cv2.morphologyEx(busy.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    return busy.astype(bool)


def _image_nodes(rgb: np.ndarray, text_mask: np.ndarray, lines: list[dict],
                 assets: Path, base: Path, stem: str) -> list[dict]:
    busy = _busy_mask(rgb, text_mask)
    n, _, stats, _ = cv2.connectedComponentsWithStats(busy.astype(np.uint8), 8)
    H, W = rgb.shape[:2]
    out: list[dict] = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if area < IMAGE_MIN_AREA * H * W or w < 14 or h < 14:
            continue
        region = rgb[y:y + h, x:x + w]
        colours = len(np.unique((region // 16).reshape(-1, 3), axis=0))
        if colours < 16:
            continue
        if busy[y:y + h, x:x + w].mean() < 0.55:      # rows of icons/text, not a photo
            continue
        inside = sum(1 for ln in lines if _contains((x, y, w, h), ln["box"], pad=0))
        if inside > 2:                                # a text block is text, not an image
            continue
        box = _box(x, y, x + w, y + h)
        radius = 999 if abs(w - h) <= max(2, 0.12 * max(w, h)) else 0
        out.append({"id": "", "type": "image", "box": box,
                    "crop": _save_crop(rgb, box, assets, base, stem, "m", len(out) + 1),
                    "radius": radius, "parent": None})
        if len(out) >= 12:
            break
    return out


def _residual_images(rgb: np.ndarray, panels: list[dict], text_mask: np.ndarray, bg: np.ndarray,
                     assets: Path, base: Path, stem: str, existing: list[dict]) -> list[dict]:
    """Anything the flat panels and text do not explain is kept as an image crop (photos, gradients)."""
    flat = np.empty_like(rgb)
    flat[:] = np.uint8(bg)
    for p in sorted(panels, key=lambda d: -_area(d["box"])):
        x, y, w, h = p["box"]
        flat[y:y + h, x:x + w] = np.uint8(_rgb(p["fill"]))
    err = np.abs(rgb.astype(np.int16) - flat.astype(np.int16)).mean(axis=2)
    mask = ((err > 28) & ~text_mask).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    H, W = rgb.shape[:2]
    out: list[dict] = []
    taken = [m["box"] for m in existing]
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if area < max(400, 0.002 * H * W) or w < 12 or h < 12:
            continue
        region = rgb[y:y + h, x:x + w]
        grey = cv2.cvtColor(region, cv2.COLOR_RGB2GRAY)
        colours = len(np.unique((region // 16).reshape(-1, 3), axis=0))
        if colours < 24 and float(grey.std()) < 12:
            continue
        cover = text_mask[y:y + h, x:x + w].mean()
        if cover > 0.35:
            continue
        box = _box(x, y, x + w, y + h)
        if any(_iou(box, b) > 0.5 for b in taken):
            continue
        taken.append(box)
        out.append({"id": "", "type": "image", "box": box,
                    "crop": _save_crop(rgb, box, assets, base, stem, "m", len(existing) + len(out) + 1),
                    "radius": 0, "parent": None})
        if len(existing) + len(out) >= 12:
            break
    return out


def _icon_nodes(rgb: np.ndarray, lines: list[dict], panels: list[dict],
                assets: Path, base: Path, stem: str, used: np.ndarray) -> list[dict]:
    """Small non-text blobs sitting next to a text line."""
    H, W = rgb.shape[:2]
    mask = np.zeros((H, W), bool)
    for p in panels:
        x, y, w, h = p["box"]
        region = rgb[y:y + h, x:x + w]
        d = np.linalg.norm(srgb8_to_lab(region) - srgb8_to_lab(np.uint8(p["_fill"]).reshape(1, 1, 3))[0, 0], axis=2)
        mask[y:y + h, x:x + w] |= d > 14
    mask &= ~_text_mask((H, W), lines, pad=3) & ~used
    mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    cands: list[dict] = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if w > ICON_MAX or h > ICON_MAX or w < 4 or h < 4 or area < 10:
            continue
        near = False
        for ln in lines:
            lx0, ly0, lx1, ly1 = ln["box"]
            overlap = max(0, min(y + h, ly1) - max(y, ly0))
            if overlap >= 0.4 * min(h, ly1 - ly0) and (abs(x - lx1) <= 24 or abs(lx0 - (x + w)) <= 24):
                near = True
                break
        if not near:
            continue
        cands.append({"box": _box(x - 1, y - 1, x + w + 1, y + h + 1), "area": area})
    out: list[dict] = []
    for c in sorted(cands, key=lambda d: -d["area"]):
        if any(_iou(c["box"], o["box"]) > 0.3 or _contains(o["box"], c["box"]) for o in out):
            continue
        box = c["box"]
        out.append({"id": "", "type": "icon", "box": box,
                    "crop": _save_crop(rgb, box, assets, base, stem, "c", len(out) + 1), "parent": None})
        if len(out) >= 40:
            break
    return out


# ------------------------------------------------------------------- grouping

def _assign_parent(node: dict, panels: list[dict]) -> None:
    cx, cy = _centre(node["box"])
    best = None
    for p in panels:
        if p is node or _area(p["box"]) <= _area(node["box"]):
            continue
        x, y, w, h = p["box"]
        if x <= cx <= x + w and y <= cy <= y + h:
            if best is None or _area(p["box"]) < _area(best["box"]):
                best = p
    node["parent"] = best["id"] if best else None


def _roles(panels: list[dict], texts: list[dict], W: int, H: int) -> None:
    per_panel = defaultdict(int)
    for t in texts:
        per_panel[t["parent"]] += 1
    for p in panels:
        x, y, w, h = p["box"]
        if w * h >= 0.5 * W * H:
            p["role"] = "window"
        elif h >= 0.55 * H and w <= 0.35 * W:
            p["role"] = "sidebar"
        elif h <= 76 and w >= 0.45 * W:
            p["role"] = "toolbar"
        elif per_panel[p["id"]] >= 4:
            p["role"] = "list"
        elif 24 <= h <= 120 and w >= 3 * h:
            p["role"] = "card"
        else:
            p["role"] = None


def _container(node: dict, by_id: dict) -> str:
    """Grouping key: the nearest ancestor panel that is a real container, not a tight row pill."""
    nh = max(1, node["box"][3])
    nw = max(1, node["box"][2])
    p = node.get("parent")
    while p and p in by_id:
        panel = by_id[p]
        if panel["box"][3] >= 2.5 * nh and panel["box"][2] >= 2 * nw:
            return p
        p = panel.get("parent")
    return node.get("parent") or "root"


def _groups(content: list[dict], panels: list[dict]) -> tuple[list[dict], str | None]:
    by_id = {p["id"]: p for p in panels}
    by_parent = defaultdict(list)
    for n in content:
        by_parent[_container(n, by_id)].append(n)
    groups: list[dict] = []
    rows_by_parent = defaultdict(list)
    for parent, items in by_parent.items():
        items = sorted(items, key=lambda d: (d["box"][1] + d["box"][3] / 2, d["box"][0]))
        rows: list[list[dict]] = []
        for it in items:
            cy = it["box"][1] + it["box"][3] / 2
            hh = max(1, it["box"][3])
            if rows:
                r = rows[-1]
                rcy = np.mean([m["box"][1] + m["box"][3] / 2 for m in r])
                rh = max(m["box"][3] for m in r)
                if abs(cy - rcy) <= 0.3 * max(hh, rh):
                    r.append(it)
                    continue
            rows.append([it])
        for r in rows:
            if len(r) < 2:
                continue
            r = sorted(r, key=lambda d: d["box"][0])
            gid = f"r{len(groups) + 1}"
            groups.append({"id": gid, "type": "row", "members": [m["id"] for m in r], "box": _union([m["box"] for m in r])})
            rows_by_parent[parent].append(groups[-1])
    for parent, rows in rows_by_parent.items():
        rows = sorted(rows, key=lambda g: g["box"][1])
        run: list[dict] = []
        for r in rows:
            if not run:
                run = [r]
                continue
            gaps = [b["box"][1] - (a["box"][1] + a["box"][3]) for a, b in zip(run, run[1:])] if len(run) > 1 else []
            gap = r["box"][1] - (run[-1]["box"][1] + run[-1]["box"][3])
            pitch = np.median(gaps + [gap]) if gaps else gap
            if pitch > 0 and 0.6 * pitch <= gap <= 1.5 * pitch:
                run.append(r)
            else:
                if len(run) >= 3:
                    groups.append(_list_group(run, groups))
                run = [r]
        if len(run) >= 3:
            groups.append(_list_group(run, groups))
    lists = [g for g in groups if g["type"] == "list"]
    focus = None
    if lists:
        biggest = max(lists, key=lambda g: (len(g["members"]), _area(g["box"])))
        focus = biggest["members"][len(biggest["members"]) // 2]
    return groups, focus


def _list_group(rows: list[dict], groups: list[dict]) -> dict:
    return {"id": f"l{sum(1 for g in groups if g['type'] == 'list') + 1}", "type": "list",
            "members": [r["id"] for r in rows], "box": _union([r["box"] for r in rows])}


# ---------------------------------------------------------------- spec build

def _classify(panels: list[dict], texts: list[dict], bg_fill: np.ndarray) -> None:
    """Turn input-like panels and small filled panels with centred text into nodes."""
    texts_by_panel = defaultdict(list)
    for t in texts:
        texts_by_panel[t["parent"]].append(t)
    drop_text: set[str] = set()
    for p in panels:
        x, y, w, h = p["box"]
        ts = texts_by_panel.get(p["id"], [])
        if not ts or p["role"] == "window":
            continue
        inside = [t for t in ts if _contains(p["box"], t["box"], pad=2)]
        if not inside:
            continue
        # input: wide and short, with placeholder-like copy or a leading glyph
        if w >= INPUT_ASPECT * h and 16 <= h <= INPUT_MAX_H:
            line = min(inside, key=lambda t: t["box"][0])
            wordy = bool(PLACEHOLDER_WORDS.search(line["text"]))
            dim = _luma(line["_color"]) < 0.75 * max(_luma(t["_color"]) for t in texts) if len(texts) > 1 else True
            leftish = line["box"][0] - x <= 0.3 * w
            if wordy or (dim and leftish and len(inside) == 1):
                p["type"] = "input"
                p["text"] = ""
                p["placeholder"] = line["text"]
                drop_text.update(t["id"] for t in inside)
                continue
        # button: small filled panel with centred short copy
        fill = p["_fill"]
        filled = _saturation(fill) >= 0.3 or _de(fill, bg_fill) >= 10
        if w <= BUTTON_MAX_W and 12 <= h <= BUTTON_MAX_H and filled:
            best = None
            for t in inside:
                tx, ty, tw, th = t["box"]
                cx, cy = tx + tw / 2, ty + th / 2
                if abs(cx - (x + w / 2)) <= 0.22 * w and abs(cy - (y + h / 2)) <= 0.3 * h and len(t["text"]) <= 40:
                    best = t
                    break
            if best is not None and len(inside) == 1:
                p["type"] = "button"
                p["text"] = best["text"]
                p["color"] = _hex(best["_color"])
                drop_text.add(best["id"])
    for t in texts:
        if t["id"] in drop_text:
            t["_drop"] = True


def _promote_inputs(panels: list[dict], texts: list[dict], H: int) -> None:
    """A placeholder-like line near the top that no panel captured still marks a search field."""
    inputs = [p for p in panels if p["type"] == "input"]
    for t in texts:
        if t.get("_drop") or not PLACEHOLDER_WORDS.search(t["text"]):
            continue
        x, y, w, h = t["box"]
        if y > 0.30 * H or not 8 <= h <= 40:
            continue
        if any(_contains(p["box"], t["box"], pad=4) for p in inputs):
            continue
        pad_x, pad_y = max(6, h // 2), max(3, h // 4)
        box = _box(x - pad_x, y - pad_y, x + w + pad_x, y + h + pad_y)
        p = {"id": f"p{len(panels) + 1}", "type": "input", "box": box, "text": "",
             "placeholder": t["text"], "fill": t["_bg"], "radius": min(8, h // 2),
             "parent": t["parent"], "role": None, "_fill": np.array(_rgb(t["_bg"]), np.float32)}
        panels.append(p)
        inputs.append(p)
        t["_drop"] = True


def _spec(rgb: np.ndarray, lines: list[dict], png: Path, base: Path, assets: Path) -> dict:
    H, W = rgb.shape[:2]
    stem = png.stem
    bg = _dominant_colour(rgb)
    panels = _build_panels(rgb, bg)
    text_mask = _text_mask((H, W), lines, pad=2)
    images = _image_nodes(rgb, text_mask, lines, assets, base, stem)
    images += _residual_images(rgb, panels, text_mask, bg, assets, base, stem, images)
    used = np.zeros((H, W), bool)
    for m in images:
        x, y, w, h = m["box"]
        used[y:y + h, x:x + w] = True
    icons = _icon_nodes(rgb, lines, panels, assets, base, stem, used)
    for j, m in enumerate(images):
        m["id"] = f"m{j + 1}"
    for j, c in enumerate(icons):
        c["id"] = f"c{j + 1}"

    texts: list[dict] = []
    for i, ln in enumerate(lines):
        st = _text_style(rgb, ln["box"])
        ix0, iy0, ix1, iy1 = st["ink"]
        size = _size_from_ink(iy1 - iy0, ln["text"])
        texts.append({"id": f"t{i + 1}", "type": "text", "box": _box(ix0, iy0, ix1, iy1),
                      "text": ln["text"], "size": round(size, 1), "weight": st["weight"],
                      "color": st["color"], "align": "left", "parent": None,
                      "_color": np.array(_rgb(st["color"]), np.float32), "_ratio": st.get("ratio", 0.0),
                      "_bg": st["bg"]})

    for n in [*panels, *images, *icons, *texts]:
        _assign_parent(n, panels)
    _roles(panels, texts, W, H)
    _classify(panels, texts, bg)
    _promote_inputs(panels, texts, H)

    content = [n for n in [*images, *icons, *texts] if not n.get("_drop")]
    panels = [p for p in panels if not p.get("_drop")]
    texts = [t for t in texts if not t.get("_drop")]
    groups, focus = _groups(content, panels)

    order = {"panel": 0, "image": 1, "icon": 2, "input": 3, "button": 4, "text": 5}
    nodes = [*panels, *images, *icons, *texts]
    nodes.sort(key=lambda n: (order.get(n["type"], 9), -_area(n["box"]) if n["type"] == "panel" else n["box"][1]))
    src_path = png.resolve().relative_to(base.resolve()).as_posix() if _under(png.resolve(), base.resolve()) else png.as_posix()
    return {
        "schema": SCHEMA,
        "src": {"path": src_path, "w": W, "h": H, "source": "image"},
        "bg": _hex(bg),
        "font": {"family": FONT_FAMILY, "scale": 1.0},
        "nodes": [_clean(n) for n in nodes],
        "groups": groups,
        "focus": focus,
    }


def _clean(node: dict) -> dict:
    """Drop private keys, roles on non-panels and empty optional fields."""
    out = {k: v for k, v in node.items() if not k.startswith("_")}
    if out.get("type") != "panel":
        out.pop("role", None)
        out.pop("shadow", None)
    for k in ("border", "role", "radius", "shadow", "color", "placeholder", "text", "align", "crop", "parent"):
        if k not in out:
            continue
        v = out[k]
        if v is None or (isinstance(v, (str, int, float, bool)) and v in (0, False, "")):
            if k == "text" and out.get("type") == "text":
                continue
            out.pop(k)
    return out


def recreate(png_path, out_json, assets_dir, *, ocr=None) -> dict:
    """Screenshot PNG -> ``keepframe.ui/1`` dict, written to ``out_json`` with crops in ``assets_dir``."""
    png = Path(png_path)
    out = Path(out_json)
    assets = Path(assets_dir)
    base = out.parent
    assets.mkdir(parents=True, exist_ok=True)
    try:
        rgb = _read_rgb(png)
    except Exception as e:
        log.warning("ui recreate: unreadable capture %s: %s", png, describe(e))
        ui = {"schema": SCHEMA, "src": {"path": png.as_posix(), "w": 0, "h": 0, "source": "image"},
              "bg": "#000000", "font": {"family": FONT_FAMILY, "scale": 1.0}, "nodes": [], "groups": [],
              "focus": None, "_messages": [{"code": "capture_unreadable", "text": str(e)[:200]}]}
        _write_ui(ui, out)
        return ui
    if ocr is None:
        from ..analyze.text import RapidOcr
        ocr = RapidOcr()
    lines = _ocr_lines(rgb, ocr)
    ui = _spec(rgb, lines, png, base, assets)
    ui["_json"] = str(out.resolve())
    ui["_base"] = str(base.resolve())
    _write_ui(ui, out)
    return ui


def _write_ui(ui: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {k: v for k, v in ui.items() if not k.startswith("_")}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------- render

def _node_html(n: dict, scale: float, base: Path) -> str:
    x, y, w, h = (v * scale for v in n["box"])
    style = [f"left:{x:.2f}px", f"top:{y:.2f}px", f"width:{w:.2f}px", f"height:{h:.2f}px"]
    kind = n["type"]
    if kind == "panel":
        style.append(f"background:{n.get('fill') or 'transparent'}")   # DOM specs may omit fill (border-only panels)
        if n.get("border"):
            style.append(f"border:1px solid {n['border']}")
        if n.get("radius"):
            style.append(f"border-radius:{n['radius'] * scale:.2f}px")
        if n.get("shadow"):
            style.append("box-shadow:0 6px 18px #00000033")
        inner = ""
    elif kind == "text":
        style += [f"font-size:{n.get('size', 14) * scale:.2f}px", f"font-weight:{n.get('weight', 400)}",
                  f"color:{n.get('color', '#000000')}", "justify-content:" + {"left": "flex-start", "center": "center",
                                                              "right": "flex-end"}.get(n.get("align", "left"), "flex-start")]
        inner = html.escape(n.get("text", ""))
    elif kind == "input":
        style.append(f"background:{n.get('fill') or '#ffffff'}")
        if n.get("radius"):
            style.append(f"border-radius:{n['radius'] * scale:.2f}px")
        col = _blend(_rgb(n.get("fill") or "#ffffff"), (255, 255, 255), 0.55)
        style += ["display:flex", "align-items:center", f"padding:0 {max(6, n['box'][3] * 0.3) * scale:.2f}px",
                  "box-sizing:border-box", f"color:{_hex(col)}", f"font-size:{max(8, n['box'][3] * 0.38) * scale:.2f}px"]
        inner = html.escape(n.get("placeholder") or n.get("text", ""))
    elif kind == "button":
        style += [f"background:{n.get('fill') or 'transparent'}", f"color:{n.get('color', '#ffffff')}",
                  "display:flex", "align-items:center", "justify-content:center",
                  f"font-size:{max(8, n['box'][3] * 0.4) * scale:.2f}px", "font-weight:500"]
        if n.get("radius"):
            style.append(f"border-radius:{n['radius'] * scale:.2f}px")
        inner = html.escape(n.get("text", ""))
    elif kind in ("image", "icon"):
        src = _crop_path(n.get("crop", ""), base)
        style.append("object-fit:fill")
        if n.get("radius"):
            style.append(f"border-radius:{n['radius'] * scale:.2f}px")
        inner = f'<img src="{html.escape(src)}" style="width:100%;height:100%;display:block" alt="">'
        return f'<div class="n" style="{";".join(style)}">{inner}</div>'
    else:
        inner = ""
    return f'<div class="n {kind}" style="{";".join(style)}">{inner}</div>'


def _blend(a, b, t: float) -> tuple[int, int, int]:
    return tuple(int(round((1 - t) * float(x) + t * float(y))) for x, y in zip(a, b))


def _crop_path(crop: str, base: Path) -> str:
    if str(crop).startswith("file:"):   # already resolved by the caller (story/pipeline)
        return str(crop)
    p = Path(crop)
    if not p.is_absolute():
        p = base / p
    return p.resolve().as_uri()


def _font_uri() -> str:
    font = Path(__file__).resolve().parents[1] / "fonts" / "files" / "Inter.woff2"
    return font.resolve().as_uri()


def render_static(ui: dict, out_html, scale: float = 1.0) -> Path:
    """Write an absolutely positioned HTML rebuild of ``ui``; return the HTML path."""
    out = Path(out_html)
    base = Path(ui.get("_base") or out.parent).resolve()
    W = float(ui["src"]["w"]) * scale
    H = float(ui["src"]["h"]) * scale
    font = _font_uri()
    body = "\n".join(_node_html(n, scale, base) for n in ui.get("nodes", []))
    doc = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{html.escape(Path(ui['src']['path']).name)}</title>
<style>
@font-face {{ font-family: 'Inter'; src: url("{font}") format('woff2'); font-weight: 100 900; }}
html, body {{ margin: 0; padding: 0; background: {ui['bg']}; }}
#root {{ position: relative; width: {W:.2f}px; height: {H:.2f}px; overflow: hidden;
        background: {ui['bg']}; font-family: 'Inter', sans-serif; color: #fff;
        -webkit-font-smoothing: antialiased; }}
.n {{ position: absolute; }}
.text {{ display: flex; align-items: center; white-space: nowrap; line-height: 1; }}
</style></head>
<body><div id="root">
{body}
</div></body></html>
"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    return out


# ------------------------------------------------------------------- fidelity

def _render_png(html_path: Path, png_out: Path, w: int, h: int) -> None:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": max(1, w), "height": max(1, h)}, device_scale_factor=1)
            page.goto(html_path.resolve().as_uri())
            page.evaluate("document.fonts.ready.then(() => true)")
            page.wait_for_timeout(150)
            page.screenshot(path=str(png_out), full_page=False)
        finally:
            browser.close()


def _sheet(src: np.ndarray, ren: np.ndarray, diff: np.ndarray, path: Path) -> None:
    height = max(src.shape[0], ren.shape[0])
    label = 28
    tiles = []
    for tile, title in ((src, "source"), (ren, "render"), (diff, "diff")):
        canvas = np.full((height, tile.shape[1], 3), 20, np.uint8)
        canvas[:tile.shape[0], :tile.shape[1]] = tile
        cv2.putText(canvas, title, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(canvas)
    strip = np.full((label, sum(t.shape[1] for t in tiles), 3), 20, np.uint8)
    out = np.concatenate([strip, np.concatenate(tiles, axis=1)], axis=0)
    _write_png(path, out)


def fidelity(ui: dict, png) -> dict:
    """Render ``ui`` at source size, compare with ``png``; write a residual sheet next to the JSON."""
    png = Path(png)
    out = {"l1": None, "regions_bad": None, "sheet": None}
    try:
        src = _read_rgb(png)
        H, W = src.shape[:2]
        jpath = ui.get("_json")
        sheet_dir = Path(jpath).parent if jpath else png.parent
        stem = Path(jpath).stem if jpath else png.stem
        html_path = sheet_dir / f"{stem}.html"
        render_static(ui, html_path)
        tmp = sheet_dir / f".{stem}_render.png"
        _render_png(html_path, tmp, W, H)
        ren = _read_rgb(tmp)
        tmp.unlink(missing_ok=True)
        if ren.shape[:2] != (H, W):
            ren = cv2.resize(ren, (W, H), interpolation=cv2.INTER_AREA)
        a = src.astype(np.int16)
        b = ren.astype(np.int16)
        d = np.abs(a - b).mean(axis=2)
        out["l1"] = round(float(d.mean() / 255.0), 4)
        cells = 8
        bad = 0
        for gy in range(cells):
            for gx in range(cells):
                cell = d[gy * H // cells:(gy + 1) * H // cells, gx * W // cells:(gx + 1) * W // cells]
                if cell.mean() / 255.0 > max(0.08, 2 * out["l1"]):
                    bad += 1
        out["regions_bad"] = bad
        heat = np.clip(d * 3, 0, 255).astype(np.uint8)
        heat = cv2.applyColorMap(heat, cv2.COLORMAP_INFERNO)
        heat = cv2.cvtColor(heat, cv2.COLOR_BGR2RGB)
        sheet = sheet_dir / f"{stem}_fidelity.png"
        _sheet(src, ren, heat, sheet)
        out["sheet"] = str(sheet)
        ui["fidelity"] = {"l1": out["l1"], "regions_bad": out["regions_bad"]}
        if jpath:
            on_disk = json.loads(Path(jpath).read_text(encoding="utf-8"))
            on_disk["fidelity"] = ui["fidelity"]
            Path(jpath).write_text(json.dumps(on_disk, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # fail soft: a missing browser never fails the pipeline
        log.warning("ui fidelity failed: %s", describe(e, trace=True))
        out["message"] = {"code": "fidelity_failed", "text": str(e)[:200]}
    return out


# ------------------------------------------------------------------------ CLI

def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="screenshot -> keepframe.ui/1 (+ static render)")
    ap.add_argument("png")
    ap.add_argument("out_json")
    ap.add_argument("assets_dir")
    ap.add_argument("--render", action="store_true", help="also write the static HTML and measure fidelity")
    a = ap.parse_args(argv)
    ui = recreate(a.png, a.out_json, a.assets_dir)
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in ui.items() if not k.startswith("_")}, ensure_ascii=False))
    if a.render:
        print(json.dumps(fidelity(ui, a.png), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
