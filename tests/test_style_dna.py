from __future__ import annotations
import json
import cv2
import numpy as np
import pytest
from keepframe.ir.schema import Background, Canonical, Element, FontGuess, Gradient, GradientStop, Keyframe, Scene, Track
from keepframe.ir.tracks import PRESET_EASES
from keepframe.style.extract import extract_style
from keepframe.style.metrics import compare, palette_distance, text_overlap
from keepframe.style.schema import PaletteEntry, StyleDNA

# Sprite colours as (BGR written by cv2) -> (RGB hex expected back).
SPRITE1_BGR = (32, 64, 255)    # RGB #ff4020
SPRITE2_BGR = (96, 200, 32)   # RGB #20c860


def _write_solid(path, width: int, height: int, bgr: tuple[int, int, int]) -> None:
    img = np.full((height, width, 3), bgr, dtype=np.uint8)
    assert cv2.imwrite(str(path), img)


def make_scene(tmp_path):
    _write_solid(tmp_path / "s1.png", 40, 30, SPRITE1_BGR)
    _write_solid(tmp_path / "s2.png", 60, 50, SPRITE2_BGR)
    sprite1 = Element(
        id="s1", kind="sprite",
        canonical=Canonical(width=40, height=30, texture="s1.png"),
        visible=(0, 59),
        tracks={"x": Track(keys=[Keyframe(t=0, v=0.0, ease=PRESET_EASES["out_cubic"]),
                                  Keyframe(t=30, v=100.0)])},
    )
    sprite2 = Element(
        id="s2", kind="sprite",
        canonical=Canonical(width=60, height=50, texture="s2.png"),
        visible=(10, 59),
    )
    text = Element(
        id="t1", kind="text",
        canonical=Canonical(width=400, height=60, text="Hello world launch",
                            font=FontGuess(family_guess="Inter", weight=700, size_px=48),
                            color="#ffffff", style=None),
        visible=(20, 59),
        tracks={"opacity": Track(keys=[Keyframe(t=0, v=0.0, ease=PRESET_EASES["out_quad"]),
                                         Keyframe(t=30, v=1.0)])},
    )
    return Scene(id="style-scene", size=(1280, 720), fps=30, frames=60,
                 background=Background(kind="color", value="#101418"),
                 elements=[sprite1, sprite2, text])


def test_extract_style(tmp_path):
    dna = extract_style(make_scene(tmp_path), scene_dir=tmp_path)

    assert dna.ease_hist == {"out_cubic": 0.5, "out_quad": 0.5}
    assert dna.durations_s == [1.0, 1.0]
    assert dna.counts == {"elements": 3, "text": 1, "sprite": 2, "ui": 0, "logo": 0}

    assert len(dna.typography) == 1
    face = dna.typography[0]
    assert face.family == "Inter"
    assert face.weight == 700
    assert face.count == 1
    assert face.sizes == [48.0]
    assert face.tracking_em == [0.0]

    background = [e for e in dna.palette if e.role == "background"]
    content = [e for e in dna.palette if e.role == "content"]
    assert len(background) == 1
    assert background[0].color == "#101418"
    assert dna.palette[0] is background[0]        # sorted desc: background carries the largest weight
    assert background[0].weight == max(e.weight for e in dna.palette)
    assert {e.color for e in content} == {"#ff4020", "#20c860", "#ffffff"}
    weights = [e.weight for e in dna.palette]
    assert weights == sorted(weights, reverse=True)
    assert sum(weights) == pytest.approx(1.0)

    assert dna.entrance_starts_s == [0.0, 0.3333, 0.6667]
    assert dna.stagger_gaps_s == [0.3333, 0.3333]

    assert dna.motion_mix
    assert sum(dna.motion_mix.values()) == pytest.approx(1.0)
    assert "translation" in dna.motion_mix


def test_extract_style_without_scene_dir_skips_textures(tmp_path):
    dna = extract_style(make_scene(tmp_path))     # no scene_dir: texture colours unavailable
    content_colours = {e.color for e in dna.palette if e.role == "content"}
    assert content_colours == {"#ffffff"}
    background = [e for e in dna.palette if e.role == "background"]
    assert background and background[0].color == "#101418"
    assert background[0].weight == max(e.weight for e in dna.palette)


def test_extract_style_gradient_background(tmp_path):
    scene = make_scene(tmp_path)
    scene.background = Background(kind="gradient", value="",
                                  gradient=Gradient(stops=[GradientStop(offset=0.0, color="#000000"),
                                                           GradientStop(offset=1.0, color="#ffffff")]))
    dna = extract_style(scene, scene_dir=tmp_path)
    background = [e for e in dna.palette if e.role == "background"]
    assert {e.color for e in background} == {"#000000", "#ffffff"}
    assert background[0].weight == pytest.approx(sum(e.weight for e in background) / 2)


def test_compare_identical(tmp_path):
    dna = extract_style(make_scene(tmp_path), scene_dir=tmp_path)
    result = compare(dna, dna)
    assert result["palette_distance"] == 0.0
    assert result["ease_hist_l1"] == 0.0
    assert result["duration_distance"] == 0.0
    assert result["stagger_distance"] == 0.0
    assert result["motion_mix_l1"] == 0.0
    assert result["typography_match"] == 1.0
    assert result["structure"] == {"fps_match": True, "frames_match": True,
                                   "counts_match": True, "entrances_match": True}
    assert result["originality_text_overlap"] == 0.0


def test_compare_mutations_are_positive(tmp_path):
    dna = extract_style(make_scene(tmp_path), scene_dir=tmp_path)

    ease_changed = dna.model_copy(deep=True)
    ease_changed.ease_hist = {"out_cubic": 1.0}
    assert compare(dna, ease_changed)["ease_hist_l1"] > 0

    duration_changed = dna.model_copy(deep=True)
    duration_changed.durations_s = [2.0, 2.0]
    assert compare(dna, duration_changed)["duration_distance"] > 0

    palette_changed = dna.model_copy(deep=True)
    top = palette_changed.palette[0]
    palette_changed.palette[0] = PaletteEntry(color="#ffffff", weight=top.weight, role=top.role)
    assert compare(dna, palette_changed)["palette_distance"] > 0


def test_text_overlap():
    close = text_overlap(["Hello world launch"], ["Hello world launch day"])
    far = text_overlap(["Hello world launch"], ["Totally different words here"])
    assert close > far
    assert text_overlap([], []) == 0.0
    assert text_overlap(["Hello world launch"], []) == 0.0


def test_style_dna_round_trip(tmp_path):
    dna = extract_style(make_scene(tmp_path), scene_dir=tmp_path)
    restored = StyleDNA.model_validate(json.loads(json.dumps(dna.model_dump(by_alias=True))))
    assert restored == dna
    assert restored.schema_version == "keepframe.style/1"


def test_palette_distance_is_weight_reshuffle_invariant():
    """Identical colour sets pair by nearest colour, not weight rank: a text re-render or logo
    swap shifts area weights without changing which colours exist, so the distance must stay 0."""
    blue = PaletteEntry(color="#101418", weight=0.9, role="background")
    red = PaletteEntry(color="#ff4020", weight=0.06, role="content")
    green = PaletteEntry(color="#20c860", weight=0.04, role="content")
    a = StyleDNA(scene_id="a", size=(640, 360), fps=30.0, frames=60, palette=[blue, red, green])
    # same three colours, weights reshuffled (background shrank, text grew)
    b = StyleDNA(scene_id="b", size=(640, 360), fps=30.0, frames=60,
                 palette=[PaletteEntry(color="#101418", weight=0.55, role="background"),
                          PaletteEntry(color="#ff4020", weight=0.35, role="content"),
                          PaletteEntry(color="#20c860", weight=0.10, role="content")])
    assert palette_distance(a, b) == 0.0

    # a genuinely different palette scores far above the same-colours case
    other = StyleDNA(scene_id="c", size=(640, 360), fps=30.0, frames=60,
                     palette=[PaletteEntry(color="#f4efe6", weight=0.9, role="background"),
                              PaletteEntry(color="#0033aa", weight=0.1, role="content")])
    assert palette_distance(a, other) > 20.0


def test_palette_distance_counts_unmatched_mass():
    """Review-reproduced false positives: an assignment metric scored both of these 0.0, letting
    radically different palettes pass the gate. Unmatched mass must cost its distance."""
    white = StyleDNA(scene_id="w", size=(640, 360), fps=30.0, frames=60,
                     palette=[PaletteEntry(color="#ffffff", weight=1.0, role="background")])
    # 100% white vs an EMPTY palette: maximal mismatch, not a perfect match
    empty = StyleDNA(scene_id="e", size=(640, 360), fps=30.0, frames=60, palette=[])
    assert palette_distance(white, empty) == 100.0
    # 100% white vs 1% white + 99% black: the black mass is unmatched and must dominate
    mixed = StyleDNA(scene_id="m", size=(640, 360), fps=30.0, frames=60,
                     palette=[PaletteEntry(color="#ffffff", weight=0.01, role="background"),
                              PaletteEntry(color="#000000", weight=0.99, role="background")])
    assert palette_distance(white, mixed) > 40.0
