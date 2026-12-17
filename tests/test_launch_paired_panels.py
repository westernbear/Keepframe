"""Separated areas of the same recording can be shown together without implying a state change."""
import cv2
import numpy as np
import pytest

from keepframe.launch.witness import apply_witness_edits,direct_recorded_edit
from tests.test_launch_demo_evidence import demo  # noqa: F401 - pytest fixture


@pytest.mark.browser
def test_distant_rule_and_preview_remain_complete_and_simultaneously_readable(demo,tmp_path):
    from keepframe.launch.compose import compose
    from keepframe.launch.render import probe
    _,board,shot=demo
    board["size"]=[360,640]
    shot["params"]["clip"]["frame_times_s"]=[0.,.35,.75]
    shot["params"]["clip"]["duration"]=1.
    apply_witness_edits(board,{"clip_1":{"steps":[
        {"in_s":0.,"out_s":.45,"action":"Enable the rule","outcome":"Preview changed","outcome_at_s":.34,
         "focus":{"at_s":.26,"rect":[.15,.29,.19,.08],"control_group_rect":[.08,.18,.34,.27],
                  "result_rect":[.62,.43,.32,.28]}},
        {"in_s":.47,"out_s":.99,"action":"Choose a response","outcome":"Follow-up appears","outcome_at_s":.73}
    ]}})
    direct_recorded_edit(board)
    first=next(x for x in board["shots"] if x.get("sequence",{}).get("index")==1)
    direction=first["params"]["direction"]
    assert direction["control_framing"]=="paired_native_panels"
    assert [p["role"] for p in direction["paired_panels"]]==["control","result"]
    assert not direction.get("present_frame")
    html=compose(board,tmp_path/"pair.html")
    seen=next(s for s in probe(html,board["size"],gpu=False)["product_motion"] if s["shot_id"]==first["id"])
    assert seen["visible_samples"]>=3
    assert {p["view"] for p in seen["samples"]}=={"control","result"}
    assert min(p["protected_fraction"] for p in seen["samples"])==1


def test_no_product_transition_may_be_proven_by_comparing_unrelated_panes(tmp_path):
    from keepframe.launch.verify import _encoded_product_playback
    frames=tmp_path/"raw"
    frames.mkdir()
    source=np.full((90,160,3),25,dtype=np.uint8)
    source[9:78,12:72]=(240,210,76)
    source[9:78,87:148]=(60,125,245)
    video=tmp_path/"fixed.mp4"
    out=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*"mp4v"),12,(160,90))
    for i in range(7):
        cv2.imwrite(str(frames/f"f_{i:05d}.png"),source)
        out.write(source)
    out.release()
    audit=[{"shot_id":"step", "samples":[
        {"frame":1,"box":[12,9,72,78],"view":"control"}, {"frame":4,"box":[87,9,148,78],"view":"result"},
    ]}]
    checked=_encoded_product_playback(video,frames,audit)[0]
    assert not checked["ok"]
    assert checked["changed_fraction"]==0
