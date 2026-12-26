<p align="center">
  <img src="docs/assets/logo.png" width="96" height="96" alt="Keepframe">
</p>

<h1 align="center">Keepframe</h1>

<p align="center">
  Make a SaaS launch video from a product URL and a reference clip, or turn 2D motion graphics and UI recordings into editable After Effects compositions.
</p>

<p align="center">
  <a href="https://github.com/westernbear/Keepframe/actions/workflows/ci.yml"><img src="https://github.com/westernbear/Keepframe/actions/workflows/ci.yml/badge.svg?branch=master" alt="CI"></a>
  <a href="https://github.com/westernbear/Keepframe/releases"><img src="https://img.shields.io/github/v/release/westernbear/Keepframe" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/westernbear/Keepframe" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/tested%20on-Python%203.11%20%7C%203.12-3776AB" alt="Tested on Python 3.11 and 3.12">
</p>

<p align="center">
  <a href="https://westernbear.github.io/Keepframe/">Try the interactive demo</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="#launch-videos">Launch videos</a> ·
  <a href="#after-effects">After Effects</a> ·
  <a href="docs/README.md">Documentation</a>
</p>

[![Side-by-side comparison of an original motion clip and a Keepframe edit that changes New to Now](docs/assets/keepframe-before-after.gif)](docs/example.md)

Keepframe rebuilt this reference as editable layers. The edit changes **New** to **Now** and passes the checks for the original motion. [Run the example](docs/example.md).

## Quickstart

### Try it in your browser (no install)

Open the [read-only demo](https://westernbear.github.io/Keepframe/). Move the timeline one frame at a time, then select the **New** text track to inspect its measured position and appearance. The browser demo uses a fixed sample; editing and exports run locally.

### Run the full app on Linux

Install Git, Python 3.12, and FFmpeg (including `ffprobe`), then run:

```bash
git clone https://github.com/westernbear/Keepframe.git
cd Keepframe
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install '.[ocr]'
python -m playwright install chromium
keepframe serve --workspace ./data/workspace --no-admin
```

Open the [local sample](http://127.0.0.1:8765/demo) or [upload a clip](http://127.0.0.1:8765/new). The sample does not require an LLM API key. To reproduce the **New → Now** edit and MP4 export, follow the [worked example](docs/example.md).

See the [installation guide](docs/installation.md) for Docker builds, optional GPU support, and prerequisites. This quickstart uses a source checkout rather than requiring a published package or container image.

## Launch videos

`keepframe launch` extracts a shot-level motion & style blueprint (cuts, flash/wipe/hard-cut transitions & directions, perceptual ink/accent palettes, dark/light/accent polarity arc, background texture, active composition boxes, easing curves) from a professional reference clip, combines it with your free-form Korean/English prompt, service URL, and product assets (logo PNG/SVG, UI screenshots, demo MP4 clips, music), and renders a verified 1080p launch video with the `aes` compositor. Use `--mode template` (default) for deterministic template lowering (`keepframe.scene/2`) or `--mode aes-agent` to assimilate the reference into a reusable `keepframe.dossier/1` + `StyleMemory` and synthesize/critique modular `ae.comp` (`keepframe.scene/3`) programs in a closed loop. Install [FFmpeg](docs/installation.md#python), the [`aesthetic-plusplus` `aes` binary](https://github.com/westernbear/aesthetic-plusplus) and [Chromium for site capture](docs/installation.md#python), or use the web studio at [http://127.0.0.1:8765/launch](http://127.0.0.1:8765/launch).

```bash
keepframe launch --ref ref.mp4 --url https://example.com --prompt "Product features & metrics..." --logo logo.svg --asset ui.png --out ./launch
keepframe launch --mode aes-agent --ref ref.mp4 --url https://example.com --prompt "Brand: Headline..." --out ./launch-aes --workspace ./data/workspace
```

### Native `aes` render backend (aesthetic-plusplus)

Keepframe renders every video and frame with the native Rust compositor **`aesthetic-plusplus`** (`aes`) — it is the only render backend; Chromium is no longer used to draw scenes or launch videos, and the Lottie render-plan backend has been removed. Keepframe finds the binary through `--aes-bin`, `KEEPFRAME_AES_BIN`, then `PATH`.

- **Render (`keepframe render`)**: `--backend aes` (the default) or `KEEPFRAME_RENDER_BACKEND`. Keepframe sends `scene.json` directly to `aes render` (`--html` is optional). Select the binary with `--aes-bin PATH` or `KEEPFRAME_AES_BIN=PATH`.
- **Verify (`keepframe verify`)**: layer geometry is probed through `aes inspect` by default (`--probe-backend none` or `KEEPFRAME_VERIFY_PROBE=none` turns it off).
- **Launch (`keepframe launch`)**: `--engine aes` (the only engine; `auto` also resolves to `aes`). `--mode template` (default) lowers launch templates and transitions to `keepframe.scene/2` with native SVG, post grain/vignette, adaptive motion blur, and `aes inspect` QC; `--mode aes-agent` assimilates the reference (`keepframe.dossier/1` + persistent `StyleMemory`), stages product assets and BGM/beats, and drives a closed-loop `ae.comp` (`keepframe.scene/3`) compile → `aes inspect` → keyframe critique → repair pipeline. Site capture in `ingest` and `brand` still uses Playwright to browse target URLs.
- **Session agent (`SessionAgent`)**: in addition to layer edits on analyzed scenes, the resident agent exposes `assimilate_reference`, `aes_language_guide`, `write_aes`, `compile_aes`, `critique_aes`, and `render_aes` to author, verify, and render modular `ae.comp` programs directly.
- **Render plans**: the only plan backend is `native` (executed by `aes`); stored Lottie plans read as retired/absent.

### Reference-to-Launch Demo Gallery

> Note: GitHub strips inline HTML `<video>` tags referencing repository `.mp4` paths, so clicking any animated preview below opens Keepframe's HTML5 `<video controls>` browser player directly instead of downloading a raw file.

| CloudPulse · 클라우드펄스 (Korean SaaS · with sound) | VectorForge (English SaaS · quiet Studio style) |
|---|---|
| [![CloudPulse Korean SaaS launch demo animated preview](docs/assets/demo-cloudpulse-ko.gif)](https://westernbear.github.io/Keepframe/demos/#cloudpulse) | [![VectorForge English SaaS launch demo animated preview](docs/assets/demo-vectorforge-en.gif)](https://westernbear.github.io/Keepframe/demos/#vectorforge) |
| **Reference:** `YouMotion` showcase (`18.0s`, 11 shots) · **Inputs:** Korean prompt + PNG logo + Korean UI PNG + demo MP4 clip · [▶ Watch with sound in browser player](https://westernbear.github.io/Keepframe/demos/#cloudpulse) ([MP4](docs/assets/demo-cloudpulse-ko.mp4)) | **Reference:** `keepframe-launch-studio.mp4` (`19.6s`, 5 shots) · **Inputs:** English prompt + SVG logo + dashboard UI PNG · [▶ Watch in browser player](https://westernbear.github.io/Keepframe/demos/#vectorforge) ([MP4](docs/assets/demo-vectorforge-en.mp4)) |
| **CloudPulse · 클라우드펄스 (Dark Minimal 16:9 · with sound)** | **VectorForge (Dark/Light UI 16:9 · with sound)** |
| [![CloudPulse Dark Minimal 16:9 animated preview](docs/assets/demo-cloudpulse-dark-ko.gif)](https://westernbear.github.io/Keepframe/demos/#cloudpulse-dark) | [![VectorForge Dark/Light UI 16:9 animated preview](docs/assets/demo-vectorforge-loom-en.gif)](https://westernbear.github.io/Keepframe/demos/#vectorforge-loom) |
| **Reference:** Obsidian-dark minimal SaaS reel (`26.8s`, 7 shots, single light punch-in) · **Audio:** Web-selected CC BY 4.0 (*Happy Alley*, 112 BPM) + SFX · **QC:** 0 issues, Polarity `0.95` · [▶ Watch with sound](https://westernbear.github.io/Keepframe/demos/#cloudpulse-dark) ([MP4](docs/assets/demo-cloudpulse-dark-ko.mp4)) | **Reference:** Dark-blue ↔ light glassmorphic product reel (`34.0s`, 21 shots) · **Audio:** Web-selected CC BY 4.0 (*Finding the Balance*, 75 BPM) + SFX · **QC:** 0 layout issues, Polarity `0.93` · [▶ Watch with sound](https://westernbear.github.io/Keepframe/demos/#vectorforge-loom) ([MP4](docs/assets/demo-vectorforge-loom-en.mp4)) |
| **CloudPulse · 클라우드펄스 (Square 1:1 Showreel · with sound)** | **VectorForge (Vertical 9:16 Reels · with sound)** |
| [![CloudPulse Square 1:1 animated preview](docs/assets/demo-cloudpulse-1x1-ko.gif)](https://westernbear.github.io/Keepframe/demos/#cloudpulse-1x1) | [![VectorForge Vertical 9:16 animated preview](docs/assets/demo-vectorforge-9x16-en.gif)](https://westernbear.github.io/Keepframe/demos/#vectorforge-9x16) |
| **Reference:** Rapid-cut 1:1 motion showreel (`16.0s`, 15 shots) · **Format:** `1080×1080` · **Audio:** Web-selected CC BY 4.0 (*Porch Swing Days*, 130 BPM) + SFX · [▶ Watch with sound](https://westernbear.github.io/Keepframe/demos/#cloudpulse-1x1) ([MP4](docs/assets/demo-cloudpulse-1x1-ko.mp4)) | **Reference:** Vertical 9:16 dark-to-accent brand drop (`11.0s`, 4 shots) · **Format:** `1080×1920` · **Audio:** Web-selected CC BY 4.0 (*Cipher*, 150 BPM) + SFX · Polarity `0.95`, Style `0.81` · [▶ Watch with sound](https://westernbear.github.io/Keepframe/demos/#vectorforge-9x16) ([MP4](docs/assets/demo-vectorforge-9x16-en.mp4)) |

More generated films: [▶ Watch the 35-second launch film](https://westernbear.github.io/Keepframe/demos/#launch) ([MP4](docs/assets/keepframe-launch.mp4)) · [▶ Watch the 5-scene studio edit](https://westernbear.github.io/Keepframe/demos/#studio) ([MP4](docs/assets/keepframe-launch-studio.mp4)) · [Verification report](docs/qa/launch/reference-style-verification.md) · [Story-beats A/B](docs/qa/2026-12-21-story-chains.md) · [CLI options](docs/cli.md#launch-video-generation)

## After Effects

Review detected layers, choose which motion to preserve, and preview changes to text, color, or timing. Export an MP4 or send an editable composition to After Effects 24.1+ on Windows. Keepframe supports flat 2D motion graphics and screen recordings. [After Effects setup](docs/after-effects.md) · [Supported inputs and limits](docs/architecture.md#limits)

## Contributing

[Contributing](CONTRIBUTING.md) · [Good first issues](https://github.com/westernbear/Keepframe/labels/good%20first%20issue) · [Support](SUPPORT.md) · [Security](SECURITY.md)

Keepframe code uses the [MIT License](LICENSE). Bundled third-party components retain their [license terms](THIRD_PARTY_NOTICES.md).
