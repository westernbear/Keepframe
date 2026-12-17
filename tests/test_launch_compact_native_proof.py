"""Small native control groups should not be rejected merely because the application has wide whitespace."""
import pytest

from keepframe.launch.witness import _detail_composition


@pytest.mark.parametrize(("source","size","protected"), [
    ({"w":1536,"h":864},[540,960],[.68,.18,.24,.14]),
    ({"w":1440,"h":900},[720,720],[.2,.33,.19,.16]),
    ({"w":1200,"h":1200},[960,540],[.42,.4,.18,.19]),
])
def test_compact_complete_native_panel_can_compete_with_the_whole_frame(source,size,protected):
    assert _detail_composition(source,size,protected) is None
    candidate=_detail_composition(source,size,protected,1.17,compound_native=True)
    assert candidate is not None
    assert candidate["protected_rect"]==protected
    x,y,w,h=candidate["crop"]
    l,t,rw,rh=protected
    assert x<=l and y<=t and x+w>=l+rw and y+h>=t+rh
    assert candidate["viewport"][2]*candidate["viewport"][3] >= .105


def test_compact_option_cannot_force_detail_for_a_bare_low_resolution_dot():
    assert _detail_composition({"w":100,"h":100},[540,960],[.4,.4,.025,.025],1.17,compound_native=True) is None


def test_close_can_hold_two_distant_native_views_and_a_separate_copy_area():
    from keepframe.launch.witness import _paired_close_composition
    control_and_status=[.71,.17,.21,.19]
    related_result=[.391,.385,.337,.395]
    layout=_paired_close_composition({"w":1440,"h":810},[540,960],
                                     control_and_status,related_result,"Fixture Product","Check the proof",None)
    assert layout is not None
    assert [p["protected_rect"] for p in layout["panes"]]==[control_and_status,related_result]
    assert all(p["viewport"][1]+p["viewport"][3] < layout["copy_viewport"][1] for p in layout["panes"])


def test_close_does_not_create_competing_apertures_for_overlapping_evidence():
    from keepframe.launch.witness import _paired_close_composition
    assert _paired_close_composition({"w":1440,"h":810},[540,960],
           [.45,.23,.4,.33],[.54,.24,.28,.2],"Test","Outcome",None) is None
