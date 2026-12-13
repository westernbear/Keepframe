from __future__ import annotations

import json
from pathlib import Path

import pytest

from keepframe.brand.schema import Brand
from keepframe.creation.apply import create_scene
from keepframe.creation.narrative import assign_from_beats, narrative_plan, save_narrative  # noqa: F401  (save_narrative re-export sanity)
from keepframe.creation.narrative import Beat, NarrativePlan
from keepframe.creation.plan import _slots, _user_message, fallback_plan
from keepframe.creation.schema import ContentPlan, Replacement
from keepframe.ir.schema import Background, Canonical, Constraint, Element, FontGuess, Group, Keyframe, Scene, Track
from keepframe.ir.synth import make_text_texture, make_texture, render_frames
from keepframe.ir.tracks import element_bbox
from keepframe.session.llm import AssistantReply


def _track(v: float, *, t1: int = 59) -> Track:
    return Track(keys=[Keyframe(t=0, v=v), Keyframe(t=t1, v=v)])


def _text_el(eid: str, text: str, root: Path, *, width: float, x: float, y: float, size: int = 48) -> Element:
    make_text_texture(root / "assets" / f"{eid}.png", text, 40, (255, 255, 255))
    return Element(
        id=eid, kind="text", role="text", visible=(0, 59),
        canonical=Canonical(width=width, height=60, texture=f"assets/{eid}.png", text=text,
                            font=FontGuess(family_guess="sans-serif", weight=700, size_px=size),
                            color="#ffffff"),
        tracks={"x": _track(x), "y": Track(keys=[Keyframe(t=0, v=y)])},
    )


def _scene(tmp_path: Path, *, grouped: bool = True, incomplete: bool = False) -> tuple[Scene, Path]:
    """t1 'NEW' (bbox x 100..250) + t2 'LAUNCH' (x 270..520) as one text_fragments title, a standalone
    subtitle, and a sprite. t2 sits 10px lower, so the union box centre (310, 105) differs from t1's
    centre (175, 100) on both axes."""
    root = tmp_path / "ref"
    (root / "assets").mkdir(parents=True)
    make_texture(root / "assets" / "pic.png", "disc", 40, 40, (20, 200, 40))
    elements = [
        _text_el("t1", "NEW", root, width=150, x=175.0, y=100.0),
        _text_el("t2", "LAUNCH", root, width=250, x=395.0, y=110.0),
        _text_el("sub", "From today", root, width=160, x=320.0, y=200.0, size=24),
        Element(id="pic", kind="sprite", visible=(0, 59),
                canonical=Canonical(width=40, height=40, texture="assets/pic.png"),
                tracks={"x": _track(60.0), "y": Track(keys=[Keyframe(t=0, v=60.0)])}),
    ]
    # rename the subtitle's box height to its smaller size's (the builder uses 60 for every piece)
    elements[2].canonical.height = 30
    members = ["t1", "t2", "gone"] if incomplete else ["t1", "t2"]
    scene = Scene(
        id="grouped", size=(640, 360), fps=30.0, frames=60,
        background=Background(kind="color", value="#101418"), elements=elements,
        groups=[Group(id="g1", members=members, reason="text_fragments")] if (grouped or incomplete) else [],
        constraints=[Constraint(pred="type(m_t1_0)", keep=True),
                     Constraint(pred="type(m_t2_0)", keep=True),
                     Constraint(pred="type(m_sub_0)", keep=True)],
    )
    return scene, root


def _brand() -> Brand:
    return Brand(url="https://acme.test", name="Acme Cloud", tagline="Analytics for teams.", description="")


class FakeLLM:
    def __init__(self, outputs: list[str]):
        self.outputs = outputs
        self.calls = 0
        self.messages_seen: list[list[dict]] = []

    def complete(self, messages, tools):
        self.calls += 1
        self.messages_seen.append(messages)
        return AssistantReply(content=self.outputs[min(self.calls - 1, len(self.outputs) - 1)])


def _assert_merged(ref: Scene, out: Scene, report: dict, out_dir: Path) -> None:
    assert report["groups_merged"] == 1
    assert report["replaced"] == 1
    ids = [el.id for el in out.elements]
    assert "t1" in ids and "t2" not in ids and "sub" in ids and "pic" in ids
    survivor = out.element("t1")
    assert survivor.canonical.text == "Big Launch Day"
    assert not [g for g in out.groups if g.reason == "text_fragments" and len(g.members) <= 1]
    assert out.groups == []
    preds = [c.pred for c in out.constraints]
    assert preds == ["type(m_t1_0)", "type(m_sub_0)"]   # t2's fact pruned with the piece
    # tracks shifted (not rebuilt): x +135 to the union centre, y +5
    before = ref.element("t1")
    assert [(k.t, k.v) for k, b in zip(survivor.tracks["x"].keys, before.tracks["x"].keys)] == \
        [(b.t, pytest.approx(b.v + 135)) for b in before.tracks["x"].keys]
    assert survivor.tracks["y"].keys[0].v == pytest.approx(before.tracks["y"].keys[0].v + 5)
    # and the new bbox is centred where the pieces' union box was, at a frame showing both pieces
    union = [element_bbox(ref.element(m), 10) for m in ("t1", "t2")]
    ux = (min(b[0] for b in union) + max(b[2] for b in union)) / 2
    uy = (min(b[1] for b in union) + max(b[3] for b in union)) / 2
    x0, y0, x1, y1 = element_bbox(survivor, 10)
    assert abs((x0 + x1) / 2 - ux) < 2 and abs((y0 + y1) / 2 - uy) < 2
    frames = render_frames(out, out_dir, [0, 30, 59])
    assert len(frames) == 3 and all(f.shape == (360, 640, 3) for f in frames)


def test_slots_group_is_one_slot_with_whole_string(tmp_path):
    scene, _ = _scene(tmp_path)
    slots = _slots(scene)
    # size order: the 48px group representative first, then the 24px standalone; t2 has no slot of its own
    assert [(el.id, whole) for el, whole in slots] == [("t1", "NEW LAUNCH"), ("sub", "From today")]


def test_fallback_plan_emits_one_replacement_for_the_group(tmp_path):
    scene, _ = _scene(tmp_path)
    plan = fallback_plan(scene, _brand(), "")
    assert [(r.element_id, r.text) for r in plan.replacements] == [
        ("t1", "Acme Cloud"), ("sub", "Analytics for teams.")]


def test_assign_from_beats_targets_the_representative(tmp_path):
    scene, _ = _scene(tmp_path)
    narrative = NarrativePlan(
        title="Title Here", tagline="Tagline here",
        beats=[Beat(beat_id="b1", message="Hook", copy=["Copy one"])])
    plan = assign_from_beats(narrative, scene, _brand())
    assert [(r.element_id, r.text) for r in plan.replacements] == [
        ("t1", "Title Here"), ("sub", "Tagline here")]


def test_user_message_marks_the_group_slot(tmp_path):
    scene, _ = _scene(tmp_path)
    msg = _user_message(scene, _brand(), "launch it")
    assert "t1" in msg and "group: 'NEW LAUNCH'" in msg
    assert "sub" in msg and "current:" in msg
    assert "logo element: none" in msg


def test_narrative_coverage_counts_the_group_once(tmp_path):
    scene, _ = _scene(tmp_path)
    # 3 raw text elements but 2 slots: 2 copy lines are enough (no repair round)
    payload = {"title": "Title Here", "tagline": "Tagline here", "call_to_action": "",
               "beats": [{"beat_id": "b1", "message": "Only beat", "copy": ["Copy one", "Copy two"]}]}
    fake = FakeLLM([json.dumps(payload)])
    plan = narrative_plan(scene, _brand(), "launch it", fake)
    assert plan is not None and fake.calls == 1
    user = fake.messages_seen[0][1]["content"]
    assert "text slots: 2" in user and "group: 'NEW LAUNCH'" in user


@pytest.mark.parametrize("named", ["t1", "t2"])
def test_create_scene_merges_group_named_by_any_member(tmp_path, named):
    ref, ref_dir = _scene(tmp_path)
    plan = ContentPlan(replacements=[Replacement(element_id=named, text="Big Launch Day")])
    out_dir = tmp_path / "created"
    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=out_dir)
    _assert_merged(ref, out, report, out_dir)


def test_create_scene_group_last_replacement_wins(tmp_path):
    ref, ref_dir = _scene(tmp_path)
    plan = ContentPlan(replacements=[Replacement(element_id="t1", text="First Title"),
                                     Replacement(element_id="t2", text="Big Launch Day")])
    out_dir = tmp_path / "created"
    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=out_dir)
    assert report["skipped"][0] == "group:merged:t1"
    _assert_merged(ref, out, report, out_dir)


def test_create_scene_without_groups_is_unchanged(tmp_path):
    ref, ref_dir = _scene(tmp_path, grouped=False)
    plan = ContentPlan(replacements=[Replacement(element_id="t1", text="Big Launch Day")])
    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=tmp_path / "created")
    assert report["groups_merged"] == 0 and report["replaced"] == 1
    assert [el.id for el in out.elements] == ["t1", "t2", "sub", "pic"]
    assert out.element("t1").canonical.text == "Big Launch Day"
    assert out.element("t2").canonical.text == "LAUNCH"


def _union_box(ref: Scene) -> tuple[float, float, float, float]:
    boxes = [element_bbox(ref.element(m), 10) for m in ("t1", "t2")]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def test_create_scene_merged_survivor_scaled_recentre(tmp_path):
    """Review #5/#6d: with the survivor scaled sx=2/sy=1.5, the union box is converted to the
    survivor's LOCAL dimensions (proj_w/sx, proj_h/sy) before the re-centre shift, so the
    survivor's projected box spans the pieces' union and stays centred on it."""
    ref, ref_dir = _scene(tmp_path)
    survivor_ref = ref.element("t1")
    survivor_ref.tracks["sx"] = Track(keys=[Keyframe(t=0, v=2.0)])
    survivor_ref.tracks["sy"] = Track(keys=[Keyframe(t=0, v=1.5)])
    ux0, uy0, ux1, uy1 = _union_box(ref)

    plan = ContentPlan(replacements=[Replacement(element_id="t1", text="Big Day")])
    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=tmp_path / "created")

    assert report["groups_merged"] == 1
    survivor = out.element("t1")
    assert survivor.canonical.text == "Big Day"
    assert survivor.canonical.width == pytest.approx((ux1 - ux0) / 2.0)
    assert survivor.canonical.height == pytest.approx((uy1 - uy0) / 1.5)
    x0, y0, x1, y1 = element_bbox(survivor, 10)
    assert abs((x0 + x1) / 2 - (ux0 + ux1) / 2) < 2
    assert abs((y0 + y1) / 2 - (uy0 + uy1) / 2) < 2
    assert abs((x1 - x0) - (ux1 - ux0)) < 2
    assert abs((y1 - y0) - (uy1 - uy0)) < 2


def test_create_scene_merged_survivor_rotated_recentre(tmp_path):
    """Review #5/#6d: a survivor rotated 90 degrees gets the union extents rotated back into
    its local frame (local_w = proj_h, local_h = proj_w at rot=90), applied before the shift,
    so its projected box still spans and centres on the pieces' union."""
    ref, ref_dir = _scene(tmp_path)
    ref.element("t1").tracks["rot"] = Track(keys=[Keyframe(t=0, v=90.0)])
    ux0, uy0, ux1, uy1 = _union_box(ref)

    plan = ContentPlan(replacements=[Replacement(element_id="t1", text="Big")])
    out, report = create_scene(ref, ref_dir, _brand(), plan, out_dir=tmp_path / "created")

    assert report["groups_merged"] == 1
    survivor = out.element("t1")
    assert survivor.canonical.text == "Big"
    assert survivor.canonical.width == pytest.approx(uy1 - uy0)
    assert survivor.canonical.height == pytest.approx(ux1 - ux0)
    x0, y0, x1, y1 = element_bbox(survivor, 10)
    assert abs((x0 + x1) / 2 - (ux0 + ux1) / 2) < 2
    assert abs((y0 + y1) / 2 - (uy0 + uy1) / 2) < 2
    assert abs((x1 - x0) - (ux1 - ux0)) < 2
    assert abs((y1 - y0) - (uy1 - uy0)) < 2


def test_incomplete_group_yields_no_slot_for_its_members(tmp_path):
    # Spec-literal choice (see plan._slots): a text_fragments group whose members are not all present is
    # not a slot, and its present members are members of a group, so they are not standalone slots either.
    scene, _ = _scene(tmp_path, incomplete=True)
    assert [(el.id, whole) for el, whole in _slots(scene)] == [("sub", "From today")]
