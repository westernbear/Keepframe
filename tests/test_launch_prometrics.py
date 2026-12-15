"""Checks for pro-likeness measurement: synthetic clips with known behaviour, distance maths,
and the runtime budget (30 s clip in under 60 s)."""
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe.launch import prometrics

SIZE = (270, 480)  # H, W


def _write(path: Path, frames, fps: int = 10) -> Path:
    H, W = frames[0].shape[:2]
    wr = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    assert wr.isOpened()
    for f in frames:
        wr.write(f)
    wr.release()
    return path


def _static(n: int = 20):
    H, W = SIZE
    f = np.full((H, W, 3), 40, np.uint8)
    cv2.circle(f, (W // 2, H // 2), 40, (220, 220, 40), -1)
    return [f.copy() for _ in range(n)]


def _pan(n: int = 20, step: int = 4):
    H, W = SIZE
    yy, xx = np.mgrid[0:H + n * step, 0:W].astype(np.float32)
    canvas = (128 + 80 * np.sin(xx / 9) * np.cos(yy / 13))[..., None] * np.ones(3, np.float32)
    canvas = np.clip(canvas, 0, 255).astype(np.uint8)
    for k in range(6):  # shapes so the pan is not a pure gradient
        cv2.rectangle(canvas, (20 + 90 * k, 30 + 15 * k), (80 + 90 * k, 110 + 15 * k),
                      (200, 80, 30), -1)
    return [canvas[i * step:i * step + H, :W].copy() for i in range(n)]


def _cuts(n: int = 20, period: int = 10):
    H, W = SIZE
    out = []
    for i in range(n):
        if (i // period) % 2 == 0:
            f = np.full((H, W, 3), (30, 30, 200), np.uint8)
            cv2.rectangle(f, (30, 60), (200, 200), (250, 250, 250), -1)
        else:
            f = np.full((H, W, 3), (200, 120, 20), np.uint8)
            cv2.circle(f, (340, 135), 60, (20, 20, 20), -1)
        out.append(f)
    return out


def test_static_clip_is_static(tmp_path):
    m = prometrics.measure_video(_write(tmp_path / "static.mp4", _static()))
    assert "error" not in m
    assert m["static_frac"] > 0.9
    assert m["motion_p50"] < 1e-3
    assert m["global_motion_share"] == 1.0  # no moving pair: nothing local to explain
    assert m["scene_changes_per_s"] == 0
    assert m["cuts_per_s"] == 0
    assert m["moving_regions"] == 0


def test_pan_clip_has_global_motion(tmp_path):
    m = prometrics.measure_video(_write(tmp_path / "pan.mp4", _pan()))
    assert "error" not in m
    assert m["global_motion_share"] > 0.6
    assert m["motion_p50"] > 0.005
    assert m["static_frac"] < 0.2


def test_cut_clip_detects_scene_changes(tmp_path):
    m = prometrics.measure_video(_write(tmp_path / "cuts.mp4", _cuts()))
    assert "error" not in m
    assert m["cuts_per_s"] >= 0.5
    assert m["asl_hard"] <= 2.0
    assert m["scene_changes_per_s"] >= 0.5  # the 0.5 s-window detector also sees the hard cuts


def test_fill_tracks_covered_area(tmp_path):
    frames = []
    for _ in range(10):
        f = np.full((SIZE[0], SIZE[1], 3), (30, 30, 30), np.uint8)
        cv2.rectangle(f, (0, 0), (SIZE[1] // 2, SIZE[0]), (220, 220, 220), -1)
        frames.append(f)
    m = prometrics.measure_video(_write(tmp_path / "fill.mp4", frames))
    assert 0.3 < m["fill_mean"] < 0.7


def test_text_like_blobs_are_counted(tmp_path):
    frames = []
    for i in range(30):
        f = np.full((SIZE[0], SIZE[1], 3), 20, np.uint8)
        if 5 <= i < 25:  # 2 s of text at 10 fps
            cv2.putText(f, "Hello pro world", (40, 140), cv2.FONT_HERSHEY_SIMPLEX, 1.6,
                        (240, 240, 240), 3)
        frames.append(f)
    m = prometrics.measure_video(_write(tmp_path / "text.mp4", frames))
    assert m["text_area"] > 0.001
    assert m["text_dwell"] >= 1.0


def _table(values):
    return {f"r{i}": {k: float(v) for k in prometrics.FEATURES} for i, v in enumerate(values)}


def test_robust_stats_and_distance_cap():
    st = prometrics.robust_stats(_table([0, 1, 2, 3, 4]))
    assert st["motion_p50"]["median"] == 2
    assert st["motion_p50"]["mad"] == 1
    z = prometrics.zscores({k: 0.0 for k in prometrics.FEATURES}, st)
    assert z["motion_p50"] == pytest.approx(-2 / (1.4826 * 1))

    zero = {k: 0.0 for k in prometrics.FEATURES}
    far = {**zero, "motion_p50": 10.0}
    near = {**zero, "motion_p50": prometrics.CLIP}
    assert prometrics.pro_distance(zero) == 0
    assert prometrics.pro_distance(far) == prometrics.pro_distance(near)
    assert prometrics.pro_distance(far) == pytest.approx(3.0 / len(prometrics.FEATURES))


def test_robust_stats_zero_mad_has_a_scale():
    st = prometrics.robust_stats(_table([1, 1, 1, 1]))
    assert st["dead_frac"]["mad"] == 0
    assert st["dead_frac"]["scale"] > 0


def test_leave_one_out_excludes_self():
    table = _table([1, 1, 1, 1, 1, 1, 1])
    table["odd"] = {k: 5.0 for k in prometrics.FEATURES}
    loo, band = prometrics.leave_one_out(table)
    assert set(loo) == set(table)
    assert loo["odd"]["distance"] > loo["r0"]["distance"]
    assert band["min"] <= band["median"] <= band["max"]


@pytest.mark.perf
def test_runtime_30s_clip_under_60s(tmp_path):
    path = tmp_path / "long.mp4"
    H, W = SIZE
    wr = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (W, H))
    assert wr.isOpened()
    for i in range(300):  # 30 s at 10 fps
        k = (i // 40) % 2
        f = np.full((H, W, 3), (30, 30, 200) if k else (200, 120, 20), np.uint8)
        x = 40 + (i * 7) % (W - 120)
        cv2.rectangle(f, (x, 60), (x + 80, 200), (240, 240, 240), -1)
        cv2.putText(f, f"shot {i // 40}", (30, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                    (255, 255, 255), 2)
        wr.write(f)
    wr.release()

    t0 = time.perf_counter()
    m = prometrics.measure_video(path)
    elapsed = time.perf_counter() - t0
    assert "error" not in m
    assert elapsed < 60, f"30 s clip took {elapsed:.1f} s"
