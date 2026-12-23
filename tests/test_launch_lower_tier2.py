"""Phase 3 / PR-K2b: all 14 Tier-2 launch templates, Tier-1 SVG icon glyphs, photo ground,
the ``iris`` clip fix, and ``keepframe.scene/2`` primitive coverage.

Fast tests lower a synthetic board exercising every Tier-2 template with real temp PNG assets;
the browser-marked test proves exact event parity against Chromium (compose + probe vs lower).
"""
from __future__ import annotations

import json
import math
import os
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe.launch.lower import (CURSOR_PATH, ICONS, SUPPORTED_TEMPLATES, TIER1_TEMPLATES,
                                    TIER2_TEMPLATES, TIER3_TEMPLATES, lower)


# ---- synthetic assets / boards --------------------------------------------------------------------
def _png(path: Path, w: int, h: int, colour, extra=None) -> str:
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = colour
    if extra is not None:
        extra(img)
    cv2.imwrite(str(path), img)
    return path.resolve().as_uri()


def _assets(tmp: Path) -> dict:
    def shot_extra(img):
        cv2.rectangle(img, (60, 50), (520, 330), (200, 120, 60), -1)
        cv2.circle(img, (700, 200), 90, (80, 200, 120), -1)

    def mob_extra(img):
        cv2.circle(img, (225, 480), 150, (220, 200, 80), -1)

    shot = _png(tmp / "shot.png", 960, 540, (40, 60, 90), shot_extra)
    mobile = _png(tmp / "mobile.png", 450, 960, (30, 90, 60), mob_extra)
    photo = _png(tmp / "photo.png", 1280, 720, (80, 40, 20), shot_extra)
    frames = []
    for i in range(3):
        frames.append(_png(tmp / f"frame{i}.png", 1280, 720, (20 + i * 50, 40, 80),
                           lambda img, i=i: cv2.circle(img, (640, 360), 120 + 40 * i, (220, 220, 80), -1)))
    logo = tmp / "logo.png"
    lg = np.zeros((120, 120, 4), np.uint8)
    cv2.circle(lg, (60, 60), 48, (241, 102, 99, 255), -1)
    cv2.imwrite(str(logo), lg)
    return {"shot": shot, "mobile": mobile, "photo": photo, "frames": frames, "logo": logo.resolve().as_uri()}


def _theme(assets: dict) -> dict:
    return {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
            "font_heading": "Inter", "font_body": "Inter", "heading_weight": 700,
            "case": "none", "background": "mesh", "grain": 0.05, "drift": 0.8,
            "blob_opacity": 0.28, "radius": 16, "photo": assets["photo"]}


def _tier2_board(tmp: Path) -> dict:
    """All 14 Tier-2 templates + an iris transition + photo ground."""
    a = _assets(tmp)
    shot = {"path": a["shot"], "w": 960, "h": 540}
    mob = {"path": a["mobile"], "w": 450, "h": 960}
    shots = [
        {"id": "bt", "template": "blur_title", "start": 0.0, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"text": "Acme", "sub": "Ship faster today", "photo": True}},
        {"id": "ks", "template": "kinetic_sentence", "start": 2.5, "dur": 3.0, "in": "iris", "td": 0.3,
         "params": {"lines": ["Every day, ideas are born", "But most never become real"],
                    "emphasis": ["born", "real"], "style": "color", "size": "huge",
                    "accent": "cursor"}},
        {"id": "pr", "template": "prompt", "start": 5.5, "dur": 3.5, "in": "cut", "td": 0.0,
         "params": {"text": "Plan my launch", "placeholder": "Ask anything",
                    "answer": "Here is the plan", "results": ["Roadmap", "Tasks", "Docs"]}},
        {"id": "uh", "template": "ui_hero", "start": 9.0, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"headline": "Your product", "highlight": "product", "shot": shot}},
        {"id": "uz", "template": "ui_zoom", "start": 11.5, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"label": "Zoom feature", "shot": shot, "focus": [0.3, 0.25, 0.4, 0.3]}},
        {"id": "uc", "template": "ui_clip", "start": 14.0, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"headline": "Live demo", "label": "Workflow",
                    "clip": {"frames": a["frames"], "w": 1280, "h": 720}}},
        {"id": "sp", "template": "split", "start": 16.5, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"title": "Ship faster", "highlight": "faster", "body": "One sentence here.",
                    "shot": shot, "crops": [[0.1, 0.1, 0.3, 0.3], [0.5, 0.4, 0.3, 0.3]]}},
        {"id": "mb", "template": "mobile", "start": 19.0, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"title": "On the go", "highlight": "go", "shot": mob}},
        {"id": "st", "template": "spotlight", "start": 21.5, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"label": "Key detail", "body": "Why it matters.", "shot": shot,
                    "focus": [0.3, 0.25, 0.4, 0.3]}},
        {"id": "ob", "template": "orbit", "start": 24.0, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"center": "Acme", "highlight": "Acme",
                    "items": [{"title": "Fast", "icon": "bolt"}, {"title": "Secure", "icon": "lock"},
                              {"title": "Global", "icon": "globe"}]}},
        {"id": "nw", "template": "network", "start": 26.5, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"center": "Acme", "nodes": ["Students", "Staff", "Faculty", "Researchers"],
                    "caption": "Connecting everyone", "captionHighlight": "everyone"}},
        {"id": "cd", "template": "cards_dof", "start": 29.0, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"items": [{"title": "Plan", "body": "Fast planning.", "icon": "bolt"},
                              {"title": "Build", "body": "Ship code.", "icon": "chart"},
                              {"title": "Ship", "body": "Go live.", "icon": "check"},
                              {"title": "Scale", "body": "Grow.", "icon": "globe"}]}},
        {"id": "mu", "template": "macro_ui", "start": 31.5, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"target": "input", "text": "Plan my launch", "placeholder": "Ask anything",
                    "icon": "spark"}},
        {"id": "or", "template": "orbs", "start": 34.0, "dur": 2.5, "in": "cut", "td": 0.0,
         "params": {"text": "Build something real", "highlight": "real", "count": 5, "photo": True}},
    ]
    return {"size": [960, 540], "fps": 30, "duration": 36.5, "bpm": 120, "beat": 0.5,
            "product": {"name": "Acme", "url": "https://acme.test"},
            "theme": _theme(a), "shots": shots}


def _by_id(res, eid: str) -> dict:
    return next(e for e in res.scene["elements"] if e["id"] == eid)


def _els(res, prefix: str) -> list[dict]:
    return [e for e in res.scene["elements"] if e["id"].startswith(prefix)]


def _all_paths(e: dict) -> list[str]:
    return [p["d"] for p in (e.get("svg") or {}).get("paths", [])]


def _has_icon_d(e: dict, name: str) -> bool:
    return ICONS[name] in _all_paths(e)


def _assert_scene_valid(res, W: int, H: int, frames: int):
    scene = res.scene
    assert scene["schema"] == "keepframe.scene/2"
    assert scene["size"] == [W, H] and scene["frames"] == frames
    ids = [e["id"] for e in scene["elements"]]
    assert len(ids) == len(set(ids)), "duplicate element ids"
    for e in scene["elements"]:
        assert e["kind"] in ("text", "sprite", "svg", "ui", "3d", "group"), e["id"]
        a, b = e["visible"]
        assert 0 <= a < b <= frames - 1, (e["id"], e["visible"])
        assert e["tracks"], e["id"]
        for p, tr in e["tracks"].items():
            ts = [k["t"] for k in tr["keys"]]
            assert ts == sorted(ts) and len(set(ts)) == len(ts), (e["id"], p, ts)
            assert all(0 <= t <= frames for t in ts), (e["id"], p)
            assert all(math.isfinite(k["v"]) for k in tr["keys"]), (e["id"], p)
        zt = e["z"]["keys"]
        zs = [k["t"] for k in zt]
        assert zs == sorted(zs) and len(set(zs)) == len(zs), e["id"]
        assert all(math.isfinite(k["v"]) for k in zt), e["id"]
        canon = e["canonical"]
        assert 0 < canon["width"] <= 16384 and 0 < canon["height"] <= 16384, e["id"]
        assert len(canon["anchor"]) == 2 and all(math.isfinite(v) for v in canon["anchor"])
        if e["kind"] == "text":
            assert canon.get("text") is not None and canon["font"]["size_px"] > 0, e["id"]
            steps = canon.get("text_steps") or []
            st = [s["t"] for s in steps]
            assert st == sorted(st) and all(math.isfinite(v) for v in st), e["id"]
        if canon.get("tracking"):
            tk = canon["tracking"]["keys"]
            ts = [k["t"] for k in tk]
            assert ts == sorted(ts) and len(set(ts)) == len(ts), (e["id"], "tracking")
            assert all(math.isfinite(k["v"]) for k in tk), (e["id"], "tracking")
        if canon.get("style"):
            fill = canon["style"].get("fill")
            if fill:
                assert fill["kind"] in ("linear", "radial")
                assert len(fill["stops"]) >= 2
                offs = [s["offset"] for s in fill["stops"]]
                assert offs == sorted(offs)
                for s in fill["stops"]:
                    c = s["color"]
                    assert c.startswith("#") and len(c) in (4, 7), (e["id"], c)
        for sh in e.get("shadow") or []:
            assert sh["color"].startswith("#") and len(sh["color"]) in (4, 5, 7, 9), (e["id"], sh)
            assert math.isfinite(sh["blur"]) and sh["blur"] >= 0
        if e.get("backdrop_blur") is not None:
            assert math.isfinite(e["backdrop_blur"]) and e["backdrop_blur"] >= 0
        if e.get("blend"):
            assert e["blend"] in ("screen", "overlay", "multiply", "normal")
        if e.get("filter"):
            for name, tr in e["filter"].items():
                assert name in ("blur", "brightness", "saturate")
                ts = [k["t"] for k in tr["keys"]]
                assert ts == sorted(ts) and len(set(ts)) == len(ts), (e["id"], name)
                assert all(math.isfinite(k["v"]) and k["v"] >= 0 for k in tr["keys"]), (e["id"], name)
        if e["kind"] == "svg":
            assert e.get("svg") and e["svg"].get("paths"), e["id"]
            vb = e["svg"]["view_box"]
            assert len(vb) == 4 and vb[2] > 0 and vb[3] > 0, e["id"]
            for p in e["svg"]["paths"]:
                assert isinstance(p["d"], str) and p["d"].strip(), e["id"]
                for key in ("stroke", "fill"):
                    c = p.get(key)
                    if c and c != "none":
                        assert c.startswith("#") and len(c) in (4, 5, 7, 9), (e["id"], key, c)
                if p.get("dash"):
                    d = p["dash"]
                    assert d["len"] > 0
                    if d.get("offset"):
                        ts = [k["t"] for k in d["offset"]["keys"]]
                        assert ts == sorted(ts) and len(set(ts)) == len(ts), (e["id"], "dash")
        tex = canon.get("texture")
        if tex:
            assert tex.startswith("assets/"), (e["id"], tex)
            assert "\\" not in tex and "file:" not in tex and ":" not in tex, (e["id"], tex)
            assert (res.scene_dir / tex).is_file(), (e["id"], tex)


def _z_bands(board: dict, res) -> list[tuple[int, int]]:
    bands = []
    for s in board["shots"]:
        zs = []
        for e in _els(res, s["id"] + "-"):
            for k in e["z"]["keys"]:
                zs.append(int(k["v"]))
        assert zs, s["id"]
        bands.append((min(zs), max(zs)))
    return bands


# ---- fast tests -----------------------------------------------------------------------------------
def test_tier2_constants_and_registry():
    assert TIER2_TEMPLATES == ("blur_title", "kinetic_sentence", "prompt", "ui_hero", "ui_zoom", "ui_clip",
                               "split", "mobile", "spotlight", "orbit", "network", "cards_dof",
                               "macro_ui", "orbs")
    assert TIER1_TEMPLATES == ("title", "words", "stat", "features", "flash", "typewriter_hero",
                               "logo", "grid_reveal")
    assert SUPPORTED_TEMPLATES == TIER1_TEMPLATES + TIER2_TEMPLATES + TIER3_TEMPLATES


def test_all_tier2_templates_lower_valid_scene(tmp_path):
    board = _tier2_board(tmp_path)
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages
    assert not any(m["code"] == "shot_unlowered" for m in res.messages)
    _assert_scene_valid(res, 960, 540, int(round(board["duration"] * board["fps"])))
    # every shot has elements in its own z band and the bands never overlap
    bands = _z_bands(board, res)
    for (a0, b0), (a1, b1) in zip(bands, bands[1:]):
        assert b0 < a1, (a0, b0, a1, b1)
    # photo ground for blur_title and orbs (assets copied, low z, white foreground)
    for sid in ("bt", "or"):
        photo = _by_id(res, f"{sid}-bgphoto")
        scrim = _by_id(res, f"{sid}-bgscrim")
        assert photo["canonical"]["texture"].startswith("assets/")
        assert (res.scene_dir / photo["canonical"]["texture"]).is_file()
        assert scrim["canonical"]["texture"].startswith("assets/")
        assert photo["z"]["keys"][0]["v"] < _by_id(res, f"{sid}-glow" if sid == "or" else f"{sid}-main")["z"]["keys"][0]["v"]
    assert _by_id(res, "bt-main")["canonical"]["color"] == "#ffffff"
    # iris transition cue is global and second shot elements are clipped
    iris_events = [e for e in res.events if "shot" not in e and e["kind"] == "swoosh" and e["gain_db"] == -6]
    assert iris_events and iris_events[0]["t"] == pytest.approx(2.5 - 0.3 + 0.1, abs=1e-4)
    ks_w = _by_id(res, "ks-l0-w0")
    assert ks_w["clip"]["kind"] == "circle"
    max_r = 0.75 * math.hypot(960, 540) / math.sqrt(2)
    assert max(k["v"] for k in ks_w["clip"]["radius"]["keys"]) == pytest.approx(max_r, rel=1e-3)


def test_tier2_scene2_primitives_present(tmp_path):
    board = _tier2_board(tmp_path)
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages

    # filter: blur_title (blur tween), kinetic_sentence (word blur), cards_dof, macro_ui, orbs
    bt = _by_id(res, "bt-main")
    assert "filter" in bt and "blur" in bt["filter"]
    assert bt["filter"]["blur"]["keys"][0]["v"] > 10.0
    assert bt["filter"]["blur"]["keys"][-1]["v"] == pytest.approx(0.0, abs=0.05)
    assert any("filter" in e for e in _els(res, "ks-"))
    assert any("filter" in e for e in _els(res, "cd-"))
    mu_ghost = _by_id(res, "mu-ghost")
    assert {"blur", "brightness"} <= set(mu_ghost["filter"])
    assert any("filter" in e for e in _els(res, "or-"))

    # backdrop_blur on prompt
    assert _by_id(res, "pr-pbox")["backdrop_blur"] == 20.0

    # blend screen on orbs sheen sprites
    assert any(e.get("blend") == "screen" for e in _els(res, "or-"))

    # SVG primitives + dash offset tracks
    st_conn = _by_id(res, "st-conn")
    assert st_conn["kind"] == "svg"
    st_path = st_conn["svg"]["paths"][0]
    assert st_path["dash"]["offset"] and len(st_path["dash"]["offset"]["keys"]) > 1
    assert st_path["dash"]["offset"]["keys"][0]["v"] > 0
    assert st_path["dash"]["offset"]["keys"][-1]["v"] == pytest.approx(0.0, abs=0.05)
    nw_lines = _by_id(res, "nw-lines")
    assert nw_lines["kind"] == "svg"
    assert all(p["dash"]["offset"] for p in nw_lines["svg"]["paths"])
    assert any(p["dash"]["offset"]["keys"][-1]["v"] == pytest.approx(0.0, abs=0.05)
               for p in nw_lines["svg"]["paths"])
    ob_ring = _by_id(res, "ob-ring")
    assert ob_ring["kind"] == "svg"
    assert ob_ring["svg"]["paths"][0]["dash"]["len"] > 0 and ob_ring["svg"]["paths"][0]["dash"]["gap"] > 0

    # Tier-1 / Tier-2 icons
    assert _has_icon_d(_by_id(res, "pr-picon"), "spark")
    assert _has_icon_d(_by_id(res, "pr-pgoi"), "check")
    assert _has_icon_d(_by_id(res, "cd-c0svg"), "bolt")
    assert _has_icon_d(_by_id(res, "ob-p0i"), "bolt")
    assert _has_icon_d(_by_id(res, "mu-mic"), "spark")
    assert any(e["kind"] == "svg" and e["id"].startswith("nw-") for e in res.scene["elements"])

    # CURSOR svg
    assert CURSOR_PATH in _all_paths(_by_id(res, "uz-cur"))
    assert CURSOR_PATH in _all_paths(_by_id(res, "ks-l0-acc"))
    assert CURSOR_PATH in _all_paths(_by_id(res, "mu-cursor"))

    # text_steps: blur_title sub, prompt input, macro_ui typed text
    bt_sub = _by_id(res, "bt-sub")
    assert len(bt_sub["canonical"]["text_steps"]) > 1
    assert bt_sub["canonical"]["text_steps"][-1]["text"] == "Ship faster today"
    pr_text = _by_id(res, "pr-ptext")
    assert len(pr_text["canonical"]["text_steps"]) > 1
    assert pr_text["canonical"]["text_steps"][-1]["text"] == "Plan my launch"
    mu_text = _by_id(res, "mu-mtext")
    assert len(mu_text["canonical"]["text_steps"]) > 1
    assert mu_text["canonical"]["text_steps"][-1]["text"] == "Plan my launch"

    # animated tracking on blur_title (0.10em -> -0.035em)
    tr = bt["canonical"]["tracking"]["keys"]
    assert len(tr) > 1
    assert tr[0]["v"] == pytest.approx(0.10, abs=1e-4)
    assert tr[-1]["v"] == pytest.approx(-0.035, abs=1e-4)

    # gradient text fill (kinetic_sentence .k-em-color)
    ks_em = [e for e in _els(res, "ks-") if e["kind"] == "text" and e["canonical"].get("style", {}).get("fill")]
    assert ks_em
    fill = ks_em[0]["canonical"]["style"]["fill"]
    assert fill["kind"] == "linear" and fill["angle"] == 92.0 and len(fill["stops"]) == 2

    # ui_clip frame sequence lowered as sprites with visible sub-ranges
    clip_frames = [e for e in _els(res, "uc-clip")]
    assert len(clip_frames) >= 1
    assert all(e["kind"] == "sprite" and e["canonical"]["texture"].startswith("assets/") for e in clip_frames)
    # spotlight clone + dim overlay use baked PNGs (no 9999px shadow spread)
    assert _by_id(res, "st-clone")["canonical"]["texture"].startswith("assets/")
    assert _by_id(res, "st-dim")["canonical"]["texture"].startswith("assets/")
    assert all(abs(s.get("spread", 0)) < 50 for e in res.scene["elements"] for s in (e.get("shadow") or []))


def test_qc_exclusion_tags_in_manifest(tmp_path):
    board = _tier2_board(tmp_path)
    res = lower(board, tmp_path / "scene")
    qc = json.loads((res.scene_dir / "launch_qc.json").read_text(encoding="utf-8"))
    assert qc == res.qc
    assert any(q.get("bleed") for q in qc), "kinetic_sentence huge lines must be tagged bleed"
    assert any(q.get("bleed") and q["shot"] == "cd" for q in qc), "cards_dof row bleeds the frame"
    assert any(q.get("exempt_unsafe") for q in qc)
    assert any(q.get("exempt_small") for q in qc)
    assert any(q.get("exempt_seen") for q in qc)
    # ui_hero urlpill: exempt from small/seen (runtime __qc)
    url = next(q for q in qc if q["id"] == "uh-url")
    assert url.get("exempt_small") and url.get("exempt_seen")
    # every qc entry joins a text element in scene.json
    text_ids = {e["id"] for e in res.scene["elements"] if e["kind"] == "text"}
    assert {q["id"] for q in qc} <= text_ids


def test_determinism_tier2(tmp_path):
    board = _tier2_board(tmp_path)
    a = lower(board, tmp_path / "a")
    b = lower(board, tmp_path / "b")
    for name in ("scene.json", "events.json", "launch_qc.json"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name


def test_tier1_icon_glyphs_and_photo_ground(tmp_path):
    a = _assets(tmp_path)
    board = {
        "size": [960, 540], "fps": 30, "duration": 4.0, "bpm": 120, "beat": 0.5,
        "product": {"name": "Acme", "url": "https://acme.test"},
        "theme": _theme(a),
        "shots": [
            {"id": "f1", "template": "features", "start": 0.0, "dur": 1.8, "in": "cut", "td": 0.0,
             "params": {"title": "Everything", "items": [
                 {"title": "Plan", "body": "Fast.", "icon": "bolt"},
                 {"title": "Track", "body": "AI.", "icon": "chart"},
                 {"title": "Ship", "body": "Secure.", "icon": "lock"}]}},
            {"id": "gr1", "template": "grid_reveal", "start": 1.8, "dur": 2.2, "in": "cut", "td": 0.0,
             "params": {"kicker": "Works with", "title": "Your stack",
                        "items": [{"name": "Slack", "icon": "link"}, {"name": "Notion", "icon": "check"},
                                  "Linear"]}},
        ],
    }
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages
    _assert_scene_valid(res, 960, 540, 120)
    assert _has_icon_d(_by_id(res, "f1-c0svg"), "bolt")
    assert _has_icon_d(_by_id(res, "f1-c1svg"), "chart")
    assert _has_icon_d(_by_id(res, "gr1-pi0"), "link")
    assert _has_icon_d(_by_id(res, "gr1-pi1"), "check")
    assert all(e["kind"] == "svg" for e in (_by_id(res, "f1-c0svg"), _by_id(res, "gr1-pi0")))


def test_iris_preserves_word_masks_and_clips_unmasked(tmp_path):
    board = {
        "size": [960, 540], "fps": 30, "duration": 4.0, "bpm": 120, "beat": 0.5,
        "product": {"name": "Acme", "url": "https://acme.test"},
        "theme": {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
                  "font_heading": "Inter", "font_body": "Inter", "heading_weight": 700,
                  "case": "none", "background": "solid", "grain": 0.0, "drift": 0.0, "radius": 16},
        "shots": [
            {"id": "t1", "template": "title", "start": 0.0, "dur": 2.0, "in": "cut", "td": 0.0,
             "params": {"text": "One two"}},
            {"id": "w1", "template": "words", "start": 2.0, "dur": 2.0, "in": "iris", "td": 0.3,
             "params": {"prefix": "We", "words": ["Plan.", "Ship."]}},
        ],
    }
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages
    # word masks keep their static inset clip (never clobbered by the iris circle)
    for eid in ("w1-slot0", "w1-slot1"):
        assert _by_id(res, eid)["clip"]["kind"] == "inset"
    # unmasked text gets the circle clip
    pre = _by_id(res, "w1-pre")
    assert pre["clip"]["kind"] == "circle"
    radii = [k["v"] for k in pre["clip"]["radius"]["keys"]]
    assert min(radii) == pytest.approx(0.0, abs=0.1)
    assert max(radii) == pytest.approx(0.75 * math.hypot(960, 540) / math.sqrt(2), rel=1e-3)


def test_tier3_and_unknown_still_fail_soft(tmp_path):
    board = {
        "size": [960, 540], "fps": 30, "duration": 3.0, "bpm": 120, "beat": 0.5,
        "product": {"name": "Acme", "url": "https://acme.test"},
        "theme": {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
                  "font_heading": "Inter", "font_body": "Inter", "heading_weight": 700,
                  "case": "none", "background": "solid", "grain": 0.0, "drift": 0.0, "radius": 16},
        "shots": [
            {"id": "un", "template": "future_ui_native", "start": 0.0, "dur": 1.0, "in": "cut", "td": 0.0,
             "params": {"text": "Native UI"}},
            {"id": "d3", "template": "future_device3d", "start": 1.0, "dur": 1.0, "in": "cut", "td": 0.0,
             "params": {"title": "Laptop"}},
            {"id": "ly", "template": "future_layers", "start": 2.0, "dur": 1.0, "in": "cut", "td": 0.0,
             "params": {"title": "Layers"}},
            {"id": "xx", "template": "not_a_template", "start": 2.0, "dur": 1.0, "in": "cut", "td": 0.0,
             "params": {}},
        ],
    }
    res = lower(board, tmp_path / "scene")
    unlowered = {(m["shot"], m["template"]) for m in res.messages if m["code"] == "shot_unlowered"}
    assert unlowered == {("un", "future_ui_native"), ("d3", "future_device3d"),
                         ("ly", "future_layers"), ("xx", "not_a_template")}
    # clean fallback title cards replaced each shot
    for sid in ("un", "d3", "ly", "xx"):
        assert any(e["id"] == f"{sid}-h1-w0" for e in res.scene["elements"]), sid


# ---- Chromium event parity -------------------------------------------------------------------------
@pytest.mark.browser
def test_tier2_event_parity_with_chromium(tmp_path):
    from keepframe.launch.compose import compose
    from keepframe.launch.render import probe

    board = _tier2_board(tmp_path)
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
    print(f"\ntier2 event parity: n={len(a)}, worst t={worst_t:.6f}s, gain={worst_g}, pan={worst_p}")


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
def test_tier2_real_aes_pixel_parity(tmp_path):
    """One settled mid-shot frame per Tier-2 template (+ mid-iris) through Chromium and real aes."""
    from keepframe.launch.compose import compose
    from keepframe.launch.render import render

    board = _tier2_board(tmp_path)
    fps = float(board["fps"])
    shots = board["shots"]
    samples: list[tuple[str, int]] = []
    for i, s in enumerate(shots):
        nxt = shots[i + 1] if i + 1 < len(shots) else None
        end = (nxt["start"] - (0.0 if (nxt.get("in") or "cut") == "cut" else nxt.get("td", 0.3))
               if nxt is not None else board["duration"])
        t = min(s["start"] + 0.82 * s["dur"], end - 0.08)
        samples.append((s["id"], int(round(t * fps))))
    ks = next(s for s in shots if s["id"] == "ks")
    samples.append(("iris", int(round(ks["start"] * fps))))     # mid-iris transition (start - td .. start + td)
    assert len({f for _, f in samples}) == len(samples)
    frames = [f for _, f in samples]

    html = compose(board, tmp_path / "page.html")
    out_b = tmp_path / "browser"
    out_a = tmp_path / "aes"
    render(html, board["size"], fps, board["duration"], out_b, engine="browser",
           workers=1, samples=1, frames=frames, gpu=False, webgl=False)
    r_a = render(None, board["size"], fps, board["duration"], out_a, engine="aes",
                 board=board, samples=1, frames=frames, aes_bin=REAL_AES_BIN)
    errors = [m for m in r_a["messages"] if m.get("severity") == "error"]
    assert not errors, errors

    W, H = board["size"]
    labels = {s["id"]: s["template"] for s in shots}
    rows = []
    for i, (label, f) in enumerate(samples):
        b = cv2.imread(str(out_b / "frames" / f"f_{f:05d}.png"), cv2.IMREAD_COLOR)
        a = cv2.imread(str(out_a / "frames" / f"f_{i:05d}.png"), cv2.IMREAD_COLOR)
        assert b is not None and a is not None and a.shape == b.shape == (H, W, 3)
        assert float(a.std()) > 1.0, f"{label} frame {f}: aes drew a blank frame"
        l1 = float(np.abs(a.astype(np.float32) - b.astype(np.float32)).mean())
        rows.append((label, labels.get(label, "transition"), f, l1))
    print("\ntier2 real aes vs Chromium pixel parity (samples=1, mean L1 0-255):")
    for label, tmpl, f, l1 in rows:
        print(f"  {label:4s} {tmpl:17s} frame {f:3d}  mean L1 {l1:6.3f}")
    mean_l1 = float(np.mean([l1 for _, _, _, l1 in rows]))
    worst_label, worst_tmpl, worst_frame, worst_l1 = max(rows, key=lambda r: r[3])
    print(f"  overall mean L1 {mean_l1:.3f}; worst {worst_label} ({worst_tmpl}) frame {worst_frame}: {worst_l1:.3f}")
    assert mean_l1 < 15.0, f"overall mean L1 {mean_l1:.3f}"
    assert worst_l1 < 40.0, f"worst frame {worst_label} ({worst_tmpl}) {worst_frame}: {worst_l1:.3f}"
