#!/usr/bin/env python3
"""Export the deterministic Keepframe Review demo into a static directory for GitHub Pages."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from keepframe.analyze.constraints import DEFAULT_KEEP_PRESET, apply_keep_preset, extract_constraints  # noqa: E402
from keepframe.ir.store import load_project  # noqa: E402
from keepframe.review.overlay import frame_overlay, read_manifest  # noqa: E402
from keepframe.web.demo import DEMO_ID, DEMO_SCENE, ensure_demo_project  # noqa: E402
from keepframe.web.server import ReviewState, review_state_payload  # noqa: E402


def build_demo_site(out_dir: Path) -> Path:
    """Populate <out_dir>/demo-data and brand assets from the built-in synthetic demo."""
    out_dir = Path(out_dir)
    data_dir = out_dir / "demo-data"
    data_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        ensure_demo_project(ws)
        root = ws / DEMO_ID
        state = ReviewState(root, DEMO_SCENE)
        scene, version = state.scene(None)
        scene.constraints = apply_keep_preset(extract_constraints(scene), DEFAULT_KEEP_PRESET)
        project = load_project(root)
        payload = review_state_payload(project, version, scene, None, state.job, status="review")
        payload["analysis"] = read_manifest(root, version.analysis_file) if version.analysis_file else None
        (data_dir / "state.json").write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )

        for frame_idx in range(scene.frames):
            overlay = frame_overlay(root, scene, version, frame_idx)
            (data_dir / f"overlay-{frame_idx}.json").write_text(
                json.dumps(overlay, ensure_ascii=False),
                encoding="utf-8",
            )
            (data_dir / f"frame-{frame_idx}.png").write_bytes(
                state.orig_png(frame_idx, version.id)
            )

    web_static = ROOT / "keepframe" / "web" / "static"
    for name in ("logo.png", "icon.png"):
        src = web_static / name
        if src.is_file():
            shutil.copy2(src, out_dir / name)

    social = ROOT / "docs" / "assets" / "github-social-preview.png"
    if social.is_file():
        shutil.copy2(social, out_dir / "social-preview.png")

    return out_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build static GitHub Pages demo data for Keepframe")
    parser.add_argument("--out", default="site", help="Output directory (default: site)")
    args = parser.parse_args(argv)
    build_demo_site(Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
