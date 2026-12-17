"""Two steps in one real native surface can retain a visual landmark."""
from copy import deepcopy

import pytest

from keepframe.launch.shared_stage import plan_landmarks, link_shared_stage
from keepframe.launch.proof_layout import _contains


def menu_pair():
    clip={"w":1280,"h":800,"frames":["0","1"],"frame_times_s":[0.,4.]}
    base={"role":"result","viewport":[.065,.15,.87,.52],"crop":[.15,.10,.50,.85]}
    anchor=[.26,.42,.22,.14]
    control=[.17,.74,.13,.075]
    result=[.50,.185,.12,.05]
    focus={"rect":[.2,.76,.09,.04],"control_group_rect":control,"result_rect":result,
           "critical_text":[{"text":"Three","phase":"action","rect":[.22,.76,.05,.04]},
                            {"text":"3 panels","phase":"outcome","rect":[.51,.192,.10,.04]}]}
    a={"template":"ui_clip","id":"edit","dur":3.5,"sequence":{"group":"group","index":1},
       "params":{"clip":clip,"direction":{"play_in_s":.2,"play_out_s":2.8,"action_s":2.,
                      "result_sample_s":2.2,"copy_plan":{"action":"native","outcome":"native"},
                      "paired_panels":[{"role":"control"},{"role":"result"}]},
                 "demo":{"focus":focus}}}
    b={"template":"ui_clip","id":"inspect","in":"cut","sequence":{"group":"group","index":2},
       "params":{"clip":clip,"direction":{"play_in_s":3.4,"action_s":4.9,
          "host_context":{"embedded":True,"views":[base],
               "heading_native_rect":[.17,.155,.18,.04],"heading_text":"Window arrangement"},
          "present_frame":base,"native_entry_cut":{"reason":"native_reframe_too_fast"}},
         "demo":{"focus":{"rect":[.47,.74,.14,.075],"related_result_rects":[[.17,.86,.1,.04], anchor]}}}}
    return a,b


def test_landmarks_fit_original_footprints_and_preserve_continuity():
    a,b=menu_pair()
    stage=plan_landmarks(a,b,[360,640],stable=lambda *_:True,registered=lambda *_:True,readable=lambda *_:True)
    assert stage and len(stage["views"])==3
    base,control,result=stage["views"]
    assert base["crop"]==b["params"]["direction"]["present_frame"]["crop"]
    assert base["viewport"]==b["params"]["direction"]["present_frame"]["viewport"]
    assert base["protected_rect"]==b["params"]["demo"]["focus"]["related_result_rects"][1]
    for view in (control,result):
        assert _contains(view["viewport"],view["rest_viewport"])
        assert _contains(base["viewport"],view["viewport"])
        assert view["viewport"][2]>view["rest_viewport"][2]
        assert view["viewport"][2]*360/(view["viewport"][3]*640)==pytest.approx(
            view["crop"][2]*1280/(view["crop"][3]*800))


@pytest.mark.parametrize("fault",["no_heading","no_label","no_anchor","cut","opaque","slide","unknown","other_asset","sibling","hidden"])
def test_missing_or_contested_context_retains_honest_cut(fault):
    a,b=menu_pair()
    if fault=="no_heading":b["params"]["direction"]["host_context"].pop("heading_text")
    if fault=="no_label":a["params"]["demo"]["focus"]["critical_text"].pop()
    if fault=="no_anchor":b["params"]["demo"]["focus"]["related_result_rects"]=[]
    if fault=="cut":b["in"]="fade"
    if fault=="opaque":b["params"]["direction"]["host_context"]["embedded"]=False
    if fault=="other_asset":b["params"]["clip"]={"frames":["other"]}
    if fault=="sibling":b["params"]["demo"]["focus"]["rect"]=[.31,.73,.15,.08]
    original=deepcopy((a,b))
    stage=plan_landmarks(a,b,[360,640],stable=lambda *_:fault!="unknown",registered=lambda *_:fault!="slide",readable=lambda *_:fault!="hidden")
    assert stage is None and original==(a,b)


def test_link_is_transactional_and_respects_a_measured_nonmatch(monkeypatch):
    import keepframe.launch.shared_stage as module
    a,b=menu_pair()
    original=deepcopy([a,b])
    monkeypatch.setattr(module,"plan_landmarks",lambda *_:None)
    link_shared_stage([a,b],[360,640])
    assert [a,b]==original
    monkeypatch.setattr(module,"plan_landmarks",lambda *_:{"views":[],"basis":"verified_registration"})
    link_shared_stage([a,b],[360,640])
    assert "paired_panels" not in a["params"]["direction"]
    assert a["params"]["direction"]["coherent_proof"]["basis"]=="verified_registration"
    assert "native_entry_cut" not in b["params"]["direction"]


def test_landmark_may_change_its_contents_but_may_not_slide_or_be_replaced():
    import numpy as np, cv2
    from keepframe.launch.shared_stage import _registered

    base=np.full((128,196,3),235,np.uint8)
    for xy in ((25,44),(104,92),(84,48),(140,32)):
        cv2.circle(base,xy,11,(170,60,25),-1)
    new=base.copy()
    cv2.putText(new,"A",(20,49),cv2.FONT_HERSHEY_SIMPLEX,.4,(253,253,253))
    assert _registered(base,new)
    assert not _registered(base,np.roll(new,4,axis=1))
    assert not _registered(base,np.full_like(new,235))
    assert not _registered(np.zeros_like(base),np.zeros_like(base))
    assert not _registered(None,new)


def guided_pair():
    a,b=menu_pair()
    d=b["params"]["direction"]
    d.update(action_s=4.9,result_sample_s=5.2,entry_hold_s=.2,
             detail={"start_s":2.,"motion_from_s":2.,"context_fade_from_s":2.},
             play_in_s=3.7,play_out_s=5.75,end_hold_s=.10,
             copy_plan={"action":"native","outcome":"native"})
    d["host_context"]["action_lenses"]=[{"rest_viewport":[.66,.52,.11,.04],
        "viewport":[.44,.50,.36,.08],"label_text":"Arrange all panels","crop":[.4,.73,.16,.07]}]
    b['params']['demo']['in_s']=3.2
    b['dur']=2.35
    proposal={"views":[d["present_frame"],
      {"role":"control","viewport":[.07,.50,.35,.08],"rest_viewport":[.09,.5,.15,.05]},
      {"role":"result","viewport":[.59,.20,.27,.08],"rest_viewport":[.64,.2,.20,.04]}]}
    return a,b,proposal


def test_handoff_gives_back_only_verified_setup_then_keeps_the_press_size():
    from keepframe.launch.shared_stage import direct_transfer
    a,b,proof=guided_pair()
    original=deepcopy(b)
    assert direct_transfer(a,b,proof,30,stable=lambda *_:True)
    d=b['params']['direction']
    assert d['play_in_s']==3.2 and d.get('entry_hold_s',0)==0
    lens=d['host_context']['action_lenses'][0]
    assert d['registered_transfer']['until_s'] < lens['unmasked_s'] < lens['expand_s']
    assert lens['expanded_s']+1.05 <= d['action_s'] < lens['rest_s'] <= d['result_sample_s']
    assert d['play_out_s']==original['params']['direction']['play_out_s']
    assert b['dur']-d['detail']['start_s']==pytest.approx(.35,abs=1/30)
    assert original['params']['demo']==b['params']['demo']


@pytest.mark.parametrize("fault",["competing","short","missing","crosses","changed"])
def test_unsafe_motion_is_not_implied_by_a_shared_landmark(fault):
    from keepframe.launch.shared_stage import direct_transfer
    a,b,proof=guided_pair()
    d=b["params"]["direction"]
    if fault=="competing": d["native_inspection"]={"views":[{}]}
    if fault=="short": b["params"]["demo"]["in_s"]=3.69
    if fault=="missing": d["host_context"]["action_lenses"]=[]
    if fault=="crosses": d["host_context"]["action_lenses"][0]["viewport"]=[.17,.49,.74,.09]
    original=deepcopy(b)
    assert not direct_transfer(a,b,proof,30,stable=lambda *_:fault!="changed")
    assert original==b
