from __future__ import annotations

import numpy as np

from keepframe.launch.action_entry import settled_action_entry


def frame(level):
    size=(180,320,3)
    a=np.full(size,level,np.uint8)
    a[20:41,90:125]=level//2
    return a


def check(pixels):
    return ("Open report",91.) if pixels.mean()>60 else ("",20.)


def test_cuts_unreadable_interstitial_only_before_the_verified_action_window():
    times=[i/10 for i in range(31)]
    frames=[frame(40) if i<10 else frame(160) for i in range(31)]
    rectangles=[[.2,.13,.31,.21]]
    label={"phase":"action","text":"Open report","rect":[.28,.14,.1,.065]}
    at=2.85
    start=settled_action_entry(times,frames,0.1,at,rectangles,label,read_s=1.0,ocr=check)
    assert start==1.0
    assert start<at-1.0


def test_preserves_original_when_the_destination_is_not_readable_or_stable_long_enough():
    times=[i/10 for i in range(31)]
    control=[[.2,.13,.31,.21]]
    label={"phase":"action","text":"Open report","rect":[.28,.14,.1,.065]}
    assert settled_action_entry(times,[frame(160)]*31,0.,2.8,control,label,read_s=.9,ocr=check) is None
    values=[frame(40) if i<22 else frame(160) for i in range(31)]
    assert settled_action_entry(times,values,0.1,2.8,control,label,read_s=.9,ocr=check) is None
    assert settled_action_entry(times,values,0.1,2.8,control,label,read_s=.45,ocr=lambda _:None) is None


def test_preserves_prior_state_until_every_protected_region_has_settled():
    times = [i / 10 for i in range(31)]
    label = {"phase": "action", "text": "Open report", "rect": [.28, .14, .1, .065]}
    frames = []
    for i in range(31):
        raw = frame(40 if i < 6 else 160)
        raw[100:145, 190:280] = 25 if i < 13 else 190
        frames.append(raw)
    assert settled_action_entry(
        times, frames, .1, 2.85, [[.2, .13, .31, .21], [.58, .56, .3, .25]],
        label, read_s=1., ocr=check,
    ) == 1.3


def test_rejects_result_copy_and_wrong_control_text_even_if_pixels_settle():
    times = [i / 10 for i in range(31)]
    frames = [frame(40 if i < 10 else 160) for i in range(31)]
    rect = [.28, .14, .1, .065]
    protected = [[.2, .13, .31, .21]]
    assert settled_action_entry(
        times, frames, .1, 2.85, protected,
        {"phase": "outcome", "text": "Open report", "rect": rect}, read_s=1., ocr=check,
    ) is None
    assert settled_action_entry(
        times, frames, .1, 2.85, protected,
        {"phase": "action", "text": "Open report", "rect": rect}, read_s=1.,
        ocr=lambda _: ("Reopen report", 91.),
    ) is None


def test_witness_does_not_inspect_labels_outside_the_complete_action_control():
    from keepframe.launch.action_entry import find_action_entry

    assert find_action_entry({}, 0., 2.85, {
        "control_group_rect": [.2, .13, .31, .21],
        "critical_text": [
            {"phase": "action", "text": "Open report", "rect": [.48, .14, .18, .065]},
            {"phase": "outcome", "text": "Open report", "rect": [.28, .14, .1, .065]},
        ],
    }, "Open report") is None
