from __future__ import annotations
from pathlib import Path
import threading
import os
import tempfile
import hashlib
import json
import pickle
import shutil

import cv2
import numpy as np

from .propkeys import is_title_key
from .schema import Project, Scene, SceneRef, Version, dump, load_project_json, load_scene_json


_STORE_LOCK = threading.RLock()

def save_scene(scene: Scene, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(scene))


def load_scene(path: Path) -> Scene:
    return load_scene_json(Path(path).read_text())


def scene_dir(root: Path, scene_id: str) -> Path:
    return Path(root) / "scenes" / scene_id


def load_project(root: Path) -> Project:
    root = Path(root)
    with _STORE_LOCK:
        project = load_project_json((root / "project.json").read_text())
        if not project.analysis_migrated:
            for ref in project.scenes:
                versions = _versions_for(project, ref.id)
                if versions and not versions[-1].analysis_file:
                    latest = versions[-1]
                    latest.analysis_file = snapshot_from_stages(scene_dir(root, ref.id), load_scene(root / latest.scene_file))
            project.analysis_migrated = True
            _save_project(root, project)
        return project


def _save_project(root: Path, project: Project) -> None:
    with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as stream:
        stream.write(dump(project))
        temporary = Path(stream.name)
    try:
        os.replace(temporary, Path(root) / "project.json")
    finally:
        temporary.unlink(missing_ok=True)


def init_project(root: Path, source: dict, scene: Scene, note: str = "initial analysis",
                 analysis_file: str | None = None) -> Project:
    return init_project_scenes(
        root,
        source,
        [(scene, (0, scene.frames - 1), None)],
        note=note,
        analysis_files={scene.id: analysis_file},
    )


def init_project_scenes(
    root: Path,
    source: dict,
    scenes: list[tuple[Scene, tuple[int, int], dict | None]],
    *,
    links: list[dict] | None = None,
    note: str = "initial analysis",
    analysis_files: dict[str, str | None] | None = None,
) -> Project:
    root = Path(root)
    if (root / "project.json").exists():
        raise FileExistsError(root / "project.json")
    refs: list[SceneRef] = []
    versions: list[Version] = []
    for scene, frame_range, transition_out in scenes:
        rel = f"scenes/{scene.id}/scene.v1.json"
        save_scene(scene, root / rel)
        refs.append(SceneRef(id=scene.id, frames=frame_range, transition_out=transition_out))
        versions.append(Version(id="v1", parent=None, note=note, auto=True, scene_file=rel, analysis_file=(analysis_files or {}).get(scene.id)))
    project = Project(source=source, analysis_migrated=True, scenes=refs, links=links or [], versions=versions)
    _save_project(root, project)
    return project


def approve_scene(root: Path, scene_id: str, version_id: str) -> Project:
    root = Path(root)
    project = load_project(root)
    if not any(
        version.id == version_id and version.scene_file.startswith(f"scenes/{scene_id}/")
        for version in project.versions
    ):
        raise ValueError("version does not belong to scene")
    project.approved_scenes[scene_id] = version_id
    _save_project(root, project)
    return project


def _versions_for(project: Project, scene_id: str) -> list[Version]:
    return [v for v in project.versions if v.scene_file.startswith(f"scenes/{scene_id}/")]


def current_scene(root: Path, scene_id: str) -> tuple[Scene, Version]:
    project = load_project(root)
    v = _versions_for(project, scene_id)[-1]
    return load_scene(Path(root) / v.scene_file), v


def new_version(root: Path, scene_id: str, scene: Scene, note: str, auto: bool = True,
                analysis_file: str | None = None, parent_version: str | None = None) -> Version:
    root = Path(root)
    project = load_project(root)
    prev = _versions_for(project, scene_id)
    parent = next((v for v in prev if v.id == parent_version), None) if parent_version else (prev[-1] if prev else None)
    if parent_version and parent is None:
        raise ValueError("unknown parent version")
    n = len(prev) + 1
    rel = f"scenes/{scene_id}/scene.v{n}.json"
    if (root / rel).exists():
        raise FileExistsError(rel)  # append-only: never overwrite
    save_scene(scene, root / rel)
    v = Version(id=f"v{n}", parent=parent.id if parent else None, note=note, auto=auto, scene_file=rel,
                analysis_file=analysis_file if analysis_file is not None else (parent.analysis_file if parent else None))
    project.versions.append(v)
    _save_project(root, project)
    return v


def _publish(path: Path, data: bytes) -> None:
    """Publish complete content-addressed files without overwriting existing data."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        name = Path(tmp.name)
    try:
        try:
            os.link(name, path)
        except FileExistsError:
            pass
        except PermissionError:
            if not path.exists():
                os.replace(name, path)
    finally:
        if name.exists():
            name.unlink()

def _freeze_frames(sd: Path) -> str:
    source = sd / "stages/frames.npy"
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    rel = f"analysis/sources/{digest.hexdigest()}.npy"
    dst = sd / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as tmp:
            name = Path(tmp.name)
        try:
            shutil.copyfile(source, name)
            try:
                os.link(name, dst)
            except FileExistsError:
                pass
            except PermissionError:
                if not dst.exists():
                    os.replace(name, dst)
        finally:
            if name.exists():
                name.unlink()
    return rel

def mask_region(mask: np.ndarray, bbox) -> dict | None:
    """All contour rings, including holes, islands and disconnected components."""
    x, y, _, _ = map(int, bbox)
    binary = np.ascontiguousarray(mask, dtype=np.uint8)
    if not binary.any():
        return None
    contours, hierarchy = cv2.findContours(binary, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    rings = []
    for contour, relation in zip(contours, hierarchy[0]):
        points = contour.reshape(-1, 2) + [x, y]
        rings.append({"points": points.tolist(), "parent": int(relation[3])})
    yy, xx = np.nonzero(binary)
    return {"bbox": [int(xx.min()) + x, int(yy.min()) + y, int(xx.max()) + x + 1, int(yy.max()) + y + 1],
            "rings": rings, "source": "mask"}

def box_region(bbox, source="ocr") -> dict:
    x0, y0, x1, y1 = map(int, bbox)
    return {"bbox": [x0, y0, x1, y1], "source": source,
            "rings": [{"points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "parent": -1}]}

def intervals(frames) -> list[list[int]]:
    out = []
    for f in sorted(set(frames)):
        if out and f == out[-1][1] + 1:
            out[-1][1] = f
        else:
            out.append([f, f])
    return out

def save_snapshot(sd: Path, payload: dict) -> str:
    """Return a project-relative manifest reference. Equal observations deduplicate."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    digest = hashlib.sha256(raw).hexdigest()
    directory = sd / "analysis" / digest
    manifest = {k: v for k, v in payload.items() if k != "frames"}
    manifest["snapshot"] = digest
    for f, observations in enumerate(payload["frames"]):
        _publish(directory / f"{f}.json", json.dumps(observations, ensure_ascii=False).encode())
    _publish(directory / "manifest.json", json.dumps(manifest, ensure_ascii=False).encode())
    return f"scenes/{sd.name}/analysis/{digest}/manifest.json"

def snapshot_from_stages(sd: Path, scene) -> str | None:
    stages = sd / "stages"
    if not all((stages / name).is_file() for name in ("ids.json", "frames.npy", "tracks.pkl", "text.pkl")):
        return None
    ids = json.loads((stages / "ids.json").read_text())
    overrides = stages / "overrides.json"
    ov = json.loads(overrides.read_text()) if overrides.exists() else {}
    aliases = {b: a for a, b in ov.get("merge", [])}
    if (stages / "props.pkl").is_file():   # a merged title's fragments are observations of the title (legacy: none)
        props = pickle.loads((stages / "props.pkl").read_bytes())
        aliases.update({fk: k for k, p in props.items() if is_title_key(k) and isinstance(p, dict) for fk in p["fragments"]})
    elements = {e.id: e for e in scene.elements}
    observations = [{} for _ in range(scene.frames)]
    seen: dict[str, list[int]] = {}

    def target(key):
        visited = set()
        while key in aliases and key not in visited:
            visited.add(key)
            key = aliases[key]
        eid = ids.get(key)
        return eid if eid in elements else None

    def add(eid, f, region, ocr=None):
        if eid is None or region is None or not 0 <= f < scene.frames:
            return
        obj = observations[f].setdefault(eid, {"id": eid, "kind": elements[eid].kind, "regions": [], "ocr": []})
        obj["regions"].append(region)
        if ocr is not None:
            obj["ocr"].append(ocr)
        seen.setdefault(eid, []).append(f)

    for track in pickle.loads((stages / "tracks.pkl").read_bytes()):
        for f, region in track.regions.items():
            add(target(f"o{track.id}"), f, mask_region(region.mask, region.bbox))
    solids_path = stages / "solids.pkl"
    if solids_path.is_file():
        for i, solid in enumerate(pickle.loads(solids_path.read_bytes())):
            for f, (bbox, mask) in solid.frames.items():
                x0, y0, x1, y1 = bbox
                if mask.shape != (y1 - y0, x1 - x0):  # Legacy full-frame cache.
                    mask = mask[y0:y1, x0:x1]
                add(target(f"solid{i + 1}"), f, mask_region(mask, bbox))
    movers_path = stages / "movers.pkl"
    if movers_path.is_file():
        for mover in pickle.loads(movers_path.read_bytes()):
            for f, (bbox, mask) in mover.frames.items():
                add(target(f"m{mover.id}"), f, mask_region(mask, bbox))
    text = pickle.loads((stages / "text.pkl").read_bytes())
    for track in text["tracks"]:
        for f, box in track.boxes.items():
            add(target(f"t{track.id}"), f, box_region(box.bbox, getattr(box, "source", "ocr")),
                {"text": box.text, "confidence": float(box.conf) if box.conf is not None else None, "bbox": list(box.bbox)})
    payload = {"schema": "keepframe.analysis/1", "size": list(scene.size), "frame_count": scene.frames,
               "frames_file": _freeze_frames(sd),
               "objects": [{"id": eid, "kind": elements[eid].kind, "intervals": intervals(fs)} for eid, fs in seen.items()],
               "frames": [list(frame.values()) for frame in observations]}
    return save_snapshot(sd, payload)

