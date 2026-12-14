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


@pytest.mark.browser
def test_portrait_logo_flash_and_landscape_spotlight_qc_safe(tmp_path):
    from keepframe.launch import qc
    prod = _product(tmp_path)
    logo_path = tmp_path / "assets" / "logo.png"
    lg = np.zeros((160, 160, 4), np.uint8)
    cv2.circle(lg, (80, 80), 64, (241, 102, 99, 255), -1)
    cv2.imwrite(str(logo_path), lg)
    ui_uri = (tmp_path / "assets" / "hero.png").resolve().as_uri()
    logo_uri = logo_path.resolve().as_uri()

    # 1. Portrait 1080x1920: long brand name + mark logo lockup + flash must stay inside safe area
    board_9x16 = {
        "size": [540, 960], "fps": 30, "duration": 6.0, "bpm": 120, "beat": 0.5,
        "product": {"name": "VectorForge", "url": "https://vectorforge.dev"},
        "theme": {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
                  "font_heading": "Inter", "font_body": "Inter", "background": "solid", "grain": 0},
        "shots": [
            {"id": "s1", "template": "flash", "start": 0.0, "dur": 2.5, "in": "cut", "td": 0.0,
             "params": {"label": "NEW", "items": ["Hybrid Retrieval", "Live Sharding", "Edge Latency"]}},
            {"id": "s2", "template": "logo", "start": 2.5, "dur": 3.5, "in": "fade", "td": 0.3,
             "params": {"name": "VectorForge", "logo": logo_uri, "wordmark": False,
                        "tagline": "Run 10x faster hybrid vector search", "cta": "vectorforge.dev"}},
        ],
    }
    html_p = compose(board_9x16, tmp_path / "portrait.html")
    issues_p = [d for d in qc.layout(html_p, board_9x16["size"], 30, 6.0) if d["code"] in ("unsafe", "overlap")]
    assert not issues_p, f"portrait layout defects: {issues_p}"

    # 2. Landscape 1920x1080 (half-res 960x540): spotlight left/right callout must stay inside safe area
    board_spot = {
        "size": [960, 540], "fps": 30, "duration": 6.0, "bpm": 120, "beat": 0.5,
        "product": {"name": "VectorForge", "url": "https://vectorforge.dev"},
        "theme": {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
                  "font_heading": "Inter", "font_body": "Inter", "background": "solid", "grain": 0},
        "shots": [
            {"id": "s1", "template": "spotlight", "start": 0.0, "dur": 3.0, "in": "cut", "td": 0.0,
             "params": {"shot": {"path": ui_uri, "w": 1280, "h": 800}, "focus": [0.1, 0.2, 0.3, 0.25],
                        "label": "Live Sharding", "body": "Rebalance multi-million embedding clusters seamlessly"}},
            {"id": "s2", "template": "spotlight", "start": 3.0, "dur": 3.0, "in": "cut", "td": 0.0,
             "params": {"shot": {"path": ui_uri, "w": 1280, "h": 800}, "focus": [0.65, 0.2, 0.3, 0.25],
                        "label": "실시간 알림", "body": "슬랙과 텔레그램 연동 즉시 경보"}},
        ],
    }
    html_s = compose(board_spot, tmp_path / "spot.html")
    issues_s = [d for d in qc.layout(html_s, board_spot["size"], 30, 6.0) if d["code"] in ("unsafe", "overlap")]
    assert not issues_s, f"spotlight layout defects: {issues_s}"
