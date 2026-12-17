"""Web API handlers for reference-driven SaaS launch video generation (`/api/launch/*`)."""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import shutil
import tempfile
from copy import deepcopy
from datetime import datetime, timezone
from email import message_from_bytes
from email.policy import default
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import cv2

from keepframe.brand.fetch import _validate_outbound
from keepframe.jobs import JobSpec, JobStore
from keepframe.launch.brief import normalize_hex, parse_brief
from keepframe.log import describe, get
from keepframe.web.estimate import probe_video
from keepframe.web.liveaction import looks_live_action
from keepframe.web.workspace import load_meta, project_dir, write_meta

log = get("keepframe.web.launch")

MAX_LAUNCH_UPLOAD_BYTES = 512 << 20
MAX_ASSET_BYTES = 64 << 20

ALLOWED_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
ALLOWED_VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}
ALLOWED_ASSET_EXT = ALLOWED_IMAGE_EXT | ALLOWED_VIDEO_EXT
ALLOWED_AUDIO_EXT = {".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac"}

SIZE_PRESETS: dict[str, tuple[int, int]] = {
    "1920x1080": (1920, 1080),
    "1080x1080": (1080, 1080),
    "1080x1920": (1080, 1920),
    "1280x720": (1280, 720),
}

_PROJECT_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)$")

_ARTIFACT_CTYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".json": "application/json; charset=utf-8",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_project(workspace: Path, project_id: str) -> Path:
    if not isinstance(project_id, str) or not _PROJECT_ID_RE.fullmatch(project_id):
        raise ValueError("project id is invalid")
    ws = Path(workspace)
    root = project_dir(ws, project_id)
    try:
        ws_real = ws.resolve(strict=True)
        root_real = root.resolve(strict=True)
    except OSError as exc:
        raise FileNotFoundError(project_id) from exc
    if root.is_symlink() or root_real.parent != ws_real or not root_real.is_dir():
        raise FileNotFoundError(project_id)
    if load_meta(ws, project_id) is None:
        raise FileNotFoundError(project_id)
    return root


def _parse_multipart_multi(body: bytes, content_type: str) -> dict[str, list[str | tuple[str, bytes]]]:
    msg = message_from_bytes(
        b"Content-Type: " + content_type.encode("utf-8") + b"\r\n\r\n" + body,
        policy=default,
    )
    out: dict[str, list[str | tuple[str, bytes]]] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True)
        if filename:
            out.setdefault(name, []).append((filename, payload or b""))
        else:
            out.setdefault(name, []).append((payload or b"").decode("utf-8", errors="replace"))
    return out


def _first_str(fields: dict[str, list[Any]], key: str, default_val: str = "") -> str:
    for v in fields.get(key, []):
        if isinstance(v, str):
            return v
    return default_val


def _file_items(fields: dict[str, list[Any]], key: str) -> list[tuple[str, bytes]]:
    return [v for v in fields.get(key, []) if isinstance(v, tuple)]


def _bool_val(raw: Any, *, default_val: bool = True) -> bool:
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return default_val
    s = str(raw).strip().lower()
    if s in ("0", "false", "no", "off"):
        return False
    if s in ("1", "true", "yes", "on"):
        return True
    return default_val


def _int_val(raw: Any, default_val: int, lo: int, hi: int) -> int:
    try:
        v = int(str(raw).strip())
    except (TypeError, ValueError):
        return default_val
    return max(lo, min(hi, v))


def _float_opt(raw: Any, lo: float, hi: float) -> float | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        v = float(str(raw).strip())
    except (TypeError, ValueError):
        raise ValueError("invalid duration") from None
    if not (v == v):  # NaN
        raise ValueError("invalid duration")
    return round(max(lo, min(hi, v)), 2)


def _sanitize_file(filename: str, allowed_exts: set[str], fallback_stem: str) -> tuple[str, str]:
    clean = Path(filename.replace("\\", "/")).name
    ext = Path(clean).suffix.lower()
    if ext not in allowed_exts:
        raise ValueError(f"unsupported file extension: {ext or '(none)'}")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(clean).stem).strip("._-") or fallback_stem
    return stem[:48], ext


def _write_unique(directory: Path, stem: str, ext: str, payload: bytes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    cand = directory / f"{stem}{ext}"
    idx = 1
    while cand.exists():
        cand = directory / f"{stem}_{idx}{ext}"
        idx += 1
    cand.write_bytes(payload)
    return cand


def _validate_service_url(url: str) -> str:
    clean = (url or "").strip()
    if not clean:
        return ""
    parsed = urlparse(clean)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("service url must be http(s) with a valid host")
    if os.environ.get("KEEPFRAME_ALLOW_LOCAL_URLS") != "1":
        _validate_outbound(clean)
    return clean


def _verify_readable_video(path: Path) -> dict[str, Any]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        cap.release()
        raise ValueError("unreadable_video")
    ok1, _ = cap.read()
    ok2, _ = cap.read() if ok1 else (False, None)
    cap.release()
    info = probe_video(path)
    if not ok1 or not ok2 or info["width"] <= 0 or info["height"] <= 0:
        raise ValueError("unreadable_video")
    if info["frames"] <= 0:
        info["frames"] = 2
        info["duration_s"] = max(info["duration_s"], 2.0 / max(1.0, info["fps"]))
    return info


def _read_json_opt(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _active_launch_job(jobs: JobStore, pid: str, meta: dict[str, Any]):
    jid = meta.get("job_id")
    job = jobs.find(jid) if jid else None
    if job is not None:
        return job
    return jobs.for_project(pid, "launch")


def _demo_manifest(raw) -> dict | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, str):
        if len(raw.encode("utf-8")) > 60_000:
            raise ValueError("The recording plan exceeds 60 KB.")
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("The recording plan must be valid JSON.") from exc
    if not isinstance(raw, dict) or len(raw)>30 or any(not isinstance(k,str) or not isinstance(v,dict)
                                                        for k,v in raw.items()):
        raise ValueError("The recording plan must be an object keyed by uploaded recording id.")
    if len(json.dumps(raw, allow_nan=False, ensure_ascii=False).encode("utf-8")) > 60_000:
        raise ValueError("The recording plan exceeds 60 KB.")
    return raw or None


def handle_create_launch(handler, workspace: Path, jobs: JobStore) -> None:
    if not handler.same_origin():
        return
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    ctype = handler.headers.get("content-type", "")

    ref_file: tuple[str, bytes] | None = None
    logo_file: tuple[str, bytes] | None = None
    asset_files: list[tuple[str, bytes]] = []
    music_file: tuple[str, bytes] | None = None

    if "multipart/form-data" in ctype:
        body = handler.read_body(MAX_LAUNCH_UPLOAD_BYTES)
        fields = _parse_multipart_multi(body, ctype)
        title = _first_str(fields, "title", "").strip()
        prompt = _first_str(fields, "prompt", "").strip()
        url_raw = _first_str(fields, "url", "").strip()
        brand_color_raw = _first_str(fields, "brand_color", "").strip()
        size_key = _first_str(fields, "size", "1920x1080").strip()
        fps_raw = _first_str(fields, "fps", "30")
        dur_raw = _first_str(fields, "duration", "")
        sound = _bool_val(_first_str(fields, "sound", "1"), default_val=True)
        demo_layout = _first_str(fields, "demo_layout", "auto")
        witness_raw = _first_str(fields, "demo_witnesses", "")
        ocr_ref = _bool_val(_first_str(fields, "ocr_ref", "0"), default_val=False)
        samples = _int_val(_first_str(fields, "samples", "8"), 8, 1, 16)
        default_gpu = os.environ.get("KEEPFRAME_LAUNCH_CPU") != "1"
        gpu = _bool_val(_first_str(fields, "gpu", ""), default_val=default_gpu)
        reject_live = _bool_val(_first_str(fields, "reject_live_action", "0"), default_val=False)
        ref_project_id = _first_str(fields, "ref_project_id", "").strip()

        refs = _file_items(fields, "reference") or _file_items(fields, "video")
        ref_file = refs[0] if refs else None
        logos = _file_items(fields, "logo")
        logo_file = logos[0] if logos else None
        asset_files = _file_items(fields, "assets") + _file_items(fields, "asset")
        musics = _file_items(fields, "music")
        music_file = musics[0] if musics else None
    else:
        data = handler._bounded_json(2 << 20)
        if data is None:
            return
        title = str(data.get("title") or "").strip()
        prompt = str(data.get("prompt") or "").strip()
        url_raw = str(data.get("url") or "").strip()
        brand_color_raw = str(data.get("brand_color") or "").strip()
        size_key = str(data.get("size") or "1920x1080").strip()
        fps_raw = data.get("fps", 30)
        dur_raw = data.get("duration")
        sound = _bool_val(data.get("sound"), default_val=True)
        demo_layout = str(data.get("demo_layout") or "auto")
        witness_raw = data.get("demo_witnesses")
        ocr_ref = _bool_val(data.get("ocr_ref"), default_val=False)
        samples = _int_val(data.get("samples"), 8, 1, 16)
        default_gpu = os.environ.get("KEEPFRAME_LAUNCH_CPU") != "1"
        gpu = _bool_val(data.get("gpu"), default_val=default_gpu)
        reject_live = _bool_val(data.get("reject_live_action"), default_val=False)
        ref_project_id = str(data.get("ref_project_id") or "").strip()

    try:
        demo_witnesses = _demo_manifest(witness_raw)
        if demo_witnesses and not any(Path(file[0]).suffix.lower() in ALLOWED_VIDEO_EXT for file in asset_files):
            raise ValueError("The recording plan needs an uploaded product video.")
    except ValueError as exc:
        return handler.json(400, {"error": "invalid_demo_witness", "message": str(exc)})

    from ..launch.workflow import DEMO_LAYOUTS
    if demo_layout not in DEMO_LAYOUTS:
        return handler.json(400, {"error": "invalid_demo_layout", "message": "unsupported demo layout"})

    if not any((ref_file, ref_project_id, url_raw, prompt)):
        return handler.json(400, {"error": "input_required", "message": "reference, url, or prompt is required"})

    try:
        url = _validate_service_url(url_raw)
    except ValueError as exc:
        return handler.json(400, {"error": "invalid_url", "message": str(exc)})

    brand_color: str | None = None
    if brand_color_raw:
        brand_color = normalize_hex(brand_color_raw)
        if brand_color is None:
            return handler.json(400, {"error": "invalid_brand_color", "message": "brand_color must be a hex code like #10b981"})

    size = SIZE_PRESETS.get(size_key)
    if size is None:
        return handler.json(400, {"error": "invalid_size", "message": f"unsupported size preset: {size_key}"})

    fps = _int_val(fps_raw, 30, 15, 60)
    try:
        duration = _float_opt(dur_raw, 5.0, 60.0)
    except ValueError as exc:
        return handler.json(400, {"error": "invalid_duration", "message": str(exc)})

    # Validate uploaded file extensions & individual asset sizes before touching project files
    try:
        ref_ext = ""
        if ref_file is not None:
            ref_name, ref_bytes = ref_file
            if not ref_bytes:
                return handler.json(422, {"error": "invalid_reference", "message": "reference video is empty"})
            _, ref_ext = _sanitize_file(ref_name, ALLOWED_VIDEO_EXT, "reference")

        logo_spec: tuple[str, str, bytes] | None = None
        if logo_file is not None:
            lname, lbytes = logo_file
            if len(lbytes) > MAX_ASSET_BYTES:
                return handler.json(413, {"error": "asset_too_large", "message": "logo exceeds 64 MiB limit"})
            if not lbytes:
                return handler.json(400, {"error": "empty_asset", "message": "logo file is empty"})
            lstem, lext = _sanitize_file(lname, ALLOWED_IMAGE_EXT, "logo")
            logo_spec = (lstem, lext, lbytes)

        parsed_assets: list[tuple[str, str, bytes]] = []
        for idx, (aname, abytes) in enumerate(asset_files, start=1):
            if len(abytes) > MAX_ASSET_BYTES:
                return handler.json(413, {"error": "asset_too_large", "message": f"asset exceeds 64 MiB limit: {aname}"})
            if not abytes:
                return handler.json(400, {"error": "empty_asset", "message": f"asset file is empty: {aname}"})
            astem, aext = _sanitize_file(aname, ALLOWED_ASSET_EXT, f"asset_{idx}")
            parsed_assets.append((astem, aext, abytes))

        music_spec: tuple[str, str, bytes] | None = None
        if music_file is not None:
            mname, mbytes = music_file
            if len(mbytes) > MAX_ASSET_BYTES:
                return handler.json(413, {"error": "asset_too_large", "message": "music file exceeds 64 MiB limit"})
            if not mbytes:
                return handler.json(400, {"error": "empty_asset", "message": "music file is empty"})
            mstem, mext = _sanitize_file(mname, ALLOWED_AUDIO_EXT, "music")
            music_spec = (mstem, mext, mbytes)
    except ValueError as exc:
        return handler.json(400, {"error": "invalid_file", "message": str(exc)})

    # Validate reference video readability (and optional live-action guard) using temp file first
    ref_info: dict[str, Any] | None = None
    ref_source_path: Path | None = None
    tmp_ref_path: Path | None = None
    try:
        if ref_file is not None:
            _, ref_bytes = ref_file
            fd, tmp_name = tempfile.mkstemp(suffix=ref_ext)
            os.close(fd)
            tmp_ref_path = Path(tmp_name)
            tmp_ref_path.write_bytes(ref_bytes)
            try:
                ref_info = _verify_readable_video(tmp_ref_path)
            except ValueError:
                return handler.json(422, {"error": "invalid_reference", "message": "reference video could not be decoded"})
            if reject_live:
                reason = looks_live_action(tmp_ref_path)
                if reason:
                    return handler.json(422, {"error": reason, "code": "live_action"})
        elif ref_project_id:
            try:
                src_root = _safe_project(workspace, ref_project_id)
            except (ValueError, FileNotFoundError):
                return handler.json(404, {"error": "ref_project_not_found"})
            src_meta = load_meta(workspace, ref_project_id) or {}
            cands = [
                src_root / "source.mp4",
                src_root / "reference.mp4",
            ]
            if src_meta.get("reference_file"):
                cands.append(src_root / str(src_meta["reference_file"]))
            existing = next((c for c in cands if c.is_file()), None)
            if existing is None:
                return handler.json(404, {"error": "ref_video_not_found"})
            try:
                ref_info = _verify_readable_video(existing)
            except ValueError:
                return handler.json(422, {"error": "invalid_reference", "message": "reference video could not be decoded"})
            ref_source_path = existing
            ref_ext = existing.suffix.lower() or ".mp4"

        if not title:
            parsed_b = parse_brief(prompt) if prompt else {}
            host_name = urlparse(url).hostname if url else None
            title = (
                parsed_b.get("name")
                or host_name
                or (Path(ref_file[0]).stem if ref_file else None)
                or "Launch Video"
            )[:80]

        pid = "p" + secrets.token_hex(4)
        root = project_dir(workspace, pid)
        root.mkdir(parents=True)
        try:
            inputs_dir = root / "inputs"
            inputs_dir.mkdir(parents=True, exist_ok=True)
            out_dir = root / "out"
            out_dir.mkdir(parents=True, exist_ok=True)

            ref_rel: str | None = None
            if tmp_ref_path is not None:
                ref_rel = f"reference{ref_ext}"
                shutil.copy2(tmp_ref_path, root / ref_rel)
            elif ref_source_path is not None:
                ref_rel = f"reference{ref_ext}"
                shutil.copy2(ref_source_path, root / ref_rel)

            logo_path: Path | None = None
            if logo_spec is not None:
                logo_path = _write_unique(inputs_dir, f"logo_{logo_spec[0]}", logo_spec[1], logo_spec[2])

            saved_assets: list[Path] = []
            for astem, aext, abytes in parsed_assets:
                saved_assets.append(_write_unique(inputs_dir, astem, aext, abytes))

            music_path: Path | None = None
            if music_spec is not None:
                music_path = _write_unique(inputs_dir, f"music_{music_spec[0]}", music_spec[1], music_spec[2])

            jid = "j" + secrets.token_hex(4)
            meta: dict[str, Any] = {
                "id": pid,
                "title": title,
                "kind": "launch",
                "status": "queued",
                "updated": _now_iso(),
                "version": None,
                "confidence": None,
                "job_id": jid,
                "error": None,
                "url": url or None,
                "prompt": prompt,
                "brand_color": brand_color,
                "size": list(size),
                "fps": fps,
                "duration": duration,
                "samples": samples,
                "sound": sound,
                "demo_layout": demo_layout,
                "demo_witnesses": demo_witnesses,
                "ocr_ref": ocr_ref,
                "gpu": gpu,
                "reference_file": ref_rel,
                "reference_video": ref_info,
                "inputs": {
                    "logo": logo_path.relative_to(root).as_posix() if logo_path else None,
                    "assets": [p.relative_to(root).as_posix() for p in saved_assets],
                    "music": music_path.relative_to(root).as_posix() if music_path else None,
                },
            }
            (root / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

            spec = JobSpec(
                kind="launch",
                args={
                    "project_id": pid,
                    "workspace": str(workspace),
                    "out_dir": str(out_dir),
                    "ref": str(root / ref_rel) if ref_rel else None,
                    "url": url or None,
                    "prompt": prompt,
                    "brand_color": brand_color,
                    "size": list(size),
                    "fps": fps,
                    "duration": duration,
                    "samples": samples,
                    "sound": sound,
                    "demo_layout": demo_layout,
                    "demo_witnesses": demo_witnesses,
                    "ocr_ref": ocr_ref,
                    "gpu": gpu,
                    "logo": str(logo_path) if logo_path else None,
                    "assets": [str(p) for p in saved_assets],
                    "music": str(music_path) if music_path else None,
                },
            )
            job = jobs.submit("launch", spec=spec, job_id=jid, project_id=pid, stage="ingest", eta_s=60)
        except Exception:
            shutil.rmtree(root, ignore_errors=True)
            raise
    finally:
        if tmp_ref_path is not None:
            tmp_ref_path.unlink(missing_ok=True)

    return handler.json(201, {"project": meta, "job": job.to_json()})


def _resolve_output_video(out_dir: Path) -> Path | None:
    res = _read_json_opt(out_dir / "result.json")
    if isinstance(res, dict) and isinstance(res.get("video"), str):
        cand = Path(res["video"]).resolve()
        try:
            cand.relative_to(out_dir.resolve())
        except ValueError:
            cand = None  # type: ignore[assignment]
        if cand is not None and cand.is_file():
            return cand
    for fname in ("launch.mp4", "out.mp4", "video_silent.mp4"):
        p = out_dir / fname
        if p.is_file():
            return p
    return None


def preview_reference(root: Path, meta: dict) -> Path | None:
    """Use only the uploaded project-local reference for launch thumbnails and filmstrip."""
    name = meta.get("reference_file", "reference.mp4")
    if not isinstance(name, str):
        return None
    leaf = Path(name)
    if leaf.name != name or leaf.stem != "reference" or leaf.suffix.lower() not in ALLOWED_VIDEO_EXT:
        return None
    path = root / leaf
    return path if path.is_file() and not path.is_symlink() else None


def _artifacts_map(root: Path, pid: str, meta: dict[str, Any]) -> dict[str, str]:
    out_dir = root / "out"
    out_video = _resolve_output_video(out_dir)
    candidates = {
        "out.mp4": out_video if out_video is not None else (out_dir / "out.mp4"),
        "contact_sheet.jpg": out_dir / "contact_sheet.jpg",
        "blueprint.json": out_dir / "blueprint.json",
        "storyboard.json": out_dir / "storyboard.json",
        "verification.json": out_dir / "verification.json",
        "product.json": out_dir / "product" / "product.json",
        "result.json": out_dir / "result.json",
    }
    ref_rel = meta.get("reference_file")
    if isinstance(ref_rel, str) and (root / ref_rel).is_file():
        candidates["reference.mp4"] = root / ref_rel
    elif (root / "reference.mp4").is_file():
        candidates["reference.mp4"] = root / "reference.mp4"

    return {
        name: f"/api/launch/projects/{pid}/artifact/{name}"
        for name, p in candidates.items()
        if p.is_file()
    }


def handle_get_launch(handler, workspace: Path, jobs: JobStore, pid: str) -> None:
    try:
        root = _safe_project(workspace, pid)
    except ValueError:
        return handler.json(400, {"error": "invalid_request"})
    except FileNotFoundError:
        return handler.json(404, {"error": "not found"})

    meta = load_meta(workspace, pid)
    if meta is None:
        return handler.json(404, {"error": "not found"})
    job = _active_launch_job(jobs, pid, meta)
    out_dir = root / "out"

    return handler.json(
        200,
        {
            "project": meta,
            "job": job.to_json() if job is not None else None,
            "blueprint": _read_json_opt(out_dir / "blueprint.json"),
            "product": _read_json_opt(out_dir / "product" / "product.json"),
            "storyboard": _read_json_opt(out_dir / "storyboard.json"),
            "verification": _read_json_opt(out_dir / "verification.json"),
            "result": _read_json_opt(out_dir / "result.json"),
            "qc": _read_json_opt(out_dir / "qc.json"),
            "artifacts": _artifacts_map(root, pid, meta),
        },
    )


def _pin_demo_inputs(board: dict, approved: dict | None) -> None:
    """A rerender can change the edit, not the bound product asset or measured evidence."""
    from ..launch.witness import clean_demo_edit, validate_ordered_board

    # The workflow, including measured reference profiles, is generated by the
    # server. A submitted storyboard may edit approved annotations, not their basis.
    workflow = (approved or {}).get("workflow")
    if isinstance(workflow, dict):
        board["workflow"] = deepcopy(workflow)
    else:
        board.pop("workflow", None)
    originals = {s.get("id"): s for s in ((approved or {}).get("shots") or [])
                 if isinstance(s, dict) and s.get("template") == "ui_clip"}
    for shot in board["shots"]:
        if shot.get("template") != "ui_clip":
            shot.pop("sequence", None)
            continue
        original = originals.get(shot.get("id"))
        clip = (original or {}).get("params", {}).get("clip")
        if not isinstance(clip, dict) or not isinstance(shot.get("params"), dict):
            raise ValueError("A product recording must use a clip already selected for this storyboard.")
        params = shot["params"]
        demo = params.get("demo")
        if demo is None:
            demo = (original or {}).get("params", {}).get("demo") or {}
        params["clip"] = clip
        params["demo"] = clean_demo_edit(demo, clip["duration"])
        # Witness direction (including style grammar) is regenerated after pinning.
        params.pop("direction", None)
        if "role" in original:
            shot["role"] = original["role"]
        else:
            shot.pop("role", None)
        if "evidence" in original:
            shot["evidence"] = deepcopy(original["evidence"])
        else:
            shot.pop("evidence", None)
        if "sequence" in original:
            shot["sequence"] = original["sequence"]
            result = params["demo"].get("outcome_at_s")
            times = clip.get("frame_times_s") or []
            if result is not None and times and not any(result - 1e-6 <= t <= params["demo"]["out_s"] for t in times):
                raise ValueError("The edited step has no sampled product frame for the outcome.")
        else:
            shot.pop("sequence", None)
    validate_ordered_board(board, approved or {"shots":[]})


def handle_rerender_launch(handler, workspace: Path, jobs: JobStore, pid: str) -> None:
    if not handler.same_origin():
        return
    try:
        root = _safe_project(workspace, pid)
    except ValueError:
        return handler.json(400, {"error": "invalid_request"})
    except FileNotFoundError:
        return handler.json(404, {"error": "not found"})

    meta = load_meta(workspace, pid) or {}
    active = _active_launch_job(jobs, pid, meta)
    if active is not None and active.status in ("queued", "running"):
        return handler.json(409, {"error": "job_running"})

    data = handler._bounded_json(2 << 20)
    if data is None:
        return

    out_dir = root / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    board_path: Path | None = None
    board = data.get("board")
    if board is not None:
        if not isinstance(board, dict) or not isinstance(board.get("shots"), list) or not board["shots"]:
            return handler.json(400, {"error": "invalid_board", "message": "board must contain a non-empty shots array"})
        if not all(isinstance(s, dict) for s in board["shots"]):
            return handler.json(400, {"error": "invalid_board", "message": "each shot must be an object"})
        try:
            _pin_demo_inputs(board, _read_json_opt(out_dir / "storyboard.json"))
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            return handler.json(400, {"error": "invalid_board", "message": str(exc)})
        board_path = out_dir / "storyboard_override.json"
        board_path.write_text(json.dumps(board, indent=2, ensure_ascii=False), encoding="utf-8")

    prompt = str(data["prompt"]) if "prompt" in data and data["prompt"] is not None else str(meta.get("prompt") or "")
    brand_color = meta.get("brand_color")
    if "brand_color" in data:
        raw_c = str(data.get("brand_color") or "").strip()
        if raw_c:
            brand_color = normalize_hex(raw_c)
            if brand_color is None:
                return handler.json(400, {"error": "invalid_brand_color"})
        else:
            brand_color = None

    duration = meta.get("duration")
    if "duration" in data:
        try:
            duration = _float_opt(data.get("duration"), 5.0, 60.0)
        except ValueError as exc:
            return handler.json(400, {"error": "invalid_duration", "message": str(exc)})

    sound = _bool_val(data["sound"], default_val=bool(meta.get("sound", True))) if "sound" in data else bool(meta.get("sound", True))
    samples = _int_val(data.get("samples"), int(meta.get("samples") or 8), 1, 16)
    gpu = _bool_val(data.get("gpu"), default_val=bool(meta.get("gpu", os.environ.get("KEEPFRAME_LAUNCH_CPU") != "1")))

    inputs = meta.get("inputs") or {}
    ref_rel = meta.get("reference_file")
    ref_path = (root / ref_rel) if isinstance(ref_rel, str) and (root / ref_rel).is_file() else None
    logo_rel = inputs.get("logo")
    logo_path = (root / logo_rel) if isinstance(logo_rel, str) and (root / logo_rel).is_file() else None
    asset_paths = [str(root / rel) for rel in (inputs.get("assets") or []) if isinstance(rel, str) and (root / rel).is_file()]
    music_rel = inputs.get("music")
    music_path = (root / music_rel) if isinstance(music_rel, str) and (root / music_rel).is_file() else None

    reuse = bool(board_path is not None or (out_dir / "product" / "product.json").is_file() and prompt == meta.get("prompt") and brand_color == meta.get("brand_color"))

    spec = JobSpec(
        kind="launch",
        args={
            "project_id": pid,
            "workspace": str(workspace),
            "out_dir": str(out_dir),
            "ref": str(ref_path) if ref_path else None,
            "url": meta.get("url"),
            "prompt": prompt,
            "brand_color": brand_color,
            "size": list(meta.get("size") or [1920, 1080]),
            "fps": int(meta.get("fps") or 30),
            "duration": duration,
            "samples": samples,
            "sound": sound,
            "demo_layout": meta.get("demo_layout", "auto"),
            "demo_witnesses": meta.get("demo_witnesses") if board_path is None else None,
            "ocr_ref": bool(meta.get("ocr_ref", False)),
            "gpu": gpu,
            "logo": str(logo_path) if logo_path else None,
            "assets": asset_paths,
            "music": str(music_path) if music_path else None,
            "board_path": str(board_path) if board_path else None,
            "reuse": reuse,
        },
    )
    jid = "j" + secrets.token_hex(4)
    meta = write_meta(
        workspace,
        pid,
        status="queued",
        job_id=jid,
        error=None,
        prompt=prompt,
        brand_color=brand_color,
        duration=duration,
        sound=sound,
        samples=samples,
        gpu=gpu,
    )
    job = jobs.submit("launch", spec=spec, job_id=jid, project_id=pid, stage="storyboard" if board_path else "ingest", eta_s=45)
    return handler.json(202, {"project": meta, "job": job.to_json()})


def _parse_byte_range(header: str, file_size: int) -> tuple[int, int] | None:
    """Parse HTTP `Range` header into inclusive `(start, end)` or return None if invalid."""
    m = _RANGE_RE.fullmatch(header.strip())
    if not m or file_size <= 0:
        return None
    s_str, e_str = m.group(1), m.group(2)
    if not s_str and not e_str:
        return None
    if not s_str:
        suffix = int(e_str)
        if suffix <= 0:
            return None
        start = max(0, file_size - suffix)
        return start, file_size - 1
    start = int(s_str)
    end = int(e_str) if e_str else file_size - 1
    if start >= file_size or end < start:
        return None
    return start, min(end, file_size - 1)


def handle_get_artifact(handler, workspace: Path, pid: str, name: str) -> None:
    try:
        root = _safe_project(workspace, pid)
    except ValueError:
        return handler.json(400, {"error": "invalid_request"})
    except FileNotFoundError:
        return handler.json(404, {"error": "not found"})

    out_dir = root / "out"
    meta = load_meta(workspace, pid) or {}
    out_video = _resolve_output_video(out_dir)
    allowed: dict[str, Path] = {
        "out.mp4": out_video if out_video is not None else (out_dir / "out.mp4"),
        "contact_sheet.jpg": out_dir / "contact_sheet.jpg",
        "blueprint.json": out_dir / "blueprint.json",
        "storyboard.json": out_dir / "storyboard.json",
        "verification.json": out_dir / "verification.json",
        "product.json": out_dir / "product" / "product.json",
        "result.json": out_dir / "result.json",
    }
    if name == "reference.mp4":
        ref_rel = meta.get("reference_file")
        if isinstance(ref_rel, str):
            cand = (root / ref_rel).resolve()
            if cand.parent == root.resolve() and cand.is_file():
                allowed["reference.mp4"] = cand
        elif (root / "reference.mp4").is_file():
            allowed["reference.mp4"] = root / "reference.mp4"

    path = allowed.get(name)
    if path is None or not path.is_file():
        return handler.json(404, {"error": "not found"})

    ctype = _ARTIFACT_CTYPES.get(path.suffix.lower(), "application/octet-stream")
    size = path.stat().st_size
    range_hdr = handler.headers.get("Range")

    if range_hdr:
        span = _parse_byte_range(range_hdr, size)
        if span is None:
            handler.send_response(416)
            handler.send_header("content-range", f"bytes */{size}")
            handler.send_header("content-length", "0")
            handler.end_headers()
            return
        start, end = span
        length = end - start + 1
        handler.send_response(206)
        handler.send_header("content-type", ctype)
        handler.send_header("accept-ranges", "bytes")
        handler.send_header("content-range", f"bytes {start}-{end}/{size}")
        handler.send_header("content-length", str(length))
        handler.send_header("cache-control", "no-store")
        handler.end_headers()
        try:
            with path.open("rb") as fp:
                fp.seek(start)
                left = length
                while left > 0:
                    chunk = fp.read(min(65536, left))
                    if not chunk:
                        break
                    handler.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            log.debug("client closed connection during ranged artifact %s/%s", pid, name)
        return

    handler.send_response(200)
    handler.send_header("content-type", ctype)
    handler.send_header("accept-ranges", "bytes")
    handler.send_header("content-length", str(size))
    handler.send_header("cache-control", "no-store")
    handler.end_headers()
    try:
        with path.open("rb") as fp:
            while True:
                chunk = fp.read(65536)
                if not chunk:
                    break
                handler.wfile.write(chunk)
    except (BrokenPipeError, ConnectionResetError):
        log.debug("client closed connection during artifact %s/%s", pid, name)
