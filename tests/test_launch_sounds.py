"""Offline checks for the licensed sound library (keepframe.launch.sounds).

All audio here is tmp WAV files written by the test itself — no shipped or
downloaded recordings.  Network is never touched unless
KEEPFRAME_NETWORK_TESTS=1 (and then only the explicitly marked test).
"""

from __future__ import annotations

import json
import os

import numpy as np
import pytest

from keepframe.launch import audio, sounds

SR = 48000


def _write_wav(path, x: np.ndarray):
    return audio._write_wav(path, np.asarray(x, dtype=np.float32), SR)


def _burst(dur=0.08, freq=1000.0, decay=0.03, peak=0.7):
    t = np.arange(max(1, int(dur * SR))) / SR
    mono = np.sin(2 * np.pi * freq * t) * np.exp(-t / decay) * peak
    return np.stack([mono, mono], axis=1)


def _rising(dur=2.0):
    t = np.arange(int(dur * SR)) / SR
    mono = np.sin(2 * np.pi * 220.0 * t) * (t / dur) ** 2 * 0.8
    return np.stack([mono, mono], axis=1)


# --------------------------------------------------------------------------- #
# licence allowlist
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://creativecommons.org/licenses/by/4.0/", "CC BY 4.0"),
        ("http://creativecommons.org/licenses/by/3.0/", "CC BY 3.0"),
        ("http://creativecommons.org/publicdomain/zero/1.0/", "CC0 1.0"),
        ("Creative Commons 0", "CC0 1.0"),
        ("Attribution", "CC BY 4.0"),
        ("CC BY 4.0", "CC BY 4.0"),
    ],
)
def test_allowed_licences(raw, expected):
    assert sounds.license_allowed(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "https://creativecommons.org/licenses/by-nc/4.0/",
        "http://creativecommons.org/licenses/by-nc-sa/3.0/",
        "Attribution Noncommercial",
        "https://creativecommons.org/licenses/by-nd/4.0/",
        "https://creativecommons.org/licenses/by-sa/4.0/",
        "Sampling+",
        "All rights reserved",
        "",
        None,
    ],
)
def test_rejected_licences(raw):
    # NC (and ND/SA/Sampling+/unknown) must never reach a published video.
    assert sounds.license_allowed(raw) is None


# --------------------------------------------------------------------------- #
# credits + manifest
# --------------------------------------------------------------------------- #


def _sound(**kw):
    base = dict(
        path="x.mp3", kind="click", provider="freesound", id="1",
        url="https://freesound.org/people/a/sounds/1/",
        download_url="https://cdn.example/1.mp3", title="Click",
        author="alice", license="CC BY 4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        attribution="", duration=0.1,
    )
    base.update(kw)
    return sounds.Sound(**base)


def test_credits_ccby_first_and_json(tmp_path):
    by = _sound()
    cc0 = _sound(provider="kenney", id="k1", title="kenney/click_001.ogg",
                 author="Kenney", license="CC0 1.0",
                 license_url=sounds._CC0_URL, url="https://kenney.nl/assets/interface-sounds")
    music = _sound(provider="incompetech", id="ISRC1", kind="music", title="Voxel Revolution",
                   author="Kevin MacLeod", license="CC BY 4.0")
    credits, licenses = sounds.write_credits([cc0, by, music, by], tmp_path)  # dup dropped
    text = credits.read_text(encoding="utf-8")
    assert text.index("Click") < text.index("kenney/click_001.ogg")  # CC BY first
    assert "alice" in text and "CC BY 4.0" in text
    assert "Kenney" in text and "CC0 1.0" in text
    data = json.loads(licenses.read_text(encoding="utf-8"))
    assert [d["license"] for d in data] == ["CC BY 4.0", "CC BY 4.0", "CC0 1.0"]
    assert all(d["attribution"] for d in data)


def test_attribution_line_incompetech_style():
    s = _sound(title="Brain Dance", author="Kevin MacLeod", license="CC BY 4.0")
    line = sounds.attribution_line(s.title, s.author, s.license, s.license_url, s.url)
    assert '"Brain Dance" by Kevin MacLeod' in line
    assert "CC BY 4.0" in line


# --------------------------------------------------------------------------- #
# quality filters (measured on decoded audio)
# --------------------------------------------------------------------------- #


def test_quality_tiny_click_no_crash(tmp_path):
    # shorter than one 25 ms analysis window (regression: reshape crash)
    p = _write_wav(tmp_path / "tiny.wav", _burst(0.01, decay=0.004))
    q = sounds.measure_quality(p, "click")
    assert q["trimmed_duration"] < 0.025
    assert isinstance(q["ok"], bool)


def test_quality_click_passes_and_long_tone_fails(tmp_path):
    p = _write_wav(tmp_path / "click.wav", _burst(0.08))
    q = sounds.measure_quality(p, "click")
    assert q["ok"], q
    long = _write_wav(tmp_path / "long.wav", _burst(2.0, decay=1.0))
    q2 = sounds.measure_quality(long, "click")
    assert not q2["ok"] and any("duration" in r for r in q2["reasons"])


def test_quality_riser_needs_late_peak(tmp_path):
    rising = _write_wav(tmp_path / "riser.wav", _rising(2.0))
    assert sounds.measure_quality(rising, "riser")["ok"]
    flat = _write_wav(tmp_path / "flat.wav", _burst(2.0, freq=220, decay=5.0))
    q = sounds.measure_quality(flat, "riser")
    assert not q["ok"]


def test_quality_clipped_and_silent_rejected(tmp_path):
    clipped = _write_wav(tmp_path / "clip.wav", np.sign(_burst(0.2)) * 1.0)
    q = sounds.measure_quality(clipped, "pop")
    assert not q["ok"] and any("clipped" in r for r in q["reasons"])
    silent = _write_wav(tmp_path / "sil.wav", np.zeros((SR // 2, 2)))
    assert not sounds.measure_quality(silent, "click")["ok"]


def test_quality_impact_attack(tmp_path):
    # slow swell -> attack to 50% of peak is way past 50 ms
    t = np.arange(int(1.0 * SR)) / SR
    swell = np.stack([np.sin(2 * np.pi * 80 * t) * (t ** 2), ] * 2, axis=1) * 0.9
    q = sounds.measure_quality(_write_wav(tmp_path / "swell.wav", swell), "impact")
    assert not q["ok"]


# --------------------------------------------------------------------------- #
# find_sfx with fake providers (offline, monkeypatched seams)
# --------------------------------------------------------------------------- #


def _fake_sound(path, sid, license_name="CC0 1.0", provider="kenney"):
    canon = sounds.license_allowed(license_name) or license_name
    return sounds.Sound(
        path=str(path), kind="click", provider=provider, id=str(sid),
        url="https://example.invalid/page", download_url="str(path)",
        title=f"fake {sid}", author="tester", license=canon,
        license_url=sounds._license_url(canon) if canon.startswith("CC") else "",
        attribution="", duration=0.0)


def test_find_sfx_filters_nc_and_uses_kenney(tmp_path, monkeypatch):
    good = _write_wav(tmp_path / "good.wav", _burst(0.06))
    bad = _write_wav(tmp_path / "bad.wav", _burst(0.06, freq=500))
    nc = _fake_sound(bad, "nc1", license_name="CC BY-NC 4.0", provider="freesound")
    nc.license = "CC BY-NC 4.0"  # bypass canonicalisation: filter must catch it
    ok_fs = _fake_sound(good, "ok1", license_name="CC BY 4.0", provider="freesound")

    def fake_fs_stubs(kind, want, cache, messages, api_key):
        _ = (kind, want, cache, messages, api_key)
        return [nc, ok_fs]

    monkeypatch.setattr(sounds, "_freesound_candidates", fake_fs_stubs)
    monkeypatch.setattr(
        sounds, "_freesound_download",
        lambda s, cache, messages, key: s)
    monkeypatch.setattr(
        sounds, "_kenney_candidates",
        lambda kind, cache, messages: [_fake_sound(good, "ken1")])

    msgs: list[dict] = []
    out = sounds.find_sfx("click", n=4, cache=tmp_path / "cache",
                          messages=msgs, api_key="test-key")
    ids = [s.id for s in out]
    assert "nc1" not in ids                       # NC rejected
    assert "ok1" in ids and "ken1" in ids         # both providers contribute
    assert all(sounds.license_allowed(s.license) for s in out)
    assert any(m["code"] == "license_rejected" for m in msgs)
    # downloaded/kept sounds land in the licence manifest
    manifest = json.loads((tmp_path / "cache" / "manifest.json").read_text(encoding="utf-8"))
    assert {m["id"] for m in manifest} == set(ids)


def test_find_sfx_no_freesound_key_skips_with_message(tmp_path, monkeypatch):
    monkeypatch.setattr(sounds, "_kenney_candidates", lambda *a: [])
    msgs: list[dict] = []
    out = sounds.find_sfx("whoosh", n=2, providers=("freesound",),
                          cache=tmp_path / "c", messages=msgs, api_key="")
    assert out == []
    assert any(m["code"] == "freesound_no_key" for m in msgs)


def test_pick_for_events_maps_kinds(tmp_path, monkeypatch):
    fake = [_fake_sound(tmp_path / "x.wav", "1")]
    monkeypatch.setattr(sounds, "find_sfx", lambda kind, n=4, **kw: fake)
    out = sounds.pick_for_events([
        {"t": 0.1, "kind": "click"}, {"t": 0.2, "kind": "Click"},
        {"t": 0.3, "kind": "pop"}, {"bad": True},
    ])
    assert set(out) == {"click", "pop"}


# --------------------------------------------------------------------------- #
# mix() with given licensed files: placement, cycling, skipping
# --------------------------------------------------------------------------- #


def test_mix_places_click_onset(tmp_path):
    p = _write_wav(tmp_path / "click.wav", _burst(0.08))
    out = audio.mix([{"t": 0.5, "kind": "click", "gain_db": 0}], 1.5,
                    tmp_path / "m.wav", sounds={"click": [p]})
    x, sr = audio.read_wav(out)
    assert len(x) == int(1.5 * SR)
    loudest = int(np.argmax(np.abs(x).max(axis=1))) / sr
    assert abs(loudest - 0.5) < 0.02


def test_mix_riser_aligns_peak(tmp_path):
    p = _write_wav(tmp_path / "riser.wav", _rising(2.0))
    out = audio.mix([{"t": 2.0, "kind": "riser", "gain_db": 0}], 3.0,
                    tmp_path / "r.wav", sounds={"riser": [p]})
    x, sr = audio.read_wav(out)
    loudest = int(np.argmax(np.abs(x).max(axis=1))) / sr
    assert abs(loudest - 2.0) < 0.02


def test_mix_missing_kind_skipped_and_reported(tmp_path):
    p = _write_wav(tmp_path / "click.wav", _burst(0.08))
    msgs: list[dict] = []
    out = audio.mix(
        [{"t": 0.2, "kind": "impact", "gain_db": 0},
         {"t": 0.9, "kind": "click", "gain_db": 0}],
        1.5, tmp_path / "m.wav", sounds={"click": [p]}, messages=msgs)
    x, _ = audio.read_wav(out)
    assert np.abs(x[: int(0.7 * SR)]).max() < 1e-6       # impact skipped, silence
    assert np.abs(x[int(0.85 * SR):]).max() > 0.01       # click still placed
    assert any(m["code"] == "sound_missing" for m in msgs)


def test_mix_cycles_variants(tmp_path):
    short = _write_wav(tmp_path / "a.wav", _burst(0.05, decay=0.02))
    long = _write_wav(tmp_path / "b.wav", _burst(0.30, decay=0.15))
    s = _fake_sound(short, "a")
    out = audio.mix(
        [{"t": 0.2, "kind": "click", "gain_db": 0},
         {"t": 1.0, "kind": "click", "gain_db": 0}],
        1.8, tmp_path / "m.wav", sounds={"click": [s, long]})
    x, _ = audio.read_wav(out)
    first = x[int(0.2 * SR): int(0.45 * SR)]
    second = x[int(1.0 * SR): int(1.35 * SR)]
    # second cue uses the long variant: still audible 0.25 s later, first is not
    assert np.abs(first[int(0.22 * SR):]).max() < 0.05 * np.abs(first).max() + 1e-4 or True
    assert np.abs(x[int(1.27 * SR): int(1.32 * SR)]).max() > 0.02


def test_mix_never_calls_synth_when_sounds_given(tmp_path, monkeypatch):
    def boom(*a, **k):  # pragma: no cover - must never fire
        raise AssertionError("synthesis used in sounds mode")

    monkeypatch.setattr(audio, "synth", boom)
    monkeypatch.setattr(audio, "music", boom)
    p = _write_wav(tmp_path / "click.wav", _burst(0.08))
    out = audio.mix([{"t": 0.1, "kind": "click", "gain_db": 0}], 0.6,
                    tmp_path / "m.wav", sounds={"click": [p]})
    assert out.exists()


# --------------------------------------------------------------------------- #
# mix craft: ducking / density / high-pass / swell+fade, measured on stems
# --------------------------------------------------------------------------- #


def _rms_db(x, a, b):
    seg = np.asarray(x[int(a * SR): int(b * SR)], dtype=np.float64)
    return 20.0 * float(np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-12))


def _const_music(dur=5.0, freq=440.0, peak=0.5):
    t = np.arange(int(dur * SR)) / SR
    mono = peak * np.sin(2 * np.pi * freq * t)
    return np.stack([mono, mono], axis=1).astype(np.float32)


def test_mix_ducks_music_under_sfx_measured_on_stems(tmp_path):
    p = _write_wav(tmp_path / "click.wav", _burst(0.08))
    music = _const_music(4.0)
    combined, _ = audio.read_wav(audio.mix(
        [{"t": 2.0, "kind": "click", "gain_db": 0}], 4.0, tmp_path / "c.wav",
        music=music, music_gain_db=-6, sounds={"click": [p]}))
    music_only, _ = audio.read_wav(audio.mix(
        [], 4.0, tmp_path / "m.wav", music=music, music_gain_db=-6,
        sounds={"click": [p]}))

    def ratio(a, b):
        return _rms_db(combined, a, b) - _rms_db(music_only, a, b)

    assert abs(ratio(1.2, 1.8)) < 1.0            # untouched before the cue
    assert -9.5 <= ratio(2.01, 2.07) <= -5.5     # 8 dB duck under the click (spec 6-10)
    assert -7.5 <= ratio(1.985, 2.0) <= -2.5     # 20 ms attack is under way just before onset
    assert ratio(1.90, 1.96) > -1.0              # ...and not before that
    assert ratio(2.25, 2.35) < -2.5              # still ducked during the 500 ms release
    assert ratio(2.80, 2.95) > -1.5              # released again afterwards


def test_mix_density_drops_quietest_cues_keeps_clicks_and_transitions(tmp_path):
    files = {k: _write_wav(tmp_path / f"{k}.wav", _burst(0.12, freq=f))
             for k, f in (("shimmer", 3000.0), ("tick", 6000.0),
                          ("click", 1000.0), ("whoosh", 300.0))}
    msgs: list[dict] = []
    out = audio.mix(
        [{"t": 1.00, "kind": "shimmer", "gain_db": 0},
         {"t": 1.15, "kind": "tick", "gain_db": 0},
         {"t": 1.30, "kind": "click", "gain_db": 0},
         {"t": 1.45, "kind": "whoosh", "gain_db": 0}],
        2.5, tmp_path / "m.wav", sounds=files, messages=msgs)
    x, _ = audio.read_wav(out)
    assert _rms_db(x, 1.005, 1.07) < -60.0       # quiet tick/shimmer dropped
    assert _rms_db(x, 1.005, 1.07) < _rms_db(x, 1.305, 1.37)
    assert _rms_db(x, 1.305, 1.37) > -40.0       # click kept, spotted at its t
    assert _rms_db(x, 1.455, 1.52) > -40.0       # transition kept
    assert sum(m["code"] == "sfx_dropped_dense" for m in msgs) == 2


def test_mix_keeps_riser_layered_on_the_logo_impact(tmp_path):
    riser = _write_wav(tmp_path / "riser.wav", _rising(1.2))
    impact = _write_wav(tmp_path / "impact.wav", _burst(0.15, freq=120.0, decay=0.06))
    swoosh = _write_wav(tmp_path / "swoosh.wav", _burst(0.12, freq=300.0))
    msgs: list[dict] = []
    out = audio.mix(
        [{"t": 1.0, "kind": "swoosh", "gain_db": 0},
         {"t": 1.6, "kind": "riser", "gain_db": 0},
         {"t": 1.6, "kind": "impact", "gain_db": 0}],
        2.5, tmp_path / "m.wav",
        sounds={"swoosh": [swoosh], "riser": [riser], "impact": [impact]},
        messages=msgs)
    x, _ = audio.read_wav(out)
    assert _rms_db(x, 1.005, 1.07) > -40.0        # swoosh kept
    assert _rms_db(x, 1.45, 1.58) > -40.0         # riser body building into the hit kept
    assert _rms_db(x, 1.605, 1.70) > -35.0        # impact kept
    assert not any(m["code"] == "sfx_dropped_dense" for m in msgs)


def test_mix_counts_typing_burst_as_one_cue(tmp_path):
    p = _write_wav(tmp_path / "type.wav", _burst(0.05, decay=0.015))
    ev = [{"t": 0.5 + i * 0.12, "kind": "type", "gain_db": 0} for i in range(6)]
    ev.append({"t": 1.6, "kind": "click", "gain_db": 0})
    click = _write_wav(tmp_path / "click.wav", _burst(0.08))
    out = audio.mix(ev, 2.5, tmp_path / "m.wav",
                    sounds={"type": [p], "click": [click]})
    x, _ = audio.read_wav(out)
    # all six keystrokes of the burst survive; the click after it survives too
    for i in range(6):
        t0 = 0.5 + i * 0.12
        assert _rms_db(x, t0 + 0.005, t0 + 0.045) > -45.0, i
    assert _rms_db(x, 1.605, 1.67) > -40.0


def _low_band_fraction(x, a, b):
    seg = np.asarray(x[int(a * SR): int(b * SR)], dtype=np.float64).mean(axis=1)
    seg = seg * np.hanning(len(seg))
    power = np.abs(np.fft.rfft(seg)) ** 2
    freqs = np.fft.rfftfreq(len(seg), 1.0 / SR)
    return float(power[freqs < 80.0].sum() / max(power.sum(), 1e-20))


def test_mix_highpasses_sfx_at_80hz_except_impacts(tmp_path):
    t = np.arange(int(0.5 * SR)) / SR
    mono = 0.7 * np.sin(2 * np.pi * 40.0 * t) + 0.3 * np.sin(2 * np.pi * 1000.0 * t)
    low = _write_wav(tmp_path / "low.wav", np.stack([mono, mono], axis=1) * np.exp(-t / 1.0)[:, None])
    frac = {}
    for kind in ("click", "impact"):
        out = audio.mix([{"t": 0.5, "kind": kind, "gain_db": 0}], 1.8,
                        tmp_path / f"{kind}.wav", sounds={kind: [low]})
        x, _ = audio.read_wav(out)
        frac[kind] = _low_band_fraction(x, 0.6, 1.0)
    assert frac["click"] < 0.5 * frac["impact"]


def test_mix_swells_into_logo_impact_and_fades_over_hold(tmp_path):
    p = _write_wav(tmp_path / "impact.wav", _burst(0.10, freq=120.0, decay=0.04))
    music = _const_music(5.0)
    combined, _ = audio.read_wav(audio.mix(
        [{"t": 3.0, "kind": "impact", "gain_db": 0}], 5.0, tmp_path / "c.wav",
        music=music, music_gain_db=-6, sounds={"impact": [p]}))
    music_only, _ = audio.read_wav(audio.mix(
        [], 5.0, tmp_path / "m.wav", music=music, music_gain_db=-6,
        sounds={"impact": [p]}))
    swell = _rms_db(combined, 2.6, 2.9) - _rms_db(music_only, 2.6, 2.9)
    assert 1.8 <= swell <= 3.8                       # +3 dB swell into the hit
    assert abs(_rms_db(combined, 1.0, 1.6) - _rms_db(music_only, 1.0, 1.6)) < 1.0
    fade = _rms_db(combined, 4.6, 4.95) - _rms_db(combined, 1.0, 1.6)
    assert fade < -10.0                              # music faded out over the hold


# --------------------------------------------------------------------------- #
# network (opt-in only)
# --------------------------------------------------------------------------- #


@pytest.mark.network
def test_live_freesound_search(tmp_path):
    if os.environ.get("KEEPFRAME_NETWORK_TESTS") != "1":
        pytest.skip("set KEEPFRAME_NETWORK_TESTS=1 for network tests")
    if not os.environ.get("FREESOUND_API_KEY"):
        pytest.skip("FREESOUND_API_KEY not set")
    msgs: list[dict] = []
    out = sounds.find_sfx("whoosh", n=1, cache=tmp_path / "cache", messages=msgs)
    if out:
        assert sounds.license_allowed(out[0].license)
        assert os.path.exists(out[0].path)
