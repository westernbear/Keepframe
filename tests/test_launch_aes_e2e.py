"""Phase 3 / PR-K4: default ``auto`` launch engine switchover, ``KEEPFRAME_LAUNCH_ENGINE``,
CLI ``--engine`` / ``--aes-bin``, and a real-``aes.exe`` end-to-end ``pipeline.run`` smoke test.
"""
from __future__ import annotations

import json
import os
import shutil
import wave
from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe.launch.render import effective_launch_engine


# ---- effective_launch_engine precedence ---------------------------------------------------------
def test_effective_launch_engine_explicit_overrides_env_and_availability(monkeypatch):
    calls: list = []
    monkeypatch.setattr("keepframe.render.aes.is_aes_available", lambda b=None: calls.append(b) or True)
    monkeypatch.setenv("KEEPFRAME_LAUNCH_ENGINE", "browser")
    assert effective_launch_engine("aes", "bin-x") == "aes"
    assert calls == []

    monkeypatch.setattr("keepframe.render.aes.is_aes_available", lambda b=None: calls.append(b) or False)
    monkeypatch.setenv("KEEPFRAME_LAUNCH_ENGINE", "aes")
    assert effective_launch_engine("browser", "bin-x") == "browser"


def test_effective_launch_engine_env_then_auto(monkeypatch):
    monkeypatch.setattr("keepframe.render.aes.is_aes_available", lambda b=None: False)
    monkeypatch.setenv("KEEPFRAME_LAUNCH_ENGINE", "aes")
    assert effective_launch_engine(None) == "aes"
    assert effective_launch_engine("auto") == "aes"

    monkeypatch.setattr("keepframe.render.aes.is_aes_available", lambda b=None: True)
    monkeypatch.setenv("KEEPFRAME_LAUNCH_ENGINE", "browser")
    assert effective_launch_engine(None) == "browser"
    assert effective_launch_engine("auto") == "browser"

    # "auto" (or unset) in the env falls back to binary availability, and aes_bin is forwarded
    for env in ("auto", None):
        if env is None:
            monkeypatch.delenv("KEEPFRAME_LAUNCH_ENGINE", raising=False)
        else:
            monkeypatch.setenv("KEEPFRAME_LAUNCH_ENGINE", env)
        seen: list = []
        monkeypatch.setattr("keepframe.render.aes.is_aes_available", lambda b=None: seen.append(b) or True)
        assert effective_launch_engine("auto", "my-aes") == "aes"
        assert seen == ["my-aes"]
        monkeypatch.setattr("keepframe.render.aes.is_aes_available", lambda b=None: seen.append(b) or False)
        assert effective_launch_engine(None, "my-aes") == "browser"
        assert seen == ["my-aes", "my-aes"]


def test_effective_launch_engine_invalid_raises(monkeypatch):
    monkeypatch.delenv("KEEPFRAME_LAUNCH_ENGINE", raising=False)
    with pytest.raises(ValueError, match="unknown launch engine"):
        effective_launch_engine("webgl")
    monkeypatch.setenv("KEEPFRAME_LAUNCH_ENGINE", "chromium")
    with pytest.raises(ValueError, match="KEEPFRAME_LAUNCH_ENGINE"):
        effective_launch_engine("auto")


@pytest.mark.parametrize("mod", ["keepframe.launch.lower_tier2", "keepframe.launch.lower_tier3"])
def test_direct_import_lower_tier_is_not_circular(mod):
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, "-c", f"import {mod}"], cwd=root,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr


def test_invalid_engine_raises_value_error(tmp_path):
    from keepframe.launch import qc
    from keepframe.launch.render import render
    for engine in ("bogus", "webgl"):
        with pytest.raises(ValueError, match="unknown launch engine"):
            render(None, (64, 36), 10, 0.5, tmp_path / "r", engine=engine)
        with pytest.raises(ValueError, match="unknown launch engine"):
            qc.layout(Path("x.html"), (64, 36), 10, 0.5, engine=engine)
        with pytest.raises(ValueError, match="unknown launch engine"):
            qc.preview(_board(), tmp_path / "p", engine=engine)
        with pytest.raises(ValueError, match="unknown launch engine"):
            qc.report(Path("x.html"), (64, 36), 10, 0.5, engine=engine)


# ---- pipeline.run auto switchover + result["engine"] ---------------------------------------------
def _board() -> dict:
    return {
        "size": [480, 270], "fps": 10, "duration": 0.6, "bpm": 120, "beat": 0.5,
        "product": {"name": "Acme", "url": "https://acme.test"},
        "theme": {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
                  "font_heading": "Inter", "font_body": "Inter", "heading_weight": 700,
                  "case": "none", "background": "solid", "grain": 0.0, "drift": 0.0,
                  "radius": 16, "vignette": 0.0},
        "shots": [{"id": "t1", "template": "title", "start": 0.0, "dur": 0.6, "in": "cut",
                   "td": 0.0, "params": {"text": "Ship fast"}}],
    }


def _stub_pipeline_stages(monkeypatch):
    from keepframe.launch import evaluate as eval_mod
    from keepframe.launch import render as lrender

    calls: dict[str, list] = {"render": []}

    def fake_render(html, size, fps, duration, out_dir, **kw):
        calls["render"].append({"html": html, "out_dir": Path(out_dir), **kw})
        frames_dir = Path(out_dir) / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        return {"frames_dir": str(frames_dir), "events": [], "messages": [],
                "stats": {"frames": 1, "samples": 1, "blurred": 0}}

    def fake_encode(frames_dir, fps, out_path):
        calls.setdefault("encode", []).append((Path(frames_dir), fps, Path(out_path)))
        Path(out_path).write_bytes(b"video")
        return Path(out_path)

    monkeypatch.setattr(lrender, "render", fake_render)
    monkeypatch.setattr(lrender, "encode", fake_encode)
    monkeypatch.setattr(eval_mod, "sheet", lambda *a, **k: None)
    return calls


def _run_auto(tmp_path, monkeypatch, *, available: bool, engine: str = "auto",
              env: str | None = None, aes_bin: str | None = "auto-bin") -> tuple[dict, dict, Path]:
    import keepframe.launch.pipeline as pipeline
    from keepframe.launch import render as lrender

    calls = _stub_pipeline_stages(monkeypatch)
    avail_calls: list = []
    monkeypatch.setattr("keepframe.render.aes.is_aes_available",
                        lambda b=None: avail_calls.append(b) or available)
    if env is None:
        monkeypatch.delenv("KEEPFRAME_LAUNCH_ENGINE", raising=False)
    else:
        monkeypatch.setenv("KEEPFRAME_LAUNCH_ENGINE", env)
    out = tmp_path / "run"
    (out / "product").mkdir(parents=True)
    product = {"name": "Acme", "url": "https://acme.test", "screenshots": []}
    (out / "product" / "product.json").write_text(json.dumps(product), encoding="utf-8")
    res = pipeline.run(out, product=product, board=_board(), reuse=True, sound=False, qc_pass=False,
                       run_verify=False, gpu=False, samples=1, engine=engine, aes_bin=aes_bin)
    calls["avail"] = avail_calls
    return res, calls, out


def test_pipeline_run_auto_selects_aes_when_available(tmp_path, monkeypatch):
    res, calls, out = _run_auto(tmp_path, monkeypatch, available=True, aes_bin="aes-sentinel")
    assert res["engine"] == "aes"
    assert json.loads((out / "result.json").read_text(encoding="utf-8"))["engine"] == "aes"
    assert calls["avail"] == ["aes-sentinel"]
    assert len(calls["render"]) == 1
    r = calls["render"][0]
    assert r["engine"] == "aes" and r["scene_dir"] == out / "scene"
    assert not (out / "page.html").exists()
    for scratch in ("scene", "qc_scene", "qc_render"):
        assert not (out / scratch).exists(), scratch


def test_pipeline_run_auto_falls_back_to_browser_when_unavailable(tmp_path, monkeypatch):
    res, calls, out = _run_auto(tmp_path, monkeypatch, available=False, aes_bin="aes-sentinel")
    assert res["engine"] == "browser"
    assert json.loads((out / "result.json").read_text(encoding="utf-8"))["engine"] == "browser"
    assert calls["avail"] == ["aes-sentinel"]
    assert len(calls["render"]) == 1
    r = calls["render"][0]
    assert r.get("engine", "browser") == "browser" and r["html"] == out / "page.html"
    assert (out / "page.html").is_file()
    for scratch in ("scene", "qc_scene", "qc_render"):
        assert not (out / scratch).exists(), scratch


def test_pipeline_run_env_override_and_explicit_engine(tmp_path, monkeypatch):
    # env aes beats auto-unavailable browser, explicit browser beats env aes
    res, calls, out = _run_auto(tmp_path, monkeypatch, available=True, engine="auto", env="browser")
    assert res["engine"] == "browser"
    res, calls, out = _run_auto(tmp_path / "b", monkeypatch, available=False, engine="auto",
                                env="aes", aes_bin="aes-sentinel")
    assert res["engine"] == "aes"
    res, calls, out = _run_auto(tmp_path / "c", monkeypatch, available=False, engine="browser",
                                env="aes", aes_bin="aes-sentinel")
    assert res["engine"] == "browser"


def test_pipeline_run_exception_cleans_scratch_dirs(tmp_path, monkeypatch):
    import keepframe.launch.pipeline as pipeline

    out = tmp_path / "run"
    (out / "product").mkdir(parents=True)
    product = {"name": "Acme", "url": "https://acme.test", "screenshots": []}
    (out / "product" / "product.json").write_text(json.dumps(product), encoding="utf-8")
    seen: dict = {}

    def boom_render(*a, **k):
        for name in ("scene", "qc_scene", "qc_render"):
            (out / name).mkdir(parents=True, exist_ok=True)
        seen["existed"] = all((out / n).is_dir() for n in ("scene", "qc_scene", "qc_render"))
        raise RuntimeError("render boom")

    monkeypatch.setattr("keepframe.launch.render.render", boom_render)
    with pytest.raises(RuntimeError, match="render boom"):
        pipeline.run(out, product=product, board=_board(), reuse=True, sound=False, qc_pass=False,
                     run_verify=False, gpu=False, samples=1, engine="aes", aes_bin="aes-sentinel")
    assert seen.get("existed") is True
    for scratch in ("scene", "qc_scene", "qc_render"):
        assert not (out / scratch).exists(), scratch


# ---- CLI flags ------------------------------------------------------------------------------------
def test_cli_launch_engine_and_aes_bin_flags(tmp_path, monkeypatch, capsys):
    from keepframe import cli

    captured: list[dict] = []

    def fake_run(*a, **k):
        captured.append(k)
        return {"video": None}

    monkeypatch.setattr("keepframe.launch.pipeline.run", fake_run)
    assert cli.main(["launch", "--out", str(tmp_path / "o1")]) == 0
    assert captured[-1]["engine"] == "auto" and captured[-1]["aes_bin"] is None
    assert cli.main(["launch", "--out", str(tmp_path / "o2"), "--engine", "browser",
                     "--aes-bin", "C:/tools/aes.exe"]) == 0
    assert captured[-1]["engine"] == "browser" and captured[-1]["aes_bin"] == "C:/tools/aes.exe"
    assert cli.main(["launch", "--out", str(tmp_path / "o3"), "--engine", "aes"]) == 0
    assert captured[-1]["engine"] == "aes"
    assert '"video": null' in capsys.readouterr().out


def test_cli_launch_rejects_unknown_engine(tmp_path):
    from keepframe import cli

    with pytest.raises(SystemExit):
        cli.main(["launch", "--out", str(tmp_path / "o"), "--engine", "webgl"])


# ---- real aes.exe end-to-end pipeline.run(engine="aes") ------------------------------------------
def _real_aes_bin() -> Path | None:
    for c in (os.environ.get("KEEPFRAME_AES_BIN"),
              r"E:\ProjectStorage\Rust\aesthetic-plusplus\target\debug\aes.exe",
              shutil.which("aes")):
        if c and Path(c).is_file():
            return Path(c)
    return None


REAL_AES_BIN = _real_aes_bin()


def _local_music(path: Path, dur: float = 6.0) -> Path:
    from keepframe.launch import audio

    bed = audio.music(120.0, dur, seed=0)
    pcm = (np.clip(bed, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(audio.SR)
        w.writeframes(pcm.tobytes())
    return path


def _synthetic_tier1_board() -> dict:
    return {
        "size": [640, 360], "fps": 15, "duration": 4.0, "bpm": 120, "beat": 0.5,
        "product": {"name": "Acme", "url": "https://acme.test"},
        "theme": {"bg": "#0b0b0c", "fg": "#f5f6f7", "primary": "#6366f1", "accent": "#818cf8",
                  "font_heading": "Inter", "font_body": "Inter", "heading_weight": 700,
                  "case": "none", "background": "mesh", "grain": 0.05, "drift": 0.8,
                  "blob_opacity": 0.28, "vignette": 0.35, "radius": 16},
        "shots": [
            {"id": "t1", "template": "title", "start": 0.0, "dur": 1.6, "in": "cut", "td": 0.0,
             "params": {"kicker": "Introducing", "text": "Ship faster with Acme",
                        "highlight": "faster", "sub": "The planning tool for focused teams."}},
            {"id": "st1", "template": "stat", "start": 1.6, "dur": 1.2, "in": "fade", "td": 0.2,
             "params": {"value": 98.4, "suffix": "%", "label": "of teams ship weekly"}},
            {"id": "lg1", "template": "logo", "start": 2.8, "dur": 1.2, "in": "cut", "td": 0.0,
             "params": {"name": "Acme", "tagline": "Ship faster", "cta": "acme.test"}},
        ],
    }


@pytest.mark.skipif(REAL_AES_BIN is None, reason="real aes binary not available")
def test_pipeline_run_aes_real_binary_end_to_end(tmp_path, monkeypatch):
    import keepframe.launch.pipeline as pipeline

    # no network: SFX come from an empty (silent) set, music is a local generated WAV
    monkeypatch.setattr("keepframe.launch.sounds.pick_for_events", lambda events: {})

    out = tmp_path / "e2e"
    (out / "product").mkdir(parents=True)
    product = {"name": "Acme", "url": "https://acme.test", "screenshots": []}
    (out / "product" / "product.json").write_text(json.dumps(product), encoding="utf-8")
    board = _synthetic_tier1_board()
    music = _local_music(tmp_path / "music.wav")

    result = pipeline.run(
        out, product=product, board=board, reuse=True, sound=True, music=music,
        qc_pass=True, run_verify=False, engine="aes", aes_bin=REAL_AES_BIN,
        samples=4, gpu=False,
    )

    # Chromium-free: no page.html anywhere
    assert not (out / "page.html").exists()
    # documented artifacts
    for name in ("launch.mp4", "events.json", "qc.json", "storyboard.json", "result.json"):
        assert (out / name).is_file(), name
    mp4 = out / "launch.mp4"
    assert mp4.stat().st_size > 10_000, mp4.stat().st_size

    cap = cv2.VideoCapture(str(mp4))
    try:
        assert cap.isOpened()
        frames = 0
        stds = []
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frames += 1
            stds.append(float(frame.std()))
    finally:
        cap.release()
    assert frames >= 50, frames
    assert max(stds) > 3.0 and float(np.mean(stds)) > 1.0, (min(stds), max(stds), np.mean(stds))

    assert result["engine"] == "aes"
    result_json = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result_json["engine"] == "aes"
    storyboard = json.loads((out / "storyboard.json").read_text(encoding="utf-8"))
    expected_frames = int(round(storyboard["duration"] * storyboard["fps"]))   # QC may lengthen shots
    stats = result["render_stats"]
    assert stats["frames"] == expected_frames and stats["frames"] >= 60, stats
    assert stats["samples"] >= stats["frames"], stats     # PR-A3 adaptive motion blur + PR-A4 --json stats
    print(f"\npipeline.run(engine='aes'): {mp4} ({mp4.stat().st_size} B, {frames} decoded frames)")
    print(f"  render_stats={json.dumps(stats, sort_keys=True)}")
    print(f"  messages={result['messages']}  timing_s={result['timing_s']}  qc={result['qc']}")

    # disk discipline: all scratch folders removed
    for scratch in ("scene", "qc_scene", "qc_render"):
        assert not (out / scratch).exists(), scratch
