from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from keepframe.log import describe, get

from .spec import JobSpec, validate_job_args

log = get("keepframe.jobs")

# Closed cloud workers import this module and call run_job(JobSpec.from_json(payload)).
# Do not reimplement analyze/render there.


class JobFailed(RuntimeError):
    """A job failure whose client-visible text is `code` only (`str()` is the code; runners store it as the job's
    error); the detail was logged, paths cut."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def run_job(spec: JobSpec) -> dict[str, Any]:
    validate_job_args(spec.kind, spec.args)
    if spec.kind == "analyze":
        return _run_analyze(spec.args)
    if spec.kind == "render":
        return _run_render(spec.args)
    if spec.kind == "export":
        return _run_export(spec.args)
    if spec.kind == "launch":
        return _run_launch(spec.args)
    raise ValueError(f"unknown job kind {spec.kind!r}")


def _run_launch(args: dict[str, Any]) -> dict[str, Any]:
    import json

    from keepframe.launch.pipeline import run as run_launch_pipeline
    from keepframe.progress import report_launch_stage
    from keepframe.web.workspace import write_meta

    workspace = Path(args["workspace"]) if args.get("workspace") else None
    project_id = args.get("project_id")
    out_dir = Path(args["out_dir"])

    if workspace is not None and project_id:
        write_meta(workspace, project_id, status="running", error=None)

    log.info("launch start project=%s out=%s", project_id, out_dir)
    try:
        board = None
        if args.get("board_path") and Path(args["board_path"]).is_file():
            board = json.loads(Path(args["board_path"]).read_text(encoding="utf-8"))

        size_raw = args.get("size") or [1920, 1080]
        size = (int(size_raw[0]), int(size_raw[1]))
        res = run_launch_pipeline(
            out_dir,
            ref=Path(args["ref"]) if args.get("ref") else None,
            url=args.get("url"),
            prompt=str(args.get("prompt") or ""),
            size=size,
            fps=int(args.get("fps") or 30),
            duration=float(args["duration"]) if args.get("duration") is not None else None,
            samples=int(args.get("samples") or 8),
            sound=bool(args.get("sound", True)),
            gpu=bool(args.get("gpu", True)),
            board=board,
            workspace=workspace,
            reuse=bool(args.get("reuse", False)),
            logo=Path(args["logo"]) if args.get("logo") else None,
            assets=[Path(p) for p in (args.get("assets") or [])],
            music=Path(args["music"]) if args.get("music") else None,
            brand_color=args.get("brand_color"),
            ocr_ref=bool(args.get("ocr_ref", False)),
            demo_layout=str(args.get("demo_layout") or "auto"),
            demo_witnesses=args.get("demo_witnesses") if board is None else None,
            run_verify=True,
            progress_cb=report_launch_stage,
        )
        ver_raw = res.get("verification")
        ver: dict[str, Any] = {}
        if isinstance(ver_raw, dict):
            ver = ver_raw
        elif isinstance(ver_raw, str) and Path(ver_raw).is_file():
            try:
                ver = json.loads(Path(ver_raw).read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                ver = {}

        dur_val = (ver.get("craft") or {}).get("duration")
        if dur_val is None and (out_dir / "storyboard.json").is_file():
            try:
                dur_val = json.loads((out_dir / "storyboard.json").read_text(encoding="utf-8")).get("duration")
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                dur_val = None

        if workspace is not None and project_id:
            write_meta(
                workspace,
                project_id,
                status="done",
                job_id=None,
                error=None,
                passed=bool(ver.get("passed", False)),
                style_score=(ver.get("style_fidelity") or {}).get("style_fidelity_score"),
                duration=dur_val,
            )
        log.info("launch done project=%s video=%s", project_id, res.get("video"))
        return {
            "project_id": project_id,
            "video": res.get("video"),
            "passed": bool(ver.get("passed", False)),
        }
    except Exception as e:
        cancelled = isinstance(e, JobFailed) and e.code == "cancelled"
        (log.info if cancelled else log.error)("launch failed project=%s: %s", project_id, describe(e))
        if workspace is not None and project_id:
            write_meta(
                workspace,
                project_id,
                status="cancelled" if cancelled else "error",
                job_id=None,
                error="cancelled" if cancelled else (str(e) if isinstance(e, JobFailed) else "job_failed"),
            )
        raise


def _run_analyze(args: dict[str, Any]) -> dict[str, Any]:
    from keepframe.analyze.pipeline import analyze, options_from_dict
    from keepframe.session.llm import vision_llm
    from keepframe.web.workspace import write_meta

    video = Path(args["video"])
    out_root = Path(args["out_root"])
    start, end = int(args["start"]), int(args["end"])
    workspace = Path(args["workspace"]) if args.get("workspace") else None
    project_id = args.get("project_id")
    options = None
    if args.get("options"):
        options = options_from_dict(args["options"])
    log.info("analyze start project=%s video=%s range=[%s,%s]", project_id, video, start, end)
    try:
        extras = {key: args[key] for key in ("scenes", "transitions", "mode") if key in args}
        project = analyze(video, start, end, out_root, options, captioner=vision_llm(workspace), **extras)
        if workspace is not None and project_id:
            first = project.scenes[0]
            write_meta(workspace, project_id, status="review", job_id=None, error=None, scene=first.id, version="v1", approved_scenes={})
        log.info("analyze done project=%s", project_id)
        return {"project_id": project_id}
    except Exception as e:
        cancelled = isinstance(e, JobFailed) and e.code == "cancelled"
        (log.info if cancelled else log.error)("analyze failed project=%s: %s", project_id, describe(e))
        if workspace is not None and project_id:
            if cancelled:   # back to the range picker, video kept
                write_meta(workspace, project_id, status="uploaded", job_id=None, error=None)
            else:
                write_meta(workspace, project_id, status="error", error=str(e) if isinstance(e, JobFailed) else "job_failed")
        raise


def _run_render(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("stage_manifest"):
        from keepframe.render.native import verify_native_stage

        verify_native_stage(args)
    from keepframe.ir.store import load_scene
    from keepframe.render.renderer import render
    scene_path = Path(args["scene"])
    log.info("render start scene=%s out=%s mp4=%s", scene_path, args["out"], bool(args.get("mp4")))
    scene = load_scene(scene_path)
    frames = args.get("frames")
    if frames is not None:
        frames = [int(x) for x in frames]
    res = render(Path(args["html"]), scene, Path(args["out"]), frames=frames, mp4=bool(args.get("mp4")))
    log.info("render done frames=%s mp4=%s", len(res.frames), res.mp4)
    return {"frames": len(res.frames), "mp4": str(res.mp4) if res.mp4 else None}


_FONT_SUFFIXES = (".ttf", ".otf", ".woff", ".woff2", ".ttc")
_FONT_COPY = re.compile(r"font-[0-9a-f]{16}\.(ttf|otf|woff2?)|\.font-.*\.tmp")


def _private_font(relative: Path) -> bool:
    """A file whose bytes never leave the server in a ZIP (R46): anything under the project's top-level `fonts/`, a
    scene copy of an uploaded face (`font-<sha16>.<ext>` and its `.font-*.tmp`) and any font file. The composition
    carries the embedded subset."""
    return (relative.parts[:1] == ("fonts",) or _FONT_COPY.fullmatch(relative.name) is not None
            or relative.name.lower().endswith(_FONT_SUFFIXES))


def project_zip(root: Path, zip_path: Path) -> None:
    """`root` as a ZIP without uploaded font bytes, symlinks or the ZIP itself."""
    import os
    import zipfile
    root, zip_path = Path(root), Path(zip_path)
    tmp = zip_path.with_name(f".{zip_path.name}.tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for dirpath, dirnames, filenames in os.walk(root):
                here = Path(dirpath)
                dirnames[:] = sorted(d for d in dirnames if not (here / d).is_symlink()
                                     and not (here == root and d == "fonts"))   # only the project's fonts/ whole
                for name in sorted(filenames):
                    path = here / name
                    relative = path.relative_to(root)
                    if path in (zip_path, tmp) or path.is_symlink() or _private_font(relative):
                        continue
                    zf.write(path, relative.as_posix())
        os.replace(tmp, zip_path)
    except BaseException:   # no partial ZIP left behind
        tmp.unlink(missing_ok=True)
        raise


def _run_export(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("lottie_plan_id"):
        from keepframe.render.lottie import export_lottie_plan

        return export_lottie_plan(Path(args["project_root"]), args["lottie_plan_id"], args["execution_id"])
    if args.get("stage_manifest"):
        from keepframe.render.native import verify_native_stage
        from keepframe.render.plan import PlanConflict

        verify_native_stage(args)
        if not args.get("package_root"):
            raise PlanConflict("native final stage package root is missing")
    from keepframe.compose.composer import compose
    from keepframe.fonts.css import FINAL_WAIT_S
    from keepframe.fonts.registry import FontRegistry
    from keepframe.ir.store import load_scene
    from keepframe.render.renderer import render

    scene_path = Path(args["scene"])
    out = Path(args["out"])
    log.info("export start scene=%s out=%s", scene_path, out)
    scene = load_scene(scene_path)
    sd = scene_path.parent
    html_arg = args.get("html")
    html = Path(html_arg) if html_arg else sd / "composition.export.html"
    if not html_arg:   # an export is a final render: the project's fonts, waited for, never a fallback (R39)
        compose(scene, sd, html, fonts=FontRegistry.for_project(sd.parent.parent if sd.parent.name == "scenes" else None),
                font_wait=FINAL_WAIT_S)
    res = render(html, scene, out, mp4=True)
    package_root_arg = args.get("package_root")
    root = Path(package_root_arg) if package_root_arg else sd.parent.parent
    out.mkdir(parents=True, exist_ok=True)
    zip_path = out / "project.zip"
    try:
        project_zip(root, zip_path)
    except Exception as e:   # unreadable, vanished or unwritable files, a full disk: a code for the render card
        log.error("export project zip failed out=%s: %s", out.name, describe(e))
        raise JobFailed("export_failed") from None
    log.info("export done mp4=%s zip=%s", res.mp4, zip_path)
    return {"mp4": str(res.mp4) if res.mp4 else None, "zip": str(zip_path), "frames": len(res.frames)}
