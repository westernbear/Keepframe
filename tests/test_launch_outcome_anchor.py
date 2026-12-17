from copy import deepcopy

import pytest

from keepframe.launch.witness import clean_demo_edit, direct_recorded_edit
from tests.test_launch_demo_evidence import demo  # noqa: F401 - pytest fixture


def test_an_explicit_result_location_is_protected_and_inherited(demo):
    _, board, shot = demo
    shot["params"]["clip"]["frame_times_s"] = [0.0, .35, .75]
    shot["params"]["demo"].update(
        focus={"at_s": .35, "rect": [.67,.42,.25,.16], "result_rect": [.04,.68,.23,.12]},
        action="Review", outcome="Approved", outcome_at_s=.75, takeaway="Clear sign-off",
    )
    close = board["shots"][-1]
    close["params"]["compact"] = True
    direct_recorded_edit(board)
    x,y,w,h = shot["params"]["direction"]["keep_rect"]
    assert x <= .04 and x+w >= .27 and y <= .68 and y+h >= .80
    result = close["params"]["handoff"]["result_rect"]
    assert result == [.04,.68,.23,.12]


@pytest.mark.parametrize("rect", [[.9, .1, .2,.2], [.1,.1,0,.1], [.1,.1,.1,None]])
def test_result_anchor_must_be_inside_the_same_source(rect):
    with pytest.raises(ValueError, match="result"):
        clean_demo_edit({"outcome":"Approved","outcome_at_s":.8,
           "focus":{"at_s":.4,"rect":[.6,.6,.2,.2],"result_rect":rect}},1.)


@pytest.mark.browser
def test_bridging_line_starts_at_real_result_region_when_approved(demo,tmp_path):
    from playwright.sync_api import sync_playwright
    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open
    _, board, shot = demo
    shot["params"]["clip"]["frame_times_s"] = [0., .35, .75]
    shot["params"]["demo"].update(focus={"at_s":.35,"rect":[.67,.42,.25,.16],
           "result_rect":[.04,.68,.23,.12]},outcome="Approved",outcome_at_s=.75)
    close=board["shots"][-1]
    close["params"]["compact"]=True
    direct_recorded_edit(board)
    page_file=compose(board,tmp_path/"anchor.html")
    with sync_playwright() as p:
        browser, page = _open(p,page_file,board["size"],gpu=False)
        bounds=page.evaluate("""([frame,id])=>{
            window.__seek(frame);
            const a=document.getElementById(id), card=a.querySelector('.kf-witness-carry').getBoundingClientRect();
            const line=a.querySelector('.kf-handoff-trace').getBoundingClientRect();
            return [(line.left-card.left)/card.width,(line.top-card.top)/card.height,line.width/card.width];
        }""",[(close["start"]+.017)*board["fps"],close["id"]])
        assert bounds == pytest.approx([.04,.68,.23],abs=.025)
        browser.close()


@pytest.mark.browser
@pytest.mark.parametrize("size", [(640,360), (360,640), (480,480)])
def test_approved_detail_has_the_same_crop_into_close_and_stays_bigger(demo, tmp_path, size):
    from playwright.sync_api import sync_playwright
    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open
    _, board, shot = demo
    board["size"] = list(size)
    shot["params"]["clip"]["frame_times_s"] = [0., .35, .75]
    shot["params"]["demo"].update(
        focus={"at_s":.35,"rect":[.67,.42,.25,.16], "result_rect":[.04,.62,.45,.24]},
        action="Review", outcome="Approved", outcome_at_s=.75, takeaway="Clear sign-off",
    )
    close=board["shots"][-1]
    close["params"]["compact"]=True
    direct_recorded_edit(board)
    assert close["params"]["handoff"]["detail"] == shot["params"]["direction"]["detail"]
    page_file=compose(board,tmp_path/"continuous.html")
    with sync_playwright() as p:
        browser, page = _open(p,page_file,size,gpu=False)
        before, result, early, late = page.evaluate("""([fps,lead,out,id,closure])=>{
            const selector='.kf-demo-media img:not([hidden])';
            const box = el => [el.x,el.y,el.width,el.height];
            function inspect(s,i,media,view) {
                window.__seek(s*fps);
                const root=document.getElementById(i), n=root.querySelector(media);
                return {src:n.getAttribute('src'), opacity:+getComputedStyle(n).opacity,
                       img:box(n.getBoundingClientRect()), view:box(root.querySelector(view).getBoundingClientRect())};
            }
            return [inspect(lead+.08,id,selector,'.kf-demo-media'),
                    inspect(out-.08,id,selector,'.kf-demo-media'),
                    inspect(out+.08,closure,'img[data-witness-handoff]','.kf-witness-carry'),
                    inspect(out+.80,closure,'img[data-witness-handoff]','.kf-witness-carry')];
        }""",[board["fps"],shot["start"],close["start"],shot["id"],close["id"]])
        assert result["src"] == early["src"] == late["src"]
        assert early["opacity"] == late["opacity"] == 1
        assert result["view"] == pytest.approx(early["view"],abs=1)
        assert result["img"] == pytest.approx(early["img"],abs=1)
        assert result["img"][2] > before["img"][2] * 1.3
        assert result["view"][2] * result["view"][3] >= size[0]*size[1]*.10
        browser.close()

@pytest.mark.browser
def test_result_keeps_full_state_then_uses_continuous_protected_camera(demo, tmp_path):
    from playwright.sync_api import sync_playwright
    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open
    _, board, shot = demo
    shot["params"]["clip"]["frame_times_s"] = [0., .35, .75]
    shot["params"]["demo"].update(
        focus={"at_s":.35,"rect":[.67,.42,.25,.16], "result_rect":[.04,.62,.45,.24]},
        action="Review", outcome="Release approved", outcome_at_s=.75, takeaway="Clear sign-off",
    )
    board["shots"][-1]["params"]["compact"]=True
    direct_recorded_edit(board)
    d=shot["params"]["direction"]
    detail=d["detail"]
    actual=d["result_sample_s"]-d["play_in_s"]
    start,end=detail["motion_from_s"],detail["start_s"]
    assert start-actual >= .35
    assert .20 <= end-start <= .4
    html=compose(board,tmp_path/"continuous-motion.html")
    with sync_playwright() as p:
        browser, page = _open(p,html,board["size"],gpu=False)
        checks=page.evaluate("""([s, fps, times, rect]) => times.map(t=>{
            window.__seek((s.start+t)*fps);
            const media=document.getElementById(s.id).querySelector('.kf-demo-media');
            const native=media.querySelector('img:not([hidden])').getBoundingClientRect();
            const mask=media.getBoundingClientRect();
            const [x,y,w,h]=rect;
            const edges=[native.x+x*native.width,native.y+y*native.height,native.x+(x+w)*native.width,native.y+(y+h)*native.height];
            const protectedFully=edges[0]>=mask.left-1 && edges[1]>=mask.top-1 && edges[2]<=mask.right+1 && edges[3]<=mask.bottom+1;
            return [native.width,protectedFully];
        })""",[shot,board["fps"],[actual+.2,start-.005,start+.07,(start+end)/2,end+.01,actual+.2],detail["protected_rect"]])
        assert checks[0] == checks[1] == checks[-1]
        assert checks[1][0] < checks[2][0] < checks[3][0] < checks[4][0]
        assert all(observation[1] for observation in checks)
        browser.close()


def test_native_content_outside_the_crop_is_not_allowed_to_hit_a_moving_edge():
    import cv2
    import numpy as np
    from keepframe.launch.witness import _retire_recorded_context

    image = np.full((240,480,3), 245, np.uint8)
    cv2.putText(image, "Confirmed item", (27,97),cv2.FONT_HERSHEY_SIMPLEX,.73,(20,20,20),2)
    region = [.03,.18,.49,.32]
    assert not _retire_recorded_context(image, region)
    cv2.putText(image, "Also ready", (306,105),cv2.FONT_HERSHEY_SIMPLEX,.73,(30,30,30),2)
    assert _retire_recorded_context(image, region)
    assert _retire_recorded_context(None, region)


@pytest.mark.browser
def test_context_is_retired_as_a_whole_before_the_crop_moves(demo, tmp_path):
    from playwright.sync_api import sync_playwright
    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open
    _, board, shot = demo
    shot["params"]["clip"]["frame_times_s"] = [0., .35, .75]
    shot["params"]["demo"].update(
        focus={"at_s":.35,"rect":[.67,.42,.25,.16], "result_rect":[.04,.62,.45,.24]},
        action="Review", outcome="Release approved", outcome_at_s=.75, takeaway="Clear sign-off",
    )
    board["shots"][-1]["params"]["compact"]=True
    from urllib.parse import urlparse
    from urllib.request import url2pathname
    import cv2
    frame_path = url2pathname(urlparse(shot["params"]["clip"]["frames"][-1]).path)
    result = cv2.imread(frame_path)
    cv2.putText(result, "Ready now", (204,88), cv2.FONT_HERSHEY_SIMPLEX,.59,(16,19,20),2)
    assert cv2.imwrite(frame_path,result)
    direct_recorded_edit(board)
    detail=shot["params"]["direction"]["detail"]
    assert detail["edge_transition"] == "retire_context"
    begin=detail["context_fade_from_s"]
    move=detail["motion_from_s"]
    assert move > begin
    html=compose(board,tmp_path/"retire.html")
    with sync_playwright() as p:
        browser, page = _open(p,html,board["size"],gpu=False)
        elapsed=[begin-.06,begin+.01,(begin+move)/2,move+.025,move+.14,begin-.06]
        probes=page.evaluate("""([s,fps,ts])=>ts.map(t=>{
            window.__seek((s.start+t)*fps);
            const root=document.getElementById(s.id);
            const subject=root.querySelector('.kf-demo-media img[data-demo-frame]:not([hidden])');
            const context=root.querySelector('.kf-demo-context');
            const native=subject.getBoundingClientRect();
            return [native.width, +getComputedStyle(context).opacity, context.querySelector('img').getAttribute('src')===subject.getAttribute('src')];
        })""",[shot,board["fps"],elapsed])
        assert probes[1][0] == pytest.approx(probes[2][0],abs=.05)
        assert probes[1][1] > probes[2][1] > .1
        assert probes[3][1] == probes[4][1] == 0
        assert probes[1][2] and probes[2][2]
        assert probes[4][0] > probes[3][0]
        assert probes[0] == probes[-1]
        browser.close()

@pytest.mark.browser
def test_fast_recorded_action_is_locatable_at_phone_size_and_not_faked(demo,tmp_path):
    from playwright.sync_api import sync_playwright
    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open
    _, board, shot = demo
    board["size"] = [960, 540]
    shot["params"]["clip"]["frame_times_s"] = [0., .35, .75]
    shot["params"]["demo"].update(
        focus={"at_s":.713,"rect":[.67,.42,.25,.16], "result_rect":[.04,.62,.45,.24]},
        action="Review", outcome="Approved", outcome_at_s=.75, takeaway="Clear sign-off",
    )
    board["shots"][-1]["params"]["compact"]=True
    direct_recorded_edit(board)
    html=compose(board,tmp_path/"action.html")
    with sync_playwright() as p:
        browser, page = _open(p,html,board["size"],gpu=False)
        phases=page.evaluate("""([shot,fps],_)=>[.06,.56,.68,.713,.75,.92].map(t=>{
            window.__seek((shot.start+t)*fps);
            const s=document.getElementById(shot.id), mark=s.querySelector('.kf-demo-focus');
            const style=getComputedStyle(mark);
            const real=s.querySelector('img[data-demo-frame]:not([hidden])');
            return [Number(style.opacity),parseFloat(style.outlineWidth)*256/960,
                    Number(real.dataset.demoFrame),s.querySelectorAll('.cursor,[data-fake-press]').length,
                    mark.getAttribute('aria-hidden')];
        })""",[shot,board["fps"]])
        assert phases[0][0]<.05
        assert all(phase[0] >= .85 and phase[1] >= 1.35 for phase in phases[1:4])
        assert all(phase[0] == 0 and phase[2] == 2 for phase in phases[4:])
        assert all(phase[3] == 0 and phase[4] == "true" for phase in phases)
        browser.close()


@pytest.mark.parametrize("regions", [
    [[.93,.6,.15,.14]], [[.5,.6,.2,.1]] * 4, ["right hand signal"]],
)
def test_companion_evidence_must_be_a_bounded_region_of_the_same_recording(regions):
    with pytest.raises(ValueError,match="related result"):
        clean_demo_edit({"outcome":"Approved", "outcome_at_s":.75,
                         "focus":{"at_s":.35,"rect":[.45,.55,.2,.2],"result_rect":[.03,.39,.27,.23],
                                  "related_result_rects":regions}},1.)


@pytest.mark.browser
def test_disjoint_related_result_is_kept_visible_through_final_close(demo,tmp_path):
    from playwright.sync_api import sync_playwright
    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open
    _, board, shot=demo
    shot["params"]["clip"]["frame_times_s"]=[0.,.35,.75]
    primary, related = [.04,.53,.28,.15], [.67,.45,.27,.25]
    shot["params"]["demo"].update(
        focus={"at_s":.35,"rect":[.67,.42,.25,.16], "result_rect":primary,
               "related_result_rects":[related]},
        action="Review", outcome="Approved & ready", outcome_at_s=.75,takeaway="Clear sign-off")
    close=board["shots"][-1]
    close["params"]["compact"]=True
    direct_recorded_edit(board)
    assert shot["params"]["demo"]["focus"]["related_result_rects"]==[related]
    detail=close["params"]["handoff"]["detail"]
    assert detail["protected_regions"]==[primary, related]
    x,y,w,h=detail["crop"]
    assert x<=primary[0] and y<=related[1]
    assert x+w>=related[0]+related[2] and y+h>=related[1]+related[3]
    html=compose(board,tmp_path/"complete.html")
    with sync_playwright() as p:
        browser,page=_open(p,html,board["size"],gpu=False)
        final=page.evaluate("""([frame,id,rects])=>{
            window.__seek(frame);
            const node=document.getElementById(id);
            const image=node.querySelector('img[data-witness-handoff]');
            const i=image.getBoundingClientRect(),v=image.closest('.kf-witness-carry').getBoundingClientRect();
            return rects.map(([x,y,w,h])=>i.left+x*i.width>=v.left-1 && i.top+y*i.height>=v.top-1 &&
              i.left+(x+w)*i.width<=v.right+1 && i.top+(y+h)*i.height<=v.bottom+1);
        }""",[round((board["duration"]-.1)*board["fps"]),close["id"],[primary,related]])
        assert final==[True,True]
        cue=page.locator(".kf-demo-focus").first
        assert cue.locator(".kf-attention-corner").count() == 4
        assert cue.get_attribute("data-cue-kind") == "editorial"
        browser.close()
