"""Measure a reference clip's style: cuts, shot lengths, motion energy, palette, luminance, tempo.

Numbers only (CLAUDE.md §4): meaning (shot roles, transition names) comes from the read, not from here.
The same vector measured on Keepframe's own output gives the style distance used in evaluation.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np


def _frames(video: Path, max_side: int = 320, max_s: float = 90.0):
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    s = max_side / max(W, H)
    out = []
    while len(out) < max_s * fps:
        ok, f = cap.read()
        if not ok:
            break
        out.append(cv2.resize(f, (max(1, int(W * s)), max(1, int(H * s))), interpolation=cv2.INTER_AREA))
    cap.release()
    return out, fps, (W, H)


def cuts(frames: list[np.ndarray], fps: float) -> list[int]:
    """Hard cuts: HSV-histogram distance that is both large and a local spike (fades and fast motion are not cuts)."""
    if len(frames) < 3:
        return []
    hs = []
    for f in frames:
        h = cv2.calcHist([cv2.cvtColor(f, cv2.COLOR_BGR2HSV)], [0, 1, 2], None, [16, 8, 8], [0, 180, 0, 256, 0, 256])
        hs.append(cv2.normalize(h, h).flatten())
    d = np.array([cv2.compareHist(hs[i - 1], hs[i], cv2.HISTCMP_BHATTACHARYYA) for i in range(1, len(hs))])
    px = np.array([cv2.absdiff(frames[i - 1], frames[i]).mean() / 255 for i in range(1, len(frames))])
    out, gap = [], max(2, int(0.2 * fps))
    for i in range(len(d)):
        lo, hi = max(0, i - 5), min(len(d), i + 6)
        local = np.median(np.r_[d[lo:i], d[i + 1:hi]]) if hi - lo > 1 else 0
        if d[i] > 0.35 and d[i] > 3 * local + 0.1 and px[i] > 0.04 and (not out or i + 1 - out[-1] >= gap):
            out.append(i + 1)
    return out


def palette(frames: list[np.ndarray], k: int = 6) -> list[dict]:
    idx = np.linspace(0, len(frames) - 1, min(24, len(frames))).astype(int)
    px = np.concatenate([frames[i].reshape(-1, 3) for i in idx]).astype(np.float32)
    px = px[np.random.default_rng(0).choice(len(px), min(len(px), 60000), replace=False)]
    lab = cv2.cvtColor(px.reshape(-1, 1, 3).astype(np.uint8), cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    _, lbl, cen = cv2.kmeans(lab, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5), 3,
                             cv2.KMEANS_PP_CENTERS)
    share = np.bincount(lbl.ravel(), minlength=k) / len(lbl)
    bgr = cv2.cvtColor(cen.reshape(-1, 1, 3).astype(np.uint8), cv2.COLOR_LAB2BGR).reshape(-1, 3)
    hsv = cv2.cvtColor(bgr.reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    cols = [{"hex": "#%02x%02x%02x" % tuple(int(v) for v in b[::-1]), "share": round(float(s), 4),
             "lab": [round(float(v), 1) for v in c], "sat": round(float(h[1]) / 255, 3), "lum": round(float(c[0]) / 255, 3)}
            for b, c, s, h in zip(bgr, cen, share, hsv)]
    return sorted(cols, key=lambda c: -c["share"])


def tempo(video: Path, sr: int = 11025) -> dict | None:
    """BPM from the onset envelope's autocorrelation (70-180 BPM), None without an audio track."""
    if shutil.which("ffmpeg") is None:
        return None
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                       capture_output=True)
    a = np.frombuffer(r.stdout, np.float32)
    if a.size < sr * 3 or np.abs(a).max() < 1e-4:
        return None
    hop = 256
    n = a.size // hop
    frames = a[: n * hop].reshape(n, hop)
    spec = np.abs(np.fft.rfft(frames * np.hanning(hop), axis=1))
    flux = np.maximum(0, np.diff(np.log1p(spec), axis=0)).sum(1)
    flux = (flux - flux.mean()) / (flux.std() + 1e-9)
    ac = np.correlate(flux, flux, "full")[len(flux) - 1:]
    fr = sr / hop
    lags = np.arange(len(ac)) / fr
    ok = (lags >= 60 / 180) & (lags <= 60 / 70)
    if not ok.any():
        return None
    lag = lags[ok][np.argmax(ac[ok])]
    conf = float(ac[ok].max() / (ac[0] + 1e-9))
    onsets = (np.where((flux[1:-1] > flux[:-2]) & (flux[1:-1] >= flux[2:]) & (flux[1:-1] > 1.5))[0] + 1) / fr
    return {"bpm": round(60 / lag, 1), "conf": round(conf, 3), "onsets": [round(float(t), 3) for t in onsets[:400]]}


def _global_motion(grays: list[np.ndarray]) -> float:
    """Mean fraction of inter-frame difference explained by one global affine warp.

    ECC (MOTION_AFFINE) is fitted on frames capped at 240 px on the long side. Pairs that
    barely change are skipped (there is no motion to explain), pairs that look like a cut
    count as 0, and a warp with an absurd scale/rotation is rejected. ECC raises when it
    does not converge, which is a valid "no global explanation" answer here.
    """
    H, W = grays[0].shape
    s = min(1.0, 240.0 / max(W, H))
    size = (max(1, int(round(W * s))), max(1, int(round(H * s))))
    small = [cv2.resize(g, size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
             for g in grays]
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 1e-4)
    shares = []
    for a, b in zip(small, small[1:]):
        before = float(np.abs(b - a).mean())
        if before < 0.002:
            continue
        if before > 0.15:  # a cut, not a camera move
            shares.append(0.0)
            continue
        w = np.eye(2, 3, dtype=np.float32)
        try:
            _, w = cv2.findTransformECC(a, b, w, cv2.MOTION_AFFINE, crit, None, 5)
        except cv2.error:
            shares.append(0.0)
            continue
        sc = float(np.sqrt(abs(np.linalg.det(w[:, :2]))))
        rot = float(np.degrees(np.arctan2(w[1, 0], w[0, 0])))
        if not (0.7 <= sc <= 1.4 and abs(rot) <= 15):
            shares.append(0.0)
            continue
        flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        warped = cv2.warpAffine(b, w, size, flags=flags)
        mask = cv2.warpAffine(np.ones_like(b), w, size, flags=flags) > 0.5
        if mask.mean() < 0.5:
            shares.append(0.0)
            continue
        after = float(np.abs(a - warped)[mask].mean())
        shares.append(float(np.clip(1.0 - after / before, 0.0, 1.0)))
    return float(np.mean(shares)) if shares else 1.0


def measure(video: Path, max_side: int = 320) -> dict:
    video = Path(video)
    frames, fps, size = _frames(video, max_side)
    n = len(frames)
    if n < 2:
        return {"error": "no_frames", "video": str(video)}
    dur = n / fps
    c = cuts(frames, fps)
    bounds = [0, *c, n]
    shots = [(b - a) / fps for a, b in zip(bounds, bounds[1:]) if b > a]
    gray = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255 for f in frames]
    diff = np.array([np.abs(gray[i] - gray[i - 1]).mean() for i in range(1, n)])
    cutset = {i - 1 for i in c}
    mdiff = np.array([v for i, v in enumerate(diff) if i not in cutset]) if len(diff) > len(cutset) else diff
    win = max(1, int(round(fps / 2)))
    energy = [round(float(mdiff[i:i + win].mean()), 5) for i in range(0, len(mdiff), win)]
    lum = np.array([g.mean() for g in gray])
    sat = np.array([cv2.cvtColor(f, cv2.COLOR_BGR2HSV)[..., 1].mean() / 255 for f in frames[:: max(1, int(fps // 4))]])
    pal = palette(frames)
    try:   # how much of the motion is the camera (global affine) rather than elements: drives the camera glide
        step = max(1, int(round(fps / 10)))
        gms = round(float(_global_motion([(g * 255).astype(np.uint8) for g in gray[::step]])), 4)
    except Exception:  # noqa: BLE001
        gms = None
    t = tempo(video)
    out = {
        "video": video.name, "size": list(size), "aspect": round(size[0] / size[1], 3), "fps": round(fps, 3),
        "duration": round(dur, 3),
        "cuts": [round(i / fps, 3) for i in c], "n_shots": len(shots),
        "asl": round(float(np.mean(shots)), 3), "median_shot": round(float(np.median(shots)), 3),
        "shot_p10": round(float(np.percentile(shots, 10)), 3), "shot_p90": round(float(np.percentile(shots, 90)), 3),
        "cuts_per_s": round(len(c) / dur, 3),
        "motion_mean": round(float(mdiff.mean()), 5), "motion_frac": round(float((mdiff > 0.004).mean()), 3),
        "motion_p90": round(float(np.percentile(mdiff, 90)), 5), "energy_half_s": energy,
        "lum_mean": round(float(lum.mean()), 3), "lum_std": round(float(lum.std()), 3), "sat_mean": round(float(sat.mean()), 3),
        "dark": bool(lum.mean() < 0.4), "palette": pal,
        "tempo": t, "global_motion_share": gms,
    }
    if t and c:
        beat = 60 / t["bpm"]
        # cut-on-beat: distance of each cut to the nearest onset, relative to the beat
        ons = np.array(t["onsets"]) if t["onsets"] else np.array([0.0])
        out["cut_on_beat"] = round(float(np.mean([np.min(np.abs(ons - ct)) < 0.08 for ct in out["cuts"]])), 3)
        out["beat_s"] = round(beat, 3)
    return out


def distance(a: dict, b: dict) -> dict:
    """Per-feature relative differences between two style vectors (0 = same), and their mean."""
    def rel(x, y):
        return abs(x - y) / max(abs(x), abs(y), 1e-6)
    d = {
        "asl": rel(a["asl"], b["asl"]), "cuts_per_s": rel(a["cuts_per_s"], b["cuts_per_s"]),
        "motion_mean": rel(a["motion_mean"], b["motion_mean"]), "motion_frac": abs(a["motion_frac"] - b["motion_frac"]),
        "lum_mean": abs(a["lum_mean"] - b["lum_mean"]), "sat_mean": abs(a["sat_mean"] - b["sat_mean"]),
    }
    la = np.array([c["lab"] for c in a["palette"]]); lb = np.array([c["lab"] for c in b["palette"]])
    wa = np.array([c["share"] for c in a["palette"]])
    # palette: share-weighted nearest-colour ΔE76, scaled so 50 ΔE → 1
    de = np.sqrt(((la[:, None, :] - lb[None, :, :]) ** 2).sum(-1)).min(1)
    d["palette_de"] = float(min(1.0, (de * wa).sum() / wa.sum() / 50))
    d = {k: round(float(v), 4) for k, v in d.items()}
    d["mean"] = round(float(np.mean(list(d.values()))), 4)
    return d


if __name__ == "__main__":
    for v in sys.argv[1:]:
        print(json.dumps(measure(Path(v)), indent=1))
