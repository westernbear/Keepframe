from __future__ import annotations

import copy

import pytest

from keepframe.launch.witness import clean_demo_edit


def witness():
    return {"in_s": .25, "out_s": 4.8, "action": "Show results",
            "outcome": "Result ready", "outcome_at_s": 2.5, "focus": {
                "at_s": 1.9, "rect": [.65,.10,.20,.045],
                "control_group_rect": [.60,.08,.34,.085],
                "result_rect": [.35,.43,.55,.40],
                "host_panel": {"heading_text":"Report generation",
                    "heading_rect":[.35,.08,.19,.055],"surface_rect":[.35,.20,.55,.21]},
            },
            "intermediate_states":[{
                "text":"Preparing report", "in_s":2.06, "out_s":2.20,
                "rect":[.50,.33,.22,.050],
            }]}


def test_context_and_temporary_native_input_consequence_are_kept_separate_from_ready():
    value=clean_demo_edit(witness(),5.)
    assert value["focus"]["host_panel"]["heading_text"]=="Report generation"
    assert value["intermediate_states"][0]["text"]=="Preparing report"
    assert value["intermediate_states"][0]["out_s"]<value["outcome_at_s"]
    assert value["outcome"]=="Result ready"


@pytest.mark.parametrize("patch",[
    {"in_s":1.70}, # before observed input
    {"out_s":2.65}, # extends past confirmed ready result
    {"out_s":2.04}, # reversed
    {"rect":[.98,.92,.08,.075]}, # outside original footage
])
def test_intermediate_requires_in_bounds_authored_source_after_input_and_before_result(patch):
    spec=witness()
    spec["intermediate_states"][0].update(patch)
    with pytest.raises(ValueError,match="temporary|intermediate"):
        clean_demo_edit(spec,5.)


def test_complete_host_title_and_surface_are_independent_source_regions():
    spec=witness()
    wrong=copy.deepcopy(spec)
    wrong["focus"]["host_panel"]["heading_rect"]=wrong["focus"]["control_group_rect"]
    with pytest.raises(ValueError,match="host"):
        clean_demo_edit(wrong,5.)
    wrong=copy.deepcopy(spec)
    wrong["focus"]["host_panel"]["surface_rect"]=[.64,.10,.25,.25]
    with pytest.raises(ValueError,match="host"):
        clean_demo_edit(wrong,5.)


def test_one_native_temporary_frame_is_retained_only_when_independently_marked():
    from keepframe.launch.source_phase import retain_intermediate_indices

    s=witness()
    s["intermediate_states"][0].update(in_s=2.06667,out_s=2.10000)
    baseline=list(range(0,150,5))
    picks=retain_intermediate_indices(baseline,150,30.,s)
    assert len(picks)==len(baseline)==len(set(picks))
    assert picks[0]==0 and picks[-1]==145
    assert 62 in picks
    bad=witness()
    bad["intermediate_states"][0].update(in_s=2.7,out_s=2.8)
    assert retain_intermediate_indices(baseline,150,30.,bad)==baseline


def test_observed_temporary_native_phase_never_becomes_the_ready_source_sample():
    from keepframe.launch.source_phase import observed_intermediate

    s=witness()["intermediate_states"]
    clip={"frame_times_s":[0.,2.03,2.10,2.50],"frames":["0","a","b","ready"]}
    def read(path,mark):
        return ("Preparing report",94.) if path!="ready" else ("Result ready",95.)
    result=observed_intermediate(clip,s,reader=read)
    assert result[0]["source_status"]=="observed_in_source"
    assert result[0]["source_indices"]==[2]
    assert "outcome_at_s" not in result[0]
    mismatch=observed_intermediate(clip,s,reader=lambda _p,_r:("Result ready",98.))
    assert mismatch[0]["source_status"]=="label_not_verified_in_source"
    unsampled=observed_intermediate(
        {"frame_times_s":[0.,2.03,2.50],"frames":["0","a","ready"]},s,reader=read,
    )
    assert unsampled[0]["source_status"]=="no_sample_in_temporary_interval"


@pytest.mark.parametrize("size",[(960,540),(640,640),(540,960)])
def test_host_handoff_fit_keeps_header_full_controls_original_surface_and_result(size):
    from keepframe.launch.host_panel import layout_host_panel

    spec=witness()["focus"]
    result=layout_host_panel(size,(1280,800),spec["host_panel"],spec["control_group_rect"],
                             spec["result_rect"],title_glyph_px=20)
    assert result
    panes={p["role"]:p for p in result["views"]}
    assert set(panes)=={"host-heading","control","host-surface","result"}
    assert panes["control"]["crop"]==spec["control_group_rect"]
    assert panes["result"]["crop"]==spec["result_rect"]
    assert all(pane["viewport"][0] >= .05 and pane["viewport"][1] >= .10 and
               pane["viewport"][0]+pane["viewport"][2] <= .95 and
               pane["viewport"][1]+pane["viewport"][3] <= .90 for pane in panes.values())


def test_host_handoff_does_not_propose_a_tiny_source_title_or_unrelated_view():
    from keepframe.launch.host_panel import layout_host_panel

    spec=witness()["focus"]
    assert layout_host_panel((960,540),(1280,800),spec["host_panel"],spec["control_group_rect"],
                              spec["result_rect"],title_glyph_px=3) is None
    unrelated = {**spec["host_panel"],"surface_rect":[.59,.06,.35,.20]}
    assert layout_host_panel((960,540),(1280,800),unrelated,spec["control_group_rect"],
                             spec["result_rect"],title_glyph_px=18) is None


def test_host_candidate_requires_the_action_label_to_stay_in_the_actual_same_location(monkeypatch):
    import numpy as np

    from keepframe.launch.host_panel import plan_host_panel
    from keepframe.launch import host_panel

    focus=witness()["focus"]
    focus["critical_text"]=[{"phase":"action","text":"Show results","rect":[.67,.10,.15,.037]}]
    first=np.full((800,1280,3),170,np.uint8)
    ready=first.copy()
    monkeypatch.setattr(host_panel,"native_copy_forecast",lambda *args:True)
    def get(frame,rect,text,limit):
        if text=="Show results":
            x=.72 if frame is ready else .68
            return ([x,.105,.084,.024],18)
        return ([.37,.091,.152,.032],19)
    assert plan_host_panel({"w":1280,"h":800},(960,540),focus,first,first,first,locate=get)
    assert plan_host_panel({"w":1280,"h":800},(960,540),focus,first,first,ready,locate=get) is None
