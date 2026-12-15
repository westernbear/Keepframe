"""Task 8b: report/composite speed and behaviour."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe.analyze import composite, report
from keepframe.ir.schema import Background, Canonical, Element, Keyframe, Scene, Track
from keepframe.ir.tracks import eval_props






def _track(start, end=None, last=18):
    keys = [Keyframe(t=0, v=start)]
    if end is not None:
        keys.append(Keyframe(t=last, v=end))
    return Track(keys=keys)


def _scene(directory, background="color"):
    rng = np.random.default_rng(82)
    texture = rng.integers(0, 256, (17, 23, 4), dtype=np.uint8)
    # Include a transparent edge and an opaque origin (singular affine behavior).
    texture[0, 0, 3] = 255
    texture[-1, :, 3] = 0
    assert cv2.imwrite(str(directory / "sprite.png"), cv2.cvtColor(texture, cv2.COLOR_RGBA2BGRA))
    bg = Background(value="#314159")
    if background == "image":
        plate = rng.integers(0, 256, (37, 53, 3), dtype=np.uint8)
        assert cv2.imwrite(str(directory / "plate.png"), plate)
        bg = Background(kind="image", value="plate.png")
    specifications = [
        ("moving", 70.3, 45.6, 33, 24, 0, 18, {"rot": _track(-21, 42), "sx": _track(0.7, 1.6),
          "sy": _track(1.4, 0.5), "x": _track(70.3, 98.1), "opacity": _track(0.2, 0.9),
          "reveal": _track(0, 1)}),
        ("overlap", 75.2, 49.4, 40, 32, 2, 16, {"rot": _track(17.3), "skx": _track(12.7),
          "opacity": _track(0.63), "sx": _track(-1.2), "reveal": _track(1.2, -0.2)}),
        ("left", -2.5, 12.4, 25, 35, 0, 6, {"rot": _track(27)}),
        ("bottom", 153.2, 97.7, 29, 20, 7, 18, {"rot": _track(-13), "opacity": _track(0.75)}),
        ("off", 400, -100, 23, 17, 0, 18, {}),
        # Keep the background observable despite the legacy singular warp.
        ("zero", 120, 50, 0, 0, 0, 18, {"opacity": _track(0.3)}),
        ("no-texture", 10, 10, 10, 10, 4, 4, {}),
    ]
    elements = []
    for i, (eid, x, y, w, h, first, last, tracks) in enumerate(specifications):
        elements.append(Element(id=eid, kind="sprite", visible=(first, last),
            canonical=Canonical(width=w, height=h, texture=None if eid == "no-texture" else "sprite.png"),
            tracks={"x": _track(x), "y": _track(y), **tracks},
            z=Track(keys=[Keyframe(t=0, v=i), Keyframe(t=9, v=-i)])))
    return Scene(id="report-parity", size=(160, 100), fps=30, frames=19, background=bg, elements=elements)


def _frames(scene, directory):
    rng = np.random.default_rng(83)
    cache = {}
    frames = np.stack([np.rint(composite.composite_scene(scene, directory, f, cache) * 255)
                       for f in range(scene.frames)]).astype(np.int16)
    frames += rng.integers(-3, 4, frames.shape, dtype=np.int16)
    return np.clip(frames, 0, 255).astype(np.uint8)








@pytest.mark.parametrize("sample", [1, 4])
def test_combined_report_composites_each_needed_frame_once(tmp_path, monkeypatch, sample):
    scene = _scene(tmp_path)
    frames = _frames(scene, tmp_path)
    seen, caches = [], []
    original = report.composite_scene

    def counted(scene, directory, f, cache):
        seen.append(f)
        caches.append(cache)
        return original(scene, directory, f, cache)

    monkeypatch.setattr(report, "composite_scene", counted)
    report.reconstruction_and_confidence(scene, tmp_path, frames, 0, sample)
    needed = set(range(0, scene.frames, sample))
    for el in scene.elements:
        needed.update(range(el.visible[0], el.visible[1] + 1,
                            max(1, (el.visible[1] - el.visible[0] + 1) // 6)))
    assert seen == sorted(needed)
    assert all(cache is caches[0] for cache in caches)


def test_premultiplied_texture_is_cached_without_reveal_mutation(tmp_path, monkeypatch):
    scene = _scene(tmp_path)
    loads = []
    original = composite.load_texture

    def counted(path):
        loads.append(path)
        return original(path)

    monkeypatch.setattr(composite, "load_texture", counted)
    cache = {}
    composite.composite_scene(scene, tmp_path, 0, cache)
    assert ("premultiplied", "sprite.png") in cache
    tex = cache["sprite.png"]
    prem = cache[("premultiplied", "sprite.png")]
    saved_tex, saved_prem = tex.copy(), prem.copy()
    for f in [5, 18, 0, 10]:
        composite.composite_scene(scene, tmp_path, f, cache)
        assert cache[("premultiplied", "sprite.png")] is prem
    assert len(loads) == 1
    np.testing.assert_array_equal(tex, saved_tex)
    np.testing.assert_array_equal(prem, saved_prem)
    np.testing.assert_array_equal(prem[..., :3], tex[..., :3] * tex[..., 3:4])


def test_small_element_warps_only_roi_and_leaves_other_pixels(tmp_path, monkeypatch):
    scene = _scene(tmp_path)
    scene.elements = [scene.elements[2]]
    scene.elements[0].tracks["x"] = _track(80)
    calls = []
    warp = composite.cv2.warpAffine

    def counted_warp(src, A, dsize, **kwargs):
        result = warp(src, A, dsize, **kwargs)
        calls.append((src, A.copy(), dsize, kwargs, result.shape[:2]))
        return result

    def forbidden(*args, **kwargs):
        pytest.fail("ROI compositing must use warpAffine without CPU-kernel emulation")

    monkeypatch.setattr(composite.cv2, "warpAffine", counted_warp)
    for name in ["remap", "getCPUFeaturesLine", "checkHardwareSupport"]:
        monkeypatch.setattr(composite.cv2, name, forbidden)
    cache = {}
    actual = composite.composite_scene(scene, tmp_path, 0, cache)
    assert len(calls) == 1
    src, local_affine, dsize, kwargs, (h, w) = calls[0]
    assert src is cache[("premultiplied", "sprite.png")]
    assert dsize == (w, h)
    assert h * w < 160 * 100 // 4
    assert kwargs == {"flags": cv2.INTER_LINEAR, "borderMode": cv2.BORDER_CONSTANT, "borderValue": 0}
    el = scene.elements[0]
    global_affine = composite.texture_to_scene(el, eval_props(el, 0), src.shape[:2], scene.size)
    np.testing.assert_array_equal(local_affine[:, :2], global_affine[:, :2])
    offset = global_affine[:, 2] - local_affine[:, 2]
    np.testing.assert_allclose(offset, np.rint(offset), atol=1e-12, rtol=0)
    assert 0 < offset[0] <= scene.size[0] - w
    assert 0 <= offset[1] <= scene.size[1] - h
    np.testing.assert_array_equal(actual[50:], np.broadcast_to(
        np.array(composite.hex_to_rgb(scene.background.value), dtype=np.float32), actual[50:].shape))


def test_off_canvas_element_does_not_warp(tmp_path, monkeypatch):
    scene = _scene(tmp_path)
    scene.elements = [scene.elements[4]]
    monkeypatch.setattr(composite.cv2, "warpAffine", lambda *a, **kw: pytest.fail("off-canvas warp"))
    monkeypatch.setattr(composite.cv2, "remap", lambda *a, **kw: pytest.fail("off-canvas remap"))
    composite.composite_scene(scene, tmp_path, 0)


def test_pipeline_finish_computes_both_metrics_in_one_pass(tmp_path, monkeypatch):
    from keepframe.analyze import pipeline

    scene = _scene(tmp_path)
    frames = _frames(scene, tmp_path)
    seen = []
    original = report.composite_scene

    def counted(scene, directory, f, cache):
        seen.append(f)
        return original(scene, directory, f, cache)

    monkeypatch.setattr(report, "composite_scene", counted)
    monkeypatch.setattr(pipeline, "group_by_motion", lambda *_: [])
    monkeypatch.setattr(pipeline, "extract_constraints", lambda *_: [])
    pipeline._finish(tmp_path, scene, frames, {}, [])
    assert seen == list(range(scene.frames))




