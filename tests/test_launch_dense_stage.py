"""The in-video host and the in-video reading lane must refer to one real recording."""
import pytest
from keepframe.launch.dense_stage import schedule_dense


def setup():
    ctl=[.17,.41,.23,.08]
    res=[.52,.64,.19,.06]
    h=[.21,.14,.24,.05]
    fixture={"rect":ctl,"control_group_rect":ctl,"result_rect":res}
    ctx={"role":"dense-context","viewport":[.1,.25,.8,.35],"crop":[.1,.12,.8,.7],
         "protected_rect":[.12,.15,.68,.57],"protected_regions":[ctl,res]}
    lane=[.12,.72,.76,.16]
    def pane(kind,r,label,i):
        return {"role":kind,"label_text":label,"native_rect":r,"viewport":lane,"crop":r,
                "protected_rect":r,"label_index":i}
    captured={"views":[ctx],"basis":"recorded_source","layout":"stack","frame_box":[.05,.08,.90,.84],
              "action_views":[pane("action",ctl,"Send estimate",0)],
              "outcome_views":[pane("outcome",res,"Sent at noon",1)],
              "read_box":lane,"labels":[{"phase":"action","rect":ctl,"text":"Send estimate"},
                                        {"phase":"outcome","rect":res,"text":"Sent at noon"}],
              "predicted_before":[False,False],"predicted_after":[True,True]}
    return captured,fixture


def test_phase_column_keeps_full_original_context_through_ready_and_close():
    plan,focus=setup()
    ret=schedule_dense(plan,focus,begin=.2,action=1.6,result=1.8,tail=2.35,length=2.7,fps=30,close=True)
    h,base,detail,inspection,dur,hold=ret
    assert h["embedded"] and h["result_in_place"]
    assert h["action_lenses"][0]["role"]=="host-action-lens-0"
    assert h["action_lenses"][0]["crop"]==focus["rect"]
    assert not h.get("heading_text")
    assert {s["role"] for s in h["proof_views"]}=={"control","result","context"}
    assert inspection["retain_native_stage"] and inspection["open_s"]>=1.6
    assert dur-inspection["settle_s"]>=1.05 and hold<=.9
    assert detail["viewport"]==base["viewport"]==plan["views"][0]["viewport"]
    assert detail["side_read_box"]==plan["read_box"]


def test_heading_strip_is_mandatory_proof_not_an_unchecked_decoration():
    plan,focus=setup()
    title={"role":"dense-heading","native_rect":[.20,.15,.2,.05],
           "crop":[.16,.14,.29,.07],"viewport":[.15,.11,.47,.08]}
    plan["views"].append(title)
    plan["heading"]={"text":"Pending orders","rect":title["native_rect"]}
    h,_,detail,*_=schedule_dense(plan,focus,begin=.2,action=1.6,result=1.8,tail=2.35,length=2.7,fps=30,close=True)
    assert h["heading_text"]=="Pending orders"
    assert any(p["role"]=="host-heading" for p in h["proof_views"])
    assert h["fixed_heading"] and detail["heading_view"]["crop"]==title["crop"]


@pytest.mark.parametrize("problem",["short_pre","short_post","unverified","occluded"])
def test_no_promise_of_a_read_without_the_time_or_source_to_deliver_it(problem):
    plan,focus=setup()
    if problem=="unverified":plan["predicted_after"]=[True,False]
    if problem=="occluded":plan["read_box"]=plan["views"][0]["viewport"]
    assert not schedule_dense(plan,focus,begin=1.2 if problem=="short_pre" else .2,action=1.6,result=1.8,
                              tail=1.98 if problem=="short_post" else 2.35,length=2.7,fps=30,close=True)
