import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from keepframe.ir.schema import DEFAULTS, PROPS, Background, Canonical, Element, Keyframe, Scene, Track, dump, load_scene_json
from keepframe.ir.tracks import eval_props, eval_track
from tests.support import reveal_track as track
from tests.support import triangle_glb as _triangle_glb


def spin_scene(tmp_path, prop="ry", kind="3d"):
    (tmp_path / "triangle.glb").write_bytes(_triangle_glb())
    texture = np.full((96, 96, 4), 255, np.uint8)
    cv2.imwrite(str(tmp_path / "texture.png"), texture)
    return Scene(id="spin", size=(128, 128), fps=10, frames=11, background=Background(), elements=[
        Element(id="model", kind=kind, canonical=Canonical(width=96, height=96, texture="texture.png",
                model="triangle.glb" if kind == "3d" else None), visible=(0, 10),
                tracks={"x": Track(keys=[Keyframe(t=0, v=64)]), "y": Track(keys=[Keyframe(t=0, v=64)]), prop: track(0, 90)})])


def test_ir_rotation_degrees_defaults_and_pending_asset_roundtrip(tmp_path):
    assert (DEFAULTS["reveal"], DEFAULTS["rx"], DEFAULTS["ry"]) == (1., 0., 0.)
    scene = spin_scene(tmp_path, kind="sprite")
    element = scene.elements[0]
    assert element.pending_asset is None
    element.pending_asset = "3d"
    assert load_scene_json(dump(scene)).elements[0].pending_asset == "3d"
    assert eval_props(element, 5)["ry"] == 45
    assert eval_props(element, 5)["rx"] == 0
    with pytest.raises(ValidationError):
        Element.model_validate({**element.model_dump(), "pending_asset": "sprite"})


def test_raw_rotation_columns_and_tolerances():
    from keepframe.analyze.keyframes import ERR, tracks_from_raw
    raw = np.tile([0., 0., 1., 1., 0., 0., 0., 1., 1., 0., 0.], (11, 1))
    raw[:, 9], raw[:, 10] = np.linspace(0, 90, 11), np.linspace(0, -360, 11)
    fitted, _ = tracks_from_raw(raw, 0)
    assert set(fitted) == {"rx", "ry"}
    assert eval_track(fitted["rx"], 5) == 45
    assert eval_track(fitted["ry"], 5) == -180
    assert ERR["rx"] == ERR["ry"] == 1.0


@pytest.mark.parametrize("prop", ["rx", "ry"])
@pytest.mark.browser
def test_three_rotation_changes_glb_frames_and_seeks_back_deterministically(tmp_path, prop):
    from keepframe.compose.composer import compose
    from keepframe.render.page import render_page
    scene = spin_scene(tmp_path, prop)
    result = render_page(compose(scene, tmp_path, tmp_path / "spin.html"), scene,
                    tmp_path / "spin", frames=[0, 5, 10, 0])
    assert len(set(result.hashes[:3])) == 3
    assert result.hashes[0] == result.hashes[3]
    assert len({tuple(b) for b in result.bboxes["model"]}) == 1
    scene.elements[0].tracks.pop(prop)
    static = render_page(compose(scene, tmp_path, tmp_path / "static.html"), scene,
                    tmp_path / "static", frames=[10])
    assert result.hashes[2] != static.hashes[0]


@pytest.mark.browser
def test_3d_candidate_sprite_ignores_rotation_in_chromium(tmp_path):
    from keepframe.compose.composer import compose
    from keepframe.render.page import render_page
    scene = spin_scene(tmp_path, kind="sprite")
    scene.elements[0].pending_asset = "3d"   # its rx/ry is the spin of its future model; a plain sprite tilts
    scene.elements[0].tracks["rx"] = track(0, 90)
    result = render_page(compose(scene, tmp_path, tmp_path / "sprite.html"), scene,
                    tmp_path / "render", frames=[0, 5, 10])
    assert len(set(result.hashes)) == 1


@pytest.mark.parametrize("kind", ["sprite", "3d"])
def test_composite_uses_static_texture_without_rotation(tmp_path, kind):
    from keepframe.analyze.composite import composite_scene
    scene = spin_scene(tmp_path, kind=kind)
    scene.elements[0].pending_asset = "3d" if kind == "sprite" else None   # a 3D candidate; a plain sprite tilts
    assert np.array_equal(composite_scene(scene, tmp_path, 0), composite_scene(scene, tmp_path, 10))


@pytest.mark.parametrize("prop", ["rx", "ry"])
def test_spin_motion_constraints_and_brief(tmp_path, prop):
    from keepframe.analyze.constraints import apply_keep_preset, extract_constraints
    from keepframe.session.brief import scene_brief
    from keepframe.verify.matrix import extract_motions
    from keepframe.verify.predicates import build_context, eval_pred
    scene = spin_scene(tmp_path, prop)
    element = scene.elements[0]
    element.pending_asset = "3d"
    element.tracks[prop] = track(0, 360)
    motion, = extract_motions(scene)
    assert (motion.type, motion.mag, motion.dur) == ("spin", 360, 10)
    assert all(c.keep and eval_pred(c.pred, build_context(scene)) for c in apply_keep_preset(extract_constraints(scene), "content_only"))
    assert "spins 360°" in scene_brief(scene) and "(3D 후보)" in scene_brief(scene)
    assert 'tilt 2D elements with perspective' in scene_brief(scene) and 'sprites ignore' not in scene_brief(scene)
    element.kind = "sprite"
    element.canonical.model = None
    assert extract_motions(scene) == []


def test_both_rotation_axes_keep_their_degree_changes_and_timing(tmp_path):
    from keepframe.verify.matrix import extract_motions
    scene = spin_scene(tmp_path)
    scene.elements[0].tracks["rx"] = track(0, -360, 2, 8)
    spins = extract_motions(scene)
    assert [(m.type, m.mag, m.start, m.end) for m in spins] == [
        ("spin", 90, 0, 10), ("spin", -360, 2, 8)]

