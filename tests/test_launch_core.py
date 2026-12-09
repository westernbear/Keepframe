import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe.launch import story, style
from keepframe.launch.compose import compose


def _product(tmp: Path) -> dict:
    (tmp / "assets").mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(0)
    ui = np.full((800, 1280, 3), 30, np.uint8)
    for k in range(12):   # panels with text-like rows: edges for focus/crops
        x, y = int(rng.integers(40, 900)), int(rng.integers(40, 600))
        cv2.rectangle(ui, (x, y), (x + 300, y + 140), (60, 60, 70), -1)
        for r in range(5):
            cv2.line(ui, (x + 20, y + 25 + r * 22), (x + 260, y + 25 + r * 22), (200, 200, 210), 2)
    cv2.imwrite(str(tmp / "assets" / "hero.png"), ui)
    return {"name": "Acme", "url": "https://acme.test", "headline": "Ship projects 10x faster with Acme",
            "subheadline": "The planning tool for focused teams.", "description": "Acme helps teams plan.",
            "cta": "Start free", "features": [{"title": "Plan sprints", "body": "Fast planning."},
                                             {"title": "Track issues", "body": "AI triage."},
                                             {"title": "Ship releases", "body": "Secure deploys."}],
            "colors": {"primary": "#4f46e5", "accent": None, "background": "#ffffff", "text": "#111111"},
            "palette": ["#4f46e5"], "fonts": {"heading": "Inter", "body": "Inter"}, "logo": None,
            "screenshots": [{"path": "assets/hero.png", "kind": "hero", "w": 1280, "h": 800},
                            {"path": "assets/hero.png", "kind": "section", "w": 1280, "h": 800}],
            "source": {}, "messages": []}


def _video(path: Path, fps=30, cuts=(30, 75), n=105):
    wr = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (320, 180))
    cols = [(40, 40, 200), (200, 80, 30), (30, 160, 60)]
    for f in range(n):
        k = sum(f >= c for c in cuts)
        im = np.full((180, 320, 3), cols[k], np.uint8)
        cv2.circle(im, (40 + (f * 3) % 240, 90), 20, (255, 255, 255), -1)
        wr.write(im)
    wr.release()


def test_style_finds_cuts(tmp_path):
    v = tmp_path / "ref.mp4"
    _video(v)
    m = style.measure(v)
    assert len(m["cuts"]) == 2
    assert abs(m["cuts"][0] - 1.0) < 0.07 and abs(m["cuts"][1] - 2.5) < 0.07
    assert m["n_shots"] == 3 and 0 < m["motion_frac"] <= 1
    assert style.distance(m, m)["mean"] == 0


def test_board_on_beat_grid(tmp_path):
    p = _product(tmp_path)
    b = story.board(p, {"median_shot": 2.0, "cuts_per_s": 0.5, "dark": True, "tempo": {"bpm": 120, "conf": 0.5}},
                    root=tmp_path)
    beat = 0.5
    assert b["bpm"] == 120 and b["shots"][0]["template"] == "title" and b["shots"][-1]["template"] == "logo"
    for s in b["shots"]:
        assert abs(s["start"] / beat - round(s["start"] / beat)) < 1e-6
    assert any(s["template"] == "stat" for s in b["shots"])   # "10x faster" in the headline
    z = next(s for s in b["shots"] if s["template"] == "ui_zoom")
    assert len(z["params"]["focus"]) == 4 and all(0 <= v <= 1 for v in z["params"]["focus"])
    assert b["theme"]["bg"] != "#ffffff"   # the dark reference wins over the light site


def test_compose_closes_script(tmp_path):
    p = _product(tmp_path)
    p["headline"] = "</script><script>alert(1)</script> hello"
    b = story.board(p, None, root=tmp_path)
    html = compose(b, tmp_path / "page.html").read_text(encoding="utf-8")
    assert "{{" not in html and "</script><script>alert" not in html


@pytest.mark.browser
def test_render_frames_and_events(tmp_path):
    from keepframe.launch.render import render
    p = _product(tmp_path)
    b = story.board(p, None, size=(480, 270), root=tmp_path)
    html = compose(b, tmp_path / "page.html")
    fps = b["fps"]
    pick = [int(s["start"] * fps) + 20 for s in b["shots"]]
    r = render(html, b["size"], fps, b["duration"], tmp_path / "r", samples=4, workers=2, frames=pick)
    assert not r["messages"], r["messages"]
    kinds = {e["kind"] for e in r["events"]}
    assert {"whoosh", "impact", "click"} <= kinds
    for f in pick:
        im = cv2.imread(str(Path(r["frames_dir"]) / f"f_{f:05d}.png"))
        assert im.shape == (270, 480, 3) and im.std() > 3   # something is on screen in every shot
    assert json.loads((tmp_path / "r" / "render.json").read_text())["stats"]["frames"] == len(pick)


def test_copy_apply_keeps_types_and_limits(tmp_path):
    from keepframe.launch import copy
    b = story.board(_product(tmp_path), None, root=tmp_path)
    pid = next(s["id"] for s in b["shots"] if s["template"] == "prompt")
    tid = b["shots"][0]["id"]
    copy.apply(b, {"shots": {pid: {"results": "Only one string", "text": "x" * 300},
                             tid: {"text": "Plan less. Ship more.", "highlight": "nowhere"}}})
    p = next(s for s in b["shots"] if s["id"] == pid)["params"]
    assert p["results"] == ["Only one string"] and len(p["text"]) <= copy.SLOTS["prompt"]["text"]
    t = b["shots"][0]["params"]
    assert t["text"] == "Plan less. Ship more." and "highlight" not in t
    assert copy.phrase("A shared brain for your team and agents everywhere", 6) == "A shared brain for your team"


def test_music_bed_length_and_beat_trim():
    from keepframe.launch import audio
    from keepframe.launch.pipeline import _music_bed
    b = {"bpm": 120.0, "duration": 9.0}
    bed = _music_bed(audio, b, [{"t": 7.0, "kind": "impact"}])
    assert bed.shape == (int(round(10.0 * audio.SR)), 2)
    assert abs(bed).max() > 0.01


def test_copy_drops_invented_demo_items(tmp_path):
    from keepframe.launch import copy
    prod = _product(tmp_path)
    b = story.board(prod, None, root=tmp_path)
    pid = next(s["id"] for s in b["shots"] if s["template"] == "prompt")
    msgs = copy.apply(b, {"shots": {pid: {"results": ["Track issues", "Three customers asked for dark mode"],
                                         "answer": "42 tickets closed today"}}}, prod)
    p = next(s for s in b["shots"] if s["id"] == pid)["params"]
    assert p["results"] == ["Track issues"] and p.get("answer") != "42 tickets closed today"
    assert any(m["code"] == "copy_ungrounded" for m in msgs)
