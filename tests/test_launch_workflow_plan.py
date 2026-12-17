"""Constrain different edits by proof and reading room, not by one brand/style."""
import pytest
from tests.test_launch_demo_evidence import demo  # noqa: F401 - pytest fixture

from keepframe.launch.workflow import plan_workflow


NOISY_REFERENCE = [
    {"index": 0, "archetype": "kinetic_hook", "dur_s": 2.4},
    {"index": 1, "archetype": "hero_title", "dur_s": 2.1},
    {"index": 2, "archetype": "ui_detail", "dur_s": 0.8, "transition_in": {"type": "whip", "td": 0.55}},
    {"index": 3, "archetype": "feature_grid", "dur_s": 0.7},
    {"index": 4, "archetype": "logo_lockup", "dur_s": 2.0},
]


@pytest.mark.parametrize("clips,seconds", [
    ([{"id": "review", "duration": 4}], 8.0),
    ([{"id": "search", "duration": 3.1}, {"id": "export", "duration": 3.2}], 11.0),
])
def test_two_edit_choices_preserve_focus_and_reading_room(clips, seconds):
    proof, a = plan_workflow(NOISY_REFERENCE, clips, seconds, 30, "proof")
    context, b = plan_workflow(NOISY_REFERENCE, clips, seconds, 30, "context")
    assert proof != context
    assert proof[0]["role"] == "demonstrate"
    assert context[0]["role"] == "orient"
    for shots, spec in ((proof, a), (context, b)):
        assert shots[-1]["role"] == "close"
        assert sum(s["role"] == "close" for s in shots) == 1
        assert sum(s["role"] == "orient" for s in shots) <= 1
        assert {s["clip_id"] for s in shots if s["role"] == "demonstrate"} == {c["id"] for c in clips}
        length = sum(s["dur_s"] for s in shots)
        assert sum(s["dur_s"] for s in shots if s["role"] == "demonstrate") >= length * 0.60
        assert length <= seconds + 1/30
        assert spec["planned_duration_s"] == pytest.approx(length, abs=1/30)
        assert all(s["archetype"] != "feature_grid" for s in shots)
        assert spec["omitted_clip_ids"] == []
        assert shots[-1]["dur_s"] >= 1.0


def test_short_budget_reports_which_recordings_it_could_not_show():
    clips = [{"id": x, "duration": 5} for x in ("invite", "approve", "export")]
    shots, info = plan_workflow(NOISY_REFERENCE, clips, 4.0, 30, "proof")
    used = [s["clip_id"] for s in shots if s["role"] == "demonstrate"]
    assert used == ["invite"]
    assert info["omitted_clip_ids"] == ["approve", "export"]


@pytest.mark.browser
def test_outcome_label_snaps_to_actual_source_sample_not_a_uniform_guess(demo, tmp_path):
    from playwright.sync_api import sync_playwright
    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open

    _, board, clip = demo
    clip["params"]["clip"]["frame_times_s"] = [0.0, .35, .90]
    clip["params"]["demo"].update(action="Review", outcome="Approved", outcome_at_s=.48)
    html = compose(board, tmp_path / "nonuniform.html")
    with sync_playwright() as p:
        browser, page = _open(p, html, board["size"], gpu=False)
        state = lambda t: page.evaluate("""([frame,id]) => {
            window.__seek(frame);
            const n = document.getElementById(id);
            return [n.querySelector('.kf-demo-caption').textContent, n.querySelector('img:not([hidden])').dataset.demoFrame];
        }""", [(clip["start"] + t) * board["fps"], clip["id"]])
        assert state(.60) == ["Review", "1"]
        assert state(.95) == ["Approved", "2"]
        browser.close()


def test_extra_requested_time_is_disclosed_instead_of_freezing_short_recordings():
    shots, spec = plan_workflow(NOISY_REFERENCE, [{"id": "invite", "duration": 2}], 24.0, 30, "proof")
    runtime = sum(s["dur_s"] for s in shots)
    assert runtime < 6.0
    assert spec["requested_duration_s"] == 24
    assert spec["planned_duration_s"] == pytest.approx(runtime, abs=.001)
    assert spec["unused_duration_s"] == pytest.approx(24 - runtime, abs=.001)


def test_launch_job_allows_layout_from_the_web_api():
    from keepframe.jobs.spec import validate_job_args

    validate_job_args("launch", {"out_dir": "local-output", "demo_layout": "proof"})
