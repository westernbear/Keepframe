"""Glyph measures shared by text style analysis and font matching: alpha normalisation, stroke width,
cap height, and the connected-component / line grouping of glyph ink they both start from."""
from __future__ import annotations

import math

import cv2
import numpy as np

SOLID_A = 0.5  # alpha above this counts as solid glyph ink
_K3 = np.ones((3, 3), np.uint8)


def _a01(alpha) -> np.ndarray:
    a = np.asarray(alpha, np.float32)
    if a.ndim == 3:
        a = a[..., -1]
    return a / 255.0 if a.size and a.max() > 1.5 else a


def stroke_width(alpha) -> float:
    """Stroke (stem) width in px: 2 × the median distance-transform value on ridge pixels of α > 0.5, measured on a
    bilinear upsample (sub-pixel edges). The texture border counts as outside."""
    a = _a01(alpha)
    h, w = a.shape
    s = int(np.clip(math.ceil(360.0 / max(1, h)), 2, 8))
    while s > 1 and h * w * s * s > 6_000_000:
        s -= 1
    up = cv2.resize(a, (w * s, h * s), interpolation=cv2.INTER_LINEAR) if s > 1 else a
    m = np.pad(up > SOLID_A, 1)
    if not m.any():
        return 0.0
    dt = cv2.distanceTransform(m.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)[1:-1, 1:-1]
    ridge = (dt > 0) & (dt >= cv2.dilate(dt, _K3) - 1e-4)
    v = dt[ridge]
    return float(max(0.0, (2.0 * np.median(v) - 0.5) / s)) if v.size else 0.0


def _components(a: np.ndarray, thr: float):
    n, lab, stats, _ = cv2.connectedComponentsWithStats((a > thr).astype(np.uint8), connectivity=8)
    if n <= 1:
        return lab, np.zeros((0, 5), np.int64), np.zeros(0, np.int64)
    st = stats[1:]
    keep = st[:, cv2.CC_STAT_AREA] >= max(2, 0.01 * st[:, cv2.CC_STAT_AREA].max())
    return lab, st[keep], np.flatnonzero(keep) + 1


def _line_groups(st: np.ndarray, k: int) -> list[np.ndarray]:
    """Indices of components per text line: split the vertical centres at the k − 1 widest gaps."""
    if k <= 1 or len(st) < k:
        return [np.arange(len(st))]
    cy = st[:, cv2.CC_STAT_TOP] + st[:, cv2.CC_STAT_HEIGHT] / 2
    order = np.argsort(cy)
    gaps = np.diff(cy[order])
    cuts = np.sort(np.argsort(gaps)[-(k - 1):]) + 1
    return [order[s] for s in np.split(np.arange(len(order)), cuts)]


def cap_height(alpha, lines: int = 1) -> float:
    """Cap height in px: per line, the baseline is the median component bottom; the 90th percentile height above it of
    the components sitting on it (descenders, quotes and dots left out). Median over lines."""
    a = _a01(alpha)
    _, st, _ = _components(a, SOLID_A)
    if not len(st):
        return 0.0
    out = []
    for g in _line_groups(st, max(1, lines)):
        top, hh = st[g, cv2.CC_STAT_TOP].astype(np.float64), st[g, cv2.CC_STAT_HEIGHT].astype(np.float64)
        bottom = top + hh
        base = float(np.median(bottom))
        on = np.abs(bottom - base) <= max(1.5, 0.08 * hh.max())
        heights = base - top[on] if on.any() else hh
        out.append(float(np.percentile(heights, 90)))
    return float(np.median(out))


