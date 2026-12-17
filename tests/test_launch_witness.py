from copy import deepcopy

import pytest

from keepframe.web.launch_api import _pin_demo_inputs
from tests.test_launch_demo_evidence import demo  # noqa: F401 - pytest fixture


def _edited(board, clip, demo):
    edit = deepcopy(board)
    current = next(s for s in edit["shots"] if s["id"] == clip["id"])
    current["params"]["demo"].update(demo)
    return edit, current


def test_browser_edit_binds_action_box_to_existing_recording(demo):
    _, approved, clip = demo
    edit, current = _edited(approved, clip, {
        "focus": {"at_s": .35, "rect": [.66, .50, .24, .18], "source": "agent_allegation"},
        "outcome_at_s": .65, "action": "Review release", "outcome": "Approved",
    })
    _pin_demo_inputs(edit, approved)
    assert current["params"]["demo"]["focus"] == {
        "at_s": .35, "rect": [.66, .50, .24, .18], "source": "editor_annotation",
    }
    assert current["evidence"] == clip["evidence"]


@pytest.mark.parametrize("focus", [
    {"at_s": .80, "rect": [.66, .50, .24, .18]},
    {"at_s": .30, "rect": [.90, .50, .24, .18]},
    {"at_s": .30, "rect": [.60, .50, 0., .18]},
    {"at_s": .30, "rect": [.60, .50, float("nan"), .18]},
    {"at_s": True, "rect": [.60, .50, .24, .18]},
])
def test_invalid_action_focus_rejected(demo, focus):
    _, approved, clip = demo
    edit, _ = _edited(approved, clip, {"focus": focus, "outcome_at_s": .65, "outcome": "Approved"})
    with pytest.raises(ValueError, match="focus"):
        _pin_demo_inputs(edit, approved)


def test_shortened_result_pacing_and_linked_payoff_do_not_change_source_trim(demo):
    from keepframe.launch.witness import direct_recorded_edit

    _, approved, clip = demo
    edit, current = _edited(approved, clip, {
        "focus": {"at_s": .55, "rect": [.66, .50, .24, .18]},
        "outcome_at_s": .75, "action": "Review release", "outcome": "Approved",
    })
    current["params"]["clip"]["duration"] = 4.
    current["params"]["clip"]["frame_times_s"] = [0., .55, .75]
    current["params"]["demo"]["out_s"] = 4.
    edit["shots"][-1]["params"]["compact"] = True
    direct_recorded_edit(edit)
    section = current["params"]["direction"]
    assert section["result_sample_s"] == .75
    assert section["play_out_s"] < 2.0
    assert current["params"]["demo"]["out_s"] == 4.0
    assert current["dur"] < 3
    assert edit["shots"][-1]["params"]["payoff"]["text"] == "Approved"
    assert edit["shots"][-1]["params"]["payoff"]["from_shot"] == current["id"]
    assert edit["duration"] == pytest.approx(sum(s["dur"] for s in edit["shots"]), abs=1/24)


@pytest.mark.browser
@pytest.mark.parametrize("size,rect", [
    ((640, 360), [.68, .30, .24, .16]),
    ((360, 640), [.06, .32, .19, .20]),
    ((480, 480), [.43, .72, .19, .23]),
])
def test_camera_focus_is_bound_and_reversible_without_fabricating_interaction(demo, tmp_path, size, rect):
    from playwright.sync_api import sync_playwright
    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open
    from keepframe.launch.witness import direct_recorded_edit

    _, board, clip = demo
    board["size"] = list(size)
    clip["params"]["clip"]["frame_times_s"] = [0., .35, .75]
    clip["params"]["demo"].update(
        focus={"at_s": .35, "rect": rect},
        action="Review release", outcome="Approved", outcome_at_s=.75,
    )
    direct_recorded_edit(board)
    html = compose(board, tmp_path / "focus.html")
    with sync_playwright() as p:
        browser, page = _open(p, html, board["size"], gpu=False)
        def state(t):
            return page.evaluate("""([frame,id]) => {
                window.__seek(frame);
                const sec = document.getElementById(id);
                const camera = sec.querySelector('.kf-demo-camera');
                return [Number(camera.dataset.focusScale),camera.style.transform,
                  sec.querySelectorAll('.cursor,.ripple').length, Number(sec.querySelector('.kf-demo-focus').style.opacity)];
            }""", [(clip["start"] + t) * board["fps"], clip["id"]])
        original = state(0.0)
        focus = state(.35)
        assert original[0] == 1 and 1 <= focus[0] <= 1.30 and focus[2] == 0 and focus[3] >= .60
        assert state(.0) == original
        assert state(clip["dur"] - .12)[0] == 1
        browser.close()


@pytest.mark.parametrize("editor_effect", [False, True])
def test_camera_motion_does_not_count_as_a_recorded_state_change(tmp_path, editor_effect):
    import cv2
    import numpy as np
    from keepframe.launch.verify import _encoded_product_playback

    # Same product at both wide ends, physical crop differs only in the middle.
    wide = np.full((90, 160, 3), (24, 33, 47), np.uint8)
    cv2.rectangle(wide, (10, 33), (100, 78), (224, 215, 190), -1)
    crop = cv2.resize(wide[15:76, 17:121], (160, 90))
    frames = [wide, crop, wide]
    outfile = tmp_path / "correctly_encoded_but_static_product.mp4"
    writer = cv2.VideoWriter(str(outfile), cv2.VideoWriter_fourcc(*"mp4v"), 24, (160, 90))
    for i, image in enumerate(frames):
        writer.write(image)
        cv2.imwrite(str(tmp_path / f"f_{i:05d}.png"), image)
    writer.release()
    report = _encoded_product_playback(outfile, tmp_path, [{"shot_id": "s1", "samples": [
        {"frame": i, "box": [0, 0, 160, 90], "camera_scale": scale, "editor_effect": editor_effect and i == 1}
        for i, scale in enumerate([1.0, 1.0 if editor_effect else 1.54, 1.0])
    ]}])
    assert report[0]["encoded_samples"] == 3
    assert not report[0]["ok"], report


@pytest.mark.browser
def test_proof_samples_wide_result_before_the_outgoing_dissolve(demo, tmp_path):
    from keepframe.launch.compose import compose
    from keepframe.launch.render import probe
    from keepframe.launch.witness import direct_recorded_edit

    _, board, clip = demo
    clip["params"]["clip"]["frame_times_s"] = [0., .35, .75]
    clip["params"]["demo"].update(
        focus={"at_s": .35, "rect": [.66, .50, .24, .18]},
        action="Review release", outcome="Approved", outcome_at_s=.75,
    )
    board["shots"][-1].update({"in": "fade", "td": .3})
    direct_recorded_edit(board)
    html = compose(board, tmp_path / "dissolve.html")
    report = probe(html, board["size"], gpu=False)["product_motion"][0]
    assert report["visible_samples"] == 4, report
    assert sum(abs(s["camera_scale"]-1) <= .015 and not s["editor_effect"] for s in report["samples"]) >= 2


@pytest.mark.parametrize("mirror", [False, True])
def test_visible_result_regions_both_sides_limit_the_crop(mirror):
    import cv2
    import numpy as np
    from keepframe.launch.witness import protected_region

    # App chrome and two status indicators. One changes far from the action.
    before = np.full((180, 320, 3), (26, 31, 45), np.uint8)
    cv2.rectangle(before, (12, 24), (307, 163), (240, 237, 227), -1)
    cv2.putText(before, 'Queue status', (22, 62), cv2.FONT_HERSHEY_SIMPLEX, .8, (39, 41, 49), 2)
    cv2.rectangle(before, (24, 99), (96, 133), (70, 155, 210), -1)
    cv2.rectangle(before, (233, 99), (299, 133), (120, 55, 75), -1)
    result = before.copy()
    cv2.rectangle(result, (24, 99), (96, 133), (54, 108, 35), -1)
    cv2.rectangle(result, (233, 99), (299, 133), (54, 108, 35), -1)
    box = [.71,.54,.23,.22]
    if mirror:
        before, result, box = cv2.flip(before,1),cv2.flip(result,1),[1-box[0]-box[2],*box[1:]]
    keep = protected_region(before, result, box)
    x,y,w,h = keep
    assert x < .08 and x+w > .92 and y < .19 and y+h > .75, keep
    assert x <= box[0] and x+w >= box[0]+box[2]


def test_encoded_crop_cannot_pass_if_it_hides_a_protected_result(tmp_path):
    import cv2
    import numpy as np
    from keepframe.launch.verify import _encoded_product_playback

    frames = []
    for i in range(3):
        im = np.full((90, 160, 3), (24, 33, 47), np.uint8)
        cv2.rectangle(im, (10, 33), (100, 78), (60, 85 + i*60, 190 - i*50), -1)
        frames.append(im)
    outfile = tmp_path / "cropped_product_state.mp4"
    writer = cv2.VideoWriter(str(outfile), cv2.VideoWriter_fourcc(*"mp4v"), 24, (160, 90))
    for i, image in enumerate(frames):
        writer.write(image)
        cv2.imwrite(str(tmp_path / f"f_{i:05d}.png"), image)
    writer.release()
    report = _encoded_product_playback(outfile, tmp_path, [{"shot_id": "s1", "samples": [
        {"frame": i, "box": [0, 0, 160, 90], "protected_fraction": visibility}
        for i, visibility in enumerate([1.0, .84, 1.0])
    ]}])
    assert report[0]["encoded_samples"] == 3
    assert not report[0]["ok"], report
    assert report[0]["min_protected_fraction"] == .84
