from __future__ import annotations

import pytest

from keepframe.launch import coherent_proof


def values():
    return [
        {"label_index": 0, "before": [.13, .46, .28, .033],
         "after": [.13, .46, .14, .033], "roi": [.10, .42, .38, .17], "glyph": 23},
        {"label_index": 1, "before": [.57, .48, .12, .034],
         "after": [.57, .48, .28, .034], "roi": [.53, .43, .39, .16], "glyph": 25},
    ]


def encloses(box, rect):
    return all(box[i] <= rect[i]+1e-7 and
               box[i]+box[i+2]+1e-7 >= rect[i]+rect[i+2] for i in range(2))


@pytest.mark.parametrize("size", [(960, 540), (640, 640), (540, 960)])
def test_control_and_both_pre_post_values_can_stay_in_one_legible_cluster(size):
    result=coherent_proof.fit_coherent_layout(size,(1440,810),[.16,.13,.33,.076],values())
    assert result
    control, *panes=result["views"]
    assert control["role"]=="coherent-control"
    assert encloses(control["crop"],[.16,.13,.33,.076])
    assert result["frame_box"]
    assert len(panes)==2
    for pane, value in zip(panes,values()):
        assert encloses(pane["crop"],value["before"])
        assert encloses(pane["crop"],value["after"])
        assert pane["forecast_glyph_css"]>=8.6
        assert encloses(result["frame_box"],pane["viewport"])
        x,y,w,h=pane["viewport"]
        a,b,c,d=pane["crop"]
        assert abs((w*size[0]/(c*1440))/(h*size[1]/(d*810))-1)<1e-5


def test_unreadable_or_unapproved_original_text_keeps_the_existing_director():
    difficult=values()
    difficult[0]["glyph"]=3
    assert coherent_proof.fit_coherent_layout((960,540),(1440,810),[.16,.13,.33,.076],difficult) is None
    outside=values()
    outside[0]["before"]=[.03,.46,.28,.033]
    assert coherent_proof.fit_coherent_layout((960,540),(1440,810),[.16,.13,.33,.076],outside) is None


def test_no_fabricated_fraction_when_control_or_rows_conflict():
    marked=values()
    marked[1]["before"]=[.15,.46,.1,.034]
    marked[1]["roi"]=[.10,.42,.81,.16]
    assert coherent_proof.fit_coherent_layout((960,540),(1440,810),[.16,.13,.33,.076],marked) is None


def test_selector_uses_only_stable_exact_glyphs_from_two_recorded_states():
    import numpy as np

    clip={"w":1440,"h":810}
    white=np.full((810,1440,3),165,np.uint8)
    after=white.copy()
    after[360:420,200:600]=30
    samples={"action":white,"early":white.copy(),"outcome":after,"outcome_hold":after.copy()}
    labels=[(0,{"phase":"outcome","text":"Added three chairs","rect":[.10,.42,.38,.17]}),
            (1,{"phase":"outcome","text":"Seats synchronized","rect":[.53,.43,.39,.16]})]

    def row(frame, rect, expected, limit):
        if frame is white:
            return ("Before item", [.13 if rect[0]<.2 else .57,.46,.15,.033], 23)
        return (expected,[.13 if rect[0]<.2 else .57,.46,.15,.033],23)

    plan=coherent_proof.plan_coherent(
        clip,(960,540),[.16,.13,.33,.076],[.16,.13,.09,.076],[.1,.42,.85,.175],
        labels,samples,inspect=row,
    )
    assert plan and plan["basis"]=="original_action_and_both_native_value_states"
    fixed=coherent_proof.plan_coherent(
        clip,(960,540),[.16,.13,.33,.076],[.16,.13,.09,.076],[.1,.42,.85,.175],
        labels,samples,inspect=lambda f,r,e,l: row(after,r,e,l) if e else None,
    )
    assert fixed is None
    drifting={**samples,"early":np.zeros_like(white)}
    assert coherent_proof.plan_coherent(
        clip,(960,540),[.16,.13,.33,.076],[.16,.13,.09,.076],[.1,.42,.85,.175],
        labels,drifting,inspect=row,
    ) is None


def test_encoded_coherent_sample_set_cannot_succeed_without_both_states(tmp_path):
    from keepframe.launch.verify import _encoded_coherent_proof

    # No video or source is needed to reject an incomplete evidence set.
    report=_encoded_coherent_proof(None,{"expected_samples":4,"samples":[],
         "geometry_error_px":0,"has_before_and_after":False},[])
    assert report["ok"] is False
    assert report["encoded_samples"]==0


def test_native_selection_can_change_paint_without_moving_the_control_geometry():
    import cv2
    import numpy as np

    def panel(active):
        a=np.full((240,480,3),(250,246,231),np.uint8)
        for j,label in enumerate(("Overview","Compare metrics","Export table")):
            y=18+j*72
            on=j==active
            color=(60,61,111) if on else (236,234,203)
            ink=(252,250,247) if on else (17,28,54)
            cv2.rectangle(a,(15,y),(460,y+62),color,-1)
            cv2.rectangle(a,(15,y),(460,y+62),ink,2)
            cv2.putText(a,label,(37,y+37),cv2.FONT_HERSHEY_SIMPLEX,.72,ink,2)
        return a
    before,after=panel(0),panel(1)
    full=[0.,0.,1.,1.]
    marked=[.031,.375,.93,.258]
    assert not coherent_proof._same_raster(before,after,full,fraction=.32)
    assert coherent_proof.same_control_geometry(before,after,full,marked)
    translated=cv2.warpAffine(after,np.float32([[1.,0.,24.],[0.,1.,14.]]),(480,240))
    assert not coherent_proof.same_control_geometry(before,translated,full,marked)
    assert not coherent_proof.same_control_geometry(before,np.zeros_like(before),full,marked)
