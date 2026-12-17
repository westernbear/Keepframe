"""Measured reference profiles can guide proven footage without rewriting it."""
from copy import deepcopy

from keepframe.launch.director import direct
from keepframe.launch.witness import apply_witness_edits, direct_recorded_edit


def _reference(index, start, end, *, ease, camera, energy, text_height, archetype="ui_showcase"):
    return {"index": index, "start_s": start, "end_s": end, "dur_s": end-start,
            "archetype": archetype, "polarity": "dark",
            "transition_in": {"type": "whip", "dir": "left", "td": .40},
            "motion": {"camera_share": camera, "energy_mean": energy, "ease_profile": ease},
            "composition": {"layout": "full_ui", "max_text_h_frac": text_height, "text_regions": 2},
            "image": "file:///third-party-frame.png", "ocr_text": "Third-party words"}


def _board(tmp_path, refs):
    placeholder = tmp_path / "source-only"
    placeholder.touch()  # The planning path needs a file URI; no pixel processing in this fixture.
    clip = {"id": "clip_1", "poster": placeholder.name, "frames": [placeholder.name] * 41,
            "frame_times_s": [i / 5 for i in range(41)], "duration": 8., "w": 320, "h": 180, "fps": 5}
    return direct({"name": "Acme", "video_clips": [clip]}, {"duration": 10., "shots": refs},
                  root=tmp_path, size=(640, 360), fps=30, demo_layout="auto")


def _witness(board):
    apply_witness_edits(board, {"clip_1": {"steps": [
        {"in_s": 0., "out_s": 4., "action": "Open review", "outcome": "Review loaded", "outcome_at_s": 2.1},
        {"in_s": 4., "out_s": 8., "action": "Save review", "outcome": "Review saved", "outcome_at_s": 6.8},
    ]}})
    direct_recorded_edit(board)
    return [s for s in board["shots"] if s["template"] == "ui_clip"]


def test_auto_persists_ordered_measured_ui_profiles_without_reference_assets(tmp_path):
    refs = [_reference(0, 0., 2., ease="smooth", camera=.10, energy=.02, text_height=.07, archetype="hero_title"),
            _reference(2, 6., 8., ease="cinematic", camera=.68, energy=.007, text_height=.10),
            _reference(1, 2., 3., ease="snappy", camera=.11, energy=.030, text_height=.05)]
    profiles = _board(tmp_path, refs)["workflow"]["reference_ui_shots"]
    assert [r["shot_index"] for r in profiles] == [1, 2]
    assert [r["interval_s"] for r in profiles] == [[2., 3.], [6., 8.]]
    assert "third-party" not in str(profiles).lower()
    assert profiles[1]["measurements"]["camera_share"] == .68
    assert profiles[1]["interpretation"]["ease_profile"] == "cinematic"


def test_distinct_grammar_follows_witnesses_without_moving_source_or_cues(tmp_path):
    from keepframe.launch.shot_grammar import assign_grammar

    refs = [_reference(0, 0., 2., ease="snappy", camera=.10, energy=.03, text_height=.045),
            _reference(1, 2., 8., ease="cinematic", camera=.65, energy=.006, text_height=.13)]
    board = _board(tmp_path, refs)
    shots = _witness(board)
    before = deepcopy(board)
    assign_grammar(board)
    assert [s["evidence"]["reference"]["shot_index"] for s in shots] == [0, 1]
    brisk, gentle = (s["params"]["direction"]["grammar"] for s in shots)
    assert (brisk["ease"], gentle["ease"]) == ("brisk", "gentle")
    for field in ("transition_s", "camera_strength", "type_height_fraction"):
        assert brisk[field] < gentle[field]
    assigned = deepcopy(board)
    assign_grammar(board)
    assert board == assigned  # Regenerating a direction does not compound its style.
    for old, new in zip(before["shots"], board["shots"]):
        if new["template"] == "ui_clip":
            for shot in (old, new):
                shot["evidence"].pop("reference", None)
                shot["params"]["direction"].pop("grammar", None)
    assert board == before


def test_unmatched_steps_do_not_repeat_a_reference_profile(tmp_path):
    from keepframe.launch.shot_grammar import assign_grammar

    ref = _reference(0, 0., 8., ease="smooth", camera=.2, energy=.01, text_height=0.)
    board = _board(tmp_path, [ref])
    shots = _witness(board)
    assign_grammar(board)
    matched = [s for s in shots if "grammar" in s["params"]["direction"]]
    assert len(matched) == 1
    assert "type_height_fraction" not in matched[0]["params"]["direction"]["grammar"]
    assert len([s for s in shots if "reference" in s["evidence"]]) == 1
    assert all(s["evidence"]["product"]["clip_id"] == "clip_1" for s in shots)


def test_no_measured_reference_retains_existing_direction(tmp_path):
    from keepframe.launch.shot_grammar import assign_grammar

    board = _board(tmp_path, [])
    _witness(board)
    before = deepcopy(board)
    assign_grammar(board)
    assert board == before


def test_web_rerender_rebuilds_direction_from_server_reference(tmp_path):
    from keepframe.launch.shot_grammar import assign_grammar
    from keepframe.web.launch_api import _pin_demo_inputs

    refs = [_reference(0, 0., 2., ease="snappy", camera=.10, energy=.03, text_height=.045),
            _reference(1, 2., 8., ease="cinematic", camera=.65, energy=.006, text_height=.13)]
    approved = _board(tmp_path, refs)
    _witness(approved)
    assign_grammar(approved)
    original = deepcopy(approved)
    draft = deepcopy(approved)
    shot = draft["shots"][0]
    shot["role"] = "orient"
    shot["evidence"]["reference"]["shot_index"] = 999
    shot["params"]["direction"]["grammar"] = {"ease": "gentle", "transition_s": 5.0}
    shot["params"]["demo"]["action"] = "Open the review"
    draft["workflow"]["reference_ui_shots"][0]["shot_index"] = 999

    _pin_demo_inputs(draft, approved)
    assert draft["workflow"]["reference_ui_shots"] == approved["workflow"]["reference_ui_shots"]
    assert "direction" not in shot["params"]
    assert shot["role"] == "demonstrate"

    direct_recorded_edit(draft)
    assign_grammar(draft)
    assert shot["params"]["demo"]["action"] == "Open the review"
    assert shot["params"]["direction"]["grammar"]["ease"] == "brisk"
    assert shot["evidence"]["reference"]["shot_index"] == 0
    assert approved == original


def test_web_rerender_cannot_invent_profiles_for_unmeasured_workflow(tmp_path):
    from keepframe.launch.shot_grammar import assign_grammar
    from keepframe.web.launch_api import _pin_demo_inputs

    approved = _board(tmp_path, [])
    _witness(approved)
    draft = deepcopy(approved)
    real = _reference(0, 0., 8., ease="cinematic", camera=.70, energy=.01, text_height=.11)
    measured = _board(tmp_path, [real])["workflow"]["reference_ui_shots"]
    draft["workflow"]["reference_ui_shots"] = measured
    draft["shots"][0]["params"]["direction"]["grammar"] = {"ease": "gentle", "transition_s": .36}
    _pin_demo_inputs(draft, approved)
    assert "reference_ui_shots" not in draft["workflow"]
    direct_recorded_edit(draft)
    assign_grammar(draft)
    assert "grammar" not in draft["shots"][0]["params"]["direction"]

    approved.pop("workflow")  # Reference layout and legacy approved boards may have none.
    _pin_demo_inputs(draft, approved)
    assert "workflow" not in draft
