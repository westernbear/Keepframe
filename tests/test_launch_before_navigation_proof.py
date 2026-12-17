"""Identify the whole item and original control before showing the real new page."""
import pytest

from keepframe.launch.witness import _pre_navigation_composition, clean_demo_edit


def plan():
    return {"in_s":0.,"out_s":4.,"action":"Open the proof","outcome":"New page ready","outcome_at_s":2.6,
            "focus":{"at_s":2.35,"rect":[.75,.45,.15,.08],
                     "control_group_rect":[.69,.39,.26,.21],
                     "result_rect":[.10,.11,.35,.26],"navigation":True,
                     "related_action_rects":[[.12,.34,.32,.21]]}}


@pytest.mark.parametrize("size",[(540,960),(720,720),(960,540)])
def test_complete_subject_identity_and_controls_can_be_enlarged_before_navigation(size):
    focus=plan()["focus"]
    result=_pre_navigation_composition({"w":1440,"h":810},size,focus)
    assert result
    assert {pane["role"] for pane in result}=={"control","context"}
    assert result[0]["protected_rect"]==focus["control_group_rect"]
    assert result[1]["protected_rect"]==focus["related_action_rects"][0]


def test_action_context_cannot_be_declared_as_proof_without_complete_action_control():
    p=plan()
    p["focus"].pop("control_group_rect"); p["focus"].pop("navigation")
    with pytest.raises(ValueError,match="complete control"):
        clean_demo_edit(p,5.)


def test_no_two_apertures_for_the_same_overlapping_before_control():
    focus=plan()["focus"]
    focus["related_action_rects"]=[[.74,.42,.16,.12]]
    assert _pre_navigation_composition({"w":1440,"h":810},[540,960],focus) is None


def test_encoded_crop_is_compared_to_original_native_source_not_only_to_renderer():
    import numpy as np
    from keepframe.launch.verify import _navigation_source_error
    raw=np.full((90,160,3),47,dtype=np.uint8)
    raw[10:42,20:55]=183
    same=raw.copy()
    frozen=np.full_like(raw,47)
    bbox=[19,9,56,43]
    assert _navigation_source_error(same,bbox,[0,0,160,90],raw)==0.
    assert _navigation_source_error(frozen,bbox,[0,0,160,90],raw)>100.
