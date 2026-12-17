"""The editor must preserve multiple witnessed changes without duplicating or rewinding the raw clip."""
from copy import deepcopy

import pytest

from keepframe.launch.witness import apply_witness_edits, direct_recorded_edit
from keepframe.web.launch_api import _pin_demo_inputs
from tests.test_launch_demo_evidence import demo  # noqa: F401, pytest fixture


def _draft():
    return {"clip_1":{"steps":[
        {"in_s":0., "out_s":.44, "action":"Choose a plan", "outcome":"Plan selected", "outcome_at_s":.33},
        {"in_s":.46,"out_s":.99,"action":"Review next", "outcome":"Preview shown","outcome_at_s":.71,
         "takeaway":"Keep the next step clear"},
    ]}}


def _prepare(demo):
    _, board, shot=demo
    shot["params"]["clip"]["frame_times_s"]=[0.,.35,.75]
    shot["params"]["clip"]["duration"]=1.
    return board,shot


def test_ordered_steps_use_the_same_asset_but_unique_approved_ranges(demo):
    board,shot = _prepare(demo)
    source=deepcopy(shot["params"]["clip"])
    close=board["shots"][-1]
    close["params"]["compact"]=True
    apply_witness_edits(board,_draft())
    direct_recorded_edit(board)
    clips=[s for s in board["shots"] if s["template"]=="ui_clip"]
    assert len(clips)==2
    assert len({s["id"] for s in clips})==2
    assert all(s["params"]["clip"]==source for s in clips)
    assert [s["sequence"]["index"] for s in clips]==[1,2]
    assert [s["params"]["direction"]["result_sample_s"] for s in clips]==[.35,.75]
    assert clips[0]["start"]+clips[0]["dur"]==pytest.approx(clips[1]["start"],abs=.00012)
    assert clips[1]["params"]["demo"]["in_s"]>clips[0]["params"]["demo"]["out_s"]
    assert close["params"]["payoff"]["text"]=="Preview shown"
    assert close["params"]["handoff"]["from_shot"]==clips[1]["id"]


@pytest.mark.parametrize("change", ["overlap","no_outcome","too_many","first_takeaway"])
def test_invalid_step_sequences_do_not_mutate_the_board(demo,change):
    board,_ = _prepare(demo)
    before=deepcopy(board)
    m=_draft()
    steps=m["clip_1"]["steps"]
    if change=="overlap":
        steps[1]["in_s"]=.30
    elif change=="no_outcome":
        steps[1].pop("outcome")
    elif change=="too_many":
        steps *= 4
    elif change=="first_takeaway":
        steps[0]["takeaway"]="Unverified conclusion"
    with pytest.raises(ValueError,match="steps|step"):
        apply_witness_edits(board,m)
    assert board==before


def test_rerender_rejects_crossed_or_missing_witnessed_steps(demo):
    board,_ = _prepare(demo)
    apply_witness_edits(board,_draft())
    direct_recorded_edit(board)
    current=deepcopy(board)
    clips=[s for s in current["shots"] if s["template"]=="ui_clip"]
    clips[1]["params"]["demo"]["in_s"]=.38
    with pytest.raises(ValueError,match="steps|step"):
        _pin_demo_inputs(current,board)
    current=deepcopy(board)
    current["shots"].pop(next(i for i,s in enumerate(current["shots"]) if s["template"]=="ui_clip"))
    with pytest.raises(ValueError,match="steps|step"):
        _pin_demo_inputs(current,board)


def test_workers_accept_the_user_supplied_witness_manifest():
    from keepframe.jobs.spec import validate_job_args
    validate_job_args("launch", {"out_dir":"test", "demo_witnesses":_draft()})
