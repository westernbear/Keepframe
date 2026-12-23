from __future__ import annotations

from pathlib import Path

import pytest

from keepframe.brand.schema import Brand, ColorEntry, LogoRef
from keepframe.compose.composer import compose
from scripts.build_studio_launch import build_launch_project
from keepframe.ir.store import current_scene, load_project
from keepframe.polish.check import check_scene
from keepframe.render.page import render_page
from keepframe.verify.verifier import verify


def _keepframe_brand() -> Brand:
    return Brand(
        url="https://keepframe.dev",
        name="Keepframe",
        tagline="Reference in. Editable scene out.",
        description="Measure flat 2D motion graphics and export MP4, Lottie, or After Effects.",
        logo=LogoRef(source="none"),
        colors=[
            ColorEntry(hex="#ffb020", weight=1.0, source="css"),
            ColorEntry(hex="#eeeef0", weight=0.7, source="css"),
            ColorEntry(hex="#0b0b0c", weight=0.6, source="css"),
        ],
        fonts=["Inter", "JetBrains Mono"],
    )


def test_studio_launch_project_clean_polish_and_verify(tmp_path: Path):
    proj_dir = tmp_path / "studio"
    project = build_launch_project(proj_dir, _keepframe_brand())
    loaded = load_project(proj_dir)

    assert [s.id for s in project.scenes] == ["s1", "s2", "s3", "s4", "s5"]
    assert len(loaded.scenes) == 5

    for ref_item in loaded.scenes:
        scene, ver = current_scene(proj_dir, ref_item.id)
        sdir = (proj_dir / ver.scene_file).parent
        findings = check_scene(scene, cap=None, scene_dir=sdir)
        serious = [f for f in findings if f.severity in ("critical", "high", "medium")]
        assert serious == [], f"{ref_item.id} had polish findings: {serious}"

        rep = verify(scene, sdir)
        assert rep.schema_ok is True
        assert rep.keep_total > 0
        assert rep.keep_pass_rate == 1.0


@pytest.mark.browser
def test_studio_scene1_browser_render_and_layer_probe(tmp_path: Path):
    proj_dir = tmp_path / "studio"
    build_launch_project(proj_dir, _keepframe_brand())
    scene, ver = current_scene(proj_dir, "s1")
    sdir = (proj_dir / ver.scene_file).parent
    html_out = compose(scene, sdir, tmp_path / "comp.html")
    res = render_page(html_out, scene, tmp_path / "frames", frames=[0, 15, 45, 85], mp4=False, probe=True)
    rep = verify(scene, sdir, render_result=res)
    assert rep.passed is True
    assert rep.layer_max_err_px <= 2.0
