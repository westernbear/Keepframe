"""Reading a version's analysis snapshot back as a per-frame overlay."""
from __future__ import annotations

import json
from pathlib import Path


def read_manifest(root: Path, analysis_file: str) -> dict:
    return json.loads((root / analysis_file).read_text(encoding="utf-8"))


def frame_overlay(root: Path, scene, version, frame: int) -> dict:
    if not 0 <= frame < scene.frames:
        raise IndexError("frame out of range")
    result = {"scene": scene.id, "version": version.id, "frame": frame, "size": list(scene.size),
              "available": bool(version.analysis_file), "snapshot": None, "objects": []}
    if not version.analysis_file:
        return result
    manifest = read_manifest(root, version.analysis_file)
    result.update(size=manifest["size"], snapshot=manifest["snapshot"])
    result["objects"] = json.loads((root / version.analysis_file).with_name(f"{frame}.json").read_text(encoding="utf-8"))
    return result
