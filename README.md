<p align="center">
  <img src="docs/assets/logo.png" width="128" height="128" alt="Keepframe">
</p>

# Keepframe

Keepframe turns flat **2D motion graphics and UI screen recordings** into editable scenes. It measures element motion and timing from a reference so motion designers and video makers can choose what to keep, preview an edit, then export an MP4 or send the scene to After Effects as an editable composition. Supported inputs are flat 2D clips and UI captures. Live-action footage and camera reconstruction are unsupported.

[Quickstart](#quickstart) · [Worked example](docs/example.md) · [Documentation](docs/README.md) · [After Effects](#after-effects) · [Releases](https://github.com/westernbear/Keepframe/releases)

<a href="docs/assets/keepframe-launch.mp4"><img src="docs/assets/keepframe-launch-teaser.gif" alt="Keepframe launch video — click to watch the full 35 s film" width="100%"></a>

Keepframe's own launch video (35 s, with sound), generated with `keepframe launch`: the reference's style is measured, the copy is written from the product page, and the UI is rebuilt natively inside the video. [Watch the full video](docs/assets/keepframe-launch.mp4). See [Launch videos](#launch-videos).

<a href="docs/assets/keepframe-launch-studio.mp4"><img src="docs/assets/keepframe-launch-studio-teaser.gif" alt="Keepframe 5-scene launch video — click to watch the full 19.6 s MP4" width="100%"></a>

Keepframe's 5-scene launch video (19.6 s, 1080p, editable `keepframe.scene/1` project), built from the same Instagram Reel reference (`DdZPXX6tQgH`) and rendered with `keepframe render-project`: vector UI panels, locked `content_only` motion verification (5/5 scenes pass, worst layer error 0.49 px), and zero deterministic polish findings. [Watch the full video](docs/assets/keepframe-launch-studio.mp4) · [Visual review & metrics](docs/qa/create/keepframe-launch-review.md).

![Keepframe review screen with detection boxes, appearance tracks, and the selected object's measurements](docs/qa/reference-analysis/desktop.png)

## Quickstart

On Linux, install Git, Python 3.12, and [FFmpeg](https://ffmpeg.org/) with `ffmpeg` and `ffprobe` on your `PATH`. From a terminal:

```bash
git clone https://github.com/westernbear/Keepframe.git
cd Keepframe
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install '.[ocr]'
playwright install chromium
keepframe serve --workspace ./data/workspace --no-admin
```

Open [the local demo](http://127.0.0.1:8765/demo). It opens a seeded synthetic reference in the review screen. The header language toggle switches the default Korean UI to English. Select a region or appearance track to inspect the measurements. The demo uses fixture text boxes, with no OCR confidence score, and review needs no model login.

To try your own clip, open [New project](http://127.0.0.1:8765/new). For an end-to-end example with sample input, a text edit, and an MP4, see the [worked example](docs/example.md).

## Other installation options

The base package requires Python 3.11+ and can be installed with `python -m pip install .` from the checkout. That skips OCR. Use Python 3.12 for the `[ocr]` extra and install Playwright Chromium for browser rendering. Optional GPU refinement uses `python -m pip install '.[gpu]'`.

NVIDIA OCR needs `[ocr]` plus a CUDA 12 `onnxruntime-gpu` wheel (`<1.27`; 1.27+ is CUDA 13). Uninstall **both** ORT packages or a leftover CPU wheel breaks `GraphOptimizationLevel`. Do not run `pip install '.[ocr]'` again afterwards (it pulls CPU `onnxruntime` back).

```bash
pip install -e '.[ocr]'
pip uninstall -y onnxruntime onnxruntime-gpu
pip install 'onnxruntime-gpu>=1.19,<1.27'
python -c "import torch; from onnxruntime import GraphOptimizationLevel, get_available_providers, get_device; print(get_device(), get_available_providers())"
python -c "import torch; from rapidocr_onnxruntime import RapidOCR; print('ocr ok')"
```

## Usage

The maker UI opens at `/library` and `/new`. When running `keepframe serve` without `--no-admin`, the admin routes are enabled. To sign in, configure `KEEPFRAME_ADMIN_EMAIL` and `KEEPFRAME_ADMIN_PASSWORD` or use `KEEPFRAME_ADMIN_USERS` with comma-separated `email:password` pairs.

CLI-generated project directories placed under the workspace appear in the library even without `meta.json`; the first metadata change creates that file. Analysis creates `overrides.json` without overwriting existing overrides, and frame-stage reruns reuse the recorded source range.

In review, choose a keep preset before approving the analysis:

| Preset | Keeps |
| --- | --- |
| `content_only` (default) | Motion type, direction, distance, duration and temporal relations |
| `motion_shape` | Motion type, direction and order |
| `all` | All motion and spatial predicates |
| `none` | No keep predicates |

After approval, ask the agent for an edit. Confirm its preview in the browser.

| Edit | Changes |
| --- | --- |
| `text` | Text copy |
| `color` | Element color |
| `background` | Scene background color |
| `font` | Font family or weight |
| `timing` | Speed or element delay |
| `texture` | Texture from a PNG/JPEG attachment |
| `model` | 3D model |

ChatGPT login uses a direct Responses client with `gpt-6.1-sol` by default. VLM labels and captions are suggestions; timing, position and size stay measured.

IR `tracks` include `reveal`, `rx`, and `ry`. `reveal` is the fraction visible
from left to right: 0 hides the element, 1 shows it fully (the default). It
clips the element without resizing its box. `rx` and `ry` rotate around the X
and Y axes in degrees, default 0. They render only on `kind="3d"` elements;
sprite and text elements ignore them.

For image→3D generation, run the Hugging Face adapter in a separate terminal
with `uv` and your HF login (or `HF_TOKEN`). Set the same non-empty
`KEEPFRAME_ASSET_API_KEY` privately in the adapter and Keepframe environments;
it authenticates the local asset API, separately from your HF credentials.

```bash
uv run --with gradio_client scripts/asset_adapter_hf.py
```

In the Keepframe terminal, set the adapter URL before starting the server or
running `analyze`:

```bash
export KEEPFRAME_ASSET_API_URL=http://127.0.0.1:8790
keepframe serve --workspace ./data/workspace
```

The adapter defaults to `trellis-community/TRELLIS`. Generation is automatic
whenever `KEEPFRAME_ASSET_API_URL` is set. Object crops are sent to the public
Hugging Face Space under your account and consume its ZeroGPU quota. Analysis
makes ≤2 generation requests, largest solids first. Other candidates show a
“3D candidate” badge and “Generate 3D” button in English (“3D 후보” / “3D 생성”
in Korean); the button previews the edit for browser confirmation.

The fidelity guard compares fragments, a still, and the generated model using
local L1 on every 5th visible frame and keeps the best reconstruction. A
generated GLB may therefore stay unused; no generated model won on the round-2
clips. Results are in the [round-2 evaluation](docs/qa/round2/README.md).

The five admin pages share the Korean/English toggle. Entity values and timestamps stay verbatim. The admin queue combines seeded examples with live jobs from the running server; its status and GPU counts reflect those rows.

```bash
keepframe analyze --video ref.mp4 --start 0 --end 90 --out ./out
keepframe analyze --video ui.mp4 --start 0 --end 90 --out ./ui-out --ui --no-captions
keepframe compose --scene ./out/scenes/s1/scene.json --out ./out/comp.html
keepframe render --scene ./out/scenes/s1/scene.json --html ./out/comp.html --out ./out/frames --mp4
keepframe verify --scene ./out/scenes/s1/scene.json --render-json ./out/frames/render.json
keepframe correct --root ./out --scene s1 --op text --args '{"element_id":"e3","text":"New title"}'
```

`keepframe verify --reference` compares motion by element id.

`--end` is inclusive. `correct` ops: `reassign`, `mask`, `bbox`, `text`.
`analyze --ui` enables UI parsing. `--no-captions` skips optional VLM captions.

`analyze --ocr-max-side N` caps the longest side of the OCR detection input in
pixels. It is an opt-in speed/accuracy trade-off, default off; smaller detection
images can lose text tracks. In round 2 the cap changed envato1 9→5 and ig2
15→8 text tracks and cost envato1 +0.0116 mean_l1. Leave it unset for full-size
OCR detection.

Real-clip evaluation caps each clip with `--max-frames`. Prompt evaluation previews typed edits on project copies; it does not execute them.

```bash
keepframe gate-m2-real --clips eval/clips --out eval/out/final --max-frames 150
python scripts/eval_prompts.py --project eval/out/final/ig2 --scene s1 --workspace ./data/workspace
```

Results: [core-flow evaluation](docs/qa/core-flow/README.md), [round-2 evaluation](docs/qa/round2/README.md).

## Launch videos

`keepframe launch` makes a SaaS launch video from a reference clip and a product page: it measures and reads the
reference's pace and look, ingests the page (copy, brand colours, logo, product-UI screenshots), lays out a storyboard
on the music's beat grid, renders it in Chromium on the GPU with motion blur, and adds synthesised SFX and music
mixed to −14 LUFS. All shipped sounds are generated in code.

```bash
keepframe launch --ref ref.mp4 --url https://example.com --prompt "AI issue triage" --out ./launch --duration 20
keepframe launch --ref ref.mp4 --url https://example.com --out ./launch-9x16 --size 1080x1920
```

`--music track.mp3` uses your own licensed track; the edit follows its beats and the logo lands on its drop.
`--workspace` uses that workspace's LLM settings to write the copy; without one, copy is cut from the page text.
A hand-written `ref.read.json` next to the reference overrides the vision model's read. Evaluation:
[launch QA](docs/qa/launch/README.md).

## Web UI

The web UI is a React single-page app in `frontend/` (Vite, React 19, TypeScript, Tailwind CSS 4). The server serves its
build from `keepframe/web/static/app/`, which is committed, so `keepframe serve` needs no Node toolchain. After changing
anything under `frontend/`, including the strings in `frontend/src/i18n/ko.json` and `en.json`, rebuild:

```bash
cd frontend
npm ci
npm run typecheck && npm test && npm run lint   # types, Vitest unit tests, oxlint
npm run build                                   # writes ../keepframe/web/static/app
```

Pages are in `frontend/src/pages/`, their logic in `frontend/src/lib/` (unit-tested with Vitest), the shared header,
navigation, workflow stepper, command menu (Ctrl/⌘+K) and dialogs in `frontend/src/components/app/`, and the Smooth UI
and Unlumen UI components in `frontend/src/components/smoothui/` and `frontend/src/components/unlumen-ui/`. Korean is the
default language. `npm run dev` serves the app at http://127.0.0.1:5173/static/app/ and proxies the API to a running
`keepframe serve`. The browser tests (`pytest -m browser`) run against the committed build.

## After Effects

Install the signed CEP extension once and pair once per server. **Send to AE**
(AE로 보내기) builds an editable composition from the selected scene version.
Keepframe owns the comp and warns before overwriting hand edits to its managed layers.
User layers and user effects on retained layers survive updates.

**Verify against AE** (AE와 비교) compares the existing AE comp with Keepframe's
render of the selected scene version. When AE has another version, Keepframe sends
this one first.
It compares 16 sampled frames, or all frames for a shorter scene.
It passes when mean normalized RGB L1 is ≤ 0.025 and every frame's L1 is ≤ 0.04
(`VERIFY_MEAN_MAX` and `VERIFY_FRAME_MAX`).
AE 26.5 live checks measured a worst mean of 0.0115 and worst frame of 0.0188.
The limits are twice those values, rounded up to a multiple of 0.005.
Text regions with a substituted requested font are excluded from that score
and reported separately. The result appears in the web **After Effects** card.
Open **Details** (자세히) for the thresholds, up to three worst-frame image comparisons,
and localized font-region differences. Latest-job warnings have their own closed
disclosure with a count; past jobs show only their outcome and time.

Precomposing or deleting a Keepframe layer in AE makes the next send create it
again in the main comp with no warning yet (a later slice adds the warning),
so precompose Keepframe layers only after the last send.

Target: AE 24.0+ on Windows. The current bundle's manifest requires AE 24.1+.
See the [build, install, and live-check guide](docs/qa/ae-extension/live-check.md).
Final render, package, and live agent control arrive in later slices.

When upgrading, remove the old `Scripts/ScriptUI Panels/keepframe_panel.jsx`
from the After Effects installation, install the new ZXP, then fully quit and
restart AE. The `KEEPFRAME_AE_RELAY_*` environment variables are no longer used.

Docker images build and sign the ZXP themselves (a Wine stage in `Dockerfile`), so
**AE 확장 다운로드** works out of the box. Each image build makes a new self-signed
certificate; to keep one publisher identity across upgrades, sign from a source checkout with
`scripts/build_zxp.sh` (it keeps its certificate in `~/.config/keepframe`) and mount
that `keepframe.zxp` over `keepframe/ae/static/keepframe.zxp` inside the container.

## CLI

| Command | Role |
| --- | --- |
| `serve` | Maker UI. `/admin` on by default; `--no-admin` turns it off |
| `analyze` | Video to IR |
| `compose` | Scene JSON to HTML + GSAP |
| `render` | Chromium frames, optional MP4 |
| `verify` | Schema, keep predicates, frame compare |
| `correct` | Review ops on a scene |
| `synth` | Synthetic scene |
| `gate-m1` / `gate-m2` | Synthetic gates |
| `gate-m2-real` | Real-clip evaluation; `--max-frames` defaults to 150 |
| `score` | Print a scene as a Motion Score (`keepframe.score/2`) |
| `launch` | Reference + prompt + product URL to a launch video with sound |
| `style-extract` | Scene to style DNA JSON |
| `style-diff` | Compare two style DNA files |
| `brand-fetch` | Site to `brand.json`; `--browser-fallback` when static finds nothing |
| `create` | Reference scene + brand to a new project; `--brand-accent`, `--no-fit`, `--clean`, `--review` |
| `render-project` | Compose, render, verify, and stitch every scene in `project.json` |
| `polish` | Deterministic quality checks; `--out` writes the autofixed scene |
| `eval-create` | Synthetic creation gate |

## Docker

```bash
cp .env.example .env
docker compose up -d --build
```

Compose builds the image from this checkout. It tags the result `westernbear/keepframe:0.1.0` by default (`KEEPFRAME_IMAGE` / `KEEPFRAME_TAG`). Port 8765. Volume `./data/workspace`. Analyze and render run in-process (`KEEPFRAME_JOB_RUNNER=thread`).

```bash
docker compose --profile admin up -d
```

GPU refine needs an NVIDIA GPU, the NVIDIA Container Toolkit, and the `gpu` image layer.
Intel iGPU is not used. The overlay sets `KEEPFRAME_DEVICE=cuda` so sprite refine will not silently fall back to CPU.

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
```

## Limits

- Flat 2D motion graphics and UI recordings, including 3D object candidates; live-action and camera reconstruction are unsupported
- Background plates assume a static camera
- Font candidates come only from installed fonts
- Agent edits are preview-only; confirm in the browser
- The default `content_only` preset keeps motion predicates; choose `content_only`, `motion_shape`, `all` or `none`. `none` disables keep checks
- Native repair retries: 4. Automatic asset generation: ≤2 requests per analysis
- OCR still takes ~45-70% of analysis on text-heavy clips; `--ocr-max-side` can sacrifice accuracy
- Zoomed/kinetic text fragments and title/second-text prompt ambiguity remain
- Single-crop image→3D guesses unseen geometry and texture; the fidelity guard can retain fragments or a still
- Refine-over-plate is unit-tested but unmeasured on real clips

### Reference analysis review

Review displays the original frame with per-object detection masks and OCR boxes. Select a region, object row, or appearance track to inspect it. The analysis layer starts at 25% opacity; use **Edit region** to draw a correction box, then apply it. Approving the analysis opens the existing AI recreation workflow. Reconstruction diagnostics and render APIs remain available internally.

`GET /api/analysis-overlay?project=<id>&scene=<id>&frame=<index>&v=<version>` returns the requested frame/version, original size, snapshot ID, object IDs, contour rings (including holes and separate components), and OCR observations. A successful response with `available: false` means that version has no recoverable analysis; `objects: []` with `available: true` means the frame has no detections. Only actual OCR scores are labelled as OCR confidence.

Analysis manifests and per-frame observations live under `scenes/<scene>/analysis/<content-hash>/`; immutable source arrays are deduplicated in `analysis/sources/`. Each scene version references its manifest through `analysis_file`. Ordinary edits inherit the reference; reanalysis and region corrections publish observations before adding a new version. Existing stage caches are migrated once to the latest version only. Historical versions without evidence show no analysis layer. These snapshots must be retained when archiving a project.

## Support and contributing

[Get support](SUPPORT.md) · [Contribute](CONTRIBUTING.md) · [Report security issues privately](SECURITY.md)

## License

Keepframe code is available under the [MIT License](LICENSE). Bundled third-party components have their own [license terms](THIRD_PARTY_NOTICES.md).
