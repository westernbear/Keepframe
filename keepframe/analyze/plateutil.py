"""Plate utilities shared by plate estimation and mover detection: sampling, masked medians,
enclosed-region filling and hole recovery, plus the constants both sides threshold by."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from ..ir.colour import delta_e, srgb_to_lab

SAMPLES = 48
OCR_PAD = 2
BAND = 64
SENTINEL = 256            # sorts after every 8-bit value, so covered samples collect at the end
POLY_MAX_RMS = 2.0        # ring RMS ΔE76 for the degree-2 fit
MIN_RING = 30
INPAINT_PAD = 32
INPAINT_RADIUS = 5
MIN_SEEN = 3              # uncovered samples a pixel needs to count in the temporal statistics
MASK_DE = 8.0             # ΔE76 vs the plate behind it that puts a pixel in a mover's mask


def _workers() -> int:
    return max(1, min(4, os.cpu_count() or 1))

def sample_frames(n: int, s: int = SAMPLES) -> list[int]:
    if n <= s:
        return list(range(n))
    return np.rint(np.linspace(0, n - 1, s)).astype(int).tolist()

def _kernel(px: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * px + 1, 2 * px + 1))

def _fill_enclosed(m: np.ndarray, max_area: float) -> None:
    """Mark free components (4-connected) that do not reach the frame edge and are at most max_area as covered."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats((m == 0).astype(np.uint8), connectivity=4)
    if n <= 2:
        return
    fill = stats[:, cv2.CC_STAT_AREA] <= max_area
    fill[0] = False
    fill[np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])] = False
    if fill.any():
        m[fill[lab]] = 1

def _median_sorted(v: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Median of the first c entries along axis 0 of sorted v, rounded half up (c == 0 → SENTINEL)."""
    lo = (np.maximum(c, 1) - 1) // 2
    hi = c // 2
    a = np.take_along_axis(v, lo[None, ..., None], 0)[0]
    b = np.take_along_axis(v, hi[None, ..., None], 0)[0]
    return (a + b + 1) >> 1

def masked_median(frames, sample, occ, band=BAND) -> tuple[np.ndarray, np.ndarray]:
    idx = np.asarray(sample)
    S, H, W = len(idx), frames.shape[1], frames.shape[2]
    plate = np.empty((H, W, 3), np.uint8)
    counts = np.empty((H, W), np.uint16)

    def run(y0):
        y1 = min(H, y0 + band)
        v = frames[idx, y0:y1].astype(np.uint16)
        o = occ[:, y0:y1]
        v[o] = SENTINEL
        v.sort(axis=0, kind="stable")   # radix sort for 16-bit
        c = S - o.sum(0, dtype=np.int32)
        m = _median_sorted(v, c)
        m[c == 0] = 0
        plate[y0:y1] = m
        counts[y0:y1] = c

    with ThreadPoolExecutor(_workers()) as ex:
        list(ex.map(run, range(0, H, band)))
    return plate, counts

def _poly_fit(crop: np.ndarray, ring: np.ndarray, hole: np.ndarray) -> tuple[np.ndarray, float]:
    """Degree-2 least squares per channel on the ring; returns the hole's prediction and the ring RMS ΔE."""
    h, w = ring.shape
    s = max(h, w) / 2

    def design(ys, xs):
        u, v = (xs - w / 2) / s, (ys - h / 2) / s
        return np.stack([np.ones_like(u), u, v, u * u, u * v, v * v], 1)

    ys, xs = np.nonzero(ring)
    step = max(1, len(ys) // 20000)
    ys, xs = ys[::step], xs[::step]
    vals = crop[ys, xs].astype(np.float64)
    a = design(ys, xs)
    coef = np.linalg.lstsq(a, vals, rcond=None)[0]
    de = delta_e(srgb_to_lab(np.clip(a @ coef, 0, 255)), srgb_to_lab(vals))
    hy, hx = np.nonzero(hole)
    return np.clip(np.rint(design(hy, hx) @ coef), 0, 255).astype(np.uint8), float(np.sqrt(np.mean(de ** 2)))

def _fill_rows(plate, holes, comp, y, poly_max_rms) -> np.ndarray:
    """The rows of a hole (`comp`: its mask over full-width rows from `y`) whose visible ground agrees along the whole
    row (≥ MIN_RING pixels, RMS ΔE to their median ≤ poly_max_rms) take that median: a ground that changes only down
    the frame, seen beside the hole. Returns the mask of the filled pixels.
    shortcut: rows only; a ground that changes across a row (a horizontal gradient, a glow beside the hole) keeps
    Telea; try columns too when such a hole is seen."""
    done = np.zeros_like(comp)
    for i in np.flatnonzero(comp.any(1)):
        vals = plate[y + i][~holes[y + i]].astype(np.float64)
        if len(vals) < MIN_RING:
            continue
        vals = vals[::max(1, len(vals) // 2000)]
        med = np.median(vals, 0)
        if np.sqrt(np.mean(delta_e(srgb_to_lab(vals), srgb_to_lab(med)) ** 2)) <= poly_max_rms:
            plate[y + i][comp[i]] = np.rint(med).astype(np.uint8)
            done[i] = comp[i]
    return done

def fill_holes(plate, holes, uncovered, *, poly_max_rms=POLY_MAX_RMS) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Recovered pixels take their `uncovered` value; each hole takes a degree-2 fit of its ring
    dilate(r)∖dilate(2), r = clip(0.25·√area, 8, 48), when the ring RMS ΔE ≤ poly_max_rms, else its rows whose ground
    agrees along the row take that ground (_fill_rows) and the rest Telea inpainting on its bbox ± 32. Returns the
    plate, the synthetic mask and one record per hole."""
    plate = plate.copy()
    got = uncovered[..., 0] < SENTINEL
    plate[got] = uncovered[got]
    synthetic = np.zeros(holes.shape, bool)
    info: list[dict] = []
    if not holes.any():
        return plate, synthetic, info
    if holes.all():
        raise ValueError("no frame shows any background pixel")
    H, W = holes.shape
    n, lab, stats, _ = cv2.connectedComponentsWithStats(holes.astype(np.uint8), connectivity=8)
    for k in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[k])
        r = int(np.clip(0.25 * np.sqrt(area), 8, 48))
        X0, Y0, X1, Y1 = max(0, x - r - 1), max(0, y - r - 1), min(W, x + w + r + 1), min(H, y + h + r + 1)
        comp = lab[Y0:Y1, X0:X1] == k
        d = cv2.distanceTransform((~comp).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        ring = (d > 2) & (d <= r) & ~holes[Y0:Y1, X0:X1]
        method, rms = "inpaint", None
        if ring.sum() >= MIN_RING:
            pred, rms = _poly_fit(plate[Y0:Y1, X0:X1], ring, comp)
            if rms <= poly_max_rms:
                plate[Y0:Y1, X0:X1][comp] = pred
                method = "poly"
        if method == "inpaint":
            done = np.zeros(holes.shape, bool)
            done[y:y + h] = _fill_rows(plate, holes, lab[y:y + h] == k, y, poly_max_rms)
            n_done = int(done.sum())
            X0, Y0, X1, Y1 = max(0, x - INPAINT_PAD), max(0, y - INPAINT_PAD), min(W, x + w + INPAINT_PAD), min(H, y + h + INPAINT_PAD)
            todo = (holes & ~synthetic & ~done)[Y0:Y1, X0:X1]
            comp = (lab[Y0:Y1, X0:X1] == k) & ~done[Y0:Y1, X0:X1]
            if n_done == area:
                method = "rows"
            elif todo.all():
                plate[Y0:Y1, X0:X1][comp] = np.rint(plate[~holes | synthetic | done].mean(0)).astype(np.uint8)
                method = "rows+mean" if n_done else "mean"
            else:
                out = cv2.inpaint(np.ascontiguousarray(plate[Y0:Y1, X0:X1]), todo.astype(np.uint8), INPAINT_RADIUS, cv2.INPAINT_TELEA)
                plate[Y0:Y1, X0:X1][comp] = out[comp]
                method = "rows+inpaint" if n_done else "inpaint"
        synthetic[y:y + h, x:x + w] |= lab[y:y + h, x:x + w] == k
        info.append({"bbox": [x, y, x + w, y + h], "area": area, "method": method,
                     "rms": None if rms is None else round(rms, 3)})
    return plate, synthetic, info

