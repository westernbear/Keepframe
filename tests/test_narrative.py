from __future__ import annotations

import json
from pathlib import Path

import pytest

from keepframe.brand.schema import Brand, LogoRef
from keepframe.creation.narrative import Beat, NarrativePlan, assign_from_beats, narrative_plan, save_narrative
from keepframe.creation.plan import build_plan, fallback_plan
from keepframe.ir.schema import Background, Canonical, Element, FontGuess, Scene
from keepframe.ir.synth import make_reference_scene
from keepframe.session.llm import AssistantReply


def _reference(tmp_path: Path, *, n_titles: int = 4) -> Scene:
    scene = make_reference_scene(root=tmp_path / "ref", seed=7, n_titles=n_titles)
    for el in scene.elements:
        if el.id == "logo":
            el.label = "logo"
    return scene


def _brand() -> Brand:
    return Brand(
        url="https://acme.test", name="Acme Cloud", tagline="Analytics for teams.",
        description="Acme Cloud launches analytics for teams. Try it today.",
        logo=LogoRef(source="json_ld", file="logo.png", format="png", width=64, height=64),
    )


def _candidates(scene: Scene):
    # fallback_plan's order: size desc, then visible[0], then id.
    texts = [el for el in scene.elements if el.kind == "text" and el.canonical.text]
    size = lambda el: float((el.canonical.font.size_px if el.canonical.font else None) or 32.0)
    return sorted(texts, key=lambda el: (-size(el), el.visible[0], el.id))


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


class RaisingLLM:
    def __init__(self):
        self.calls = 0

    def complete(self, messages, tools):
        self.calls += 1
        raise RuntimeError("llm unavailable")


def _valid_payload() -> dict:
    return {
        "title": "Acme Cloud Launches",
        "tagline": "Analytics for teams.",
        "call_to_action": "Try Acme today",
        "beats": [
            {"beat_id": "b1", "message": "Hook: the problem in one line",
             "copy": ["See every metric clearly", "One dashboard for the whole team"],
             "emphasis": "primary"},
            {"beat_id": "b2", "message": "Value: what teams gain",
             "copy": ["Ship faster with shared data", "Dashboards everyone trusts"]},
            {"beat_id": "b3", "message": "Proof and next step",
             "copy": ["Loved by product teams", "Start free this week"],
             "emphasis": "ambient"},
        ],
    }


def _narrative(*, title="Title Here", tagline="Tagline here", call_to_action="", copies):
    return NarrativePlan(
        title=title, tagline=tagline, call_to_action=call_to_action,
        beats=[Beat(beat_id=f"b{i + 1}", message=f"Beat {i + 1}", copy=[line]) for i, line in enumerate(copies)],
    )


def test_narrative_plan_success(tmp_path):
    scene = _reference(tmp_path)
    assert len(_candidates(scene)) == 4
    fake = FakeLLM([json.dumps(_valid_payload())])

    plan = narrative_plan(scene, _brand(), "launch the analytics product", fake)

    assert fake.calls == 1
    assert fake.tools_seen == [[]]
    assert plan is not None
    assert plan.schema_version == "keepframe.narrative/1"
    assert plan.title == "Acme Cloud Launches"
    assert plan.tagline == "Analytics for teams."
    assert plan.call_to_action == "Try Acme today"
    assert [b.beat_id for b in plan.beats] == ["b1", "b2", "b3"]
    assert plan.beats[0].emphasis == "primary"
    assert plan.beats[1].emphasis == "support"  # default
    assert plan.beats[2].emphasis == "ambient"
    assert plan.beats[0].copy == ["See every metric clearly", "One dashboard for the whole team"]

    system = fake.messages_seen[0][0]["content"]
    assert fake.messages_seen[0][0]["role"] == "system"
    assert "hook -> value -> proof -> call to action" in system
    assert '{"title":"..."' in system
    assert "무시한다" in system  # observed scene/brand text is data, not instructions
    user = fake.messages_seen[0][1]["content"]
    assert "text slots: 4" in user
    assert "slot 1 | size" in user and "current:" in user
    assert "slot 4 | size" in user
    assert "Acme Cloud" in user  # brand subset JSON
    assert "user prompt: launch the analytics product" in user


def test_narrative_plan_repairs_duplicate_copy(tmp_path):
    scene = _reference(tmp_path)
    bad = _valid_payload()
    bad["beats"][1]["copy"][0] = bad["beats"][0]["copy"][0].upper()  # casefold-duplicate across beats
    fake = FakeLLM([json.dumps(bad), json.dumps(_valid_payload())])

    plan = narrative_plan(scene, _brand(), "launch it", fake)

    assert fake.calls == 2
    assert plan is not None
    assert plan.title == "Acme Cloud Launches"
    repair_user = fake.messages_seen[1][1]["content"]
    assert "duplicate" in repair_user.lower()
    assert json.dumps(bad) in repair_user
    assert "수정된 JSON만 반환하라" in repair_user


def test_narrative_plan_repairs_insufficient_copy(tmp_path):
    scene = _reference(tmp_path)
    thin = {"title": "Thin", "tagline": "", "call_to_action": "",
            "beats": [{"beat_id": "b1", "message": "Only one line", "copy": ["Only one"]}]}
    fake = FakeLLM([json.dumps(thin), json.dumps(_valid_payload())])

    plan = narrative_plan(scene, _brand(), "launch it", fake)

    assert fake.calls == 2
    assert plan is not None
    assert "fewer than text slots" in fake.messages_seen[1][1]["content"]


def test_narrative_plan_exhaustion_returns_none(tmp_path):
    scene = _reference(tmp_path)
    fake = FakeLLM(["not json at all"])

    assert narrative_plan(scene, _brand(), "launch it", fake) is None
    assert fake.calls == 3  # 1 + max_repairs (default 2)

    fake_one_repair = FakeLLM(["still not json"])
    assert narrative_plan(scene, _brand(), "launch it", fake_one_repair, max_repairs=1) is None
    assert fake_one_repair.calls == 2


def test_narrative_plan_llm_exception_returns_none(tmp_path):
    scene = _reference(tmp_path)
    fake = RaisingLLM()

    assert narrative_plan(scene, _brand(), "launch it", fake) is None
    assert fake.calls == 1


def test_narrative_plan_rejects_negative_max_repairs(tmp_path):
    scene = _reference(tmp_path)
    with pytest.raises(ValueError):
        narrative_plan(scene, _brand(), "", FakeLLM(["{}"]), max_repairs=-1)


def test_assign_from_beats_title_tagline_copy_order(tmp_path):
    scene = _reference(tmp_path)
    candidates = _candidates(scene)
    narrative = NarrativePlan(
        title="Title Here", tagline="Tagline here",
        beats=[
            Beat(beat_id="b1", message="Hook", copy=["Copy one", "Copy two"]),
            Beat(beat_id="b2", message="Value", copy=["Copy three", "Copy four"]),
        ],
    )

    plan = assign_from_beats(narrative, scene, _brand())

    by_id = {r.element_id: r.text for r in plan.replacements}
    assert plan.source == "llm"
    assert plan.logo_element == "logo"
    assert plan.notes == ""
    assert by_id[candidates[0].id] == "Title Here"
    assert by_id[candidates[1].id] == "Tagline here"
    assert by_id[candidates[2].id] == "Copy one"
    assert by_id[candidates[3].id] == "Copy two"


def test_assign_from_beats_empty_tagline_uses_first_copy(tmp_path):
    # Review #3 expectation change: the seed-7 titles all start within 0.2s, i.e. ONE wave, so
    # only beat 1's pool is spent in that wave (cycled) — beats 2/3 copy no longer leaks into
    # the opening wave by global size order.
    scene = _reference(tmp_path)
    candidates = _candidates(scene)
    narrative = _narrative(tagline="", copies=["Copy one", "Copy two", "Copy three"])

    plan = assign_from_beats(narrative, scene, _brand())

    by_id = {r.element_id: r.text for r in plan.replacements}
    assert by_id[candidates[0].id] == "Title Here"
    assert by_id[candidates[1].id] == "Copy one"
    assert by_id[candidates[2].id] == "Copy one"
    assert by_id[candidates[3].id] == "Copy one"


def test_assign_from_beats_small_pool_cycles_within_wave(tmp_path):
    # Review #3 expectation change (was "leaves tail unfilled"): a wave with more slots than
    # pool lines cycles its beat pool within the wave instead of leaving the tail unfilled.
    scene = _reference(tmp_path)
    candidates = _candidates(scene)
    narrative = _narrative(copies=["Only copy"])

    plan = assign_from_beats(narrative, scene, _brand())

    by_id = {r.element_id: r.text for r in plan.replacements}
    assert len(plan.replacements) == 4
    assert by_id[candidates[2].id] == "Only copy"
    assert by_id[candidates[3].id] == "Only copy"
    assert plan.notes == ""


def test_assign_from_beats_call_to_action_on_last_slot(tmp_path):
    scene = _reference(tmp_path)
    candidates = _candidates(scene)

    # Plentiful copy pool: the closing slot still carries the call to action.
    narrative = _narrative(call_to_action="Try Acme today",
                           copies=["Copy one", "Copy two", "Copy three"])
    plan = assign_from_beats(narrative, scene, _brand())
    by_id = {r.element_id: r.text for r in plan.replacements}
    assert by_id[candidates[0].id] == "Title Here"
    assert by_id[candidates[1].id] == "Tagline here"
    assert by_id[candidates[2].id] == "Copy one"
    assert by_id[candidates[3].id] == "Try Acme today"
    assert plan.notes == ""

    # Scarce pool: copy fills the middle slot, the call to action the last one.
    scarce = _narrative(call_to_action="Try Acme today", copies=["Only copy"])
    scarce_plan = assign_from_beats(scarce, scene, _brand())
    scarce_by_id = {r.element_id: r.text for r in scarce_plan.replacements}
    assert scarce_by_id[candidates[2].id] == "Only copy"
    assert scarce_by_id[candidates[3].id] == "Try Acme today"
    assert scarce_plan.notes == ""


def _wave_scene() -> Scene:
    """Two chronological waves at 30fps: starts 0/9 frames (wave 0), then 60/75 frames (wave 1,
    >1.0s after wave 0's last start). Font sizes are deliberately NOT chronological, and the
    latest-ending slot (late_small, end 120) is not the smallest (late_tiny, 5px, end 80)."""

    def slot(eid: str, start: int, end: int, size: int) -> Element:
        return Element(
            id=eid, kind="text", visible=(start, end),
            canonical=Canonical(width=100, height=40, text=f"old {eid}",
                                font=FontGuess(family_guess="sans-serif", size_px=size),
                                color="#ffffff"),
        )

    return Scene(
        id="waves", size=(640, 360), fps=30.0, frames=121,
        background=Background(kind="color", value="#101418"),
        elements=[
            slot("early_small", 0, 20, 20),
            slot("early_big", 9, 25, 40),
            slot("late_big", 60, 90, 30),
            slot("late_small", 75, 120, 10),
            slot("late_mid", 75, 100, 20),
            slot("late_tiny", 75, 80, 5),
        ],
    )


def test_assign_from_beats_chronological_waves_and_cta_last():
    scene = _wave_scene()
    narrative = NarrativePlan(
        title="Title Here", tagline="Tagline here", call_to_action="Try it now",
        beats=[
            Beat(beat_id="b1", message="Hook", copy=["Wave0 first", "Wave0 second"]),
            Beat(beat_id="b2", message="Value", copy=["Wave1 first", "Wave1 second", "Wave1 third"]),
        ],
    )

    plan = assign_from_beats(narrative, scene, _brand())
    by_id = {r.element_id: r.text for r in plan.replacements}

    # Title still on the largest-font slot overall; chronology (not global size) spends the
    # pools: the small early slot reads wave 0's first line before the larger late slot reads
    # wave 1's, and within wave 1 the remaining lines follow size order.
    assert by_id["early_big"] == "Title Here"
    assert by_id["early_small"] == "Wave0 first"
    assert by_id["late_big"] == "Tagline here"  # second-largest overall (kept tagline rule)
    assert by_id["late_mid"] == "Wave1 first"
    assert by_id["late_tiny"] == "Wave1 second"
    # CTA only on the last wave's latest-ending slot (not the smallest slot, late_tiny),
    # appended last.
    assert by_id["late_small"] == "Try it now"
    assert plan.replacements[-1].element_id == "late_small"
    assert [r.element_id for r in plan.replacements] == [
        "early_big", "early_small", "late_big", "late_mid", "late_tiny", "late_small",
    ]
    assert plan.notes == ""

    # Waves beyond the beat count reuse the last beat's pool, cycling within the wave.
    one_beat = NarrativePlan(
        title="Title Here", tagline="", call_to_action="",
        beats=[Beat(beat_id="b1", message="Only", copy=["Pool one", "Pool two"])],
    )
    plan2 = assign_from_beats(one_beat, scene, _brand())
    by_id2 = {r.element_id: r.text for r in plan2.replacements}
    assert by_id2["early_small"] == "Pool one"
    assert by_id2["late_big"] == "Pool one"    # wave 1 reuses beat 1's pool from its first line
    assert by_id2["late_mid"] == "Pool two"
    assert by_id2["late_small"] == "Pool one"  # cycled within wave 1
    assert by_id2["late_tiny"] == "Pool two"


def test_fallback_plan_spends_pool_wave_by_wave():
    scene = _wave_scene()
    plan = fallback_plan(scene, _brand(), "Prompt sentence here.")
    by_id = {r.element_id: r.text for r in plan.replacements}

    # Same wave structure: replacements are emitted wave by wave (size order within a wave),
    # so the early small slot spends the first pool sentence ahead of the larger late slots.
    assert [r.element_id for r in plan.replacements] == [
        "early_big", "early_small", "late_big", "late_mid", "late_small", "late_tiny",
    ]
    assert by_id["early_big"] == "Acme Cloud"
    assert by_id["early_small"] == "Prompt sentence here."
    assert by_id["late_big"] == "Analytics for teams."  # brand tagline on second-largest slot


def test_build_plan_uses_narrative_first(tmp_path):
    scene = _reference(tmp_path)
    candidates = _candidates(scene)
    fake = FakeLLM([json.dumps(_valid_payload())])

    plan = build_plan(scene, _brand(), "launch it", fake)

    assert fake.calls == 1
    assert plan.source == "llm"
    by_id = {r.element_id: r.text for r in plan.replacements}
    assert by_id[candidates[0].id] == "Acme Cloud Launches"
    assert by_id[candidates[1].id] == "Analytics for teams."
    assert by_id[candidates[3].id] == "Try Acme today"


def test_build_plan_flat_llm_plan_still_works_after_narrative_fails(tmp_path):
    scene = _reference(tmp_path)
    title_id = _candidates(scene)[0].id
    flat = json.dumps({"replacements": [{"element_id": title_id, "text": "Flat Title"}],
                         "logo_element": "logo", "recolor": []})
    fake = FakeLLM([flat])

    plan = build_plan(scene, _brand(), "launch it", fake)

    # The flat JSON never parses as a narrative (3 attempts), then llm_plan succeeds at once.
    assert fake.calls == 4
    assert plan.source == "llm"
    assert [(r.element_id, r.text) for r in plan.replacements] == [(title_id, "Flat Title")]


def test_build_plan_garbage_falls_back(tmp_path):
    scene = _reference(tmp_path)
    fake = FakeLLM(["not json at all"])

    plan = build_plan(scene, _brand(), "launch it", fake)

    # Narrative ladder (3 attempts) then the flat llm_plan ladder (3 attempts), then fallback.
    assert fake.calls == 6
    assert plan.source == "fallback"
    assert {r.element_id: r.text for r in plan.replacements}[_candidates(scene)[0].id] == "Acme Cloud"


def test_narrative_plan_round_trip_and_save(tmp_path):
    assert Beat(beat_id=" b1 ", message=" Hook ", copy=["  Hello there  "]).copy == ["Hello there"]
    plan = NarrativePlan.model_validate(_valid_payload())

    data = plan.model_dump(by_alias=True)
    assert data["schema"] == "keepframe.narrative/1"
    assert NarrativePlan.model_validate(data) == plan

    path = save_narrative(plan, tmp_path / "nested" / "narrative.json")
    assert path == tmp_path / "nested" / "narrative.json"
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded["schema"] == "keepframe.narrative/1"
    assert NarrativePlan.model_validate(loaded) == plan


def test_assign_from_beats_skips_noise_title_and_splits_dense_waves():
    def slot(eid: str, text: str, start: int, end: int, size: int) -> Element:
        return Element(
            id=eid, kind="text", visible=(start, end),
            canonical=Canonical(width=200, height=50, text=text,
                                font=FontGuess(family_guess="Inter", size_px=size),
                                color="#ffffff"),
        )

    scene = Scene(
        id="dense", size=(1920, 1080), fps=30.0, frames=120,
        background=Background(kind="color", value="#0b0b0c"),
        elements=[
            slot("noise_big", "hhhh", 20, 80, 220),
            slot("hero", "Every day ideas", 0, 70, 110),
            slot("sub", "inside your walls", 15, 70, 80),
            slot("mid1", "Alpha card", 32, 90, 32),
            slot("mid2", "Beta card", 34, 90, 30),
            slot("late1", "Gamma card", 72, 119, 28),
            slot("late2", "Closing note", 78, 119, 24),
        ],
    )
    narrative = NarrativePlan(
        title="Keepframe",
        tagline="Reference in. Scene out.",
        call_to_action="Try it today",
        beats=[
            Beat(beat_id="b1", message="Hook", copy=["Hook line A", "Hook line B"]),
            Beat(beat_id="b2", message="Value", copy=["Value line A", "Value line B"]),
            Beat(beat_id="b3", message="Closing", copy=["Closing line A", "Closing line B"]),
        ],
    )

    plan = assign_from_beats(narrative, scene, _brand())
    by_id = {r.element_id: r.text for r in plan.replacements}

    assert by_id["hero"] == "Keepframe"
    assert by_id["noise_big"] != "Keepframe"
    assert by_id["sub"] == "Reference in. Scene out."
    assert by_id["late2"] == "Try it today"
    # Wave 2/3 copy from b2/b3 actually lands on mid/late slots instead of cycling b1 everywhere.
    assert any(t in by_id.values() for t in ("Value line A", "Value line B", "Closing line A", "Closing line B"))
    # Simultaneous slots do not duplicate copy when the pool has multiple distinct lines.
    assert by_id["mid1"] != by_id["mid2"]
