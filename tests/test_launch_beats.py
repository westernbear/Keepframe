"""Checks for music beat analysis (keepframe.launch.beats) and user-track fitting.

Synthetic click tracks at five tempi must come back within 2% BPM with
>=90% of beats matched within 50 ms; a
double-time hat trap must not pull the tempo up an octave; a quiet->loud
bed must report its drop within 0.25 s.  ``fit_music`` must land a drop (or
a strong downbeat) on the requested hit time.
"""

from __future__ import annotations

import shutil
import subprocess

import numpy as np
import pytest

from keepframe.launch import audio, beats

SR_A = 22050
BPMS = [96.0, 110.0, 120.0, 128.0, 140.0]


def _add(x: np.ndarray, t: float, sig: np.ndarray, sr: int = SR_A) -> None:
    i = int(round(t * sr))
    m = min(len(sig), len(x) - i)
    if m > 0 and i >= 0:
        x[i : i + m] += sig[:m]


def _click_track(bpm: float, dur: float = 14.0, sr: int = SR_A, start: float = 0.4):
    """Clicks on every beat; a low thump accent on every fourth (downbeat)."""
    rng = np.random.default_rng(0)
    x = np.zeros(int(dur * sr))
    times = np.arange(start, dur - 0.05, 60.0 / bpm)
    n = int(0.05 * sr)
    tt = np.arange(n) / sr
    click = np.sin(2 * np.pi * 1800 * tt) * np.exp(-tt / 0.012) * 0.6
    click += rng.standard_normal(n) * np.exp(-tt / 0.008) * 0.3
    n2 = int(0.22 * sr)
    tt2 = np.arange(n2) / sr
    thump = (np.sin(2 * np.pi * 70 * tt2) * np.exp(-tt2 / 0.07)
             + 0.5 * np.sin(2 * np.pi * 55 * tt2) * np.exp(-tt2 / 0.05))
    for k, t in enumerate(times):
        _add(x, float(t), click, sr)
        if k % 4 == 0:
            _add(x, float(t), thump, sr)
    return x, times


def _trap_track(bpm: float = 108.0, dur: float = 14.0, sr: int = SR_A):
    """Kicks on the beat (108 BPM) with loud hats on every offbeat eighth."""
    rng = np.random.default_rng(2)
    x = np.zeros(int(dur * sr))
    beat = 60.0 / bpm
    times = np.arange(0.5, dur - 0.05, beat)
    n = int(0.25 * sr)
    tt = np.arange(n) / sr
    f = 55.0 + 60.0 * np.exp(-tt / 0.02)
    kick = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-tt / 0.08)
    accent = np.sin(2 * np.pi * 50 * tt) * np.exp(-tt / 0.06) * 0.7
    for k, t in enumerate(times):
        _add(x, float(t), kick, sr)
        if k % 4 == 0:
            _add(x, float(t), accent, sr)
    nh = int(0.04 * sr)
    th = np.arange(nh) / sr
    for t in np.arange(0.5 + beat / 2, dur - 0.05, beat / 2):
        hat = (rng.standard_normal(nh) * np.exp(-th / 0.01) * 0.9
               + np.sin(2 * np.pi * 7000 * th) * np.exp(-th / 0.008) * 0.9)
        _add(x, float(t), hat, sr)
    return x, times


def _drop_track(dur: float = 16.0, sr: int = SR_A, bpm: float = 120.0, drop_t: float = 8.0):
    """Quiet clicks (6% gain) until ``drop_t`` (a downbeat), then loud."""
    rng = np.random.default_rng(3)
    x = np.zeros(int(dur * sr))
    times = np.arange(0.0, dur - 0.05, 60.0 / bpm)
    n = int(0.25 * sr)
    tt = np.arange(n) / sr
    for k, t in enumerate(times):
        g = 1.0 if t >= drop_t - 1e-9 else 0.06
        sig = (np.sin(2 * np.pi * 1200 * tt) * np.exp(-tt / 0.015) * 0.6 * g
               + rng.standard_normal(n) * np.exp(-tt / 0.006) * 0.3 * g)
        _add(x, float(t), sig, sr)
        if k % 4 == 0:
            _add(x, float(t), np.sin(2 * np.pi * 65 * tt) * np.exp(-tt / 0.07) * g, sr)
    return x, times


def _recall(true, det, tol: float = 0.05) -> float:
    det = np.asarray(det, dtype=float)
    if len(true) == 0:
        return 1.0
    if len(det) == 0:
        return 0.0
    return float(np.mean([np.min(np.abs(det - t)) <= tol for t in true]))


def _assert_bpm(info, bpm: float) -> None:
    assert info["messages"] == []
    assert abs(info["bpm"] - bpm) / bpm <= 0.02, info["bpm"]


@pytest.mark.parametrize("bpm", BPMS)
def test_click_track_bpm_beats_and_downbeats(bpm):
    x, times = _click_track(bpm)
    info = beats.analyse(x, sr=SR_A)
    _assert_bpm(info, bpm)
    assert _recall(times, info["beats"]) >= 0.90
    assert _recall(times[::4], info["downbeats"]) >= 0.90
    assert abs(info["duration"] - len(x) / SR_A) < 0.05
    assert info["sections"] and info["sections"][0]["t"] == 0.0


@pytest.mark.parametrize("bpm", BPMS)
def test_click_track_at_music_rate_bpm_and_beats(bpm):
    x, times = _click_track(bpm, dur=12.0, sr=audio.SR)
    bed = np.stack([x, x], axis=1).astype(np.float32)
    info = beats.analyse(bed, sr=audio.SR)
    _assert_bpm(info, bpm)
    assert _recall(times, info["beats"]) >= 0.90


def test_double_time_hat_trap_stays_on_true_tempo():
    x, times = _trap_track(bpm=108.0)
    info = beats.analyse(x, sr=SR_A)
    _assert_bpm(info, 108.0)
    assert _recall(times, info["beats"]) >= 0.90


def test_drop_reported_within_quarter_second():
    x, times = _drop_track()
    info = beats.analyse(x, sr=SR_A)
    _assert_bpm(info, 120.0)
    assert any(abs(d - 8.0) <= 0.25 for d in info["drops"]), info["drops"]
    assert any(s["t"] <= 8.0 < s["t"] + 4.0 and s["energy"] > 0.05
               for s in info["sections"][1:]) or info["sections"][-1]["energy"] > 0.05


def test_analyse_fail_soft_on_silence_and_missing_and_corrupt(tmp_path):
    silent = beats.analyse(np.zeros(SR_A * 2), sr=SR_A)
    assert silent["beats"] == [] and silent["messages"]
    assert {"bpm", "beats", "downbeats", "sections", "drops", "duration"} <= set(silent)

    missing = beats.analyse(tmp_path / "nope.mp3")
    assert missing["messages"] and missing["messages"][0]["code"] == "missing_file"

    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"this is not media")
    corrupt = beats.analyse(bad)
    assert corrupt["messages"] and corrupt["beats"] == []


def test_analyse_stereo_array_default_rate_is_music_rate():
    x, _times = _click_track(120.0, dur=8.0, sr=audio.SR)
    bed = np.stack([x, x], axis=1).astype(np.float32)
    info = beats.analyse(bed)  # stereo array, no sr -> 48 kHz default
    assert abs(info["bpm"] - 120.0) / 120.0 <= 0.02


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_analyse_mp3_file_and_mix_accepts_mp3_path(tmp_path):
    x, _ = _click_track(120.0, dur=10.0)
    stereo = np.stack([x, x], axis=1).astype(np.float32)
    wav = audio._write_wav(tmp_path / "click.wav", stereo, SR_A)
    mp3 = tmp_path / "click.mp3"
    subprocess.run([shutil.which("ffmpeg"), "-y", "-v", "error", "-i", str(wav),
                    "-c:a", "libmp3lame", "-b:a", "192k", str(mp3)], check=True)
    info = beats.analyse(mp3)
    assert info["messages"] == []
    assert abs(info["bpm"] - 120.0) / 120.0 <= 0.02
    assert len(info["beats"]) >= 10

    out = audio.mix([{"t": 1.0, "kind": "pop"}], 3.0, tmp_path / "m.wav",
                    music=mp3, music_gain_db=-10)
    mixed, sr = audio.read_wav(out)
    assert sr == audio.SR and len(mixed) == 3 * audio.SR


def _fit_track(tmp_path):
    """30 s at 48 kHz: quiet tone, loud from 10 s (the drop/downbeat anchor)."""
    sr = audio.SR
    t = np.arange(int(30.0 * sr)) / sr
    env = np.where(t < 10.0, 0.05, 0.6)
    tone = np.sin(2 * np.pi * 220 * t) * env
    x = np.stack([tone, tone], axis=1).astype(np.float32)
    x[int(10.0 * sr) : int(10.0 * sr) + 4800] += 0.4
    return audio._write_wav(tmp_path / "track.wav", x, sr)


def _rms(x: np.ndarray, a: float, b: float, sr: int) -> float:
    seg = x[int(a * sr) : int(b * sr)]
    return float(np.sqrt(np.mean(seg.astype(np.float64) ** 2))) if len(seg) else 0.0


@pytest.mark.parametrize("use_drop", [True, False])
def test_fit_music_lands_anchor_on_hit(tmp_path, use_drop):
    wav = _fit_track(tmp_path)
    sr = audio.SR
    info = {
        "bpm": 120.0,
        "beats": [i * 0.5 for i in range(60)],
        "downbeats": [i * 2.0 for i in range(15)],
        "drops": [10.0] if use_drop else [],
        "sections": [{"t": 0.0, "energy": 0.05}, {"t": 10.0, "energy": 0.6}],
        "duration": 30.0,
        "messages": [],
    }
    out = audio.fit_music(wav, 6.0, 3.0, info)
    assert out.shape == (6 * sr, 2) and out.dtype == np.float32
    # anchor (track t=10) must sit at excerpt t=3: quiet before, loud after
    assert _rms(out, 2.5, 2.95, sr) < 0.25 * _rms(out, 3.05, 3.5, sr)
    # 30 ms fade-in, 1.5 s fade-out at the end
    assert out[0, 0] == 0.0 and out[-1, 0] == 0.0
    assert _rms(out, 5.9, 6.0, sr) < 0.1 * _rms(out, 4.4, 4.5, sr)
    # and the excerpt drops straight into mix()
    mixed_wav = audio.mix([], 6.0, tmp_path / "fitmix.wav", music=out, music_gain_db=0.0)
    mixed, msr = audio.read_wav(mixed_wav)
    assert msr == sr and len(mixed) == 6 * sr


def test_fit_music_missing_file_is_silence_not_an_error(tmp_path):
    out = audio.fit_music(tmp_path / "nope.wav", 2.0, 0.5, {})
    assert out.shape == (2 * audio.SR, 2)
    assert float(np.abs(out).max()) == 0.0
