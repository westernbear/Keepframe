"""Phase 3 / PR-K3: all three Tier-3 launch templates (``ui_native``, ``device3d``, ``layers``).

Fast tests lower a synthetic board with a realistic Notion-style ``ui.json``, a screenshot
for ``device3d`` and a screenshot + three crops for ``layers``; the browser-marked test proves
exact event parity against Chromium (compose + probe vs lower).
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

from keepframe.launch.lower import (CURSOR_PATH, SUPPORTED_TEMPLATES, TIER1_TEMPLATES,
                                    TIER2_TEMPLATES, TIER3_TEMPLATES, lower)
from keepframe.launch.lower_tier3 import _chip_metrics, _pick_chip


# ---- synthetic assets / boards --------------------------------------------------------------------
def _png(path: Path, w: int, h: int, colour, extra=None) -> Path:
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = colour
    if extra is not None:
        extra(img)
    cv2.imwrite(str(path), img)
    return path


def _assets(tmp: Path) -> dict:
    def shot_extra(img):
        cv2.rectangle(img, (60, 50), (520, 330), (200, 120, 60), -1)
        cv2.circle(img, (700, 200), 90, (80, 200, 120), -1)
        cv2.rectangle(img, (600, 360), (880, 470), (120, 60, 200), -1)

    shot = _png(tmp / "shot.png", 960, 540, (40, 60, 90), shot_extra)
    crop_img = _png(tmp / "node_crop.png", 64, 64, (90, 60, 40),
                    lambda im: cv2.circle(im, (32, 32), 20, (240, 200, 80), -1))
    return {"shot": shot.resolve().as_uri(), "crop": crop_img.resolve().as_uri()}


def _theme() -> dict:
    return {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
            "font_heading": "Inter", "font_body": "Inter", "heading_weight": 700,
            "case": "none", "background": "solid", "grain": 0.0, "vignette": 0.0,
            "drift": 0.8, "blob_opacity": 0.28, "radius": 16}


def _ui_spec(assets: dict) -> dict:
    """A compact Notion-style UI spec: panels, input, rows, texts, icon and an image crop."""
    nodes = [
        {"id": "p_side", "type": "panel", "box": [40, 60, 220, 600], "fill": "#1f1f24",
         "border": "#ffffff14", "radius": 12, "parent": None, "role": "sidebar"},
        {"id": "t_brand", "type": "text", "box": [64, 86, 170, 26], "text": "Keepframe", "size": 16,
         "weight": 600, "color": "#f5f5f7", "align": "left", "parent": "p_side", "role": "title"},
        {"id": "p_main", "type": "panel", "box": [300, 60, 820, 600], "fill": "#232327",
         "border": "#ffffff1a", "radius": 12, "shadow": True, "parent": None, "role": "window"},
        {"id": "t_head", "type": "text", "box": [340, 86, 360, 28], "text": "Clipboard History",
         "size": 16, "weight": 600, "color": "#f5f5f7", "align": "left", "parent": "p_main",
         "role": "title"},
        {"id": "inp", "type": "input", "box": [340, 130, 520, 46], "text": "",
         "placeholder": "Type to filter entries...", "fill": "#2c2c30", "radius": 8,
         "parent": "p_main"},
        {"id": "img_icon", "type": "image", "box": [900, 130, 44, 44], "crop": assets["crop"],
         "radius": 10, "parent": "p_main"},
        {"id": "p_list", "type": "panel", "box": [340, 250, 740, 360], "fill": "#2a2a2f",
         "border": "#ffffff10", "radius": 10, "parent": "p_main", "role": "list"},
        # rows
        {"id": "ico1", "type": "icon", "box": [352, 282, 40, 40], "icon": "spark", "color": "#ffffff",
         "fill": "#ff6363", "radius": 10, "parent": "p_list"},
        {"id": "t1_t", "type": "text", "box": [440, 272, 380, 24], "text": "Sprint planning notes",
         "size": 15, "weight": 600, "color": "#f5f5f7", "align": "left", "parent": "p_list",
         "role": "title"},
        {"id": "t1_b", "type": "text", "box": [440, 300, 520, 20], "text": "Weekly goals and blockers",
         "size": 13, "weight": 400, "color": "#a1a1aa", "align": "left", "parent": "p_list",
         "role": "body"},
        {"id": "ico2", "type": "icon", "box": [352, 364, 40, 40], "icon": "chart", "color": "#ffffff",
         "fill": "#6366f1", "radius": 10, "parent": "p_list"},
        {"id": "t2_t", "type": "text", "box": [440, 354, 380, 24], "text": "Launch checklist",
         "size": 15, "weight": 600, "color": "#f5f5f7", "align": "left", "parent": "p_list",
         "role": "title"},
        {"id": "t2_b", "type": "text", "box": [440, 382, 520, 20], "text": "Owner and due dates for release",
         "size": 13, "weight": 400, "color": "#a1a1aa", "align": "left", "parent": "p_list",
         "role": "body"},
        {"id": "ico3", "type": "icon", "box": [352, 446, 40, 40], "icon": "check", "color": "#ffffff",
         "fill": "#22c55e", "radius": 10, "parent": "p_list"},
        {"id": "t3_t", "type": "text", "box": [440, 436, 380, 24], "text": "Design review feedback",
         "size": 15, "weight": 600, "color": "#f5f5f7", "align": "left", "parent": "p_list",
         "role": "title"},
        {"id": "t3_b", "type": "text", "box": [440, 464, 520, 20], "text": "Resolved comments from Figma",
         "size": 13, "weight": 400, "color": "#a1a1aa", "align": "left", "parent": "p_list",
         "role": "body"},
    ]
    return {
        "schema": "keepframe.ui/1",
        "src": {"w": 1184, "h": 721, "source": "dom"},
        "bg": "#1b1b1f",
        "font": {"family": "Inter", "scale": 1.0},
        "nodes": nodes,
        "groups": [
            {"id": "row1", "type": "row", "members": ["ico1", "t1_t", "t1_b"],
             "box": [340, 268, 720, 72]},
            {"id": "row2", "type": "row", "members": ["ico2", "t2_t", "t2_b"],
             "box": [340, 350, 720, 72]},
            {"id": "row3", "type": "row", "members": ["ico3", "t3_t", "t3_b"],
             "box": [340, 432, 720, 72]},
        ],
        "focus": "row1",
        "fidelity": {"l1": 0.02, "regions_bad": 0},
    }


def _tier3_board(tmp: Path) -> dict:
    a = _assets(tmp)
    shot = {"path": a["shot"], "w": 960, "h": 540}
    shots = [
        {"id": "un", "template": "ui_native", "start": 0.0, "dur": 4.0, "in": "cut", "td": 0.0,
         "params": {"ui": _ui_spec(a), "type": "Ship now", "label": "Copy",
                    "results": ["Copy summary"]}},
        {"id": "d3", "template": "device3d", "start": 4.0, "dur": 3.2, "in": "fade", "td": 0.3,
         "params": {"title": "Ship faster", "highlight": "faster", "shot": shot}},
        {"id": "ly", "template": "layers", "start": 7.2, "dur": 3.0, "in": "cut", "td": 0.0,
         "params": {"shot": shot,
                    "crops": [[0.10, 0.10, 0.30, 0.28], [0.52, 0.16, 0.34, 0.34],
                              [0.20, 0.55, 0.40, 0.26]]}},
    ]
    return {"size": [960, 540], "fps": 30, "duration": 10.2, "bpm": 120, "beat": 0.5,
            "product": {"name": "Acme", "url": "https://acme.test"},
            "theme": _theme(), "shots": shots}


# ---- helpers --------------------------------------------------------------------------------------
def _by_id(res, eid: str) -> dict:
    return next(e for e in res.scene["elements"] if e["id"] == eid)


def _has_id(res, eid: str) -> bool:
    return any(e["id"] == eid for e in res.scene["elements"])


def _els(res, prefix: str) -> list[dict]:
    return [e for e in res.scene["elements"] if e["id"].startswith(prefix)]


def _shot_events(res, sid: str) -> list[dict]:
    return [e for e in res.events if e.get("shot") == sid]


def _all_paths(e: dict) -> list[str]:
    return [p["d"] for p in (e.get("svg") or {}).get("paths", [])]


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
        tex = canon.get("texture")
        if tex:
            assert tex.startswith("assets/"), (e["id"], tex)
            assert "\\" not in tex and "file:" not in tex and ":" not in tex, (e["id"], tex)
            assert (res.scene_dir / tex).is_file(), (e["id"], tex)
        clip = e.get("clip")
        if clip and clip.get("kind") == "inset":
            rect = clip["rect"]
            assert len(rect) == 4 and all(math.isfinite(v) for v in rect) and rect[2] > 0 and rect[3] > 0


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
def test_tier3_constants_and_registry():
    assert TIER3_TEMPLATES == ("ui_native", "device3d", "layers")
    assert TIER1_TEMPLATES == ("title", "words", "stat", "features", "flash", "typewriter_hero",
                               "logo", "grid_reveal")
    assert len(TIER2_TEMPLATES) == 14
    assert SUPPORTED_TEMPLATES == TIER1_TEMPLATES + TIER2_TEMPLATES + TIER3_TEMPLATES
    assert len(SUPPORTED_TEMPLATES) == 25


def test_all_tier3_templates_lower_valid_scene(tmp_path):
    board = _tier3_board(tmp_path)
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages
    assert not any(m["code"] == "shot_unlowered" for m in res.messages)
    _assert_scene_valid(res, 960, 540, int(round(board["duration"] * board["fps"])))
    bands = _z_bands(board, res)
    for (a0, b0), (a1, b1) in zip(bands, bands[1:]):
        assert b0 < a1, (a0, b0, a1, b1)


def test_ui_native_elements_steps_and_events(tmp_path):
    board = _tier3_board(tmp_path)
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages
    # panels, nodes, clipped sidebar slice, copied crop asset
    for eid in ("un-p_main", "un-p_side", "un-t_head", "un-inp", "un-p_list",
                "un-ico1", "un-ico2", "un-ico3", "un-t1_t", "un-t2_b", "un-img_icon"):
        assert _has_id(res, eid), eid
    img = _by_id(res, "un-img_icon")
    assert img["canonical"]["texture"].startswith("assets/")
    assert (res.scene_dir / img["canonical"]["texture"]).is_file()
    # icon glyphs
    assert _by_id(res, "un-ico1-i")["kind"] == "svg"
    assert _by_id(res, "un-ico2-i")["kind"] == "svg"
    # typing text steps & placeholder blanking
    txt = _by_id(res, "un-inp-txt")
    steps = txt["canonical"]["text_steps"]
    assert len(steps) > 1 and steps[0]["text"] == "" and steps[-1]["text"] == "Ship now"
    ph = _by_id(res, "un-inp-ph")
    psteps = ph["canonical"]["text_steps"]
    assert psteps and psteps[-1]["text"] == ""
    assert any(s["text"] == "Type to filter entries..." for s in psteps)
    # relabel of the focus row primary text (results don't match any row)
    title = _by_id(res, "un-t1_t")
    tsteps = title["canonical"].get("text_steps") or []
    assert len(tsteps) > 1
    assert tsteps[0]["text"] == "Sprint planning notes"
    assert tsteps[-1]["text"] == "Copy summary"
    # cursor svg + shadow, ripple svg, highlight, chip pop
    cur = _by_id(res, "un-uin-cursor")
    assert cur["kind"] == "svg" and CURSOR_PATH in _all_paths(cur)
    assert cur.get("shadow") and cur["shadow"][0]["dy"] == 4.0
    assert _by_id(res, "un-uin-ripple")["kind"] == "svg"
    hl_op = [k["v"] for k in _by_id(res, "un-uin-hl")["tracks"]["opacity"]["keys"]]
    assert max(hl_op) >= 0.8
    chip = _by_id(res, "un-uin-chip")
    assert chip["canonical"]["texture"].startswith("assets/")
    assert max(k["v"] for k in chip["tracks"]["opacity"]["keys"]) >= 0.75
    chip_text = _by_id(res, "un-uin-chipt")
    assert chip_text["canonical"]["text"] == "Copy"
    # caret blinks / has an x track
    caret = _by_id(res, "un-inp-caret")
    assert len(caret["tracks"]["x"]["keys"]) > 1
    # exact ui_native event flow (typing click + 3 type cues + results tick + row click + pop)
    ev = _shot_events(res, "un")
    assert [e["kind"] for e in ev] == ["swoosh", "tick", "tick", "tick", "click",
                                       "type", "type", "type", "tick", "click", "pop"]
    assert ev[0]["gain_db"] == -6 and ev[0]["t"] == pytest.approx(0.05, abs=1e-4)
    assert [e["gain_db"] for e in ev[1:4]] == [-13, -13, -13]
    clicks = [e for e in ev if e["kind"] == "click"]
    assert [e["gain_db"] for e in clicks] == [-3, -3] and all(e["pan"] == 0.2 for e in clicks)
    types = [e for e in ev if e["kind"] == "type"]
    assert all(e["gain_db"] == -12 and e["pan"] == 0.1 for e in types)
    assert ev[-1]["gain_db"] == -7 and ev[-1]["pan"] == 0.3


def test_ui_native_results_filter_branch(tmp_path):
    board = _tier3_board(tmp_path)
    board["shots"] = [board["shots"][0]]
    board["duration"] = 4.0
    board["shots"][0]["params"]["results"] = ["Sprint planning notes"]
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages
    # matched row keeps its original copy (no relabel text_steps)
    title = _by_id(res, "un-t1_t")
    assert not (title["canonical"].get("text_steps") or [])
    # unmatched rows are hidden at resStart (opacity track reaches 0)
    hidden = _by_id(res, "un-ico2")
    op_keys = hidden["tracks"]["opacity"]["keys"]
    assert min(k["v"] for k in op_keys) == pytest.approx(0.0, abs=1e-6)
    assert max(k["v"] for k in op_keys) == pytest.approx(1.0, abs=1e-3)
    ev = _shot_events(res, "un")
    assert [e["kind"] for e in ev][-3:] == ["tick", "click", "pop"]


def test_ui_native_static_and_empty(tmp_path):
    board = _tier3_board(tmp_path)
    board["shots"] = [board["shots"][0]]
    board["duration"] = 4.0
    board["shots"][0]["params"]["static"] = True
    res = lower(board, tmp_path / "static")
    assert not res.messages, res.messages
    assert _shot_events(res, "un") == []
    assert _by_id(res, "un-inp-txt")["canonical"]["text"] == "Ship now"
    assert _by_id(res, "un-inp-caret")["tracks"].get("opacity") is None
    assert not _has_id(res, "un-uin-cursor")
    assert not _has_id(res, "un-uin-hl")

    board2 = _tier3_board(tmp_path)
    board2["shots"] = [{"id": "e1", "template": "ui_native", "start": 0.0, "dur": 1.0,
                        "in": "cut", "td": 0.0, "params": {"ui": {"nodes": []}}}]
    board2["duration"] = 1.0
    res2 = lower(board2, tmp_path / "empty")
    assert any(m["code"] == "ui_empty" for m in res2.messages)
    assert not any(m["code"] == "shot_unlowered" for m in res2.messages)
    assert res2.scene["schema"] == "keepframe.scene/2"


def test_chip_placement_solver_edge_cases():
    U = 0.5
    W, H = 960.0, 540.0
    # long label shrinks toward the 22.6*U floor
    cfs, est_w, est_h = _chip_metrics("A very long feature callout label", W, U)
    assert cfs >= 22.6 * U
    assert est_w <= W * 0.5 + 68 * U + 1.0
    # wide gap between row texts picks the inside-gap candidate (50% 50%)
    identity = lambda x, y, w, h: {"x": x, "y": y, "w": w, "h": h}
    text_rects = [{"x": 350.0, "y": 250.0, "w": 60.0, "h": 24.0},
                  {"x": 620.0, "y": 250.0, "w": 80.0, "h": 24.0},
                  {"x": 350.0, "y": 290.0, "w": 340.0, "h": 22.0}]
    pick, left, top = _pick_chip(310.0, 240.0, 360.0, 40.0, 100.0, 20.0, text_rects,
                                 identity, W, H, U)
    assert pick["o"] == (0.5, 0.5)
    # crowded safe area: text rects fill the whole frame -> still yields a clamped safe placement
    crowded = [{"x": 20.0 * i, "y": 20.0 * j, "w": 18.0, "h": 18.0}
               for i in range(48) for j in range(27)]
    pick2, left2, top2 = _pick_chip(430.0, 250.0, 120.0, 40.0, 110.0, 24.0, crowded,
                                    identity, W, H, U)
    assert pick2 in [pick2] and left2 >= W * 0.04 - 1e-6 and top2 >= H * 0.04 - 1e-6
    assert left2 <= W * 0.96 - 110.0 + 1e-6 and top2 <= H * 0.96 - 24.0 + 1e-6
    assert all(math.isfinite(v) for v in (left2, top2))


def test_device3d_tilted_sprites_sweep_and_events(tmp_path):
    board = _tier3_board(tmp_path)
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages
    lid = _by_id(res, "d3-lid")
    screen = _by_id(res, "d3-screen")
    base = _by_id(res, "d3-base")
    sweep = _by_id(res, "d3-sweep")
    for e, name in ((lid, "lid"), (screen, "screen"), (base, "base"), (sweep, "sweep")):
        assert e["kind"] == "sprite"
        assert e["canonical"]["texture"].startswith("assets/")
        assert (res.scene_dir / e["canonical"]["texture"]).is_file(), name
    # shared entrance tilt / scale / y / opacity on lid, screen and base
    assert lid["canonical"]["width"] > screen["canonical"]["width"] > 0
    for e in (lid, screen, base):
        assert {"rx", "ry"}.issubset(e["tracks"]), e["id"]
        assert len(e["tracks"]["rx"]["keys"]) > 1 and len(e["tracks"]["ry"]["keys"]) > 1
    assert lid["tracks"]["ry"]["keys"][0]["v"] == pytest.approx(-35.0, abs=1e-3)
    assert lid["tracks"]["ry"]["keys"][-1]["v"] == pytest.approx(-13.0, abs=1e-2)
    # tail easing reaches the final rx (9 deg) minus the intrinsic lid -8 deg
    assert lid["tracks"]["rx"]["keys"][-1]["v"] == pytest.approx(1.0, abs=1e-2)
    # sweep: screen blend, skew, panning x and stage-clip inset
    assert sweep.get("blend") == "screen"
    assert sweep["tracks"]["skx"]["keys"][0]["v"] == pytest.approx(-12.0, abs=1e-6)
    xs = [k["v"] for k in sweep["tracks"]["x"]["keys"]]
    assert len(xs) > 1 and max(xs) - min(xs) > 200.0
    assert sweep.get("clip") and sweep["clip"]["kind"] == "inset"
    assert _has_id(res, "d3-glow") and _has_id(res, "d3-shadow")
    assert _by_id(res, "d3-glow")["canonical"]["texture"].startswith("assets/")
    assert _by_id(res, "d3-shadow")["canonical"]["texture"].startswith("assets/")
    # title words exist with reveal
    assert any(e["id"].startswith("d3-title-w") for e in _els(res, "d3-title-"))
    ev = _shot_events(res, "d3")
    assert [(e["kind"], e["gain_db"], e["pan"]) for e in ev] == [
        ("whoosh", -4, -0.2), ("shimmer", -12, 0.1)]


def test_layers_tilted_board_projected_crops_and_events(tmp_path):
    board = _tier3_board(tmp_path)
    res = lower(board, tmp_path / "scene")
    assert not res.messages, res.messages
    board_el = _by_id(res, "ly-board")
    assert board_el["canonical"]["texture"].startswith("assets/")
    assert (res.scene_dir / board_el["canonical"]["texture"]).is_file()
    rx_vals = [k["v"] for k in board_el["tracks"]["rx"]["keys"]]
    rot_vals = [k["v"] for k in board_el["tracks"]["rot"]["keys"]]
    assert max(rx_vals) == pytest.approx(55.0, abs=0.05)
    assert min(rot_vals) == pytest.approx(-35.0, abs=0.05)
    # tilt settles back toward flat at the end (0.95s tween reaches near 0 by the 3.0s cut)
    assert abs(board_el["tracks"]["rx"]["keys"][-1]["v"]) < 2.0
    assert abs(board_el["tracks"]["rot"]["keys"][-1]["v"]) < 2.0
    assert abs(board_el["tracks"]["sx"]["keys"][-1]["v"] - 1.0) < 0.02
    assert len(board_el.get("shadow") or []) == 2

    crops = [_by_id(res, f"ly-crop{i}") for i in range(3)]
    for i, c in enumerate(crops):
        assert c["kind"] == "sprite"
        assert c["canonical"]["texture"].startswith("assets/")
        assert (res.scene_dir / c["canonical"]["texture"]).is_file(), i
        for prop in ("x", "y", "sx", "sy", "rx", "rot", "opacity"):
            assert prop in c["tracks"], (i, prop)
            assert len(c["tracks"][prop]["keys"]) > 1, (i, prop)
        # z-lift projection shifts position & scale over time
        ys = [k["v"] for k in c["tracks"]["y"]["keys"]]
        assert max(ys) - min(ys) > 1.0
        sxs = [k["v"] for k in c["tracks"]["sx"]["keys"]]
        assert max(sxs) / max(1e-6, min(sxs)) > 1.02
        ops = [k["v"] for k in c["tracks"]["opacity"]["keys"]]
        assert max(ops) >= 0.95 and min(ops) <= 0.05
        assert c.get("shadow")
    ev = _shot_events(res, "ly")
    assert [(e["kind"], e["gain_db"]) for e in ev] == [
        ("whoosh", -5), ("pop", -9), ("pop", -9), ("pop", -9)]
    assert ev[0]["pan"] == pytest.approx(-0.15)
    assert [e["pan"] for e in ev[1:]] == pytest.approx([-0.35, 0.0, 0.35], abs=1e-6)


def test_tier3_determinism(tmp_path):
    board = _tier3_board(tmp_path)
    a = lower(board, tmp_path / "a")
    b = lower(board, tmp_path / "b")
    for name in ("scene.json", "events.json", "launch_qc.json"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name


def test_qc_manifest_tier3(tmp_path):
    board = _tier3_board(tmp_path)
    res = lower(board, tmp_path / "scene")
    qc = json.loads((res.scene_dir / "launch_qc.json").read_text(encoding="utf-8"))
    assert qc == res.qc
    text_ids = {e["id"] for e in res.scene["elements"] if e["kind"] == "text"}
    assert {q["id"] for q in qc} <= text_ids
    assert any(q["id"] == "un-inp-txt" for q in qc)
    assert any(q["id"] == "un-uin-chipt" and q["size_px"] >= 12.0 for q in qc)


# ---- Chromium event parity -------------------------------------------------------------------------
@pytest.mark.browser
def test_tier3_event_parity_with_chromium(tmp_path):
    from keepframe.launch.compose import compose
    from keepframe.launch.render import probe

    board = _tier3_board(tmp_path)
    html = compose(board, tmp_path / "page.html")
    chrome = probe(html, board["size"], gpu=False)
    ours = lower(board, tmp_path / "scene")
    a, c = ours.events, chrome["events"]
    assert len(a) == len(c), f"{len(a)} lowered vs {len(c)} chromium events:\n{json.dumps(a, indent=1)}\n---\n{json.dumps(c, indent=1)}"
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
    print(f"\ntier3 event parity: n={len(a)}, worst t={worst_t:.6f}s, gain={worst_g}, pan={worst_p}")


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
def test_tier3_real_aes_pixel_parity(tmp_path):
    """One settled mid-shot frame per Tier-3 template through Chromium and real aes."""
    from keepframe.launch.compose import compose
    from keepframe.launch.render import render

    board = _tier3_board(tmp_path)
    fps = float(board["fps"])
    shots = board["shots"]
    samples: list[tuple[str, int]] = []
    for i, s in enumerate(shots):
        nxt = shots[i + 1] if i + 1 < len(shots) else None
        end = (nxt["start"] - (0.0 if (nxt.get("in") or "cut") == "cut" else nxt.get("td", 0.3))
               if nxt is not None else board["duration"])
        t = min(s["start"] + 0.82 * s["dur"], end - 0.08)
        samples.append((s["id"], int(round(t * fps))))
    assert len({f for _, f in samples}) == len(samples)
    frames = [f for _, f in samples]

    html = compose(board, tmp_path / "page.html")
    out_b = tmp_path / "browser"
    out_a = tmp_path / "aes"
    # aes is a 2D compositor: device3d is lowered from master's 2D fallback template, so compare
    # against Chromium with WebGL off (WebGL on would draw the Three.js enhancement instead).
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
    print("\ntier3 real aes vs Chromium pixel parity (samples=1, mean L1 0-255):")
    for label, tmpl, f, l1 in rows:
        print(f"  {label:4s} {tmpl:17s} frame {f:3d}  mean L1 {l1:6.3f}")
    mean_l1 = float(np.mean([l1 for _, _, _, l1 in rows]))
    worst_label, worst_tmpl, worst_frame, worst_l1 = max(rows, key=lambda r: r[3])
    print(f"  overall mean L1 {mean_l1:.3f}; worst {worst_label} ({worst_tmpl}) frame {worst_frame}: {worst_l1:.3f}")
    assert mean_l1 < 15.0, f"overall mean L1 {mean_l1:.3f}"
    assert worst_l1 < 40.0, f"worst frame {worst_label} ({worst_tmpl}) {worst_frame}: {worst_l1:.3f}"
