"""The Launch Lowerer: scene/2 structure, the runtime.js event port, and ``render(engine="aes")``.

Fast tests run against a fixed synthetic board (all 8 Tier-1 templates, all 6 Tier-1 transitions,
mesh background, a local file:// logo) and a FakeAes binary; the browser-marked test proves event
parity against real Chromium (compose + probe vs lower).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

import keepframe.render.aes as A
from keepframe.launch.compose import compose
from keepframe.launch.lower import (TIER1_TEMPLATES, TIER1_TRANSITIONS, _back_out, _kf, _pow_in,
                                    adv, color_mix_srgb, lower, wrap)
from keepframe.launch.render import render
from keepframe.render.renderer import RenderError


# ---- the fixed synthetic board -------------------------------------------------------------------
def _logo_png(tmp: Path) -> Path:
    lg = np.zeros((160, 160, 4), np.uint8)
    cv2.circle(lg, (80, 80), 64, (241, 102, 99, 255), -1)
    p = tmp / "logo.png"
    cv2.imwrite(str(p), lg)
    return p


def _board(tmp: Path, portrait: bool = False, logo: bool = True) -> dict:
    """All 8 Tier-1 templates, all 6 Tier-1 transitions, mesh background, optional logo asset."""
    size = [540, 960] if portrait else [960, 540]
    return {
        "size": size, "fps": 30, "duration": 13.4, "bpm": 120, "beat": 0.5,
        "product": {"name": "Acme", "url": "https://acme.test"},
        "theme": {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
                  "font_heading": "Inter", "font_body": "Inter", "heading_weight": 700,
                  "case": "none", "background": "mesh", "grain": 0.05, "drift": 0.8,
                  "blob_opacity": 0.28, "radius": 16},
        "shots": [
            {"id": "t1", "template": "title", "start": 0.0, "dur": 1.6, "in": "cut", "td": 0.0,
             "params": {"kicker": "Introducing", "text": "Ship faster with Acme", "highlight": "faster",
                        "sub": "The planning tool for focused teams."}},
            {"id": "w1", "template": "words", "start": 1.6, "dur": 1.6, "in": "fade", "td": 0.3,
             "params": {"prefix": "We", "words": ["Plan.", "Build.", "Ship."]}},
            {"id": "st1", "template": "stat", "start": 3.2, "dur": 1.6, "in": "whip", "td": 0.3,
             "dir": "left", "params": {"value": 98.4, "suffix": "%", "label": "of teams ship weekly"}},
            {"id": "f1", "template": "features", "start": 4.8, "dur": 1.6, "in": "zoom", "td": 0.3,
             "dir": "in", "params": {"title": "Everything you need", "items": [
                 {"title": "Plan sprints", "body": "Fast planning.", "icon": "bolt"},
                 {"title": "Track issues", "body": "AI triage.", "icon": "chart"},
                 {"title": "Ship releases", "body": "Secure deploys.", "icon": "lock"},
                 {"title": "Review fast", "body": "Comments.", "icon": "check"}]}},
            {"id": "fl1", "template": "flash", "start": 6.4, "dur": 1.6, "in": "slide", "td": 0.3,
             "dir": "left", "params": {"label": "NEW",
                                       "items": ["Hybrid Retrieval", "Live Sharding", "Edge Latency"]}},
            {"id": "tw1", "template": "typewriter_hero", "start": 8.0, "dur": 1.8, "in": "panel",
             "td": 0.3, "params": {"text": "Plan less. Ship more.", "highlight": "Ship"}},
            {"id": "gr1", "template": "grid_reveal", "start": 9.8, "dur": 1.8, "in": "cut", "td": 0.0,
             "params": {"kicker": "Works with", "title": "Your stack",
                        "items": ["Slack", "Notion", "Linear", "GitHub", "Figma", "Zapier",
                                   "HubSpot", "Asana"]}},
            {"id": "lg1", "template": "logo", "start": 11.6, "dur": 1.8, "in": "cut", "td": 0.0,
             "params": {"name": "Acme",
                        "logo": _logo_png(tmp).resolve().as_uri() if logo else None,
                        "tagline": "Ship faster", "cta": "acme.test"}},
        ],
    }


def _els(res) -> list[dict]:
    return res.scene["elements"]


def _by_id(res, eid: str) -> dict:
    return next(e for e in _els(res) if e["id"] == eid)


def _track_at(el: dict, prop: str, frame: int, default=None) -> float:
    """Linear read of an element track at a (possibly fractional) frame."""
    tr = el["tracks"].get(prop)
    if tr is None:
        if default is not None:
            return default
        return 1.0 if prop in ("sx", "sy", "opacity") else 0.0
    keys = tr["keys"]
    if frame <= keys[0]["t"]:
        return keys[0]["v"]
    if frame >= keys[-1]["t"]:
        return keys[-1]["v"]
    for a, b in zip(keys, keys[1:]):
        if a["t"] <= frame <= b["t"]:
            if b["t"] == a["t"]:
                return b["v"]
            return a["v"] + (b["v"] - a["v"]) * (frame - a["t"]) / (b["t"] - a["t"])
    return keys[-1]["v"]


# ---- scene structure ------------------------------------------------------------------------------
def _lower_board(board: dict, tmp: Path):
    return lower(board, tmp / "scene")


def test_scene_schema_and_stage(tmp_path):
    res = _lower_board(_board(tmp_path), tmp_path)
    scene = res.scene
    assert scene["schema"] == "keepframe.scene/2"
    assert scene["size"] == [960, 540] and scene["fps"] == 30.0 and scene["frames"] == 402
    assert scene["background"] == {"kind": "color", "value": "#0b0b0c"}
    assert scene["post"]["grain"] == {"amount": 0.05, "seed": 1234567, "variants": 6, "blend": "overlay"}
    assert scene["post"]["vignette"]["amount"] == pytest.approx(0.35)
    assert scene["motion_blur"] == {"shutter": 0.5, "max_samples": 16, "start_threshold": 0.002,
                                    "split_threshold": 0.004}
    ids = [e["id"] for e in scene["elements"]]
    assert len(ids) == len(set(ids))
    kinds = {e["kind"] for e in scene["elements"]}
    assert {"text", "sprite"} <= kinds
    # stage: mesh blobs at low z
    blobs = [e for e in scene["elements"] if e["id"].startswith("bg-blob")]
    assert len(blobs) == 3 and all(e["z"]["keys"][0]["v"] <= -100 for e in blobs)
    # word masks: clip on title/words text elements
    t1w = _by_id(res, "t1-h1-w1")           # "faster" — the highlighted word
    assert t1w["clip"]["kind"] == "inset" and t1w["canonical"]["color"] == "#6366f1"
    assert _by_id(res, "w1-slot0")["clip"]["kind"] == "inset"
    # text_steps: stat count-up and the typed line
    steps = _by_id(res, "st1-num")["canonical"]["text_steps"]
    assert steps[0]["text"] == "0.0%" and steps[-1]["text"] == "98.4%"
    tw = _by_id(res, "tw1-tw")["canonical"]["text_steps"]
    assert tw[0]["text"] == "" and tw[-1]["text"] == "Plan less. Ship more."
    # features cards carry Chromium box-shadows; grid pills too
    assert _by_id(res, "f1-c0")["shadow"][0]["dy"] > 0
    assert _by_id(res, "gr1-p0")["shadow"][0]["dy"] > 0
    # typewriter highlight overlay rides the base text (the qc manifest's parent tag)
    assert any(q["id"].startswith("tw1-hl") and q.get("parent") == "tw1-tw" for q in res.qc)
    # the panel transition sprite: full frame, primary swatch, high z
    panel = _by_id(res, "panel-0")
    assert panel["canonical"]["width"] == 960 and panel["z"]["keys"][0]["v"] == 50000
    assert panel["visible"][0] <= 8.0 * 30 and panel["visible"][1] > 8.0 * 30
    # the logo asset was copied inside the scene folder and referenced relatively
    mark = _by_id(res, "lg1-mark")
    assert mark["canonical"]["texture"].startswith("assets/")
    assert (res.scene_dir / mark["canonical"]["texture"]).is_file()
    assert not str(mark["canonical"]["texture"]).startswith("file:")


def test_visible_bounds_and_tracks(tmp_path):
    res = _lower_board(_board(tmp_path), tmp_path)
    frames = res.scene["frames"]
    for e in _els(res):
        a, b = e["visible"]
        assert 0 <= a < b <= frames, e["id"]
        assert e["tracks"], e["id"]
        assert e["z"]["keys"][0]["v"] >= -103
        for p, tr in e["tracks"].items():
            ts = [k["t"] for k in tr["keys"]]
            assert ts == sorted(ts) and len(set(ts)) == len(ts), (e["id"], p)
            assert all(0 <= t <= frames for t in ts)
        if e["kind"] == "text":
            assert e["canonical"]["text"] is not None and e["canonical"]["font"]["size_px"] > 0


def test_events_match_runtime_transition_cues(tmp_path):
    res = _lower_board(_board(tmp_path), tmp_path)
    ev = res.events
    # runtime.js ev(): every cue has t/kind/gain_db/pan; TRANS cues carry no shot tag
    for e in ev:
        assert set(("t", "kind", "gain_db", "pan")) <= set(e)
    trans = [e for e in ev if "shot" not in e]
    assert {(e["kind"], e["gain_db"], e["t"]) for e in trans} == {
        ("tick", -16, 9.8), ("whoosh", -3, 3.065), ("swoosh", -4, 4.665),
        ("swoosh", -5, 6.19), ("whoosh", -4, 8.0), ("tick", -16, 11.6)}
    # shot cues are tagged and match runtime.js arithmetic exactly
    def shot(sid):
        return [e for e in ev if e.get("shot") == sid]

    assert [(e["kind"], e["gain_db"]) for e in shot("t1")] == [("swoosh", -6), ("pop", -8)]
    assert shot("t1")[1]["t"] == pytest.approx(0.1 + 0.055 * 1 + 0.35, abs=1e-4)   # highlight pop
    w = shot("w1")
    assert [e["kind"] for e in w] == ["tick", "tick", "pop"]
    assert w[0]["t"] == pytest.approx(1.414 + 0.02, abs=1e-4)                     # fade show + 0.02
    st = shot("st1")
    assert [(e["kind"], e["gain_db"]) for e in st] == \
        [("tick", -12), ("tick", -13), ("tick", -14), ("tick", -15), ("tick", -16),
         ("tick", -17), ("pop", -6)]
    assert st[1]["t"] == pytest.approx(3.056 + 0.1 + 0.03, abs=1e-4)              # whip show + 0.1 + k²·0.03
    f = shot("f1")
    assert [e["pan"] for e in f] == pytest.approx([-0.3, -0.1, 0.1, 0.3], abs=1e-9)
    fl = shot("fl1")
    assert [(e["kind"], e["gain_db"]) for e in fl] == \
        [("tick", -12), ("tick", -9), ("tick", -9)]
    tw = shot("tw1")
    assert len(tw) == 7 and all(e["kind"] == "type" for e in tw)
    assert tw[0]["t"] == pytest.approx(8.0 + 0.35 + 2 * (0.75 / 21), abs=1e-4)     # start + i·charDur
    lg = shot("lg1")
    assert [(e["kind"], e["t"]) for e in lg] == [("riser", 12.1), ("impact", 12.1),
                                                 ("shimmer", 12.3), ("blip", 12.95)]


def test_events_json_and_qc_written(tmp_path):
    res = _lower_board(_board(tmp_path), tmp_path)
    saved = json.loads((res.scene_dir / "events.json").read_text(encoding="utf-8"))
    assert saved == res.events
    qc = json.loads((res.scene_dir / "launch_qc.json").read_text(encoding="utf-8"))
    assert qc == res.qc
    texts = [e for e in _els(res) if e["kind"] == "text"]
    assert len(qc) == len(texts)
    for q in qc:
        assert {"id", "shot", "words", "size_px", "copy"} <= set(q)
        assert q["id"].startswith(("t1", "w1", "st1", "f1", "fl1", "tw1", "gr1", "lg1"))


def test_lead_clips_local_cues(tmp_path):
    board = _board(tmp_path)
    board["shots"][1]["lead"] = 0.5                     # w1: the repair's lead shifts the timeline
    res = lower(board, tmp_path / "scene")
    w = [e for e in res.events if e.get("shot") == "w1"]
    step = (1.6 + 1.6 - 1.414 + 0.5) / 3                # c.dur grows by the lead
    assert len(w) == 2                                  # the 0.02 local cue is below the lead
    assert [e["kind"] for e in w] == ["tick", "pop"]
    assert w[0]["t"] == pytest.approx(1.414 + (step + 0.02) - 0.5, abs=1e-3)
    assert all(e["t"] >= 1.414 - 1e-9 for e in w)        # never before the shot appears


def test_determinism(tmp_path):
    board = _board(tmp_path)
    a = lower(board, tmp_path / "a")
    b = lower(board, tmp_path / "b")
    for name in ("scene.json", "events.json", "launch_qc.json"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name


def test_fail_soft_unknown_template(tmp_path):
    board = _board(tmp_path)
    board["shots"][2]["template"] = "not_a_real_template"   # unknown template: fail soft
    res = lower(board, tmp_path / "scene")
    assert any(m["code"] == "shot_unlowered" and m["shot"] == "st1" and m["template"] == "not_a_real_template"
               for m in res.messages)
    # a clean fallback title card replaces it (kicker from the product name, text from params)
    assert any(e["id"] == "st1-h1-w0" for e in _els(res))
    assert any(e["kind"] == "text" and e["id"].startswith("st1-") for e in _els(res))
    assert any(e.get("shot") == "st1" and e["kind"] == "swoosh" for e in res.events)


def test_portrait_board_lowers(tmp_path):
    board = _board(tmp_path, portrait=True)
    board["shots"][7]["params"]["name"] = "VectorForge"   # visLen 11 > 7 → the stacked lockup
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages
    assert res.scene["size"] == [540, 960]
    # portrait U = min/1080·1.3; the stacked logo lockup keeps the mark above the name
    mark = _by_id(res, "lg1-mark")
    chars = [e for e in _els(res) if e["id"].startswith("lg1-ch")]
    assert chars and all(c["tracks"]["y"]["keys"][0]["v"] >= mark["tracks"]["y"]["keys"][0]["v"]
                        for c in chars)


def test_grid_background_bakes_gridlines(tmp_path):
    board = _board(tmp_path)
    board["theme"]["background"] = "grid"
    res = lower(board, tmp_path / "scene")
    grid = _by_id(res, "bg-gridlines")
    assert grid["canonical"]["texture"].startswith("assets/")
    assert (res.scene_dir / grid["canonical"]["texture"]).is_file()


def test_color_mix_srgb():
    assert color_mix_srgb("#ff0000", 50, "#0000ff") == "#800080"
    assert color_mix_srgb("#ff0000", 25, "#0000ff", 75) == "#4000bf"
    assert color_mix_srgb("rgba(255,255,255,.06)", 100) == "#ffffff0f"
    # CSS Color 5 premultiplied-alpha interpolation (not #1f1f1f1f)
    assert color_mix_srgb("#ffffff", 0.12, "transparent", 0.88) == "#ffffff1f"
    assert color_mix_srgb("#ffffff", 12, "transparent", 88) == "#ffffff1f"
    assert color_mix_srgb("#ffffff", 12) == "#ffffff1f"
    assert color_mix_srgb("#fff", 12) == "#ffffff1f"
    # percentages summing under 100% also scale the result alpha
    assert color_mix_srgb("#ffffff", 20, "transparent", 30) == "#ffffff33"
    # 4-digit #rgba hex shorthand
    assert color_mix_srgb("#f00f", 100) == "#ff0000"
    assert color_mix_srgb("#f008", 100) == "#ff000088"


def test_tier1_constants():
    assert TIER1_TEMPLATES == ("title", "words", "stat", "features", "flash", "typewriter_hero",
                               "logo", "grid_reveal")
    assert TIER1_TRANSITIONS == ("cut", "fade", "whip", "zoom", "slide", "panel")


def test_kf_accepts_callable_eases_and_title_underline(tmp_path):
    # callable eases must pass through _kf and sample non-linearly
    assert _kf(_back_out(2.0), {})(0.5) == pytest.approx(1.125)
    assert _kf(_back_out(2.0), {})(0.5) > 1.0
    assert _kf(_pow_in(2), {})(0.5) == pytest.approx(0.25)
    board = _board(tmp_path)
    board["theme"]["drift"] = 0.0
    res = lower(board, tmp_path / "scene")
    U = min(board["size"]) / 1080
    # back.out overshoot survives into the baked stat scale track
    assert max(k["v"] for k in _by_id(res, "st1-num")["tracks"]["sx"]["keys"]) > 1.0
    # title reveal duration is 0.75s: at local 21/30 = 0.7s the word is still in motion
    # (a 0.6s reveal starting at 0.1 would already be settled at 0.7)
    w0 = _by_id(res, "t1-h1-w0")
    y21, y26, y30 = (_track_at(w0, "y", f) for f in (21, 26, 30))
    assert y21 - y26 > 0.05
    assert y26 == pytest.approx(y30, abs=0.05)                  # settled by 0.1 + 0.75 = 0.85s
    # highlighted word emits the .uline bar with the runtime.js timing/scale
    u = _by_id(res, "t1-h1-u1")
    assert u["kind"] == "sprite" and u["canonical"]["anchor"] == [0.0, 0.5]
    assert u["canonical"]["height"] == pytest.approx(0.07 * 150 * U)
    assert _track_at(u, "sx", 15) == pytest.approx(0.0)        # local 0.5 < 0.1 + 0.055 + 0.35
    assert 0.0 < _track_at(u, "sx", 18) < 1.0
    assert _track_at(u, "sx", 40) == pytest.approx(1.0, abs=1e-4)   # local 1.33 > 0.505 + 0.55


def test_kicker_and_tagline_layout_case_and_centering(tmp_path):
    board = _board(tmp_path)
    board["theme"]["drift"] = 0.0
    board["shots"][4]["params"]["label"] = "new"
    res = lower(board, tmp_path / "scene")
    U = min(board["size"]) / 1080
    kick = _by_id(res, "t1-kicker")
    assert kick["canonical"]["text"] == "INTRODUCING"
    assert kick["canonical"]["font"]["size_px"] == pytest.approx(round(30 * U, 2))
    assert kick["canonical"]["anchor"] == [0.5, 0.5]
    # expected stack centre for t1 (kicker + heading + sub) with identity camera
    fh = kick["canonical"]["font"]["family_guess"]
    hw = 700
    fb = _by_id(res, "t1-sub")["canonical"]["font"]["family_guess"]
    W, H = board["size"]
    k_h = 30 * U * 1.2
    head_lines = wrap("Ship faster with Acme", 0.86 * W,
                      lambda t: adv(t, fh, hw, 150 * U, -0.025))
    head_h = len(head_lines) * 150 * U * 1.08
    sub_lines = wrap("The planning tool for focused teams.", 0.7 * W,
                     lambda t: adv(t, fb, 400, 38 * U))
    sub_h = len(sub_lines) * 38 * U * 1.35
    gap = 28 * U
    cy = (H - (k_h + head_h + sub_h + 2 * gap)) / 2 + k_h / 2
    assert kick["tracks"]["y"]["keys"][-1]["v"] == pytest.approx(cy, abs=0.05)
    gk = _by_id(res, "gr1-k")
    assert gk["canonical"]["text"] == "WORKS WITH"
    assert gk["canonical"]["font"]["size_px"] == pytest.approx(round(30 * U, 2))
    assert gk["canonical"]["anchor"] == [0.5, 0.5]
    tag = _by_id(res, "lg1-tag")
    assert tag["canonical"]["font"]["size_px"] == pytest.approx(round(38 * U, 2))
    assert tag["canonical"]["anchor"] == [0.5, 0.0]
    fl = _by_id(res, "fl1-lt")
    assert fl["canonical"]["text"] == "NEW"
    # grid_reveal kicker-only stack centres the box at H/2 (not H/2 - h/2)
    gb = _board(tmp_path)
    gb["theme"]["drift"] = 0.0
    gb["duration"] = 1.0
    gb["shots"] = [{"id": "g1", "template": "grid_reveal", "start": 0.0, "dur": 1.0,
                    "in": "cut", "td": 0.0, "params": {"kicker": "Works with"}}]
    gres = lower(gb, tmp_path / "gscene")
    assert _by_id(gres, "g1-k")["tracks"]["y"]["keys"][-1]["v"] == pytest.approx(270.0, abs=0.05)


def test_inset_clips_are_stage_space_and_cover_rest_box(tmp_path):
    board = _board(tmp_path)
    board["theme"]["drift"] = 0.0
    board["shots"][1]["params"]["words"] = ["Ship."]   # single slot: no exit track, rests at track end
    for s in board["shots"][1:]:
        s["in"], s["td"] = "fade", 0.3              # no cut exits: every mask rests at track end
    res = lower(board, tmp_path / "scene")
    clipped = [e for e in _els(res) if (e.get("clip") or {}).get("kind") == "inset"]
    assert clipped
    seen_templates = {e["id"].split("-")[0] for e in clipped}
    assert {"t1", "w1", "lg1"} <= seen_templates, seen_templates
    for e in clipped:
        rect = e["clip"]["rect"]
        assert rect != [0.0, 0.0, e["canonical"]["width"], e["canonical"]["height"]], e["id"]
        assert rect[2] > 0 and rect[3] > 0
        w, h = e["canonical"]["width"], e["canonical"]["height"]
        ax, ay = e["canonical"]["anchor"]
        xk = e["tracks"].get("x", {}).get("keys")
        yk = e["tracks"].get("y", {}).get("keys")
        rest_x = xk[-1]["v"] if xk else 0.0
        rest_y = yk[-1]["v"] if yk else 0.0
        left, top = rest_x - ax * w, rest_y - ay * h
        assert rect[0] <= left + 0.05 and rect[0] + rect[2] >= left + w - 0.05, (e["id"], rect, left, w)
        assert rect[1] <= top + 0.05 and rect[1] + rect[3] >= top + h - 0.05, (e["id"], rect, top, h)
        assert rect[0] > 0 and rect[1] > 0, (e["id"], rect)        # stage px, not element-local zeros


def test_panel_overlays_cover_full_stage_height(tmp_path):
    res = _lower_board(_board(tmp_path), tmp_path)
    panels = [e for e in _els(res) if e["id"].startswith("panel-")]
    assert panels
    H = res.scene["size"][1]
    for p in panels:
        assert p["canonical"]["anchor"] == [0.0, 0.0]
        h = p["canonical"]["height"]
        yk = p["tracks"].get("y", {}).get("keys")
        top = (yk[-1]["v"] if yk else 0.0) - p["canonical"]["anchor"][1] * h
        assert top <= 0.0 and top + h >= H, (p["id"], top, h, H)


def test_shadow_opacity_matches_css_not_double_attenuated(tmp_path):
    res = _lower_board(_board(tmp_path), tmp_path)
    for eid, css_alpha in (("f1-c0", 0.25), ("gr1-p0", 0.22)):
        s = _by_id(res, eid)["shadow"][0]
        colour = s["color"].lstrip("#")
        a = int(colour[6:8], 16) / 255 if len(colour) == 8 else 1.0
        assert a * s["opacity"] == pytest.approx(css_alpha, abs=1 / 255), (eid, s)


def test_features_row_cards_stretch_to_equal_height(tmp_path):
    board = _board(tmp_path)
    items = board["shots"][3]["params"]["items"]
    items[1]["body"] = "A much longer body that wraps across several lines so this card is taller"
    res = lower(board, tmp_path / "scene")
    h0, h1, h2 = (_by_id(res, f"f1-c{i}")["canonical"]["height"] for i in (0, 1, 2))
    assert h0 == h1 == h2 and h1 > 0, (h0, h1, h2)


def test_failsoft_preserves_shot_background_plate(tmp_path):
    board = _board(tmp_path)
    board["shots"][0]["theme"] = {"bg": "#101010"}
    board["shots"][0]["template"] = "boom"
    import keepframe.launch.lower as L

    def boom(ctx, p):
        ctx.text_el("boom-partial", 10, 10, 50, 20, "partial", "Inter", 400, 20, "#ffffff")
        raise RuntimeError("kaboom")

    L.TEMPLATES["boom"] = boom
    try:
        res = lower(board, tmp_path / "scene")
    finally:
        L.TEMPLATES.pop("boom", None)
    assert _by_id(res, "t1-bg")["canonical"]["texture"]
    ids = {e["id"] for e in _els(res)}
    assert "boom-partial" not in ids
    assert any(i.startswith("t1-h1-w") for i in ids)


def test_tracking_tracks_emitted(tmp_path):
    res = _lower_board(_board(tmp_path), tmp_path)
    for eid, val in (("t1-kicker", 0.14), ("t1-h1-w0", -0.025), ("st1-num", -0.04),
                     ("f1-c0t", -0.01), ("fl1-lt", 0.18), ("fl1-it0", -0.03),
                     ("tw1-tw", -0.03), ("gr1-k", 0.14), ("gr1-p0", 0.0),
                     ("gr1-pt0", -0.01), ("lg1-ch0", -0.035)):
        tr = _by_id(res, eid)["canonical"].get("tracking")
        if val == 0.0:
            assert tr is None, eid
        else:
            assert tr == {"keys": [{"t": 0, "v": val}]}, eid
    for eid in ("t1-sub", "lg1-tag", "f1-c0b"):
        assert "tracking" not in _by_id(res, eid)["canonical"], eid


def test_flash_items_visible_and_fill_tracks(tmp_path):
    res = _lower_board(_board(tmp_path), tmp_path)
    items = [_by_id(res, f"fl1-it{i}") for i in range(3)]
    fills = [_by_id(res, f"fl1-sf{i}") for i in range(3)]
    starts = []
    for i, it in enumerate(items):
        a, b = it["visible"]
        active = [f for f in range(a, b + 1) if _track_at(it, "opacity", f) > 0.999]
        assert active, f"item {i} never reaches opacity 1"
        assert active == list(range(active[0], active[-1] + 1)), (i, active)
        starts.append(active[0])
    assert starts[0] == items[0]["visible"][0]
    assert starts[0] < starts[1] < starts[2]
    # items 1 and 2 are hidden before their step; the last item stays visible
    assert _track_at(items[1], "opacity", items[1]["visible"][0]) == pytest.approx(0.0)
    assert _track_at(items[2], "opacity", items[2]["visible"][0]) == pytest.approx(0.0)
    assert _track_at(items[2], "opacity", items[2]["visible"][1]) > 0.999
    for i, fill in enumerate(fills):
        a, b = fill["visible"]
        if i > 0:
            assert _track_at(fill, "sx", a) == pytest.approx(0.0)
            assert _track_at(fill, "sx", starts[i] - 1) == pytest.approx(0.0, abs=1e-6)
        assert _track_at(fill, "sx", starts[i] + 1) > 0.99
        assert _track_at(fill, "sx", b) > 0.99


def test_shot_z_bands_do_not_overlap(tmp_path):
    board = _board(tmp_path)
    res = lower(board, tmp_path / "scene")
    els = _els(res)
    ranges = []
    for s in board["shots"]:
        zs = [e["z"]["keys"][0]["v"] for e in els if e["id"].startswith(s["id"] + "-")]
        assert zs, s["id"]
        ranges.append((min(zs), max(zs)))
    for (a0, b0), (a1, b1) in zip(ranges, ranges[1:]):
        assert b0 < a1, (a0, b0, a1, b1)
    panel_z = _by_id(res, "panel-0")["z"]["keys"][0]["v"]
    assert panel_z > max(b for _, b in ranges)


def test_features_content_box_and_no_title_highlight(tmp_path):
    board = _board(tmp_path)
    board["shots"][3]["params"]["highlight"] = "need"
    board["shots"][3]["params"]["items"][0]["title"] = "Plan sprints carefully today"
    board["shots"][3]["params"]["items"][0]["body"] = "Fast planning for focused product teams everywhere"
    res = lower(board, tmp_path / "scene")
    U = min(board["size"]) / 1080
    card = _by_id(res, "f1-c0")
    assert card["canonical"]["width"] == pytest.approx(380 * U + 2 * 34 * U + 2, abs=0.01)
    # features passes no highlight to words(): no highlight colours and no underline
    assert not [e for e in _els(res) if e["id"].startswith("f1-h2-u")]
    words = [e for e in _els(res) if e["id"].startswith("f1-h2-w")]
    assert words and all(e["canonical"]["color"] == "#f5f6f7" for e in words)
    # card text wraps at the 380U content width, not the padded width
    tf = _by_id(res, "f1-c0t")
    fh = tf["canonical"]["font"]["family_guess"]
    hw = tf["canonical"]["font"]["weight"]
    lines = wrap(board["shots"][3]["params"]["items"][0]["title"], 380 * U,
                 lambda s: adv(s, fh, hw, 34 * U, -0.01))
    assert tf["canonical"]["text"] == "\n".join(lines)
    assert tf["canonical"]["text"] != "\n".join(
        wrap(board["shots"][3]["params"]["items"][0]["title"], 380 * U - 2 * 34 * U,
             lambda s: adv(s, fh, hw, 34 * U, -0.01)))


def test_multiple_panel_transitions(tmp_path):
    board = _board(tmp_path)
    board["shots"][4]["in"], board["shots"][4]["td"] = "panel", 0.3
    board["shots"][5]["in"], board["shots"][5]["td"] = "cut", 0.0
    board["shots"][6]["in"], board["shots"][6]["td"] = "panel", 0.3
    res = lower(board, tmp_path / "scene")
    panels = [e for e in _els(res) if e["id"].startswith("panel-")]
    assert [e["id"] for e in panels] == ["panel-0", "panel-1"]
    shot_z = [e["z"]["keys"][0]["v"] for e in _els(res)
              if not e["id"].startswith(("panel-", "bg-"))]
    assert all(e["z"]["keys"][0]["v"] > max(shot_z) for e in panels)
    assert panels[0]["visible"][1] < panels[1]["visible"][0]
    assert all(e["canonical"]["width"] == 960 for e in panels)


def test_grid_pill_center_anchor_and_failsoft_qc(tmp_path):
    board = _board(tmp_path)
    board["theme"]["drift"] = 0.0
    res = lower(board, tmp_path / "scene")
    plate, text = _by_id(res, "gr1-p0"), _by_id(res, "gr1-pt0")
    assert plate["canonical"]["anchor"] == [0.5, 0.5]
    assert text["canonical"]["anchor"] == [0.5, 0.5]
    last = min(plate["visible"][1], text["visible"][1])
    assert _track_at(plate, "x", last) == pytest.approx(_track_at(text, "x", last), abs=0.05)
    assert _track_at(plate, "y", last) == pytest.approx(_track_at(text, "y", last), abs=0.05)

    # a template raising after emitting a text element leaves no orphan QC entry
    import keepframe.launch.lower as L

    def boom(ctx, p):
        ctx.text_el("boom-t1", 10, 10, 50, 20, "partial copy", "Inter", 400, 20, "#ffffff")
        raise RuntimeError("kaboom")

    board2 = _board(tmp_path)
    board2["shots"] = [{"id": "boom", "template": "boom", "start": 0.0, "dur": 1.0,
                        "in": "cut", "td": 0.0, "params": {}}]
    orig = L.TEMPLATES.get("boom")
    L.TEMPLATES["boom"] = boom
    try:
        res2 = lower(board2, tmp_path / "scene2")
    finally:
        if orig is None:
            L.TEMPLATES.pop("boom", None)
        else:
            L.TEMPLATES["boom"] = orig
    assert any(m["code"] == "shot_unlowered" and m["shot"] == "boom" for m in res2.messages)
    ids = {e["id"] for e in _els(res2)}
    assert "boom-t1" not in ids
    assert all(q["id"] in ids for q in res2.qc), [q for q in res2.qc if q["id"] not in ids]
    assert any(q["shot"] == "boom" for q in res2.qc)


def test_palette_truthiness_and_asset_dedupe(tmp_path):
    board = _board(tmp_path)
    board["theme"]["shot_bgs"] = ["#ff0000"]
    board["shots"][0]["theme"] = {}                       # {} is truthy in JS: no shot_bgs fallback
    res = lower(board, tmp_path / "scene")
    assert not any(e["id"] == "t1-bg" for e in _els(res))

    board2 = _board(tmp_path)
    uri = board2["shots"][7]["params"]["logo"]
    board2["shots"].append({"id": "lg2", "template": "logo", "start": 13.4, "dur": 1.0,
                            "in": "cut", "td": 0.0, "params": {"name": "Acme", "logo": uri}})
    board2["duration"] = 14.4
    res2 = lower(board2, tmp_path / "scene2")
    t1 = _by_id(res2, "lg1-mark")["canonical"]["texture"]
    t2 = _by_id(res2, "lg2-mark")["canonical"]["texture"]
    assert t1 == t2 and len(list((tmp_path / "scene2" / "assets").glob("logo-*"))) == 1


# ---- the aes engine wiring (FakeAes stands in for the binary) -------------------------------------
class FakeAes:
    """Stands in for the binary at ``keepframe.render.aes._run``: renders PNGs whose pixels encode
    the frame number, JSONL events (frame + done) on stdout — scene/2-safe (raw json.loads)."""

    def __init__(self, monkeypatch, exit_code=0, stderr="", omit_done=False, stdout_override=None,
                 done_extra=None, diagnostics=None):
        self.calls: list[list[str]] = []
        self.scenes: list[dict] = []
        self.exit_code, self.stderr = exit_code, stderr
        self.omit_done, self.stdout_override, self.done_extra = omit_done, stdout_override, done_extra
        self.diagnostics = diagnostics or []
        monkeypatch.setattr(A, "_run", self)
        monkeypatch.setattr(A, "find_aes_bin", lambda bin=None: Path("/fake/aes"))

    def __call__(self, bin, args):
        self.calls.append([str(bin), *map(str, args)])
        if self.stdout_override is not None:
            return subprocess.CompletedProcess(args, self.exit_code, stdout=self.stdout_override,
                                                stderr=self.stderr)
        scene = json.loads(Path(args[1]).read_text(encoding="utf-8"))
        self.scenes.append(scene)
        pick = self._pick(args)
        out = Path(args[args.index("--out") + 1])
        for f in pick:
            ok, png = cv2.imencode(".png", np.full((4, 6, 3), (f * 7) % 256, np.uint8))
            assert ok
            (out / f"f_{f:05d}.png").write_bytes(png.tobytes())
        lines = []
        if self.diagnostics:
            lines.append({"event": "diagnostics", "diagnostics": list(self.diagnostics)})
        lines += [{"event": "frame", "frame": int(f), "done": i + 1, "total": len(pick)}
                  for i, f in enumerate(pick)]
        if not self.omit_done:
            lines.append({"event": "done", "out": str(out), **(self.done_extra or {})})
        return subprocess.CompletedProcess(args, self.exit_code,
                                            stdout="".join(json.dumps(l) + "\n" for l in lines),
                                            stderr=self.stderr)

    @staticmethod
    def _pick(args) -> list[int]:
        if "--frame" in args:
            return [int(args[args.index("--frame") + 1])]
        a, b = args[args.index("--frames") + 1].split("..")
        return list(range(int(a), int(b)))


def test_render_aes_full_board_and_render_json(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    board = _board(tmp_path)
    r = render(None, board["size"], 30.0, 13.4, tmp_path / "out", engine="aes", board=board)
    call = fake.calls[0]
    assert call[1] == "render" and call[2].endswith("scene.json")
    fonts_at = [i + 1 for i, c in enumerate(call) if c == "--fonts"]
    assert len(fonts_at) == 1 and Path(call[fonts_at[0]]).name == "fonts"
    assert "--json" in call
    assert "--shutter" not in call and "--samples" not in call   # aes @ dde9aab lacks those flags
    scene = json.loads(Path(call[2]).read_text(encoding="utf-8"))
    assert scene["motion_blur"]["shutter"] == 0.5 and scene["motion_blur"]["max_samples"] == 16
    assert call[-2:] == ["--frames", "0..402"]                       # exclusive end, whole scene
    names = sorted(p.name for p in (tmp_path / "out" / "frames").glob("f_*.png"))
    assert names == [f"f_{i:05d}.png" for i in range(402)]           # encode()'s positional contract
    assert r["stats"] == {"frames": 402, "samples": 402, "blurred": 0, "render_s": r["stats"]["render_s"],
                          "workers": 1, "gpu_renderer": "aes-cpu"}
    saved = json.loads((tmp_path / "out" / "render.json").read_text(encoding="utf-8"))
    assert saved == r
    events = json.loads((tmp_path / "out" / "scene" / "events.json").read_text(encoding="utf-8"))
    assert r["events"] == events                                    # audio.py consumes these unchanged
    assert not (tmp_path / "out" / ".aes_frames").exists()          # staging cleaned up
    assert (tmp_path / "out" / "scene" / "launch_qc.json").is_file()


def test_render_aes_sparse_frames_positional_names(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    board = _board(tmp_path)
    r = render(None, board["size"], 30.0, 13.4, tmp_path / "out", engine="aes", board=board,
               frames=[0, 5, 10])
    picks = [c[-2:] for c in fake.calls]
    assert picks == [["--frame", "0"], ["--frame", "5"], ["--frame", "10"]]
    pixel = lambda i: int(cv2.imread(str(tmp_path / "out" / "frames" / f"f_{i:05d}.png"))[0, 0, 0])
    assert [pixel(i) for i in range(3)] == [0, 35, 70]               # (f·7)%256 of frames 0, 5, 10
    assert r["stats"]["frames"] == 3


def test_render_aes_samples_one_omits_motion_flags(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    board = _board(tmp_path)
    render(None, board["size"], 30.0, 13.4, tmp_path / "out", engine="aes", board=board,
           samples=1, frames=[0])
    assert "--shutter" not in fake.calls[0] and "--samples" not in fake.calls[0]
    scene = json.loads((tmp_path / "out" / "scene" / "scene.json").read_text(encoding="utf-8"))
    assert "motion_blur" not in scene


def test_render_aes_reused_scene_samples_one_strips_motion_blur(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    board = _board(tmp_path)
    lowered = lower(board, tmp_path / "scene")
    assert "motion_blur" in json.loads(lowered.scene_path.read_text(encoding="utf-8"))
    out = tmp_path / "out"
    render(None, board["size"], 30.0, 13.4, out, engine="aes", scene_dir=lowered.scene_dir,
           samples=1, frames=[0])
    call = fake.calls[0]
    assert "--shutter" not in call and "--samples" not in call
    passed = Path(call[2])
    assert passed != lowered.scene_path and passed.parent == lowered.scene_dir
    assert "motion_blur" not in fake.scenes[0]
    assert not passed.exists()                                    # temp scene cleaned up


def test_render_aes_motion_flags_opt_in(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    board = _board(tmp_path)
    render(None, board["size"], 30.0, 13.4, tmp_path / "out", engine="aes", board=board,
           frames=[0], pass_motion_blur_flags=True, samples=8, shutter=0.4)
    call = fake.calls[0]
    assert call[call.index("--shutter") + 1] == "0.4"
    assert call[call.index("--samples") + 1] == "8"


def test_render_aes_invalid_frame_does_not_write_scene(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    board = _board(tmp_path)
    out = tmp_path / "never"
    with pytest.raises(RenderError, match="out of range"):
        render(None, board["size"], 30.0, 13.4, out, engine="aes", board=board, frames=[402])
    assert fake.calls == []
    assert not (out / "scene").exists()


def test_render_aes_done_event_stats(tmp_path, monkeypatch):
    FakeAes(monkeypatch, done_extra={"samples": 7, "blurred": 2})
    board = _board(tmp_path)
    r = render(None, board["size"], 30.0, 13.4, tmp_path / "out", engine="aes", board=board,
               frames=[0, 1])
    assert r["stats"]["samples"] == 7 and r["stats"]["blurred"] == 2


def test_render_aes_scene_dir_reuse(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    board = _board(tmp_path)
    lowered = lower(board, tmp_path / "scene")
    r = render(None, board["size"], 30.0, 13.4, tmp_path / "out", engine="aes",
               scene_dir=lowered.scene_dir, frames=[0])
    assert Path(fake.calls[0][2]) == lowered.scene_path             # the existing scene.json is reused
    assert r["events"] == lowered.events
    assert r["messages"] == []


def test_render_aes_diagnostics_kept_as_messages(tmp_path, monkeypatch):
    FakeAes(monkeypatch, diagnostics=[{"code": "COMP004", "severity": "warning",
                                        "message": "fallback font"}])
    board = _board(tmp_path)
    r = render(None, board["size"], 30.0, 13.4, tmp_path / "out", engine="aes", board=board,
               frames=[0])
    assert {"code": "COMP004", "message": "fallback font"} in r["messages"]
    assert r["messages"], r["messages"]


def test_render_aes_error_paths(tmp_path, monkeypatch):
    board = _board(tmp_path)
    diag = json.dumps({"event": "diagnostics", "diagnostics": [
        {"code": "COMP002", "severity": "error", "message": "assets/gone.png missing"}]})
    FakeAes(monkeypatch, exit_code=1, stdout_override=diag)
    with pytest.raises(RenderError, match="COMP002"):
        render(None, board["size"], 30.0, 13.4, tmp_path / "e1", engine="aes", board=board, frames=[0])
    FakeAes(monkeypatch, exit_code=2, stderr="ffmpeg not found")
    with pytest.raises(RenderError, match="aes_failed"):
        render(None, board["size"], 30.0, 13.4, tmp_path / "e2", engine="aes", board=board, frames=[0])
    FakeAes(monkeypatch, omit_done=True)
    with pytest.raises(RenderError, match="done"):
        render(None, board["size"], 30.0, 13.4, tmp_path / "e3", engine="aes", board=board, frames=[0])
    fake = FakeAes(monkeypatch)
    for bad in ([402], [-1]):
        with pytest.raises(RenderError, match="out of range"):
            render(None, board["size"], 30.0, 13.4, tmp_path / "e4", engine="aes", board=board,
                   frames=bad)
    assert fake.calls == []


def test_render_aes_requires_board_or_scene_dir(tmp_path):
    with pytest.raises(ValueError, match="board or scene_dir"):
        render(None, (960, 540), 30.0, 13.4, tmp_path / "o", engine="aes")


def test_render_browser_engine_requires_html(tmp_path):
    with pytest.raises(ValueError, match="html is required"):
        render(None, (960, 540), 30.0, 1.0, tmp_path / "o")


def test_render_browser_signature_unchanged():
    import inspect
    sig = inspect.signature(render)
    assert sig.parameters["engine"].default == "browser"
    for name in ("workers", "samples", "shutter", "gpu", "frames"):
        assert name in sig.parameters
    assert list(sig.parameters)[:5] == ["html", "size", "fps", "duration", "out_dir"]


# ---- Chromium event parity (the PR-K1 acceptance gate) --------------------------------------------
@pytest.mark.browser
def test_event_parity_with_chromium(tmp_path):
    from keepframe.launch.render import probe

    board = _board(tmp_path)
    html = compose(board, tmp_path / "page.html")
    chrome = probe(html, board["size"], gpu=False)
    ours = lower(board, tmp_path / "scene")
    a, c = ours.events, chrome["events"]
    assert len(a) == len(c), f"{len(a)} lowered vs {len(c)} chromium events"
    worst_t = worst_g = worst_p = 0.0
    for x, y in zip(a, c):
        assert x["kind"] == y["kind"], (x, y)
        assert x.get("shot") == y.get("shot"), (x, y)
        worst_t = max(worst_t, abs(x["t"] - y["t"]))
        worst_g = max(worst_g, abs(float(x["gain_db"]) - float(y["gain_db"])))
        worst_p = max(worst_p, abs(float(x["pan"]) - float(y["pan"])))
    assert worst_t <= 0.002, f"worst t diff {worst_t}"
    assert worst_g <= 1e-6, f"worst gain_db diff {worst_g}"
    assert worst_p <= 1e-4, f"worst pan diff {worst_p}"
    print(f"\nevent parity: n={len(a)}, worst t={worst_t:.6f}s, gain={worst_g}, pan={worst_p}")


def _real_aes_bin() -> Path | None:
    for c in (os.environ.get("KEEPFRAME_AES_BIN"),
              r"E:\ProjectStorage\Rust\aesthetic-plusplus\target\debug\aes.exe",
              shutil.which("aes")):
        if c and Path(c).is_file():
            return Path(c)
    return None


REAL_AES_BIN = _real_aes_bin()


@pytest.mark.browser
@pytest.mark.skipif(REAL_AES_BIN is None, reason="real aes binary not available")
def test_real_aes_pixel_parity_sampled_frames(tmp_path):
    board = _board(tmp_path)
    board["theme"]["grain"] = 0.0
    board["theme"]["vignette"] = 0.0
    scale = 1.4                                   # room for every entrance to settle inside its shot
    for s in board["shots"]:
        s["start"] = round(s["start"] * scale, 3)
        s["dur"] = round(s["dur"] * scale, 3)
    board["duration"] = round(board["duration"] * scale, 3)
    fps = float(board["fps"])
    shots = board["shots"]
    samples: list[tuple[str, int]] = []
    for i, s in enumerate(shots):
        nxt = shots[i + 1] if i + 1 < len(shots) else None
        end = (nxt["start"] - (0.0 if (nxt.get("in") or "cut") == "cut" else nxt.get("td", 0.3))
               if nxt is not None else board["duration"])
        t = min(s["start"] + 0.85 * s["dur"], end - 0.08)
        samples.append((s["id"], int(round(t * fps))))
    tw = next(s for s in shots if s["id"] == "tw1")
    samples.append(("panel", int(round(tw["start"] * fps))))     # panel sweep at full width
    assert len({f for _, f in samples}) == len(samples)
    frames = [f for _, f in samples]

    html = compose(board, tmp_path / "page.html")
    out_b = tmp_path / "browser"
    out_a = tmp_path / "aes"
    render(html, board["size"], fps, board["duration"], out_b, engine="browser",
           workers=1, samples=1, frames=frames, gpu=False)
    render(None, board["size"], fps, board["duration"], out_a, engine="aes",
           board=board, samples=1, frames=frames, aes_bin=REAL_AES_BIN)

    W, H = board["size"]
    primary_bgr = np.array([0xf1, 0x66, 0x63], np.float32)       # #6366f1
    rows = []
    for i, (label, f) in enumerate(samples):
        b = cv2.imread(str(out_b / "frames" / f"f_{f:05d}.png"), cv2.IMREAD_COLOR)
        a = cv2.imread(str(out_a / "frames" / f"f_{i:05d}.png"), cv2.IMREAD_COLOR)
        assert b is not None and a is not None and a.shape == b.shape == (H, W, 3)
        l1 = float(np.abs(a.astype(np.float32) - b.astype(np.float32)).mean())
        rows.append((label, f, l1))
        if label == "panel":
            for img, who in ((a, "aes"), (b, "chromium")):
                for y in (100, H - 100):
                    px = img[y, W // 2].astype(np.float32)
                    assert np.abs(px - primary_bgr).max() <= 8.0, (who, y, px, primary_bgr)
        else:
            assert float(a.std()) > 1.0, f"{label} frame {f}: aes drew a blank frame"
    print("\nreal aes vs Chromium pixel parity (samples=1, mean L1 0-255):")
    for label, f, l1 in rows:
        print(f"  {label:4s} frame {f:3d}  mean L1 {l1:6.3f}")
    shot_l1 = [l1 for label, _, l1 in rows if label != "panel"]
    mean_l1 = float(np.mean(shot_l1))
    worst_label, worst_frame, worst_l1 = max(rows, key=lambda r: r[2])
    print(f"  overall mean L1 {mean_l1:.3f}; worst {worst_label} frame {worst_frame}: {worst_l1:.3f}")
    assert mean_l1 < 15.0, f"overall mean L1 {mean_l1:.3f}"
    assert worst_l1 < 30.0, f"worst frame {worst_label} {worst_frame}: {worst_l1:.3f}"
