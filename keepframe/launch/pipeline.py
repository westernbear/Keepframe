"""keepframe launch: reference + prompt + URL → launch video (MP4 with sound). Fail soft: every step reports messages."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Callable, Literal, Sequence


def _msg(out: list, code: str, text: str) -> None:
    out.append({"code": code, "text": text})


def _workspace(workspace: Path | None) -> Path | None:
    return workspace or (Path(os.environ["KEEPFRAME_WORKSPACE"]) if os.environ.get("KEEPFRAME_WORKSPACE") else None)



def _notify(cb: Callable[[str, str | None], None] | None, stage: str, detail: str | None = None) -> None:
    if cb is not None:
        cb(stage, detail)


def run(out_dir: Path, *, ref: Path | None = None, url: str | None = None, prompt: str = "",
        size=(1920, 1080), fps: int = 30, duration: float | None = None, samples: int = 16,
        sound: bool = True, gpu: bool = True, product: dict | None = None, board: dict | None = None,
        workspace: Path | None = None, reuse: bool = False, render_video: bool = True,
        use_read: bool = True, qc_pass: bool = True, music: Path | None = None,
        logo: Path | None = None, assets: Sequence[Path] = (), brand_color: str | None = None,
        blueprint_only: bool = False, run_verify: bool = True, ocr_ref: bool = False,
        progress_cb: Callable[[str, str | None], None] | None = None,
        engine: Literal["auto", "aes"] = "auto", aes_bin: str | Path | None = None,
        mode: Literal["template", "aes_agent"] = "template") -> dict:
    from .render import effective_launch_engine
    resolved_engine: Literal["aes"] = effective_launch_engine(engine, aes_bin)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    msgs: list[dict] = []
    timing: dict[str, float] = {}
    t = time.time()

    _notify(progress_cb, "ingest", url or "prompt")
    cached = out_dir / "product" / "product.json"
    if product is None and reuse and cached.exists():
        product = json.loads(cached.read_text(encoding="utf-8"))
    if product is None:
        from .ingest import ingest
        product = ingest(url, prompt, out_dir / "product")
        msgs += product.get("messages", [])

    # Parse multilingual prompt brief & merge into product, then ingest user assets (skip when reusing finalized board)
    br: dict | None = None
    skip_prep = bool(board is not None and reuse and cached.exists())
    if not skip_prep:
        try:
            from .brief import merge_brief, parse_brief
            br = parse_brief(prompt, product)
            product = merge_brief(product, br, brand_color=brand_color)
            (out_dir / "product").mkdir(parents=True, exist_ok=True)
            (out_dir / "product" / "product.json").write_text(json.dumps(product, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            _msg(msgs, "brief_parse_failed", repr(e)[:300])

        if logo is not None or assets:
            try:
                from .assets import ingest_user_assets
                product = ingest_user_assets(product, out_dir / "product", logo=Path(logo) if logo else None,
                                             assets=[Path(a) for a in assets])
            except Exception as e:  # noqa: BLE001
                _msg(msgs, "user_assets_failed", repr(e)[:300])

    # screenshots without a DOM spec are rebuilt from pixels (OCR + panels), kept only when the static render matches
    if not skip_prep:
      try:
        from .uirecreate import fidelity, recreate
        pdir = out_dir / "product"
        changed = False
        for sh in product.get("screenshots") or []:
            if sh.get("kind") != "ui" or sh.get("from_clip") or sh.get("user_uploaded"):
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

    _notify(progress_cb, "blueprint", Path(ref).name if ref else None)
    style, rd, bp = None, None, None
    bp_cached = out_dir / "blueprint.json"
    dossier = None
    if mode == "aes_agent" and ref and not blueprint_only:
        from .assimilate import assimilate_reference
        _notify(progress_cb, "assimilate", Path(ref).name)
        dossier = assimilate_reference(Path(ref), out_dir / "dossier", workspace=_workspace(workspace),
                                       use_vlm=use_read, ocr_ref=ocr_ref)
        msgs += dossier.get("messages", [])
        if dossier.get("error"):
            return {"ok": False, "error": dossier["error"], "messages": msgs, "engine": resolved_engine}
        bp = style = dossier["blueprint"]
        bp_cached.write_text(json.dumps(bp, indent=1, ensure_ascii=False), encoding="utf-8")
    elif reuse and bp_cached.exists():
        try:
            bp = json.loads(bp_cached.read_text(encoding="utf-8"))
            style = bp
            rd = bp.get("read")
        except Exception:  # noqa: BLE001
            bp = None
    if ref and bp is None:
        from .blueprint import extract_blueprint
        ws0 = _workspace(workspace)
        bp = extract_blueprint(Path(ref), out_dir=out_dir, workspace=ws0, use_vlm=use_read, ocr_ref=ocr_ref)
        msgs += bp.get("messages", [])
        style = bp
        (out_dir / "style.json").write_text(json.dumps(style, indent=1, ensure_ascii=False), encoding="utf-8")
        rd = bp.get("read") or {"_source": "off"}
        (out_dir / "read.json").write_text(json.dumps(rd, indent=1, ensure_ascii=False), encoding="utf-8")
    timing["style"] = round(time.time() - t, 1); t = time.time()

    if blueprint_only:
        return {"blueprint": str(out_dir / "blueprint.json") if bp else None,
                "data": bp, "messages": msgs, "timing_s": timing, "engine": resolved_engine}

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
            found = find_music(bpm=bpm_hint, mood=mood, min_duration=max(30, (duration or 20) + 5), n=2, messages=msgs)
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

    if mode == "aes_agent":
        from .aes_agent import run_aes_agent
        ws0 = _workspace(workspace)
        dossier = dossier or {"schema": "keepframe.dossier/1", "blueprint": bp or {}, "grammar": {"_source": "none"}}
        _notify(progress_cb, "aes_agent", "synthesizing ae.comp")
        agent_res = run_aes_agent(
            dossier,
            product,
            prompt,
            out_dir,
            size=(int(size[0]), int(size[1])),
            fps=int(fps),
            duration=duration,
            workspace=ws0,
            aes_bin=aes_bin,
            render_final=render_video,
            samples=samples,
            music_path=Path(music) if music else None,
            beat_info=track,
            product_root=out_dir / "product",
        )
        if agent_res.get("timeline_match") is False:
            _msg(msgs, "timeline_mismatch", "Draft only. The edit differs from the reference. See critique.sequence.")
        res_out = {
            "engine": resolved_engine,
            "mode": "aes_agent",
            "dossier": str(out_dir / "dossier" / "dossier.json") if ref else None,
            "program": agent_res.get("program"),
            "video": agent_res.get("mp4"),
            "music": agent_res.get("music") or (str(music) if music else None),
            "best_score": agent_res.get("best_score"),
            "timeline_match": agent_res.get("timeline_match"),
            "error": agent_res.get("error"),
            "critique": agent_res.get("critique"),
            "ok": agent_res.get("ok"),
            "messages": msgs,
            "timing_s": timing,
        }
        (out_dir / "result.json").write_text(json.dumps(res_out, indent=1, ensure_ascii=False), encoding="utf-8")
        return res_out

    _notify(progress_cb, "storyboard", None)
    if board is None:
        from .story import board as make_board
        track_bpm = (track or {}).get("bpm") if music else None
        board = make_board(product, style, size=size, fps=fps, duration=duration,
                           root=out_dir / "product", read=rd, blueprint=bp, brief=br, bpm=track_bpm)
        from .copy import rewrite
        ws = _workspace(workspace)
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
        return {"storyboard": str(out_dir / "storyboard.json"),
                "blueprint": str(out_dir / "blueprint.json") if bp else None, "messages": msgs,
                "engine": resolved_engine}

    from .render import encode, render
    try:
        _notify(progress_cb, "qc", None)
        qc_log = []
        if qc_pass:
            from . import qc
            for _ in range(2):   # preview ? repair ? preview: dead air at shot starts, layout defects reported
                try:
                    rep = qc.preview(board, out_dir, gpu=gpu, engine=resolved_engine, aes_bin=aes_bin)
                except Exception as e:  # noqa: BLE001
                    _msg(msgs, "qc_failed", repr(e)[:300]); break
                fixed = qc.repair(board, rep["issues"])
                qc_log.append({"issues": rep["issues"], "repaired": fixed})
                if not fixed:
                    break
            shutil.rmtree(out_dir / "qc_render", ignore_errors=True)
            shutil.rmtree(out_dir / "qc_scene", ignore_errors=True)
            (out_dir / "qc.json").write_text(json.dumps(qc_log, indent=1, ensure_ascii=False), encoding="utf-8")
            (out_dir / "storyboard.json").write_text(json.dumps(board, indent=1, ensure_ascii=False), encoding="utf-8")
            timing["qc"] = round(time.time() - t, 1); t = time.time()
        _notify(progress_cb, "render", None)
        from .lower import lower
        low = lower(board, out_dir / "scene", samples=samples, shutter=0.5)
        msgs += low.messages
        r = render(None, board["size"], board["fps"], board["duration"], out_dir / "render", samples=samples,
                   gpu=gpu, engine=resolved_engine, scene_dir=low.scene_dir, aes_bin=aes_bin)
        msgs += r["messages"]
        silent = encode(Path(r["frames_dir"]), board["fps"], out_dir / "video_silent.mp4")
        timing["render"] = round(time.time() - t, 1); t = time.time()

        final = silent
        events = r["events"]
        (out_dir / "events.json").write_text(json.dumps(events, indent=1), encoding="utf-8")
        if sound:
            _notify(progress_cb, "sound", None)
            try:
                from . import audio
                from .sounds import pick_for_events, write_credits
                bed = None
                if track:
                    hits = [e["t"] for e in events if e["kind"] == "impact"]
                    bed = audio.fit_music(Path(music), board["duration"] + 1.0, hits[-1] if hits else board["duration"] * 0.8, track)
                sfx = pick_for_events(events, messages=msgs)   # licensed recordings found on the web, cached; no synthesis
                used_sounds += [v for vs in sfx.values() for v in vs]
                wav = audio.mix(events, board["duration"] + 1.0, out_dir / "mix.wav", music=bed, sounds=sfx, messages=msgs)
                final = audio.mux(silent, wav, out_dir / "launch.mp4")
                write_credits(used_sounds, out_dir)
            except Exception as e:  # noqa: BLE001 - a silent video is still a result
                _msg(msgs, "sound_failed", repr(e))
        timing["sound"] = round(time.time() - t, 1); t = time.time()
    finally:   # scratch folders: frames, events and sound are done, even on failure
        for scratch in ("scene", "qc_scene", "qc_render"):
            shutil.rmtree(out_dir / scratch, ignore_errors=True)

    _notify(progress_cb, "verify", None)
    sheet_path: Path | None = None
    try:
        from .evaluate import sheet as make_sheet
        sheet_path = make_sheet(Path(final), out_dir / "contact_sheet.jpg", step_s=max(0.5, board["duration"] / 16.0), cols=4, width=320)
    except Exception as e:  # noqa: BLE001
        _msg(msgs, "sheet_failed", repr(e)[:200])

    verification: dict | None = None
    if run_verify:
        try:
            from .verify import verify_launch
            final_issues = qc_log[-1]["issues"] if qc_log else []
            verification = verify_launch(
                Path(final),
                ref_video=Path(ref) if ref else None,
                board=board,
                blueprint=bp,
                product=product,
                qc_issues=final_issues,
                require_audio=False,
            )
            (out_dir / "verification.json").write_text(json.dumps(verification, indent=1, ensure_ascii=False), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            _msg(msgs, "verify_failed", repr(e)[:300])
    timing["verify"] = round(time.time() - t, 1)

    result = {
        "engine": resolved_engine,
        "video": str(final),
        "storyboard": str(out_dir / "storyboard.json"),
        "blueprint": str(out_dir / "blueprint.json") if (out_dir / "blueprint.json").exists() else None,
        "verification": str(out_dir / "verification.json") if (out_dir / "verification.json").exists() else None,
        "contact_sheet": str(sheet_path) if sheet_path and sheet_path.exists() else None,
        "messages": msgs,
        "timing_s": timing,
        "render_stats": r["stats"],
        "qc": {"final_issues": qc_log[-1]["issues"] if qc_log else None, "repairs": sum(len(q["repaired"]) for q in qc_log)},
    }
    (out_dir / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    return result
