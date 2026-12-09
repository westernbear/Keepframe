"""Sound design for generated launch videos.

**The pipeline does not use synthesis.**  By user decision (2026-12-09),
background music and SFX in a published launch video must be real
recordings found on the web under licences that allow commercial use —
see ``keepframe.launch.sounds`` (Freesound / Kenney / Incompetech, CC0 and
CC BY only, with a per-sound licence manifest and credits).  ``mix(...,
sounds={kind: [Sound-or-path, ...]}, music=<file via fit_music>)`` places
those recordings: ffmpeg-decoded, leading silence trimmed, onset-aligned
(risers by their peak), loudness-matched per kind, variants cycled for
repeated cues; events with no licensed sound are skipped and reported in
``messages``.  Music enters only as a file path (excerpted with
``fit_music``).

``synth``/``music`` below are kept **only for tests and the offline demo**
(``python -m keepframe.launch.audio --demo DIR``): ``mix`` falls back to
them only when ``sounds`` is omitted entirely, and never calls them when
``sounds`` is given.  Sounds are stereo float32, DC-free, faded at both
edges and peak-normalised to -3 dBFS; ``mix`` places them on the timeline,
ducks the music under them, soft-limits the sum and writes a WAV.  ``mux``
masters that to -14 LUFS / -1 dBTP and muxes it into the video: linear
loudnorm when the mix is not peak-limited, otherwise gain plus an
oversampled look-ahead limiter, then a closed loop that encodes to AAC,
measures the AAC result and applies residual gain/limiting until the
encoded file itself is in spec.

Mix craft (pro-craft rules 11/12): SFX are onset-spotted on their event
time (risers by peak, within +-1 frame); cue density is thinned to about
2 cues/s (quietest, lowest-priority overlapping cues dropped first;
transitions/clicks/impacts kept; runs of type/tick keystrokes count as
one rhythmic cue); music is ducked 8 dB under SFX (20 ms attack,
500 ms release), swells +3 dB into the final logo impact and fades out
over the final logo hold; SFX are gentle-high-passed at 80 Hz except
impacts; per-kind RMS targets keep loudness consistent within a kind.

Levels: ``synth`` peaks at -3 dBFS; legacy ``mix`` adds each event's
``gain_db`` (default per kind, below).  In sounds mode each recording is
RMS-matched to its kind target (``RMS_TARGET_DBFS``) and the event's
``gain_db`` applies as an offset on top.  ``intensity`` is timbral
(brightness / decay / pressure), not level, and is ignored in sounds mode.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
from scipy import signal

SR = 48000
KINDS = (
    "whoosh",
    "swoosh",
    "pop",
    "click",
    "tick",
    "type",
    "riser",
    "impact",
    "shimmer",
    "blip",
    "glitch",
)

# SFX sit on a -3 dBFS peak; these offsets make the set feel balanced, so a
# composition can ask for gain_db=0 and still get a sensible mix.
DEFAULT_GAIN_DB = {
    "impact": 0.0,
    "whoosh": -5.0,
    "swoosh": -6.0,
    "riser": -3.0,
    "pop": -6.0,
    "click": -10.0,
    "tick": -14.0,
    "type": -11.0,
    "shimmer": -8.0,
    "blip": -8.0,
    "glitch": -7.0,
}

# Per-kind RMS targets (dBFS) for real recordings in sounds mode: each file
# is loudness-matched to its kind target, then the event gain_db offsets it.
RMS_TARGET_DBFS = {
    "impact": -15.0,
    "riser": -19.0,
    "whoosh": -21.0,
    "swoosh": -21.0,
    "pop": -21.0,
    "glitch": -23.0,
    "type": -25.0,
    "shimmer": -25.0,
    "blip": -25.0,
    "click": -27.0,
    "tick": -31.0,
}

#: messages from the most recent sounds-mode mix (skipped events etc.);
#: callers may instead pass their own list as ``mix(..., messages=[])``.
last_mix_messages: list[dict] = []

# Mix-craft constants (pro-craft.md rules 11/12).
DUCK_DB = -8.0                 # music under SFX (spec 6-10 dB)
_DUCK_ATTACK_S = 0.020         # 10-30 ms
_DUCK_RELEASE_S = 0.5          # 300-800 ms
_SFX_HIGHPASS_HZ = 80.0        # gentle, all kinds except impact
_CUES_PER_SECOND = 2.0         # ~2 SFX/s; type/tick runs count as one cue
_BURST_KINDS = {"type", "tick"}
# Keep transitions, clicks and impacts when cues must be dropped.
_CUE_PRIORITY = {
    "impact": 100, "whoosh": 90, "swoosh": 90, "click": 90, "riser": 80,
    "pop": 60, "blip": 50, "shimmer": 40, "glitch": 40, "tick": 30, "type": 30,
}

_PEAK_DB = -3.0
_PEAK = 10.0 ** (_PEAK_DB / 20.0)
_COMBS = (0.0297, 0.0371, 0.0411, 0.0437)
_ALLPASS = (0.0050, 0.0017)


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #


def _n(dur: float, sr: int) -> int:
    return max(1, int(round(float(dur) * sr)))


def _t(n: int, sr: int) -> np.ndarray:
    return np.arange(n, dtype=np.float64) / float(sr)


def _smoothstep(u: np.ndarray) -> np.ndarray:
    u = np.clip(u, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def _db(x: float) -> float:
    return 10.0 ** (x / 20.0)


def _sos(kind: str, freq, sr: int, order: int = 2):
    nyq = sr / 2.0
    if np.isscalar(freq):
        freq = float(freq) / nyq
    else:
        freq = [float(f) / nyq for f in freq]
    return signal.butter(order, freq, btype=kind, output="sos")


def _add(buf: np.ndarray, start_s: float, sig: np.ndarray, sr: int, gain: float = 1.0) -> None:
    """Add ``sig`` into ``buf`` at ``start_s`` seconds, clipping at both ends."""
    i = int(round(start_s * sr))
    if i >= len(buf) or i + len(sig) <= 0:
        return
    a = max(0, i)
    b = min(len(buf), i + len(sig))
    buf[a:b] += sig[a - i : b - i] * gain


def _fit(x: np.ndarray, n: int) -> np.ndarray:
    if len(x) == n:
        return x
    if len(x) > n:
        return x[:n]
    return np.pad(x, ((0, n - len(x)), (0, 0)))


def _finalize(x: np.ndarray, sr: int, fade_in: float = 0.0015, fade_out: float = 0.004) -> np.ndarray:
    """DC-free, faded at both edges, peak at -3 dBFS, stereo float32."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    x = x - x.mean(axis=0, keepdims=True)
    x = signal.sosfilt(_sos("highpass", 22.0, sr), x, axis=0)
    n = len(x)
    a = min(n, max(1, int(fade_in * sr)))
    b = min(n, max(1, int(fade_out * sr)))
    x[:a] *= np.sin(0.5 * np.pi * np.linspace(0.0, 1.0, a))[:, None] ** 2
    x[-b:] *= np.sin(0.5 * np.pi * np.linspace(1.0, 0.0, b))[:, None] ** 2
    x[0] = 0.0
    x[-1] = 0.0
    m = float(np.max(np.abs(x)))
    if m > 0:
        x *= _PEAK / m
    return x.astype(np.float32)


# --------------------------------------------------------------------------- #
# time-varying filtering and space
# --------------------------------------------------------------------------- #


def _frames(x: np.ndarray, n_fft: int, hop: int):
    win = np.hanning(n_fft + 1)[:-1]
    pad = np.pad(x, (n_fft // 2, n_fft // 2), mode="reflect")
    if len(pad) < n_fft:
        pad = np.pad(pad, (0, n_fft - len(pad)))
    nf = 1 + (len(pad) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(nf)[:, None]
    return np.fft.rfft(pad[idx] * win, axis=1), win, nf


def _overlap_add(X: np.ndarray, win: np.ndarray, hop: int, length: int) -> np.ndarray:
    n_fft = len(win)
    frames = np.fft.irfft(X, n=n_fft, axis=1) * win
    out = np.zeros((len(X) - 1) * hop + n_fft)
    wsum = np.zeros_like(out)
    for i, fr in enumerate(frames):
        out[i * hop : i * hop + n_fft] += fr
        wsum[i * hop : i * hop + n_fft] += win * win
    out /= np.maximum(wsum, 1e-9)
    return out[n_fft // 2 : n_fft // 2 + length]


def _band_gain(freqs: np.ndarray, fc: float, oct_width: float) -> np.ndarray:
    lf = np.log2(np.maximum(freqs, 1.0))
    return np.exp(-0.5 * ((lf - np.log2(max(fc, 1.0))) / max(oct_width, 0.05)) ** 2) * (
        freqs / (freqs + 35.0)
    )


def _shaped_noise(n: int, sr: int, fc_frames: np.ndarray, width_frames: np.ndarray, rng) -> np.ndarray:
    """White noise through a band whose centre/width move per STFT frame."""
    n_fft, hop = 1024, 256
    x = rng.standard_normal(n)
    X, win, nf = _frames(x, n_fft, hop)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    g = np.empty((nf, freqs.size))
    for i in range(nf):
        g[i] = _band_gain(freqs, fc_frames[min(i, len(fc_frames) - 1)], width_frames[min(i, len(width_frames) - 1)])
    return _overlap_add(X * g, win, hop, n)


def _comb(x: np.ndarray, delay: int, g: float, max_taps: int = 400) -> np.ndarray:
    """y[n] = x[n] + g*y[n-delay], as repeated shifted adds (fast, exact)."""
    y = x.copy()
    if delay <= 0 or g <= 0:
        return y
    shift = delay
    k = 1
    while shift < len(x) and k <= max_taps:
        y[shift:] += (g**k) * x[: len(x) - shift]
        shift += delay
        k += 1
    return y


def _reverb(x: np.ndarray, sr: int, decay: float = 0.5, mix: float = 0.3,
            predelay: float = 0.012) -> np.ndarray:
    """Schroeder reverb: 4 feedback combs + 2 allpasses per channel."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    n = len(x)
    out = np.zeros_like(x)
    d = min(n, int(predelay * sr))
    for ch in range(x.shape[1]):
        src = x[:, ch]
        y = np.concatenate([np.zeros(d), src])[:n]
        wet = np.zeros(n)
        for dt in _COMBS:
            delay = max(1, int((dt + 0.0009 * ch) * sr))
            g = 10.0 ** (-3.0 * delay / (decay * sr))
            wet += _comb(y, delay, g)
        wet /= len(_COMBS)
        for dt in _ALLPASS:
            delay = max(1, int(dt * sr))
            a = np.zeros(delay + 1)
            b = np.zeros(delay + 1)
            b[0], b[delay] = -0.5, 1.0
            a[0], a[delay] = 1.0, -0.5
            wet = signal.lfilter(b, a, wet)
        wet = signal.lfilter([0.30], [1.0, -0.70], wet)  # damp the highs
        out[:, ch] = src * (1.0 - mix) + wet * mix
    return out


# --------------------------------------------------------------------------- #
# SFX generators (raw, unnormalised; `synth` finalises)
# --------------------------------------------------------------------------- #


def _whoosh(sr: int, rng, intensity: float, dur: float | None, bright: bool = False) -> np.ndarray:
    if dur is None:
        dur = 0.18 + 0.12 * rng.random() if bright else 0.35 + 0.35 * rng.random()
    elif bright:
        dur = min(float(dur), 0.34)
    n = _n(dur, sr)
    u = np.arange(n) / float(n)

    f0, f1 = (500.0, 9000.0) if bright else (300.0, 4000.0)
    knee = 0.45 if bright else 0.55

    def sweep(uu: np.ndarray) -> np.ndarray:
        up = np.clip(uu / knee, 0.0, 1.0)
        down = np.clip((uu - knee) / (1.0 - knee), 0.0, 1.0)
        return np.where(uu <= knee, np.sin(0.5 * np.pi * up), np.cos(0.5 * np.pi * down))

    w = sweep(u)
    fc = f0 * (f1 / f0) ** w

    hop = 256
    uf = np.minimum(np.arange(max(1, n // hop + 2)) * hop / n, 1.0)
    wf = sweep(uf)
    fcf = f0 * (f1 / f0) ** wf
    width = (0.95 - 0.45 * wf) * (1.0 - 0.12 * intensity)
    L = _shaped_noise(n, sr, fcf, width, rng)
    R = _shaped_noise(n, sr, fcf * 1.045, width, rng)

    expo = 1.9 if bright else 1.5 - 0.2 * intensity
    env = np.sin(np.pi * u**1.25) ** expo
    pan = -0.72 * np.cos(np.pi * u) * (0.7 + 0.3 * intensity)
    th = (pan + 1.0) * np.pi / 4.0
    gl = np.cos(th)[:, None]
    gr = np.sin(th)[:, None]
    st = np.concatenate([L[:, None] * gl, R[:, None] * gr], axis=1)
    m = np.maximum(gl[:, 0], gr[:, 0])[:, None]
    st = st / np.maximum(m, 1e-6)
    return st * env[:, None]


def _pop(sr: int, rng, intensity: float) -> np.ndarray:
    dur = 0.08
    n = _n(dur, sr)
    t = _t(n, sr)
    u = t / dur
    f = 600.0 * (180.0 / 600.0) ** (u**0.55)
    ph = 2.0 * np.pi * np.cumsum(f) / sr
    env = np.minimum(1.0, t / 0.0015) * np.exp(-t / (0.024 + 0.008 * intensity))
    body = np.sin(ph) * env + 0.22 * np.sin(2.0 * ph) * env**2

    k = _n(0.004, sr)
    tn = rng.standard_normal(k) * np.exp(-_t(k, sr) / 0.0012)
    tn = signal.sosfilt(_sos("highpass", 2200.0, sr), tn)
    click = np.zeros(n)
    click[:k] = tn / max(1e-9, np.max(np.abs(tn))) * 0.4

    thump = np.sin(2.0 * np.pi * 95.0 * t) * np.exp(-t / 0.022) * 0.25
    x = body * 0.9 + click + thump
    return np.stack([x, np.concatenate([np.zeros(1), x[:-1]]) * 0.98], axis=1)


def _click(sr: int, rng, intensity: float) -> np.ndarray:
    dur = 0.025
    n = _n(dur, sr)
    t = _t(n, sr)
    k = _n(0.004, sr)
    tn = rng.standard_normal(k) * np.exp(-_t(k, sr) / 0.0011)
    tn = signal.sosfilt(_sos("bandpass", [2000.0, 5600.0], sr), tn)
    noise = np.zeros(n)
    noise[:k] = tn / max(1e-9, np.max(np.abs(tn)))
    tick = np.sin(2.0 * np.pi * 3500.0 * t) * np.exp(-t / 0.0035)
    body = np.sin(2.0 * np.pi * 1400.0 * t) * np.exp(-t / 0.006) * 0.3
    x = noise * 0.9 + tick * 0.8 + body
    th = (0.15 * intensity + 1.0) * np.pi / 4.0
    return np.stack([x * np.cos(th), x * np.sin(th)], axis=1)


def _tick(sr: int, rng, intensity: float) -> np.ndarray:
    dur = 0.012 + 0.008 * rng.random()
    n = _n(dur, sr)
    t = _t(n, sr)
    s = (
        np.sin(2.0 * np.pi * (4000.0 + 400.0 * rng.random()) * t) * np.exp(-t / 0.0032)
        + 0.4 * np.sin(2.0 * np.pi * 6300.0 * t) * np.exp(-t / 0.0018)
    )
    k = _n(0.0015, sr)
    tn = rng.standard_normal(k) * np.exp(-_t(k, sr) / 0.0004)
    tn = signal.sosfilt(_sos("highpass", 5000.0, sr), tn)
    noise = np.zeros(n)
    noise[:k] = tn / max(1e-9, np.max(np.abs(tn))) * 0.35
    x = s + noise
    return np.stack([x, x], axis=1)


def _keystroke(sr: int, rng, intensity: float) -> np.ndarray:
    dur = 0.09
    n = _n(dur, sr)
    t = _t(n, sr)
    # press: bright noise tick
    k = _n(0.004, sr)
    tn = rng.standard_normal(k) * np.exp(-_t(k, sr) / 0.0009)
    tn = signal.sosfilt(_sos("bandpass", [1400.0, 4800.0], sr), tn)
    press = np.zeros(n)
    press[:k] = tn / max(1e-9, np.max(np.abs(tn)))
    # body: a low thock with a little pitch drop
    f = 175.0 * (120.0 / 175.0) ** (np.clip(t / 0.03, 0, 1) ** 0.6)
    thock = np.sin(2.0 * np.pi * np.cumsum(f) / sr) * np.exp(-t / (0.018 + 0.006 * intensity))
    # release: quieter second tick
    rel = np.zeros(n)
    i = _n(0.032 + 0.012 * rng.random(), sr)
    k2 = min(_n(0.003, sr), n - i)
    if k2 > 0:
        rn = rng.standard_normal(k2) * np.exp(-_t(k2, sr) / 0.0008)
        rn = signal.sosfilt(_sos("bandpass", [2200.0, 6000.0], sr), rn)
        rel[i : i + k2] = rn / max(1e-9, np.max(np.abs(rn))) * 0.3
    x = press * 0.75 + thock * 0.55 + rel
    th = (0.2 * (rng.random() - 0.5) + 1.0) * np.pi / 4.0
    return np.stack([x * np.cos(th), x * np.sin(th)], axis=1)


def typing(n_keys: int = 8, cps: float = 8.0, sr: int = SR, seed: int = 0,
           intensity: float = 1.0) -> np.ndarray:
    """A burst of keystrokes at ``cps`` with human jitter."""
    n_keys = max(1, int(n_keys))
    cps = max(1.0, float(cps))
    rng = np.random.default_rng(seed)
    gaps = (1.0 / cps) * (0.72 + 0.56 * rng.random(n_keys))
    starts = np.concatenate([[0.0], np.cumsum(gaps)[:-1]])
    total = float(starts[-1]) + 0.11
    buf = np.zeros((_n(total, sr), 2))
    for i, st in enumerate(starts):
        y = _keystroke(sr, np.random.default_rng(seed * 131 + i + 1), intensity)
        gain = 0.55 + 0.45 * rng.random()
        th = ((rng.random() - 0.5) * 0.5 + 1.0) * np.pi / 4.0
        i0 = int(round(st * sr))
        m = min(len(buf) - i0, len(y))
        if m > 0:
            buf[i0 : i0 + m] += y[:m] * gain * np.array([np.cos(th), np.sin(th)])
    return _finalize(buf, sr)


def _riser(sr: int, rng, intensity: float, dur: float | None) -> np.ndarray:
    if dur is None:
        dur = 1.3 + 0.7 * rng.random()
    dur = float(np.clip(dur, 0.25, 6.0))
    n = _n(dur, sr)
    u = np.arange(n) / float(n)

    hop = 256
    uf = np.minimum(np.arange(max(1, n // hop + 2)) * hop / n, 1.0)
    fc = 180.0 * (40.0) ** (uf**1.6)
    width = 0.9 - 0.45 * uf
    noise = _shaped_noise(n, sr, fc, width, rng)
    noise_r = _shaped_noise(n, sr, fc * 1.06, width, rng)

    f = 55.0 * 2.0 ** (u * 4.0)
    ph = 2.0 * np.pi * np.cumsum(f) / sr
    saw = np.zeros(n)
    for h in range(1, 17):
        saw += np.sin(h * ph) / h
    saw *= 0.5

    env_n = u ** (2.0 - 0.3 * intensity)
    env_t = u ** (2.4 - 0.3 * intensity)
    th = 0.18 * np.sin(np.pi * u)
    gl = np.cos((th + 1.0) * np.pi / 4.0)
    gr = np.sin((th + 1.0) * np.pi / 4.0)
    L = noise * env_n * gl + saw * env_t * 0.9
    R = noise_r * env_n * gr + saw * env_t * 0.9
    return np.stack([L, R], axis=1)


def _impact(sr: int, rng, intensity: float) -> np.ndarray:
    dur = 1.0 + 0.3 * intensity
    n = _n(dur, sr)
    t = _t(n, sr)
    f = 45.0 + 18.0 * np.exp(-t / 0.085)
    ph = 2.0 * np.pi * np.cumsum(f) / sr
    sub = np.sin(ph) * np.minimum(1.0, t / 0.0025) * np.exp(-t / (0.34 + 0.12 * intensity))
    body = np.sin(2.0 * np.pi * 88.0 * t) * np.minimum(1.0, t / 0.002) * np.exp(-t / 0.09)

    tn = rng.standard_normal(n)
    tn = signal.sosfilt(_sos("bandpass", [120.0, 4200.0], sr), tn)
    env = np.minimum(1.0, t / 0.0008) * np.exp(-t / 0.011)
    smack = tn * env

    x = sub * 0.8 + body * 0.28 + smack * 0.95
    hp = signal.sosfilt(_sos("highpass", 160.0, sr), x)
    wet = _reverb(hp, sr, decay=0.6, mix=1.0, predelay=0.018)
    return np.stack([x, x], axis=1) + wet * 0.4


def _shimmer(sr: int, rng, intensity: float) -> np.ndarray:
    dur = 1.0 + 0.5 * rng.random()
    n = _n(dur, sr)
    t = _t(n, sr)
    lo = np.zeros(n)
    hi = np.zeros(n)
    semis = [0, 3, 7, 10, 12, 15, 19, 22, 24, 27, 31]
    rng.shuffle(semis)
    for i, semi in enumerate(semis[:10]):
        f = 1760.0 * 2.0 ** (semi / 12.0) * (1.0 + (rng.random() - 0.5) * 0.005)
        st = i * 0.010 + rng.random() * 0.035
        decay = 0.30 + 0.45 * rng.random()
        e = np.where(t >= st, np.exp(-np.maximum(t - st, 0.0) / decay), 0.0)
        e *= np.minimum(1.0, np.maximum(t - st, 0.0) / 0.004)
        s = np.sin(2.0 * np.pi * f * t + rng.random() * 6.283)
        pan = 0.8 * (rng.random() * 2.0 - 1.0)
        th = (pan + 1.0) * np.pi / 4.0
        lo += s * e * np.cos(th)
        hi += s * e * np.sin(th)

    spark = signal.sosfilt(_sos("highpass", 6500.0, sr), rng.standard_normal(n))
    spark *= np.exp(-t / (0.35 + 0.2 * rng.random())) * np.minimum(1.0, t / 0.01)
    spark *= 0.25
    th = 0.6
    lo += spark * np.cos(th)
    hi += spark * np.sin(th)
    return np.stack([lo, hi], axis=1)


def _blip(sr: int, rng, intensity: float) -> np.ndarray:
    dur = 0.24
    n = _n(dur, sr)
    t = _t(n, sr)
    x = np.zeros(n)

    def tone(f: float, start: float, length: float, gain: float) -> None:
        i = _n(start, sr)
        m = min(n - i, _n(length, sr))
        if m <= 0:
            return
        tt = _t(m, sr)
        e = np.minimum(1.0, tt / 0.003) * np.exp(-tt / 0.055)
        s = np.sin(2.0 * np.pi * f * tt) + 0.28 * np.sin(2.0 * np.pi * 2.0 * f * tt)
        x[i : i + m] += s * e * gain

    tone(1046.5, 0.0, 0.10, 0.7)
    tone(1568.0, 0.075, 0.17, 0.9)
    x = signal.sosfilt(_sos("highpass", 300.0, sr), x)
    pan = 0.25
    th = (pan + 1.0) * np.pi / 4.0
    return np.stack([x * np.cos(th), x * np.sin(th)], axis=1)


def _glitch(sr: int, rng, intensity: float) -> np.ndarray:
    n = _n(0.42, sr)
    t = _t(n, sr)
    base = signal.sawtooth(2.0 * np.pi * 220.0 * t) * 0.6 + rng.standard_normal(n) * 0.4
    base = signal.sosfilt(_sos("lowpass", 5200.0, sr), base)
    q = 2.0 ** (4.0 - intensity)
    base = np.round(base * q) / q
    hold = 5
    base = np.repeat(base[::hold], hold)[:n]

    out = np.zeros(n)
    pos = 0
    chunk = _n(0.022, sr)
    while pos < n:
        src = int(rng.integers(0, max(1, n - chunk)))
        reps = int(rng.integers(2, 5))
        for _ in range(reps):
            if pos >= n:
                break
            m = min(chunk, n - pos)
            seg = base[src : src + m].copy() * (0.5 + 0.5 * rng.random())
            a = min(m, max(1, int(0.001 * sr)))
            seg[:a] *= np.linspace(0.0, 1.0, a)
            seg[-a:] *= np.linspace(1.0, 0.0, a)
            out[pos : pos + m] = seg
            pos += m
        pos += int((0.001 + 0.006 * rng.random()) * sr)

    delay = _n(0.002, sr)
    right = np.concatenate([np.zeros(delay), out[:-delay]]) if delay else out
    return np.stack([out, right], axis=1)


_GENERATORS = {
    "whoosh": lambda sr, rng, i, d: _whoosh(sr, rng, i, d),
    "swoosh": lambda sr, rng, i, d: _whoosh(sr, rng, i, d, bright=True),
    "pop": lambda sr, rng, i, d: _pop(sr, rng, i),
    "click": lambda sr, rng, i, d: _click(sr, rng, i),
    "tick": lambda sr, rng, i, d: _tick(sr, rng, i),
    "type": lambda sr, rng, i, d: _keystroke(sr, rng, i),
    "riser": lambda sr, rng, i, d: _riser(sr, rng, i, d),
    "impact": lambda sr, rng, i, d: _impact(sr, rng, i),
    "shimmer": lambda sr, rng, i, d: _shimmer(sr, rng, i),
    "blip": lambda sr, rng, i, d: _blip(sr, rng, i),
    "glitch": lambda sr, rng, i, d: _glitch(sr, rng, i),
}


def synth(kind: str, sr: int = SR, dur: float | None = None, seed: int = 0,
          intensity: float = 1.0) -> np.ndarray:
    """One sound effect: stereo float32, peak -3 dBFS, no DC, faded edges.

    ``dur`` overrides the kind's natural length (seconds); ``intensity`` (0..2)
    biases brightness, decay and pressure.  ``seed`` makes it repeatable.
    """
    kind = str(kind).lower()
    if kind not in _GENERATORS:
        raise ValueError(f"unknown sound kind {kind!r}; expected one of {', '.join(KINDS)}")
    rng = np.random.default_rng(int(seed))
    x = _GENERATORS[kind](sr, rng, float(intensity), dur)
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    if dur is not None:
        x = _fit(x, _n(dur, sr))
    return _finalize(x, sr)


# --------------------------------------------------------------------------- #
# music
# --------------------------------------------------------------------------- #

_NOTES = {
    "C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5,
    "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11,
}

_PROGRESSIONS = {
    # i - VI - III - VII : roots (semitones over the tonic) and chord qualities
    "minor": ([0, 8, 3, 10], [(0, 3, 7), (0, 4, 7), (0, 4, 7), (0, 4, 7)]),
    "major": ([0, 9, 4, 10], [(0, 4, 7), (0, 3, 7), (0, 3, 7), (0, 4, 7)]),
}


def _parse_key(key: str) -> tuple[int, str]:
    parts = str(key).strip().replace("-", " ").split()
    tonic = parts[0].upper() if parts else "A"
    tonic = tonic.replace("♭", "B").replace("♯", "#")
    mode = "minor"
    if len(parts) > 1:
        mode = "major" if parts[1].lower().startswith("maj") else "minor"
    midi = _NOTES.get(tonic, 9)
    return midi, mode


def _midi_freq(m: int) -> float:
    return 440.0 * 2.0 ** ((m - 69) / 12.0)


def music_beats(bpm: float, dur: float) -> np.ndarray:
    """Beat onsets in seconds for a bed of ``dur`` seconds at ``bpm``."""
    if bpm <= 0:
        raise ValueError("bpm must be positive")
    return np.arange(0.0, float(dur), 60.0 / float(bpm), dtype=np.float64)


def _pad_segment(freqs: Sequence[float], n: int, sr: int, rng) -> np.ndarray:
    t = _t(n, sr)
    left = np.zeros(n)
    right = np.zeros(n)
    for f in freqs:
        pl = rng.random() * 2.0 * np.pi
        pr = rng.random() * 2.0 * np.pi
        left += signal.sawtooth(2.0 * np.pi * (f * 0.9975) * t + pl)
        right += signal.sawtooth(2.0 * np.pi * (f * 1.0025) * t + pr)
    att = np.sin(0.5 * np.pi * np.minimum(t / 0.09, 1.0)) ** 2
    rel = np.sin(0.5 * np.pi * np.minimum((t[-1] - t) / 0.22, 1.0)) ** 2
    e = att * rel
    k = 0.3 / max(1, len(freqs))
    return np.stack([left * e * k, right * e * k], axis=1)


def _kick(sr: int, rng) -> np.ndarray:
    n = _n(0.42, sr)
    t = _t(n, sr)
    f = 47.0 + 90.0 * np.exp(-t / 0.028)
    ph = 2.0 * np.pi * np.cumsum(f) / sr
    body = np.sin(ph) * np.minimum(1.0, t / 0.0015) * np.exp(-t / 0.16)
    click = rng.standard_normal(n) * np.exp(-t / 0.0015)
    click = signal.sosfilt(_sos("highpass", 1500.0, sr), click) * 0.22
    x = body + click
    return np.stack([x, x], axis=1)


def _hat(sr: int, rng, open_: bool = False) -> np.ndarray:
    dur = 0.12 if open_ else 0.06
    n = _n(dur, sr)
    t = _t(n, sr)
    x = rng.standard_normal(n)
    x = signal.sosfilt(_sos("highpass", 7000.0, sr, order=4), x)
    e = np.minimum(1.0, t / 0.0005) * np.exp(-t / (0.035 if open_ else 0.014))
    return np.stack([x * e, x * e], axis=1) * 0.055


def _bass(f: float, dur: float, sr: int) -> np.ndarray:
    n = _n(dur, sr)
    t = _t(n, sr)
    e = np.minimum(1.0, t / 0.006) * np.minimum(1.0, np.maximum(dur - t, 0.0) / 0.02)
    e *= np.exp(-t / (0.4 * dur))
    x = (
        np.sin(2.0 * np.pi * f * t)
        + 0.32 * np.sin(2.0 * np.pi * 2.0 * f * t)
        + 0.10 * np.sin(2.0 * np.pi * 3.0 * f * t)
    )
    x = signal.sosfilt(_sos("lowpass", 420.0, sr), x * e)
    return np.stack([x, x], axis=1)


def _pluck(f: float, dur: float, sr: int, rng) -> np.ndarray:
    n = _n(dur, sr)
    t = _t(n, sr)
    ph = 2.0 * np.pi * f * t + rng.random() * 6.283
    x = signal.sawtooth(ph) * np.exp(-t / (dur * 0.35)) * np.minimum(1.0, t / 0.002)
    x = signal.sosfilt(_sos("bandpass", [500.0, 6500.0], sr), x) * 0.6
    pan = 0.55 * (rng.random() * 2.0 - 1.0)
    th = (pan + 1.0) * np.pi / 4.0
    return np.stack([x * np.cos(th), x * np.sin(th)], axis=1)


def music(bpm: float = 120.0, dur: float = 20.0, seed: int = 0, mood: str = "tech",
          key: str = "A minor") -> np.ndarray:
    """A procedural bed: four-on-the-floor, offbeat hats, pumped pad, bass, arp.

    Arrangement is intro (pad only) -> build -> main -> outro tail with a final
    hit, so a video can land its last impact on the tail.  Returns stereo
    float32 at ``SR``, peak -3 dBFS, exactly ``round(dur*SR)`` samples.
    """
    bpm = float(bpm)
    dur = float(dur)
    if bpm <= 0 or dur <= 0:
        raise ValueError("bpm and dur must be positive")
    rng = np.random.default_rng(int(seed))
    sr = SR
    n = _n(dur, sr)
    beat = 60.0 / bpm
    bar = 4.0 * beat
    bars = max(2, int(dur // bar)) if dur >= 2.0 * bar else 1
    bars = max(1, bars)
    tonic, mode = _parse_key(key)
    roots, qualities = _PROGRESSIONS[mode]
    tech = str(mood).lower() != "warm"

    total_bars = max(1, bars)
    if total_bars >= 6:
        intro_bars = 1
        build_bars = max(1, int(round(total_bars * 0.2)))
        outro_bars = 1
    else:
        intro_bars = 1 if total_bars >= 3 else 0
        build_bars = 0 if total_bars < 3 else 1
        outro_bars = 0 if total_bars < 3 else 1
    main_start = (intro_bars + build_bars) * bar
    outro_start = max(main_start, (total_bars - outro_bars) * bar)

    root_midi = 45 + tonic  # A2 = 110 Hz
    pad = np.zeros((n, 2))
    chords = []
    for bi in range(total_bars + 1):
        bar_t = bi * bar
        if bar_t >= dur:
            break
        ci = bi % 4
        root = root_midi + roots[ci] + 12
        intervals = qualities[ci]
        freqs = [_midi_freq(root + iv) for iv in intervals] + [_midi_freq(root + 12)]
        if tech:
            freqs.append(_midi_freq(root + intervals[2] + 12))
        seg_n = _n(min(bar + 0.25, dur - bar_t + 0.25), sr)
        seg = _pad_segment(freqs, seg_n, sr, rng)
        _add(pad, bar_t - 0.02, seg, sr, 0.8)
        chords.append((bar_t, root, intervals))

    sos = _sos("lowpass", 2100.0 if tech else 1300.0, sr)
    pad = signal.sosfilt(sos, pad, axis=0)
    dark = signal.sosfilt(_sos("lowpass", 750.0, sr), pad, axis=0)
    open_end = max(intro_bars * bar, 0.5 * bar)
    k = _smoothstep(np.arange(n) / sr / max(open_end, 1e-6))[:, None]
    pad = dark * (1.0 - k) + pad * k

    kick_times: list[float] = []
    for i in range(total_bars):
        t0 = i * bar
        if t0 < outro_start:
            for b in range(4):
                kick_times.append(t0 + b * beat)
    final_t = outro_start if outro_bars else None
    if final_t is not None:
        kick_times.append(final_t)

    pump = np.ones(n)
    depth = 0.55 if tech else 0.38
    for tk in kick_times:
        i0 = int(round(tk * sr))
        if i0 >= n:
            continue
        ln = min(n - i0, _n(0.3, sr))
        seg = 1.0 - depth * np.exp(-np.arange(ln) / (0.11 * sr))
        a = min(ln, _n(0.004, sr))
        seg[:a] *= np.linspace(0.0, 1.0, a)
        pump[i0 : i0 + ln] = np.minimum(pump[i0 : i0 + ln], seg)

    drums = np.zeros((n, 2))
    for tk in kick_times:
        _add(drums, tk, _kick(sr, rng), sr, 0.95 if tk != final_t else 1.05)

    hat_start = intro_bars * bar
    for i in range(total_bars):
        t0 = i * bar
        if t0 < hat_start or t0 >= outro_start:
            continue
        for b in range(8):
            ht = t0 + (b + 0.5) * (beat / 2.0)
            if ht >= outro_start:
                continue
            h = _hat(sr, rng, open_=(b % 4 == 3))
            pan = 0.5 if b % 2 else -0.5
            th = (pan + 1.0) * np.pi / 4.0
            g = np.array([np.cos(th), np.sin(th)])
            h = h * (g / max(g))
            _add(drums, ht, h, sr, 1.0)

    bass = np.zeros((n, 2))
    for (bt, root, intervals) in chords:
        if bt < main_start or bt >= outro_start:
            continue
        ci = int(round((bt % (4 * bar)) / bar)) if bar > 0 else 0
        root_m = root_midi + roots[ci % 4]
        f = _midi_freq(root_m)
        for b in range(8):
            if b % 4 == 3:
                continue  # leave a hole before the next bar
            nt = bt + b * (beat / 2.0)
            if nt >= outro_start:
                break
            note = f * (2.0 if b % 2 else 1.0)
            _add(bass, nt, _bass(note, beat * 0.42, sr), sr, 0.55)

    arp = np.zeros((n, 2))
    if tech:
        step = beat / 4.0
        for (bt, root, intervals) in chords:
            if bt < main_start or bt >= outro_start:
                continue
            tones = [root + iv + 12 for iv in intervals] + [root + 24]
            for j in range(16):
                nt = bt + j * step
                if nt >= outro_start:
                    break
                f = _midi_freq(tones[(j * 2 + j // 4) % len(tones)])
                _add(arp, nt, _pluck(f, step * 1.6, sr, rng), sr, 0.5)
        # ping-pong eighth-note delay
        d = _n(beat / 2.0, sr)
        for k2, g in ((1, 0.35), (2, 0.16), (3, 0.07)):
            sh = k2 * d
            if sh >= n:
                break
            arp[sh:, 0] += arp[: n - sh, 1] * g
            arp[sh:, 1] += arp[: n - sh, 0] * g

    if final_t is not None:
        ci = int(round((final_t % (4 * bar)) / bar)) % 4
        root = root_midi + roots[ci] + 12
        freqs = [_midi_freq(root + iv) for iv in qualities[ci]] + [_midi_freq(root + 12)]
        stab = _pad_segment(freqs, _n(1.4, sr), sr, rng)
        _add(pad, final_t, stab, sr, 0.9)
        _add(drums, final_t, synth("shimmer", sr=sr, seed=int(seed) + 11, intensity=0.7), sr, 0.35)

    mix_bus = pad * pump[:, None] + drums + bass * pump[:, None] + arp
    wet = _reverb(mix_bus, sr, decay=0.45, mix=0.18, predelay=0.01)
    out = mix_bus + (wet - mix_bus) * 0.18
    out = signal.sosfilt(_sos("highpass", 25.0, sr), out, axis=0)
    out = _fit(out, n)
    end = min(n, _n(0.06, sr))
    out[-end:] *= np.sin(0.5 * np.pi * np.linspace(1.0, 0.0, end))[:, None] ** 2
    m = float(np.max(np.abs(out)))
    if m > 0:
        out *= _PEAK / m
    return out.astype(np.float32)


# --------------------------------------------------------------------------- #
# mixdown
# --------------------------------------------------------------------------- #


def _pan_gains(pan: float) -> tuple[float, float]:
    """Balance law: centre keeps both channels, hard pans mute the far side."""
    pan = float(np.clip(pan, -1.0, 1.0))
    th = (pan + 1.0) * np.pi / 4.0
    gl, gr = float(np.cos(th)), float(np.sin(th))
    m = max(gl, gr)
    return gl / m, gr / m


def _duck_envelope(n: int, spans: list[tuple[int, int]], sr: int, duck_db: float,
                   attack: float = _DUCK_ATTACK_S, release: float = _DUCK_RELEASE_S) -> np.ndarray:
    if not spans or duck_db == 0.0:
        return np.ones(n)
    floor = _db(duck_db)
    g = np.ones(n)
    for a, b in spans:
        b = min(b, a + _n(0.8, sr))  # hold the duck for the body, not the tail
        curve = np.ones(n)
        at = min(a, _n(attack, sr))
        rl = min(n - b, _n(release, sr))
        if at > 0:
            curve[a - at : a] = 1.0 - (1.0 - floor) * np.sin(
                0.5 * np.pi * np.linspace(0.0, 1.0, at)
            ) ** 2
        curve[a:b] = floor
        if rl > 0:
            curve[b : b + rl] = floor + (1.0 - floor) * np.sin(
                0.5 * np.pi * np.linspace(0.0, 1.0, rl)
            ) ** 2
        g = np.minimum(g, curve)
    return g


def _highpass(x: np.ndarray, sr: int, hz: float = _SFX_HIGHPASS_HZ) -> np.ndarray:
    """Gentle 80 Hz high-pass; fail soft (return ``x``) on degenerate input."""
    try:
        if len(x) < 8 or hz <= 0:
            return x
        return signal.sosfilt(_sos("highpass", float(hz), int(sr)), x, axis=0)
    except Exception:  # noqa: BLE001 - filtering must never fail a mix
        return x


def _flag_layered_risers(records: list[dict]) -> None:
    """Mark risers peaking on an impact exempt from density thinning."""
    impact_ts = [r["t"] for r in records if r["kind"] == "impact"]
    for r in records:
        r["exempt"] = bool(r["kind"] == "riser"
                           and any(abs(r["t"] - it) <= 0.15 for it in impact_ts))


def _thin_records(records: list[dict], report) -> list[dict]:
    """Enforce ~2 cues/s: drop the quietest overlapping cues first.

    Records carry ``t``, ``kind``, ``priority`` and ``loudness`` (effective
    RMS target in dBFS); a record flagged ``exempt`` (a riser peaking on an
    impact -- the riser+impact pair is one layered logo hit, its body lying
    before the hit) always survives and does not count toward the limit.
    Consecutive type/tick cues closer than 0.35 s are
    one rhythmic burst and count as a single cue (a typing run is one
    gesture, not twelve).  In any trailing 1 s window at most two cue
    groups survive; a new cue displaces the weakest kept group only when
    its (priority, loudness) outranks it, so transitions/clicks/impacts
    survive and quiet ticks/shimmers in a crowd are dropped.
    """
    exempt = [r for r in records if r.get("exempt")]
    records = [r for r in records if not r.get("exempt")]
    groups: list[dict] = []
    for rec in sorted(records, key=lambda r: (r["t"], r["seq"])):
        if (groups and rec["kind"] in _BURST_KINDS
                and groups[-1]["kind"] == rec["kind"]
                and rec["t"] - groups[-1]["members"][-1]["t"] < 0.35):
            groups[-1]["members"].append(rec)
            groups[-1]["loudness"] = max(groups[-1]["loudness"], rec["loudness"])
        else:
            groups.append({"t": rec["t"], "kind": rec["kind"],
                           "priority": rec["priority"], "loudness": rec["loudness"],
                           "members": [rec]})
    kept: list[dict] = []
    for g in groups:
        window = [k for k in kept if 0.0 <= g["t"] - k["t"] < 1.0]
        dropped: list[dict] = []
        keep_g = True
        if len(window) >= _CUES_PER_SECOND:
            worst = min(window, key=lambda k: (k["priority"], k["loudness"]))
            if (g["priority"], g["loudness"]) <= (worst["priority"], worst["loudness"]):
                dropped, keep_g = [g], False
            else:
                dropped = [worst]
                kept.remove(worst)
        for d in dropped:
            for m in d["members"]:
                report("sfx_dropped_dense",
                       f"{m['kind']} at t={m['t']:.3f} dropped: cue density over ~2/s")
        if keep_g:
            kept.append(g)
    out = [m for g in kept for m in g["members"]] + exempt
    return sorted(out, key=lambda r: (r["t"], r["seq"]))


def _music_envelope(n: int, sr: int, impact_ts: list[float], duration: float) -> np.ndarray:
    """Swell +3 dB into the logo impact, then fade out over the logo hold."""
    env = np.ones(n)
    if n <= 0 or duration <= 0:
        return env
    if impact_ts:
        ht = float(max(impact_ts))
        hi = int(round(ht * sr))
        # swell: smooth ramp to +3 dB over the 1.2 s before the hit, settle after
        s0 = max(0, int(round((ht - 1.2) * sr)))
        if 0 <= hi < n and hi > s0:
            u = np.linspace(0.0, 1.0, hi - s0 + 1)
            env[s0 : hi + 1] = 1.0 + (_db(3.0) - 1.0) * _smoothstep(u)
        settle_end = min(n, hi + _n(0.5, sr))
        if 0 <= hi < settle_end:
            u = np.linspace(0.0, 1.0, settle_end - hi)
            env[hi:settle_end] = np.minimum(env[hi:settle_end],
                                            _db(3.0) + (1.0 - _db(3.0)) * _smoothstep(u))
        # fade out with the final hold: over at most the last 2.5 s
        fade_n = int(min(max(0.0, duration - ht), 2.5) * sr)
        if fade_n >= _n(0.4, sr):
            start = n - fade_n
            u = np.linspace(1.0, 0.0, fade_n)
            env[start:] *= np.sin(0.5 * np.pi * u) ** 2
    elif duration > 1.0:
        fade_n = min(n, _n(1.0, sr))
        u = np.linspace(1.0, 0.0, fade_n)
        env[n - fade_n:] *= np.sin(0.5 * np.pi * u) ** 2
    return env


def _soft_limit(x: np.ndarray, ceiling_db: float = -1.0) -> np.ndarray:
    """Unity below the knee, tanh shoulder up to the ceiling, never above it."""
    ceiling = _db(ceiling_db)
    knee = 0.6 * ceiling
    a = np.abs(x)
    over = a > knee
    if np.any(over):
        y = np.sign(x) * (knee + (ceiling - knee) * np.tanh((a - knee) / (ceiling - knee)))
        x = np.where(over, y, x)
    return x


def _decode_audio_ffmpeg(path: Path, sr: int) -> np.ndarray:
    """Any ffmpeg-decodable audio/video file -> stereo float64 at ``sr``."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise FileNotFoundError("ffmpeg not found on PATH")
    r = subprocess.run(
        [exe, "-v", "error", "-i", str(path), "-ac", "2", "-ar", str(int(sr)),
         "-f", "f32le", "-"],
        capture_output=True, timeout=600,
    )
    if r.returncode != 0 or not r.stdout:
        tail = (r.stderr or b"").decode("utf-8", "replace").strip()[-300:]
        raise RuntimeError(f"ffmpeg could not decode {path}: {tail}")
    x = np.frombuffer(r.stdout, dtype=np.float32).astype(np.float64)
    return x.reshape(-1, 2)


def _read_music(music, sr: int) -> np.ndarray:
    if isinstance(music, (str, Path)):
        p = Path(music)
        if not p.exists():
            raise FileNotFoundError(p)
        try:
            m, msr = read_wav(p)
        except Exception:
            # a user-supplied licensed track is as likely mp3/flac/mp4 as wav
            return _decode_audio_ffmpeg(p, int(sr))
        if msr != sr and len(m):
            from math import gcd

            g = gcd(int(msr), int(sr))
            m = signal.resample_poly(m, sr // g, msr // g, axis=0)
        return np.asarray(m, dtype=np.float64)
    m = np.asarray(music, dtype=np.float64)
    if m.ndim == 1:
        m = np.stack([m, m], axis=1)
    return m


def _sound_file_path(item) -> Path | None:
    """Path of a Sound record / dict / path-like mix entry, or None."""
    if item is None:
        return None
    p = getattr(item, "path", None)
    if p:
        return Path(p)
    if isinstance(item, dict):
        v = item.get("path")
        return Path(v) if v else None
    if isinstance(item, (str, Path)) or hasattr(item, "__fspath__"):
        return Path(item)
    return None


def _mix_with_sounds(events, duration, out_wav, sr, music, music_gain_db, duck_db,
                     sounds, messages):
    """Licensed-recording mix: no synthesis is ever called from here."""
    global last_mix_messages
    msgs: list[dict] = messages if messages is not None else []
    last_mix_messages = msgs

    def report(code: str, text: str) -> None:
        msgs.append({"code": str(code), "text": str(text)[:400]})

    n = _n(float(duration), sr)
    buf = np.zeros((n, 2))
    spans: list[tuple[int, int]] = []
    decoded: dict[str, np.ndarray | None] = {}
    counters: dict[str, int] = {}
    thresh = 10.0 ** (-50.0 / 20.0)
    if not isinstance(sounds, dict):
        report("sounds_bad_type", "sounds must be a dict kind -> [path-or-Sound]")
        sounds = {}
    records: list[dict] = []
    for seq, ev in enumerate(events or []):
        try:
            kind = str(ev["kind"]).lower()
            t = float(ev["t"])
        except Exception:
            report("event_bad", f"unusable event {ev!r}")
            continue
        variants = sounds.get(kind)
        if variants is None:
            report("sound_missing", f"no licensed sound for kind {kind!r} at t={t:.3f}; event skipped")
            continue
        if isinstance(variants, (str, Path)) or hasattr(variants, "__fspath__") \
                or hasattr(variants, "path") or isinstance(variants, dict):
            variants = [variants]
        variants = [v for v in variants if _sound_file_path(v) is not None]
        if not variants:
            report("sound_missing", f"no licensed sound for kind {kind!r} at t={t:.3f}; event skipped")
            continue
        try:
            ev_gain = float(ev.get("gain_db", 0.0)) if isinstance(ev, dict) else 0.0
        except Exception:
            ev_gain = 0.0
        records.append({"seq": seq, "ev": ev, "kind": kind, "t": t, "variants": variants,
                        "priority": _CUE_PRIORITY.get(kind, 50),
                        "loudness": float(RMS_TARGET_DBFS.get(kind, -24.0)) + ev_gain})
    _flag_layered_risers(records)
    kept_records = _thin_records(records, report)
    impact_ts = [r["t"] for r in kept_records if r["kind"] == "impact"]
    for rec in kept_records:
        ev, kind, t, variants = rec["ev"], rec["kind"], rec["t"], rec["variants"]
        idx = counters.get(kind, 0)
        counters[kind] = idx + 1
        path = _sound_file_path(variants[idx % len(variants)])
        key = str(path)
        if key not in decoded:
            try:
                decoded[key] = _decode_audio_ffmpeg(Path(path), int(sr))
            except Exception as exc:
                decoded[key] = None
                report("sound_decode_failed", f"could not decode {path}: {exc}")
        y0 = decoded[key]
        if y0 is None or len(y0) == 0:
            continue
        y = np.asarray(y0, dtype=np.float64)
        if y.ndim == 1:
            y = np.stack([y, y], axis=1)
        if y.shape[1] > 2:
            y = y[:, :2]
        amp = np.abs(y).max(axis=1)
        above = np.flatnonzero(amp >= thresh)
        if len(above) == 0:
            report("sound_silent", f"sound {path} is silent below -50 dBFS; event skipped")
            continue
        y = y[int(above[0]): int(above[-1]) + 1]  # trim leading/trailing silence
        if kind != "impact":
            y = _highpass(y, sr)  # gentle 80 Hz cleanup; impacts keep their sub
        rms = float(np.sqrt(np.mean(y ** 2))) if len(y) else 0.0
        if rms <= 0 or not np.isfinite(rms):
            report("sound_silent", f"sound {path} has no usable level; event skipped")
            continue
        target_db = float(RMS_TARGET_DBFS.get(kind, -24.0))
        gain_db = float(ev.get("gain_db", 0.0)) if isinstance(ev, dict) else 0.0
        total_db = float(np.clip((target_db + gain_db) - 20.0 * float(np.log10(rms)), -60.0, 30.0))
        gain = _db(total_db)
        try:
            pan = float(ev.get("pan", 0.0))
        except Exception:
            pan = 0.0
        gl, gr = _pan_gains(pan)
        y = y * gain * np.array([gl, gr])
        if kind == "riser":
            pk = int(np.argmax(np.abs(y).max(axis=1)))
            start = t - pk / float(sr)
        else:
            start = t  # trimmed onset lands on t
        i = int(round(start * sr))
        a = max(0, i)
        b = min(n, i + len(y))
        if b > a:
            buf[a:b] += y[a - i: b - i]
            spans.append((a, b))

    if music is not None:
        try:
            m = _read_music(music, sr)
        except Exception as exc:
            report("music_decode_failed", f"music could not be decoded: {exc}")
            m = np.zeros((n, 2))
        if m.ndim == 1:
            m = np.stack([m, m], axis=1)
        if len(m) < n:
            m = np.pad(m, ((0, n - len(m)), (0, 0)))
        m = m[:n]
        duck = _duck_envelope(n, spans, sr, float(duck_db))
        duck *= _music_envelope(n, sr, impact_ts, float(duration))
        buf += m * (_db(float(music_gain_db))) * duck[:, None]

    buf = _soft_limit(buf)
    out_wav = Path(out_wav)
    _write_wav(out_wav, buf, sr, bit_depth=24)
    return out_wav


def mix(events: list[dict], duration: float, out_wav: Path, sr: int = SR,
        music: np.ndarray | Path | None = None, music_gain_db: float = -16.0,
        duck_db: float = DUCK_DB, sounds=None, messages: list | None = None) -> Path:
    """Place SFX on the timeline, duck the bed under them, write a WAV.

    Each event: ``{"t", "kind", "dur"?, "gain_db"?, "pan"?, "intensity"?}``.
    A riser is placed so its peak lands on ``t``; every other cue is
    onset-spotted on ``t``.  In this legacy (tests/demo) mode each kind is
    RMS-matched to ``RMS_TARGET_DBFS`` with the event's ``gain_db`` as an
    offset from its kind default in ``DEFAULT_GAIN_DB`` (peak-capped at
    -1 dBFS), so loudness is consistent per kind; ``pan`` is -1..1.
    Cue density, ducking, swell/fade and the 80 Hz SFX high-pass apply in
    both modes exactly as in sounds mode.

    With ``sounds`` (dict kind -> list of Sound records / paths, from
    ``keepframe.launch.sounds.pick_for_events``) the SFX are the licensed
    recordings themselves: ffmpeg-decoded, silence-trimmed, onset-aligned
    (risers by peak), RMS-matched per kind (event ``gain_db`` offsets the
    kind target; ``dur``/``intensity`` are ignored), variants cycled for
    repeated cues.  Events whose kind has no licensed sound are skipped
    and reported in ``messages`` (or ``last_mix_messages``).  ``synth`` is
    never called in this mode.  Without ``sounds`` the legacy synthesised
    behaviour is kept for tests/demo only.
    """
    sr = int(sr)
    if sounds is not None:
        return _mix_with_sounds(events, duration, out_wav, sr, music,
                                music_gain_db, duck_db, sounds, messages)
    global last_mix_messages
    msgs: list[dict] = messages if messages is not None else []
    last_mix_messages = msgs

    def report(code: str, text: str) -> None:
        msgs.append({"code": str(code), "text": str(text)[:400]})

    n = _n(float(duration), sr)
    buf = np.zeros((n, 2))
    spans: list[tuple[int, int]] = []
    records: list[dict] = []
    for seq, ev in enumerate(events or []):
        kind = str(ev["kind"]).lower()
        t = float(ev["t"])
        resolved = float(ev.get("gain_db", DEFAULT_GAIN_DB.get(kind, -6.0)))
        records.append({"seq": seq, "ev": ev, "kind": kind, "t": t,
                        "resolved_gain_db": resolved,
                        "priority": _CUE_PRIORITY.get(kind, 50),
                        "loudness": float(RMS_TARGET_DBFS.get(kind, -24.0))
                        + (resolved - float(DEFAULT_GAIN_DB.get(kind, -6.0)))})
    _flag_layered_risers(records)
    kept_records = _thin_records(records, report)
    impact_ts = [r["t"] for r in kept_records if r["kind"] == "impact"]
    for rec in kept_records:
        ev, kind, t = rec["ev"], rec["kind"], rec["t"]
        y = synth(
            kind,
            sr=sr,
            dur=ev.get("dur"),
            seed=int(ev.get("seed", rec["seq"] * 17 + 3)),
            intensity=float(ev.get("intensity", 1.0)),
        )
        y = y.astype(np.float64)
        if kind != "impact":
            y = _highpass(y, sr)
        rms = float(np.sqrt(np.mean(y ** 2))) if len(y) else 0.0
        if rms <= 0 or not np.isfinite(rms):
            continue
        gain_db = float(np.clip(rec["loudness"] - 20.0 * float(np.log10(rms)), -60.0, 30.0))
        gain = _db(gain_db)
        peak = float(np.abs(y).max()) * gain if len(y) else 0.0
        if peak > _db(-1.0):
            gain *= _db(-1.0) / max(peak, 1e-12)
        gl, gr = _pan_gains(float(ev.get("pan", 0.0)))
        y = y * gain * np.array([gl, gr])
        if kind == "riser":
            pk = int(np.argmax(np.abs(y).max(axis=1)))
            start = t - pk / float(sr)
        else:
            start = t
        i = int(round(start * sr))
        a = max(0, i)
        b = min(n, i + len(y))
        if b > a:
            buf[a:b] += y[a - i : b - i]
            spans.append((a, b))

    if music is not None:
        m = _read_music(music, sr)
        if len(m) < n:
            m = np.pad(m, ((0, n - len(m)), (0, 0)))
        m = m[:n]
        duck = _duck_envelope(n, spans, sr, float(duck_db))
        duck *= _music_envelope(n, sr, impact_ts, float(duration))
        buf += m * (_db(float(music_gain_db))) * duck[:, None]

    buf = _soft_limit(buf)
    out_wav = Path(out_wav)
    _write_wav(out_wav, buf, sr, bit_depth=24)
    return out_wav


def fit_music(path, duration: float, hit_t: float, beats_info: dict | None = None,
              sr: int = SR) -> np.ndarray:
    """Excerpt ``duration`` s of a user track so a hit lands on ``hit_t``.

    ``path`` is the user's own (licensed) file — anything ffmpeg can decode,
    or a ``Path`` to a WAV — or a waveform array at ``sr``.  ``beats_info``
    is a ``keepframe.launch.beats.analyse`` result for the same track (it is
    computed when omitted).  The chosen start offset puts a drop if there is
    one, else a downbeat in the loudest available section, exactly at
    ``hit_t`` seconds into the excerpt, provided the excerpt then covers the
    video; otherwise the anchor that can land closest to ``hit_t`` wins.
    Returns stereo float32 at ``sr``, exactly ``round(duration*sr)`` samples
    (zero-padded if the track runs out), with a 30 ms fade-in and a 1.5 s
    fade-out over the end, ready for ``mix(..., music=...)``.  A track that
    cannot be decoded yields silence of the requested length, never an error.
    """
    sr = int(sr)
    duration = float(duration)
    hit_t = float(hit_t)
    n = _n(duration, sr) if duration > 0 else 0
    if n <= 0:
        return np.zeros((0, 2), dtype=np.float32)
    silent = np.zeros((n, 2), dtype=np.float32)
    try:
        if isinstance(path, np.ndarray) or (not isinstance(path, (str, Path))
                                            and not hasattr(path, "__fspath__")):
            m = np.asarray(path, dtype=np.float64)
            if m.ndim == 1:
                m = np.stack([m, m], axis=1)
        else:
            p = Path(path)
            if not p.exists():
                return silent
            m = _read_music(p, sr)
        if m.ndim == 1:
            m = np.stack([m, m], axis=1)
        if m.shape[1] > 2:
            m = m[:, :2]
        if len(m) == 0 or not np.isfinite(m).any():
            return silent
        track_dur = len(m) / float(sr)

        if beats_info is None:
            try:
                from .beats import analyse as _analyse
            except ImportError:  # pragma: no cover - run as a plain module
                from keepframe.launch.beats import analyse as _analyse
            beats_info = _analyse(path, sr=sr)
        beats_info = beats_info or {}

        sections = beats_info.get("sections") or []
        max_energy = max((float(s.get("energy", 0.0)) for s in sections), default=0.0)

        def energy_at(t: float) -> float:
            if max_energy <= 0:
                return 0.0
            e = 0.0
            for s in sections:
                if float(s.get("t", 0.0)) <= t:
                    e = float(s.get("energy", 0.0))
                else:
                    break
            return e / max_energy

        anchors = [(1, float(t)) for t in beats_info.get("drops") or []]
        anchors += [(0, float(t)) for t in beats_info.get("downbeats") or []]
        anchors = [(p, t) for p, t in anchors if np.isfinite(t) and 0.0 <= t <= track_dur]

        start = 0.0
        feasible = [(p, energy_at(t), -(t - hit_t), t) for p, t in anchors
                    if t - hit_t >= -1e-6 and t - hit_t + duration <= track_dur + 1e-6]
        if feasible:
            # strongest drop/downbeat first, then loudest section, then earliest
            _, _, _, anchor = max(feasible)
            start = max(0.0, anchor - hit_t)
        elif anchors:
            max_start = max(0.0, track_dur - duration)
            best_key, start = None, 0.0
            for p, t in anchors:
                st = float(np.clip(t - hit_t, 0.0, max_start))
                key = (-abs(st + hit_t - t), p, energy_at(t))
                if best_key is None or key > best_key:
                    best_key, start = key, st

        excerpt = np.zeros((n, 2), dtype=np.float64)
        i0 = int(round(start * sr))
        seg = np.asarray(m[i0 : i0 + n], dtype=np.float64)
        if len(seg):
            excerpt[: len(seg)] = seg
        a = min(n, _n(0.03, sr))           # 30 ms fade-in
        if a > 0:
            excerpt[:a] *= np.sin(0.5 * np.pi * np.linspace(0.0, 1.0, a))[:, None] ** 2
        b = min(n, _n(1.5, sr))            # 1.5 s fade-out at the end
        if b > 0:
            excerpt[-b:] *= np.sin(0.5 * np.pi * np.linspace(1.0, 0.0, b))[:, None] ** 2
        if n:
            excerpt[0] = 0.0
            excerpt[-1] = 0.0
        return np.clip(excerpt, -1.0, 1.0).astype(np.float32)
    except Exception:
        return silent


# --------------------------------------------------------------------------- #
# WAV I/O
# --------------------------------------------------------------------------- #


def _write_wav(path: Path, x: np.ndarray, sr: int, bit_depth: int = 24) -> Path:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    x = np.clip(x, -1.0, 1.0)
    if bit_depth == 16:
        data = np.round(x * 32767.0).astype("<i2").tobytes()
    elif bit_depth == 24:
        v = np.round(x * 8388607.0).astype("<i4")
        data = np.ascontiguousarray(v).view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    else:
        raise ValueError("bit_depth must be 16 or 24")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(bit_depth // 8)
        w.setframerate(int(sr))
        w.setnframes(len(x))
        w.writeframes(data)
    return path


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """Read a 16/24/32-bit PCM WAV as stereo float32 plus its sample rate."""
    with wave.open(str(path), "rb") as w:
        ch = w.getnchannels()
        sw = w.getsampwidth()
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    if sw == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        x = v.astype(np.float32) / float(1 << 23)
    elif sw == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / float(1 << 31)
    else:
        raise ValueError(f"unsupported sample width {sw}")
    x = x.reshape(-1, ch)
    if ch == 1:
        x = np.repeat(x, 2, axis=1)
    return x.astype(np.float32), int(sr)


# --------------------------------------------------------------------------- #
# mastering + mux
# --------------------------------------------------------------------------- #


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise FileNotFoundError("ffmpeg not found on PATH")
    return exe


def _last_json(text: str) -> dict:
    blocks = re.findall(r"\{[^{}]*\}", text, re.S)
    for block in reversed(blocks):
        try:
            obj = json.loads(block)
        except json.JSONDecodeError:
            continue
        if "input_i" in obj:
            return obj
    raise RuntimeError("ffmpeg loudnorm produced no JSON")


def measure_loudness(path: Path) -> dict:
    """Integrated loudness (LUFS), true peak (dBTP) and LRA of an audio file."""
    cmd = [
        _ffmpeg(), "-hide_banner", "-nostats", "-i", str(path),
        "-af", "loudnorm=print_format=json", "-f", "null", "-",
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    js = _last_json(r.stderr + r.stdout)
    out = {}
    for key, name in (("input_i", "I"), ("input_tp", "TP"), ("input_lra", "LRA"),
                      ("input_thresh", "thresh"), ("target_offset", "offset")):
        try:
            out[name] = float(js.get(key, "nan"))
        except (TypeError, ValueError):
            out[name] = float("nan")
    return out


def _ffmpeg_run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {(r.stderr or '').strip()[-800:]}")


def _gain_limit_wav(src: Path, dst: Path, gain_db: float, ceiling_db: float) -> Path:
    """Residual gain + true-peak limiting at 4x oversampling (192 kHz).

    ``alimiter`` is a look-ahead limiter; ``latency=true`` compensates its
    delay so spotted SFX timing is preserved sample-accurately (measured:
    1 sample shift, vs ~49 samples uncompensated and 3 s for dynamic
    loudnorm, which is therefore never used here).
    """
    lim = 10.0 ** (float(ceiling_db) / 20.0)
    af = (f"volume={float(gain_db):.2f}dB,aresample=192000,"
          f"alimiter=limit={lim:.5f}:attack=1:release=60:level=false:latency=true,"
          f"aresample=48000")
    _ffmpeg_run([_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
                 "-af", af, "-c:a", "pcm_s24le", str(dst)])
    return dst


def _loudnorm_linear_wav(src: Path, dst: Path, meas: dict, lufs: float,
                         ceiling_db: float) -> Path:
    """Exact two-pass loudnorm, used only when the gain fits under the ceiling."""
    af = (
        f"loudnorm=I={float(lufs)}:TP={float(ceiling_db)}:LRA=11"
        f":measured_I={meas['I']}:measured_TP={meas['TP']}"
        f":measured_LRA={meas['LRA']}:measured_thresh={meas['thresh']}"
        f":offset={meas.get('offset', 0.0)}:linear=true:print_format=summary"
    )
    _ffmpeg_run([_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
                 "-af", af, "-c:a", "pcm_s24le", str(dst)])
    return dst


def _encode_aac(video: Path, wav: Path, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg_run([
        _ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(video), "-i", str(wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2",
        "-shortest", "-movflags", "+faststart", str(out),
    ])
    return out


def mux(video: Path, wav: Path, out: Path, lufs: float = -14.0, tp: float = -1.0) -> Path:
    """Master to ``lufs``/``tp`` *as measured on the AAC file*, video copied.

    The WAV-domain master either hits the target linearly (two-pass
    loudnorm, only when the needed gain keeps true peak under a ceiling
    0.6 dB below ``tp`` to budget AAC intersample overshoot) or reaches it
    with gain plus the oversampled look-ahead limiter.  The result is then
    encoded to AAC, measured, and -- while it is outside
    ``lufs`` +-0.5 / ``tp`` -- corrected from the *pre-AAC* WAV with the
    residual gain (and a lower limiter ceiling when AAC overshoot broke
    ``tp``) and re-encoded, up to 8 passes.  Peaky mixes converge because
    every limiter pass lowers the crest the next pass must shave.
    """
    video, wav, out = Path(video), Path(wav), Path(out)
    if not video.exists():
        raise FileNotFoundError(video)
    if not wav.exists():
        raise FileNotFoundError(wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.parent / (out.stem + ".mux_work")
    work.mkdir(parents=True, exist_ok=True)
    try:
        ceiling = float(tp) - 0.6  # AAC overshoot budget
        meas0 = measure_loudness(wav)
        if not np.isfinite(meas0.get("I", float("nan"))):  # silence: nothing to master
            return _encode_aac(video, wav, out)
        cand = work / "mastered.wav"
        gain0 = float(lufs) - float(meas0["I"])
        try:
            if float(meas0["TP"]) + gain0 <= ceiling + 0.05:
                _loudnorm_linear_wav(wav, cand, meas0, float(lufs), ceiling)
            else:
                raise RuntimeError("linear loudnorm would break the true-peak ceiling")
        except Exception:  # noqa: BLE001 - fall back to gain + oversampled limiting
            _gain_limit_wav(wav, cand, gain0, ceiling)
        ceil_applied = ceiling
        for attempt in range(8):
            _encode_aac(video, cand, out)
            meas = measure_loudness(out)
            if not np.isfinite(meas.get("I", float("nan"))):
                break
            if abs(float(meas["I"]) - float(lufs)) <= 0.35 and float(meas["TP"]) <= float(tp):
                break
            if attempt == 7:
                break
            residual = float(np.clip(float(lufs) - float(meas["I"]), -18.0, 18.0))
            ceil = ceil_applied
            if float(meas["TP"]) > float(tp):
                # AAC overshoot ate the whole budget: step the ceiling down by
                # the excess plus a safety step, not just by the excess.
                ceil = ceil_applied - (float(meas["TP"]) - float(tp)) - 0.4
            nxt = work / f"cand{attempt + 1}.wav"
            try:
                _gain_limit_wav(cand, nxt, residual, ceil)
            except Exception:  # noqa: BLE001 - keep the best encode so far
                break
            cand, ceil_applied = nxt, ceil
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)
        out.with_suffix(".pre.wav").unlink(missing_ok=True)


# --------------------------------------------------------------------------- #
# demo / audition helpers
# --------------------------------------------------------------------------- #


def _spectrogram_png(path: Path, x: np.ndarray, sr: int, title: str) -> Path:
    """Log-frequency spectrogram with axes, drawn with PIL (+ cv2 colour map)."""
    from PIL import Image, ImageDraw, ImageFont

    mono = np.asarray(x, dtype=np.float64).mean(axis=1)
    nperseg = int(min(1024, max(256, len(mono))))
    noverlap = int(nperseg * 0.75)
    f, tt, S = signal.spectrogram(mono, sr, window="hann", nperseg=nperseg, noverlap=noverlap,
                                  mode="magnitude")
    db = 20.0 * np.log10(np.maximum(S, 1e-9))
    db -= float(db.max()) if db.size else 0.0
    grid = np.geomspace(40.0, min(20000.0, sr / 2.0 * 0.98), 320)
    img = np.empty((len(grid), len(tt)))
    for j in range(len(tt)):
        img[:, j] = np.interp(grid, f, db[:, j])
    img = np.clip((img + 80.0) / 80.0, 0.0, 1.0)
    px = (img[::-1] * 255.0).astype(np.uint8)
    try:
        import cv2

        rgb = cv2.applyColorMap(px, cv2.COLORMAP_MAGMA)[:, :, ::-1]
    except Exception:  # pragma: no cover - cv2 is a declared dependency
        rgb = np.stack([px, px, px], axis=-1)

    width, height, left, bottom, top = 900, 320, 64, 34, 44
    canvas = Image.new("RGB", (width + left + 16, height + bottom + top), (11, 13, 18))
    plot = Image.fromarray(rgb).resize((width, height), Image.BILINEAR)
    canvas.paste(plot, (left, top))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.load_default(size=13)
        small = ImageFont.load_default(size=11)
    except TypeError:  # pragma: no cover - Pillow < 10.1
        font = small = ImageFont.load_default()
    draw.text((left, 12), title, fill=(235, 235, 240), font=font)

    dur = len(mono) / float(sr)
    for sec in np.linspace(0.0, dur, 5):
        xp = left + int(width * sec / max(dur, 1e-9))
        draw.line([(xp, top), (xp, top + height)], fill=(255, 255, 255, 40), width=1)
        draw.text((xp - 10, top + height + 6), f"{sec:.2f}s", fill=(175, 178, 190), font=small)
    for hz in (100.0, 1000.0, 10000.0):
        if hz > grid[-1]:
            continue
        yp = top + height - int(height * np.log(hz / grid[0]) / np.log(grid[-1] / grid[0]))
        draw.line([(left, yp), (left + width, yp)], fill=(255, 255, 255, 40), width=1)
        draw.text((6, yp - 6), f"{hz:.0f} Hz" if hz < 1000 else f"{hz/1000:.0f} kHz",
                  fill=(175, 178, 190), font=small)
    draw.text((left, top + height + 20), "-80 dB … 0 dB relative", fill=(120, 124, 136), font=small)
    path = Path(path)
    canvas.save(path)
    return path


def _contact_sheet(pngs: Sequence[Path], out: Path) -> Path:
    from PIL import Image, ImageDraw

    thumbs = [Image.open(p) for p in pngs]
    tw, th = 430, 180
    cols = 3
    rows = int(np.ceil(len(thumbs) / cols))
    sheet = Image.new("RGB", (cols * tw, rows * th), (11, 13, 18))
    for i, im in enumerate(thumbs):
        im = im.resize((tw - 8, th - 8), Image.BILINEAR)
        sheet.paste(im, ((i % cols) * tw + 4, (i // cols) * th + 4))
    sheet.save(out)
    return out


def _black_video(path: Path, dur: float, sr: int = 30) -> Path:
    exe = _ffmpeg()
    cmd = [
        exe, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"color=c=0x0b0d12:s=1280x720:r=30:d={dur:.3f}",
        "-c:v", "h264_nvenc", "-preset", "p5", "-pix_fmt", "yuv420p", "-b:v", "4M", str(path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        cmd[cmd.index("h264_nvenc") : cmd.index("h264_nvenc") + 6] = [
            "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg black video failed: {r.stderr.strip()[-600:]}")
    return path


def demo_events() -> list[dict]:
    """A 20 s score at 120 BPM: one event family per section."""
    ev: list[dict] = [
        {"t": 0.0, "kind": "whoosh", "gain_db": -6, "pan": -0.4},
        {"t": 0.35, "kind": "shimmer", "gain_db": -11, "pan": 0.3},
        {"t": 1.5, "kind": "riser", "dur": 1.5, "gain_db": -7},
        {"t": 2.0, "kind": "impact", "gain_db": -4},
        {"t": 2.0, "kind": "pop", "gain_db": -10, "pan": 0.2},
        {"t": 3.5, "kind": "click", "gain_db": -13},
        {"t": 4.0, "kind": "whoosh", "gain_db": -7, "pan": 0.5},
        {"t": 4.5, "kind": "pop", "gain_db": -11, "pan": -0.3},
        {"t": 5.0, "kind": "tick", "gain_db": -16, "pan": 0.2},
        {"t": 5.5, "kind": "click", "gain_db": -13},
        {"t": 6.0, "kind": "riser", "gain_db": -8},
        {"t": 6.0, "kind": "impact", "gain_db": -4},
        {"t": 6.0, "kind": "whoosh", "gain_db": -9, "pan": 0.4},
        {"t": 7.0, "kind": "blip", "gain_db": -13},
        {"t": 7.5, "kind": "pop", "gain_db": -11, "pan": 0.3},
        {"t": 8.0, "kind": "swoosh", "gain_db": -9, "pan": -0.6},
        {"t": 8.5, "kind": "click", "gain_db": -13},
        {"t": 9.0, "kind": "shimmer", "gain_db": -12, "pan": 0.2},
        {"t": 10.0, "kind": "whoosh", "gain_db": -8, "pan": 0.3},
        {"t": 10.0, "kind": "impact", "gain_db": -6},
        {"t": 11.0, "kind": "blip", "gain_db": -13},
        {"t": 12.0, "kind": "glitch", "gain_db": -11},
        {"t": 12.5, "kind": "pop", "gain_db": -11, "pan": 0.4},
        {"t": 13.0, "kind": "swoosh", "gain_db": -9, "pan": 0.5},
        {"t": 14.0, "kind": "shimmer", "gain_db": -10, "pan": -0.2},
        {"t": 14.0, "kind": "click", "gain_db": -14},
        {"t": 15.0, "kind": "whoosh", "gain_db": -8, "pan": -0.3},
        {"t": 16.0, "kind": "blip", "gain_db": -13},
        {"t": 16.0, "kind": "pop", "gain_db": -11, "pan": 0.3},
        {"t": 17.0, "kind": "swoosh", "gain_db": -9, "pan": 0.5},
        {"t": 18.0, "kind": "riser", "dur": 1.5, "gain_db": -7},
        {"t": 18.0, "kind": "impact", "gain_db": -4},
        {"t": 18.0, "kind": "pop", "gain_db": -10},
        {"t": 19.0, "kind": "shimmer", "gain_db": -11},
        {"t": 19.5, "kind": "tick", "gain_db": -16},
    ]
    for i in range(8):
        ev.append({"t": 2.35 + i * 0.105, "kind": "type", "gain_db": -14, "pan": -0.1})
    return sorted(ev, key=lambda e: e["t"])


def run_demo(out_dir: Path) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pngs = []
    for kind in KINDS:
        y = synth(kind, seed=1)
        _write_wav(out / f"sfx_{kind}.wav", y, SR)
        pngs.append(_spectrogram_png(out / f"sfx_{kind}.png", y, SR,
                                     f"{kind}  ({len(y) / SR:.2f} s)"))
    _contact_sheet(pngs, out / "sfx_contact_sheet.png")

    dur = 20.0
    m = music(120.0, dur, seed=7)
    _write_wav(out / "demo_music.wav", m, SR)
    events = demo_events()
    wav = mix(events, dur, out / "demo_mix.wav", music=m, music_gain_db=-2.0)
    _spectrogram_png(out / "demo_mix.png", read_wav(wav)[0], SR, "demo mix (20 s)")
    video = _black_video(out / "demo_video.mp4", dur)
    mp4 = mux(video, wav, out / "demo_launch.mp4")
    report = {
        "out": str(out),
        "wav": str(wav),
        "mp4": str(mp4),
        "mix": measure_loudness(wav),
        "mux": measure_loudness(mp4),
    }
    (out / "demo_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Synthesised launch-video sound design")
    ap.add_argument("--demo", metavar="DIR", help="write every SFX, spectrograms and a 20 s demo")
    ap.add_argument("--kind", choices=KINDS, help="render one SFX to --out")
    ap.add_argument("--out", metavar="WAV", help="output path for --kind")
    args = ap.parse_args(list(argv) if argv is not None else None)
    if args.demo:
        report = run_demo(Path(args.demo))
        print(json.dumps(report, indent=2))
        return 0
    if args.kind:
        y = synth(args.kind)
        out = Path(args.out or f"{args.kind}.wav")
        _write_wav(out, y, SR)
        print(f"{out}  {len(y) / SR:.2f}s  peak {20 * np.log10(max(1e-9, float(np.abs(y).max()))):.1f} dBFS")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
