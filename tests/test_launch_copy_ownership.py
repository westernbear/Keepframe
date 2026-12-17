"""Semantic copy belongs to exactly one surface, only after source evidence."""
from copy import deepcopy
import json

import pytest

from keepframe.launch.focus_ownership import attached_action, compact_pair, plan_copy
from keepframe.launch.qc import words_needed


def annotated():
    return {
        "action":"Print invoice", "outcome":"Invoice ready", "takeaway":"Send your first invoice to the client",
        "focus":{"at_s":2.2,"rect":[.62,.62,.2,.08],"control_group_rect":[.19,.60,.66,.13],
                 "host_panel":{"heading_rect":[.15,.17,.15,.12]},
                 "related_action_rects":[[.2,.62,.15,.08]],
                 "related_result_rects":[[.15,.38,.4,.15]],
                 "critical_text":[{"text":"Print invoice","phase":"action","rect":[.64,.63,.16,.06]},
                                  {"text":"Invoice ready","phase":"outcome","rect":[.19,.78,.22,.07]}]}
    }


def host():
    rect=[.64,.63,.16,.06]
    lens={"role":"host-action-lens-0","protected_rect":rect,"label_text":"Print invoice",
          "crop":rect,"viewport":[.07,.82,.32,.075]}
    return {"embedded":True, "views":[{"crop":[.1,.1,.8,.8],"viewport":[.1,.15,.8,.5]}],
            "action_lenses":[lens],"anchored_action_labels":[{"text":"Print invoice","rect":rect,"phase":"action"}]}


def test_attached_action_contains_whole_button_releases_before_real_press():
    h=host()
    original=deepcopy(h)
    a=annotated()["focus"]
    result=attached_action(h,a,.5,30)
    assert h==original
    assert result and result["crop"]==a["rect"]
    assert result["rest_viewport"]==pytest.approx([.62,.475,.20,.05])
    x,y,w,b=result["viewport"]
    assert w==pytest.approx(.40) and b==pytest.approx(.10)
    assert .36<=x<=.62 and .82<=x+w<=.9+1e-8
    assert y<=.475 and y+b>=.525-1e-8
    assert result["rest_s"]<=a["at_s"]-2/30
    assert result["rest_s"]-.5-result["return_s"]>=.8


@pytest.mark.parametrize("case",["too_late","ambiguous","nonembedded","sibling","heading","unrelated","cropped"])
def test_unsafe_attachment_preserves_original_reading_lane(case):
    h=host()
    a=annotated()["focus"]
    if case=="ambiguous":
        h["action_lenses"]*=2
    if case=="nonembedded":
        h["embedded"]=False
    if case=="sibling":
        a["related_action_rects"]=[[.15,.62,.45,.08]]
    if case=="heading":
        a["host_panel"]["heading_rect"]=[.5,.59,.1,.1]
    if case=="unrelated":
        a["rect"]=[.2,.6,.2,.08]
    if case=="cropped":
        a["rect"]=[.60,.62,.36,.08]
    assert attached_action(h,a,2. if case=="too_late" else .5,30) is None


def test_only_phase_local_verified_exact_text_can_replace_copy():
    demo=annotated()
    views=host()["views"]
    frames={"action":1,"outcome":2,"outcome_hold":3}
    def plan(ok):
        return plan_copy(demo,frames,views,[640,1024],forecast=lambda _item,frame,*_:frame in ok)
    assert plan({1,2,3})=={"action":"native","outcome":"native"}
    assert plan({1,2})=={"action":"native","outcome":"editorial"}
    assert plan(set())=={"action":"editorial","outcome":"editorial"}
    demo["action"]="Print invoice now"
    demo["outcome"]="Print invoice"
    assert plan({1,2,3})=={"action":"editorial","outcome":"editorial"}
    demo["focus"]["critical_text"]=[]
    assert plan({1,2,3})=={"action":"editorial","outcome":"editorial"}


def test_pair_moves_only_vertically_preserving_source_and_preflight():
    panels=[{"crop":[.3,.1,.5,.28],"viewport":[.08,.09,.84,.2]},
            {"crop":[.3,.5,.5,.23],"viewport":[.08,.60,.84,.15]}]
    result=compact_pair(panels,[360,640])
    assert result[0]["viewport"][1]>.09
    top,base=(p["viewport"] for p in result)
    assert .026<base[1]-top[1]-top[3]<.07
    assert .45<=(base[1]+base[3]+top[1])/2<=.55
    for old,new in zip(panels,result):
        assert old["crop"]==new["crop"] and old["viewport"][2:]==new["viewport"][2:]
    assert compact_pair(panels,[640,360])==panels


def test_qc_counts_only_the_visible_phase_and_charges_the_terminal_read(tmp_path):
    demo=annotated()
    close={"id":"out","template":"logo","params":{"payoff":{"editor_takeaway":demo["takeaway"]},
           "handoff":{"detail":{"composition":"embedded_original_host"}}}}
    opening={"id":"ui","template":"ui_clip","params":{"demo":demo,"direction":{
        "host_context":host(),"copy_plan":{"action":"native","outcome":"editorial"}}}}
    page=tmp_path/"page.html"
    page.write_text("window.BOARD = "+json.dumps({"shots":[opening,close]})+";</script>")
    assert words_needed(page)[2]=={("ui","outcome"):2,("out","takeaway"):7}


def test_short_establishing_hold_is_bounded_and_does_not_replace_evidence():
    h=host()
    a=annotated()["focus"]
    a["at_s"]=1.6
    h["action_lenses"][0]["label_text"]="Send to printer"
    h["anchored_action_labels"][0]["text"]="Send to printer"
    a["critical_text"][0]["text"]="Send to printer"
    lens=attached_action(h,a,.4,30)
    assert 0<lens["entry_hold_s"]<=.25
    assert lens["entry_hold_s"]+lens["rest_s"]-.4-lens["return_s"]>=1.05-1e-8


def test_auto_orientation_can_share_a_readable_native_pair_without_losing_title():
    from keepframe.launch.focus_ownership import integrate_orientation, restore_orientation

    orient={"id":"intro","template":"title","role":"orient","params":{"text":"Make a receipt"}}
    direction={"play_in_s":.5,"action_s":2.7,"editorial_stage":{},
               "paired_panels":[{"viewport":[.07,.30,.86,.20]},{"viewport":[.07,.54,.86,.14]}],
               "copy_plan":{"action":"native","outcome":"native"}}
    ui={"id":"product","template":"ui_clip","params":{"direction":direction,"demo":annotated()}}
    b={"workflow":{"automatic_layout":True},"shots":[orient,ui],"size":[360,640]}
    integrate_orientation(b)
    assert len(b["shots"])==1 and direction["opening"]["text"]=="Make a receipt"
    assert direction["opening"]["end_s"]<2.7
    assert direction["editorial_stage"]["lockup"]["box"][1]<.3
    restore_orientation(b)
    assert b["shots"]==[orient,ui]
    restore_orientation(b)
    assert b["shots"]==[orient,ui]
    for fallback in [{"action_s":.8},{"copy_plan":{"action":"editorial"}},{"opening":{"text":"Reviewed intro"}}]:
        d={**direction,**fallback}
        if "opening" not in fallback:
            d.pop("opening",None)
        ui["params"]["direction"]=d
        integrate_orientation(b)
        assert b["shots"]==[orient,ui]
    b["workflow"]["automatic_layout"]=False
    ui["params"]["direction"]={k:v for k,v in direction.items() if k!="opening"}
    integrate_orientation(b)
    assert b["shots"]==[orient,ui]


def test_expanded_view_uses_an_integer_native_image_plane_and_true_aspect():
    from keepframe.launch.focus_ownership import register_lens

    source = (1360, 850)
    canvas = (360, 640)
    lens = {"crop":[.4,.65,.21,.07],"viewport":[.391,.52,.62,.072]}
    snapped = register_lens(lens, source, canvas, [.06,.1,.88,.64])
    assert snapped is None  # admission must not move an offscreen request into frame
    lens["viewport"] = [.227,.52,.62,.07265625]
    snapped = register_lens(lens, source, canvas, [.06,.1,.88,.64])
    x,y,w,h=snapped
    a,b,c,d=lens["crop"]
    sw,sh=canvas[0]*w/c,canvas[1]*h/d
    assert sw/sh==pytest.approx(source[0]/source[1])
    for value in (sw, sh, x*canvas[0]-a*sw,y*canvas[1]-b*sh):
        assert value==pytest.approx(round(value))


def test_audit_observes_real_viewport_not_integer_text_intersection(monkeypatch):
    import numpy as np
    from keepframe.launch import readability, witness

    demo = annotated()
    demo["focus"]["critical_text"] = demo["focus"]["critical_text"][:1]
    demo["outcome_at_s"] = 2.6
    p={"demo":demo,"clip":{"frames":["local"],"frame_times_s":[1.]},
       "direction":{"host_context":{**host(),"heading_text":"Print","heading_native_rect":[.1,.15,.2,.1]},
                    "action_s":2.2,"play_in_s":.5}}
    board={"shots":[{"id":"a","params":p}]}
    sample={"role":"host-action-lens-0","label_text":"Print invoice","frame":3,
            "phase":"reading","source_index":0,"plane":[0,0,320,320],"box":[205,202,256,220],
            "visible_aperture":[186,194,270,235]}
    class Video:
        def __init__(self,*args): pass
        def set(self,*args): pass
        def read(self): return True,np.zeros((320,320,3),np.uint8)
        def release(self): pass
    monkeypatch.setattr(readability.cv2,"VideoCapture",Video)
    monkeypatch.setattr(witness,"_read_frame",lambda uri: np.zeros((320,320,3),np.uint8))
    monkeypatch.setattr(readability,"_read_words",lambda pixels: ("Print invoice",96))
    proof=[{"shot_id":"a","samples":[],"native_host_context":{"samples":[sample]}}]
    result=readability.audit_labels("example.mp4",board,proof)
    assert result["labels"][0]["state"]=="readable"
    sample["visible_aperture"]=[232,194,270,235]
    assert readability.audit_labels("example.mp4",board,proof)["labels"][0]["state"]=="cropped"


def test_only_a_scheduled_and_contained_original_result_can_own_the_read():
    d=annotated()
    frames={"action":1,"outcome":2,"outcome_hold":3}
    lens={"role":"result","label_index":1,"native_rect":[.195,.79,.21,.05],
          "crop":[.192,.785,.22,.06],"viewport":[.25,.84,.42,.065]}
    def choose(candidate,ok=(1,2,3)):
        return plan_copy(d,frames,host()["views"],[360,640],outcome_lenses=[candidate],
            forecast=lambda item,frame,views,size:frame in ok and item["rect"]==candidate["native_rect"] and candidate in views)
    assert choose(lens)=={"action":"editorial","outcome":"native"}
    assert choose(lens,(1,2))["outcome"]=="editorial"
    assert choose({**lens,"label_index":0})["outcome"]=="editorial"
    assert choose({**lens,"native_rect":[.24,.82,.31,.08]})["outcome"]=="editorial"


@pytest.mark.parametrize(("visual","caption"),[("Up 7%","Up 7"),("Credit -50","Credit 50"),("Free €3","Free $3")])
def test_numbers_and_units_are_not_copy_equivalents(visual,caption):
    d=annotated()
    d["outcome"]=caption
    d["focus"]["critical_text"][1]["text"]=visual
    assert plan_copy(d,{"action":1,"outcome":2,"outcome_hold":3},host()["views"],[360,640],
                     forecast=lambda *_:True)["outcome"]=="editorial"
