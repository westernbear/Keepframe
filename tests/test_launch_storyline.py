from keepframe.launch.storyline import allot, merge_slots


def beats(rows):
    return [(r["beat"], r["use"], r["stage"]) for r in rows]


def test_allot_small_counts():
    assert beats(allot(1, 3, True)) == [("payoff", None, None)]
    assert beats(allot(2, 3, True)) == [("hook", None, None), ("payoff", None, None)]
    assert beats(allot(3, 3, True)) == [("hook", None, None), ("use", 0, "action"), ("payoff", None, None)]


def test_allot_four_slots_no_proof():
    assert [r["beat"] for r in allot(4, 3, True)] == ["hook", "turn", "use", "payoff"]


def test_allot_ten_slots_three_uses_and_proof():
    rows = allot(10, 4, True)
    assert [r["beat"] for r in rows] == ["hook", "turn", "use", "use", "use", "use", "use", "use", "proof", "payoff"]
    assert [(r["use"], r["stage"]) for r in rows if r["beat"] == "use"] == [
        (0, "action"), (0, "statement"), (1, "action"), (1, "statement"), (2, "action"), (2, "statement")]


def test_allot_zero_features_still_one_use():
    assert [r["beat"] for r in allot(5, 0, False)] == ["hook", "turn", "use", "use", "payoff"]


def test_allot_caps_three_per_use():
    rows = allot(15, 2, False)          # middle 12, k=2, cap 3 each
    assert len(rows) == 3 + 6
    assert [r["stage"] for r in rows if r["use"] == 0] == ["action", "statement", "action"]


def test_merge_keeps_total_and_first_keys():
    slots = [{"dur_s": d, "polarity": p} for d, p in [(1.0, "a"), (0.3, "b"), (0.4, "c"), (2.0, "d")]]
    out = merge_slots(slots, 3)
    assert [s["polarity"] for s in out] == ["a", "b", "d"]
    assert abs(sum(s["dur_s"] for s in out) - 3.7) < 1e-6
    assert slots[1]["dur_s"] == 0.3


from keepframe.launch import copy as kcopy
from keepframe.launch.uxsim import build_ux_params

PRODUCT = {"name": "VectorForge", "headline": "Search faster", "language": "en"}


def test_ux_focus_controls_follow_feature_kind():
    search = {"title": "Hybrid Retrieval", "body": "Search dense vectors with BM25 filters"}
    alert = {"title": "Instant Alerts", "body": "Notify Slack channels in real time"}
    p = build_ux_params("ux_focus", search, [search, alert], PRODUCT, [], lang="en", feat_idx=0)
    assert p["control"] == "search" and p["query"] and len(p["label"]) <= 22
    q = build_ux_params("ux_focus", alert, [search, alert], PRODUCT, [], lang="en", feat_idx=1)
    assert q["control"] == "toast" and q["after"]


def test_ux_focus_metric_only_with_the_features_own_stat():
    f = {"title": "Edge Latency", "body": "Trace p99 latency under 2ms per region"}
    p = build_ux_params("ux_focus", f, [f], PRODUCT, [], lang="en", feat_idx=0)
    assert p["control"] == "button" and "metric" not in p
    s = build_ux_params("ux_focus", f, [f], PRODUCT, [{"value": 2, "suffix": "ms", "label": "p99"}], lang="en", feat_idx=0)
    assert s["control"] == "metric" and s["metric"]["value"] == 2
    other = build_ux_params("ux_focus", f, [f], PRODUCT, [{"value": 10, "suffix": "x", "label": "faster"}], lang="en", feat_idx=0)
    assert other["control"] == "button" and "metric" not in other   # a stat the feature never mentions is not its number


def test_copy_request_uses_beat_purpose():
    board = {"theme": {"lang": "en"}, "shots": [
        {"id": "s1", "template": "kinetic_sentence", "beat": "hook", "dur": 2.0, "params": {"lines": ["a"]}},
        {"id": "s2", "template": "ux_focus", "beat": "use", "stage": "action", "dur": 2.0, "params": {"label": "Run"}}]}
    user = kcopy.request(board, PRODUCT)[1]["content"]
    assert kcopy.BEAT_PURPOSE["hook"] in user and kcopy.PURPOSE["ux_focus"] in user


import json
import sys
from pathlib import Path

import cv2
import numpy as np

from keepframe.launch.assets import ingest_user_assets
from keepframe.launch.director import direct

sys.path.insert(0, str(Path(__file__).parent))
from test_launch_ux_continuity import _multi_shot_blueprint  # noqa: E402

FEATS = [
    {"title": "Hybrid Retrieval", "body": "Search dense vectors with BM25 filters"},
    {"title": "Live Sharding", "body": "Rebalance clusters without downtime"},
    {"title": "Edge Latency", "body": "Trace p99 latency per region"},
    {"title": "Instant Alerts", "body": "Notify Slack channels in real time"},
]


def _product() -> dict:
    return {"name": "VectorForge", "url": "https://vectorforge.dev", "headline": "Run 10x faster vector search",
            "subheadline": "Sub-2ms retrieval", "description": "Stop waiting on slow search. Find anything instantly.",
            "language": "en", "colors": {"primary": "#6366f1", "accent": "#22c55e"}, "features": [dict(f) for f in FEATS],
            "stats": [{"value": 10, "suffix": "x", "label": "faster vector search"}], "screenshots": []}


def test_beats_board_tells_story_and_chains(tmp_path):
    board = direct(_product(), _multi_shot_blueprint(10), size=(1920, 1080), fps=30, root=tmp_path)
    shots = board["shots"]
    assert board["story"] == "beats"
    assert [s["beat"] for s in shots] == ["hook", "turn", "use", "use", "use", "use", "use", "use", "proof", "payoff"]
    assert shots[0]["template"] == "kinetic_sentence" and shots[0]["params"]["size"] == "huge"
    assert {s["template"] for s in shots if s.get("stage") == "action"} == {"ux_focus"}
    morphs = [s for s in shots if (s.get("continuity") or {}).get("mode") == "object_morph"]
    assert len(morphs) == 6 and all(s["in"] == "cut" for s in morphs)
    assert all(s["continuity"]["bridge_s"] == round(60.0 / board["bpm"], 3) for s in morphs)
    assert abs(board["duration"] - sum(s["dur"] for s in shots)) < 1e-3
    proof = next(s for s in shots if s["beat"] == "proof")
    assert proof["template"] == "stat" and proof["params"]["value"] == 10   # one giant number, not a dashboard
    for s in shots:
        if s["template"] == "kinetic_sentence" and s["params"].get("size") == "huge":
            assert all(len(ln) <= 32 and len(ln.split()) <= 4 for ln in s["params"]["lines"]), s["params"]["lines"]


def test_asset_shot_breaks_chain(tmp_path):
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    png = in_dir / "ui.png"
    ui = np.full((540, 960, 3), 28, np.uint8)
    cv2.rectangle(ui, (60, 60), (500, 300), (90, 110, 220), 3)
    cv2.imwrite(str(png), ui)
    prod_dir = tmp_path / "product"
    product = ingest_user_assets(_product(), prod_dir, assets=[png])
    shots = direct(product, _multi_shot_blueprint(10), size=(1920, 1080), fps=30, root=prod_dir)["shots"]
    assert shots[1]["beat"] == "turn" and shots[1].get("asset_path") == "assets/user_asset_1.png"
    assert "chain" not in shots[1] and shots[2]["continuity"]["mode"] != "object_morph"
    for prev, cur in zip(shots, shots[1:]):
        if (cur.get("continuity") or {}).get("mode") == "object_morph":
            assert "chain" in prev and "chain" in cur
    for s in shots:
        if s["template"] not in ("ux_focus", "kinetic_sentence"):
            assert "chain" not in s


def test_synthetic_three_slot_fallback_is_hook_use_payoff(tmp_path):
    shots = direct(_product(), {"duration": 12.0}, size=(1080, 1920), fps=30, root=tmp_path)["shots"]
    assert [s["beat"] for s in shots] == ["hook", "use", "payoff"]


def _short_blueprint(n: int, dur: float) -> dict:
    bp = _multi_shot_blueprint(n)
    for i, s in enumerate(bp["shots"]):
        s.update(start_s=round(i * dur, 3), end_s=round((i + 1) * dur, 3), dur_s=dur)
    bp["duration"] = n * dur
    return bp


def test_object_morph_bridge_never_eats_short_shots(tmp_path):
    shots = direct(_product(), _short_blueprint(10, 1.0), size=(1920, 1080), fps=30, root=tmp_path, bpm=60)["shots"]
    morphs = [(p, c) for p, c in zip(shots, shots[1:]) if (c.get("continuity") or {}).get("mode") == "object_morph"]
    assert morphs
    for p, c in morphs:
        assert c["continuity"]["bridge_s"] <= 0.35 * min(p["dur"], c["dur"]) + 1e-3, (p["dur"], c["dur"], c["continuity"])


def test_asset_action_shows_its_use_beats_feature(tmp_path):
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    pngs = []
    for k in range(3):
        png = in_dir / f"ui{k}.png"
        ui = np.full((540, 960, 3), 28 + k * 20, np.uint8)
        cv2.rectangle(ui, (60 + k * 40, 60), (500, 300), (90, 110, 220), 3)
        cv2.imwrite(str(png), ui)
        pngs.append(png)
    prod_dir = tmp_path / "product"
    product = ingest_user_assets(_product(), prod_dir, assets=pngs)
    shots = direct(product, _multi_shot_blueprint(10), size=(1920, 1080), fps=30, root=prod_dir)["shots"]
    checked = 0
    for s in shots:
        if s.get("stage") == "action" and s["template"] != "ux_focus":
            title = FEATS[s["use"] % len(FEATS)]["title"]
            assert title in json.dumps(s["params"], ensure_ascii=False), (s["use"], s["template"], s["params"])
            checked += 1
    assert checked


def test_closing_action_differs_from_opening_action(tmp_path):
    shots = direct(_product(), _multi_shot_blueprint(15), size=(1920, 1080), fps=30, root=tmp_path)["shots"]
    by_use: dict[int, list[dict]] = {}
    for s in shots:
        if s.get("stage") == "action" and s["template"] == "ux_focus":
            by_use.setdefault(s["use"], []).append(s)
    pairs = [v for v in by_use.values() if len(v) == 2]
    assert pairs
    for a, b in pairs:
        assert a["params"]["control"] != b["params"]["control"], (a["params"], b["params"])
