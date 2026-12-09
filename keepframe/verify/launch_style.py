"""Compare independently annotated pacing and decoded optical flow for launch videos."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np
from scipy.stats import wasserstein_distance

from ..analyze.shots import detect_boundaries


def _clip_profile(path: Path, cuts_seconds: list[float] | None = None) -> dict:
    """Measure on decoded pixels. Supplied boundaries use the output video's own clock."""
    with path.open("rb") as handle:
        sha256 = hashlib.file_digest(handle, "sha256").hexdigest()
    capture = cv2.VideoCapture(str(path))
    fps = capture.get(cv2.CAP_PROP_FPS)
    frames = []
    try:
        if not np.isfinite(fps) or fps <= 0:
            raise ValueError(f"Cannot read video frame rate: {path}")
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            width = min(256, frame.shape[1])
            height = max(2, round(frame.shape[0] * width / frame.shape[1]))
            small = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
            frames.append(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
    finally:
        capture.release()
    if len(frames) < 2:
        raise ValueError(f"Fewer than two decodable frames: {path}")

    duration = len(frames) / fps
    if cuts_seconds is None:
        boundaries = detect_boundaries(np.asarray(frames))
        cuts_seconds = [cut.frame / fps for cut in boundaries]
        excluded = [(cut.start, cut.end) for cut in boundaries]
        cut_source = "keepframe_auto_candidates"
    else:
        if any(not math.isfinite(cut) or not 0 < cut < duration for cut in cuts_seconds):
            raise ValueError(f"Cut outside open interval (0, {duration}): {path}")
        if any(left >= right for left, right in zip(cuts_seconds, cuts_seconds[1:])):
            raise ValueError(f"Cut times must be strictly increasing: {path}")
        excluded = [(round(cut * fps), round(cut * fps)) for cut in cuts_seconds]
        cut_source = "independent_annotations"
    # A nearly uniform image gives no optical-flow evidence. Skip those pairs,
    # and never let the transition itself dominate within-shot motion.
    flow = []
    stride = max(1, round(fps / 12))
    guard = max(stride, round(.08 * fps))
    diagonal = np.hypot(*frames[0].shape[:2])
    for first in range(0, len(frames) - stride, stride):
        last = first + stride
        if any(first <= end + guard and last >= start - guard for start, end in excluded):
            continue
        left, right = (cv2.cvtColor(frames[index], cv2.COLOR_RGB2GRAY) for index in (first, last))
        texture = cv2.Canny(left, 35, 85) > 0
        if texture.sum() < 40:
            continue
        motion = cv2.calcOpticalFlowFarneback(left, right, None, .5, 3, 15, 3, 5, 1.2, 0)
        speed = np.linalg.norm(motion[texture], axis=1) * fps / (diagonal * stride)
        flow.append(float(np.quantile(speed, .90)))

    return {
        "sha256": sha256,
        "fps": fps,
        "decoded_frames": len(frames),
        "duration_seconds": duration,
        "cut_source": cut_source,
        "cut_seconds": cuts_seconds,
        "shot_seconds": np.diff([0, *cuts_seconds, duration]).tolist(),
        "motion_samples": len(flow),
        "flow_p90_diagonals_per_second": flow,
    }


def compare_profiles(reference: dict, candidate: dict) -> dict:
    """Distances by axis. No commercial-quality or style pass is inferred."""
    ref_shots = np.asarray(reference["shot_seconds"])
    out_shots = np.asarray(candidate["shot_seconds"])
    ref_flow = reference["flow_p90_diagonals_per_second"]
    out_flow = candidate["flow_p90_diagonals_per_second"]
    shot_progress = np.linspace(0, 1, 101)
    ref_cumulative = np.interp(shot_progress, np.linspace(0, 1, len(ref_shots) + 1),
                               np.r_[0, np.cumsum(ref_shots)] / reference["duration_seconds"])
    out_cumulative = np.interp(shot_progress, np.linspace(0, 1, len(out_shots) + 1),
                               np.r_[0, np.cumsum(out_shots)] / candidate["duration_seconds"])
    return {
        "cut_rate_delta_per_minute": abs(
            len(reference["cut_seconds"]) / reference["duration_seconds"]
            - len(candidate["cut_seconds"]) / candidate["duration_seconds"]
        ) * 60,
        "shot_seconds_wasserstein": wasserstein_distance(ref_shots, out_shots),
        "relative_shot_length_wasserstein": wasserstein_distance(
            ref_shots / reference["duration_seconds"], out_shots / candidate["duration_seconds"]
        ),
        "ordered_cadence_gap": float(np.abs(ref_cumulative - out_cumulative).mean()),
        "within_shot_motion_wasserstein": wasserstein_distance(ref_flow, out_flow) if ref_flow and out_flow else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--reference-cuts", type=float, nargs="*", metavar="SECONDS")
    parser.add_argument("--candidate-cuts", type=float, nargs="*", metavar="SECONDS")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    reference = _clip_profile(args.reference, args.reference_cuts)
    candidate = _clip_profile(args.candidate, args.candidate_cuts)
    result = {
        "schema": "keepframe.launch-style-evidence/1",
        "reference": reference,
        "candidate": candidate,
        "distance": compare_profiles(reference, candidate),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
