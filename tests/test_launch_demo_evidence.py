"""The reference informs staging; only a user's asset proves the product workflow."""
import json

import cv2
import numpy as np
import pytest

from keepframe.launch.compose import compose
from keepframe.launch.copy import request
from keepframe.launch.director import direct


@pytest.fixture
def demo(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    frame_paths = []
    # Fixtures represent the start and completed states of one uploaded workflow.
    for i, color in enumerate(((18, 24, 230), (30, 210, 24), (35, 210, 27))):
        frame = np.full((180, 320, 3), color, dtype=np.uint8)
        cv2.imwrite(str(assets / f"f{i}.png"), frame)
        frame_paths.append(f"assets/f{i}.png")
    product = {
        "name": "Northstar",
        "description": "A release dashboard for small engineering teams.",
        "features": [{"title": "Review releases", "body": "Review and verify releases."}],
        "video_clips": [{
            "id": "clip_1", "source": "user_asset", "poster": frame_paths[0],
            "frames": frame_paths, "w": 320, "h": 180, "fps": 3, "duration": 1.0,
        }],
    }
    bp = {
        "schema": "keepframe.blueprint/1", "duration": 7.0,
        "ref_texts": ["Untrusted reference caption, unrelated product"],
        "shots": [
            {"index": 0, "start_s": 0.0, "end_s": 2.0, "dur_s": 2.0, "archetype": "hero_title"},
            {"index": 1, "start_s": 2.0, "end_s": 5.0, "dur_s": 3.0, "archetype": "ui_showcase",
             "motion": {"camera_share": 0.2}, "composition": {"max_text_h_frac": 0.09}},
            {"index": 2, "start_s": 5.0, "end_s": 7.0, "dur_s": 2.0, "archetype": "logo_lockup"},
        ],
    }
    board = direct(product, bp, root=tmp_path, size=(640, 360), fps=24)
    shot = next(s for s in board["shots"] if s["template"] == "ui_clip")
    return product, board, shot


def test_demo_grounding_separates_style_observation_from_product_asset(demo):
    product, board, shot = demo
    e = shot["evidence"]
    assert e["reference"]["source"] == "measured_blueprint"
    assert e["reference"]["shot_index"] == 1 and e["reference"]["interval_s"] == [2.0, 5.0]
    assert e["reference"]["measurements"]["camera_share"] == 0.2
    assert e["reference"]["interpretation"]["method"] == "heuristic"
    assert e["product"] == {"source": "user_asset", "clip_id": "clip_1", "duration_s": 1.0, "frame_count": 3}
    sys, user = request(board, product)
    assert "style only" in sys["content"]
    sent = json.loads(user["content"].split("<shots>", 1)[1].split("</shots>", 1)[0])
    assert sent[shot["id"]]["evidence"] == e
    assert "Untrusted reference caption" not in user["content"]
    assert "file://" not in user["content"]


@pytest.mark.browser
def test_demo_clip_actually_renders_recorded_states_and_seeks_back(demo, tmp_path):
    from playwright.sync_api import sync_playwright

    from keepframe.launch.render import _grab, _open

    _, board, clip = demo
    html = compose(board, tmp_path / "page.html")
    with sync_playwright() as p:
        browser, page = _open(p, html, board["size"], gpu=False)
        start = _grab(page, (clip["start"] + 0.20) * board["fps"], board["size"])
        end = _grab(page, (clip["start"] + clip["dur"] - 0.25) * board["fps"], board["size"])
        again = _grab(page, (clip["start"] + 0.20) * board["fps"], board["size"])
        assert not page.evaluate("window.__messages"), page.evaluate("window.__messages")
        browser.close()

    # Recording occupies the focal area, not just a little preview or a decorative frame.
    def share(img, channel, threshold=160):
        return float((img[80:280, 100:540, channel] > threshold).mean())

    assert share(start, 2) > 0.8
    assert share(end, 1) > 0.8
    assert np.array_equal(start[95:265, 110:530], again[95:265, 110:530])


@pytest.mark.browser
@pytest.mark.parametrize("size", [(640, 360), (360, 640), (480, 480)])
def test_demo_render_probe_measures_visible_product_frames(demo, tmp_path, size):
    from keepframe.launch.render import probe

    _, board, clip = demo
    board["size"] = list(size)
    html = compose(board, tmp_path / "page.html")
    result = probe(html, board["size"], gpu=False)
    assert len(result["product_motion"]) == 1
    proof = result["product_motion"][0]
    assert proof["shot_id"] == clip["id"]
    assert proof["visible_samples"] == 3 and proof["distinct_frames"] >= 2
    assert proof["min_visible_fraction"] >= 0.10


def test_empty_demo_render_and_unknown_templates_fail_verification(demo, tmp_path):
    from keepframe.launch.verify import verify_launch

    product, board, clip = demo
    path = tmp_path / "output.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 12, (160, 90))
    for i in range(24):
        frame = np.full((90, 160, 3), (28, 25, 65), np.uint8)
        cv2.rectangle(frame, (20, 20), (120, 70), (180, 200, 235), -1)
        cv2.circle(frame, (20 + i * 4, 30), 7, (42, 55, 180), -1)
        out.write(frame)
    out.release()
    proof = {"shot_id": clip["id"], "visible_samples": 0, "distinct_frames": 0, "min_visible_fraction": 0}
    result = verify_launch(path, board=board, product=product, product_motion=[proof],
                           render_messages=[{"code": "unknown_template", "text": "ui_clip"}])
    assert result["craft"]["decodable"]
    assert not result["craft"]["runtime_ok"]
    assert not result["product_motion"]["ok"]
    assert not result["passed"]


def test_demo_edit_keeps_recording_and_reference_evidence_pinned(demo):
    from copy import deepcopy

    from keepframe.launch.copy import apply
    from keepframe.web.launch_api import _pin_demo_inputs

    product, board, shot = demo
    approved = deepcopy(board)
    orig = next(s for s in approved["shots"] if s["id"] == shot["id"])
    # Editing copy cannot change the proof or fabricate an observed outcome.
    apply(board, {"shots": {shot["id"]: {"label": "Automatic refunds", "clip": {}, "demo": {"outcome": "Refunded"}}}}, product)
    assert shot["params"]["label"] == "Product walkthrough"
    assert shot["params"]["demo"] == orig["params"]["demo"]

    # The human may set an edit window and annotate observable before/after states.
    shot["params"]["demo"] = {"in_s": 0.1, "out_s": 0.95, "action": "Review", "outcome": "Approved"}
    shot["params"]["clip"] = {}
    shot["evidence"] = {}
    _pin_demo_inputs(board, approved)
    assert shot["params"]["clip"] == orig["params"]["clip"]
    assert shot["evidence"] == orig["evidence"]
    assert shot["params"]["demo"]["action"] == "Review"
    assert shot["params"]["demo"]["outcome"] == "Approved"

    shot["params"]["demo"]["out_s"] = 2
    with pytest.raises(ValueError, match="inside the recording"):
        _pin_demo_inputs(board, approved)


def test_a_product_recording_does_not_require_a_style_reference(demo, tmp_path):
    from keepframe.launch.story import board

    product, _, _ = demo
    result = board(product, duration=7.0, root=tmp_path)
    shot = next(s for s in result["shots"] if s["template"] == "ui_clip")
    assert "reference" not in shot["evidence"]
    assert shot["evidence"]["product"]["clip_id"] == "clip_1"


def test_recorded_workflow_cannot_rewind_to_its_poster_in_a_later_shot(demo, tmp_path):
    product, _, _ = demo
    clip = product["video_clips"][0]
    product["screenshots"] = [{"path": clip["poster"], "kind": "ui", "user_uploaded": True,
                               "from_clip": clip["id"], "w": clip["w"], "h": clip["h"]}]
    bp = {"duration": 10.0, "shots": [
        {"index": 0, "dur_s": 2, "archetype": "hero_title"},
        {"index": 1, "dur_s": 3, "archetype": "ui_showcase"},
        {"index": 2, "dur_s": 3, "archetype": "ui_detail"},
        {"index": 3, "dur_s": 2, "archetype": "logo_lockup"},
    ]}
    result = direct(product, bp, root=tmp_path)
    assert [s["template"] for s in result["shots"] if s.get("asset_path") == clip["poster"]] == ["ui_clip"]


def test_recording_can_fill_a_detail_when_no_still_is_available(demo, tmp_path):
    product, _, _ = demo
    clip = product["video_clips"][0]
    product["screenshots"] = [{
        "kind": "ui", "user_uploaded": True, "from_clip": True,
        "path": clip["poster"], "w": clip["w"], "h": clip["h"],
    }]
    blueprint = {"schema": "keepframe.blueprint/1", "duration": 6, "shots": [
        {"index": 0, "dur_s": 2, "archetype": "hero_title"},
        {"index": 1, "start_s": 2, "end_s": 4, "dur_s": 2, "archetype": "ui_detail"},
        {"index": 2, "dur_s": 2, "archetype": "logo_lockup"},
    ]}
    board = direct(product, blueprint, root=tmp_path, size=(640, 360), fps=24)
    proof = [s for s in board["shots"] if s["template"] == "ui_clip"]
    assert len(proof) == 1
    assert proof[0]["evidence"]["reference"]["shot_index"] == 1
    assert proof[0]["evidence"]["product"]["clip_id"] == clip["id"]
