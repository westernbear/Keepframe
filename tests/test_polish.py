from __future__ import annotations

import pytest

from keepframe.ir.schema import (Background, Canonical, Element, FontGuess, Gradient, GradientStop,
                                 Keyframe, Scene, Track)
from keepframe.ir.tracks import PRESET_EASES
from keepframe.polish.check import autofix, check_scene


def make_scene(elements, *, background=None, frames=60, fps=30, size=(1280, 720)) -> Scene:
    return Scene(id="polish-test", size=size, fps=fps, frames=frames,
                 background=background or Background(kind="color", value="#101418"),
                 elements=elements)


def codes(findings) -> set[str]:
    return {f.code for f in findings}


def _entering(eid: str, start: int, x: float) -> Element:
    return Element(id=eid, kind="sprite", canonical=Canonical(width=50, height=50), visible=(start, 59),
                   tracks={"x": Track(keys=[Keyframe(t=0, v=x)])})


def _opacity_element(eid: str, keys: list[Keyframe]) -> Element:
    return Element(id=eid, kind="sprite", canonical=Canonical(width=50, height=50), visible=(0, 59),
                   tracks={"opacity": Track(keys=keys)})


def _text(colour: str = "#333333", size_px: float = 16, y: float | None = None) -> Element:
    tracks = {"y": Track(keys=[Keyframe(t=0, v=y)])} if y is not None else {}
    return Element(id="t1", kind="text", visible=(0, 59),
                   canonical=Canonical(width=300, height=40, text="Hello world",
                                       color=colour, font=FontGuess(size_px=size_px)),
                   tracks=tracks)


def test_linear_spatial_and_autofix():
    el = Element(id="e1", kind="sprite", canonical=Canonical(width=100, height=100), visible=(0, 59),
                 tracks={"x": Track(keys=[Keyframe(t=0, v=0.0),
                                          Keyframe(t=15, v=100.0),
                                          Keyframe(t=30, v=200.0)])})
    scene = make_scene([el])

    found = [f for f in check_scene(scene) if f.code == "linear_spatial"]
    assert len(found) == 2
    assert all(f.severity == "critical" and f.element == "e1" for f in found)

    fixed, fixes = autofix(scene)
    assert fixes == ["e1 x f0-f15 linear -> in_out_cubic", "e1 x f15-f30 linear -> out_cubic"]
    assert fixed.elements[0].tracks["x"].keys[0].ease == PRESET_EASES["in_out_cubic"]
    assert fixed.elements[0].tracks["x"].keys[1].ease == PRESET_EASES["out_cubic"]
    assert scene.elements[0].tracks["x"].keys[0].ease is None          # input untouched
    assert not [f for f in check_scene(fixed) if f.code == "linear_spatial"]

    again, fixes_again = autofix(fixed)                                # idempotent
    assert fixes_again == []
    assert again == fixed


def test_easing_class():
    fade_in = _opacity_element("e1", [Keyframe(t=0, v=0.0, ease=PRESET_EASES["in_quad"]), Keyframe(t=12, v=1.0)])
    assert "easing_class" in codes(check_scene(make_scene([fade_in])))

    fade_in_ok = _opacity_element("e1", [Keyframe(t=0, v=0.0, ease=PRESET_EASES["out_quad"]), Keyframe(t=12, v=1.0)])
    assert "easing_class" not in codes(check_scene(make_scene([fade_in_ok])))

    fade_out = _opacity_element("e1", [Keyframe(t=0, v=1.0, ease=PRESET_EASES["out_quad"]), Keyframe(t=12, v=0.0)])
    assert "easing_class" in codes(check_scene(make_scene([fade_out])))

    _, fixes = autofix(make_scene([fade_in, fade_out]))
    assert fixes == ["e1 opacity f0-f12 in_quad -> out_quad", "e1 opacity f0-f12 out_quad -> in_quad"]


def test_easing_autofix_is_idempotent():
    el = _opacity_element("e1", [Keyframe(t=0, v=0.0, ease=PRESET_EASES["in_quad"]), Keyframe(t=12, v=1.0)])
    fixed, fixes = autofix(make_scene([el]))
    assert fixes == ["e1 opacity f0-f12 in_quad -> out_quad"]
    assert fixed.elements[0].tracks["opacity"].keys[0].ease == PRESET_EASES["out_quad"]
    _, again = autofix(fixed)
    assert again == []


def test_stagger_total():
    spread = make_scene([_entering("a", 0, 0), _entering("b", 18, 200), _entering("c", 36, 400)])
    found = [f for f in check_scene(spread) if f.code == "stagger_total"]
    assert len(found) == 1
    assert found[0].value == pytest.approx(1.2)

    tight = make_scene([_entering("a", 0, 0), _entering("b", 6, 200), _entering("c", 12, 400)])
    assert "stagger_total" not in codes(check_scene(tight))


def test_text_hold():
    quick = Element(id="t1", kind="text", visible=(0, 12),   # 0.4s at 30fps
                    canonical=Canonical(width=300, height=40, text="abcdefghij klmnopqrst",   # 20 chars
                                        font=FontGuess(size_px=20), color="#ffffff"))
    found = [f for f in check_scene(make_scene([quick])) if f.code == "text_hold"]
    assert len(found) == 1
    assert found[0].severity == "medium"

    long = quick.model_copy(deep=True)
    long.visible = (0, 59)
    assert "text_hold" not in codes(check_scene(make_scene([long])))


def test_duration_band():
    fast = Element(id="f", kind="sprite", canonical=Canonical(width=100, height=100), visible=(0, 59),
                   tracks={"x": Track(keys=[Keyframe(t=0, v=0.0), Keyframe(t=2, v=50.0)])})   # 0.067s
    assert "duration_band" in codes(check_scene(make_scene([fast])))

    slow = Element(id="s", kind="sprite", canonical=Canonical(width=100, height=100), visible=(0, 119),
                   tracks={"x": Track(keys=[Keyframe(t=0, v=0.0), Keyframe(t=60, v=200.0)])})  # 2s, 200px
    assert "duration_band" in codes(check_scene(make_scene([slow], frames=120)))

    wide = Element(id="w", kind="sprite", canonical=Canonical(width=100, height=100), visible=(0, 119),
                   tracks={"x": Track(keys=[Keyframe(t=0, v=0.0), Keyframe(t=60, v=1000.0)])})  # > 2/3 of 1280
    assert "duration_band" not in codes(check_scene(make_scene([wide], frames=120)))


def test_rest_overlap():
    a = Element(id="a", kind="sprite", canonical=Canonical(width=100, height=100), visible=(0, 59))
    b = Element(id="b", kind="sprite", canonical=Canonical(width=100, height=100), visible=(0, 59),
                tracks={"x": Track(keys=[Keyframe(t=0, v=20.0)])})
    assert "rest_overlap" in codes(check_scene(make_scene([a, b])))

    c = Element(id="c", kind="sprite", canonical=Canonical(width=100, height=100), visible=(0, 59),
                tracks={"x": Track(keys=[Keyframe(t=0, v=500.0)])})
    assert "rest_overlap" not in codes(check_scene(make_scene([a, c])))


def test_rest_overlap_identity_and_uncapped_gate():
    """Review #18: rest_overlap identity is the sorted element pair, check_scene(cap=None)
    returns the uncapped list, and the creation gate's identity submultiset rejects a defect
    swap (a+b) -> (a+c) that counting by code alone would have passed."""
    from collections import Counter

    from keepframe.polish.check import finding_identity
    from keepframe.qa.create import _critical_identities

    def sprite(eid, x):
        return Element(id=eid, kind="sprite", canonical=Canonical(width=100, height=100),
                       visible=(0, 59), tracks={"x": Track(keys=[Keyframe(t=0, v=x)])})

    ref = make_scene([sprite("a", 0.0), sprite("b", 20.0), sprite("c", 500.0)])
    created = make_scene([sprite("a", 0.0), sprite("b", 500.0), sprite("c", 20.0)])

    assert check_scene(ref, cap=0) == []
    ref_overlaps = [f for f in check_scene(ref, cap=None) if f.code == "rest_overlap"]
    assert [finding_identity(f) for f in ref_overlaps] == [("rest_overlap", "a", "b")]

    ref_ids = _critical_identities(check_scene(ref, cap=None))
    created_ids = _critical_identities(check_scene(created, cap=None))
    assert created_ids - ref_ids == Counter({("rest_overlap", "a", "c"): 1})
    # The same pair inherited unchanged IS a submultiset (gate passes).
    assert not (_critical_identities(check_scene(ref, cap=None)) - ref_ids)


def test_text_contrast():
    dark = Background(kind="color", value="#101418")
    assert "text_contrast" in codes(check_scene(make_scene([_text()], background=dark)))
    assert "text_contrast" not in codes(check_scene(make_scene([_text(colour="#ffffff")], background=dark)))

    gradient = Background(kind="gradient", gradient=Gradient(kind="linear", angle=180, stops=[
        GradientStop(offset=0.0, color="#ffffff"), GradientStop(offset=1.0, color="#101010")]))
    near_dark = _text(colour="#333333", y=600)             # centre y 600/720 -> the dark stop
    assert "text_contrast" in codes(check_scene(make_scene([near_dark], background=gradient)))
    near_light = _text(colour="#333333", y=100)            # -> the white stop
    assert "text_contrast" not in codes(check_scene(make_scene([near_light], background=gradient)))


def test_empty_scene_and_trackless_element():
    assert check_scene(make_scene([])) == []
    bare = Element(id="bare", kind="sprite", canonical=Canonical(width=10, height=10), visible=(0, 10))
    assert isinstance(check_scene(make_scene([bare])), list)   # never raises on an element with no tracks
    fixed, fixes = autofix(make_scene([bare]))
    assert fixes == [] and fixed == make_scene([bare])


def test_text_aspect_distortion_and_autofix():
    from keepframe.ir.schema import Constraint

    distorted = Element(
        id="t1", kind="text", visible=(0, 59),
        canonical=Canonical(width=200, height=60, text="Hello", font=FontGuess(size_px=40), color="#ffffff"),
        tracks={
            "x": Track(keys=[Keyframe(t=0, v=640.0)]),
            "y": Track(keys=[Keyframe(t=0, v=360.0)]),
            "sx": Track(keys=[Keyframe(t=0, v=0.4)]),
            "sy": Track(keys=[Keyframe(t=0, v=1.0)]),
        },
    )
    scene = make_scene([distorted])
    found = [f for f in check_scene(scene) if f.code == "text_aspect_distortion"]
    assert len(found) == 1 and found[0].severity == "critical" and found[0].value == pytest.approx(2.5)

    fixed, fixes = autofix(scene)
    assert any("sx locked to sy" in item for item in fixes)
    assert not [f for f in check_scene(fixed) if f.code == "text_aspect_distortion"]
    _, again = autofix(fixed)
    assert again == []

    # Predicate-gated: if a keep constraint fails when sx changes, autofix reverts and logs fix:conflict.
    gated_scene = scene.model_copy(update={"constraints": [Constraint(pred="dur(m_t1_99, 10)", keep=True)]})
    # When keep is already broken before autofix, baseline <= baseline allows the fix; test a passing lock:
    anim = distorted.model_copy(deep=True)
    anim.tracks["sx"] = Track(keys=[Keyframe(t=0, v=0.4, ease=PRESET_EASES["out_cubic"]), Keyframe(t=15, v=0.9)])
    anim.tracks["sy"] = Track(keys=[Keyframe(t=0, v=1.0)])
    from keepframe.analyze.constraints import apply_keep_preset, extract_constraints
    locked = make_scene([anim])
    locked.constraints = apply_keep_preset(extract_constraints(locked), "content_only")
    kept_fixed, kept_fixes = autofix(locked)
    assert any(item.startswith("fix:conflict:t1") for item in kept_fixes)
    assert kept_fixed.elements[0].tracks["sx"].keys[0].v == pytest.approx(0.4)


def test_text_clipped_duplicate_and_font_soup():
    from keepframe.polish.check import finding_identity

    def make_txt(eid: str, text: str, x: float, fam: str) -> Element:
        return Element(
            id=eid, kind="text", visible=(0, 59),
            canonical=Canonical(width=200, height=40, text=text, font=FontGuess(family_guess=fam, size_px=32), color="#ffffff"),
            tracks={"x": Track(keys=[Keyframe(t=0, v=x)]), "y": Track(keys=[Keyframe(t=0, v=300.0)])},
        )

    clipped = make_txt("t1", "Off Edge", 1260.0, "Inter")
    dup1 = make_txt("t2", "Same Copy", 300.0, "Roboto")
    dup2 = make_txt("t3", "Same Copy", 700.0, "Lato")
    fourth = make_txt("t4", "Other", 900.0, "Poppins")
    findings = check_scene(make_scene([clipped, dup1, dup2, fourth]))
    found_codes = codes(findings)
    assert {"text_clipped", "duplicate_copy", "font_soup"} <= found_codes
    dup = next(f for f in findings if f.code == "duplicate_copy")
    assert finding_identity(dup) == ("duplicate_copy", "t2", "t3")


def test_text_contrast_image_background(tmp_path):
    import cv2
    import numpy as np

    (tmp_path / "assets").mkdir()
    dark_img = np.full((360, 640, 3), (20, 20, 25), dtype=np.uint8)
    assert cv2.imwrite(str(tmp_path / "assets" / "bg.png"), dark_img)
    txt = _text(colour="#222222", y=180.0)
    txt.tracks["x"] = Track(keys=[Keyframe(t=0, v=320.0)])
    scene = make_scene([txt], size=(640, 360), background=Background(kind="image", value="assets/bg.png"))
    assert "text_contrast" in codes(check_scene(scene, scene_dir=tmp_path))
