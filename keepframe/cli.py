from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .compose.composer import compose
from .ir.store import load_scene, save_scene
from .ir.synth import make_synthetic_scene
from .log import configure, get
from .render.renderer import effective_backend, render, render_result_from_json
from .review.corrections import CORRECTION_OPS
from .verify.verifier import verify


def score_sheet(scene, root: Path, out: Path, n: int = 6) -> list[int]:
    """Six evenly spaced frames, numbered and ruled every 100 px, to check a score against what the frames show."""
    import cv2, numpy as np
    from .ir.synth import render_frames
    frames = sorted({round(i * (scene.frames - 1) / (n - 1)) for i in range(n)})
    tiles = []
    for f, img in zip(frames, render_frames(scene, root, frames)):
        t = cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        for x in range(100, t.shape[1], 100):
            cv2.line(t, (x, 0), (x, 8), (0, 0, 255), 1); cv2.putText(t, str(x), (x + 2, 20), cv2.FONT_HERSHEY_PLAIN, 0.8, (0, 0, 255), 1)
        for y in range(100, t.shape[0], 100):
            cv2.line(t, (0, y), (8, y), (0, 0, 255), 1); cv2.putText(t, str(y), (10, y + 4), cv2.FONT_HERSHEY_PLAIN, 0.8, (0, 0, 255), 1)
        for colour, width in (((0, 0, 0), 3), ((255, 255, 255), 1)):
            cv2.putText(t, f"f{f}", (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, colour, width)
        tiles.append(t)
    tiles += [np.zeros_like(tiles[0])] * (len(tiles) % 2)
    cv2.imwrite(str(out), np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)]))
    return frames


def _render_project(a) -> int:
        import shutil, subprocess
        from .ir.store import current_scene, load_project
        proj_root, out_dir = Path(a.project), Path(a.out)
        proj = load_project(proj_root)
        out_dir.mkdir(parents=True, exist_ok=True)
        scene_rows: list[dict] = []
        clip_paths: list[Path] = []
        frame_dirs: list[Path] = []
        loaded_scenes: list = []
        transitions_out: list[dict | None] = []
        clip_durs: list[float] = []
        all_passed = True
        for ref_item in proj.scenes:
            sc, ver = current_scene(proj_root, ref_item.id)
            sdir = (proj_root / ver.scene_file).parent
            sc_out = out_dir / ref_item.id
            sc_out.mkdir(parents=True, exist_ok=True)
            res = render(None, sc, sc_out / "frames", mp4=bool(a.mp4), probe=True, scene_dir=sdir)
            rep = verify(sc, sdir, render_result=res)
            (sc_out / "verify.json").write_text(rep.model_dump_json(indent=2), encoding="utf-8")
            all_passed = all_passed and rep.passed
            scene_rows.append({
                "scene": ref_item.id,
                "version": ver.id,
                "frames": sc.frames,
                "fps": sc.fps,
                "passed": rep.passed,
                "keep_pass_rate": rep.keep_pass_rate,
                "layer_probe_complete": rep.layer_probe_complete,
                "layer_max_err_px": rep.layer_max_err_px,
            })
            if a.mp4 and res.mp4 is not None:
                clip_paths.append(res.mp4)
                fdir = sc_out / "frames" / "frames"
                frame_dirs.append(fdir if fdir.is_dir() else res.mp4)
                loaded_scenes.append(sc)
                transitions_out.append(ref_item.transition_out)
                clip_durs.append(sc.frames / sc.fps)
        mp4_out = None
        if a.mp4 and clip_paths:
            if shutil.which("ffmpeg") is None:
                raise RuntimeError("ffmpeg not found on PATH")
            mp4_out = out_dir / "render.mp4"
            if len(clip_paths) == 1:
                shutil.copyfile(clip_paths[0], mp4_out)
            elif a.transition == "cut" or a.transition_s <= 0:
                concat_list = out_dir / "concat.txt"
                concat_list.write_text(
                    "\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths) + "\n",
                    encoding="utf-8",
                )
                subprocess.run([
                    "ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(concat_list), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
                    "-movflags", "+faststart", str(mp4_out),
                ], check=True)
            elif a.transition in ("continuity", "portal", "spatial"):
                from .render.stitch import stitch_scenes_continuity
                stitch_scenes_continuity(
                    loaded_scenes,
                    frame_dirs,
                    transitions_out,
                    mp4_out,
                    mode_override=a.transition,
                    transition_s=float(a.transition_s),
                )
            else:
                fade_s = min(float(a.transition_s), 0.4 * min(clip_durs))
                fps_val = float(scene_rows[0]["fps"]) if scene_rows else 30.0
                cmd = ["ffmpeg", "-y", "-loglevel", "error"]
                for p in clip_paths:
                    cmd.extend(["-i", str(p)])
                filters: list[str] = [
                    f"[{i}:v]settb=AVTB,fps={fps_val:g},format=yuv420p[s{i}]"
                    for i in range(len(clip_paths))
                ]
                prev = "[s0]"
                elapsed = clip_durs[0]
                for i in range(1, len(clip_paths)):
                    offset = max(0.0, elapsed - fade_s)
                    out_lbl = "[vout]" if i == len(clip_paths) - 1 else f"[v{i}]"
                    filters.append(f"{prev}[s{i}]xfade=transition=fade:duration={fade_s:.4f}:offset={offset:.4f}{out_lbl}")
                    prev = out_lbl
                    elapsed = offset + clip_durs[i]
                cmd.extend([
                    "-filter_complex", ";".join(filters), "-map", "[vout]",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
                    "-movflags", "+faststart", str(mp4_out),
                ])
                subprocess.run(cmd, check=True)
        summary = {"passed": all_passed, "scenes": scene_rows, "mp4": str(mp4_out) if mp4_out else None}
        (out_dir / "render_project.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2))
        return 0 if all_passed else 1


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="keepframe")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("synth"); s.add_argument("--out", required=True); s.add_argument("--seed", type=int, default=1)
    s.add_argument("--frames", type=int, default=60); s.add_argument("--no-text", action="store_true")
    sc = sub.add_parser("score", help="print a scene as a Motion Score (keepframe.score/2)")
    sc.add_argument("--scene", required=True); sc.add_argument("--out", default=None)
    sc.add_argument("--sheet", default=None, help="also write rendered frames with frame labels and a 100 px ruler (PNG)")
    c = sub.add_parser("compose"); c.add_argument("--scene", required=True); c.add_argument("--out", required=True)
    kf = sub.add_parser("kfscript", help="emit a kf-script page (and the agent view) for a scene; --check renders it vs the source")
    kf.add_argument("--scene", required=True); kf.add_argument("--out", required=True); kf.add_argument("--view", default=None)
    kf.add_argument("--check", action="store_true"); kf.add_argument("--every", type=int, default=4)
    r = sub.add_parser("render"); r.add_argument("--scene", required=True); r.add_argument("--html", default=None)
    r.add_argument("--out", required=True); r.add_argument("--frames", default=None); r.add_argument("--mp4", action="store_true")
    r.add_argument("--backend", choices=["aes", "auto"], default=None,
                   help="renderer: aes (aesthetic-plusplus, the only render backend); KEEPFRAME_RENDER_BACKEND overrides")
    r.add_argument("--aes-bin", default=None, help="path to the aes binary (default: KEEPFRAME_AES_BIN, then PATH)")
    r.add_argument("--spp", type=int, default=None, help="aes path-trace samples per pixel for 3D elements (default 64)")
    v = sub.add_parser("verify"); v.add_argument("--scene", required=True); v.add_argument("--render-json", default=None)
    v.add_argument("--reference", default=None)
    v.add_argument("--probe-backend", choices=["none", "aes"], default=None,
                   help="layer-geometry probe: aes (default, via aes inspect) or none; KEEPFRAME_VERIFY_PROBE overrides")
    v.add_argument("--aes-bin", default=None)
    g = sub.add_parser("gate-m1"); g.add_argument("--out", required=True); g.add_argument("--n", type=int, default=20)
    an = sub.add_parser("analyze"); an.add_argument("--video", required=True); an.add_argument("--start", type=int, default=0)
    an.add_argument("--end", type=int, required=True); an.add_argument("--out", required=True); an.add_argument("--copy", default=None)
    an.add_argument("--no-ocr", action="store_true"); an.add_argument("--no-refine", action="store_true"); an.add_argument("--bg", default=None)
    an.add_argument("--ui", action="store_true")
    an.add_argument("--no-captions", action="store_true")
    an.add_argument("--ocr-max-side", type=int, default=None,
                    help="cap OCR detection's longest side in pixels (speed/accuracy trade-off; default: off)")
    co = sub.add_parser("correct"); co.add_argument("--root", required=True); co.add_argument("--scene", default="s1")
    co.add_argument("--op", required=True, choices=list(CORRECTION_OPS)); co.add_argument("--args", required=True)
    g2 = sub.add_parser("gate-m2"); g2.add_argument("--out", required=True); g2.add_argument("--n", type=int, default=20)
    g2r = sub.add_parser("gate-m2-real"); g2r.add_argument("--clips", required=True); g2r.add_argument("--out", required=True)
    g2r.add_argument("--max-frames", type=int, default=150)
    g2r.add_argument("--render-check", action="store_true")
    ed = sub.add_parser("edit")
    ed.add_argument("--root", required=True)
    ed.add_argument("--scene", default="s1")
    ed.add_argument("--prompt", required=True)
    ed.add_argument("--attach", default=None)
    ed.add_argument("--element", default=None)
    ed.add_argument("--confirm", action="store_true")
    ed.add_argument("--choice", action="append", default=[])
    g3 = sub.add_parser("gate-m3"); g3.add_argument("--out", required=True); g3.add_argument("--n", type=int, default=8)
    ee = sub.add_parser("eval-edits", help="edit-after checks on synthetic references and/or gold-titled clips")
    ee.add_argument("--clips", default=None); ee.add_argument("--gold", default=None); ee.add_argument("--out", required=True)
    ee.add_argument("--max-frames", type=int, default=150); ee.add_argument("--baseline", default=None)
    ee.add_argument("--synthetic", type=int, default=6); ee.add_argument("--reuse", action="store_true")
    ee.add_argument("--font-samples", type=int, default=60, help="font-matching samples (make_font_sample) with the synthetic set")
    ee.add_argument("--clip", action="extend", nargs="+", default=None, help="only these clips (stem or file name)")
    ee.add_argument("--renderer", choices=["aes", "numpy"], default="aes"); ee.add_argument("--strict", action="store_true")
    ee.add_argument("--refine", action=argparse.BooleanOptionalAction, default=None,
                    help="sprite refine (default: off for synthetic, analysis default for clips)")
    rt = sub.add_parser("eval-roundtrip", help="synthetic reference pages → analysis → kf-script → diff against the truth")
    rt.add_argument("--out", required=True); rt.add_argument("--kinds", nargs="+", default=None); rt.add_argument("--seeds", type=int, default=1)
    rt.add_argument("--first-seed", type=int, default=1, help="seeds first-seed .. first-seed + seeds - 1")
    rt.add_argument("--reuse", action="store_true"); rt.add_argument("--gold", action="append", default=[], metavar="NAME=CLIP,ROOT")
    se = sub.add_parser("style-extract", help="extract a scene's style DNA")
    se.add_argument("--scene", required=True); se.add_argument("--dir", default=None)
    se.add_argument("--out", required=True)
    sd = sub.add_parser("style-diff", help="compare two style DNA JSONs")
    sd.add_argument("--a", required=True); sd.add_argument("--b", required=True)
    sd.add_argument("--ref-scene", default=None); sd.add_argument("--new-scene", default=None)
    bf = sub.add_parser("brand-fetch", help="fetch a site's brand identity")
    bf.add_argument("--url", required=True); bf.add_argument("--out", required=True)
    bf.add_argument("--browser-fallback", action="store_true")
    cr = sub.add_parser("create", help="create a project from a reference scene and a brand")
    cr.add_argument("--scene", required=True); cr.add_argument("--brand", required=True)
    cr.add_argument("--out", required=True); cr.add_argument("--brand-dir", default=None)
    cr.add_argument("--prompt", default=""); cr.add_argument("--plan", default=None)
    cr.add_argument("--llm", action="store_true")
    cr.add_argument("--brand-accent", action="store_true", help="apply the brand's accent colour")
    cr.add_argument("--no-fit", action="store_true", help="skip the text fit pass")
    cr.add_argument("--clean", action="store_true",
                    help="sanitize distorted text tracks, unify brand fonts, clean plate, and drop low-conf noise")
    cr.add_argument("--review", action="store_true", help="VLM rubric review of the created scene")
    rp = sub.add_parser("render-project", help="compose, render, verify, and optionally stitch every scene in project.json")
    rp.add_argument("--project", required=True)
    rp.add_argument("--out", required=True)
    rp.add_argument("--mp4", action="store_true")
    rp.add_argument("--transition", choices=["cut", "fade", "continuity", "portal", "spatial"], default="continuity")
    rp.add_argument("--transition-s", type=float, default=0.35)
    po = sub.add_parser("polish", help="deterministic quality checks on a scene")
    po.add_argument("--scene", required=True); po.add_argument("--out", default=None)
    ec = sub.add_parser("eval-create", help="synthetic creation gate")
    ec.add_argument("--out", required=True); ec.add_argument("--seeds", type=int, default=3)
    sv = sub.add_parser("serve"); sv.add_argument("--workspace", required=True); sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--admin", action=argparse.BooleanOptionalAction, default=True)
    fo = sub.add_parser("fonts", help="font registry"); fsub = fo.add_subparsers(dest="fonts_cmd", required=True)
    fl = fsub.add_parser("list", help="list uploaded and bundled font families"); fl.add_argument("--root", default=None)
    fl.add_argument("--script", choices=["latin", "hangul"], default=None)
    la = sub.add_parser("launch", help="reference + prompt + product URL → launch video with sound")
    la.add_argument("--out", required=True); la.add_argument("--ref", default=None); la.add_argument("--url", default=None)
    la.add_argument("--prompt", default=""); la.add_argument("--size", default="1920x1080"); la.add_argument("--fps", type=int, default=30)
    la.add_argument("--duration", type=float, default=None); la.add_argument("--samples", type=int, default=16, help="max motion-blur sub-frames (adaptive); 1 = off")
    la.add_argument("--no-sound", action="store_true"); la.add_argument("--cpu", action="store_true", help="software raster instead of the GPU")
    la.add_argument("--workspace", default=None, help="workspace whose LLM settings write the copy"); la.add_argument("--reuse", action="store_true", help="reuse product/product.json in --out")
    la.add_argument("--board-only", action="store_true", help="stop after storyboard.json")
    la.add_argument("--music", default=None, help="your licensed music track; the edit follows its beats")
    la.add_argument("--logo", default=None, help="user brand logo PNG/JPG/SVG")
    la.add_argument("--asset", action="append", default=[], help="user product UI image or demo video clip (repeatable)")
    la.add_argument("--brand-color", default=None, help="primary brand hex color override (e.g. #10b981)")
    la.add_argument("--blueprint-only", action="store_true", help="stop after extracting reference blueprint.json")
    la.add_argument("--no-verify", action="store_true", help="skip post-render verification")
    la.add_argument("--ocr-ref", action="store_true", help="run OCR on reference frames for originality check")
    la.add_argument("--engine", choices=["aes", "auto"], default="auto",
                    help="render engine: aes (aesthetic-plusplus, the only launch engine)")
    la.add_argument("--mode", choices=["template", "aes-agent"], default="template",
                    help="generation mode: template (legacy lowered templates) or aes-agent (closed-loop ae.comp synthesis)")
    la.add_argument("--aes-bin", default=None, help="path to the aesthetic++ aes binary")
    el = sub.add_parser("eval-launch", help="synthetic 2x2 reference-style launch video discrimination gate")
    el.add_argument("--out", required=True)
    el.add_argument("--ref-a", default=None)
    el.add_argument("--ref-b", default=None)
    el.add_argument("--cpu", action="store_true")
    return ap


def main(argv: list[str] | None = None) -> int:
    a = _build_parser().parse_args(argv)

    if a.cmd == "launch":
        from .launch.pipeline import run
        w, h = (int(v) for v in a.size.lower().split("x"))
        print(json.dumps(run(Path(a.out), ref=Path(a.ref) if a.ref else None, url=a.url, prompt=a.prompt, size=(w, h), fps=a.fps,
                             duration=a.duration, samples=a.samples, sound=not a.no_sound, gpu=not a.cpu,
                             workspace=Path(a.workspace) if a.workspace else None, reuse=a.reuse, render_video=not a.board_only,
                             music=Path(a.music) if a.music else None, logo=Path(a.logo) if a.logo else None,
                             assets=[Path(x) for x in a.asset], brand_color=a.brand_color,
                             blueprint_only=a.blueprint_only, run_verify=not a.no_verify,
                             ocr_ref=a.ocr_ref, engine=a.engine, aes_bin=a.aes_bin,
                             mode="aes_agent" if a.mode == "aes-agent" else "template"), indent=1, ensure_ascii=False))
        return 0
    if a.cmd == "eval-launch":
        from .launch.verify import eval_launch
        res = eval_launch(Path(a.out), ref_a=Path(a.ref_a) if a.ref_a else None,
                          ref_b=Path(a.ref_b) if a.ref_b else None, gpu=not a.cpu)
        print(json.dumps({"passed": res["passed"], "discrimination": res["discrimination"],
                          "matrix": res["matrix"]}, indent=2))
        return 0 if res["passed"] else 1
    if a.cmd == "fonts":
        from .fonts import FontRegistry
        reg = FontRegistry.for_project(a.root)
        for name in reg.families(script=a.script):
            f = reg.face(name, 400)
            print(f"{name}\t{f.source}\t{f.category}\t{f.weight_range[0]}-{f.weight_range[1]}\t{'hangul' if f.hangul else 'latin'}")
        return 0
    if a.cmd == "synth":
        out = Path(a.out)
        scene = make_synthetic_scene(out, seed=a.seed, frames=a.frames, with_text=not a.no_text)
        save_scene(scene, out / "scene.json"); print(out / "scene.json"); return 0
    if a.cmd == "score":
        from .ir.score import dumps, to_score
        scene = load_scene(Path(a.scene))
        text = dumps(to_score(scene))
        if a.sheet:
            score_sheet(scene, Path(a.scene).parent, Path(a.sheet))
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8"); print(a.out)
        else:
            sys.stdout.write(text)
        return 0
    if a.cmd == "compose":
        sp = Path(a.scene); print(compose(load_scene(sp), sp.parent, Path(a.out))); return 0
    if a.cmd == "kfscript":
        from .kfscript.emit import emit_page, view
        sp = Path(a.scene); scene = load_scene(sp)
        page = emit_page(scene, sp.parent, Path(a.out))
        out = {"page": str(page), "page_chars": len(page.read_text(encoding="utf-8"))}
        if a.view:
            text = view(scene, sp.parent); Path(a.view).write_text(text); out["view_chars"] = len(text)
        if a.check:   # against the project's source frames (scenes/<id>/scene.vN.json → project root, scene id)
            from .kfscript.check import fidelity
            out.update(fidelity(sp.parent.parents[1], sp.parent.name, page, every=a.every))
        print(json.dumps(out)); return 0
    if a.cmd == "render":
        sp = Path(a.scene); frames = [int(x) for x in a.frames.split(",")] if a.frames else None
        scene = load_scene(sp)
        backend = effective_backend(a.backend, a.aes_bin)   # validated first: aes needs no composition.html
        res = render(Path(a.html) if a.html else None, scene, Path(a.out), frames=frames, mp4=a.mp4, backend=backend,
                     aes_bin=a.aes_bin, scene_dir=sp.parent, spp=a.spp)
        print(json.dumps({"frames": len(res.frames), "mp4": str(res.mp4) if res.mp4 else None})); return 0
    if a.cmd == "verify":
        sp = Path(a.scene); scene = load_scene(sp)
        rr = render_result_from_json(Path(a.render_json)) if a.render_json else None
        ref = load_scene(Path(a.reference)) if a.reference else None
        ref_dir = Path(a.reference).parent if a.reference else None
        rep = verify(scene, sp.parent, render_result=rr, reference=ref, reference_dir=ref_dir,
                     probe_backend=a.probe_backend, aes_bin=a.aes_bin)
        print(rep.model_dump_json(indent=2)); return 0 if rep.passed else 1
    if a.cmd == "gate-m1":
        from .gates import m1_gate
        res = m1_gate(Path(a.out), n=a.n)
        for row in res["rows"]:
            print(row)
        print({k: v for k, v in res.items() if k != "rows"}); return 0 if res["passed"] else 1
    if a.cmd == "analyze":
        from .analyze.pipeline import AnalyzeOptions, analyze
        from .session.llm import vision_llm
        opts = AnalyzeOptions(bg_override=a.bg, copy=a.copy.split(",") if a.copy else None, ocr=not a.no_ocr,
                              refine=not a.no_refine, ui=a.ui, ocr_max_side=a.ocr_max_side)
        p = analyze(Path(a.video), a.start, a.end, Path(a.out), opts, captioner=None if a.no_captions else vision_llm())
        print(json.dumps({"scenes": [s.id for s in p.scenes], "version": p.versions[-1].id})); return 0
    if a.cmd == "correct":
        from .review import corrections as C
        from .ir.schema import FontGuess, validate_font_family
        kw = json.loads(a.args)
        if a.op == "reassign":
            v = C.reassign_id(Path(a.root), a.scene, tuple(kw["frames"]), kw["from_id"], kw["to_id"], note=kw.get("note", "reassign id"))
        elif a.op == "mask":
            v = C.set_region_mask(Path(a.root), a.scene, kw["frame"], Path(kw["mask_png"]), kw["object_id"], note=kw.get("note", "set region mask"))
        elif a.op == "bbox":
            v = C.add_bbox_prompt(Path(a.root), a.scene, kw["frame"], tuple(kw["bbox"]), kw["object_id"], note=kw.get("note", "bbox prompt"))
        else:
            font_data = kw.get("font")
            if font_data and "family_guess" in font_data:
                try:
                    font_data = {**font_data, "family_guess": validate_font_family(font_data["family_guess"])}
                except ValueError as exc:
                    print(str(exc), file=sys.stderr)
                    return 2
            font = FontGuess(**font_data) if font_data else None
            v = C.edit_text(Path(a.root), a.scene, kw["element_id"], text=kw.get("text"),
                            font=font, note=kw.get("note", "edit text"))
        print(v.model_dump_json(indent=2)); return 0
    if a.cmd == "gate-m2":
        from .gates import m2_gate
        res = m2_gate(Path(a.out), n=a.n)
        for row in res["rows"]:
            print(row)
        print({k: v for k, v in res.items() if k != "rows"}); return 0 if res["passed"] else 1
    if a.cmd == "edit":
        from .edit.agent import edit
        choices = {}
        for item in a.choice:
            if "=" in item:
                k, v = item.split("=", 1)
                choices[k] = v
        res = edit(
            Path(a.root),
            a.scene,
            a.prompt,
            attachment=Path(a.attach) if a.attach else None,
            element=a.element,
            confirm=a.confirm,
            choices=choices or None,
        )
        print(json.dumps(res.to_json(), ensure_ascii=False, indent=2))
        return 0 if res.status in ("done", "needs_confirm", "needs_choice") else 1
    if a.cmd == "gate-m3":
        from .gates import m3_gate
        res = m3_gate(Path(a.out), n=a.n)
        for row in res["rows"]:
            print(row)
        print({k: v for k, v in res.items() if k != "rows"})
        return 0 if res["passed"] else 1
    if a.cmd == "gate-m2-real":
        from .gates import m2_gate_real
        print(json.dumps(m2_gate_real(Path(a.clips), Path(a.out), max_frames=a.max_frames,
                                    render_check=a.render_check), indent=2)); return 0
    if a.cmd == "eval-edits":
        if bool(a.clips) != bool(a.gold):
            print("--clips and --gold go together", file=sys.stderr); return 2
        from .qa.edits import eval_edits
        m = eval_edits(Path(a.clips) if a.clips else None, Path(a.gold) if a.gold else None, Path(a.out), max_frames=a.max_frames,
                       baseline=Path(a.baseline) if a.baseline else None, synthetic=a.synthetic, reuse=a.reuse,
                       renderer=a.renderer, strict=a.strict, only=a.clip, refine=a.refine, font_samples=a.font_samples)
        print(Path(a.out) / "metrics.json")
        print(json.dumps({g: {k: v["passed"] for k, v in gates.items()} for g, gates in m["gates"].items()}, indent=2))
        return 1 if a.strict and not m["passed"] else 0
    if a.cmd == "eval-roundtrip":
        from .kfscript.synth import KINDS
        from .qa.roundtrip import eval_roundtrip
        if a.kinds and set(a.kinds) - set(KINDS):
            print(f"unknown kinds {sorted(set(a.kinds) - set(KINDS))}; choose from {', '.join(KINDS)}", file=sys.stderr); return 2
        if any("=" not in g or "," not in g.split("=", 1)[1] for g in a.gold):
            print("--gold takes NAME=CLIP,ROOT", file=sys.stderr); return 2
        m = eval_roundtrip(Path(a.out), tuple(a.kinds or KINDS), a.seeds, a.reuse, a.gold, a.first_seed)
        print(Path(a.out) / "summary.md"); return 0 if m["passed"] else 1
    if a.cmd == "style-extract":
        from .style.extract import extract_style
        sp = Path(a.scene)
        dna = extract_style(load_scene(sp), Path(a.dir) if a.dir else sp.parent)
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(dna.model_dump(by_alias=True), indent=2), encoding="utf-8")
        print(out); return 0
    if a.cmd == "style-diff":
        from .style.metrics import compare
        from .style.schema import StyleDNA
        ref = StyleDNA.model_validate(json.loads(Path(a.a).read_text(encoding="utf-8")))
        new = StyleDNA.model_validate(json.loads(Path(a.b).read_text(encoding="utf-8")))
        ref_texts = [el.canonical.text for el in load_scene(Path(a.ref_scene)).elements
                     if el.kind == "text"] if a.ref_scene else None
        new_texts = [el.canonical.text for el in load_scene(Path(a.new_scene)).elements
                     if el.kind == "text"] if a.new_scene else None
        print(json.dumps(compare(ref, new, ref_texts=ref_texts, new_texts=new_texts), indent=2))
        return 0
    if a.cmd == "brand-fetch":
        from .brand.browser import browser_extract, merge
        from .brand.fetch import fetch_brand
        from .brand.schema import save as save_brand
        out = Path(a.out)
        try:
            brand = fetch_brand(a.url, out)
        except ValueError as exc:
            print(exc); return 2
        empty = lambda b: not b.name and not b.colors and b.logo.source == "none"
        incomplete = lambda b: not b.name or not b.colors or b.logo.source == "none"
        if a.browser_fallback and incomplete(brand):
            found = browser_extract(a.url, out)
            if found is not None:
                brand = merge(brand, found)
        save_brand(brand, out)
        print(json.dumps({"name": brand.name, "n_colors": len(brand.colors),
                          "logo": {"source": brand.logo.source, "file": brand.logo.file},
                          "codes": brand.codes}))
        return 1 if empty(brand) else 0
    if a.cmd == "create":
        from .brand.schema import Brand
        from .creation.apply import create_scene
        from .creation.plan import build_plan
        from .creation.planparts import _slots
        from .creation.schema import ContentPlan, save_plan
        from .ir.store import init_project
        from .session.llm import NullClient, make_llm
        from .style.extract import extract_style
        from .style.metrics import compare
        sp = Path(a.scene)
        ref = load_scene(sp)
        ref_dir = sp.parent
        brand = Brand.model_validate(json.loads(Path(a.brand).read_text(encoding="utf-8")))
        brand_dir = Path(a.brand_dir) if a.brand_dir else Path(a.brand).parent
        llm = None
        if a.llm:
            llm = make_llm()
            if isinstance(llm, NullClient):
                llm = None
        if a.plan:
            plan = ContentPlan.model_validate(json.loads(Path(a.plan).read_text(encoding="utf-8")))
        else:
            plan = build_plan(ref, brand, a.prompt, llm)
        out_root = Path(a.out)
        if (out_root / "project.json").exists():   # blocker fix: never touch an existing project
            print(f"refusing to overwrite an existing project: {out_root}", file=sys.stderr)
            return 2
        out_root.mkdir(parents=True, exist_ok=True)
        try:   # exclusive reservation marker: a concurrent create into the same root fails here
            (out_root / ".creating").open("x").close()
        except FileExistsError:
            print(f"another creation is already writing {out_root}", file=sys.stderr)
            return 2
        if (out_root / "project.json").exists():
            # review follow-up: the losing side of the marker race can finish between our checks;
            # re-check under the reservation before writing anything
            (out_root / ".creating").unlink(missing_ok=True)
            print(f"refusing to overwrite an existing project: {out_root}", file=sys.stderr)
            return 2
        created_dir = out_root / "scenes" / "created"
        try:
            created, report = create_scene(ref, ref_dir, brand, plan, created_dir, brand_dir=brand_dir,
                                           fit=not a.no_fit, brand_accent=a.brand_accent,
                                           sanitize_tracks=a.clean, brand_fonts=a.clean,
                                           clean_plate=a.clean, drop_noise=a.clean)
            init_project(out_root, source={"created_from": str(sp), "brand_url": brand.url, "prompt": a.prompt},
                         scene=created, note="created from reference style")
        except Exception:
            (out_root / ".creating").unlink(missing_ok=True)   # reservation released; project.json absent = not a project
            raise
        (out_root / ".creating").unlink(missing_ok=True)
        ref_dna = extract_style(ref, ref_dir)
        new_dna = extract_style(created, created_dir)
        m = compare(ref_dna, new_dna,
                    ref_texts=[el.canonical.text for el in ref.elements if el.kind == "text"],
                    new_texts=[el.canonical.text for el in created.elements if el.kind == "text"])
        for name, dna in (("style.ref.json", ref_dna), ("style.json", new_dna)):
            (out_root / name).write_text(json.dumps(dna.model_dump(by_alias=True), indent=2), encoding="utf-8")
        slot_total = len(_slots(ref))   # group-aware: fragments count once (review #4)
        failed_applies = sum(1 for code in report["skipped"] if code.startswith("apply_failed"))
        complete = (slot_total > 0 and report["replaced"] >= slot_total
                    and failed_applies == 0 and "unfilled" not in plan.notes)
        coverage = {"slots": slot_total, "replaced": report["replaced"], "failed": failed_applies,
                    "complete": complete}
        print(json.dumps({"report": report, "metrics": m, "coverage": coverage,
                          "plan_notes": plan.notes, "project": str(out_root)}, indent=2))
        save_plan(plan, out_root / "plan.json")   # the applied plan is persisted for inspection
        if a.review:
            from .polish.review import rubric_review
            from .session.llm import vision_llm
            reviewer = vision_llm()
            result = rubric_review(created, created_dir, reviewer)
            if result is None:
                print(json.dumps({"review": None, **({"codes": ["review:no_vision"]} if reviewer is None else {})}))
            else:
                print(json.dumps(result, ensure_ascii=False))
        return 0
    if a.cmd == "polish":
        from .polish.check import autofix, check_scene
        sp = Path(a.scene)
        scene = load_scene(sp)
        findings = check_scene(scene)
        print(json.dumps([f.model_dump() for f in findings], indent=2, ensure_ascii=False))
        if a.out:
            out = Path(a.out)
            if out.resolve() == sp.resolve():
                print("--out must differ from --scene", file=sys.stderr)
                return 2
            fixed, fixes = autofix(scene)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(fixed.model_dump(by_alias=True), indent=2, ensure_ascii=False),
                           encoding="utf-8")
            print(json.dumps({"autofix": fixes}, ensure_ascii=False))   # conflicts were discarded here (review #8)
        return 1 if any(f.severity == "critical" for f in findings) else 0
    if a.cmd == "render-project":
        return _render_project(a)
    if a.cmd == "eval-create":
        from .qa.create import eval_create
        res = eval_create(Path(a.out), seeds=a.seeds)
        print(Path(a.out) / "summary.md"); return 0 if res["passed"] else 1
    if a.cmd == "serve":
        from .jobs import JobStore
        from .web.server import make_server
        configure()
        log = get("keepframe.cli")
        host = a.host
        workspace = Path(a.workspace)
        kwargs: dict = {"admin": a.admin, "jobs": JobStore()}
        if a.admin:
            from .admin.memory import MemoryAdmin
            from .admin.auth import MemoryAuth, load_admin_users
            from .session.chatgpt_oauth import ChatGPTOAuth, callback_bind_host
            users = load_admin_users()
            kwargs["admin_svc"] = MemoryAdmin(workspace=workspace, job_store=kwargs["jobs"])
            kwargs["admin_auth"] = MemoryAuth(users)
            kwargs["oauth_flow"] = ChatGPTOAuth(workspace, callback_bind_host(host))
        srv = make_server(workspace, port=a.port, host=host, **kwargs)
        try:
            from .analyze.device import gpu_status

            st = gpu_status()
            if not st["torch"]:
                log.info("torch not installed; refine stays on CPU skip")
            else:
                log.info(
                    "torch %s cuda=%s device=%s name=%s required=%s",
                    st["torch_version"],
                    st["cuda"],
                    st["device"],
                    st["name"],
                    st["required"],
                )
                if st["required"] and not st["cuda"]:
                    log.error(
                        "KEEPFRAME_DEVICE=cuda but CUDA is not available; "
                        "sprite refine will fail"
                    )
            log.info(
                "listening http://%s:%s/ workspace=%s admin=%s",
                host,
                a.port,
                a.workspace,
                a.admin,
            )
            if a.admin:
                log.info("admin http://%s:%s/admin/", host, a.port)
                from .session.chatgpt_oauth import CHATGPT_CALLBACK_PORT

                try:
                    kwargs["oauth_flow"].ensure_listener()
                    log.info(
                        "chatgpt oauth callback http://localhost:%s/auth/callback",
                        CHATGPT_CALLBACK_PORT,
                    )
                except RuntimeError as e:
                    log.warning("%s", e)
            srv.serve_forever()
        except Exception:
            log.exception("serve stopped")
            raise
        finally:
            srv.server_close()
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
