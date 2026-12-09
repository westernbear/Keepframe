"""Pro-likeness: distance of a launch video to the distribution of the reference films.

Every feature is measured the same way on the professional references and on our outputs
(frames downscaled to 480 px wide, sampled at 10 fps). The references' median and MAD turn a
feature into a robust z-score; ``pro_distance`` is the mean of the clipped |z| over features.
The 8 references' leave-one-out distances are the "pro band": a new film inside it looks
statistically like the studio set, one outside it does not.

Numbers only: nothing here names a shot, a role or a transition. Reuses
:func:`keepframe.launch.style.cuts` for hard cuts because that detector already exists.

Run::

    python -m keepframe.launch.prometrics
    python -m keepframe.launch.prometrics --refs DIR --pro DIR --old DIR --out JSON --md MD
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

try:  # package import in tests / the CLI, plain import when run as a file
    from . import style
except ImportError:  # pragma: no cover - script mode
    import style  # type: ignore[no-redef]

WIDTH = 480          # every frame is downscaled to this width
SAMPLE_FPS = 10.0    # sampling rate
MAX_S = 120.0        # longest stretch measured per video
CLIP = 3.0           # |z| cap inside pro_distance

# Feature order is the report order and the JSON key order.
FEATURES = [
    "scene_changes_per_s",  # histogram distance over a 0.5 s window: cuts + dissolves/wipes
    "asl_hard",             # average shot length from hard cuts, seconds
    "cuts_per_s",           # hard cuts per second
    "global_motion_share",  # fraction of inter-frame motion explained by one global affine
    "motion_p50",           # median mean-abs-diff between consecutive frames
    "motion_p90",
    "static_frac",          # fraction of frame pairs that barely change
    "fill_mean",            # fraction of the frame that is not the dominant background colour
    "fill_std",             # how much that changes over the film
    "edge_density",         # Canny edge pixels / frame
    "moving_regions",       # connected components of the thresholded frame difference
    "text_area",            # text-like pixels (morphological gradient + horizontal closing)
    "text_dwell",           # median seconds a text-like blob survives, s
    "palette90",            # colour bins needed to cover 90% of the pixels
    "sat_mean",             # mean HSV saturation
    "contrast_rms",         # mean per-frame luminance standard deviation
    "dead_frac",            # fraction of near-uniform frames
    "blur_ratio",           # edge sharpness on high-motion frames / static frames
]


# --------------------------------------------------------------------------- frames

def read_frames(video: Path, width: int = WIDTH, sample_fps: float = SAMPLE_FPS,
                max_s: float = MAX_S):
    """Decode ``video`` at ``sample_fps`` with every frame scaled to ``width`` px wide.

    Returns ``(frames, fps, size)`` where ``fps`` is the effective sample rate and ``size``
    the source pixel size. Frames are BGR uint8.
    """
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise OSError(f"cannot open {video}")
    try:
        src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if W <= 0 or H <= 0:
            raise OSError(f"no frame size for {video}")
        s = width / W
        size = (max(1, int(round(W * s))), max(1, int(round(H * s))))
        step = max(1.0, src_fps / sample_fps)
        fps = src_fps / step
        out = []
        idx, next_t = 0, 0.0
        limit = max_s * fps
        while len(out) < limit:
            ok, frame = cap.read()
            if not ok:
                break
            if idx / src_fps + 1e-9 >= next_t:
                out.append(cv2.resize(frame, size, interpolation=cv2.INTER_AREA))
                next_t += 1.0 / fps
            idx += 1
    finally:
        cap.release()
    return out, fps, (W, H)


# --------------------------------------------------------------------------- features

def _hist(frames: list[np.ndarray]) -> list[np.ndarray]:
    hs = []
    for f in frames:
        h = cv2.calcHist([cv2.cvtColor(f, cv2.COLOR_BGR2HSV)], [0, 1, 2], None,
                         [16, 8, 8], [0, 180, 0, 256, 0, 256])
        hs.append(cv2.normalize(h, h).flatten())
    return hs


def _scene_changes(hs: list[np.ndarray], fps: float) -> int:
    """Scene changes, hard or soft, from the histogram distance across a 0.5 s window.

    Comparing frame i with frame i-0.5 s (instead of i-1) makes a dissolve or a wipe look
    like a cut: by the end of the transition the histogram has moved as far. Events are
    local maxima above 0.28, suppressed for one window.
    """
    win = max(1, int(round(0.5 * fps)))
    n = len(hs)
    if n <= win:
        return 0
    d = np.array([cv2.compareHist(hs[i - win], hs[i], cv2.HISTCMP_BHATTACHARYYA)
                  for i in range(win, n)])
    events: list[int] = []
    for i in range(len(d)):
        lo, hi = max(0, i - win), min(len(d), i + win + 1)
        if d[i] > 0.28 and d[i] >= d[lo:hi].max() - 1e-9 and (not events or i - events[-1] >= win):
            events.append(i)
    return len(events)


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


def _text_components(g8: np.ndarray) -> list[tuple[float, float, int]]:
    """Text-like blobs: strong gradient, horizontally closed into lines, plausible boxes."""
    H, W = g8.shape
    grad = cv2.morphologyEx(g8, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    tb = (grad > 35).astype(np.uint8) * 255
    tb = cv2.morphologyEx(tb, cv2.MORPH_CLOSE, np.ones((1, max(7, W // 40)), np.uint8))
    n, _, st, cen = cv2.connectedComponentsWithStats(tb, 8)
    out = []
    for j in range(1, n):
        _, _, w, h, area = (int(v) for v in st[j])
        if area >= 40 and 6 <= h <= 0.3 * H and w >= 1.0 * h:
            out.append((float(cen[j][0]), float(cen[j][1]), area))
    return out


def measure_frames(frames: list[np.ndarray], fps: float) -> dict:
    """Feature vector of an already-decoded clip (see :data:`FEATURES`)."""
    n = len(frames)
    if n < 2:
        return {"error": "no_frames", "code": "KF-PM-01"}
    fps = float(fps) or SAMPLE_FPS
    dur = n / fps
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    gf = [g.astype(np.float32) / 255.0 for g in grays]
    H, W = grays[0].shape
    area = float(H * W)
    diffs = np.array([float(np.abs(gf[i] - gf[i - 1]).mean()) for i in range(1, n)])

    # hard cuts and shot lengths: reuse the existing detector
    cut_idx = style.cuts(frames, fps)
    bounds = [0, *cut_idx, n]
    shots = [(b - a) / fps for a, b in zip(bounds, bounds[1:]) if b > a]
    asl = float(np.mean(shots)) if shots else dur

    # frame-level measures
    fills, pals, sats, contrasts, dead, edges, regions, text_areas, sharps = (
        [], [], [], [], [], [], [], [], [])
    tracks: list[dict] = []
    rng = np.random.default_rng(0)
    cv2.setRNGSeed(0)  # cv2.kmeans has no seed argument; fix it so the report is reproducible
    kcrit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 0.5)
    for i, (f, g, g8) in enumerate(zip(frames, gf, grays)):
        if i % 2 == 0:  # colour measures every other frame: they change slowly
            sw = 120
            sh = max(1, int(round(sw * H / W)))
            small = cv2.resize(f, (sw, sh), interpolation=cv2.INTER_AREA)
            px = small.reshape(-1, 3).astype(np.float32)
            samp = px[rng.choice(len(px), min(len(px), 1500), replace=False)]
            _, lbl, cen = cv2.kmeans(samp, 4, None, kcrit, 3, cv2.KMEANS_PP_CENTERS)
            bg = cen[int(np.bincount(lbl.ravel(), minlength=4).argmax())]
            fills.append(float(np.mean(np.linalg.norm(px - bg, axis=1) > 28)))
            q = ((small[..., 2] >> 3).astype(np.int32) << 10
                 | (small[..., 1] >> 3).astype(np.int32) << 5
                 | (small[..., 0] >> 3))
            cnt = np.bincount(q.ravel(), minlength=32768)
            nz = np.sort(cnt[cnt > 0])[::-1]
            pals.append(int(np.searchsorted(np.cumsum(nz) / q.size, 0.9) + 1))
            sats.append(float(cv2.cvtColor(f, cv2.COLOR_BGR2HSV)[..., 1].mean() / 255.0))
        contrasts.append(float(g.std()))
        dead.append(float(g.std() < 0.01))
        edges.append(float((cv2.Canny(g8, 50, 150) > 0).mean()))
        sharps.append(float(cv2.Laplacian(g, cv2.CV_32F).var()))
        if i:
            d = (cv2.absdiff(g8, grays[i - 1]) > 20).astype(np.uint8)
            d = cv2.morphologyEx(d, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            ncc, _, st, _ = cv2.connectedComponentsWithStats(d, 8)
            regions.append(float(sum(1 for j in range(1, ncc)
                                     if st[j, cv2.CC_STAT_AREA] > max(20, 0.001 * area))))
        comps = _text_components(g8)
        text_areas.append(sum(c[2] for c in comps) / area)
        for cx, cy, _ in comps:  # match to a track that ended last frame, nearest centroid
            best, bd = None, 0.03 * W
            for t in tracks:
                if t["end"] == i - 1:
                    dd = abs(t["x"] - cx) + abs(t["y"] - cy)
                    if dd < bd:
                        bd, best = dd, t
            if best is None:
                tracks.append({"x": cx, "y": cy, "end": i, "len": 1})
            else:
                best.update(x=cx, y=cy, end=i, len=best["len"] + 1)

    tracks_len = [t["len"] for t in tracks if t["len"] >= 3]
    sharp = np.array(sharps)
    hi = np.where(diffs > max(0.004, float(np.percentile(diffs, 75))))[0] + 1
    st_ = np.where(diffs < 0.002)[0] + 1
    blur = (float(np.median(sharp[hi]) / max(1e-9, float(np.median(sharp[st_]))))
            if len(hi) and len(st_) else 1.0)
    return {
        "duration": round(dur, 3),
        "fps": round(fps, 3),
        "frames": n,
        "scene_changes_per_s": round(_scene_changes(_hist(frames), fps) / dur, 4),
        "asl_hard": round(asl, 4),
        "cuts_per_s": round(len(cut_idx) / dur, 4),
        "global_motion_share": round(_global_motion(grays), 4),
        "motion_p50": round(float(np.median(diffs)), 5),
        "motion_p90": round(float(np.percentile(diffs, 90)), 5),
        "static_frac": round(float((diffs < 0.002).mean()), 4),
        "fill_mean": round(float(np.mean(fills)), 4),
        "fill_std": round(float(np.std(fills)), 4),
        "edge_density": round(float(np.mean(edges)), 5),
        "moving_regions": round(float(np.mean(regions)) if regions else 0.0, 3),
        "text_area": round(float(np.mean(text_areas)), 5),
        "text_dwell": round(float(np.median(tracks_len) / fps) if tracks_len else 0.0, 3),
        "palette90": round(float(np.median(pals)), 2),
        "sat_mean": round(float(np.mean(sats)), 4),
        "contrast_rms": round(float(np.mean(contrasts)), 4),
        "dead_frac": round(float(np.mean(dead)), 4),
        "blur_ratio": round(float(np.clip(blur, 0.0, 2.0)), 4),
    }


def measure_video(video: Path) -> dict:
    """Decode and measure one video; never raises, an error is ``{"error", "code"}``."""
    t0 = time.perf_counter()
    try:
        frames, fps, size = read_frames(Path(video))
        out = measure_frames(frames, fps)
        out.update(size=list(size))
    except Exception as exc:  # fail soft: one unreadable video must not stop the report
        return {"video": str(video), "error": f"{type(exc).__name__}: {exc}", "code": "KF-PM-02"}
    out.update(video=str(video), seconds=round(time.perf_counter() - t0, 2))
    return out


# --------------------------------------------------------------------------- distance

def robust_stats(table: dict[str, dict]) -> dict[str, dict]:
    """Median/MAD per feature over a set of measured clips.

    MAD can be 0 when most references agree exactly (e.g. dead frames); the scale then
    falls back to the standard deviation, which is driven by the few that disagree, and
    finally to 5% of the median magnitude (floored at 1e-3) so the z stays finite.
    """
    stats = {}
    for k in FEATURES:
        v = np.array([row[k] for row in table.values()], dtype=float)
        med = float(np.median(v))
        mad = float(np.median(np.abs(v - med)))
        scale = 1.4826 * mad
        if scale < 1e-9:
            scale = float(np.std(v))
        if scale < 1e-9:
            scale = max(0.05 * abs(med), 1e-3)
        stats[k] = {"median": med, "mad": mad, "scale": scale,
                    "min": float(v.min()), "max": float(v.max())}
    return stats


def zscores(features: dict, stats: dict) -> dict[str, float]:
    return {k: float((features[k] - s["median"]) / s["scale"]) for k, s in stats.items()}


def pro_distance(z: dict[str, float]) -> float:
    """Mean of |z| clipped at :data:`CLIP` (0 = at the pro median, 3 = far outside)."""
    return float(np.mean([min(abs(v), CLIP) for v in z.values()]))


def leave_one_out(table: dict[str, dict]) -> tuple[dict, dict]:
    """Each reference's distance to the other 7, and the resulting pro band."""
    out = {}
    for name in table:
        others = {k: v for k, v in table.items() if k != name}
        z = zscores(table[name], robust_stats(others))
        out[name] = {"distance": pro_distance(z), "z": z}
    ds = np.array([v["distance"] for v in out.values()], dtype=float)
    band = {"min": float(ds.min()), "p25": float(np.percentile(ds, 25)),
            "median": float(np.median(ds)), "p75": float(np.percentile(ds, 75)),
            "max": float(ds.max())}
    return out, band


def compare(video: Path, stats: dict) -> dict:
    """Distance of one video to the reference distribution, with per-feature z and band."""
    m = measure_video(video)
    if "error" in m:
        return m
    feat = {k: m[k] for k in FEATURES}
    z = zscores(feat, stats)
    outside = {k: {"value": feat[k], "band": [stats[k]["min"], stats[k]["max"]], "z": z[k]}
               for k in FEATURES if not stats[k]["min"] <= feat[k] <= stats[k]["max"]}
    return {"video": str(video), "seconds": m["seconds"], "features": feat, "z": z,
            "distance": pro_distance(z), "outside": outside}


# --------------------------------------------------------------------------- report

def _write_markdown(rep: dict, path: Path) -> None:
    band = rep["pro_band"]
    L = [f"# Pro-likeness of launch outputs ({rep['generated']})", "",
         "Distance to the distribution of the 8 reference films in `eval/refs/launch` "
         "(median/MAD robust z per feature, mean clipped |z| at 3). The **pro band** is each "
         "reference's distance to the other 7, so it says how far apart studio films are from "
         "each other. Lower is closer to the studio set.", "",
         f"Measured at {WIDTH} px wide, {SAMPLE_FPS:g} fps sampling, on this machine. "
         "Per-feature numbers are in `eval/launch/prometrics.json`.", "",
         "## Pro band (leave-one-out)", "",
         "| min | p25 | median | p75 | max |", "| --- | --- | --- | --- | --- |",
         "| " + " | ".join(f"{v:.3f}" for v in (band["min"], band["p25"], band["median"],
                                              band["p75"], band["max"])) + " |", "",
         "## Our outputs", "",
         "| output | pro_distance | vs band | worst features (|z|) |",
         "| --- | --- | --- | --- |"]
    for name, r in rep["outputs"].items():
        if "error" in r:
            L.append(f"| {name} | error | {r['error']} | |")
            continue
        top = sorted(r["z"].items(), key=lambda kv: -abs(kv[1]))[:5]
        worst = ", ".join(f"{k} {v:+.1f}" for k, v in top)
        if r["distance"] > band["max"]:
            where = "outside"
        elif r["distance"] > band["p75"]:
            where = "upper band"
        else:
            where = "inside"
        L.append(f"| {name} | {r['distance']:.3f} | {where} | {worst} |")
    L += ["", "## Features furthest from the pros", "",
          "Reference median with its full range, our value and z, for the 3 current outputs "
          "(`eval/launch/pro`).", "",
          "| output | feature | refs median [min–max] | ours | z |", "| --- | --- | --- | --- | --- |"]
    for name, r in rep["outputs"].items():
        if "error" in r or not name.startswith("pro/"):
            continue
        for k, v in sorted(r["z"].items(), key=lambda kv: -abs(kv[1]))[:8]:
            s = rep["ref_stats"][k]
            L.append(f"| {name} | {k} | {s['median']:.4g} [{s['min']:.4g}–{s['max']:.4g}] "
                     f"| {r['features'][k]:.4g} | {v:+.2f} |")
    L += ["", "## Features outside the pro band (min–max of the 8 refs)", "",
          "| output | feature | band | ours | z |", "| --- | --- | --- | --- | --- |"]
    for name, r in rep["outputs"].items():
        if "error" in r:
            continue
        for k, o in sorted(r["outside"].items(), key=lambda kv: -abs(kv[1]["z"])):
            L.append(f"| {name} | {k} | {o['band'][0]:.4g}–{o['band'][1]:.4g} "
                     f"| {o['value']:.4g} | {o['z']:+.2f} |")
    L += ["", "## References", "",
          "| reference | LOO distance | duration s |", "| --- | --- | --- |"]
    for name, r in rep["refs"].items():
        L.append(f"| {name} | {r['loo_distance']:.3f} | {r['duration']:.1f} |")
    L.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L), encoding="utf-8")


def run(refs_dir: Path, outputs: list[tuple[str, Path]], out_json: Path | None = None,
        out_md: Path | None = None, generated: str | None = None) -> dict:
    """Measure the references, build the pro band, score ``outputs``, optionally save."""
    refs_dir = Path(refs_dir)
    ref_paths = sorted(p for p in refs_dir.glob("*.mp4"))
    ref_table, ref_extra, errors = {}, {}, {}
    for p in ref_paths:
        m = measure_video(p)
        if "error" in m:
            errors[p.stem] = m
            continue
        ref_table[p.stem] = {k: m[k] for k in FEATURES}
        ref_extra[p.stem] = {"duration": m["duration"], "seconds": m["seconds"]}
    if len(ref_table) < 3:
        return {"error": "too_few_refs", "code": "KF-PM-03", "measured": len(ref_table),
                "errors": errors}

    stats = robust_stats(ref_table)
    loo, band = leave_one_out(ref_table)
    # band in z units: how many MADs the worst leave-one-out reference sits out
    band_z = {k: {"max_abs_z": max(abs(loo[n]["z"][k]) for n in loo)} for k in FEATURES}

    out_rows = {}
    for label, p in outputs:
        r = compare(Path(p), stats)
        out_rows[label] = r

    rep = {
        "generated": generated or time.strftime("%Y-%m-%d"),
        "params": {"width": WIDTH, "sample_fps": SAMPLE_FPS, "max_s": MAX_S, "clip": CLIP,
                   "refs": [p.name for p in ref_paths]},
        "feature_order": FEATURES,
        "ref_stats": stats,
        "pro_band": band,
        "pro_band_z": band_z,
        "refs": {n: {"features": ref_table[n], "loo_distance": loo[n]["distance"],
                     "loo_z": loo[n]["z"], **ref_extra[n]} for n in ref_table},
        "outputs": out_rows,
        "errors": errors,
    }
    if out_json:
        Path(out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(out_json).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    if out_md:
        _write_markdown(rep, Path(out_md))
    return rep


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--refs", default="eval/refs/launch")
    ap.add_argument("--pro", default="eval/launch/pro")
    ap.add_argument("--old", default="eval/launch/xp_read2")
    ap.add_argument("--out", default="eval/launch/prometrics.json")
    ap.add_argument("--md", default="docs/qa/launch/prometrics.md")
    a = ap.parse_args(argv)
    outputs = []
    for label, root in (("pro", a.pro), ("xp_read2", a.old)):
        for p in sorted(Path(root).glob("*/launch.mp4")):
            outputs.append((f"{label}/{p.parent.name}", p))
    rep = run(Path(a.refs), outputs, Path(a.out), Path(a.md))
    if "error" in rep:
        print(json.dumps(rep, indent=1), flush=True)
        return 1
    print(f"{len(rep['refs'])} refs, pro band {rep['pro_band']['min']:.3f}-"
          f"{rep['pro_band']['max']:.3f} (median {rep['pro_band']['median']:.3f})", flush=True)
    for name, r in rep["outputs"].items():
        print(f"  {name}: {r.get('distance', 'error')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
