"""Screenshot an HTML *view* page (Keepframe's compose template or a kf-script page) with Playwright.

This is not a scene render backend: `render()` draws every Keepframe scene and launch video with the
`aes` binary. Only the HTML views that Keepframe emits as artifacts (compose / kf-script) still run
their own JS runtime, and this helper captures those pages through the same `window.__ready` /
`window.__seek(f)` / `window.__bbox(id)` contract the pages expose.
"""
from __future__ import annotations

import json, shutil, subprocess
from dataclasses import asdict
from pathlib import Path

from ..ir.schema import Scene
from .renderer import RenderError, RenderResult, frame_hash, write_mp4


def render_page(html: Path, scene: Scene, out_dir: Path, frames: list[int] | None = None,
                mp4: bool = False, probe: bool = True) -> RenderResult:
    from playwright.sync_api import sync_playwright

    out_dir = Path(out_dir)
    frames_dir = out_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    frames = list(range(scene.frames)) if frames is None else list(frames)
    W, H = scene.size
    ids = [e.id for e in scene.elements]
    hashes: list[str] = []
    bboxes: dict[str, list[list[float]]] = {i: [] for i in ids}
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-gpu", "--hide-scrollbars", "--force-color-profile=srgb"])
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        page.goto(Path(html).resolve().as_uri())
        page.wait_for_function("window.__ready === true")
        for i, f in enumerate(frames):
            got = page.evaluate("f => window.__seek(f)", f)
            if isinstance(got, dict) and got.get("error"):   # a video frame did not land: never a wrong frame
                browser.close()
                raise RenderError(str(got["error"]))
            png = page.screenshot(type="png", clip={"x": 0, "y": 0, "width": W, "height": H}, animations="disabled")
            (frames_dir / f"f_{i:05d}.png").write_bytes(png)
            hashes.append(frame_hash(png))
            if probe:
                rects = page.evaluate("ids => ids.map(i => window.__bbox(i))", ids)
                for eid, r in zip(ids, rects):
                    bboxes[eid].append([float(v) for v in r])
        browser.close()
    result = RenderResult(frames_dir=frames_dir, frames=frames, hashes=hashes, bboxes=bboxes)
    if mp4:
        result.mp4 = write_mp4(frames_dir, scene.fps, out_dir / "render.mp4")
    (out_dir / "render.json").write_text(json.dumps({**asdict(result), "frames_dir": str(frames_dir),
                                                      "mp4": str(result.mp4) if result.mp4 else None}, indent=2))
    return result
