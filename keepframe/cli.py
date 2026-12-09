from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .compose.composer import compose
from .ir.store import load_scene, save_scene
from .ir.synth import make_synthetic_scene
from .log import configure, get
from .render.renderer import render, render_result_from_json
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


def main(argv: list[str] | None = None) -> int:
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
    r = sub.add_parser("render"); r.add_argument("--scene", required=True); r.add_argument("--html", required=True)
    r.add_argument("--out", required=True); r.add_argument("--frames", default=None); r.add_argument("--mp4", action="store_true")
    v = sub.add_parser("verify"); v.add_argument("--scene", required=True); v.add_argument("--render-json", default=None)
    v.add_argument("--reference", default=None)
    g = sub.add_parser("gate-m1"); g.add_argument("--out", required=True); g.add_argument("--n", type=int, default=20)
    an = sub.add_parser("analyze"); an.add_argument("--video", required=True); an.add_argument("--start", type=int, default=0)
    an.add_argument("--end", type=int, required=True); an.add_argument("--out", required=True); an.add_argument("--copy", default=None)
    an.add_argument("--no-ocr", action="store_true"); an.add_argument("--no-refine", action="store_true"); an.add_argument("--bg", default=None)
    an.add_argument("--ui", action="store_true")
    an.add_argument("--no-captions", action="store_true")
    an.add_argument("--ocr-max-side", type=int, default=None,
                    help="cap OCR detection's longest side in pixels (speed/accuracy trade-off; default: off)")
    co = sub.add_parser("correct"); co.add_argument("--root", required=True); co.add_argument("--scene", default="s1")
    co.add_argument("--op", required=True, choices=["reassign", "mask", "bbox", "text"]); co.add_argument("--args", required=True)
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
    ee.add_argument("--renderer", choices=["browser", "numpy"], default="browser"); ee.add_argument("--strict", action="store_true")
    ee.add_argument("--refine", action=argparse.BooleanOptionalAction, default=None,
                    help="sprite refine (default: off for synthetic, analysis default for clips)")
    rt = sub.add_parser("eval-roundtrip", help="synthetic reference pages → analysis → kf-script → diff against the truth")
    rt.add_argument("--out", required=True); rt.add_argument("--kinds", nargs="+", default=None); rt.add_argument("--seeds", type=int, default=1)
    rt.add_argument("--first-seed", type=int, default=1, help="seeds first-seed .. first-seed + seeds - 1")
    rt.add_argument("--reuse", action="store_true"); rt.add_argument("--gold", action="append", default=[], metavar="NAME=CLIP,ROOT")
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
    a = ap.parse_args(argv)

    if a.cmd == "launch":
        from .launch.pipeline import run
        w, h = (int(v) for v in a.size.lower().split("x"))
        print(json.dumps(run(Path(a.out), ref=Path(a.ref) if a.ref else None, url=a.url, prompt=a.prompt, size=(w, h), fps=a.fps,
                             duration=a.duration, samples=a.samples, sound=not a.no_sound, gpu=not a.cpu,
                             workspace=Path(a.workspace) if a.workspace else None, reuse=a.reuse, render_video=not a.board_only,
                             music=Path(a.music) if a.music else None), indent=1))
        return 0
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
        out = {"page": str(page), "page_chars": len(page.read_text())}
        if a.view:
            text = view(scene, sp.parent); Path(a.view).write_text(text); out["view_chars"] = len(text)
        if a.check:   # against the project's source frames (scenes/<id>/scene.vN.json → project root, scene id)
            from .kfscript.check import fidelity
            out.update(fidelity(sp.parent.parents[1], sp.parent.name, page, every=a.every))
        print(json.dumps(out)); return 0
    if a.cmd == "render":
        sp = Path(a.scene); frames = [int(x) for x in a.frames.split(",")] if a.frames else None
        res = render(Path(a.html), load_scene(sp), Path(a.out), frames=frames, mp4=a.mp4)
        print(json.dumps({"frames": len(res.frames), "mp4": str(res.mp4) if res.mp4 else None})); return 0
    if a.cmd == "verify":
        sp = Path(a.scene); scene = load_scene(sp)
        rr = render_result_from_json(Path(a.render_json)) if a.render_json else None
        ref = load_scene(Path(a.reference)) if a.reference else None
        ref_dir = Path(a.reference).parent if a.reference else None
        rep = verify(scene, sp.parent, render_result=rr, reference=ref, reference_dir=ref_dir)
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
                    co.error(str(exc))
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
            ee.error("--clips and --gold go together")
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
            rt.error(f"unknown kinds {sorted(set(a.kinds) - set(KINDS))}; choose from {', '.join(KINDS)}")
        if any("=" not in g or "," not in g.split("=", 1)[1] for g in a.gold):
            rt.error("--gold takes NAME=CLIP,ROOT")
        m = eval_roundtrip(Path(a.out), tuple(a.kinds or KINDS), a.seeds, a.reuse, a.gold, a.first_seed)
        print(Path(a.out) / "summary.md"); return 0 if m["passed"] else 1
    if a.cmd == "serve":
        from .web.server import JOBS, make_server
        configure()
        log = get("keepframe.cli")
        host = a.host
        workspace = Path(a.workspace)
        kwargs: dict = {"admin": a.admin}
        if a.admin:
            from .admin.memory import MemoryAdmin
            from .admin.auth import MemoryAuth, load_admin_users
            users = load_admin_users()
            kwargs["admin_svc"] = MemoryAdmin(workspace=workspace, job_store=JOBS)
            kwargs["admin_auth"] = MemoryAuth(users)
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
                from .session.chatgpt_oauth import (
                    CHATGPT_CALLBACK_PORT,
                    FLOW,
                    callback_bind_host,
                )

                FLOW.workspace = workspace
                FLOW.bind_host = callback_bind_host(host)
                try:
                    FLOW.ensure_listener()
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
