"""A motivated first product beat and one shared reading budget for a continuous proof."""
import pytest

from keepframe.launch.witness import clean_demo_edit, _plan_opening, _result_read_budget


def test_opening_is_editorial_copy_bound_to_available_before_action_pixels():
    edit={"in_s":.2,"out_s":4.,"action":"Open the queue","outcome":"Queue loaded","outcome_at_s":2.9,
          "opening":{"text":"See the pending work","at_s":.8},
          "focus":{"at_s":2.5,"rect":[.12,.13,.3,.24]}}
    normalized=clean_demo_edit(edit,6.)
    assert normalized["opening"]=={"text":"See the pending work","at_s":.8}
    with pytest.raises(ValueError,match="opening"):
        clean_demo_edit({**edit,"opening":{"text":"See work","at_s":3.}},6.)


def test_opening_has_its_own_reading_window_without_consuming_the_real_action_caption():
    planned=_plan_opening({"text":"See the pending work","at_s":.8},"Open the queue",.4,3.55)
    assert planned is not None
    assert .8 <= planned["start_s"] < planned["end_s"] < 3.55
    assert planned["end_s"] - planned["start_s"] >= .9
    assert 3.55-planned["end_s"] >= .8
    assert _plan_opening({"text":"See the pending work","at_s":.8},"Open the queue",.4,1.25) is None


def test_read_time_is_shared_only_when_native_proof_actually_carries_into_close():
    assert _result_read_budget(1.9,5,shared=False)==1.9
    assert .5 <= _result_read_budget(1.9,5,shared=True) < 1.9


def test_only_first_step_can_supply_recorded_opening():
    from keepframe.launch.witness import _clean_ordered_steps
    a={"in_s":0.,"out_s":2.,"action":"Open","outcome":"Opened","outcome_at_s":1.5,
       "focus":{"at_s":1.,"rect":[.1,.3,.4,.2]}}
    b={"in_s":2.,"out_s":4.,"action":"Choose","outcome":"Saved","outcome_at_s":3.5,
       "focus":{"at_s":3.,"rect":[.1,.3,.4,.2]}, "opening":{"text":"New introduction","at_s":2.}}
    with pytest.raises(ValueError,match="first.*opening"):
        _clean_ordered_steps([a,b],4.,[0.,1.5,3.5])


def test_read_audit_preserves_opening_and_action_when_exact_native_result_is_carried(tmp_path):
    import json
    from keepframe.launch.qc import words_needed
    html=tmp_path/"plan.html"
    shot={"id":"s1","template":"ui_clip","params":{"direction":{
      "opening":{"text":"Check the paper size"},"native_result_supplies_copy":True},
      "demo":{"action":"Open the preview","outcome":"Ready to check"}}}
    html.write_text(f"window.BOARD = {json.dumps({'shots':[shot]})};</script>")
    audited=words_needed(html)[2]
    assert audited=={("s1","opening"):4,("s1","action"):3}
    shot["params"]["direction"].pop("native_result_supplies_copy")
    html.write_text(f"window.BOARD = {json.dumps({'shots':[shot]})};</script>")
    assert words_needed(html)[2][("s1","outcome")]==3
