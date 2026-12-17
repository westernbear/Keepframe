"""Measure the actual readable outcome, not the lifetime of its DOM node."""
from copy import deepcopy

import pytest
from tests.test_launch_demo_evidence import demo  # noqa: F401 - the shared pytest fixture

from keepframe.launch.compose import compose
from keepframe.launch.qc import layout
from keepframe.web.launch_api import _pin_demo_inputs


def test_outcome_marker_is_validated_in_source_time(demo):
    _, approved, clip = demo
    updated = deepcopy(approved)
    edit = next(s for s in updated["shots"] if s["id"] == clip["id"])["params"]["demo"]
    edit.update(in_s=.1, out_s=.9, outcome_at_s=.65, outcome="Approved")
    _pin_demo_inputs(updated, approved)
    updated_clip = next(s for s in updated["shots"] if s["id"] == clip["id"])
    assert updated_clip["params"]["demo"]["outcome_at_s"] == .65
    updated_clip["params"]["demo"]["outcome_at_s"] = .97
    with pytest.raises(ValueError, match="inside the selected recording range"):
        _pin_demo_inputs(updated, approved)


@pytest.mark.browser
@pytest.mark.parametrize("size", [(640, 360), (360, 640), (480, 480)])
def test_short_read_is_for_the_outcome_phrase_not_the_shared_element(demo, tmp_path, size):
    _, board, clip = demo
    board["size"] = list(size)
    clip["params"]["clip"]["duration"] = 4
    clip["params"]["demo"].update(
        action="Review release", outcome="Approved and ready to ship",
        out_s=4, outcome_at_s=3.4, end_hold_s=.15,
    )
    output = compose(board, tmp_path / "landmarks-short.html")
    issues = layout(output, board["size"], board["fps"], board["duration"])
    short = [i for i in issues if i.get("shot") == clip["id"] and i["code"] == "short_read"]
    assert any(i.get("phase") == "outcome" and i["held"] < i["need"] for i in short), issues
    clip["params"]["demo"]["end_hold_s"] = 1.8
    output = compose(board, tmp_path / "landmarks-readable.html")
    issues = layout(output, board["size"], board["fps"], board["duration"])
    assert not any(i.get("shot") == clip["id"] and i["code"] == "short_read" and i.get("phase") == "outcome"
                   for i in issues), issues
