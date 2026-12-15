"""Checks for launch-video sound design (keepframe.launch.audio): licensed-recording mixing and mastering."""

from __future__ import annotations

import shutil
import subprocess

import numpy as np
import pytest

from keepframe.launch import audio

SR = audio.SR


def _peak(x: np.ndarray) -> float:
    return float(np.abs(x).max())


def _burst(tmp_path, name, dur=0.3, freq=220.0, peak_at_end=False):
    """A licensed-recording stand-in: a sine burst WAV on disk."""
    t = np.arange(int(dur * SR)) / SR
    env = np.linspace(0.05, 1.0, len(t)) if peak_at_end else np.ones(len(t))
    x = (0.5 * np.sin(2 * np.pi * freq * t) * env).astype(np.float32)
    return audio._write_wav(tmp_path / name, np.stack([x, x], axis=1), SR)


def _sounds(tmp_path, *kinds):
    return {k: [_burst(tmp_path, f"{k}.wav")] for k in kinds}


def _bed_wav(tmp_path, dur=4.0, freqs=(220.0, 277.0)):
    t = np.arange(int(dur * SR)) / SR
    x = np.zeros((len(t), 2), np.float32)
    for i, f in enumerate(freqs):
        x[:, i % 2] += (0.2 * np.sin(2 * np.pi * f * t)).astype(np.float32)
    return audio._write_wav(tmp_path / "bed.wav", x, SR)


def test_mix_places_an_impact_at_its_time(tmp_path):
    out = audio.mix([{"t": 0.5, "kind": "impact"}], 2.0, tmp_path / "impact.wav", sounds=_sounds(tmp_path, "impact"))
    x, sr = audio.read_wav(out)
    assert sr == SR
    assert len(x) == 2 * SR
    loudest = int(np.argmax(np.abs(x).max(axis=1)))
    assert abs(loudest / sr - 0.5) <= 0.02  # within a frame; ffmpeg decode adds ~12 ms of priming


def test_mix_places_a_riser_by_its_peak(tmp_path):
    riser = _burst(tmp_path, "riser.wav", dur=1.0, peak_at_end=True)
    out = audio.mix([{"t": 2.0, "kind": "riser", "gain_db": 0.0}], 3.0, tmp_path / "r.wav", sounds={"riser": [riser]})
    x, _ = audio.read_wav(out)
    loudest = int(np.argmax(np.abs(x).max(axis=1))) / SR
    assert abs(loudest - 2.0) <= 0.01


def test_mix_pans_hard_left(tmp_path):
    out = audio.mix([{"t": 0.2, "kind": "click", "pan": -1.0}], 0.5, tmp_path / "pan.wav",
                    sounds={"click": [_burst(tmp_path, "click.wav", dur=0.05, freq=1800.0)]})
    x, _ = audio.read_wav(out)
    left = float(np.sum(x[:, 0] ** 2))
    right = float(np.sum(x[:, 1] ** 2))
    assert left > 4.0 * max(right, 1e-12)


def test_mix_writes_24bit_and_output_is_finite(tmp_path):
    events = [
        {"t": 0.0, "kind": "whoosh"},
        {"t": 0.5, "kind": "click", "pan": 0.4},
        {"t": 0.6, "kind": "blip", "gain_db": -6},
    ]
    out = audio.mix(events, 1.5, tmp_path / "m.wav", sounds=_sounds(tmp_path, "whoosh", "click", "blip"))
    x, sr = audio.read_wav(out)
    assert sr == SR and len(x) == int(1.5 * SR)
    assert np.isfinite(x).all()
    assert _peak(x) <= 1.0
    assert abs(float(x[-1].max())) < 1e-6  # silent tail after the last cue


def test_mix_accepts_music_from_a_wav(tmp_path):
    wav = _bed_wav(tmp_path)
    out = audio.mix([{"t": 1.0, "kind": "pop"}], 4.0, tmp_path / "mix.wav",
                    music=wav, music_gain_db=-6, sounds=_sounds(tmp_path, "pop"))
    x, _ = audio.read_wav(out)
    assert len(x) == 4 * SR
    assert np.isfinite(x).all()


def test_wav_24bit_round_trip(tmp_path):
    t = np.arange(int(0.3 * SR)) / SR
    x = np.stack([0.4 * np.sin(2 * np.pi * 330 * t)] * 2, axis=1).astype(np.float32)
    path = audio._write_wav(tmp_path / "x.wav", x, SR, bit_depth=24)
    y, sr = audio.read_wav(path)
    assert sr == SR and y.shape == x.shape
    assert np.abs(y - x).max() < 1e-5


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_mux_masters_to_minus_14_lufs(tmp_path):
    dur = 6.0
    t = np.arange(int(dur * SR)) / SR
    bed = np.stack([0.2 * np.sin(2 * np.pi * 220 * t), 0.2 * np.sin(2 * np.pi * 277 * t)], axis=1).astype(np.float32)
    events = [
        {"t": 0.5, "kind": "impact"},
        {"t": 2.5, "kind": "impact"},
        {"t": 4.5, "kind": "impact"},
        {"t": 1.2, "kind": "whoosh"},
        {"t": 3.2, "kind": "whoosh"},
    ]
    wav = audio.mix(events, dur, tmp_path / "mix.wav", music=bed, music_gain_db=-4,
                    sounds=_sounds(tmp_path, "impact", "whoosh"))
    video = tmp_path / "black.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c=black:s=320x240:r=25:d={dur}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(video),
        ],
        check=True,
    )
    out = audio.mux(video, wav, tmp_path / "launch.mp4")
    assert out.exists() and out.stat().st_size > 1000
    meas = audio.measure_loudness(out)
    assert abs(meas["I"] - (-14.0)) <= 0.5, meas
    assert meas["TP"] <= -1.0, meas


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_mux_peaky_mix_lands_in_spec_after_aac(tmp_path):
    # Synthetic peaky mix (test fixture only): quiet bed, sparse full-scale
    # impulses, so linear gain to -14 LUFS would blow the true-peak ceiling
    # by >10 dB. mux must limit (oversampled) and re-measure the AAC output.
    sr = SR
    dur = 6.0
    n = int(dur * sr)
    t = np.arange(n) / sr
    bed = 0.05 * np.sin(2 * np.pi * 220.0 * t)
    x = np.stack([bed, bed], axis=1)
    for start in (0.5, 2.0, 3.5, 5.0):
        i0 = int(start * sr)
        m = min(n - i0, int(0.3 * sr))
        burst = 0.95 * np.sin(2 * np.pi * 100.0 * np.arange(m) / sr) * np.exp(-np.arange(m) / (0.05 * sr))
        x[i0 : i0 + m] += np.stack([burst, burst], axis=1)
    wav = audio._write_wav(tmp_path / "peaky.wav", x.astype(np.float32), sr)
    before = audio.measure_loudness(wav)
    assert before["TP"] + (-14.0 - before["I"]) > -1.0  # genuinely peak-limited
    video = tmp_path / "black.mp4"
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", f"color=c=black:s=320x240:r=25:d={dur}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(video)],
                   check=True)
    out = audio.mux(video, wav, tmp_path / "peaky.mp4")
    meas = audio.measure_loudness(out)
    assert abs(meas["I"] - (-14.0)) <= 0.5, meas
    assert meas["TP"] <= -1.0, meas


def test_mix_kinds_land_on_per_kind_rms_targets(tmp_path):
    # Each kind at its default gain lands near its RMS target in the event window.
    for kind in ("whoosh", "click", "impact", "pop"):
        dur = 0.3
        out = audio.mix([{"t": 0.5, "kind": kind}], 2.0, tmp_path / f"{kind}.wav", sounds=_sounds(tmp_path, kind))
        x, _ = audio.read_wav(out)
        seg = x[int(0.5 * SR): int((0.5 + dur) * SR)]
        rms_db = 20.0 * float(np.log10(np.sqrt(np.mean(seg.astype(np.float64) ** 2)) + 1e-12))
        assert abs(rms_db - audio.RMS_TARGET_DBFS[kind]) <= 3.5, (kind, rms_db)
