from __future__ import annotations

from copy import deepcopy

from keepframe.launch.witness import link_pinned_hero


def sequence():
    clip={"w":1280,"h":720}
    hero={"role":"result","crop":[.39,.24,.42,.46],"viewport":[.09,.44,.79,.31],
          "protected_rect":[.43,.28,.34,.38]}
    a={"id":"old","template":"ui_clip","dur":3.84,
       "params":{"clip":clip,"demo":{"outcome":"Native panel ready"},
                 "direction":{"observed_navigation":True,"result_sample_s":3.1,"play_in_s":.45}}}
    b={"id":"new","template":"ui_clip","dur":2.65,
       "params":{"clip":clip,"direction":{"split_entry":{"from_shot":"old","settled_s":.39,"fade_s":.15},
           "paired_panels":[{"role":"control","crop":[.72,.20,.23,.18]},hero]}}}
    return a,b,hero


def test_pinned_native_proof_retains_previous_read_window_and_has_same_destination():
    a,b,hero=sequence()
    before=deepcopy((a,b))
    link_pinned_hero([a,b],[540,960],24)
    exit=a["params"]["direction"]["hero_exit"]
    arrival=b["params"]["direction"]["split_entry"]
    assert exit["pane"]==hero and arrival["pinned_hero"] is True
    assert exit["start_s"]>=3.1-.45+.62
    assert .32 <= exit["settled_s"]-exit["start_s"] <= .56
    assert exit["settled_s"] < a["dur"]
    assert a["dur"]==before[0]["dur"] and b["dur"]==before[1]["dur"]
    assert b["params"]["direction"]["paired_panels"]==before[1]["params"]["direction"]["paired_panels"]


def test_pinned_hero_requires_navigation_read_time_and_material_enlargement():
    a,b,_=sequence()
    del a["params"]["direction"]["observed_navigation"]
    link_pinned_hero([a,b],[540,960],24)
    assert "hero_exit" not in a["params"]["direction"]
    a,b,_=sequence()
    a["params"]["demo"]["focus"]={"critical_text":[{"phase":"outcome","text":"Native panel ready"}]}
    a["params"]["direction"]["outcome_read_s"]=1.6
    link_pinned_hero([a,b],[540,960],24)
    assert "hero_exit" not in a["params"]["direction"]
    a,b,hero=sequence()
    hero["viewport"][2]=.42
    link_pinned_hero([a,b],[540,960],24)
    assert "hero_exit" not in a["params"]["direction"]
