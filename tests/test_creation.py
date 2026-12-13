from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from keepframe.brand.schema import Brand, LogoRef
from keepframe.creation.apply import create_scene
from keepframe.creation.plan import build_plan, fallback_plan, llm_plan
from keepframe.creation.schema import ContentPlan, Recolor, Replacement, save_plan
from keepframe.ir.schema import Scene
from keepframe.ir.synth import make_reference_scene, render_frames
from keepframe.session.llm import AssistantReply


def _reference(tmp_path: Path, *, n_titles: int = 2) -> tuple[Scene, Path]:
    # n_titles=2 so the tagline assignment has a second text element to land on.
    root = tmp_path / "ref"
    scene = make_reference_scene(root=root, seed=7, n_titles=n_titles)
    for el in scene.elements:
        if el.id == "logo":
            el.label = "logo"
    return scene, root


def _brand() -> Brand:
    return Brand(
        url="https://acme.test", name="Acme Cloud", tagline="Analytics for teams.",
        description="Acme Cloud launches analytics for teams. Try it today.",
        logo=LogoRef(source="json_ld", file="logo.png", format="png", width=64, height=64),
    )


def _brand_dir(tmp_path: Path) -> Path:
    brand_dir = tmp_path / "brand"
    brand_dir.mkdir(parents=True)
    image = np.zeros((64, 64, 4), dtype=np.uint8)
    image[:, :, 0], image[:, :, 1], image[:, :, 2], image[:, :, 3] = 204, 102, 51, 255
    ok, buffer = cv2.imencode(".png", image)
    assert ok
    (brand_dir / "logo.png").write_bytes(buffer.tobytes())
    return brand_dir


def _candidates(scene: Scene):
    texts = [el for el in scene.elements if el.kind == "text" and el.canonical.text]
    size = lambda el: float((el.canonical.font.size_px if el.canonical.font else None) or 32.0)
    return sorted(texts, key=lambda el: (-size(el), el.visible[0], el.id))


def _tracks(scene: Scene):
    return {
        el.id: {
            prop: [(key.t, key.v, key.ease) for key in track.keys]
            for prop, track in sorted(el.tracks.items())
        }
        for el in scene.elements
    }


class FakeLLM:
    """Returns queued contents in order, repeating the last one."""

    def __init__(self, outputs: list[str]):
        self.outputs = outputs
        self.calls = 0
        self.tools_seen: list[list] = []
        self.messages_seen: list[list[dict]] = []

    def complete(self, messages, tools):
        self.calls += 1
        self.tools_seen.append(tools)
        self.messages_seen.append(messages)
        return AssistantReply(content=self.outputs[min(self.calls - 1, len(self.outputs) - 1)])


def test_fallback_plan_assigns_title_tagline_and_logo(tmp_path):
    ref, _ = _reference(tmp_path)
    candidates = _candidates(ref)
    assert len(candidates) >= 2

    plan = fallback_plan(ref, _brand(), "")
    by_id = {r.element_id: r.text for r in plan.replacements}

    assert plan.source == "fallback"
    assert by_id[candidates[0].id] == "Acme Cloud"
    assert by_id[candidates[1].id] == "Analytics for teams."
    assert plan.logo_element == "logo"


def test_fallback_plan_sentences_and_unfilled_notes(tmp_path):
    ref, _ = _reference(tmp_path, n_titles=4)
    candidates = _candidates(ref)
    assert len(candidates) == 4

    brand = Brand(url="https://acme.test", name="Acme Cloud", tagline="",
                  description="Description sentence one. Description sentence two.")
    plan = fallback_plan(ref, brand, "Prompt sentence here.")
    by_id = {r.element_id: r.text for r in plan.replacements}
    assert by_id[candidates[0].id] == "Acme Cloud"
    assert by_id[candidates[1].id] == "Prompt sentence here."
    assert by_id[candidates[2].id] == "Description sentence one."
    assert by_id[candidates[3].id] == "Description sentence two."
    assert plan.notes == ""

    unfilled_brand = Brand(url="https://acme.test", name="Acme Cloud",
                           tagline="Tagline here.", description="")
    unfilled_plan = fallback_plan(ref, unfilled_brand, "")
    assert len(unfilled_plan.replacements) == 2
    assert unfilled_plan.notes == f"unfilled: {candidates[2].id},{candidates[3].id}"


def test_content_plan_round_trip_and_save_plan(tmp_path):
    from keepframe.creation import create_scene as package_create_scene

    assert callable(package_create_scene)
    assert Replacement(element_id=" title1 ", text="  Hello  ").text == "Hello"
    assert Recolor(element_id="title1", hex="#ABC").hex == "#aabbcc"
    assert Recolor(element_id="title1", hex="#533AFD").hex == "#533afd"
    with pytest.raises(ValidationError):
        ContentPlan(replacements=[Replacement(element_id="title1", text="One"),
                                  Replacement(element_id="title1", text="Two")])

    plan = ContentPlan(
        replacements=[Replacement(element_id="title1", text="Acme Cloud Launch")],
        logo_element="logo",
        recolor=[Recolor(element_id="title1", hex="#112233")],
        source="llm",
    )
    data = plan.model_dump(by_alias=True)
    assert data["schema"] == "keepframe.plan/1"
    assert ContentPlan.model_validate(data) == plan

    path = save_plan(plan, tmp_path / "nested" / "plan.json")
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == "keepframe.plan/1"
    assert ContentPlan.model_validate(json.loads(path.read_text(encoding="utf-8"))) == plan


def test_create_scene_inherits_structure_and_renders(tmp_path):
    ref, ref_dir = _reference(tmp_path)
    brand = _brand()
    plan = fallback_plan(ref, brand, "")
    planned = {r.element_id: r.text for r in plan.replacements}
    orig_logo = ref.element("logo")
    orig_area = orig_logo.canonical.width * orig_logo.canonical.height

    out, report = create_scene(ref, ref_dir, brand, plan, out_dir=tmp_path / "created",
                               brand_dir=_brand_dir(tmp_path))

    assert out.id == "created"
    for el in out.elements:
        if el.kind == "text":
            assert el.canonical.text == planned[el.id]
    logo = out.element("logo")
    assert logo.canonical.texture != orig_logo.canonical.texture
    assert logo.canonical.texture == "assets/logo.brand.png"
    assert logo.canonical.width * logo.canonical.height <= orig_area + 1e-6
    assert [el.visible for el in out.elements] == [el.visible for el in ref.elements]
    assert _tracks(out) == _tracks(ref)
    assert report["scene_id"] == "created"
    assert report["replaced"] == len(planned)
    assert report["recolor"] == 0
    assert report["logo_replaced"] is True
    assert report["skipped"] == []
    assert report["colour"] == []
    # the two synthetic titles cross during title2's entrance; the fit pass reports it
    assert report["fit"] == ["fit:expand:title1", "fit:shrink:title2", "fit:overlap:title1+title2"]

    frames = render_frames(out, tmp_path / "created", [0, 30, 59])
    assert len(frames) == 3
    assert all(frame.shape == (360, 640, 3) for frame in frames)


def test_create_scene_recolor_and_skips(tmp_path):
    ref, ref_dir = _reference(tmp_path, n_titles=1)
    plan = ContentPlan(
        replacements=[Replacement(element_id="missing", text="X"),
                      Replacement(element_id="s1", text="Nope")],
        logo_element="logo",
        recolor=[Recolor(element_id="title1", hex="#112233"),
                 Recolor(element_id="missing2", hex="#000000")],
    )

    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=tmp_path / "created",
                               brand_dir=tmp_path / "brand")

    assert out.element("title1").canonical.color == "#112233"
    assert report["replaced"] == 0
    assert report["recolor"] == 1
    assert report["logo_replaced"] is False
    assert report["skipped"] == ["missing_element:missing", "not_text:s1",
                                 "no_logo_asset", "missing_element:missing2"]


def test_llm_plan_repairs_invalid_output(tmp_path):
    ref, _ = _reference(tmp_path, n_titles=1)
    title_id = _candidates(ref)[0].id
    bad = json.dumps({"replacements": [{"element_id": "nope", "text": "Broken"}]})
    good = json.dumps({"replacements": [{"element_id": title_id, "text": "Acme Cloud Launch"}]})
    fake = FakeLLM([bad, good])

    plan = llm_plan(ref, _brand(), "launch the analytics product", fake)

    assert fake.calls == 2
    assert fake.tools_seen == [[], []]
    assert plan is not None
    assert plan.source == "llm"
    assert [(r.element_id, r.text) for r in plan.replacements] == [(title_id, "Acme Cloud Launch")]

    first_user = fake.messages_seen[0][1]["content"]
    assert "current text:" in first_user
    assert "logo element: logo" in first_user
    assert "Acme Cloud" in first_user
    assert "user prompt: launch the analytics product" in first_user

    repair_user = fake.messages_seen[1][1]["content"]
    assert "unknown element_id: nope" in repair_user
    assert bad in repair_user
    assert "수정된 JSON만 반환하라" in repair_user


def test_build_plan_falls_back_when_llm_always_garbage(tmp_path):
    ref, _ = _reference(tmp_path)
    fake = FakeLLM(["not json at all"])

    plan = build_plan(ref, _brand(), "launch it", fake)

    assert fake.calls == 6   # narrative ladder (1 + 2 repairs) then flat planner (1 + 2)
    assert plan.source == "fallback"
    assert {r.element_id: r.text for r in plan.replacements}[_candidates(ref)[0].id] == "Acme Cloud"

    without_llm = build_plan(ref, _brand(), "launch it")
    assert without_llm.source == "fallback"

def test_fallback_pool_fills_many_slots_with_distinct_copy(tmp_path):
    """A busy scene (more text slots than sentences) still gets distinct brand copy: the pool
    re-flows the user's own prompt/tagline/description into phrases and word chunks."""
    ref = make_reference_scene(tmp_path, seed=7, n_titles=4)
    plan = fallback_plan(ref, _brand(), prompt="Launch the new analytics dashboard. Built for teams. Ship faster.")
    texts = [r.text for r in plan.replacements]
    assert plan.notes == ""                      # every slot filled
    casefolded = [t.casefold() for t in texts]
    assert len(casefolded) == len(set(casefolded))   # no copy reused
    assert all(ref_text not in texts for ref_text in
               [el.canonical.text for el in ref.elements if el.kind == "text"])
