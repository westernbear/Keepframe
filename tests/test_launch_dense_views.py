from __future__ import annotations

from copy import deepcopy
import shutil

import cv2
import numpy as np
import pytest

from keepframe.launch.dense_views import _reads_projected, plan_dense_views
from keepframe.launch.proof_layout import _contains, native_copy_forecast

PHASES = ("early", "action", "outcome", "outcome_hold")


def _case():
    return {
        "rect": [.39, .73, .18, .065],
        "control_group_rect": [.07, .70, .53, .13],
        "result_rect": [.62, .22, .32, .61],
        "related_action_rects": [[.08, .29, .20, .08]],
        "related_result_rects": [[.64, .28, .28, .12], [.64, .48, .28, .18], [.64, .73, .28, .06]],
        "host_panel": {"heading_rect": [.62, .14, .31, .07], "heading_text": "Build overview",
                       "surface_rect": [.62, .22, .32, .61]},
        "critical_text": [
            {"phase": "action", "text": "Run checks", "rect": [.41, .745, .14, .038]},
            {"phase": "outcome", "text": "All checks done", "rect": [.66, .305, .23, .046]},
            {"phase": "outcome", "text": "No warnings", "rect": [.74, .739, .16, .037]},
        ],
    }


@pytest.fixture
def clip():
    return {"w": 1100, "h": 740}


@pytest.fixture
def rasters(clip):
    return {name: np.full((clip["h"], clip["w"], 3), index, dtype=np.uint8)
            for index, name in enumerate(PHASES)}


def _forecast(clip, *, missing=None):
    def readable(label, image, views, size):
        observed = PHASES[int(image[0, 0, 0])]
        if missing == (label["text"], observed):
            return False
        belongs = {"action": ("early", "action"), "outcome": ("outcome", "outcome_hold"),
                   "host_context": PHASES}[label["phase"]]
        return observed in belongs and any(
            _contains(v["crop"], label["rect"])
            and min(320, size[0]) * v["viewport"][2] / (clip["w"] * v["crop"][2]) >= .48
            for v in views
        )
    return readable


def _overlaps(a, b):
    return all(min(a[i] + a[i+2], b[i] + b[i+2]) > max(a[i], b[i]) + 1e-7 for i in range(2))


@pytest.mark.parametrize("size", [(360, 640), (520, 520), (720, 405)])
def test_plan_keeps_every_marked_pixel_clear_of_the_live_reading_lane(clip, rasters, size):
    focus = _case()
    extra = [.17, .87, .13, .06]
    original = deepcopy(focus)
    plan = plan_dense_views(clip, size, focus, [], rasters, protected=[extra], forecast=_forecast(clip))
    assert plan and original == focus
    context = plan["views"][0]
    assert context["role"] == "dense-context"
    assert [view["label_index"] for view in plan["action_views"]] == [0]
    assert {view["label_index"] for view in plan["outcome_views"]} == {1, 2}
    for rect in (focus["rect"], focus["result_rect"], focus["control_group_rect"],
                 focus["host_panel"]["heading_rect"], *focus["related_action_rects"],
                 *focus["related_result_rects"], extra):
        assert _contains(context["crop"], rect)
    assert any(v["role"] == "dense-heading" for v in plan["views"])
    assert _contains(plan["action_views"][0]["crop"], focus["rect"])
    for view in [*plan["views"], *plan["action_views"], *plan["outcome_views"]]:
        x, y, w, h = view["viewport"]
        assert _contains([0, 0, 1, 1], [x, y, w, h])
        assert w * size[0] / (h * size[1]) == pytest.approx(
            view["crop"][2] * clip["w"] / (view["crop"][3] * clip["h"]))
        if view in plan["views"]:
            assert not _overlaps(plan["read_box"], view["viewport"])
        else:
            assert _contains(plan["read_box"], view["viewport"])
            assert _contains(view["crop"], focus["critical_text"][view["label_index"]]["rect"])
    a, b = plan["outcome_views"]
    assert not _overlaps(a["viewport"], b["viewport"])
    assert plan["predicted_after"] == [True, True, True]


@pytest.mark.parametrize("missing", [
    ("Run checks", "action"), ("All checks done", "outcome"),
    ("No warnings", "outcome_hold"), ("Build overview", "early"),
])
def test_plan_fails_closed_on_missing_phase_pixels(clip, rasters, missing):
    assert plan_dense_views(clip, (480, 480), _case(), [], rasters,
                            forecast=_forecast(clip, missing=missing)) is None


def test_readable_incumbent_is_not_replaced(clip, rasters):
    focus = _case()
    baseline = [{"crop": item["rect"], "viewport": [.05, .10, .53, .06]}
                for item in [*focus["critical_text"], {"rect": focus["host_panel"]["heading_rect"]}]]
    assert plan_dense_views(clip, (640, 360), focus, baseline, rasters, forecast=_forecast(clip)) is None


def test_unrelated_label_does_not_become_an_action_lens(clip, rasters):
    focus = _case()
    focus["critical_text"][0]["rect"] = [.05, .07, .12, .04]
    assert plan_dense_views(clip, (480, 480), focus, [], rasters, forecast=_forecast(clip)) is None


@pytest.mark.skipif(not shutil.which("tesseract"), reason="requires native viewport OCR")
def test_real_native_pixels_need_to_read_in_the_projected_view(clip, rasters):
    focus = _case()
    del focus["host_panel"]
    marks = focus["critical_text"]
    for name, image in rasters.items():
        image[:] = 249
        for item in marks:
            if (item["phase"] == "outcome") != name.startswith("outcome"):
                continue
            x, y, _, _ = item["rect"]
            cv2.putText(image, item["text"], (int(x*clip["w"])+8, int((y+.026)*clip["h"])),
                        cv2.FONT_HERSHEY_SIMPLEX, .51, (20, 20, 20), 1, cv2.LINE_AA)
    size = (420, 740)
    baseline = [{"crop": [0, 0, 1, 1], "viewport": [.05, .2, .9, .31]}]
    plan = plan_dense_views(clip, size, focus, baseline, rasters)
    assert plan
    for view in [*plan["action_views"], *plan["outcome_views"]]:
        mark = marks[view["label_index"]]
        samples = ("early", "action") if mark["phase"] == "action" else ("outcome", "outcome_hold")
        assert all(native_copy_forecast(mark, rasters[key], [view], size) for key in samples)
    rasters["outcome_hold"][:] = 249
    assert plan_dense_views(clip, size, focus, baseline, rasters) is None


@pytest.mark.skipif(not shutil.which("tesseract"), reason="requires native viewport OCR")
def test_output_projection_refuses_an_aspect_distorted_native_aperture(clip, rasters):
    import time

    mark = {"phase": "action", "text": "Start review", "rect": [.18, .3, .19, .048]}
    img = rasters["action"]
    img[:] = 248
    cv2.putText(img, mark["text"], (206, 248), cv2.FONT_HERSHEY_SIMPLEX,
                .6, (10, 10, 10), 1, cv2.LINE_AA)
    crop = [.15, .28, .25, .09]
    # Width-based native preflight cannot see a clipped vertical projection.
    size = (640, 360)
    squashed = {"crop": crop, "viewport": [.24, .35, .58, .012]}
    assert native_copy_forecast(mark, img, [squashed], size)
    assert not _reads_projected(mark, img, squashed, size, time.monotonic()+1.)
    normal = {"crop": crop, "viewport": [.24, .35, .58, .2497]}
    assert _reads_projected(mark, img, normal, size, time.monotonic()+1.)
