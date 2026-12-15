"""Project metadata (meta.json): one shared dict per project directory.

Keys: id, title, status (uploaded|review|error|rejected), updated (UTC ISO),
version (current version id or None), confidence (float|None), mode/range
(analysis window), scene (current scene id), job_id, error, reason (rejected
projects), approved_scenes, demo/demo_revision (the built-in sample).
Writers: create_project/create_rejected_project here, write_meta partial
updates (jobs dispatch, server), web.demo's sample row. Readers use .get().
"""
from __future__ import annotations
import json, secrets, shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from keepframe.ir.store import load_project


def base_meta(pid: str, title: str, status: str, **extra) -> dict:
    """A meta.json row: the keys every writer starts from, plus its own extras."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    row = {"id": pid, "title": title, "status": status, "updated": now,
           "version": extra.pop("version", None), "confidence": extra.pop("confidence", None)}
    row.update(extra)
    return row


def project_dir(workspace: Path, project_id: str) -> Path:
    return Path(workspace) / project_id

def list_projects(workspace: Path) -> list[dict]:
    rows = []
    for p in Path(workspace).iterdir() if Path(workspace).is_dir() else []:
        if not p.is_dir():
            continue
        row = load_meta(workspace, p.name)
        if row is not None:
            rows.append(row)
    rows.sort(key=lambda r: r.get("updated", ""), reverse=True)
    return rows

def create_project(workspace: Path, title: str, video: Path, mode: str, range_: tuple[int, int] | None) -> dict:
    video = Path(video)
    if not video.exists():
        raise FileNotFoundError(video)
    if mode not in ("range", "full"):
        raise ValueError(mode)
    pid = "p" + secrets.token_hex(4)
    root = project_dir(workspace, pid)
    root.mkdir(parents=True)
    shutil.copy2(video, root / "source.mp4")
    row = base_meta(pid, title, "uploaded", mode=mode, range=list(range_) if range_ else None)
    (root / "meta.json").write_text(json.dumps(row, indent=2, sort_keys=True))
    return row

def create_rejected_project(workspace: Path, title: str, reason: str) -> dict:
    pid = "p" + secrets.token_hex(4)
    root = project_dir(workspace, pid)
    root.mkdir(parents=True)
    row = base_meta(pid, title, "rejected", reason=reason)
    (root / "meta.json").write_text(json.dumps(row, indent=2, sort_keys=True), encoding="utf-8")
    return row


def load_meta(workspace: Path, project_id: str) -> dict | None:
    root = project_dir(workspace, project_id)
    meta = root / "meta.json"
    if meta.is_file():
        return json.loads(meta.read_text(encoding="utf-8"))
    manifest = root / "project.json"
    if not manifest.is_file():
        return None
    try:
        project = load_project(root)
    except Exception:
        return None
    source = project.source
    source_file = source.get("file")
    title = Path(str(source_file)).stem if source_file else root.name
    latest = project.versions[-1].id if project.versions else None
    scene = project.scenes[0].id if project.scenes else None
    updated = datetime.fromtimestamp(manifest.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    row = base_meta(root.name, title or root.name, "review", version=latest, scene=scene,
                    approved_scenes=project.approved_scenes)
    row["updated"] = updated
    for key in ("mode", "range"):
        if key in source:
            row[key] = source[key]
    return row


def write_meta(workspace: Path, project_id: str, **updates: Any) -> dict:
    root = project_dir(workspace, project_id)
    meta_path = root / "meta.json"
    meta = load_meta(workspace, project_id)
    if meta is None:
        raise FileNotFoundError(root)
    meta.update(updates)
    meta["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8")
    return meta
