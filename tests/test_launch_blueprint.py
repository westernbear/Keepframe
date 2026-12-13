"""Tests for shot-level reference blueprint extraction (`keepframe.launch.blueprint`)."""
from __future__ import annotations

import json
from pathlib import Path

from keepframe.launch import style
from keepframe.launch.blueprint import SCHEMA, extract_blueprint
from keepframe.launch.verify import make_synthetic_references


def test_blueprint_distinguishes_calm_vs_energetic_references(tmp_path: Path) -> None:
    calm_ref, bright_ref = make_synthetic_references(tmp_path / "refs")

    bp_calm = extract_blueprint(calm_ref, out_dir=tmp_path / "calm_out", ocr_ref=True)
    bp_bright = extract_blueprint(bright_ref, out_dir=tmp_path / "bright_out", ocr_ref=True)

    assert bp_calm["schema"] == SCHEMA
    assert bp_bright["schema"] == SCHEMA
    assert (tmp_path / "calm_out" / "blueprint.json").is_file()
    assert (tmp_path / "bright_out" / "blueprint.json").is_file()

    # UTF-8 JSON round-trip check
    loaded = json.loads((tmp_path / "calm_out" / "blueprint.json").read_text(encoding="utf-8"))
    assert loaded["schema"] == SCHEMA

    # Strict superset of style.measure() keys
    ref_style = style.measure(calm_ref)
    for key in ref_style:
        assert key in bp_calm, f"missing style key in blueprint: {key}"

    # Calm dark vs energetic bright separation
    assert bp_calm["theme_mode"] == "dark"
    assert bp_calm["motion_grammar"]["calm"] is True
    assert bp_bright["theme_mode"] in ("light", "colorful")
    assert any(p != "dark" for p in bp_bright["polarity_arc"])
    assert bp_bright["n_shots"] > bp_calm["n_shots"]
    assert bp_bright["asl"] < bp_calm["asl"]
    assert bp_bright["motion_mean"] > bp_calm["motion_mean"]
    assert sum(s["rel_dur"] for s in bp_bright["shots"]) > 0.98

    # Per-shot metadata completeness
    for s in bp_bright["shots"]:
        assert s["polarity"] in ("dark", "light", "accent")
        assert s["transition_in"]["type"] in ("cut", "whip", "slide", "zoom", "fade")
        assert s["motion"]["ease_profile"] in ("snappy", "bouncy", "cinematic", "smooth")
        assert s["archetype"]


def test_blueprint_fails_soft_on_missing_or_corrupt_video(tmp_path: Path) -> None:
    missing = extract_blueprint(tmp_path / "nonexistent.mp4")
    assert missing["schema"] == SCHEMA
    assert missing["error"] == "missing_video"
    assert missing["messages"]

    corrupt_path = tmp_path / "corrupt.mp4"
    corrupt_path.write_bytes(b"not a valid mp4 file")
    corrupt = extract_blueprint(corrupt_path)
    assert corrupt["schema"] == SCHEMA
    assert "error" in corrupt
    assert corrupt["messages"]
