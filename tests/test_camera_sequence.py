"""Synthetic motion with known camera parameters, independent of demo cuts and content."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe.launch.camera import camera_path, measure_pair
from keepframe.launch.sequence import check_sequence, checked_edits, plan_sequence, shot_windows, timing_module
from keepframe.render.aes import compile_aes, is_aes_available, render_aes_program


def texture():
    img = np.zeros((180, 320), np.uint8)
    rng = np.random.default_rng(412)
    for x, y, r in rng.integers([8, 8, 2], [310, 170, 6], (110, 3)):
        cv2.circle(img, (int(x), int(y)), int(r), 220, -1)
    return img


def test_camera_signed_transform_and_local_motion():
    img = texture()
    m = cv2.getRotationMatrix2D((160, 90), 2, 1.04)
    m[:, 2] += (5, -4)
    moved = cv2.warpAffine(img, m, (320, 180))
    q = measure_pair(img, moved)
    assert q["scope"] == "global"
    assert q["rotation"] == pytest.approx(-2, abs=.2)
    assert q["scale"] == pytest.approx(1.04, abs=.01)
    assert q["dx"] * 320 == pytest.approx(5, abs=.5)
    assert q["dy"] * 180 == pytest.approx(-4, abs=.5)
    path = camera_path([img, img, moved], 30)
    _, x, y, z, roll = path["keys"][-1]
    assert x < 0 and y > 0 and z > 1 and roll > 0
    assert path["keys"][-2][0] == pytest.approx(1/30, abs=.0001)
    small = np.zeros_like(img)
    small[60:120, 100:220] = img[60:120, 100:220]
    assert measure_pair(small, np.roll(small, 4, axis=1))["scope"] != "global"
    assert measure_pair(img, img)["scope"] == "still"
    assert measure_pair(img, np.zeros_like(img))["scope"] == "unknown"


def blueprint():
    edits = [{"start_frame": 0}, {"start_frame": 40, "type": "slide", "dir": "right", "frames": 10},
             {"start_frame": 100, "type": "zoom", "dir": "out", "frames": 16}]
    return {"fps": 60, "source_frames": 151, "shots": checked_edits(edits, 151, 60)}


def test_order_direction_missing_and_wrong_length_are_not_a_match():
    plan = plan_sequence(blueprint(), 30)
    assert plan["frames"] == 76
    assert plan["shots"][1]["direction"] == 180
    ir = {"fps": 30, "frames": 76, "shots": [
        {"frames": 25}, {"frames": 38, "transition_in": {"kind": "slide", "duration": 5, "direction": 180}},
        {"frames": 26, "transition_in": {"kind": "zoom_through", "duration": 8, "reverse": True}}]}
    assert shot_windows(ir) == [(0, 0, 19), (1, 20, 49), (2, 50, 75)]
    assert check_sequence(ir, plan)["timeline_match"]
    ir["shots"][1]["transition_in"]["direction"] = 0
    ir["shots"][2]["transition_in"]["reverse"] = False
    assert check_sequence(ir, plan)["transitions"] == 0
    ir["shots"] = [{"frames": 76}]
    assert not check_sequence(ir, plan)["timeline_match"]
    assert check_sequence(ir, plan)["transitions"] == 0
    with pytest.raises(ValueError):
        checked_edits([{"start_frame": 0}, {"start_frame": 0}], 10, 30)
    with pytest.raises(ValueError):
        plan_sequence(blueprint(), 30, duration=.01)


@pytest.mark.skipif(not is_aes_available(), reason="requires aes")
def test_measured_camera_reaches_rendered_pixels(tmp_path: Path):
    img = texture()
    path = camera_path([np.roll(img, -2 * i, axis=1) for i in range(11)], 10)
    bp = {"fps": 10, "source_frames": 11, "shots": [{"motion": {"camera": path}}]}
    plan = plan_sequence(bp, 10)
    (tmp_path / "timing.py").write_text(timing_module(plan, (320, 180)), encoding="utf8")
    script = tmp_path / "main.py"
    script.write_text("""import aesthetic as ae
import timing
from aesthetic.comp import bg_color, tracks, track
mark=ae.layer.shape("mark", 20, 20, tracks=tracks(x=track([(0,160)]),y=track([(0,90)])))
scene=ae.comp("test",size=(320,180),fps=timing.FPS,shots=[timing.shot(0,"slide",[mark],bg_color("#000000"))])
""", encoding="utf8")
    ir, diags = compile_aes(script)
    if ir is None and "has no" in json.dumps(diags):
        pytest.skip("aes predates ae.comp")
    assert ir, diags
    assert check_sequence(ir, plan)["timeline_match"]
    render_aes_program(script, tmp_path / "end.png", frames=[10], samples=1)
    frame = cv2.imread(str(tmp_path / "end.png"), 0)
    assert np.where(frame > 100)[1].mean() == pytest.approx(139.5, abs=1)

