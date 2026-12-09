"""Beat / downbeat / drop analysis for a user-supplied (licensed) music track.

``analyse`` decodes any ffmpeg-readable file (mp4 music, mp3, wav, ...) or
accepts a waveform array, then reports a beat grid a motion designer can cut
to: tempo, beats, downbeats, energy sections and drops.  Everything is
numpy/scipy; numbers come from measurement, not from a model.

    info = analyse("track.mp3")
    info["bpm"], info["drops"]          # -> 122.0, [8.0, ...]

Failed analysis never raises (pipeline rule): the returned dict carries
``messages=[{"code", "text"}]`` and safe defaults instead.

Method
------
* mono 22050 Hz, STFT 2048/512, log-spectral-flux onset strength;
* tempo: autocorrelation of the onset strength times a log-Gaussian prior
  centred on 120 BPM (sigma 0.45 octaves), which resolves half/double-time
  traps toward the musically usual octave;
* beats: Ellis (2007) dynamic-programming tracking at that period, then a
  robust linear period/phase refit and DP reruns at the refined period;
* downbeats: the beat phase (0..3) with the most <150 Hz STFT energy;
* drops: 1 s RMS vs the previous 4 s jumping >6 dB, snapped to a downbeat;
* sections: peaks of RMS novelty (change of smoothed log-RMS).
"""

from __future__ import annotations

import shutil
import subprocess
from math import gcd
from pathlib import Path

import numpy as np
from scipy import signal

SR = 22050
_N_FFT = 2048
_HOP = 512
_FRAME_RATE = SR / _HOP
_PRIOR_BPM = 120.0
_PRIOR_SIGMA_OCT = 0.45
_BPM_MIN, _BPM_MAX = 50.0, 220.0


# --------------------------------------------------------------------------- #
# input handling (fail soft: callers get messages, never exceptions)
# --------------------------------------------------------------------------- #


def _fallback(duration: float, code: str, text: str) -> dict:
    return {
        "bpm": _PRIOR_BPM,
        "beats": [],
        "downbeats": [],
        "sections": [],
        "drops": [],
        "duration": float(max(0.0, duration)),
        "messages": [{"code": code, "text": str(text)[:300]}],
    }


def _decode_file(path: Path) -> tuple[np.ndarray | None, str | None]:
    exe = shutil.which("ffmpeg")
    if not exe:
        return None, "ffmpeg not found on PATH"
    try:
        r = subprocess.run(
            [exe, "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR),
             "-f", "f32le", "-"],
            capture_output=True, timeout=600,
        )
    except Exception as exc:  # pragma: no cover - subprocess failure
        return None, f"ffmpeg failed to decode {path}: {exc}"
    if r.returncode != 0 or not r.stdout:
        tail = (r.stderr or b"").decode("utf-8", "replace").strip()[-300:]
        return None, f"ffmpeg could not decode {path}: {tail}"
    return np.frombuffer(r.stdout, dtype=np.float32).astype(np.float64), None


def _to_mono(x, sr: int | None) -> tuple[np.ndarray, int]:
    """Waveform -> mono float64 at the given rate; integer PCM is scaled."""
    a = np.asarray(x)
    if a.dtype == np.int16:
        a = a.astype(np.float64) / 32768.0
    elif a.dtype == np.int32:
        a = a.astype(np.float64) / 2147483648.0
    elif a.dtype == np.uint8:
        a = (a.astype(np.float64) - 128.0) / 128.0
    else:
        a = a.astype(np.float64, copy=False)
    a = np.nan_to_num(a, nan=0.0, posinf=0.0, neginf=0.0)
    stereo = a.ndim == 2 and a.shape[-1] >= 2
    if a.ndim == 2:
        a = a.mean(axis=1) if a.shape[1] > 1 else a[:, 0]
    a = a.reshape(-1)
    if sr is None:
        # No rate given: a stereo array is almost certainly a music() bed at
        # 48 kHz; a mono array a synthetic track at the analysis rate.
        sr = 48000 if stereo else SR
    sr = int(sr)
    if sr != SR and a.size:
        g = gcd(sr, SR)
        a = signal.resample_poly(a, SR // g, sr // g)
    return a, SR


def _load(path_or_array, sr: int | None) -> tuple[np.ndarray | None, float, dict | None]:
    if isinstance(path_or_array, (str, Path)) or hasattr(path_or_array, "__fspath__"):
        p = Path(path_or_array)
        if not p.exists():
            return None, 0.0, _fallback(0.0, "missing_file", f"no such file: {p}")
        x, err = _decode_file(p)
        if x is None:
            return None, 0.0, _fallback(0.0, "decode_failed", err or "decode failed")
        return x, len(x) / SR, None
    x, _ = _to_mono(path_or_array, sr)
    return x, len(x) / SR, None


# --------------------------------------------------------------------------- #
# onset strength
# --------------------------------------------------------------------------- #


def _stft(x: np.ndarray):
    """|STFT| with frames centred on multiples of the hop (zero padded)."""
    win = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(_N_FFT) / _N_FFT)  # periodic Hann
    padded = np.pad(x, (_N_FFT // 2, _N_FFT // 2))
    frames = np.lib.stride_tricks.sliding_window_view(padded, _N_FFT)[::_HOP]
    spec = np.abs(np.fft.rfft(frames * win, axis=1)).astype(np.float64)
    return spec


def _flux(spec: np.ndarray) -> np.ndarray:
    logspec = np.log1p(spec[:, 1:])  # drop DC
    d = np.diff(logspec, axis=0)
    flux = np.maximum(d, 0.0).sum(axis=1)
    return np.concatenate([[0.0], flux])


def _onset_norm(flux: np.ndarray) -> np.ndarray:
    """Flux with slow level removed (median filter), scaled to ~0..1."""
    if len(flux) >= 21:
        base = signal.medfilt(flux, kernel_size=21)
        o = np.maximum(flux - base, 0.0)
    else:
        o = np.maximum(flux, 0.0)
    scale = float(np.percentile(o, 99.5)) if o.size else 0.0
    if scale <= 0:
        scale = float(o.max()) if o.size else 0.0
    if scale > 0:
        o = o / scale
    return np.clip(o, 0.0, 1.5)


# --------------------------------------------------------------------------- #
# tempo + Ellis DP beat tracking
# --------------------------------------------------------------------------- #


def _tempo_period_frames(flux: np.ndarray) -> float:
    """Beat period in STFT frames: autocorr of flux x log-Gaussian prior."""
    f = signal.detrend(flux)
    f = f - f.mean()
    n = len(f)
    nfft = 1 << int(np.ceil(np.log2(max(2 * n, 2))))
    F = np.fft.rfft(f, nfft)
    ac = np.fft.irfft(F * np.conj(F), nfft)[:n].real
    if ac[0] <= 0:
        return _FRAME_RATE * 60.0 / _PRIOR_BPM
    ac = ac / ac[0]
    lo = int(np.ceil(_FRAME_RATE * 60.0 / _BPM_MAX))
    hi = int(np.floor(_FRAME_RATE * 60.0 / _BPM_MIN))
    hi = min(hi, n - 2)
    if hi <= lo:
        return _FRAME_RATE * 60.0 / _PRIOR_BPM
    lags = np.arange(lo, hi + 1)
    bpms = _FRAME_RATE * 60.0 / lags
    prior = np.exp(-0.5 * (np.log2(bpms / _PRIOR_BPM) / _PRIOR_SIGMA_OCT) ** 2)
    score = ac[lo : hi + 1] * prior
    k = int(np.argmax(score))
    lag = float(lags[k])
    # sub-frame refinement from the score peak's shoulders
    if 0 < k < len(score) - 1:
        a, b, c = score[k - 1], score[k], score[k + 1]
        denom = a - 2.0 * b + c
        if denom != 0:
            lag += float(np.clip(0.5 * (a - c) / denom, -0.5, 0.5))
    return lag


_DP_ALPHA = 15.0      # tightness: cost of a log2(step/period) deviation
_DP_LO, _DP_HI = 0.75, 1.25  # predecessor step window, as multiples of period


def _dp_beats(onset: np.ndarray, period: float) -> np.ndarray:
    """Ellis (2007) DP: maximise onset sum minus a log-period deviation cost."""
    n = len(onset)
    if n == 0 or period < 2:
        return np.array([], dtype=int)
    alpha = _DP_ALPHA
    score = np.zeros(n)
    back = np.full(n, -1, dtype=int)
    for i in range(n):
        lo = int(np.ceil(i - _DP_HI * period))
        hi = int(np.floor(i - _DP_LO * period))
        if hi < 0 or lo > hi:
            score[i] = onset[i]
            continue
        lo = max(lo, 0)
        dists = i - np.arange(lo, hi + 1, dtype=np.float64)
        penalty = alpha * (np.log2(dists / period)) ** 2
        vals = score[lo : hi + 1] - penalty
        k = int(np.argmax(vals))
        back[i] = lo + k
        score[i] = onset[i] + vals[k]
    # backtrack from the best-scoring frame in the last two periods
    tail = max(1, int(round(2 * period)))
    start = n - tail
    end = start + int(np.argmax(score[start:]))
    chain = []
    i = end
    while i >= 0:
        chain.append(i)
        i = int(back[i])
        if len(chain) > n:
            break
    return np.array(sorted(chain), dtype=int)


def _fit_grid(beat_frames: np.ndarray, period0: float):
    """Robust line fit t = a + b*n over DP beats; returns (a, b, numbers)."""
    if len(beat_frames) < 2:
        return None
    steps = np.maximum(1, np.round(np.diff(beat_frames) / period0).astype(int))
    nums = np.concatenate([[0], np.cumsum(steps)]).astype(np.float64)
    t = beat_frames.astype(np.float64)
    keep = np.ones(len(t), dtype=bool)
    a = b = None
    for _ in range(3):
        if keep.sum() < 2:
            break
        b, a = np.polyfit(nums[keep], t[keep], 1)  # slope, intercept
        resid = t - (a + b * nums)
        new_keep = np.abs(resid) <= max(2.0, 0.35 * b)
        if new_keep.sum() < 2 or (new_keep == keep).all():
            keep = new_keep if new_keep.sum() >= 2 else keep
            break
        keep = new_keep
    if a is None or b <= 0:
        return None
    return float(a), float(b), nums


# --------------------------------------------------------------------------- #
# downbeats, drops, sections
# --------------------------------------------------------------------------- #


def _low_phase_shift(spec: np.ndarray, beat_frames: np.ndarray, period: float) -> int:
    """Sub-beat phase correction from <150 Hz energy.

    A hat-led onset envelope can lock the DP grid half a beat off the kicks
    (the double-time trap); the true beat phase is where the low band hits.
    Only a clear (>50%) low-band gain moves the grid, so pad-led tracks
    keep the DP phase.
    """
    if len(beat_frames) < 4 or period < 4:
        return 0
    freqs = np.fft.rfftfreq(_N_FFT, 1.0 / SR)
    low = spec[:, (freqs > 0) & (freqs < 150.0)].sum(axis=1)
    # local max over [-1, +2] frames around each candidate beat
    lowmax = low.copy()
    lowmax[1:] = np.maximum(lowmax[1:], low[:-1])
    lowmax[:-2] = np.maximum(lowmax[:-2], low[2:])
    lowmax[:-1] = np.maximum(lowmax[:-1], low[1:])

    def score(delta: int) -> float:
        idx = np.clip(beat_frames + delta, 0, len(lowmax) - 1)
        return float(lowmax[idx].mean())

    base = score(0)
    if base <= 0:
        return 0
    half = int(period // 2)
    deltas = np.arange(-half, half + 1)
    scores = np.array([score(int(d)) for d in deltas])
    k = int(np.argmax(scores))
    if deltas[k] != 0 and scores[k] > 1.5 * base:
        return int(deltas[k])
    return 0


def _downbeat_phase(spec: np.ndarray, beat_frames: np.ndarray) -> int:
    if len(beat_frames) < 4:
        return 0
    freqs = np.fft.rfftfreq(_N_FFT, 1.0 / SR)
    low = spec[:, (freqs > 0) & (freqs < 150.0)].sum(axis=1)
    energy = np.zeros(len(beat_frames))
    for j, fr in enumerate(beat_frames):
        lo, hi = max(0, fr - 1), min(len(low), fr + 3)
        energy[j] = low[lo:hi].max() if hi > lo else 0.0
    scores = [float(energy[p::4].sum()) for p in range(4)]
    return int(np.argmax(scores))


def _rms_windows(x: np.ndarray, win_s: float, hop_s: float, start_s: float = 0.0):
    """RMS of [t, t+win) for t = start_s, start_s+hop, ... (cumsum of squares)."""
    cs = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    t0 = int(round(start_s * SR))
    hop = max(1, int(round(hop_s * SR)))
    win = max(1, int(round(win_s * SR)))
    starts = np.arange(t0, max(t0, len(x) - win + 1), hop)
    ends = np.minimum(starts + win, len(x))
    rms = np.sqrt(np.maximum(cs[ends] - cs[starts], 0.0) / np.maximum(ends - starts, 1))
    return starts / SR, rms


def _drops(x: np.ndarray, downbeats: list[float], beat_period_s: float) -> list[float]:
    dur = len(x) / SR
    if dur < 3.0 or not downbeats:
        return []
    hop_s = _HOP / SR
    times, short = _rms_windows(x, 1.0, hop_s)                 # [t, t+1s)
    cs = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])

    def rms_range(a_s: float, b_s: float) -> float:
        a = int(round(max(a_s, 0.0) * SR)); b = int(round(min(b_s, dur) * SR))
        if b <= a:
            return 0.0
        return float(np.sqrt(max(cs[b] - cs[a], 0.0) / (b - a)))

    jump = np.full(len(times), -np.inf)
    for i, t in enumerate(times):
        if t < 1.0:
            continue
        prev = rms_range(t - 4.0, t)
        jump[i] = 20.0 * np.log10(max(short[i], 1e-7) / max(prev, 1e-7))
    cand = np.where(jump > 6.0)[0]
    if not len(cand):
        return []
    out: list[float] = []
    for i in cand[np.argsort(-jump[cand])]:  # greedy non-max suppression, 3 s apart
        t = float(times[i])
        if any(abs(t - o) < 3.0 for o in out):
            continue
        out.append(t)
    out.sort()
    # snap to the nearest downbeat when it is plausibly the same event
    snapped: list[float] = []
    db = np.array(downbeats)
    window = max(0.30, 0.75 * beat_period_s)
    for t in out:
        nearest = float(db[int(np.argmin(np.abs(db - t)))])
        v = nearest if abs(nearest - t) <= window else t
        if not any(abs(v - s) < 0.1 for s in snapped):
            snapped.append(v)
    return sorted(snapped)


def _sections(x: np.ndarray) -> list[dict]:
    dur = len(x) / SR
    if dur < 2.0:
        return [{"t": 0.0, "energy": float(np.sqrt(np.mean(x ** 2))) if len(x) else 0.0}]
    times, rms = _rms_windows(x, 1.0, 0.5)
    logrms = 20.0 * np.log10(np.maximum(rms, 1e-7))
    novelty = np.zeros(len(times))
    for i in range(2, len(times) - 1):
        prev = logrms[max(0, i - 4) : i].mean()   # previous ~2 s
        nxt = logrms[i : i + 4].mean()            # following ~2 s
        novelty[i] = abs(nxt - prev)
    med = float(np.median(novelty)) if len(novelty) else 0.0
    mad = float(np.median(np.abs(novelty - med))) if len(novelty) else 0.0
    thresh = max(3.0, med + 4.0 * 1.4826 * mad)
    peaks, _ = signal.find_peaks(novelty, height=thresh, distance=8)  # >=4 s apart
    bounds = [0.0] + [float(times[p]) for p in peaks if 1.0 < times[p] < dur - 0.5]
    sections = []
    for j, t in enumerate(bounds):
        end = bounds[j + 1] if j + 1 < len(bounds) else dur
        seg = x[int(t * SR) : int(end * SR)]
        energy = float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0
        sections.append({"t": round(float(t), 3), "energy": round(energy, 6)})
    return sections


# --------------------------------------------------------------------------- #
# main entry
# --------------------------------------------------------------------------- #


def _analyse_mono(x: np.ndarray) -> dict:
    dur = len(x) / SR
    if dur < 1.0 or not np.isfinite(x).any():
        return _fallback(dur, "no_audio", "track is empty or silent")
    if float(np.sqrt(np.mean(x ** 2))) < 1e-5:
        return _fallback(dur, "silent", "track has no audible energy")

    spec = _stft(x)
    flux = _flux(spec)
    onset = _onset_norm(flux)
    period = _tempo_period_frames(flux)

    beat_frames = np.array([], dtype=int)
    fit = None
    for _ in range(3):
        new_beats = _dp_beats(onset, period)
        if len(new_beats) < 2:
            beat_frames = new_beats
            break
        new_fit = _fit_grid(new_beats, period)
        beat_frames = new_beats
        if new_fit is None:
            break
        fit = new_fit
        refined = new_fit[1]
        if abs(refined - period) / period < 0.005:
            period = refined
            break
        period = refined

    if fit is None and len(beat_frames) >= 2:
        fit = _fit_grid(beat_frames, period)
    # kick phase check: a hat-led grid half a beat off the kicks gets shifted
    shift = _low_phase_shift(spec, beat_frames, period) if len(beat_frames) >= 4 else 0
    if shift:
        beat_frames = np.clip(beat_frames + shift, 0, len(onset) - 1)
        refit = _fit_grid(beat_frames, period)
        if refit is not None:
            fit = refit
    frame_s = _HOP / SR
    if fit is not None and len(beat_frames) >= 2:
        a_fr, b_fr, nums = fit
        bpm = float(_FRAME_RATE * 60.0 / b_fr)
        # keep DP beats, insert grid beats where the DP skipped one, and
        # extrapolate the grid to the track edges (quiet intros/outros)
        # numbers are relative to the first DP beat; walk the grid both ways
        a_s, b_s = a_fr * frame_s, b_fr * frame_s
        lo_num = int(nums[0])
        while a_s + b_s * (lo_num - 1) >= 0.0:
            lo_num -= 1
        hi_num = int(nums[-1])
        while a_s + b_s * (hi_num + 1) < dur:
            hi_num += 1
        all_nums = list(range(lo_num, hi_num + 1))
        dp_by_num = {int(n): float(f) * frame_s for n, f in zip(nums, beat_frames)}
        beat_times = []
        for n_ in all_nums:
            if n_ in dp_by_num:
                beat_times.append(dp_by_num[n_])
            else:
                beat_times.append(a_s + b_s * n_)
        beat_times = [t for t in beat_times if 0.0 <= t < dur]
    elif len(beat_frames) >= 1:
        bpm = float(_FRAME_RATE * 60.0 / period)
        beat_times = [float(f) * frame_s for f in beat_frames]
    else:
        bpm = float(_FRAME_RATE * 60.0 / period)
        beat_times = []

    beat_times = sorted(set(round(float(t), 6) for t in beat_times if 0.0 <= t < dur))
    # frames for the final beats (for downbeat low-band energy)
    final_frames = np.array([int(round(t / frame_s)) for t in beat_times], dtype=int)
    phase = _downbeat_phase(spec, final_frames) if len(final_frames) else 0
    downbeats_all = beat_times[phase::4] if beat_times else []
    period_s = 60.0 / bpm if bpm > 0 else 0.5
    drops = _drops(x, downbeats_all, period_s)
    # snapped drops must equal a downbeat exactly (same rounded values)
    db_set = {round(float(d), 3): float(d) for d in downbeats_all}
    drops = [db_set.get(round(float(d), 3), float(d)) for d in drops]

    return {
        "bpm": round(float(bpm), 2),
        "beats": [round(float(t), 3) for t in beat_times],
        "downbeats": [round(float(t), 3) for t in downbeats_all],
        "sections": _sections(x),
        "drops": [round(float(t), 3) for t in drops],
        "duration": round(float(dur), 3),
        "messages": [],
    }


def analyse(path_or_array, sr: int | None = None) -> dict:
    """Analyse a music file or waveform.

    ``path_or_array``: a path (any ffmpeg-decodable audio/video) or a
    1-D/2-D numpy array.  ``sr`` is the array's sample rate (files are
    decoded at 22050 Hz regardless); with ``sr=None`` a stereo array is
    taken at 48000 Hz and a mono array at 22050 Hz.

    Returns ``{"bpm", "beats", "downbeats", "sections": [{"t", "energy"}],
    "drops", "duration", "messages"}`` — times in seconds.  Never raises.
    """
    try:
        x, dur, err = _load(path_or_array, sr)
        if err is not None:
            return err
        if x is None or len(x) == 0:
            return _fallback(dur, "no_audio", "no audio samples decoded")
        return _analyse_mono(x)
    except Exception as exc:  # fail soft: report, never raise into the pipeline
        return _fallback(0.0, "analysis_failed", f"{type(exc).__name__}: {exc}")
