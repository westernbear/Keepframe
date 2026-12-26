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


_DEMO_VIDEOS = (
    {
        "id": "cloudpulse",
        "file": "demo-cloudpulse-ko.mp4",
        "title": "클라우드펄스 (CloudPulse) — Korean SaaS Launch Demo (with sound)",
        "meta": "Reference: YouMotion dark neon showcase (18.0s, 11 shots) · User brief (KO) + PNG logo + Korean UI PNG + MP4 clip + -15.5 LUFS mix",
        "metrics": "Style fidelity 0.8598 · Polarity arc 1.00 · Originality 1.00 · Assets 2/2",
    },
    {
        "id": "vectorforge",
        "file": "demo-vectorforge-en.mp4",
        "title": "VectorForge — English SaaS Launch Demo",
        "meta": "Reference: Keepframe Launch Studio (19.6s, 5 shots) · User brief (EN) + SVG logo + UI PNG",
        "metrics": "Style fidelity 0.9139 · Polarity arc 1.00 · QC critical 0 · Originality 1.00",
    },
    {
        "id": "cloudpulse-dark",
        "file": "demo-cloudpulse-dark-ko.mp4",
        "title": "클라우드펄스 (CloudPulse) — Dark Minimal 16:9 Launch Demo (with sound)",
        "meta": "Reference: Obsidian-dark minimal SaaS reel (26.8s, 7 shots, light punch-in) · Web music: Happy Alley (112 BPM, CC BY 4.0) + SFX",
        "metrics": "Style fidelity 0.7780 · Polarity arc 0.90 · QC issues 0 · Originality 1.00 · -14.2 LUFS",
    },
    {
        "id": "vectorforge-loom",
        "file": "demo-vectorforge-loom-en.mp4",
        "title": "VectorForge — Dark/Light UI 16:9 Launch Demo (with sound)",
        "meta": "Reference: Dark-blue/light glassmorphic product reel (34.0s, 21 shots) · Web music: Finding the Balance (75 BPM, CC BY 4.0) + SFX",
        "metrics": "Style fidelity 0.7912 · Polarity arc 0.90 · Layout QC 0 · Originality 1.00 · -14.4 LUFS",
    },
    {
        "id": "cloudpulse-1x1",
        "file": "demo-cloudpulse-1x1-ko.mp4",
        "title": "클라우드펄스 (CloudPulse) — Square 1:1 Showreel Launch Demo (with sound)",
        "meta": "Reference: Rapid-cut 1:1 motion showreel (16.0s, 15 shots) · 1080×1080 · Web music: Porch Swing Days (130 BPM, CC BY 4.0) + SFX",
        "metrics": "1:1 Square · 18.7s · Layout QC 0 · Originality 1.00 · Assets 2/2",
    },
    {
        "id": "vectorforge-9x16",
        "file": "demo-vectorforge-9x16-en.mp4",
        "title": "VectorForge — Vertical 9:16 Reels Launch Demo (with sound)",
        "meta": "Reference: Vertical 9:16 dark-to-accent drop reel (11.0s, 4 shots) · 1080×1920 · Web music: Cipher (150 BPM, CC BY 4.0) + SFX",
        "metrics": "9:16 Vertical · Style fidelity 0.8162 · Polarity arc 1.00 · Layout QC 0 · Originality 1.00",
    },
    {
        "id": "launch",
        "file": "keepframe-launch.mp4",
        "title": "Keepframe — 35s Product Launch Film (with sound)",
        "meta": "Generated with keepframe launch from URL + reference motion style + native UI reconstruction + licensed SFX/music",
        "metrics": "35s · 1280×720 · AAC Stereo",
    },
    {
        "id": "studio",
        "file": "keepframe-launch-studio.mp4",
        "title": "Keepframe Studio — 5-Scene Instrument Launch Edit",
        "meta": "Dark slate Instrument studio reference edit used to validate calm motion-graphics pacing",
        "metrics": "19.6s · 1920×1080 · 30fps",
    },
)


def _demos_html(available: list[dict[str, str]]) -> str:
    cards = []
    for item in available:
        vid_id = item["id"]
        fname = item["file"]
        cards.append(
            f'''      <article id="{vid_id}" class="card">
        <div class="card-head">
          <div>
            <h2>{item["title"]}</h2>
            <p class="meta">{item["meta"]}</p>
          </div>
          <a class="dl" href="./{fname}" download>Download MP4</a>
        </div>
        <div class="player-wrap">
          <video controls playsinline preload="metadata" src="./{fname}"></video>
        </div>
        <p class="metrics">{item["metrics"]}</p>
      </article>'''
        )
    cards_html = "\n".join(cards)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Keepframe — Launch Video Demos</title>
  <style>
    :root {{
      --canvas: #0b0b0c; --surface: #121214; --surface2: #19191c;
      --hairline: #2c2c31; --ink: #eeeef0; --muted: #9c9ca5; --brand: #ffb020;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; background: var(--canvas); color: var(--ink);
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Pretendard", system-ui, sans-serif;
      line-height: 1.5;
    }}
    header {{
      border-bottom: 1px solid var(--hairline); background: var(--surface);
      padding: 14px 24px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
    }}
    .brand {{ display: flex; align-items: center; gap: 10px; font-weight: 600; font-size: 16px; color: var(--ink); text-decoration: none; }}
    .nav {{ display: flex; flex-wrap: wrap; gap: 12px; margin-top: 24px; font-size: 13px; }}
    .nav a {{ color: var(--muted); text-decoration: none; padding: 6px 10px; border: 1px solid var(--hairline); border-radius: 4px; }}
    .nav a:hover {{ color: var(--ink); border-color: var(--ink); }}
    a {{ min-height: 44px; display: inline-flex; align-items: center; }}
    :focus-visible {{ outline: 2px solid var(--brand); outline-offset: 2px; }}
    @media (prefers-reduced-motion: no-preference) {{
      a {{ transition: color 150ms ease-out, border-color 150ms ease-out; }}
    }}
    main {{ max-width: 1120px; margin: 0 auto; padding: 28px 20px 64px; }}
    h1 {{ margin: 0 0 8px; font-size: 32px; font-weight: 500; line-height: 1.13; letter-spacing: -0.02em; }}
    .lead {{ margin: 0 0 28px; color: var(--muted); font-size: 14px; max-width: 72ch; }}
    .grid {{ display: grid; gap: 24px; }}
    .card {{
      background: var(--surface); border: 1px solid var(--hairline); border-radius: 6px; padding: 16px; min-width: 0; overflow-wrap: anywhere;
    }}
    .card:target {{ border-color: var(--brand); }}
    .card-head {{ display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 12px; }}
    .card h2 {{ margin: 0 0 4px; font-size: 18px; }}
    .meta {{ margin: 0; font-size: 13px; color: var(--muted); }}
    .dl {{
      color: var(--ink); background: var(--surface2); border: 1px solid var(--hairline); border-radius: 4px;
      padding: 6px 12px; font-size: 12px; text-decoration: none; white-space: nowrap;
    }}
    .dl:hover {{ border-color: var(--muted); }}
    .player-wrap {{ background: #000; border: 1px solid var(--hairline); border-radius: 6px; overflow: hidden; }}
    video {{ display: block; width: 100%; max-height: 620px; }}
    .metrics {{
      margin: 10px 0 0; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; color: var(--brand);
    }}
  </style>
</head>
<body>
  <header>
    <a class="brand" href="../">Keepframe</a>
  </header>
  <main>
    <h1>Generated SaaS Launch Video Demos</h1>
    <p class="lead">
      End-to-end launch videos produced by <code>keepframe launch</code>: extracting shot boundaries, transitions, polarity arcs,
      and easing curves from professional motion references while rendering original brand visuals and copy.
    </p>
    <div class="grid">
{cards_html}
    </div>
    <nav class="nav">
      <a href="../">Interactive Review Demo</a>
      <a href="https://github.com/westernbear/Keepframe">GitHub</a>
    </nav>
  </main>
</body>
</html>
"""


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

    demos_dir = out_dir / "demos"
    demos_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = ROOT / "docs" / "assets"
    available: list[dict[str, str]] = []
    for item in _DEMO_VIDEOS:
        src = assets_dir / item["file"]
        if src.is_file():
            shutil.copy2(src, demos_dir / item["file"])
            available.append(item)
    (demos_dir / "index.html").write_text(_demos_html(available), encoding="utf-8")

    return out_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build static GitHub Pages demo data for Keepframe")
    parser.add_argument("--out", default="site", help="Output directory (default: site)")
    args = parser.parse_args(argv)
    build_demo_site(Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
