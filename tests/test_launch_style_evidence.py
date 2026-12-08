from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe.verify.launch_style import _clip_profile, compare_profiles


def _clip(path: Path, *, brand: int, fast: bool) -> list[float]:
    """Render a controlled change of brand or rhythm into an actual video container."""
    width, height, fps = 192, 108, 24
    duration = 4
    shots = (1, 2, 3) if fast else (2,)
    video = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (width, height))
    assert video.isOpened()
    try:
        for index in range(fps * duration):
            shot = sum(index >= time * fps for time in shots)
            frame = np.full((height, width, 3), 24 + shot * 18, np.uint8)
            x = 43 + round((33 if fast else 8) * np.sin(index / (7 if fast else 15)))
            for y in range(35, 85, 8):
                cv2.rectangle(frame, (x, y), (x + 40, y + 4), (230, 230, 230), -1)
            cv2.putText(frame, ("NOVA", "SITE")[brand], (113, 24), cv2.FONT_HERSHEY_SIMPLEX, .48,
                        (72, 170, 251) if brand else (252, 196, 58), 1, cv2.LINE_AA)
            video.write(frame)
    finally:
        video.release()
    return list(shots)


def test_decoded_style_ranking_is_more_sensitive_to_a_style_swap_than_a_brand_swap(tmp_path):
    profiles = {}
    for brand in (0, 1):
        for fast in (False, True):
            path = tmp_path / f"{brand}-{fast}.avi"
            cuts = _clip(path, brand=brand, fast=fast)
            profiles[brand, fast] = _clip_profile(path, cuts)
    assert len({profile["sha256"] for profile in profiles.values()}) == 4
    for (brand, fast), reference in profiles.items():
        same_style = compare_profiles(reference, profiles[1 - brand, fast])
        wrong_style = compare_profiles(reference, profiles[1 - brand, not fast])
        assert same_style["shot_seconds_wasserstein"] == 0
        assert wrong_style["shot_seconds_wasserstein"] == pytest.approx(1)
        assert wrong_style["within_shot_motion_wasserstein"] > 4 * same_style["within_shot_motion_wasserstein"]


def test_cut_annotations_are_checked_against_decoded_video(tmp_path):
    path = tmp_path / "clip.avi"
    _clip(path, brand=0, fast=False)
    with pytest.raises(ValueError, match="strictly increasing"):
        _clip_profile(path, [2, 1])
    with pytest.raises(ValueError, match="outside open interval"):
        _clip_profile(path, [4])


def test_ordered_cadence_detects_reordered_shots_with_identical_duration_distribution():
    def profile(shots, cut):
        return {"shot_seconds": shots, "duration_seconds": 4, "cut_seconds": [cut],
                "flow_p90_diagonals_per_second": []}

    difference = compare_profiles(profile([1, 3], 1), profile([3, 1], 3))
    assert difference["shot_seconds_wasserstein"] == 0
    assert difference["ordered_cadence_gap"] > .2
    assert difference["within_shot_motion_wasserstein"] is None
