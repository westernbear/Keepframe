"""Shot-level reference motion & style blueprint extractor (`keepframe.blueprint/1`).

Measures shot boundaries (hard cuts + soft dissolves/wipes/dips/whips), per-shot transitions
and directions, border-sampled polarity (`dark`/`light`/`accent`), motion kinetics & easing
character, camera share, and composition archetypes directly from decoded pixels.
"""
from __future__ import annotations

import colorsys
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..log import describe, get
from . import style
from .camera import camera_path
from .sequence import checked_edits
from .ingest import _ui_metrics

log = get("keepframe.launch")

SCHEMA = "keepframe.blueprint/1"

EASE_PRESETS: dict[str, dict[str, str]] = {
    "snappy": {
        "ease_out": "M0,0 C0.12,1 0.22,1 1,1",
        "ease_inout": "M0,0 C0.78,0 0.16,1 1,1",
        "ease_in": "M0,0 C0.68,0 0.92,0.35 1,1",
    },
    "bouncy": {
        "ease_out": "M0,0 C0.16,1.12 0.34,1.04 1,1",
        "ease_inout": "M0,0 C0.68,0 0.24,1.06 1,1",
        "ease_in": "M0,0 C0.55,0 0.9,0.4 1,1",
    },
    "cinematic": {
        "ease_out": "M0,0 C0.22,1 0.36,1 1,1",
        "ease_inout": "M0,0 C0.65,0 0.35,1 1,1",
        "ease_in": "M0,0 C0.48,0 0.84,0.45 1,1",
    },
    "smooth": {
        "ease_out": "M0,0 C0.16,1 0.3,1 1,1",
        "ease_inout": "M0,0 C0.7,0 0.2,1 1,1",
        "ease_in": "M0,0 C0.6,0 0.9,0.4 1,1",
    },
}


def _hex(rgb: np.ndarray | tuple[float, float, float]) -> str:
    r, g, b = (int(max(0, min(255, round(float(v))))) for v in rgb[:3])
    return f"#{r:02x}{g:02x}{b:02x}"


def _decode_sampled(video: Path, max_side: int = 320, sample_fps: float = 12.0, max_s: float = 90.0):
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise OSError(f"cannot open video: {video}")
    try:
        src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if not np.isfinite(src_fps) or src_fps <= 0:
            src_fps = 30.0
        W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if W <= 0 or H <= 0:
            raise OSError(f"invalid video frame dimensions: {video}")
        s = min(1.0, float(max_side) / max(W, H))
        size_s = (max(16, int(round(W * s))), max(16, int(round(H * s))))
        step = max(1.0, src_fps / float(sample_fps))
        eff_fps = src_fps / step
        frames: list[np.ndarray] = []
        idx, next_t = 0, 0.0
        limit = max_s * eff_fps
        while len(frames) < limit:
            ok, frame = cap.read()
            if not ok:
                break
            if idx / src_fps + 1e-9 >= next_t:
                frames.append(cv2.resize(frame, size_s, interpolation=cv2.INTER_AREA))
                next_t += 1.0 / eff_fps
            idx += 1
        dur = idx / src_fps if idx > 0 else len(frames) / eff_fps
    finally:
        cap.release()
    return frames, eff_fps, src_fps, (W, H), dur


def _hsv_hists(frames: list[np.ndarray]) -> list[np.ndarray]:
    hs: list[np.ndarray] = []
    for f in frames:
        h = cv2.calcHist([cv2.cvtColor(f, cv2.COLOR_BGR2HSV)], [0, 1, 2], None, [16, 8, 8], [0, 180, 0, 256, 0, 256])
        hs.append(cv2.normalize(h, h).flatten())
    return hs


def _segment_shots(frames: list[np.ndarray], grays: list[np.ndarray], hs: list[np.ndarray], eff_fps: float) -> list[tuple[int, int, str]]:
    """Return list of (start_idx, end_idx, cut_source) covering [0, len(frames))."""
    n = len(frames)
    if n < 2:
        return [(0, n, "single")]
    min_gap = max(2, int(round(0.50 * eff_fps)))
    min_shot = max(3, int(round(0.55 * eff_fps)))

    hard_idx = style.cuts(frames, eff_fps)
    cands: list[tuple[int, int, str]] = [(int(c), 3, "hard") for c in hard_idx]

    # Soft transitions via centered histogram window (dissolves, wipes, fades).
    # Require genuine structural/luminance novelty alongside HSV histogram shift so continuous
    # color-cycling shaders or ambient waves are not fractured into false sub-shots.
    half = max(2, int(round(0.25 * eff_fps)))
    if n > 2 * half + 2:
        d_soft = np.array([
            cv2.compareHist(hs[i - half], hs[i + half], cv2.HISTCMP_BHATTACHARYYA)
            for i in range(half, n - half)
        ])
        edges_bin = [cv2.Canny((g * 255).astype(np.uint8), 50, 140) > 0 for g in grays]
        for k in range(len(d_soft)):
            lo, hi = max(0, k - half), min(len(d_soft), k + half + 1)
            if d_soft[k] > 0.28 and d_soft[k] >= d_soft[lo:hi].max() - 1e-9:
                ci = k + half
                e_a, e_b = edges_bin[ci - half], edges_bin[ci + half]
                e_union = int(np.logical_or(e_a, e_b).sum())
                edge_nov = 1.0 - float(np.logical_and(e_a, e_b).sum()) / max(1, e_union) if e_union > 12 else 0.0
                lum_nov = float(np.abs(grays[ci + half] - grays[ci - half]).mean())
                if edge_nov >= 0.45 or lum_nov >= 0.065 or d_soft[k] >= 0.52:
                    cands.append((ci, 2, "soft"))

    # Luminance dip-to-black/white valleys
    lums = np.array([float(g.mean()) for g in grays])
    flank = max(2, int(round(0.35 * eff_fps)))
    if n > 2 * flank + 2:
        for i in range(flank, n - flank):
            prev_l = float(np.median(lums[max(0, i - flank):i]))
            next_l = float(np.median(lums[i + 1:min(n, i + 1 + flank)]))
            if lums[i] < 0.04 and prev_l > 0.12 and next_l > 0.12:
                cands.append((i, 2, "dip"))
            elif lums[i] > 0.96 and prev_l < 0.88 and next_l < 0.88:
                cands.append((i, 2, "dip"))

    # Whip-pan optical flow spikes across adjacent frames
    if n >= 6:
        w = frames[0].shape[1]
        flow_mags = np.zeros(n - 1, dtype=np.float32)
        flow_cohs = np.zeros(n - 1, dtype=np.float32)
        g8 = [(g * 255).astype(np.uint8) for g in grays]
        for i in range(n - 1):
            if float(np.abs(grays[i + 1] - grays[i]).mean()) < 0.025:
                continue
            fl = cv2.calcOpticalFlowFarneback(g8[i], g8[i + 1], None, 0.5, 2, 11, 2, 5, 1.1, 0)
            mag = np.hypot(fl[..., 0], fl[..., 1])
            mm = float(mag.mean())
            mvx, mvy = float(fl[..., 0].mean()), float(fl[..., 1].mean())
            flow_mags[i] = mm
            flow_cohs[i] = float(np.hypot(mvx, mvy) / (mm + 1e-6))
        thresh = max(2.2, 0.032 * w)
        for i in range(1, n - 2):
            if flow_mags[i] > thresh and flow_cohs[i] > 0.62 and flow_mags[i] >= flow_mags[max(0, i - 2):min(n - 1, i + 3)].max() - 1e-6:
                cands.append((i + 1, 2, "whip_spike"))

    # Deduplicate by priority then time
    cands.sort(key=lambda item: (-item[1], item[0]))
    kept: list[tuple[int, str]] = []
    for idx, _prio, src in cands:
        if idx < min_shot or idx > n - min_shot:
            continue
        if any(abs(idx - k) < min_gap for k, _ in kept):
            continue
        kept.append((idx, src))
    kept.sort(key=lambda x: x[0])

    # Enforce min_shot strictly between consecutive kept boundaries
    final_bounds: list[tuple[int, str]] = []
    last = 0
    for idx, src in kept:
        if idx - last >= min_shot and n - idx >= min_shot:
            final_bounds.append((idx, src))
            last = idx

    # Long single-shot fallback (e.g. smooth continuous camera tour): split at energy/lum novelty valleys
    dur = n / eff_fps
    if not final_bounds and dur > 12.0:
        diffs = np.array([float(np.abs(grays[i] - grays[i - 1]).mean()) for i in range(1, n)])
        win = max(3, int(round(1.0 * eff_fps)))
        if len(diffs) > 3 * win:
            smooth = np.convolve(diffs, np.ones(win) / win, mode="same")
            min_sep = max(min_shot, int(round(2.5 * eff_fps)))
            last_b = 0
            for i in range(min_sep, n - min_sep):
                if i - last_b < min_sep:
                    continue
                local_win = smooth[max(0, i - win):min(len(smooth), i + win)]
                if smooth[i] <= float(local_win.min()) + 1e-6 and abs(lums[min(n - 1, i + win)] - lums[max(0, i - win)]) > 0.08:
                    final_bounds.append((i, "flow"))
                    last_b = i

    if not final_bounds:
        return [(0, n, "single")]

    out: list[tuple[int, int, str]] = []
    prev = 0
    prev_src = "start"
    for b, src in final_bounds:
        out.append((prev, b, prev_src))
        prev = b
        prev_src = src
    out.append((prev, n, prev_src))
    return out


def _measure_transition(
    frames: list[np.ndarray],
    grays: list[np.ndarray],
    hs: list[np.ndarray],
    boundary: int,
    cut_src: str,
    eff_fps: float,
) -> dict[str, Any]:
    n = len(frames)
    if boundary <= 0 or boundary >= n:
        return {"type": "cut", "dir": None, "td": 0.0}

    lo = max(0, boundary - 3)
    hi = min(n - 1, boundary + 3)
    h, w = grays[0].shape
    yy, xx = np.mgrid[0:h, 0:w]
    rx = xx - w / 2.0
    ry = yy - h / 2.0
    rnorm = np.hypot(rx, ry) + 1e-6
    ux = rx / rnorm
    uy = ry / rnorm

    best_coh = 0.0
    best_mag = 0.0
    best_vx = 0.0
    best_vy = 0.0
    best_rad = 0.0
    best_rad_mag = 0.0
    active_pairs = 0
    pair_mags: list[float] = []

    for i in range(lo, hi):
        g0 = (grays[i] * 255).astype(np.uint8)
        g1 = (grays[i + 1] * 255).astype(np.uint8)
        diff = float(np.abs(grays[i + 1] - grays[i]).mean())
        if diff > 0.02:
            active_pairs += 1
        fl = cv2.calcOpticalFlowFarneback(g0, g1, None, 0.5, 2, 11, 2, 5, 1.1, 0)
        vx = fl[..., 0]
        vy = fl[..., 1]
        mag = np.hypot(vx, vy)
        mmag = float(mag.mean())
        pair_mags.append(mmag)
        mvx = float(vx.mean())
        mvy = float(vy.mean())
        coh = float(np.hypot(mvx, mvy) / (mmag + 1e-6))
        if coh * mmag > best_coh * best_mag:
            best_coh = coh
            best_mag = mmag
            best_vx = mvx
            best_vy = mvy
        rad = float(((vx * ux + vy * uy) / (mag + 1e-6)).mean())
        if abs(rad) * mmag > abs(best_rad) * best_rad_mag:
            best_rad = rad
            best_rad_mag = mmag

    # Flash / overexposure / polarity-inversion burst right across the boundary
    win_lums = [float(grays[i].mean()) for i in range(lo, hi + 1)]
    if len(win_lums) >= 3:
        flank_l = max(win_lums[0], win_lums[-1])
        peak_l = max(win_lums[1:-1])
        if min(win_lums[0], win_lums[-1]) - min(win_lums[1:-1]) > 0.35 and min(win_lums[1:-1]) < 0.06:
            return {"type": "dip", "dir": None, "td": round(2.0 / eff_fps, 3)}
        if peak_l >= 0.85 and peak_l - flank_l >= 0.35:
            return {"type": "flash", "dir": None, "td": round(float(np.clip(2.0 / eff_fps, 0.12, 0.30)), 3)}

    # Hard cut signature: sharp 1-pair jump dominating neighboring pairs (even between moving shots)
    pair_hist = [
        cv2.compareHist(hs[i], hs[i + 1], cv2.HISTCMP_BHATTACHARYYA)
        for i in range(lo, hi)
    ]
    peak_hist = max(pair_hist) if pair_hist else 0.0
    other_hist = sorted(pair_hist)[:-1]
    med_other = float(np.median(other_hist)) if other_hist else 0.0
    jumps = [cv2.norm(frames[i], frames[i+1], cv2.NORM_L1) for i in range(lo, hi)]
    if len(jumps) >= 3 and max(jumps) > 0.8 * sum(jumps):
        return {"type": "cut", "dir": None, "td": 0.0}
    if cut_src == "hard" and peak_hist > 0.35 and med_other < 0.14 and (best_mag < 2.2 or best_coh < 0.45):
        return {"type": "cut", "dir": None, "td": 0.0}

    td = round(float(np.clip(max(2, active_pairs) / eff_fps, 0.15, 0.45)), 3)

    # Sparse controls and screen wipes can fool dense flow. Check support across the viewport.
    path = camera_path([(g * 255).astype(np.uint8) for g in grays[lo:hi+1]], eff_fps)
    wide_move = path["observations"].get("global", 0) >= 2
    if wide_move and best_coh > 0.55 and best_mag > 2.2:
        if abs(best_vx) >= abs(best_vy):
            direction = "left" if best_vx < 0 else "right"
        else:
            direction = "up" if best_vy < 0 else "down"
        med_m = float(np.median(pair_mags)) if pair_mags else 0.0
        kind = "whip" if (cut_src == "whip_spike" or best_mag > max(4.2, 1.7 * med_m)) else "slide"
        return {"type": kind, "dir": direction, "td": td}

    if wide_move and abs(best_rad) > 0.42 and best_rad_mag > 1.8:
        return {"type": "zoom", "dir": "in" if best_rad > 0 else "out", "td": td}

    # Spatial wipe / tile-matrix / iris vs global crossfade:
    # A uniform crossfade changes all spatial blocks simultaneously (low arrival-time variance),
    # whereas a directional/radial/tile wipe hits different blocks at staggered frames.
    if hi - lo >= 3:
        gh, gw = 8, 8
        bh_sz, bw_sz = max(1, h // gh), max(1, w // gw)
        arrival: list[float] = []
        arr_xs: list[float] = []
        arr_ys: list[float] = []
        for by in range(gh):
            for bx in range(gw):
                y0, y1 = by * bh_sz, min(h, (by + 1) * bh_sz)
                x0, x1 = bx * bw_sz, min(w, (bx + 1) * bw_sz)
                series = [
                    float(np.abs(grays[i + 1][y0:y1, x0:x1] - grays[i][y0:y1, x0:x1]).mean())
                    for i in range(lo, hi)
                ]
                if max(series) >= 0.06:
                    arrival.append(float(int(np.argmax(series))))
                    arr_xs.append((bx + 0.5) / gw)
                    arr_ys.append((by + 0.5) / gh)
        if len(arrival) >= 12 and float(np.std(arrival)) >= 0.85:
            t_arr = np.array(arrival)
            arr_x = np.array(arr_xs)
            arr_y = np.array(arr_ys)
            arr_r = np.hypot(arr_x - 0.5, arr_y - 0.5)
            cx = float(np.corrcoef(arr_x, t_arr)[0, 1]) if np.std(arr_x) > 1e-4 else 0.0
            cy = float(np.corrcoef(arr_y, t_arr)[0, 1]) if np.std(arr_y) > 1e-4 else 0.0
            cr = float(np.corrcoef(arr_r, t_arr)[0, 1]) if np.std(arr_r) > 1e-4 else 0.0
            if np.isfinite(cr) and abs(cr) >= 0.45 and abs(cr) >= max(abs(cx) if np.isfinite(cx) else 0.0, abs(cy) if np.isfinite(cy) else 0.0):
                return {"type": "iris", "dir": "out" if cr > 0 else "in", "td": td}
            if np.isfinite(cx) and np.isfinite(cy) and max(abs(cx), abs(cy)) >= 0.40:
                if abs(cx) >= abs(cy):
                    wipe_dir = "right" if cx > 0 else "left"
                else:
                    wipe_dir = "down" if cy > 0 else "up"
                return {"type": "wipe", "dir": wipe_dir, "td": td}
            return {"type": "tile_wave", "dir": None, "td": td}

    # In-place object morph / match-cut: outer border stays constant while interior foreground morphs smoothly
    if hi > lo:
        g_pre, g_post = grays[lo], grays[hi]
        bh_m, bw_m = max(2, int(round(h * 0.10))), max(2, int(round(w * 0.10)))
        border_diff = float(np.mean([
            np.abs(g_post[:bh_m, :] - g_pre[:bh_m, :]).mean(),
            np.abs(g_post[h - bh_m:, :] - g_pre[h - bh_m:, :]).mean(),
            np.abs(g_post[:, :bw_m] - g_pre[:, :bw_m]).mean(),
            np.abs(g_post[:, w - bw_m:] - g_pre[:, w - bw_m:]).mean(),
        ]))
        center_diff = float(np.abs(g_post[bh_m:h - bh_m, bw_m:w - bw_m] - g_pre[bh_m:h - bh_m, bw_m:w - bw_m]).mean())
        if border_diff < 0.025 and center_diff >= max(0.03, 2.5 * border_diff):
            return {"type": "morph_match", "dir": None, "td": td}

    if cut_src in ("soft", "dip", "flow") or active_pairs >= 3:
        return {"type": "fade", "dir": None, "td": round(float(np.clip(max(3, active_pairs) / eff_fps, 0.20, 0.45)), 3)}

    return {"type": "cut", "dir": None, "td": 0.0}


def _border_stats(bgr: np.ndarray) -> tuple[np.ndarray, float, float, float, float, float]:
    h, w = bgr.shape[:2]
    bh = max(2, int(round(h * 0.06)))
    bw = max(2, int(round(w * 0.06)))
    border = np.concatenate([
        bgr[:bh, :].reshape(-1, 3),
        bgr[h - bh:, :].reshape(-1, 3),
        bgr[bh:h - bh, :bw].reshape(-1, 3),
        bgr[bh:h - bh, w - bw:].reshape(-1, 3),
    ], axis=0)
    med_bgr = np.median(border, axis=0)
    rgb = med_bgr[::-1] / 255.0
    _, l_hls, _ = colorsys.rgb_to_hls(*rgb)
    _, s_hsv, _ = colorsys.rgb_to_hsv(*rgb)
    lum = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    border_std = float(border.std() / 255.0)
    border_mad = float(np.median(np.abs(border.astype(np.float32) - med_bgr.astype(np.float32))) / 255.0)
    return med_bgr[::-1], float(lum), float(s_hsv), float(l_hls), border_std, border_mad


def _text_components_boxes(g8: np.ndarray) -> tuple[float, int, float]:
    H, W = g8.shape
    grad = cv2.morphologyEx(g8, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    tb = (grad > 35).astype(np.uint8) * 255
    tb = cv2.morphologyEx(tb, cv2.MORPH_CLOSE, np.ones((1, max(7, W // 40)), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(tb, 8)
    areas = 0
    count = 0
    max_h = 0.0
    for j in range(1, n):
        _, _, w, h, area = (int(v) for v in st[j])
        if area >= 40 and 6 <= h <= 0.35 * H and w >= 1.0 * h:
            areas += area
            count += 1
            max_h = max(max_h, h / max(1.0, float(H)))
    return float(areas / max(1, H * W)), count, float(max_h)


def _foreground_colors(bgr: np.ndarray, bg_rgb: np.ndarray, k: int = 3) -> list[str]:
    rgb = bgr[:, :, ::-1].reshape(-1, 3).astype(np.float32)
    dist = np.linalg.norm(rgb - bg_rgb.astype(np.float32), axis=1)
    fg = rgb[dist > 28]
    if len(fg) < 20:
        return []
    if len(fg) > 4000:
        idx = np.linspace(0, len(fg) - 1, 4000).astype(int)
        fg = fg[idx]
    kk = min(k, len(fg))
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 15, 1.0)
    cv2.setRNGSeed(0)
    _, lbl, cen = cv2.kmeans(fg, kk, None, crit, 2, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(lbl.ravel(), minlength=kk)
    return [_hex(cen[i]) for i in np.argsort(-counts)]


def _foreground_palette(bgr: np.ndarray, bg_rgb: np.ndarray, polarity: str) -> tuple[str, str | None]:
    """Perceptually separate high-contrast foreground ink (`fg`) from high-chroma brand/glow `accent`."""
    rgb = bgr[:, :, ::-1].reshape(-1, 3).astype(np.float32)
    dist = np.linalg.norm(rgb - bg_rgb.astype(np.float32), axis=1)
    fg = rgb[dist > 28]
    default_fg = "#f5f6f7" if polarity == "dark" else "#0d0e12"
    if len(fg) < 20:
        return default_fg, None

    # 1. Foreground ink: extreme luminance quantile opposite the background so crisp text is not
    #    swamped by dim card surfaces or dark glow tails.
    lums = 0.2126 * fg[:, 0] + 0.7152 * fg[:, 1] + 0.0722 * fg[:, 2]
    if polarity == "dark":
        hi = fg[lums >= np.percentile(lums, 88)]
        fg_hex = _hex(np.median(hi, axis=0)) if len(hi) >= 8 else default_fg
    else:
        lo = fg[lums <= np.percentile(lums, 12)]
        fg_hex = _hex(np.median(lo, axis=0)) if len(lo) >= 8 else default_fg

    # 2. Accent: chroma-weighted vibrant cluster (S >= 0.30, V >= 0.28)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    sat = hsv[:, 1].astype(np.float32) / 255.0
    val = hsv[:, 2].astype(np.float32) / 255.0
    vivid_mask = (dist > 28) & (sat >= 0.30) & (val >= 0.28)
    vivid = rgb[vivid_mask]
    accent_hex: str | None = None
    if len(vivid) >= 16:
        if len(vivid) > 3000:
            vivid = vivid[np.linspace(0, len(vivid) - 1, 3000).astype(int)]
        kk = min(4, len(vivid))
        crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 15, 1.0)
        cv2.setRNGSeed(0)
        _, lbl, cen = cv2.kmeans(vivid, kk, None, crit, 2, cv2.KMEANS_PP_CENTERS)
        counts = np.bincount(lbl.ravel(), minlength=kk)
        best_score = -1.0
        bg_hex = _hex(bg_rgb)
        for ci in range(kk):
            c_rgb = cen[ci] / 255.0
            _, s_c, v_c = colorsys.rgb_to_hsv(float(c_rgb[0]), float(c_rgb[1]), float(c_rgb[2]))
            hx = _hex(cen[ci])
            if hx == bg_hex:
                continue
            score = (s_c * s_c) * (v_c ** 0.7) * float(np.sqrt(max(1, counts[ci])))
            if score > best_score:
                best_score = score
                accent_hex = hx
    if accent_hex is None:
        fallback = _foreground_colors(bgr, bg_rgb, k=3)
        bg_hex = _hex(bg_rgb)
        accent_hex = next((c for c in fallback if c != bg_hex), None)
    return fg_hex, accent_hex


def _depth_cues(mid_bgr: np.ndarray, s_grays: list[np.ndarray], bg_rgb: np.ndarray) -> dict[str, Any]:
    """Measure domain-agnostic 2.5D/3D optical & geometric depth cues from pixels.

    Combines three orthogonal cues:
    1. `oblique_share`: coherent non-axis-aligned edge orientation (12..78 deg) from 2.5D tilts,
       perspective grids, isometric planes, or 3D geometry silhouettes.
    2. `shading_cue`: smooth interior luminance gradients (curved shading, specular falloff,
       elevated drop shadows) plus multi-region sharpness variance (shallow DOF / bokeh).
    3. `parallax_cue`: spatially non-uniform optical flow (zoom/orbit/tilt/multi-plane parallax)
       across frames of the shot.
    """
    h, w = mid_bgr.shape[:2]
    gray = cv2.cvtColor(mid_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0

    # 1. Oblique / perspective edge share
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    thr = max(0.08, float(np.percentile(mag, 82)))
    strong = mag >= thr
    if int(strong.sum()) >= 40:
        ang = (np.abs(np.degrees(np.arctan2(gy[strong], gx[strong]))) % 90.0)
        oblique_mask = (ang >= 12.0) & (ang <= 78.0)
        oblique_share = float(mag[strong][oblique_mask].sum() / max(1e-6, float(mag[strong].sum())))
    else:
        oblique_share = 0.0

    # 2. Smooth 3D shading / shadow falloff + shallow DOF contrast
    rgb = mid_bgr[:, :, ::-1].astype(np.float32)
    fg_mask = np.linalg.norm(rgb - bg_rgb.astype(np.float32), axis=2) > 18.0
    if int(fg_mask.sum()) >= 60:
        smooth_grad = float(((mag >= 0.010) & (mag <= 0.11) & fg_mask).sum() / max(1, int(fg_mask.sum())))
    else:
        smooth_grad = 0.0
    # 4x4 grid Laplacian focus contrast (shallow DOF: crisp foreground + soft bokeh/blur background)
    lap = cv2.Laplacian(gray, cv2.CV_32F, ksize=3)
    cell_vars: list[float] = []
    ch, cw = max(8, h // 4), max(8, w // 4)
    for r in range(4):
        for c in range(4):
            patch = lap[r * ch : min(h, (r + 1) * ch), c * cw : min(w, (c + 1) * cw)]
            if patch.size >= 16:
                cell_vars.append(float(patch.var()))
    dof_cue = 0.0
    if cell_vars:
        vmax = max(cell_vars)
        vmed = float(np.median(cell_vars))
        if vmax > 0.0015:
            dof_cue = float(np.clip((vmax - vmed) / (vmax + 1e-6) * min(1.0, vmax / 0.012), 0.0, 1.0))
    shading_cue = float(np.clip(0.65 * min(1.0, smooth_grad / 0.45) + 0.35 * dof_cue, 0.0, 1.0))

    # 3. Spatial flow parallax (non-uniform flow across image = zoom, perspective tilt, 3D orbit, multi-plane parallax)
    parallax_vals: list[float] = []
    if len(s_grays) >= 2:
        step = max(1, (len(s_grays) - 1) // 3)
        for i in range(0, len(s_grays) - 1, step):
            g1, g2 = s_grays[i], s_grays[min(len(s_grays) - 1, i + step)]
            if float(np.abs(g2 - g1).mean()) < 0.004:
                continue
            fl = cv2.calcOpticalFlowFarneback(
                (g1 * 255).astype(np.uint8), (g2 * 255).astype(np.uint8),
                None, 0.5, 2, 11, 2, 5, 1.1, 0,
            )
            fmag = np.hypot(fl[..., 0], fl[..., 1])
            mean_m = float(fmag.mean())
            if mean_m < 0.15:
                continue
            sp_std = float(np.hypot(fl[..., 0].std(), fl[..., 1].std()))
            # Pure 2D rigid translation has sp_std ≈ 0; parallax / zoom / 2.5D rotation has high sp_std / mean_m
            parallax_vals.append(float(np.clip((sp_std / (mean_m + 0.35)) * min(1.0, mean_m / 1.5), 0.0, 1.0)))
    parallax_cue = float(np.mean(parallax_vals)) if parallax_vals else 0.0

    depth_score = float(np.clip(0.40 * oblique_share + 0.35 * shading_cue + 0.25 * parallax_cue, 0.0, 1.0))
    if depth_score >= 0.44 or (shading_cue >= 0.50 and oblique_share >= 0.36):
        tier = "dimensional_3d"
    elif depth_score >= 0.22:
        tier = "layered_2_5d"
    else:
        tier = "flat_2d"

    return {
        "oblique_share": round(oblique_share, 3),
        "shading_cue": round(shading_cue, 3),
        "parallax_cue": round(parallax_cue, 3),
        "depth_score": round(depth_score, 3),
        "tier": tier,
    }


def _classify_bg_texture(bgr: np.ndarray, bg_rgb: np.ndarray, border_mad: float, edge_density: float) -> str:
    """Classify background surface texture without template assumptions: solid | gradient | pattern | media."""
    h, w = bgr.shape[:2]
    bh = max(2, int(round(h * 0.08)))
    bw = max(2, int(round(w * 0.08)))
    top_med = np.median(bgr[:bh, :, ::-1].reshape(-1, 3), axis=0)
    bot_med = np.median(bgr[h - bh:, :, ::-1].reshape(-1, 3), axis=0)
    left_med = np.median(bgr[:, :bw, ::-1].reshape(-1, 3), axis=0)
    right_med = np.median(bgr[:, w - bw:, ::-1].reshape(-1, 3), axis=0)
    span_delta = max(
        float(np.linalg.norm(top_med - bot_med)),
        float(np.linalg.norm(left_med - right_med)),
    ) / 255.0
    if border_mad < 0.015 and span_delta < 0.04:
        return "solid"
    if span_delta >= 0.07 and border_mad < 0.10:
        return "gradient"
    if border_mad < 0.05 and edge_density >= 0.025:
        return "pattern"
    if border_mad >= 0.12:
        return "media"
    return "gradient" if span_delta >= 0.04 else "solid"


def _glow_index(bgr: np.ndarray, bg_rgb: np.ndarray) -> float:
    """Fraction of pixels forming soft luminous halos around bright peaks (0..1)."""
    rgb = bgr[:, :, ::-1].astype(np.float32) / 255.0
    bg_l = float((0.2126 * bg_rgb[0] + 0.7152 * bg_rgb[1] + 0.0722 * bg_rgb[2]) / 255.0)
    if bg_l > 0.45:
        return 0.0
    lum = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    sat = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[..., 1].astype(np.float32) / 255.0
    halo = (lum > max(0.06, bg_l + 0.04)) & (lum < 0.55) & (sat > 0.28)
    return round(float(halo.mean()), 4)


def _active_regions(bgr: np.ndarray, bg_rgb: np.ndarray, max_boxes: int = 4) -> list[list[float]]:
    """Top-K normalized `[x, y, w, h]` bounding boxes of salient foreground visual mass."""
    h, w = bgr.shape[:2]
    rgb = bgr[:, :, ::-1].astype(np.float32)
    mask = (np.linalg.norm(rgb - bg_rgb.astype(np.float32), axis=2) > 26).astype(np.uint8) * 255
    k_sz = max(3, int(round(min(h, w) * 0.025)))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k_sz, k_sz), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(mask, 8)
    boxes: list[tuple[int, list[float]]] = []
    min_area = max(24, int(h * w * 0.004))
    for j in range(1, n):
        x, y, bw, bh, area = (int(v) for v in st[j])
        if area >= min_area:
            boxes.append((area, [round(x / w, 3), round(y / h, 3), round(bw / w, 3), round(bh / h, 3)]))
    boxes.sort(key=lambda item: -item[0])
    return [b for _, b in boxes[:max_boxes]]


def _velocity_curve(diffs: np.ndarray, bins: int = 8) -> list[float]:
    """8-bin normalized temporal motion envelope for a shot (`0..1` peak-normalized)."""
    if len(diffs) == 0:
        return [0.0] * bins
    peak = float(diffs.max())
    if peak <= 1e-6:
        return [0.0] * bins
    edges = np.linspace(0, len(diffs), bins + 1).astype(int)
    out: list[float] = []
    for i in range(bins):
        a, b = int(edges[i]), max(int(edges[i]) + 1, int(edges[i + 1]))
        seg = diffs[a:min(b, len(diffs))]
        out.append(round(float(seg.mean() / peak) if len(seg) else 0.0, 3))
    return out


def _profile_shot(
    idx: int,
    total_shots: int,
    start: int,
    end: int,
    frames: list[np.ndarray],
    grays: list[np.ndarray],
    eff_fps: float,
    trans_in: dict[str, Any],
) -> dict[str, Any]:
    s_frames = frames[start:end]
    s_grays = grays[start:end]
    m = len(s_frames)
    dur = m / eff_fps
    guard = 1 if m >= 5 else 0
    core_frames = s_frames[guard:m - guard] if guard else s_frames
    core_grays = s_grays[guard:m - guard] if guard else s_grays
    mid_idx = len(core_frames) // 2
    mid_bgr = core_frames[mid_idx]
    mid_gray = core_grays[mid_idx]
    mid_g8 = (mid_gray * 255).astype(np.uint8)

    # Border background & polarity
    bg_rgb, bg_lum, bg_sat, bg_light, border_std, border_mad = _border_stats(mid_bgr)
    bg_hex = _hex(bg_rgb)
    lum_mean = float(np.mean([g.mean() for g in core_grays]))
    sat_mean = float(np.mean([
        cv2.cvtColor(f, cv2.COLOR_BGR2HSV)[..., 1].mean() / 255.0
        for f in core_frames[::max(1, len(core_frames) // 4)]
    ]))
    contrast_rms = float(np.mean([g.std() for g in core_grays]))

    if bg_sat >= 0.35 and 0.15 <= bg_light <= 0.85 and (border_mad < 0.08 or border_std < 0.22):
        polarity = "accent"
    else:
        eff_lum = bg_lum if border_std < 0.14 else (0.55 * bg_lum + 0.45 * lum_mean)
        polarity = "dark" if eff_lum < 0.45 else "light"

    fg_hex, accent_hex = _foreground_palette(mid_bgr, bg_rgb, polarity)
    glow_idx = _glow_index(mid_bgr, bg_rgb)

    # Motion kinetics & easing
    if len(s_grays) >= 2:
        diffs = np.array([float(np.abs(s_grays[i] - s_grays[i - 1]).mean()) for i in range(1, len(s_grays))])
        energy_mean = float(diffs.mean())
        energy_p90 = float(np.percentile(diffs, 90))
        static_frac = float((diffs < 0.003).mean())
    else:
        diffs = np.array([0.0])
        energy_mean, energy_p90, static_frac = 0.0, 0.0, 1.0

    camera = camera_path([(g * 255).astype(np.uint8) for g in s_grays], eff_fps)
    camera_share = camera["share"]

    attack_ratio = 0.25
    ease_profile = "smooth"
    if len(diffs) >= 3 and float(diffs.max()) > 0.004:
        peak_i = int(np.argmax(diffs))
        peak_v = float(diffs[peak_i])
        attack_ratio = float(peak_i / max(1, len(diffs) - 1))
        tail = diffs[peak_i:]
        below = np.where(tail <= 0.35 * peak_v)[0]
        decay_s = float(below[0] / eff_fps) if len(below) else float(len(tail) / eff_fps)
        bouncy = False
        if len(below) and below[0] + 1 < len(tail) - 1:
            after_settle = tail[below[0] + 1:-1]
            if len(after_settle) and float(after_settle.max()) > 0.45 * peak_v:
                bouncy = True
        if camera_share >= 0.35 or (energy_mean < 0.008 and energy_p90 < 0.025):
            ease_profile = "cinematic"
        elif bouncy:
            ease_profile = "bouncy"
        elif decay_s < 0.30 and energy_p90 >= 0.02:
            ease_profile = "snappy"
        else:
            ease_profile = "smooth"
    elif energy_mean < 0.006:
        ease_profile = "cinematic"

    # Composition profiling on settled middle frame
    ok_png, png_buf = cv2.imencode(".png", mid_bgr)
    ui_m = _ui_metrics(png_buf.tobytes()) if ok_png else {"score": 0.0, "metrics": {}}
    ui_score = float(ui_m.get("score") or 0.0)
    m_detail = ui_m.get("metrics") or {}
    rects_axis = int(m_detail.get("rects_axis") or 0)
    edge_density = float(m_detail.get("edge_density") or 0.0)
    axis_share = float(m_detail.get("axis_share") or 0.0)

    mid_rgb = mid_bgr[:, :, ::-1].astype(np.float32)
    fill_ratio = float((np.linalg.norm(mid_rgb - bg_rgb.astype(np.float32), axis=2) > 25).mean())
    text_area, text_regions, max_text_h_frac = _text_components_boxes(mid_g8)

    # Horizontal symmetry
    mw = mid_gray.shape[1] // 2
    if mw >= 8:
        left = mid_gray[:, :mw].ravel()
        right = np.fliplr(mid_gray[:, -mw:]).ravel()
        if float(left.std()) > 1e-4 and float(right.std()) > 1e-4:
            symmetry = float(np.corrcoef(left, right)[0, 1])
        else:
            symmetry = 1.0
    else:
        symmetry = 1.0
    if not np.isfinite(symmetry):
        symmetry = 0.0

    if ui_score >= 0.45 and rects_axis >= 3:
        layout = "full_ui"
    elif symmetry < 0.35 and fill_ratio >= 0.18:
        layout = "split"
    elif rects_axis >= 4 and symmetry >= 0.35:
        layout = "grid"
    elif fill_ratio >= 0.42 and text_regions <= 3 and rects_axis <= 3:
        layout = "macro"
    else:
        layout = "centered"

    # Deterministic archetype classification
    is_first = idx == 0
    is_last = idx == total_shots - 1
    if is_last and total_shots >= 2 and layout in ("centered", "macro") and ui_score < 0.48 and text_regions <= 5:
        archetype = "logo_lockup"
    elif is_first and not (ui_score >= 0.48 and rects_axis >= 5 and fill_ratio >= 0.22):
        archetype = "kinetic_hook" if (max_text_h_frac > 0.12 or dur >= 2.1 or layout == "centered") else "hero_title"
    elif dur <= 1.25 and energy_mean >= 0.015 and not is_last:
        archetype = "rapid_montage"
    elif ui_score >= 0.42:
        if layout == "split":
            archetype = "split_showcase"
        elif camera_share >= 0.35 or idx >= 2:
            archetype = "ui_detail"
        else:
            archetype = "ui_showcase"
    elif layout == "grid":
        archetype = "feature_grid"
    elif max_text_h_frac >= 0.20 and text_regions <= 4 and ui_score < 0.35:
        archetype = "stat_callout" if energy_mean >= 0.01 else "kinetic_hook"
    elif layout == "macro" and text_regions <= 2:
        archetype = "macro_control" if axis_share > 0.35 else "ambient_visual"
    elif symmetry >= 0.55 and 0.08 <= fill_ratio <= 0.45 and text_area < 0.08 and axis_share < 0.45:
        archetype = "network_diagram"
    elif fill_ratio >= 0.15 and text_area < 0.06 and edge_density < 0.04:
        archetype = "ambient_visual"
    else:
        archetype = "hero_title"

    bg_texture = _classify_bg_texture(mid_bgr, bg_rgb, border_mad, edge_density)
    active_boxes = _active_regions(mid_bgr, bg_rgb, max_boxes=4)
    vel_curve = _velocity_curve(diffs, bins=8)
    depth_info = _depth_cues(mid_bgr, s_grays, bg_rgb)
    active_frac = round(max(0.0, min(1.0, 1.0 - static_frac)), 3)
    burst_ratio = round(float(energy_p90 / max(1e-4, energy_mean)), 3) if energy_mean > 1e-4 else 1.0

    return {
        "index": idx,
        "start_s": round(start / eff_fps, 3),
        "end_s": round(end / eff_fps, 3),
        "dur_s": round(dur, 3),
        "rel_dur": 0.0,  # populated after loop
        "transition_in": trans_in,
        "polarity": polarity,
        "palette": {
            "bg": bg_hex,
            "fg": fg_hex,
            "accent": accent_hex,
            "lum_mean": round(lum_mean, 3),
            "sat_mean": round(sat_mean, 3),
            "contrast_rms": round(contrast_rms, 3),
            "bg_texture": bg_texture,
            "glow_index": glow_idx,
        },
        "motion": {
            "energy_mean": round(energy_mean, 5),
            "energy_p90": round(energy_p90, 5),
            "static_frac": round(static_frac, 3),
            "active_frac": active_frac,
            "burst_ratio": burst_ratio,
            "camera_share": round(camera_share, 3),
            "camera": camera,
            "attack_ratio": round(attack_ratio, 3),
            "ease_profile": ease_profile,
            "velocity_curve": vel_curve,
        },
        "depth": depth_info,
        "composition": {
            "fill_ratio": round(fill_ratio, 3),
            "ui_score": round(ui_score, 3),
            "edge_density": round(edge_density, 4),
            "axis_share": round(axis_share, 3),
            "rects_axis": rects_axis,
            "text_area": round(text_area, 4),
            "text_regions": text_regions,
            "max_text_h_frac": round(max_text_h_frac, 3),
            "symmetry": round(symmetry, 3),
            "layout": layout,
            "active_boxes": active_boxes,
        },
        "archetype": archetype,
    }


def _ocr_reference_texts(frames: list[np.ndarray], spans: list[tuple[int, int, str]]) -> list[str]:
    try:
        from ..analyze.text import RapidOcr
        ocr = RapidOcr()
    except Exception as exc:  # noqa: BLE001
        log.warning("reference OCR unavailable: %s", describe(exc))
        return []
    sample_indices = np.linspace(0, len(spans) - 1, min(6, len(spans))).astype(int)
    seen: set[str] = set()
    out: list[str] = []
    for si in sample_indices:
        a, b, _ = spans[int(si)]
        mid = frames[(a + b) // 2]
        rgb = cv2.cvtColor(mid, cv2.COLOR_BGR2RGB)
        try:
            boxes = ocr(rgb)
        except Exception:  # noqa: BLE001
            continue
        for text, _box, conf in boxes:
            clean = " ".join(str(text).split()).strip()
            if len(clean) >= 2 and float(conf) >= 0.45 and clean.casefold() not in seen:
                seen.add(clean.casefold())
                out.append(clean)
    return out


def extract_blueprint(
    video: Path,
    *,
    out_dir: Path | None = None,
    workspace: Path | None = None,
    use_vlm: bool = False,
    ocr_ref: bool = False,
    max_s: float = 90.0,
    edits: list[dict] | None = None,
) -> dict[str, Any]:
    """Measure a reference video into a shot-level `keepframe.blueprint/1` dict.

    Never raises on bad or missing inputs; returns `{"schema": SCHEMA, "error": ..., "messages": [...]}`.
    """
    video = Path(video)
    msgs: list[dict[str, str]] = []
    if not video.is_file():
        return {"schema": SCHEMA, "video": video.name, "error": "missing_video",
                "messages": [{"code": "blueprint_missing_video", "text": f"video not found: {video.name}"}]}

    try:
        frames, eff_fps, src_fps, src_size, dur = _decode_sampled(video, max_side=320, sample_fps=12.0, max_s=max_s)
    except Exception as exc:  # noqa: BLE001
        return {"schema": SCHEMA, "video": video.name, "error": "decode_failed",
                "messages": [{"code": "blueprint_decode_failed", "text": describe(exc)}]}

    if len(frames) < 2:
        return {"schema": SCHEMA, "video": video.name, "error": "too_few_frames",
                "messages": [{"code": "blueprint_too_few_frames", "text": "reference clip has fewer than 2 frames"}]}

    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0 for f in frames]
    hs = _hsv_hists(frames)
    n_src = round(dur * src_fps)
    reviewed = None
    if edits is not None:
        try:
            reviewed = checked_edits(edits, n_src, src_fps)
        except ValueError as exc:
            return {"schema": SCHEMA, "error": "invalid_edits",
                    "messages": [{"code": "invalid_edits", "text": str(exc)}]}
    if reviewed:
        spans = []
        for e in reviewed:
            lo = min(len(frames)-1, round(e["start_frame"] * eff_fps / src_fps))
            hi = min(len(frames), round(e["end_frame"] * eff_fps / src_fps))
            spans.append((lo, max(lo+1,hi), "reviewed"))
    else:
        spans = _segment_shots(frames, grays, hs, eff_fps)

    shots: list[dict[str, Any]] = []
    for idx, (a, b, src) in enumerate(spans):
        if reviewed:
            trans = reviewed[idx]["transition_in"].copy()
            first, stop = reviewed[idx]["start_frame"], reviewed[idx]["end_frame"]
        else:
            trans = {"type": "cut", "dir": None, "td": 0.0} if idx == 0 else _measure_transition(frames, grays, hs, a, src, eff_fps)
            first = round(a * src_fps / eff_fps)
            stop = n_src if b == len(frames) else round(b * src_fps / eff_fps)
        if idx:
            flank = max(2, round(.35 * eff_fps))
            local = grays[max(0,a-flank):a+flank+1]
            crossing = camera_path([(g * 255).astype(np.uint8) for g in local], eff_fps)
            trans["camera"] = crossing
        prof = _profile_shot(idx, len(spans), a, b, frames, grays, eff_fps, trans)
        prof.update(start_frame=first, end_frame=stop, start_s=round(first/src_fps, 6),
                    end_s=round(stop/src_fps, 6), dur_s=round((stop-first)/src_fps, 6),
                    rel_dur=round((stop-first)/n_src, 6))
        if reviewed:
            prof["role"] = reviewed[idx]["role"]
        shots.append(prof)

    # Aggregate motion grammar
    ease_counts: dict[str, int] = {}
    trans_counts: dict[str, int] = {}
    for i, s in enumerate(shots):
        ep = s["motion"]["ease_profile"]
        ease_counts[ep] = ease_counts.get(ep, 0) + 1
        if i > 0:
            tk = s["transition_in"]["type"]
            trans_counts[tk] = trans_counts.get(tk, 0) + 1
    dom_ease = max(ease_counts, key=lambda k: ease_counts[k]) if ease_counts else "smooth"
    ease_curves = EASE_PRESETS.get(dom_ease, EASE_PRESETS["smooth"])

    # Global style vector via existing style.measure (for exact distance compatibility)
    try:
        base_style = style.measure(video)
    except Exception as exc:  # noqa: BLE001
        msgs.append({"code": "style_measure_failed", "text": describe(exc)})
        base_style = {}

    gms = base_style.get("global_motion_share")
    if gms is None:
        gms = float(np.mean([s["motion"]["camera_share"] for s in shots]))
    sat_mean = float(base_style.get("sat_mean", np.mean([s["palette"]["sat_mean"] for s in shots])))
    lum_mean = float(base_style.get("lum_mean", np.mean([s["palette"]["lum_mean"] for s in shots])))
    motion_mean = float(base_style.get("motion_mean", np.mean([s["motion"]["energy_mean"] for s in shots])))

    calm = motion_mean < 0.006 or dom_ease == "cinematic"
    drift_strength = round(min(1.6, max(0.35, float(gms) / 0.2)), 2) if gms is not None else (0.7 if calm else 1.0)
    polarities = [s["polarity"] for s in shots]
    dark_frac = sum(1 for p in polarities if p == "dark") / max(1, len(polarities))
    accent_frac = sum(1 for p in polarities if p == "accent") / max(1, len(polarities))

    if accent_frac >= 0.35 and len(set(polarities)) >= 2:
        theme_mode = "colorful"
    elif dark_frac >= 0.5:
        theme_mode = "dark"
    else:
        theme_mode = "light"

    avg_text_area = float(np.mean([s["composition"]["text_area"] for s in shots]))
    max_text_h = float(max(s["composition"]["max_text_h_frac"] for s in shots))
    if max_text_h >= 0.18:
        typo_weight = 800
    elif avg_text_area >= 0.06:
        typo_weight = 700
    else:
        typo_weight = 600

    tex_counts: dict[str, int] = {}
    for s in shots:
        tx = (s.get("palette") or {}).get("bg_texture") or "solid"
        tex_counts[tx] = tex_counts.get(tx, 0) + 1
    dom_tex = max(tex_counts, key=lambda k: tex_counts[k]) if tex_counts else "solid"
    if dom_tex == "solid":
        bg_style = "solid"
    elif dom_tex == "pattern":
        bg_style = "grid"
    elif dom_tex == "media":
        bg_style = "photo"
    else:
        bg_style = "solid" if theme_mode == "colorful" else ("mesh" if (sat_mean > 0.12 or theme_mode == "dark") else "grid")
    grain_amount = 0.045 if (theme_mode == "dark" and not calm) else (0.025 if not calm else 0.0)

    rd: dict[str, Any] | None = None
    if use_vlm and out_dir is not None:
        try:
            from .read import read as run_read
            rd = run_read(video, Path(out_dir), workspace)
        except Exception as exc:  # noqa: BLE001
            msgs.append({"code": "read_failed", "text": describe(exc)})

    ref_texts = _ocr_reference_texts(frames, spans) if ocr_ref else []

    # Video-level tempo/rhythm contrast & 2.5D/3D dimensionality profiles
    shot_durs = [max(0.05, float(s["dur_s"])) for s in shots]
    dur_mean = float(np.mean(shot_durs)) if shot_durs else 1.0
    dur_std = float(np.std(shot_durs)) if len(shot_durs) >= 2 else 0.0
    dur_cv = round(dur_std / max(0.05, dur_mean), 3)
    dur_min_s = round(min(shot_durs), 3) if shot_durs else 0.0
    dur_max_s = round(max(shot_durs), 3) if shot_durs else 0.0
    dur_ratio = round(dur_max_s / max(0.05, dur_min_s), 3) if shot_durs else 1.0
    total_dur = dur
    cuts_per_10s = round(max(0, len(shots) - 1) / max(0.5, total_dur) * 10.0, 2)
    active_motion_frac = round(float(np.mean([s["motion"]["active_frac"] for s in shots])), 3) if shots else 0.0
    if cuts_per_10s >= 6.5:
        tempo_class = "rapid_montage"
    elif cuts_per_10s >= 3.0 and (dur_cv >= 0.24 or dur_ratio >= 1.8):
        tempo_class = "dynamic_contrast"
    elif cuts_per_10s >= 2.0:
        tempo_class = "measured"
    else:
        tempo_class = "calm"

    d_scores = [float((s.get("depth") or {}).get("depth_score") or 0.0) for s in shots]
    dim_frac = round(float(np.mean([(s.get("depth") or {}).get("tier") != "flat_2d" for s in shots])), 3) if shots else 0.0
    mean_depth = round(float(np.mean(d_scores)), 3) if d_scores else 0.0
    max_depth = round(float(max(d_scores)), 3) if d_scores else 0.0
    p75_depth = round(float(np.percentile(d_scores, 75)), 3) if d_scores else 0.0
    if p75_depth >= 0.42 or max_depth >= 0.52:
        depth_tier = "dimensional_3d"
    elif mean_depth >= 0.22 or dim_frac >= 0.35:
        depth_tier = "layered_2_5d"
    else:
        depth_tier = "flat_2d"

    bp: dict[str, Any] = {
        "schema": SCHEMA,
        "video": video.name,
        "size": list(src_size),
        "aspect": round(src_size[0] / max(1, src_size[1]), 3),
        "fps": round(src_fps, 6),
        "source_frames": n_src,
        "timing_source": "reviewed" if reviewed else "measured",
        "duration": round(total_dur, 3),
        "n_shots": len(shots),
        "shots": shots,
        "cadence": [s["rel_dur"] for s in shots],
        "polarity_arc": polarities,
        "theme_mode": theme_mode,
        "transition_mix": {k: round(v / max(1, len(shots) - 1), 3) for k, v in trans_counts.items()},
        "rhythm": {
            "cuts_per_10s": cuts_per_10s,
            "dur_min_s": dur_min_s,
            "dur_max_s": dur_max_s,
            "dur_cv": dur_cv,
            "dur_ratio": dur_ratio,
            "tempo_class": tempo_class,
            "kinetic_mean": round(motion_mean, 5),
            "active_motion_frac": active_motion_frac,
        },
        "depth_profile": {
            "mean_depth_score": mean_depth,
            "p75_depth_score": p75_depth,
            "max_depth_score": max_depth,
            "dimensional_shot_frac": dim_frac,
            "tier": depth_tier,
        },
        "motion_grammar": {
            "dominant_ease": dom_ease,
            **ease_curves,
            "drift_strength": drift_strength,
            "grain_amount": grain_amount,
            "bg_style": bg_style,
            "typography_weight": typo_weight,
            "calm": calm,
        },
        "ref_texts": ref_texts,
        "read": rd,
        "messages": msgs,
    }
    # Merge style.measure keys cleanly so blueprint is a strict superset of style.json
    for k, v in base_style.items():
        if k not in bp:
            bp[k] = v
    if "cuts" not in bp:
        bp["cuts"] = [s["start_s"] for s in shots[1:]]
    if "asl" not in bp:
        bp["asl"] = round(float(np.mean([s["dur_s"] for s in shots])), 3)
    if "median_shot" not in bp:
        bp["median_shot"] = round(float(np.median([s["dur_s"] for s in shots])), 3)
    if "cuts_per_s" not in bp:
        bp["cuts_per_s"] = round(max(0, len(shots) - 1) / max(0.1, bp["duration"]), 3)
    if "motion_mean" not in bp:
        bp["motion_mean"] = round(motion_mean, 5)
    if "motion_frac" not in bp:
        bp["motion_frac"] = round(float(1.0 - np.mean([s["motion"]["static_frac"] for s in shots])), 3)
    if "lum_mean" not in bp:
        bp["lum_mean"] = round(lum_mean, 3)
    if "sat_mean" not in bp:
        bp["sat_mean"] = round(sat_mean, 3)
    if "dark" not in bp:
        bp["dark"] = bool(theme_mode == "dark")
    if "global_motion_share" not in bp:
        bp["global_motion_share"] = round(float(gms), 4)
    if "palette" not in bp:
        bp["palette"] = style.palette(frames)

    if out_dir is not None:
        out_path = Path(out_dir) / "blueprint.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(bp, indent=1, ensure_ascii=False), encoding="utf-8")
    return bp
