import json
import struct

from keepframe.compose.composer import compose
from keepframe.ir.schema import Background, Canonical, Element, Keyframe, Scene, Track
from keepframe.render.page import render_page
from tests.support import triangle_glb as _triangle_glb



def test_three_glb_loads_and_seeks_deterministically(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "triangle.glb").write_bytes(_triangle_glb())
    scene = Scene(
        id="s1", size=(128, 128), fps=30, frames=2, background=Background(value="#000000"),
        elements=[Element(
            id="model", kind="3d", canonical=Canonical(width=96, height=96, model="assets/triangle.glb"), visible=(0, 1),
            tracks={"x": Track(keys=[Keyframe(t=0, v=64)]), "y": Track(keys=[Keyframe(t=0, v=64)])},
        )],
    )
    html = compose(scene, tmp_path, tmp_path / "composition.html")
    result = render_page(html, scene, tmp_path / "render", frames=[0, 1])
    assert result.hashes[0] == result.hashes[1]
    assert result.bboxes["model"][0] == [16.0, 16.0, 112.0, 112.0]
