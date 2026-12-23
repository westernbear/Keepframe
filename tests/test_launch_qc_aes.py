"""QC on the `aes` engine path: `layout_aes` from `aes inspect`, `preview(engine="aes")`,
`pipeline.run(engine="aes")` wiring, and one real-binary smoke test.

Fast tests stand a FakeAes in for the binary at `keepframe.render.aes._run` / `find_aes_bin`.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import inspect as pyinspect
from pathlib import Path

import cv2
import numpy as np
import pytest

import keepframe.render.aes as A
from keepframe.launch import qc
from keepframe.launch.lower import lower
from keepframe.render.renderer import RenderError

W, H = 960, 540
FPS = 30
WORD_KEYS = ("text", "headline", "title", "caption", "label", "sub", "body", "tagline")


def _scene(tmp_path: Path, name: str = "scene", size=(W, H), fps: int = FPS, frames: int = 120) -> Path:
    d = tmp_path / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "scene.json").write_text(json.dumps({
        "schema": "keepframe.scene/2", "size": list(size), "fps": fps, "frames": frames,
    }), encoding="utf-8")
    return d


def _manifest(scene_dir: Path, entries: list[dict]) -> Path:
    p = scene_dir / "launch_qc.json"
    p.write_text(json.dumps(entries), encoding="utf-8")
    return p


def _entry(eid: str, shot: str = "s1", words: int = 1, size_px: float = 40.0, copy: str = "", **extra) -> dict:
    return {"id": eid, "shot": shot, "words": words, "size_px": size_px, "copy": copy, **extra}


def _sample_frames(duration: float = 1.0, fps: float = FPS, step_s: float = 0.25, total: int = 120) -> list[int]:
    return [min(max(int(round(float(t) * fps)), 0), total - 1) for t in np.arange(0, duration, step_s)]


class FakeInspect:
    """Stands in for `aes inspect` at `keepframe.render.aes._run` / `find_aes_bin`."""

    def __init__(self, monkeypatch, elements_at, *, exit_code: int = 0, stdout: str | None = None,
                 stderr: str = ""):
        self.calls: list[list[str]] = []
        self.elements_at = elements_at
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
        monkeypatch.setattr(A, "find_aes_bin", lambda bin=None: Path("fake-aes"))
        monkeypatch.setattr(A, "_run", self)

    def _elements(self, f: int) -> dict:
        if callable(self.elements_at):
            return self.elements_at(f)
        return self.elements_at.get(f, {})

    def __call__(self, bin, args):
        self.calls.append([str(bin), *map(str, args)])
        if self.stdout is not None:
            return subprocess.CompletedProcess(args, self.exit_code, stdout=self.stdout, stderr=self.stderr)
        a, b = args[args.index("--frames") + 1].split("..")
        at = [{"frame": f, "elements": self._elements(f)} for f in range(int(a), int(b))]
        out = {"fps": FPS, "size": [W, H], "frames": 120, "diagnostics": [], "at": at}
        return subprocess.CompletedProcess(args, self.exit_code, stdout=json.dumps(out), stderr=self.stderr)


# ---- layout_aes -------------------------------------------------------------------------------
def test_layout_aes_unsafe_exemptions_dedupe_and_call(tmp_path, monkeypatch):
    scene_dir = _scene(tmp_path)
    _manifest(scene_dir, [
        _entry("u1", copy="Unsafe copy"),
        _entry("b1", copy="Bleed copy", bleed=True),
        _entry("x1", copy="Exempt unsafe copy", exempt_unsafe=True),
        _entry("u2", copy="One-frame unsafe"),
        _entry("ok", copy="Safe copy"),
    ])
    frames = _sample_frames()
    states = {}
    for f in frames:
        states[f] = {
            "u1": {"bbox": [10, 100, 90, 130], "opacity": 1.0},
            "b1": {"bbox": [10, 150, 90, 180], "opacity": 1.0},
            "x1": {"bbox": [10, 200, 90, 230], "opacity": 1.0},
            "u2": {"bbox": [10, 250, 90, 280] if f == frames[0] else [100, 250, 180, 280],
                   "opacity": 1.0},
            "ok": {"bbox": [100, 100, 180, 130], "opacity": 1.0},
        }
    fake = FakeInspect(monkeypatch, lambda f: states.get(f, {}))
    issues = qc.layout_aes(scene_dir, (W, H), FPS, 1.0)
    unsafe = [d for d in issues if d["code"] == "unsafe"]
    assert [(d["shot"], d["txt"], d["t"], d["n"]) for d in unsafe] == [("s1", "Unsafe copy", 0.0, 4)]
    # one call: inspect on scene.json covering the exact sampled min..max+1 range
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call[0] == "fake-aes" and call[1] == "inspect"
    assert Path(call[2]) == scene_dir / "scene.json"
    assert call[3:5] == ["--frames", "0..23"]


def test_layout_aes_small_manifest_inspect_and_exemption(tmp_path, monkeypatch):
    scene_dir = _scene(tmp_path)
    _manifest(scene_dir, [
        _entry("m_small", copy="Tiny manifest", size_px=10.0),
        _entry("i_small", copy="Tiny inspect", size_px=30.0),
        _entry("i_big", copy="Big inspect", size_px=10.0),
        _entry("ex", copy="Exempt small", size_px=10.0, exempt_small=True),
    ])
    frames = _sample_frames()
    states = {f: {
        "m_small": {"bbox": [100, 60, 180, 90], "opacity": 1.0},          # manifest size_px 10 < 11
        "i_small": {"bbox": [100, 110, 180, 140], "opacity": 1.0, "size_px": 10.0},
        "i_big": {"bbox": [100, 160, 180, 190], "opacity": 1.0, "size_px": 20.0},   # overrides manifest 10
        "ex": {"bbox": [100, 210, 180, 240], "opacity": 1.0},
    } for f in frames}
    FakeInspect(monkeypatch, lambda f: states.get(f, {}))
    issues = qc.layout_aes(scene_dir, (W, H), FPS, 1.0)
    small = {d["txt"]: (d["px"], d["n"], d["t"]) for d in issues if d["code"] == "small"}
    assert small == {"Tiny manifest": (10.0, 4, 0.0), "Tiny inspect": (10.0, 4, 0.0)}
    assert not any(d["code"] in ("unsafe", "overlap") for d in issues)


def test_layout_aes_overlap_and_transitive_parent_exclusion(tmp_path, monkeypatch):
    scene_dir = _scene(tmp_path)
    _manifest(scene_dir, [
        _entry("root", shot="s1", copy="Root"),
        _entry("child", shot="s1", copy="Child", parent="root"),
        _entry("grand", shot="s1", copy="Grand", parent="child"),
        _entry("other", shot="s2", copy="Other"),
        _entry("other2", shot="s2", copy="Other2"),
        _entry("one_a", shot="s2", copy="OneA"),
        _entry("one_b", shot="s2", copy="OneB"),
    ])
    frames = _sample_frames()
    fam = [100, 100, 200, 160]
    other = [300, 100, 420, 160]
    states = {}
    for f in frames:
        states[f] = {
            "root": {"bbox": fam, "opacity": 1.0},
            "child": {"bbox": fam, "opacity": 1.0},
            "grand": {"bbox": fam, "opacity": 1.0},
            "other": {"bbox": other, "opacity": 1.0},
            "other2": {"bbox": other, "opacity": 1.0},
            "one_a": {"bbox": [500, 100, 560, 140], "opacity": 1.0},
            "one_b": {"bbox": [510, 100, 570, 140] if f == frames[0] else [600, 100, 660, 140],
                      "opacity": 1.0},
        }
    FakeInspect(monkeypatch, lambda f: states.get(f, {}))
    issues = qc.layout_aes(scene_dir, (W, H), FPS, 1.0)
    overlaps = [d for d in issues if d["code"] == "overlap"]
    assert len(overlaps) == 1
    d = overlaps[0]
    assert (d["txt"], d["shot"], d["t"], d["n"]) == ("Other | Other2", "s2", 0.0, 4)
    # transient overlap (n=1) and ancestor/descendant pairs never emit
    assert not any(any(k in d["txt"] for k in ("Root", "Child", "Grand", "OneA", "OneB"))
                   for d in overlaps)


def test_layout_aes_short_read_board_ref_paced_keys_and_exempt_seen(tmp_path, monkeypatch):
    scene_dir = _scene(tmp_path)
    board = {"size": [W, H], "fps": FPS, "duration": 2.0, "shots": [
        {"id": "s_ref", "params": {"text": "one"}, "ref_paced": True},
        {"id": "s_ref_short", "params": {"text": "one"}, "ref_paced": True},
        {"id": "s_norm", "params": {"text": "one"}},
        {"id": "s_ex", "params": {"text": "one"}},
        {"id": "s_keys", "params": {k: "w" for k in WORD_KEYS}},
    ]}
    _manifest(scene_dir, [
        _entry("e_ref", shot="s_ref", copy="ref"),
        _entry("e_ref_short", shot="s_ref_short", copy="ref short"),
        _entry("e_norm", shot="s_norm", copy="norm"),
        _entry("e_ex", shot="s_ex", copy="exempt", exempt_seen=True),
        _entry("e_keys", shot="s_keys", copy="keys"),
    ])
    frames = _sample_frames(duration=2.0)
    ordinal = {f: i for i, f in enumerate(frames)}
    boxes = {
        "e_ref": [100, 60, 180, 90],
        "e_ref_short": [100, 110, 180, 140],
        "e_norm": [100, 160, 180, 190],
        "e_ex": [100, 210, 180, 240],
        "e_keys": [100, 260, 180, 290],
    }
    dwell_n = {"e_ref": 3, "e_ref_short": 2, "e_norm": 3, "e_ex": 8, "e_keys": 2}

    def elements_at(f):
        i = ordinal.get(f)
        out = {}
        for eid, box in boxes.items():
            n = dwell_n[eid]
            op = 1.0 if (eid == "e_ex" or (i is not None and i < n)) else 0.0
            out[eid] = {"bbox": box, "opacity": op}
        return out

    FakeInspect(monkeypatch, elements_at)
    issues = qc.layout_aes(scene_dir, (W, H), FPS, 2.0, board=board)
    assert all(d["code"] == "short_read" for d in issues)
    sr = {d["shot"]: (d["held"], d["need"]) for d in issues}
    assert sr == {
        "s_ref_short": (0.5, 0.55),   # ref_paced, 1 word: need 0.55; held 2 samples
        "s_norm": (0.75, 1.2),        # normal, 1 word: need 1.2; held 3 samples
        "s_keys": (0.5, 2.8),         # 8 words across all words_needed param keys
    }
    assert "s_ref" not in sr         # ref_paced 0.75 >= 0.55
    assert "s_ex" not in sr          # exempt_seen


def test_layout_aes_short_read_manifest_word_fallback(tmp_path, monkeypatch):
    scene_dir = _scene(tmp_path)
    _manifest(scene_dir, [
        _entry("m1a", shot="m1", words=4, copy="a"),
        _entry("m1b", shot="m1", words=4, copy="b"),
        _entry("m1c", shot="m1", words=4, copy="c"),
        _entry("m2", shot="m2", words=1, copy="d"),
    ])
    frames = _sample_frames()
    states = {f: {
        "m1a": {"bbox": [100, 60, 180, 90], "opacity": 1.0},
        "m1b": {"bbox": [100, 110, 180, 140], "opacity": 0.0},
        "m1c": {"bbox": [100, 160, 180, 190], "opacity": 0.0},
        "m2": {"bbox": [100, 210, 180, 240], "opacity": 1.0},
    } for f in frames}
    FakeInspect(monkeypatch, lambda f: states.get(f, {}))
    issues = qc.layout_aes(scene_dir, (W, H), FPS, 1.0)          # board=None → manifest words
    sr = {d["shot"]: (d["held"], d["need"]) for d in issues if d["code"] == "short_read"}
    assert sr == {"m1": (1.0, 3.0), "m2": (1.0, 1.2)}           # m1 summed 12 words, clamped 3.0


def test_layout_aes_inspect_error_paths(tmp_path, monkeypatch):
    scene_dir = _scene(tmp_path)
    _manifest(scene_dir, [_entry("e1", copy="copy")])
    diag = json.dumps({"diagnostics": [{"code": "COMP002", "severity": "error",
                                        "message": "missing asset"}]})
    FakeInspect(monkeypatch, {}, exit_code=1, stdout=diag)
    with pytest.raises(RenderError, match="COMP002"):
        qc.layout_aes(scene_dir, (W, H), FPS, 1.0)
    fake2 = FakeInspect(monkeypatch, {}, exit_code=2, stderr="boom")
    with pytest.raises(RenderError, match="aes_failed"):
        qc.layout_aes(scene_dir, (W, H), FPS, 1.0)
    assert len(fake2.calls) == 1


def test_layout_aes_missing_scene_and_malformed_inspect_raise_render_error(tmp_path, monkeypatch):
    with pytest.raises(RenderError, match="missing a scene.json"):
        qc.layout_aes(tmp_path / "absent", (W, H), FPS, 1.0)
    scene_dir = _scene(tmp_path)
    _manifest(scene_dir, [_entry("e1", copy="copy")])
    FakeInspect(monkeypatch, {}, stdout="{not json")
    with pytest.raises(RenderError, match="malformed inspect JSON"):
        qc.layout_aes(scene_dir, (W, H), FPS, 1.0)
    FakeInspect(monkeypatch, {}, stdout=json.dumps({"at": None}))
    assert qc.layout_aes(scene_dir, (W, H), FPS, 1.0) == []


def test_ui_native_zero_source_size_reports_ui_empty(tmp_path):
    board = _board(duration=1.0, shots=[{
        "id": "un", "template": "ui_native", "start": 0.0, "dur": 1.0, "in": "cut", "td": 0.0,
        "params": {"ui": {"src": {"w": 0, "h": 0},
                          "nodes": [{"id": "t1", "type": "text", "box": [10, 10, 100, 20],
                                     "text": "Hi"}]}}}])
    res = lower(board, tmp_path / "scene")
    assert any(m["code"] == "ui_empty" and m.get("shot") == "un" for m in res.messages)
    assert not any(m["code"] == "shot_unlowered" for m in res.messages)


def test_layout_report_engine_aes_delegate(tmp_path, monkeypatch):
    scene_dir = _scene(tmp_path)
    _manifest(scene_dir, [_entry("u1", copy="Unsafe copy")])
    frames = _sample_frames(duration=1.5)
    states = {f: {"u1": {"bbox": [10, 100, 90, 130], "opacity": 1.0}} for f in frames}
    fake = FakeInspect(monkeypatch, lambda f: states.get(f, {}))
    issues = qc.layout(scene_dir, (W, H), FPS, 1.5, engine="aes")
    assert [d["code"] for d in issues] == ["unsafe"]
    rep = qc.report(scene_dir, (W, H), FPS, 1.5, engine="aes")
    assert rep["counts"] == {"unsafe": 1} and rep["score"] == 95
    assert len(fake.calls) == 2


def test_engine_defaults_are_browser_and_keyword_only():
    from keepframe.launch import pipeline
    for fn in (qc.layout, qc.preview, qc.report):
        p = pyinspect.signature(fn).parameters["engine"]
        assert p.default == "browser", fn
        assert p.kind is pyinspect.Parameter.KEYWORD_ONLY, fn
    p = pyinspect.signature(pipeline.run).parameters["engine"]
    assert p.default == "auto"
    assert p.kind is pyinspect.Parameter.KEYWORD_ONLY


# ---- FakeAes for preview/pipeline integration --------------------------------------------------
class FakeAes:
    """Stands in for the whole `aes` binary: `render` writes textured PNGs + JSONL, `inspect`
    serves safe, non-overlapping bboxes for every `launch_qc.json` entry."""

    def __init__(self, monkeypatch):
        self.calls: list[list[str]] = []
        self.bin_requests: list = []
        monkeypatch.setattr(A, "find_aes_bin", self._find)
        monkeypatch.setattr(A, "_run", self)

    def _find(self, aes_bin=None):
        self.bin_requests.append(aes_bin)
        return Path("fake-aes")

    @staticmethod
    def _png(f: int, w: int, h: int) -> bytes:
        rng = np.random.default_rng(int(f) + 1)
        img = rng.integers(0, 256, (max(30, int(h // 3)), max(40, int(w // 3)), 3), dtype=np.uint8)
        ok, buf = cv2.imencode(".png", img)
        assert ok
        return buf.tobytes()

    def _safe_elements(self, scene: dict, scene_dir: Path, frame: int) -> dict:
        qc_path = scene_dir / "launch_qc.json"
        entries = json.loads(qc_path.read_text(encoding="utf-8")) if qc_path.is_file() else []
        W_, H_ = scene["size"]
        n = len(entries)
        cols = max(1, int(math.ceil(math.sqrt(max(1, n)))))
        rows = max(1, int(math.ceil(n / cols)))
        cw, ch = 0.92 * W_ / cols, 0.92 * H_ / rows
        out = {}
        for i, e in enumerate(entries):
            x0 = 0.04 * W_ + (i % cols) * cw
            y0 = 0.04 * H_ + (i // cols) * ch
            out[e["id"]] = {"bbox": [x0 + 0.1 * cw, y0 + 0.1 * ch, x0 + 0.9 * cw, y0 + 0.9 * ch],
                            "opacity": 1.0, "size_px": 40.0}
        return out

    def __call__(self, bin, args):
        args = [str(a) for a in args]
        self.calls.append([str(bin), *args])
        if args[0] == "inspect":
            scene_path = Path(args[1])
            scene = json.loads(scene_path.read_text(encoding="utf-8"))
            a, b = args[args.index("--frames") + 1].split("..")
            at = [{"frame": f, "elements": self._safe_elements(scene, scene_path.parent, f)}
                  for f in range(int(a), int(b))]
            out = {"fps": scene.get("fps", 30), "size": scene.get("size"), "frames": scene.get("frames"),
                   "diagnostics": [], "at": at}
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(out), stderr="")
        if args[0] == "render":
            scene = json.loads(Path(args[1]).read_text(encoding="utf-8"))
            out_dir = Path(args[args.index("--out") + 1])
            out_dir.mkdir(parents=True, exist_ok=True)
            if "--frame" in args:
                frames = [int(args[args.index("--frame") + 1])]
            else:
                a, b = args[args.index("--frames") + 1].split("..")
                frames = list(range(int(a), int(b)))
            w, h = scene["size"]
            for f in frames:
                (out_dir / f"f_{f:05d}.png").write_bytes(self._png(f, w, h))
            lines = [{"event": "frame", "frame": f, "done": i + 1, "total": len(frames)}
                     for i, f in enumerate(frames)]
            lines.append({"event": "done", "out": str(out_dir), "samples": len(frames), "blurred": 0})
            return subprocess.CompletedProcess(args, 0,
                                               stdout="".join(json.dumps(l) + "\n" for l in lines), stderr="")
        return subprocess.CompletedProcess(args, 2, stdout="", stderr=f"unknown command {args[0]}")


def _board(size=(480, 270), fps: int = 10, duration: float = 1.0, shots: list[dict] | None = None) -> dict:
    base = {
        "size": list(size), "fps": fps, "duration": duration, "bpm": 120, "beat": 0.5,
        "product": {"name": "Acme", "url": "https://acme.test"},
        "theme": {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
                  "font_heading": "Inter", "font_body": "Inter", "heading_weight": 700,
                  "case": "none", "background": "solid", "grain": 0.0, "drift": 0.0,
                  "radius": 16, "vignette": 0.0},
    }
    if shots is None:
        shots = [{"id": "t1", "template": "title", "start": 0.0, "dur": duration, "in": "cut", "td": 0.0,
                  "params": {"text": "One two three four"}}]
    return {**base, "shots": shots}


# ---- preview + repair -------------------------------------------------------------------------
def test_preview_aes_and_repair_loop(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    board = _board(duration=1.0)
    out = tmp_path / "out"
    rep = qc.preview(board, out, gpu=False, engine="aes", aes_bin="fake-bin")
    assert set(rep) == {"issues"}
    assert [(d["code"], d["shot"], d["held"], d["need"]) for d in rep["issues"]] == \
        [("short_read", "t1", 1.0, 1.4)]
    scene = json.loads((out / "qc_scene" / "scene.json").read_text(encoding="utf-8"))
    assert scene["size"] == [240, 135] and scene["frames"] == 10
    render_calls = [c for c in fake.calls if c[1] == "render"]
    assert render_calls
    assert all(Path(c[2]).parent == out / "qc_scene" for c in render_calls)
    assert len(list((out / "qc_render" / "frames").glob("f_*.png"))) == 5   # every-2nd frame of 10
    inspect_calls = [c for c in fake.calls if c[1] == "inspect"]
    assert len(inspect_calls) == 1 and inspect_calls[0][4] == "0..9"

    fixed = qc.repair(board, rep["issues"])
    assert fixed == [{"shot": "t1", "added_s": 0.5, "short_read": [1.0, 1.4]}]
    assert board["shots"][0]["dur"] == 1.5 and board["duration"] == 1.5

    rep2 = qc.preview(board, out, gpu=False, engine="aes", aes_bin="fake-bin")
    assert rep2["issues"] == []
    assert qc.repair(board, rep2["issues"]) == []
    inspect_calls = [c for c in fake.calls if c[1] == "inspect"]
    assert len(inspect_calls) == 2 and inspect_calls[1][4] == "0..13"


# ---- pipeline.run(engine="aes") ---------------------------------------------------------------
def test_pipeline_run_aes_wiring_audio_and_cleanup(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    board = _board(duration=2.4, shots=[
        {"id": "t1", "template": "title", "start": 0.0, "dur": 1.2, "in": "cut", "td": 0.0,
         "params": {"text": "Ship fast now", "sub": "Today"}},
        {"id": "lg1", "template": "logo", "start": 1.2, "dur": 1.2, "in": "cut", "td": 0.0,
         "params": {"name": "Acme", "tagline": "Ship faster", "cta": "acme.test"}},
    ])
    out = tmp_path / "run"
    (out / "product").mkdir(parents=True)
    product = {"name": "Acme", "url": "https://acme.test", "screenshots": []}
    (out / "product" / "product.json").write_text(json.dumps(product), encoding="utf-8")

    import keepframe.launch.pipeline as pipeline
    from keepframe.launch import audio as audio_mod, beats as beats_mod, compose as compose_mod
    from keepframe.launch import evaluate as eval_mod, lower as lower_mod, render as lrender
    from keepframe.launch import sounds as sounds_mod

    real_lower = lower_mod.lower
    lower_calls: list[dict] = []

    def lower_spy(b, d, *, samples=16, shutter=0.5):
        res = real_lower(b, d, samples=samples, shutter=shutter)
        lower_calls.append({"dir": Path(d), "samples": samples, "shutter": shutter,
                            "events": list(res.events)})
        return res

    monkeypatch.setattr(lower_mod, "lower", lower_spy)

    compose_calls: list = []

    def compose_spy(*a, **k):
        compose_calls.append((a, k))
        raise AssertionError("compose must not be called on the aes path")

    monkeypatch.setattr(compose_mod, "compose", compose_spy)

    encode_calls: list = []

    def encode_spy(frames_dir, fps, out_path):
        encode_calls.append((Path(frames_dir), fps, Path(out_path)))
        Path(out_path).write_bytes(b"silent")
        return Path(out_path)

    monkeypatch.setattr(lrender, "encode", encode_spy)

    analyse_calls: list = []
    track = {"bpm": 120.0, "messages": []}
    monkeypatch.setattr(beats_mod, "analyse", lambda p: (analyse_calls.append(Path(p)) or track))

    fit_calls: list = []

    def fit_spy(music_path, dur, hit, trk):
        fit_calls.append((Path(music_path), dur, hit, trk))
        return "bed"

    monkeypatch.setattr(audio_mod, "fit_music", fit_spy)

    pick_calls: list = []
    monkeypatch.setattr(sounds_mod, "pick_for_events",
                        lambda evs, **kw: (pick_calls.append(list(evs)) or {"pop": []}))
    credits_calls: list = []
    monkeypatch.setattr(sounds_mod, "write_credits",
                        lambda used, d: credits_calls.append((used, Path(d))))

    mix_calls: list = []

    def mix_spy(events, dur, out_wav, *, music=None, sounds=None, **kw):
        mix_calls.append({"events": list(events), "dur": dur, "out": Path(out_wav),
                          "music": music, "sounds": sounds})
        Path(out_wav).write_bytes(b"wav")
        return Path(out_wav)

    monkeypatch.setattr(audio_mod, "mix", mix_spy)

    mux_calls: list = []

    def mux_spy(silent, wav, out_mp4):
        mux_calls.append((Path(silent), Path(wav), Path(out_mp4)))
        Path(out_mp4).write_bytes(b"mp4")
        return Path(out_mp4)

    monkeypatch.setattr(audio_mod, "mux", mux_spy)

    sheet_calls: list = []
    monkeypatch.setattr(eval_mod, "sheet", lambda *a, **k: (sheet_calls.append((a, k)) or None))

    music_path = tmp_path / "music.wav"
    music_path.write_bytes(b"RIFF....")
    result = pipeline.run(out, product=product, board=board, reuse=True, sound=True, music=music_path,
                          run_verify=False, qc_pass=True, gpu=False, samples=4,
                          engine="aes", aes_bin="aes-sentinel")

    # compose skipped; lower ran once for QC preview (half size) and once for the final render
    assert compose_calls == []
    assert not (out / "page.html").exists()
    assert len(lower_calls) == 2
    final_low = next(c for c in lower_calls if c["dir"] == out / "scene")
    preview_low = next(c for c in lower_calls if c["dir"] == out / "qc_scene")
    assert final_low["samples"] == 4 and final_low["shutter"] == 0.5
    assert preview_low["samples"] == 1 and preview_low["shutter"] == 0.0

    # scratch folders cleaned up; documented artifacts kept
    assert not (out / "scene").exists()
    assert not (out / "qc_scene").exists()
    assert not (out / "qc_render").exists()
    for name in ("events.json", "storyboard.json", "qc.json", "result.json"):
        assert (out / name).is_file(), name
    assert json.loads((out / "events.json").read_text(encoding="utf-8")) == final_low["events"]
    assert (out / "render" / "render.json").is_file()

    # audio receives the lowerer's events exactly (no browser probe)
    events = final_low["events"]
    impacts = [e["t"] for e in events if e["kind"] == "impact"]
    assert impacts, events
    assert pick_calls == [events]
    assert len(mix_calls) == 1
    assert mix_calls[0]["events"] == events
    assert mix_calls[0]["dur"] == pytest.approx(3.4)
    assert mix_calls[0]["music"] == "bed" and mix_calls[0]["sounds"] == {"pop": []}
    assert len(fit_calls) == 1
    assert fit_calls[0][0] == music_path and fit_calls[0][1] == pytest.approx(3.4)
    assert fit_calls[0][2] == pytest.approx(impacts[-1])
    assert fit_calls[0][3] == track
    assert len(mux_calls) == 1 and mux_calls[0][2] == out / "launch.mp4"
    assert len(credits_calls) == 1 and credits_calls[0][1] == out
    assert len(encode_calls) == 1 and encode_calls[0][2] == out / "video_silent.mp4"
    assert len(sheet_calls) == 1 and Path(sheet_calls[0][0][0]) == out / "launch.mp4"

    # render_stats populated from the aes render result; engine sentinel threaded through
    stats = result["render_stats"]
    assert stats["frames"] == 24 and stats["samples"] == 24 and stats["blurred"] == 0
    assert stats["workers"] == 1 and stats["gpu_renderer"] == "aes-cpu"
    assert result["engine"] == "aes"
    assert result["video"] == str(out / "launch.mp4")
    assert result["qc"] == {"final_issues": [], "repairs": 0}
    assert fake.bin_requests and all(b == "aes-sentinel" for b in fake.bin_requests)


# ---- real binary smoke ------------------------------------------------------------------------
def _real_aes_bin() -> Path | None:
    for c in (os.environ.get("KEEPFRAME_AES_BIN"),
              r"E:\ProjectStorage\Rust\aesthetic-plusplus\target\debug\aes.exe",
              shutil.which("aes")):
        if c and Path(c).is_file():
            return Path(c)
    return None


REAL_AES_BIN = _real_aes_bin()


@pytest.mark.skipif(REAL_AES_BIN is None, reason="real aes binary not available")
def test_layout_aes_with_real_binary(tmp_path):
    board = _board(duration=1.5)
    low = lower(board, tmp_path / "scene", samples=1, shutter=0.0)
    issues = qc.layout_aes(low.scene_dir, board["size"], board["fps"], board["duration"],
                           board=board, aes_bin=REAL_AES_BIN)
    assert isinstance(issues, list)
    valid = {"unsafe", "small", "overlap", "short_read"}
    for d in issues:
        assert isinstance(d, dict) and d.get("code") in valid, d
