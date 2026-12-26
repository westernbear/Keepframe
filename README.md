<p align="center">
  <img src="docs/assets/logo.png" width="88" height="88" alt="Keepframe">
</p>

<h1 align="center">Keepframe</h1>

<p align="center">
  Turn any motion reference and product brief into a native <code>aesthetic++</code> launch video — or convert 2D motion graphics and UI clips into editable After Effects compositions.
</p>

<p align="center">
  <a href="https://github.com/westernbear/Keepframe/actions/workflows/ci.yml"><img src="https://github.com/westernbear/Keepframe/actions/workflows/ci.yml/badge.svg?branch=master" alt="CI"></a>
  <a href="https://github.com/westernbear/Keepframe/releases"><img src="https://img.shields.io/github/v/release/westernbear/Keepframe" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/westernbear/Keepframe" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB" alt="Python 3.11 and 3.12">
</p>

<p align="center">
  <a href="https://westernbear.github.io/Keepframe/demos/#launch">Watch Demos</a> ·
  <a href="https://westernbear.github.io/Keepframe/">Interactive Review</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="#showcase">Showcase</a> ·
  <a href="#after-effects">After Effects</a> ·
  <a href="docs/README.md">Docs</a>
</p>

<p align="center">
  <a href="https://westernbear.github.io/Keepframe/demos/#launch">
    <img src="docs/assets/keepframe-launch-teaser.gif" alt="Keepframe flagship launch video rendered natively with aesthetic++ (ae.comp / keepframe.scene/3)" width="100%">
  </a>
</p>

<p align="center">
  <sub>
    Flagship launch film synthesized in modular <code>ae.comp</code> (<code>keepframe.scene/3</code>) with 2.5D perspective choreography, embedded OpenPBR 3D geometry (<code>ae.layer.scene3d</code>), and licensed audio.<br>
    <a href="https://westernbear.github.io/Keepframe/demos/#launch">▶ Watch with sound in browser player</a> ·
    <a href="docs/assets/keepframe-launch.mp4">Download MP4</a> ·
    <a href="docs/cli.md#launch-video-generation">CLI options</a>
  </sub>
</p>

---

## Showcase

All videos below were compiled and rendered natively with `aesthetic++` (`ae.comp` / `keepframe.scene/3`) with licensed CC BY 4.0 audio, each using a distinct shot rhythm (5–9 cuts, varied beat pacing), continuous camera/2.5D/3D choreography, and verified by Keepframe's 3-frame-per-shot (`IN`/`MID`/`OUT`) `critique_render` (`motion_dynamics`, `cadence`, `depth_craft`, `layout`, `audio`). Click any preview to watch with sound in the browser player.

| CloudPulse · 클라우드펄스 (Korean SaaS · 16:9) | VectorForge (Design Systems Studio · 16:9) |
|---|---|
| [![CloudPulse Korean SaaS preview](docs/assets/demo-cloudpulse-ko.gif)](https://westernbear.github.io/Keepframe/demos/#cloudpulse) | [![VectorForge Design Systems preview](docs/assets/demo-vectorforge-en.gif)](https://westernbear.github.io/Keepframe/demos/#vectorforge) |
| 7 dynamic cuts · 2.5D split YAML IDE, live spline/equalizer & orbiting 3D OpenPBR core (`Pretendard`) · [▶ Watch](https://westernbear.github.io/Keepframe/demos/#cloudpulse) ([MP4](docs/assets/demo-cloudpulse-ko.mp4)) | 7 elastic cuts · Aurora glass dock, Flex reflow, domain-warp `swirl` shader & 3D chrome/glass torus · [▶ Watch](https://westernbear.github.io/Keepframe/demos/#vectorforge) ([MP4](docs/assets/demo-vectorforge-en.mp4)) |
| **CloudPulse · 클라우드펄스 (Dark Minimal · 16:9)** | **VectorForge (Dark/Light UI · 16:9)** |
| [![CloudPulse Dark Minimal preview](docs/assets/demo-cloudpulse-dark-ko.gif)](https://westernbear.github.io/Keepframe/demos/#cloudpulse-dark) | [![VectorForge Dark/Light UI preview](docs/assets/demo-vectorforge-loom-en.gif)](https://westernbear.github.io/Keepframe/demos/#vectorforge-loom) |
| 7 tension-and-release cuts · Perspective crosshair grid, accelerating slot-wheel, stark-white punch-in & 2.5D metrics · [▶ Watch](https://westernbear.github.io/Keepframe/demos/#cloudpulse-dark) ([MP4](docs/assets/demo-cloudpulse-dark-ko.mp4)) | 7 alternating dark/light cuts · Animated orb→pill shape morph, 2.5D 3-card fan-out & SVG check morph · [▶ Watch](https://westernbear.github.io/Keepframe/demos/#vectorforge-loom) ([MP4](docs/assets/demo-vectorforge-loom-en.mp4)) |
| **CloudPulse · 클라우드펄스 (Square · 1:1)** | **VectorForge (Vertical Reels · 9:16)** |
| [![CloudPulse Square 1:1 preview](docs/assets/demo-cloudpulse-1x1-ko.gif)](https://westernbear.github.io/Keepframe/demos/#cloudpulse-1x1) | [![VectorForge Vertical 9:16 preview](docs/assets/demo-vectorforge-9x16-en.gif)](https://westernbear.github.io/Keepframe/demos/#vectorforge-9x16) |
| 9 hyper-kinetic cuts (9.7 cuts/10s) · Rapid black/orange/white beat hits, invert flash, `tile_matrix` & `mosaic_ring` · [▶ Watch](https://westernbear.github.io/Keepframe/demos/#cloudpulse-1x1) ([MP4](docs/assets/demo-cloudpulse-1x1-ko.mp4)) | 8 vertical cuts (7.6 cuts/10s) · Vertical whip-pans, invert flash, gold highlighter `rich_text`, camera shake & 2.5D IDE · [▶ Watch](https://westernbear.github.io/Keepframe/demos/#vectorforge-9x16) ([MP4](docs/assets/demo-vectorforge-9x16-en.mp4)) |

Also included: [▶ Instrument Studio Edit](https://westernbear.github.io/Keepframe/demos/#studio) ([MP4](docs/assets/keepframe-launch-studio.mp4)) · [Verification report](docs/qa/launch/reference-style-verification.md) · [Story-beats A/B](docs/qa/2026-12-21-story-chains.md)

## Quickstart

### Prerequisites

Install **Git**, **Python 3.12**, **FFmpeg** (`ffprobe` included), and the [`aesthetic-plusplus` (`aes`) binary](https://github.com/westernbear/aesthetic-plusplus) (`--aes-bin`, `KEEPFRAME_AES_BIN`, or `PATH`). See the [installation guide](docs/installation.md) for Docker and GPU options.

```bash
git clone https://github.com/westernbear/Keepframe.git
cd Keepframe
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install '.[ocr]'
python -m playwright install chromium   # used only for site capture in ingest/brand
```

### Generate a launch video

```bash
# Closed-loop native aes agent (keepframe.dossier/1 + StyleMemory + ae.comp / keepframe.scene/3)
keepframe launch --mode aes-agent \
  --ref ref.mp4 --url https://example.com \
  --prompt "Brand: Product headline & key features" \
  --workspace ./data/workspace --out ./launch-aes

# Deterministic template lowerer (default, keepframe.scene/2)
keepframe launch \
  --ref ref.mp4 --url https://example.com \
  --prompt "Product features & metrics..." \
  --logo logo.svg --asset ui.png --out ./launch
```

### Launch the web studio

```bash
keepframe serve --workspace ./data/workspace --no-admin
```

Open the [Launch Studio](http://127.0.0.1:8765/launch), [local review sample](http://127.0.0.1:8765/demo), or [upload a clip](http://127.0.0.1:8765/new). No LLM API key is required for the sample; a read-only preview is also hosted at [westernbear.github.io/Keepframe](https://westernbear.github.io/Keepframe/).

## Native `aes` Pipeline

Keepframe renders every frame and video through the native Rust compositor **`aesthetic-plusplus`** (`aes`) — Chromium is never used for scene rendering, and Lottie plans are retired.

| Stage | How it works |
|---|---|
| **Assimilate** | Extracts perceptual foreground/accent palettes, `border_mad` polarity, `flash`/`wipe`/hard-cut transitions, `rhythm` (`cuts_per_10s`, `dur_cv`, `tempo_class`), 2.5D/3D `depth_profile` (oblique edges, shading/DOF, optical-flow parallax), `active_boxes`, and an `IN/MID/OUT` contact sheet into `keepframe.dossier/1`, cached and recalled across runs via `<workspace>/style_memory/`. |
| **Author & Critique** | `--mode aes-agent` stages BGM/beats and product assets into `assets/`, generates modular `ae.comp` (`keepframe.scene/3`) programs, and loops `aes compile` → `aes inspect` → 3-frame-per-shot (`IN`/`MID`/`OUT`) render → objective (`motion_dynamics`, `cadence`, `staging_variety`, `depth_craft`, palette/layout/audio) + VLM `critique_render` repair. `--mode template` (default) lowers deterministically to `keepframe.scene/2`. |
| **Render & Verify** | `keepframe render` executes `aes render` directly (`--backend aes`) with native FFmpeg audio muxing; `keepframe verify` probes geometry via `aes inspect`. |
| **Session Agent** | Resident `SessionAgent` exposes `assimilate_reference`, `aes_language_guide`, `write_aes`, `compile_aes`, `critique_aes`, and `render_aes` alongside structured layer edits. |

## After Effects

Keepframe also analyzes 2D motion graphics and screen recordings into editable layers so you can inspect detected tracks, lock motion predicates, change text/color/timing, or export an editable composition to After Effects 24.1+ on Windows.

[![Side-by-side comparison of an original motion clip and a Keepframe edit that changes New to Now](docs/assets/keepframe-before-after.gif)](docs/example.md)

[Worked example (New → Now)](docs/example.md) · [After Effects setup](docs/after-effects.md) · [Architecture & limits](docs/architecture.md)

## Contributing & License

[Contributing](CONTRIBUTING.md) · [Good first issues](https://github.com/westernbear/Keepframe/labels/good%20first%20issue) · [Support](SUPPORT.md) · [Security](SECURITY.md)

Keepframe is released under the [MIT License](LICENSE). Bundled third-party components retain their [license terms](THIRD_PARTY_NOTICES.md).
