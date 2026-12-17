from __future__ import annotations

import pytest

from keepframe.launch import host_panel
from keepframe.launch.proof_layout import _contains


def _sample(monkeypatch, *, disappearing=False, tiny_heading=False, invalid_outcome=False):
    # A native portrait-shaped surface on a wide edit, with one complete
    # button and two independently marked results. The OCR locator fixture
    # isolates geometry tests from availability/variance of system Tesseract.
    focus={
        "rect":[.46,.63,.14,.065],
        "control_group_rect":[.21,.60,.40,.11],
        "result_rect":[.16,.10,.48,.78],
        "host_panel":{"heading_text":"Project preview","heading_rect":[.18,.13,.22,.06],
                      "surface_rect":[.16,.10,.48,.78]},
        "related_result_rects":[[.175,.715,.195,.061]],
        "critical_text":[
            {"phase":"action","text":"Generate preview","rect":[.475,.644,.11,.038]},
            {"phase":"outcome","text":"Preview generated","rect":[.18,.730,.18,.038]},
            {"phase":"outcome","text":"Changes are ready","rect":[.18,.790,.19,.038]},
        ],
    }
    if invalid_outcome:
        focus["critical_text"][-1]["rect"]=[.66,.78,.20,.045]
    frames=[object() for _ in range(4)]
    def locate(frame, rect, text, remaining):
        if disappearing and frame is frames[-1] and text=="Changes are ready":
            return None
        x,y,w,h=rect
        glyph=(7 if tiny_heading else 28) if text=="Project preview" else (14 if text=="Generate preview" else 20)
        return [x+.006,y+.005,w-.012,h-.010],glyph
    def forecast(label, frame, views, size):
        for view in views:
            if not _contains(view["crop"],label["rect"]):
                continue
            scale=view["viewport"][2]/view["crop"][2]*min(320,size[0])/1440
            if label["text"]=="Project preview" and scale>=.20:
                return True
            if label["text"]!="Project preview" and scale>=.40:
                return True
        return False
    monkeypatch.setattr(host_panel,"native_copy_forecast",forecast)
    return focus,frames,locate


def _plan(focus,frames,locate,size=(640,360)):
    return host_panel.plan_host_panel({"w":1440,"h":900},size,focus,*frames[:3],
                                     source_held=frames[3],locate=locate)


def test_wide_original_host_gets_one_separate_column_for_action_then_results(monkeypatch):
    focus,frames,locate=_sample(monkeypatch)
    plan=_plan(focus,frames,locate)
    assert plan and plan["host_layout"]=="side_read"
    assert plan["embedded"] and plan["result_in_place"]
    assert plan["forecast_heading_glyph_px"]>=6.1
    host,=plan["views"]
    assert host["crop"]==focus["result_rect"] and host["visible_before_ready"]
    assert [v["role"] for v in plan["proof_views"]]==["host-heading","control","result"]
    column=plan["side_read_box"]
    assert _contains([0,0,1,1],column) and host["viewport"][0]+host["viewport"][2]<column[0]
    action,=plan["action_lenses"]
    assert action["crop"]==focus["rect"]
    assert action["label_text"]=="Generate preview"
    ready=plan["ready_lenses"]
    assert ready["retain_native_stage"] and [v["label_index"] for v in ready["views"]]==[1,2]
    assert ready["views"][0]["crop"]==focus["related_result_rects"][0]
    for view in [host,action,*ready["views"]]:
        assert _contains(view["crop"],view["protected_rect"])
        assert view["viewport"][2]*640/(view["viewport"][3]*360)==pytest.approx(
            view["crop"][2]*1440/(view["crop"][3]*900))
        if view is not host:
            assert _contains(column,view["viewport"])
    before,after=(v["viewport"] for v in ready["views"])
    assert before[1]+before[3]<after[1]


def test_wide_uses_tight_native_words_when_complete_button_does_not_fit(monkeypatch):
    focus,frames,locate=_sample(monkeypatch)
    focus["rect"]=[.22,.625,.38,.080]
    plan=_plan(focus,frames,locate)
    assert plan and plan["host_layout"]=="side_read"
    action,=plan["action_lenses"]
    assert action["crop"]!=focus["rect"]
    assert _contains(focus["rect"],action["crop"])


@pytest.mark.parametrize("options",[
    {"disappearing":True}, {"tiny_heading":True}, {"invalid_outcome":True},
])
def test_wide_never_creates_a_reading_column_from_unverified_source(monkeypatch,options):
    focus,frames,locate=_sample(monkeypatch,**options)
    plan=_plan(focus,frames,locate)
    assert not plan or "side_read_box" not in plan


@pytest.mark.parametrize("size",[(480,480),(360,640)])
def test_nonwide_host_does_not_claim_the_new_side_column(monkeypatch,size):
    focus,frames,locate=_sample(monkeypatch)
    plan=_plan(focus,[*frames[:3],None],locate,size)
    assert not plan or "side_read_box" not in plan


def test_wide_does_not_enlarge_a_label_outside_the_operated_control(monkeypatch):
    focus,frames,locate=_sample(monkeypatch)
    focus["rect"]=[.24,.625,.13,.080]
    plan=_plan(focus,frames,locate)
    assert not plan or "side_read_box" not in plan
