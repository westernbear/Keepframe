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
                  sec.querySelectorAll('.cursor,.ripple').length];
            }""", [(clip["start"] + t) * board["fps"], clip["id"]])
        original = state(0.0)
        focus = state(.35)
        assert original[0] == 1 and 1.10 <= focus[0] <= 1.65 and focus[2] == 0
        assert state(.0) == original
        assert state(clip["dur"] - .12)[0] == 1
        browser.close()
