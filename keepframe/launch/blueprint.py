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
from . import prometrics, style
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

    # Soft transitions via centered histogram window (dissolves, wipes, fades)
    half = max(2, int(round(0.25 * eff_fps)))
    if n > 2 * half + 2:
        d_soft = np.array([
            cv2.compareHist(hs[i - half], hs[i + half], cv2.HISTCMP_BHATTACHARYYA)
            for i in range(half, n - half)
        ])
        for k in range(len(d_soft)):
            lo, hi = max(0, k - half), min(len(d_soft), k + half + 1)
            if d_soft[k] > 0.28 and d_soft[k] >= d_soft[lo:hi].max() - 1e-9:
                cands.append((k + half, 2, "soft"))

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

    # Hard cut signature: sharp 1-pair jump with low flow coherence
    pair_hist = [
        cv2.compareHist(hs[i], hs[i + 1], cv2.HISTCMP_BHATTACHARYYA)
        for i in range(lo, hi)
    ]
    peak_hist = max(pair_hist) if pair_hist else 0.0
    other_hist = sorted(pair_hist)[:-1]
    med_other = float(np.median(other_hist)) if other_hist else 0.0
    if cut_src == "hard" and peak_hist > 0.35 and med_other < 0.14 and best_mag < 2.2:
        return {"type": "cut", "dir": None, "td": 0.0}

    td = round(float(np.clip(max(2, active_pairs) / eff_fps, 0.15, 0.45)), 3)

    if best_coh > 0.55 and best_mag > 2.2:
        if abs(best_vx) >= abs(best_vy):
            direction = "left" if best_vx < 0 else "right"
        else:
            direction = "up" if best_vy < 0 else "down"
        med_m = float(np.median(pair_mags)) if pair_mags else 0.0
        kind = "whip" if (cut_src == "whip_spike" or best_mag > max(4.2, 1.7 * med_m)) else "slide"
        return {"type": kind, "dir": direction, "td": td}

    if abs(best_rad) > 0.42 and best_rad_mag > 1.8:
        return {"type": "zoom", "dir": "in" if best_rad > 0 else "out", "td": td}

    if cut_src in ("soft", "dip", "flow") or active_pairs >= 3:
        return {"type": "fade", "dir": None, "td": round(float(np.clip(max(3, active_pairs) / eff_fps, 0.20, 0.45)), 3)}

    return {"type": "cut", "dir": None, "td": 0.0}


def _border_stats(bgr: np.ndarray) -> tuple[np.ndarray, float, float, float, float]:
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
    return med_bgr[::-1], float(lum), float(s_hsv), float(l_hls), border_std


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
    bg_rgb, bg_lum, bg_sat, bg_light, border_std = _border_stats(mid_bgr)
    bg_hex = _hex(bg_rgb)
    lum_mean = float(np.mean([g.mean() for g in core_grays]))
    sat_mean = float(np.mean([
        cv2.cvtColor(f, cv2.COLOR_BGR2HSV)[..., 1].mean() / 255.0
        for f in core_frames[::max(1, len(core_frames) // 4)]
    ]))
    contrast_rms = float(np.mean([g.std() for g in core_grays]))

    if bg_sat >= 0.35 and 0.18 <= bg_light <= 0.82 and border_std < 0.22:
        polarity = "accent"
    else:
        eff_lum = bg_lum if border_std < 0.14 else (0.55 * bg_lum + 0.45 * lum_mean)
        polarity = "dark" if eff_lum < 0.45 else "light"

    fg_colors = _foreground_colors(mid_bgr, bg_rgb, k=3)
    accent_hex = next((c for c in fg_colors if c != bg_hex), None)

    # Motion kinetics & easing
    if len(s_grays) >= 2:
        diffs = np.array([float(np.abs(s_grays[i] - s_grays[i - 1]).mean()) for i in range(1, len(s_grays))])
        energy_mean = float(diffs.mean())
        energy_p90 = float(np.percentile(diffs, 90))
        static_frac = float((diffs < 0.003).mean())
    else:
        diffs = np.array([0.0])
        energy_mean, energy_p90, static_frac = 0.0, 0.0, 1.0

    try:
        shot_g8 = [(g * 255).astype(np.uint8) for g in s_grays[::max(1, len(s_grays) // 16)]]
        camera_share = float(prometrics._global_motion(shot_g8)) if len(shot_g8) >= 2 else 0.0
    except Exception:
        camera_share = 0.0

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
            "fg": fg_colors[0] if fg_colors else ("#f5f6f7" if polarity == "dark" else "#0d0e12"),
            "accent": accent_hex,
            "lum_mean": round(lum_mean, 3),
            "sat_mean": round(sat_mean, 3),
            "contrast_rms": round(contrast_rms, 3),
        },
        "motion": {
            "energy_mean": round(energy_mean, 5),
            "energy_p90": round(energy_p90, 5),
            "static_frac": round(static_frac, 3),
            "camera_share": round(camera_share, 3),
            "attack_ratio": round(attack_ratio, 3),
            "ease_profile": ease_profile,
        },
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
    spans = _segment_shots(frames, grays, hs, eff_fps)

    shots: list[dict[str, Any]] = []
    total_dur = sum((b - a) / eff_fps for a, b, _ in spans) or dur or 1.0
    for idx, (a, b, src) in enumerate(spans):
        trans = {"type": "cut", "dir": None, "td": 0.0} if idx == 0 else _measure_transition(frames, grays, hs, a, src, eff_fps)
        prof = _profile_shot(idx, len(spans), a, b, frames, grays, eff_fps, trans)
        prof["rel_dur"] = round(prof["dur_s"] / total_dur, 4)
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

    bp: dict[str, Any] = {
        "schema": SCHEMA,
        "video": video.name,
        "size": list(src_size),
        "aspect": round(src_size[0] / max(1, src_size[1]), 3),
        "fps": round(src_fps, 3),
        "duration": round(float(base_style.get("duration") or dur), 3),
        "n_shots": len(shots),
        "shots": shots,
        "cadence": [s["rel_dur"] for s in shots],
        "polarity_arc": polarities,
        "theme_mode": theme_mode,
        "transition_mix": {k: round(v / max(1, len(shots) - 1), 3) for k, v in trans_counts.items()},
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
