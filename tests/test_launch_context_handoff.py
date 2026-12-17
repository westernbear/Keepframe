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


@pytest.mark.parametrize("size",[(960,540),(640,640),(540,960)])
def test_a_native_surface_updated_in_place_uses_one_registered_image_plane(size):
    from keepframe.launch.host_panel import layout_host_panel

    f=witness()["focus"]
    owner={**f["host_panel"],"surface_rect":f["result_rect"]}
    p=layout_host_panel(size,(1280,800),owner,f["control_group_rect"],f["result_rect"],title_glyph_px=20)
    assert p and p["result_in_place"] is True
    display=[v for v in p["views"] if v["role"] in {"result","host-surface"}]
    assert len(display)==1
    assert display[0]["role"]=="result"
    assert display[0]["protected_rect"]==f["result_rect"]
    assert display[0]["visible_before_ready"] is True


def test_partially_overlapping_approved_regions_do_not_fake_an_in_place_update():
    from keepframe.launch.host_panel import layout_host_panel

    f=witness()["focus"]
    overlap={**f["host_panel"],"surface_rect":[.30,.43,.55,.40]}
    assert layout_host_panel((960,540),(1280,800),overlap,f["control_group_rect"],f["result_rect"],
                             title_glyph_px=20) is None


def test_native_ready_value_can_get_its_own_read_area_without_covering_the_product():
    import numpy as np

    from keepframe.launch.host_panel import plan_inplace_footer
    focus=witness()["focus"]
    focus["host_panel"]["surface_rect"]=focus["result_rect"]
    label={"phase":"outcome","text":"Result ready","rect":[.55,.55,.18,.052]}
    focus["critical_text"]=[label]
    image=np.full((800,1280,3),190,np.uint8)
    def locate(frame,rect,text,limit):
        return ([.575,.565,.12,.027],17)
    def accepts(label,source,panes,size):
        return bool(panes and panes[0]["role"]=="in-place-native-ready-0")
    plan=plan_inplace_footer({"w":1280,"h":800},(960,540),focus,image,image,
                             accepts_layout=lambda p:True,locate=locate,readable=accepts,title_glyph=20)
    assert plan and plan["result_in_place"]
    native=plan["ready_lenses"]["views"]
    assert len(native)==1 and native[0]["native_rect"][0]>.55
    body=next(i for i in plan["views"] if i["role"]=="result")
    assert body["viewport"][1]+body["viewport"][3]<native[0]["viewport"][1]
    assert native[0]["label_index"]==0


def test_footer_refuses_a_native_phrase_that_does_not_persist_in_the_ready_state():
    from keepframe.launch.host_panel import plan_inplace_footer

    focus=witness()["focus"]
    focus["host_panel"]["surface_rect"]=focus["result_rect"]
    focus["critical_text"]=[{"phase":"outcome","text":"Temporary loading","rect":[.55,.55,.18,.052]}]
    before,after=object(),object()
    def locate(frame,rect,text,limit):
        return ([.56,.56,.10,.025],17) if frame is before else None
    assert plan_inplace_footer({"w":1280,"h":800},(960,540),focus,before,after,
        accepts_layout=lambda p:True,locate=locate,readable=lambda *args:True,title_glyph=20) is None


def test_native_panel_pixel_proof_registers_fractional_image_plane_without_accepting_old_pixels():
    import cv2
    import numpy as np

    from keepframe.launch.verify import _subpixel_native_error

    native=np.full((68,120,3),35,np.uint8)
    cv2.rectangle(native,(12,8),(109,60),(230,230,235),-1)
    cv2.putText(native,"213 ready",(16,42),cv2.FONT_HERSHEY_SIMPLEX,.65,(17,66,130),2)
    plane=[3.33,6.37,153.33,91.37]
    box=[20,20,141,77]
    true=np.zeros((100,160,3),np.uint8)
    # warpAffine expresses source -> exact measured DOM plane, independently
    # from proof's inverse raster mapping implementation.
    scale=1.25
    matrix=np.float32([[scale,0.,plane[0]+scale/2-.5],[0.,scale,plane[1]+scale/2-.5]])
    true[:]=cv2.warpAffine(native,matrix,(160,100),flags=cv2.INTER_LINEAR)
    substitute=np.full_like(true,40)
    assert _subpixel_native_error(true,box,plane,native)<2.
    assert _subpixel_native_error(substitute,box,plane,native)>15.


def _embedded_witness():
    s=witness()
    f=s["focus"]
    f["result_rect"]=[.32,.05,.65,.85]
    f["host_panel"]["surface_rect"]=f["result_rect"]
    return s


def test_entire_native_host_can_contain_its_title_controls_and_original_result():
    s=_embedded_witness()
    value=clean_demo_edit(s,5.)
    f=value["focus"]
    assert f["host_panel"]["relation"]=="embedded_in_result"
    assert f["host_panel"]["surface_rect"]==f["result_rect"]
    assert f["control_group_rect"]==s["focus"]["control_group_rect"]


def test_uncertain_enclosing_host_does_not_admit_unrelated_heading_or_crossing_tag():
    bad_title=_embedded_witness()
    bad_title["focus"]["host_panel"]["heading_rect"]=[.01,.12,.10,.05]
    with pytest.raises(ValueError,match="host"):
        clean_demo_edit(bad_title,5.)
    bad_region=_embedded_witness()
    bad_region["focus"]["host_panel"]["surface_rect"]=[.88,.87,.10,.06]
    with pytest.raises(ValueError,match="host"):
        clean_demo_edit(bad_region,5.)


def test_embedded_host_is_one_source_plane_and_preserves_needed_bounds():
    from keepframe.launch.host_panel import layout_host_panel

    f=_embedded_witness()["focus"]
    p=layout_host_panel((540,960),(1280,800),f["host_panel"],f["control_group_rect"],f["result_rect"],
                        title_glyph_px=19)
    assert p and p["result_in_place"] and p["embedded"]
    assert len(p["views"])==1 and p["views"][0]["crop"]==f["result_rect"]
    assert [i["role"] for i in p["proof_views"]]==["host-heading","control","result"]


def test_small_original_update_cannot_be_hidden_by_an_unchanged_large_surface():
    import numpy as np

    from keepframe.launch.verify import native_change_agreement

    before=np.full((160,320,3),35,np.uint8)
    after=before.copy()
    after[37:53,70:135]=(14,160,215)  # 2% real witness, average error i.e. below 12
    assert float(np.abs(after.astype(float)-before).mean())<12.
    get=native_change_agreement(before,after,after.copy())
    reject=native_change_agreement(before,after,before.copy())
    assert get["ok"] and get["changed_fraction"]<.035
    assert not reject["ok"]
    assert reject["error_to_before"] < reject["error_to_ready"]


def test_an_encoded_update_in_one_region_does_not_hide_the_old_state_in_another():
    import numpy as np

    from keepframe.launch.verify import native_change_agreement

    before=np.full((180,300,3),60,np.uint8)
    after=before.copy()
    after[30:53,30:110]=(20,177,235)
    after[132:150,221:269]=(194,22,122)
    partial=after.copy()
    partial[132:150,221:269]=before[132:150,221:269]
    assert native_change_agreement(before,after,after.copy())["ok"]
    assert not native_change_agreement(before,after,partial)["ok"]


def test_embedded_action_reading_area_leaves_the_whole_native_host_visible():
    from keepframe.launch.host_panel import layout_embedded_action_lane,layout_host_panel

    f=_embedded_witness()["focus"]
    layout=layout_host_panel((540,960),(1280,800),f["host_panel"],f["control_group_rect"],f["result_rect"],
                             title_glyph_px=19)
    measured={"phase":"action","text":"Show results","rect":[.67,.105,.12,.028],"glyph":14}
    native=layout_embedded_action_lane((540,960),(1280,800),layout,[measured])
    assert native
    active=native[0]
    assert active["protected_rect"]==measured["rect"]
    body=layout["views"][0]["viewport"]
    assert body[1]+body[3]<active["viewport"][1]
    assert not layout_embedded_action_lane((540,960),(1280,800),layout,[{**measured,"glyph":3}])


def test_embedded_host_checks_native_heading_as_content_at_both_phase_apertures(monkeypatch):
    import numpy as np
    from keepframe.launch import readability, witness
    from keepframe.launch.verify import _encoded_embedded_heading

    frame=np.zeros((90,160,3),np.uint8)
    class Clip:
        frame=0
        def set(self, _axis, index):
            self.frame=index
        def read(self):
            return True, frame + self.frame
    monkeypatch.setattr(witness,"_read_frame",lambda path: frame)
    def label(source, actual, expected, plane, aperture):
        assert expected["text"]=="Native heading"
        assert aperture==[12.4,16.7,81.1,29.5]  # physical whole visible aperture, not rounded interior
        return {"state":"readable" if actual[0,0,0]==3 else "unreadable"}
    monkeypatch.setattr(readability,"audit_native_label",label)
    row={"role":"host-heading","frame":3,"source_index":0, "native_rect":[.1,.2,.3,.06],
         "box":[13,17,81,29],"visible_aperture":[12.4,16.7,81.1,29.5],"plane":[0,0,160,90]}
    report=_encoded_embedded_heading(Clip(),{ "title":"Native heading","samples":[
        {**row,"phase":"before"},{**row,"phase":"after","frame":7}]},["unchanged source"])
    assert not report["ok"] and report["states"]=={"before":"readable","after":"unreadable"}


def test_native_ready_lens_starts_after_ready_and_does_not_pad_beyond_approved_hold():
    from keepframe.launch.host_panel import native_ready_timing

    budgets={"views":[{"label_index":0}]}
    labels=[{"text":"Ready with nine items"}]
    plan=native_ready_timing(budgets,labels,result_s=1.93,tail_s=2.48,duration_s=2.62,fps=30)
    assert plan and 1.93+.25<plan["open_s"]<plan["settle_s"]<plan["duration_s"]
    assert plan["duration_s"]-plan["settle_s"]>=plan["read_s"]
    assert 0<=plan["end_hold_s"]<=.90
    # A source window ending at readiness should not be padded into a pose.
    assert native_ready_timing(budgets,labels,result_s=1.93,tail_s=1.93,duration_s=2.23,fps=30) is None
