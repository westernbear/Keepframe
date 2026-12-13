from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

import pytest

from keepframe.brand.schema import Brand, ColorEntry, LogoRef
from keepframe.creation.apply import create_scene
from keepframe.creation.fit import fit_texts
from keepframe.creation.schema import ContentPlan, Recolor, Replacement
from keepframe.edit.apply import text_width
from keepframe.ir.schema import Background, Canonical, Element, FontGuess, Keyframe, Scene, Track
from keepframe.ir.synth import make_reference_scene, render_frames
from keepframe.ir.tracks import element_bbox


def _reference(tmp_path: Path, *, n_titles: int = 2) -> tuple[Scene, Path]:
    root = tmp_path / "ref"
    scene = make_reference_scene(root=root, seed=7, n_titles=n_titles)
    for el in scene.elements:
        if el.id == "logo":
            el.label = "logo"
    return scene, root


def _brand(colors: list[tuple[str, float]] | None = None) -> Brand:
    return Brand(
        url="https://acme.test", name="Acme Cloud", tagline="Analytics for teams.",
        description="Acme Cloud launches analytics for teams. Try it today.",
        logo=LogoRef(source="json_ld", file="logo.png", format="png", width=64, height=64),
        colors=[ColorEntry(hex=hex_value, weight=weight, source="meta") for hex_value, weight in (colors or [])],
    )


def _brand_dir(tmp_path: Path) -> Path:
    brand_dir = tmp_path / "brand"
    brand_dir.mkdir(parents=True, exist_ok=True)
    image = np.zeros((64, 64, 4), dtype=np.uint8)
    image[:, :, 0], image[:, :, 1], image[:, :, 2], image[:, :, 3] = 204, 102, 51, 255
    ok, buffer = cv2.imencode(".png", image)
    assert ok
    (brand_dir / "logo.png").write_bytes(buffer.tobytes())
    return brand_dir


def _titles(scene: Scene):
    return [el for el in scene.elements if el.kind == "text" and el.canonical.text]


def _dark(scene: Scene) -> Scene:
    return scene.model_copy(update={"background": Background(kind="color", value="#101418")})


def test_fit_title_expand(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    title = _titles(ref)[0]
    orig_width = float(title.canonical.width)
    # Slightly too wide for the 268px box at 49px, well inside the 1.25x expand allowance.
    plan = ContentPlan(
        replacements=[Replacement(element_id=title.id, text="Acme Clouds")],
        logo_element="logo",
    )

    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), fit=True)

    created = out.element(title.id)
    assert created.canonical.width <= 1.25 * orig_width + 1e-6
    measured = text_width(created, created.canonical.text or "", scene_dir=tmp_path / "created")
    shrank = float(created.canonical.font.size_px if created.canonical.font else 32.0) < float(title.canonical.font.size_px)
    assert measured <= float(created.canonical.width) + 2 or shrank
    assert f"fit:expand:{title.id}" in report["fit"] or f"fit:shrink:{title.id}" in report["fit"]


def test_fit_body_shrink_or_wrap(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    _first, body = _titles(ref)
    orig_size = float(body.canonical.font.size_px if body.canonical.font else 32.0)
    orig_height = float(body.canonical.height)
    plan = ContentPlan(
        replacements=[Replacement(element_id=body.id,
                                  text="Analytics dashboards for modern teams everywhere today")],
        logo_element="logo",
    )

    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), fit=True)

    created = out.element(body.id)
    new_size = float(created.canonical.font.size_px if created.canonical.font else 32.0)
    line_height = orig_height  # the reference body is a single line
    assert new_size < orig_size or float(created.canonical.height) <= 2 * line_height + 2
    assert not any(code.startswith("fit:overflow") for code in report["fit"])


def test_fit_overlap_reports_or_resolves_and_renders(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    first, second = _titles(ref)
    # Force both titles onto the same centre so their boxes collide at rest.
    for el in (first, second):
        el.tracks["x"] = Track(keys=[Keyframe(t=0, v=320.0)])
        el.tracks["y"] = Track(keys=[Keyframe(t=0, v=180.0)])
        el.visible = (0, ref.frames - 1)
    plan = ContentPlan(
        replacements=[
            Replacement(element_id=first.id, text="Acme Clouds Launching Soon Today For Everyone"),
            Replacement(element_id=second.id, text="Analytics dashboards for modern teams everywhere"),
        ],
        logo_element="logo",
    )

    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), fit=True)

    created = [out.element(first.id), out.element(second.id)]
    box_a, box_b = (element_bbox(el, 2, out.size) for el in created)
    area = lambda b: max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    inter = max(0.0, min(box_a[2], box_b[2]) - max(box_a[0], box_b[0])) * max(
        0.0, min(box_a[3], box_b[3]) - max(box_a[1], box_b[1]))
    resolved = inter <= 0.10 * min(area(box_a), area(box_b))
    assert resolved or any(code.startswith("fit:overlap:") for code in report["fit"])
    frames = render_frames(out, tmp_path / "created", [0, 30, 59])
    assert len(frames) == 3
    assert all(isinstance(frame, np.ndarray) and frame.shape == (360, 640, 3) for frame in frames)


def test_colour_apply_dark_background(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    ref = _dark(ref)
    title = ref.element(_titles(ref)[0].id)
    title.canonical.color = "#ff0000"  # the most saturated reference colour
    brand = _brand(colors=[("#333333", 10.0), ("#00ff00", 1.0)])  # vivid green wins on saturation
    plan = ContentPlan(
        replacements=[Replacement(element_id=title.id, text="Acme Cloud")],
        logo_element="logo",
    )

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), brand_accent=True)

    assert out.element(title.id).canonical.color == "#00ff00"
    assert f"colour:applied:{title.id}" in report["colour"]


def test_colour_contrast_gate(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    ref = _dark(ref)
    title = ref.element(_titles(ref)[0].id)
    title.canonical.color = "#ff0000"
    brand = _brand(colors=[("#1a1a2e", 1.0)])  # close in luminance to #101418: must fail the gate
    plan = ContentPlan(
        replacements=[Replacement(element_id=title.id, text="Acme Cloud")],
        logo_element="logo",
    )

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), brand_accent=True)

    assert out.element(title.id).canonical.color == "#ff0000"
    assert f"colour:contrast:{title.id}" in report["colour"]


def test_colour_sprite_exact_match(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    ref = _dark(ref)
    title = ref.element(_titles(ref)[0].id)
    title.canonical.color = "#ff0000"
    s1, s2 = ref.element("s1"), ref.element("s2")
    s1.canonical.color = "#ff0000"  # exactly the reference accent
    s2.canonical.color = "#00ff00"  # a different colour: never approximated
    s2_texture = s2.canonical.texture
    brand = _brand(colors=[("#ffff00", 1.0)])
    plan = ContentPlan(replacements=[], logo_element="logo")

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), brand_accent=True)

    assert out.element("s1").canonical.color == "#ffff00"
    assert "colour:applied:s1" in report["colour"]
    assert out.element("s2").canonical.color == "#00ff00"
    assert out.element("s2").canonical.texture == s2_texture


def test_create_defaults_colour_off_and_report_keys(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    colours_before = {el.id: el.canonical.color for el in ref.elements}
    title = _titles(ref)[0]
    brand = _brand(colors=[("#00ff00", 1.0)])
    plan = ContentPlan(
        replacements=[Replacement(element_id=title.id, text="Acme Cloud")],
        logo_element="logo",
    )

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path))

    assert "fit" in report and "colour" in report
    assert report["colour"] == []
    assert {el.id: el.canonical.color for el in out.elements} == colours_before


def test_explicit_recolor_wins_over_brand_accent_and_fit(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    ref = _dark(ref)
    title = ref.element(_titles(ref)[0].id)
    title.canonical.color = "#ff0000"
    brand = _brand(colors=[("#00ff00", 1.0)])
    plan = ContentPlan(
        replacements=[Replacement(element_id=title.id, text="Acme Cloud")],
        logo_element="logo",
        recolor=[Recolor(element_id=title.id, hex="#112233")],
    )

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), fit=True, brand_accent=True)

    assert f"colour:applied:{title.id}" in report["colour"]
    assert report["recolor"] == 1
    assert out.element(title.id).canonical.color == "#112233"


def test_render_after_fit_and_colour(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    ref = _dark(ref)
    first, second = _titles(ref)
    first.canonical.color = "#ff0000"
    brand = _brand(colors=[("#00ff00", 1.0)])
    plan = ContentPlan(
        replacements=[
            Replacement(element_id=first.id, text="Acme Clouds"),
            Replacement(element_id=second.id, text="Analytics for teams everywhere today"),
        ],
        logo_element="logo",
    )

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), fit=True, brand_accent=True)

    assert f"colour:applied:{first.id}" in report["colour"]
    mid = out.frames // 2
    frames = render_frames(out, tmp_path / "created", [0, mid, out.frames - 1])
    assert len(frames) == 3
    assert all(isinstance(frame, np.ndarray) and frame.shape == (360, 640, 3) for frame in frames)


def _custom_text(eid: str, text: str, *, x: float, y: float, width: float, height: float,
                 size: int, visible: tuple[int, int] = (0, 59)) -> Element:
    return Element(
        id=eid, kind="text", visible=visible,
        canonical=Canonical(width=width, height=height, text=text,
                            font=FontGuess(family_guess="sans-serif", weight=700, size_px=size),
                            color="#ffffff"),
        tracks={"x": Track(keys=[Keyframe(t=0, v=x)]), "y": Track(keys=[Keyframe(t=0, v=y)])},
    )


def _custom_scene(elements: list[Element]) -> Scene:
    return Scene(id="custom", size=(640, 360), fps=30.0, frames=60,
                 background=Background(kind="color", value="#101418"), elements=elements)


def test_fit_title_expand_rejected_on_projected_margins(tmp_path):
    """Review #5/#6a: a title scaled 3x projects its proposed expand box far past the scene
    margins even though the measured width fits the 1.25x canonical allowance — the expand is
    rejected on the PROJECTED box and the font shrinks instead."""
    ref, ref_dir = _reference(tmp_path)
    title = _titles(ref)[0]
    title.tracks["sx"] = Track(keys=[Keyframe(t=0, v=3.0)])
    plan = ContentPlan(replacements=[Replacement(element_id=title.id, text="Acme Clouds")],
                       logo_element="logo")

    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), fit=True)

    assert f"fit:expand:{title.id}" not in report["fit"]
    assert f"fit:shrink:{title.id}" in report["fit"]


def test_fit_overlap_resolved_to_collision_free_width(tmp_path):
    """Review #5/#6b: a/b overlap by 85px horizontally (and a sliver vertically). The later
    element's box is set to the collision-free width (200 - 85 = 115) and the recheck passes,
    so the code is overlap_resolved, not the residual overlap."""
    a = _custom_text("a", "Alpha", x=200.0, y=150.0, width=200, height=100, size=30)
    b = _custom_text("b", "Beta team", x=315.0, y=210.0, width=200, height=40, size=20,
                     visible=(10, 59))
    scene = _custom_scene([a, b])
    out_dir = tmp_path / "created"
    out_dir.mkdir()

    codes = fit_texts(scene, out_dir)

    assert "fit:overlap_resolved:a+b" in codes
    assert "fit:overlap:a+b" not in codes
    assert b.canonical.width == pytest.approx(115.0)
    box_a, box_b = (element_bbox(el, 12, scene.size) for el in (a, b))
    area = lambda bx: max(0.0, bx[2] - bx[0]) * max(0.0, bx[3] - bx[1])
    inter = max(0.0, min(box_a[2], box_b[2]) - max(box_a[0], box_b[0])) * max(
        0.0, min(box_a[3], box_b[3]) - max(box_a[1], box_b[1]))
    assert inter <= 0.10 * min(area(box_a), area(box_b))


def test_fit_wrap_vertical_overflow(tmp_path):
    """Review #5/#6c: wrapping a long line at a bottom-anchored element makes the projected
    box leave the scene vertically (horizontally it fits), so overflow is recorded."""
    el = _custom_text("note", "Alpha beta gamma delta", x=320.0, y=330.0, width=150, height=50, size=40)
    scene = _custom_scene([el])
    out_dir = tmp_path / "created"
    out_dir.mkdir()

    codes = fit_texts(scene, out_dir)

    assert "fit:wrap:note" in codes
    assert "fit:overflow:note" in codes
    x0, y0, x1, y1 = element_bbox(el, 2, scene.size)
    assert y1 > 360 - 0.04 * 360  # the wrapped projected box really does breach the bottom margin


def test_colour_unknown_background_recorded(tmp_path):
    """Review #7: on an image background the sampled colour is unknown — recorded as
    colour:unknown_bg:<id> and never applied (no contrast code, colour unchanged)."""
    ref, ref_dir = _reference(tmp_path)
    ref = ref.model_copy(update={"background": Background(kind="image", value="assets/bg.png")})
    title = _titles(ref)[0]
    title.canonical.color = "#ff0000"
    brand = _brand(colors=[("#00ff00", 1.0)])
    plan = ContentPlan(replacements=[Replacement(element_id=title.id, text="Acme Cloud")],
                       logo_element="logo")

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), brand_accent=True)

    assert f"colour:unknown_bg:{title.id}" in report["colour"]
    assert f"colour:contrast:{title.id}" not in report["colour"]
    assert f"colour:applied:{title.id}" not in report["colour"]
    assert out.element(title.id).canonical.color == "#ff0000"


def test_colour_background_role_excluded(tmp_path):
    """Review #7: an element with role == "background" is excluded explicitly, even when its
    colour exactly matches the reference accent."""
    ref, ref_dir = _reference(tmp_path)
    ref = _dark(ref)
    title = _titles(ref)[0]
    title.canonical.color = "#ff0000"
    sprite = ref.element("s1")
    sprite.role = "background"
    sprite.canonical.color = "#ff0000"
    brand = _brand(colors=[("#ffff00", 1.0)])
    plan = ContentPlan(replacements=[Replacement(element_id=title.id, text="Acme Cloud")],
                       logo_element="logo")

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), brand_accent=True)

    assert out.element("s1").canonical.color == "#ff0000"
    assert not any(code.endswith(":s1") for code in report["colour"])


def test_fit_single_word_does_not_mid_split(tmp_path):
    el = _custom_text("brand", "Keepframe", x=320.0, y=180.0, width=90, height=50, size=60)
    scene = _custom_scene([el])
    out_dir = tmp_path / "created"
    out_dir.mkdir()

    codes = fit_texts(scene, out_dir)

    assert "fit:wrap:brand" not in codes
    assert "\n" not in (el.canonical.text or "")


def test_colour_samples_image_background_when_present(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    (ref_dir / "assets").mkdir(exist_ok=True)
    plate = np.full((360, 640, 3), (24, 18, 14), dtype=np.uint8)
    assert cv2.imwrite(str(ref_dir / "assets" / "plate.png"), plate)
    ref = ref.model_copy(update={"background": Background(kind="image", value="assets/plate.png")})
    title = _titles(ref)[0]
    title.canonical.color = "#ff0000"
    brand = _brand(colors=[("#ffb020", 1.0)])
    plan = ContentPlan(replacements=[Replacement(element_id=title.id, text="Keepframe")], logo_element="logo")

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path), brand_accent=True)

    assert f"colour:applied:{title.id}" in report["colour"]
    assert out.element(title.id).canonical.color == "#ffb020"


def test_create_clean_flags(tmp_path):
    from keepframe.polish.check import check_scene

    ref, ref_dir = _reference(tmp_path, n_titles=1)
    (ref_dir / "assets").mkdir(exist_ok=True)
    plate = np.full((360, 640, 3), (25, 22, 18), dtype=np.uint8)
    assert cv2.imwrite(str(ref_dir / "assets" / "plate.png"), plate)
    ref = ref.model_copy(update={"background": Background(kind="image", value="assets/plate.png")})
    t1 = _titles(ref)[0]
    t1.tracks["sx"] = Track(keys=[Keyframe(t=0, v=0.35), Keyframe(t=15, v=0.8)])
    t1.tracks["sy"] = Track(keys=[Keyframe(t=0, v=1.0)])
    noise_t = _custom_text("noise_txt", "hhhh", x=100.0, y=300.0, width=80, height=50, size=140)
    noise_s = Element(id="noise_sp", kind="sprite", visible=(0, 10), confidence=0.2,
                      canonical=Canonical(width=40, height=40))
    ref.elements.extend([noise_t, noise_s])
    brand = _brand(colors=[("#ffb020", 1.0)]).model_copy(update={"fonts": ["Inter"]})
    plan = ContentPlan(replacements=[Replacement(element_id=t1.id, text="Keepframe"),
                                     Replacement(element_id="noise_txt", text="Ignored")],
                       logo_element="logo")

    out, report = create_scene(
        ref, ref_dir, brand, plan, out_dir=tmp_path / "created", brand_dir=_brand_dir(tmp_path),
        brand_accent=True, sanitize_tracks=True, brand_fonts=True, clean_plate=True, drop_noise=True,
    )

    assert report["dropped_noise"] == 2
    assert report["plate_cleaned"] is True
    assert report["sanitized"] >= 1
    assert report["fonts_unified"] >= 1
    assert out.background.kind == "gradient"
    assert "noise_txt" not in {e.id for e in out.elements}
    assert "noise_sp" not in {e.id for e in out.elements}
    assert out.element(t1.id).canonical.font.family_guess == "Inter"
    assert not [f for f in check_scene(out) if f.code == "text_aspect_distortion"]
