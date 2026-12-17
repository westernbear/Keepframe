"""Native evidence and branded closing copy share one bounded canvas."""
import numpy as np
import pytest

from keepframe.launch.witness import _whole_result_composition, clean_demo_edit, observed_navigation


@pytest.mark.parametrize(("size", "name", "takeaway"), [
    ((960, 540), "Sample Console", "Read the real dispatch decision"),
    ((540, 960), "용지 작업 관리", "진행 결과와 검토 상태를 한 화면에서 확인"),
    ((720, 720), "LongCompanyNameWithoutSpaces", "Keep the published item open for another person"),
    ((854, 480), "Archive Viewer", "See the full signed-off shipment and route"),
])
def test_whole_source_keeps_an_independent_safe_copy_slot(size, name, takeaway):
    frame = {"w": 1280, "h": 720}
    protected = [.1, .2, .8, .4]
    draft = _whole_result_composition(frame, size, protected, name, takeaway)
    assert draft["crop"] == [0., 0., 1., 1.]
    assert draft["protected_rect"] == protected
    x, y, w, h = draft["viewport"]
    a, b, c, d = draft["copy_viewport"]
    if draft["layout"] == "stack":
        assert y+h+.025 <= b
    else:
        assert x+w+.025 <= a
    assert min(a,b) >= .04
    assert a+c <= .96 and b+d <= .96
    assert d*size[1] >= 29  # real copy remains allocated before the render


def test_declared_navigation_must_bind_both_before_control_and_after_result():
    attrs={"in_s":0., "out_s":4., "outcome_at_s":3.3,
           "focus":{"at_s":2.0,"rect":[.1,.1,.17,.08],"navigation":True}}
    with pytest.raises(ValueError,match="navigation"):
        clean_demo_edit(attrs,5.)
    attrs["focus"].update(control_group_rect=[.05,.05,.31,.32], result_rect=[.52,.4,.41,.40])
    assert clean_demo_edit(attrs,5.)["focus"]["navigation"]


def test_navigation_gate_requires_replacing_substantial_native_context():
    rng=np.random.default_rng(5015)
    page=rng.integers(0,255,(128,180,3),dtype=np.uint8)
    selected=page.copy()
    selected[8:17,8:37]=230
    assert not observed_navigation(page,selected,[.02,.03,.24,.14])
    route=np.zeros_like(page)
    route[:64]=170
    route[64:,50:]=255
    assert observed_navigation(page,route,[.02,.03,.24,.14])


def test_distinct_panels_can_change_beneath_a_fixed_shell_without_a_full_screen_flash():
    page = np.full((240, 360, 3), 32, dtype=np.uint8)
    control, result = [.055,.22,.23,.23], [.58,.23,.34,.35]
    new = page.copy()
    new[53:108,20:102] = 240
    new[55:139,209:332] = 180
    assert observed_navigation(page,new,control,result)
    old_control_only = page.copy()
    old_control_only[53:108,20:102] = 240
    assert not observed_navigation(page,old_control_only,control,result)
