"""keepframe launch: reference + prompt + URL → launch video (MP4 with sound). Fail soft: every step reports messages."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path


def _msg(out: list, code: str, text: str) -> None:
    out.append({"code": code, "text": text})


def _music_bed(audio, board: dict, events: list[dict]):   # tests only: the pipeline uses licensed recordings
    """Music whose final hit lands on the logo impact: generate whole bars past it, then trim whole beats off the head
    so beats stay on the shot grid (cuts are on beats from t=0)."""
    import math
    import numpy as np
    beat = 60 / board["bpm"]
    bar = 4 * beat
    hits = [e["t"] for e in events if e["kind"] == "impact"]
    T = hits[-1] if hits else board["duration"]
    bars = max(3, math.ceil(T / bar) + 1)
    bed = audio.music(board["bpm"], bars * bar + 0.9 * bar, seed=0)
    trim = round(((bars - 1) * bar - T) / beat) * beat
    bed = bed[int(round(trim * audio.SR)):]
    need = int(round((board["duration"] + 1.0) * audio.SR))
    return np.pad(bed, ((0, max(0, need - len(bed))), (0, 0)))[:need]


def run(out_dir: Path, *, ref: Path | None = None, url: str | None = None, prompt: str = "",
        size=(1920, 1080), fps: int = 30, duration: float | None = None, samples: int = 16,
        sound: bool = True, gpu: bool = True, product: dict | None = None, board: dict | None = None,
        workspace: Path | None = None, reuse: bool = False, render_video: bool = True,
        use_read: bool = True, qc_pass: bool = True, music: Path | None = None) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    msgs: list[dict] = []
    timing: dict[str, float] = {}
    t = time.time()

    cached = out_dir / "product" / "product.json"
    if product is None and reuse and cached.exists():
        product = json.loads(cached.read_text(encoding="utf-8"))
    if product is None:
        from .ingest import ingest
        product = ingest(url, prompt, out_dir / "product")
        msgs += product.get("messages", [])
    # screenshots without a DOM spec are rebuilt from pixels (OCR + panels), kept only when the static render matches
    try:
        from .uirecreate import fidelity, recreate
        pdir = out_dir / "product"
        changed = False
        for sh in product.get("screenshots") or []:
            if sh.get("kind") != "ui":
                continue
            if sh.get("spec"):   # DOM specs: measure how well they rebuild the capture (story drops poor ones)
                spath = pdir / sh["spec"]
                try:
                    ui0 = json.loads(spath.read_text(encoding="utf-8"))
                    if (ui0.get("fidelity") or {}).get("l1") is None:
                        u2 = json.loads(json.dumps(ui0))
                        for n in u2.get("nodes", []):
                            if n.get("crop") and not str(n["crop"]).startswith("file:"):
                                n["crop"] = (pdir / n["crop"]).resolve().as_uri()
                        f0 = fidelity(u2, pdir / sh["path"])
                        if f0.get("l1") is not None:
                            ui0["fidelity"] = {k: f0.get(k) for k in ("l1", "regions_bad")}
                            spath.write_text(json.dumps(ui0, indent=1, ensure_ascii=False), encoding="utf-8")
                except Exception as e:  # noqa: BLE001
                    _msg(msgs, "ui_fidelity_failed", repr(e)[:200])
                continue
            spec_rel = str(Path(sh["path"]).with_suffix(".json")).replace("\\", "/")
            ui = recreate(pdir / sh["path"], pdir / spec_rel, pdir / Path(sh["path"]).parent)
            fid = fidelity(ui, pdir / sh["path"]) if ui.get("nodes") else {}
            if fid.get("l1") is not None and fid["l1"] <= 0.06:
                ui["fidelity"] = {k: fid[k] for k in ("l1", "regions_bad")}
                for n in ui.get("nodes", []):   # recreate() writes crops relative to the assets dir; specs use product-relative
                    if n.get("crop") and not str(n["crop"]).startswith(("file:", str(Path(sh["path"]).parent))):
                        n["crop"] = (Path(sh["path"]).parent / n["crop"]).as_posix()
                (pdir / spec_rel).write_text(json.dumps(ui, indent=1, ensure_ascii=False), encoding="utf-8")
                sh["spec"] = spec_rel; changed = True
        if changed:
            (pdir / "product.json").write_text(json.dumps(product, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - screenshots stay usable
        _msg(msgs, "ui_recreate_failed", repr(e)[:300])
    timing["ingest"] = round(time.time() - t, 1); t = time.time()

    style, rd = None, None
    if ref:
        from .read import read
        from .style import measure
        style = measure(Path(ref))
        (out_dir / "style.json").write_text(json.dumps(style, indent=1), encoding="utf-8")
        ws0 = workspace or (Path(os.environ["KEEPFRAME_WORKSPACE"]) if os.environ.get("KEEPFRAME_WORKSPACE") else None)
        rd = read(Path(ref), out_dir, ws0) if use_read else {"_source": "off"}
        (out_dir / "read.json").write_text(json.dumps(rd, indent=1), encoding="utf-8")
    timing["style"] = round(time.time() - t, 1); t = time.time()

    track, used_sounds = None, []
    if music is None and sound:
        # no user track: find a licensed one on the web (Freesound / Incompetech via sounds.py); never synthesise
        try:
            from .sounds import find_music
            bpm_hint = ((style or {}).get("tempo") or {}).get("bpm")
            energy = (rd or {}).get("energy") or ("calm" if (style or {}).get("motion_mean", 0.01) < 0.006 else "medium")
            # the read's energy and theme choose the music's feel; the reference tempo is the bpm hint
            mood = {"calm": "calm ambient electronic minimal", "energetic": "upbeat bright driving electronic",
                    "medium": "uplifting corporate electronic"}.get(energy, "uplifting corporate electronic")
            found = find_music(bpm=bpm_hint, mood=mood, min_duration=max(30, (duration or 20) + 5), n=2)
            # a product launch never sounds like horror or comedy
            bad = {"eerie", "unnerving", "scary", "suspenseful", "somber", "humorous", "creepy", "sad", "dark"}
            found = [f for f in found if not bad & {t.lower() for t in (f.tags or ())}][:1] or found[:1]
            if found:
                music = Path(found[0].path); used_sounds.append(found[0])
            else:
                _msg(msgs, "music_not_found", "no licensed music found; the video has SFX only")
        except Exception as e:  # noqa: BLE001
            _msg(msgs, "music_search_failed", repr(e)[:300])
    if music:   # the track sets the beat grid; its drop/downbeat lands on the logo hit
        from .beats import analyse
        track = analyse(Path(music))
        msgs += track.get("messages", [])
        if track.get("bpm"):
            style = {**(style or {}), "tempo": {"bpm": track["bpm"], "conf": 1.0}}
    if board is None:
        from .story import board as make_board
        board = make_board(product, style, size=size, fps=fps, duration=duration, root=out_dir / "product", read=rd)
        from .copy import rewrite
        ws = workspace or (Path(os.environ["KEEPFRAME_WORKSPACE"]) if os.environ.get("KEEPFRAME_WORKSPACE") else None)
        msgs += rewrite(board, product, prompt, ws)
    if (rd or {}).get("background") == "photo" and not board["theme"].get("photo"):
        # the reference grounds shots on photography (Codex end card): a commercial-use photo from Openverse
        from .images import find_photo
        q = "calm landscape sky" if (rd or {}).get("energy") != "energetic" else "abstract light city night"
        ph = find_photo(q, wide=board["size"][0] >= board["size"][1], messages=msgs)
        if ph:
            board["theme"]["photo"] = Path(ph[0].path).resolve().as_uri(); used_sounds.append(ph[0])
            for s in board["shots"]:
                if s["template"] in ("logo", "blur_title", "orbs") or s is board["shots"][-1]:
                    s["params"]["photo"] = True
    (out_dir / "storyboard.json").write_text(json.dumps(board, indent=1, ensure_ascii=False), encoding="utf-8")
    if not render_video:
        return {"storyboard": str(out_dir / "storyboard.json"), "messages": msgs}

    from .compose import compose
    from .render import encode, render
    qc_log = []
    if qc_pass:
        from . import qc
        for _ in range(2):   # preview ? repair ? preview: dead air at shot starts, layout defects reported
            try:
                rep = qc.preview(board, out_dir, gpu=gpu)
            except Exception as e:  # noqa: BLE001
                _msg(msgs, "qc_failed", repr(e)[:300]); break
            fixed = qc.repair(board, rep["issues"])
            qc_log.append({"issues": rep["issues"], "repaired": fixed})
            if not fixed:
                break
        (out_dir / "qc.json").write_text(json.dumps(qc_log, indent=1, ensure_ascii=False), encoding="utf-8")
        (out_dir / "storyboard.json").write_text(json.dumps(board, indent=1, ensure_ascii=False), encoding="utf-8")
        timing["qc"] = round(time.time() - t, 1); t = time.time()
    html = compose(board, out_dir / "page.html")
    r = render(html, board["size"], board["fps"], board["duration"], out_dir / "render", samples=samples, gpu=gpu)
    msgs += r["messages"]
    silent = encode(Path(r["frames_dir"]), board["fps"], out_dir / "video_silent.mp4")
    timing["render"] = round(time.time() - t, 1); t = time.time()

    final = silent
    events = r["events"]
    (out_dir / "events.json").write_text(json.dumps(events, indent=1), encoding="utf-8")
    if sound:
        try:
            from . import audio
            from .sounds import pick_for_events, write_credits
            bed = None
            if track:
                hits = [e["t"] for e in events if e["kind"] == "impact"]
                bed = audio.fit_music(Path(music), board["duration"] + 1.0, hits[-1] if hits else board["duration"] * 0.8, track)
            sfx = pick_for_events(events)   # licensed recordings found on the web, cached; no synthesis
            used_sounds += [v for vs in sfx.values() for v in vs]
            wav = audio.mix(events, board["duration"] + 1.0, out_dir / "mix.wav", music=bed, sounds=sfx)
            final = audio.mux(silent, wav, out_dir / "launch.mp4")
            write_credits(used_sounds, out_dir)
        except Exception as e:  # noqa: BLE001 - a silent video is still a result
            _msg(msgs, "sound_failed", repr(e))
    timing["sound"] = round(time.time() - t, 1)
    result = {"video": str(final), "storyboard": str(out_dir / "storyboard.json"), "messages": msgs,
              "timing_s": timing, "render_stats": r["stats"],
              "qc": {"final_issues": qc_log[-1]["issues"] if qc_log else None, "repairs": sum(len(q["repaired"]) for q in qc_log)}}
    (out_dir / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result
