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

There is no synthesis path: a kind with no licensed recording is skipped
and reported.  ``mix`` places the recordings on the timeline,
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

Levels: each recording is RMS-matched to its kind target (``RMS_TARGET_DBFS``)
and the event's ``gain_db`` applies as an offset on top.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np
from scipy import signal

SR = 48000
# SFX sit on a -3 dBFS peak; these offsets make the set feel balanced, so a
# composition can ask for gain_db=0 and still get a sensible mix.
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


def _n(dur: float, sr: int) -> int:
    return max(1, int(round(float(dur) * sr)))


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
    msgs: list[dict] = messages if messages is not None else []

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
    """Place licensed SFX on the timeline, duck the bed under them, write a WAV.

    Each event: ``{"t", "kind", "gain_db"?, "pan"?}``. A riser is placed so its peak lands
    on ``t``; every other cue is onset-spotted on ``t``. ``sounds`` (dict kind -> list of
    Sound records / paths, from ``keepframe.launch.sounds.pick_for_events``) holds the
    recordings: ffmpeg-decoded, silence-trimmed, onset-aligned, RMS-matched per kind
    (event ``gain_db`` offsets the kind target). Events whose kind has no licensed sound
    are skipped and reported in ``messages``. ``music`` is the bed file/array (see
    ``fit_music``), ducked under the SFX (``duck_db``) with a swell into the final impact.
    """
    return _mix_with_sounds(events, duration, out_wav, int(sr), music, music_gain_db, duck_db,
                            sounds or {}, messages)


def fit_music(path, duration: float, hit_t: float, beats_info: dict,
              sr: int = SR) -> np.ndarray:
    """Excerpt ``duration`` s of a user track so a hit lands on ``hit_t``.

    ``path`` is the user's own (licensed) file — anything ffmpeg can decode,
    or a ``Path`` to a WAV — or a waveform array at ``sr``.  ``beats_info``
    is a ``keepframe.launch.beats.analyse`` result for the same track.
    The chosen start offset puts a drop if there is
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


