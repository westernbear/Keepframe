"""Complete native controls must remain available across an observed state change."""
import pytest

from keepframe.launch.witness import clean_demo_edit,direct_recorded_edit
from tests.test_launch_demo_evidence import demo  # noqa: F401 - pytest fixture

@pytest.mark.parametrize("invalid",[[-.01,.09,.53,.4],[.04,.13,.11,.18]])
def test_a_control_group_must_contain_the_observed_input(invalid):
    with pytest.raises(ValueError,match="control group"):
        clean_demo_edit({"outcome":"Selected","outcome_at_s":.75,
                         "focus":{"at_s":.35,"rect":[.2,.2,.1,.1],"result_rect":[.17,.52,.23,.16],
                                  "control_group_rect":invalid}},1.)

def _scene(demo, group):
    _,b,shot=demo
    b["size"]=[360,640]
    shot["params"]["clip"]["frame_times_s"]=[0,.35,.75]
    shot["params"]["demo"].update({"action":"Choose an option","outcome":"Ready to review",
         "outcome_at_s":.75,"takeaway":"Make the next step clear","focus":{
         "at_s":.35,"rect":[.21,.25,.12,.09],"result_rect":[.17,.52,.23,.16],
         "control_group_rect":group}})
    b["shots"][-1]["params"]["compact"]=True
    direct_recorded_edit(b)
    return b,shot

@pytest.mark.browser
def test_compact_complete_panel_is_enlarged_without_losing_other_options(demo,tmp_path):
    from playwright.sync_api import sync_playwright
    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open
    group=[.10,.18,.37,.28]
    board,shot=_scene(demo,group)
    d=shot["params"]["direction"]
    detail=board["shots"][-1]["params"]["handoff"]["detail"]
    assert detail["view_mode"]=="fixed_control_panel"
    assert d["present_frame"]["viewport"]==detail["viewport"]
    assert d["present_frame"]["crop"]==detail["crop"]
    html=compose(board,tmp_path/"panel.html")
    with sync_playwright() as engine:
        browser,page=_open(engine,html,board["size"],gpu=False)
        observations=page.evaluate("""([shot,close,fps,check])=>[[shot.id,shot.start+.25],[shot.id,shot.start+.82],[close.id,close.start+.3]].map(([id,t])=>{
            window.__seek(t*fps);
            const root=document.getElementById(id), media=root.querySelector('.kf-demo-media');
            const image=media.querySelector('img:not([hidden])'),r=image.getBoundingClientRect(),v=media.getBoundingClientRect();
            const [x,y,w,h]=check;
            return [r.width,v.width,r.left+x*r.width>=v.left-1,r.top+y*r.height>=v.top-1,
              r.left+(x+w)*r.width<=v.right+1,r.top+(y+h)*r.height<=v.bottom+1];
        })""",[shot,board["shots"][-1],board["fps"],group])
        assert all(item[0]>=360*1.12 and all(item[2:]) for item in observations)
        assert observations[0][:2]==pytest.approx(observations[-1][:2],abs=.05)
        browser.close()

def test_non_fitting_control_group_keeps_wide_evidence_instead_of_truncating_it(demo):
    group=[.02,.04,.96,.9]
    board,shot=_scene(demo,group)
    d=shot["params"]["direction"]
    assert d["control_framing"]=="full_context_retained"
    assert "present_frame" not in d
    detail=board["shots"][-1]["params"]["handoff"]["detail"]
    assert detail["crop"]==[0.,0.,1.,1.]
    assert group in detail["protected_regions"]
