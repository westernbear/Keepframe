"""Checks for the procedural launch-video sound design (keepframe.launch.audio)."""

from __future__ import annotations

import shutil
import subprocess

import numpy as np
import pytest

from keepframe.launch import audio

SR = audio.SR


def _peak(x: np.ndarray) -> float:
    return float(np.abs(x).max())


@pytest.mark.parametrize("kind", audio.KINDS)
def test_kind_is_clean_stereo_float32(kind):
    x = audio.synth(kind, seed=3)
    assert x.dtype == np.float32
    assert x.ndim == 2 and x.shape[1] == 2
    assert len(x) > 0
    assert np.isfinite(x).all()
    # -3 dBFS peak, give or take float32 rounding
    assert _peak(x) == pytest.approx(10.0 ** (-3.0 / 20.0), abs=1e-4)
    # faded edges: exactly zero at the boundary and quiet in the first 0.1 ms
    assert x[0, 0] == 0.0 and x[0, 1] == 0.0
    assert x[-1, 0] == 0.0 and x[-1, 1] == 0.0
    edge = max(1, int(0.0001 * SR))
    assert np.abs(x[:edge]).max() < 0.1
    assert np.abs(x[-edge:]).max() < 0.1
    # no DC offset
    assert abs(float(x.mean())) < 5e-3


@pytest.mark.parametrize(
    "kind,lo,hi",
    [
        ("whoosh", 0.35, 0.70),
        ("swoosh", 0.10, 0.34),
        ("pop", 0.07, 0.09),
        ("click", 0.02, 0.03),
        ("tick", 0.005, 0.03),
        ("type", 0.05, 0.15),
        ("riser", 1.0, 3.0),
        ("impact", 0.8, 2.0),
        ("shimmer", 0.5, 2.0),
        ("blip", 0.10, 0.35),
        ("glitch", 0.20, 0.80),
    ],
)
def test_kind_durations(kind, lo, hi):
    dur = len(audio.synth(kind, seed=1)) / SR
    assert lo <= dur <= hi, f"{kind} lasted {dur:.3f}s"


def test_dur_override_and_seed_repeatability():
    x = audio.synth("whoosh", dur=0.4, seed=5)
    assert len(x) == int(round(0.4 * SR))
    assert np.array_equal(x, audio.synth("whoosh", dur=0.4, seed=5))
    assert not np.array_equal(x, audio.synth("whoosh", dur=0.4, seed=6))


def test_riser_climbs_and_ends_on_its_peak():
    x = audio.synth("riser", seed=5)
    mono = np.abs(x).max(axis=1)
    peak_at = int(np.argmax(mono)) / SR
    dur = len(x) / SR
    assert peak_at > dur - 0.05, f"riser peaks at {peak_at:.3f}s of {dur:.3f}s"
    first = float(np.sqrt(np.mean(mono[: len(mono) // 4] ** 2)))
    last = float(np.sqrt(np.mean(mono[-len(mono) // 4 :] ** 2)))
    assert last > 3.0 * first


def test_typing_length_tracks_keys_and_cps():
    short = audio.typing(6, cps=12, seed=2)
    long = audio.typing(20, cps=12, seed=2)
    assert len(long) > len(short)
    # 20 keys at 12 cps is 1.67 s of typing plus one keystroke of tail
    assert 1.3 <= len(long) / SR <= 2.1
    assert short.dtype == np.float32 and short.shape[1] == 2
    assert _peak(long) <= 1.0


def test_mix_places_an_impact_at_its_time(tmp_path):
    out = audio.mix([{"t": 0.5, "kind": "impact"}], 2.0, tmp_path / "impact.wav")
    x, sr = audio.read_wav(out)
    assert sr == SR
    assert len(x) == 2 * SR
    loudest = int(np.argmax(np.abs(x).max(axis=1)))
    assert abs(loudest / sr - 0.5) <= 0.005


def test_mix_places_a_riser_by_its_peak(tmp_path):
    y = audio.synth("riser", seed=4)
    peak_error = (len(y) - int(np.argmax(np.abs(y).max(axis=1)))) / SR
    out = audio.mix([{"t": 2.0, "kind": "riser", "gain_db": 0.0}], 3.0, tmp_path / "r.wav")
    x, _ = audio.read_wav(out)
    loudest = int(np.argmax(np.abs(x).max(axis=1))) / SR
    assert abs(loudest - 2.0) <= 0.005 + peak_error


def test_mix_pans_hard_left(tmp_path):
    out = audio.mix([{"t": 0.2, "kind": "click", "pan": -1.0}], 0.5, tmp_path / "pan.wav")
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
    out = audio.mix(events, 1.5, tmp_path / "m.wav")
    x, sr = audio.read_wav(out)
    assert sr == SR and len(x) == int(1.5 * SR)
    assert np.isfinite(x).all()
    assert _peak(x) <= 1.0
    assert abs(float(x[0].max())) < 1e-6 and abs(float(x[-1].max())) < 1e-6


def test_music_length_beat_grid_and_stereo():
    bpm, dur = 120.0, 8.0
    m = audio.music(bpm, dur, seed=1)
    assert m.dtype == np.float32
    assert m.shape == (int(dur * SR), 2)
    assert np.isfinite(m).all()
    assert _peak(m) <= 1.0
    beats = audio.music_beats(bpm, dur)
    assert np.allclose(np.diff(beats), 60.0 / bpm)
    assert beats[0] == 0.0
    assert beats[-1] < dur <= beats[-1] + 60.0 / bpm
    # the bed is genuinely stereo, not a duplicated mono track
    assert float(np.abs(m[:, 0] - m[:, 1]).mean()) > 1e-3
    # and it is audible across the arrangement, outro tail included
    blocks = np.array_split(np.abs(m).max(axis=1), 8)
    assert all(float(np.sqrt(np.mean(b**2))) > 1e-3 for b in blocks)


def test_music_seed_changes_the_bed():
    a = audio.music(120, 4.0, seed=1)
    b = audio.music(120, 4.0, seed=2)
    assert not np.array_equal(a, b)


def test_mix_accepts_music_from_a_wav(tmp_path):
    m = audio.music(120, 4.0, seed=1)
    wav = audio._write_wav(tmp_path / "bed.wav", m, SR)
    out = audio.mix([{"t": 1.0, "kind": "pop"}], 4.0, tmp_path / "mix.wav",
                    music=wav, music_gain_db=-6)
    x, _ = audio.read_wav(out)
    assert len(x) == 4 * SR
    assert np.isfinite(x).all()


def test_wav_24bit_round_trip(tmp_path):
    x = audio.synth("pop", seed=9)
    path = audio._write_wav(tmp_path / "x.wav", x, SR, bit_depth=24)
    y, sr = audio.read_wav(path)
    assert sr == SR and y.shape == x.shape
    assert np.abs(y - x).max() < 1e-5


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_mux_masters_to_minus_14_lufs(tmp_path):
    dur = 6.0
    bed = audio.music(120, dur, seed=3)
    events = [
        {"t": 0.5, "kind": "impact"},
        {"t": 2.5, "kind": "impact"},
        {"t": 4.5, "kind": "impact"},
        {"t": 1.2, "kind": "whoosh"},
        {"t": 3.2, "kind": "whoosh"},
    ]
    wav = audio.mix(events, dur, tmp_path / "mix.wav", music=bed, music_gain_db=-4)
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
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", f"color=c=black:s=320x240:r=25:d={dur}",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(video)],
        check=True,
    )
    out = audio.mux(video, wav, tmp_path / "peaky.mp4")
    meas = audio.measure_loudness(out)
    assert abs(meas["I"] - (-14.0)) <= 0.5, meas
    assert meas["TP"] <= -1.0, meas


def test_mix_synth_kinds_share_per_kind_rms_targets(tmp_path):
    # Consistency (sounds-mode RMS targets also govern the legacy synth path):
    # each kind at its default gain lands near its RMS target in the event window.
    for kind in ("whoosh", "click", "impact", "pop"):
        dur = len(audio.synth(kind, seed=3)) / SR
        out = audio.mix([{"t": 0.5, "kind": kind}], 2.0, tmp_path / f"{kind}.wav")
        x, _ = audio.read_wav(out)
        seg = x[int(0.5 * SR): int((0.5 + dur) * SR)]
        rms_db = 20.0 * float(np.log10(np.sqrt(np.mean(seg.astype(np.float64) ** 2)) + 1e-12))
        assert abs(rms_db - audio.RMS_TARGET_DBFS[kind]) <= 3.5, (kind, rms_db)
