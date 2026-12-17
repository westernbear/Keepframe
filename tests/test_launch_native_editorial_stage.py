from __future__ import annotations

import numpy as np

from keepframe.launch.demo_art import frame_surface, opening_placement, stage_presentation


def shell(bgr, content=(20, 35, 150)):
    img = np.empty((270, 480, 3), np.uint8)
    img[:] = bgr
    img[42:235, 32:448] = content
    img[0:7, 10:20] = (255, 255, 255)
    return img


def test_native_surface_polarity_is_stable_and_separate_from_art():
    light = frame_surface(shell((223, 235, 246)), shell((226, 233, 245), (5, 5, 240)))
    dark = frame_surface(shell((44, 26, 51)), shell((44, 26, 51), (233, 201, 245)))
    assert light and dark
    assert light["polarity"] == "light" and dark["polarity"] == "dark"
    assert light["background"] != dark["background"]
    assert light["contrast"] >= 7 and dark["contrast"] >= 7
    assert frame_surface(shell((20, 20, 20)), shell((245, 240, 234))) is None
    noise = np.random.default_rng(6254).integers(0, 256, (270, 480, 3), dtype=np.uint8)
    assert frame_surface(noise, noise) is None


def test_reason_lockup_uses_negative_space_without_shrinking_native_panes():
    panes = [[.10,.34,.78,.13],[.10,.50,.70,.10]]
    opening = opening_placement((540,960), "Check before printing", panes)
    assert opening and opening["box"][1]+opening["box"][3] < .34
    assert opening["font_px"] >= 31 and opening["font_px"] <= 55
    assert opening["box"][0] == .10
    assert opening_placement((540,960), "Keep the first line short", [[.1,.081,.8,.8]]) is None
    assert opening_placement((540,960), "Supercalifragilisticexpialidocious"*2, panes) is None
    wide = opening_placement((960,540), "Review the native result", [[.08,.48,.42,.14],[.53,.48,.39,.15]])
    assert wide and wide["box"][1]+wide["box"][3] < .48
    cjk=opening_placement((720,720), "출력 전 결과를 확인하세요", [[.10,.40,.8,.28]])
    assert cjk and cjk["box"][1]+cjk["box"][3] < .40


def test_stage_can_change_polarity_only_at_observed_native_navigation():
    white=(245,244,241)
    navy=(40,34,48)
    a,b=shell(white),shell(navy)
    panes=[{"viewport":[.10,.34,.8,.14]}, {"viewport":[.10,.50,.8,.10]}]
    reason={"text":"Open the approved view","start_s":1.0,"end_s":2.5}
    stable=stage_presentation((540,960), [a,a], [b,b], False, reason, panes)
    switched=stage_presentation((540,960), [a,a], [b,b], True, reason, panes)
    assert stable["source"] == "stable_original_capture_perimeter"
    assert stable["before"] == stable["after"]
    assert switched["before"]["polarity"]=="light" and switched["after"]["polarity"]=="dark"
    assert switched["switch_on"]=="observed_native_outcome"
    assert switched["lockup"]
    assert switched["group_viewport"] == [.075,.315,.85,.31]
    assert switched["lockup"]["text"] == reason["text"]
