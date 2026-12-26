# Architecture, Review & Limits

## Maker & Admin Routes

- The maker UI opens at `/library`, `/new`, `/review`, `/agent`, and `/demo`.
- When running `keepframe serve` without `--no-admin`, the `/admin` routes are enabled. Configure `KEEPFRAME_ADMIN_EMAIL` and `KEEPFRAME_ADMIN_PASSWORD`, or `KEEPFRAME_ADMIN_USERS` with comma-separated `email:password` pairs.
- The five admin pages share the English/Korean toggle (`Accept-Language` auto-detected on initial load). Entity values and timestamps stay verbatim. The admin queue combines seeded examples with live jobs from the running server; its status and GPU counts reflect those rows.
- CLI-generated project directories placed under the workspace appear in the library even without `meta.json`; the first metadata change creates that file. Analysis creates `overrides.json` without overwriting existing overrides, and frame-stage reruns reuse the recorded source range.

## Keep Presets & Agent Edits

In review, choose a keep preset before approving the analysis:

| Preset | Keeps |
| --- | --- |
| `content_only` (default) | Motion type, direction, distance, duration and temporal relations |
| `motion_shape` | Motion type, direction and order |
| `all` | All motion and spatial predicates |
| `none` | No keep predicates (`none` disables keep checks) |

After approval, request edits from the agent and confirm the preview in the browser:

| Edit | Changes |
| --- | --- |
| `text` | Text copy |
| `color` | Element color |
| `background` | Scene background color |
| `font` | Font family or weight |
| `timing` | Speed or element delay |
| `texture` | Texture from a PNG/JPEG/SVG attachment |
| `model` | 3D model (`.glb`) |

ChatGPT login uses a direct Responses client with `gpt-6.1-sol` by default. VLM labels and captions are suggestions; timing, position, and size stay measured.

## Scene IR Tracks (`reveal`, `rx`, `ry`)

IR `tracks` include `reveal`, `rx`, and `ry`:
- `reveal` is the fraction visible from left to right: `0` hides the element, `1` shows it fully (default). It clips the element without resizing its box.
- `rx` and `ry` rotate around the X and Y axes in degrees (default `0`). They render only on `kind="3d"` elements; sprite and text elements ignore them.

## Image→3D Adapter

For image→3D generation, run the Hugging Face adapter in a separate terminal with `uv` and your HF login (or `HF_TOKEN`). Set the same non-empty `KEEPFRAME_ASSET_API_KEY` privately in both the adapter and Keepframe environments to authenticate the local asset API separately from your HF credentials:

```bash
uv run --with gradio_client scripts/asset_adapter_hf.py
```

In the Keepframe terminal, set the adapter URL before starting the server or running `analyze`:

```bash
export KEEPFRAME_ASSET_API_URL=http://127.0.0.1:8790
keepframe serve --workspace ./data/workspace
```

The adapter defaults to `trellis-community/TRELLIS`. Generation runs automatically whenever `KEEPFRAME_ASSET_API_URL` is set; object crops are sent to the public Hugging Face Space under your account and consume its ZeroGPU quota. Analysis makes ≤2 generation requests (largest solids first). Remaining candidates show a "3D candidate" badge / "Generate 3D" button ("3D 후보" / "3D 생성" in Korean), which previews the edit for browser confirmation.

The fidelity guard compares fragments, a still, and the generated model using local L1 on every 5th visible frame and keeps the best reconstruction. A generated GLB may therefore stay unused; no generated model won on the [round-2 evaluation](qa/round2/README.md) clips.

## Reference Analysis Review & Snapshots

Review displays the original frame with per-object detection masks and OCR boxes. Select a region, object row, or appearance track to inspect measurements. The analysis layer starts at 25% opacity; use **Edit region** to draw a correction box and apply it. Approving the analysis opens the agent workflow. Reconstruction diagnostics and render APIs remain available internally.

`GET /api/analysis-overlay?project=<id>&scene=<id>&frame=<index>&v=<version>` returns the requested frame/version, original size, snapshot ID, object IDs, contour rings (including holes and separate components), and OCR observations. A successful response with `available: false` means that version has no recoverable analysis; `objects: []` with `available: true` means the frame has no detections. Only actual OCR scores are labelled as OCR confidence.

Analysis manifests and per-frame observations live under `scenes/<scene>/analysis/<content-hash>/`; immutable source arrays are deduplicated in `analysis/sources/`. Each scene version references its manifest through `analysis_file`. Ordinary edits inherit the reference; reanalysis and region corrections publish observations before adding a new version. Existing stage caches are migrated once to the latest version only. Historical versions without evidence show no analysis layer. Keep these snapshots when archiving a project.

## Reference Assimilation, StyleMemory & Native `aes` Agent

To generalize across arbitrary motion-graphics references without hardcoding templates or per-reference heuristics, Keepframe separates **perceptual measurement**, **persistent visual-grammar memory**, and **closed-loop `ae.comp` (`keepframe.scene/3`) authoring**:

- **Perceptual blueprint extraction (`keepframe/launch/blueprint.py`)**: separates high-contrast foreground ink (`fg`) from chroma-weighted accent color (`accent`), classifies `accent`/`dark`/`light` polarity using border median absolute deviation (`border_mad`), distinguishes `flash` luminance spikes and 8×8 arrival-time `wipe` transitions from global `fade`, guards soft cuts with structural edge novelty, and records per-shot `active_boxes`, `bg_texture` (`solid`/`gradient`/`pattern`/`media`), `glow_index`, and normalized `velocity_curve`.
- **Reference Dossier & `StyleMemory` (`keepframe/launch/assimilate.py`)**: `assimilate_reference` pairs the measured blueprint with a per-shot `IN/MID/OUT` contact sheet (`study_sheet.jpg`) and domain-neutral visual grammar (`keepframe.dossier/1`). Results are cached by content hash under `<workspace>/style_memory/<ref_hash>.json`, automatically reused on repeat runs, recalled by structural similarity (`theme_mode`, `dominant_bg_texture`), and updated with generalized critique outcomes (`record_outcome`).
- **Closed-loop `ae.comp` agent (`keepframe/launch/aes_agent.py`)**: `keepframe launch --mode aes-agent` supplies `aes_language_card()`, the assimilated dossier, recalled `StyleMemory` priors, and scene-local staged assets/BGM (`assets/`) to synthesize modular `.py` programs (`theme.py`, `main.py`). Each take runs `aes compile` → `aes inspect` (clipping / small-text detection) → fast midpoint keyframe renders (`samples=1`) → objective perceptual critique (layout, dead air, polarity, CIELAB ΔE, fill balance, cadence, audio presence) + side-by-side `compare_sheet.jpg` VLM review, repairing issues and keeping the highest-scoring take before final MP4 render.
- **Resident `SessionAgent` tools (`keepframe/session/tools.py`, `agent.py`)**: exposes `assimilate_reference`, `aes_language_guide`, `write_aes` (sandboxed to `<project>/aes/`), `compile_aes`, `critique_aes`, and `render_aes` so the session agent can assimilate references and author/verify/render `ae.comp` compositions directly.

## Limits

- Flat 2D motion graphics and UI recordings, including 3D object candidates; live-action and camera reconstruction are unsupported
- Background plates assume a static camera
- Font candidates come only from installed fonts
- Agent edits are preview-only; confirm in the browser
- The default `content_only` preset keeps motion predicates; choose `content_only`, `motion_shape`, `all` or `none` (`none` disables keep checks)
- Native repair retries: 4. Automatic asset generation: ≤2 requests per analysis
- OCR still takes ~45–70% of analysis on text-heavy clips; `--ocr-max-side` can sacrifice accuracy
- Zoomed/kinetic text fragments and title/second-text prompt ambiguity remain
- Single-crop image→3D guesses unseen geometry and texture; the fidelity guard can retain fragments or a still
- Refine-over-plate is unit-tested but unmeasured on real clips
