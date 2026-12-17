from __future__ import annotations

from keepframe.launch.close_art import plan_close_art


SOURCE={"w":1280,"h":889}
PANEL={"panes":[
    {"role":"control","crop":[.74,.1,.25,.08],"viewport":[.058,.09,.884,.34],"protected_rect":[.76,.113,.221,.052]},
    {"role":"result","crop":[.34,.72,.65,.25],"viewport":[.21,.49,.58,.27],"protected_rect":[.35,.731,.63,.225]},
],"copy_viewport":[.08,.80,.84,.12],"copy_type_scale":.71}


def test_end_treats_a_genuine_visual_result_as_hero_after_controls_read():
    idea=plan_close_art(PANEL,SOURCE,(960,540),"Keepframe","Review the generated shots",
                         [{"phase":"action","rect":[.78,.12,.12,.041]}],1.7,1.55,1.6)
    assert idea and idea["focus"] and idea["focus"]["pane"]["crop"]==PANEL["panes"][1]["crop"]
    assert idea["focus"]["pane"]["viewport"][2]>.70
    assert idea["focus"]["pane"]["protected_rect"]==PANEL["panes"][1]["protected_rect"]
    assert idea["copy"]["brand"]=="Keepframe"
    assert idea["copy"]["headline"]=="Review the generated shots"


def test_true_outcome_labels_in_the_control_group_keep_the_original_framing():
    idea=plan_close_art(PANEL,SOURCE,(960,540),"Keepframe","Keepframe · Review the generated shots",
                         [{"phase":"outcome","rect":[.78,.12,.12,.041]}],2.,1.4,2.)
    assert idea and not idea.get("focus")
    assert idea["copy"]["brand"]=="Keepframe" and idea["copy"]["headline"]=="Review the generated shots"
    delayed=plan_close_art(PANEL,SOURCE,(960,540),"Keepframe","Review the generated shots",[],.91,1.55,2.)
    assert delayed and not delayed.get("focus")
