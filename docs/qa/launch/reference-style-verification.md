# Reference-Driven SaaS Launch Video Verification

This report documents the end-to-end verification of Keepframe's reference-driven SaaS launch video generation pipeline (`keepframe.blueprint/1`, `keepframe.launch-verify/1`, Web API `/api/launch/*`, and Launch Studio `/launch`).

## Architecture Implemented

- **Shot-Level Reference Blueprint (`keepframe/launch/blueprint.py`)**: `extract_blueprint()` detects hard cuts, soft transitions, luminance dips, and whip-pan optical-flow spikes; measures per-shot transition type/direction, border-sampled background polarity (`dark`/`light`/`accent`), motion curves (`snappy`/`bouncy`/`cinematic`/`smooth`), camera share, and composition archetypes while keeping full backward compatibility with `style.measure()`.
- **Multilingual Brief & Asset Ingestion (`keepframe/launch/brief.py`, `keepframe/launch/assets.py`)**: `parse_brief()` and `merge_brief()` parse free-form Korean and English product briefs (KV prefixes, bulleted features, brand hex colors, decimal-safe stats, and synthesized clean descriptions). `ingest_user_assets()` ingests PNG/JPG/WEBP/SVG logos (`rasterize_svg`), scores uploaded UI/media images, and extracts deterministic frames/posters from user demo MP4 clips (`ui_clip`).
- **Blueprint-Driven Creative Director & Runtime (`keepframe/launch/director.py`, `keepframe/launch/runtime/*`)**: `director.direct()` preserves reference shot cadence, transitions/directions, polarity arc, WCAG-checked contrast across `dark`/`light`/`accent` shots, Korean (`Pretendard`, `Noto Serif KR`, `Noto Sans KR`) typography weighting, and prioritizes user-uploaded clips and images.
- **Unified Verification Gate & CLI (`keepframe/launch/verify.py`, `keepframe/cli.py`)**: `verify_launch()` validates craft health (`decodable`, `dead_air_ok`, audio LUFS), style fidelity (`style_distance`, polarity arc, cadence gap, `launch_style` pacing), originality vs. reference OCR (`ref_texts`), and brand/asset grounding. `keepframe eval-launch` runs a 2×2 discrimination gate.
- **Launch Web API & Studio UI (`keepframe/web/launch_api.py`, `keepframe/jobs/dispatch.py`, `frontend/src/pages/launch/`)**: Multipart/JSON project creation (`POST /api/launch/projects`), SSRF-validated service URLs, background `JobStore` stage tracking, HTTP `Range` video streaming (`206`/`416`), interactive shot copy editing & re-render (`POST /api/launch/projects/<id>/rerender`), and `/launch` Instrument UI (Korean default + EN toggle).

## Synthetic 2×2 Style Discrimination Gate

Executed via `.venv/Scripts/python.exe -m keepframe.cli eval-launch --out eval/launch-verify/gate` (exit code `0`):

| Output \ Reference | `ref_calm_dark` (`ref_a`) | `ref_energetic_bright` (`ref_b`) | Closest matches reference? | `verify_launch` Passed | Style Fidelity | Originality |
|---|---:|---:|---|---|---|---|
| `out_a` (NexusCloud on calm dark) | **0.2284** | 0.6371 | Yes (`0.2284 < 0.6371`) | True (`0.0%` dead air) | 0.8942 | 1.0000 |
| `out_b` (NexusCloud on energetic bright) | 0.9802 | **0.4452** | Yes (`0.4452 < 0.9802`) | True (`0.67%` dead air) | 0.7590 | 1.0000 |

Discrimination score: **2/2** (`passed: true`).

## Real-Reference End-to-End Verification (`Read -> Measure -> Render`)

Both repository reference videos were visually inspected via contact sheets before reading JSON measurements:

### 1. Korean SaaS (`클라우드펄스`) Styled from `data/workspace/pa5acb448/source.mp4`
- **Reference Visual Read**: Dark canvas YouMotion showcase (18.033s) opening with warm card entrance, neon search prompt bars, floating icon constellations, radial sphere callout, and white-on-black logo lockup (`11` extracted blueprint shots, `dark` polarity arc, `cinematic` easing, `fade` `0.8` / `cut` `0.2` transition mix).
- **Inputs**: Free-form Korean prompt (`#10b981`, `cloudpulse.kr`), PNG emerald pulse logo, Korean SaaS UI PNG (`cloudpulse_ui.png`), 3s animated product demo clip MP4 (`cloudpulse_demo.mp4`), `--sound --ocr-ref`.
- **Measured Output** (`eval/launch-verify/real_ko/out/launch.mp4`):
  - **1920×1080 @ 30fps**, `19.9s` verified (`597` frames), `dead_air_frac = 0.0`, muxed audio `-15.5 LUFS`, `-1.1 dBTP` true peak.
  - **Style fidelity score**: `0.8598` (`polarity_arc_match = 1.0`, `cadence_gap = 0.0392`, `camera_share_gap = 0.0116`, `style_distance.mean = 0.2681`).
  - **Brand & originality**: `passed = true`, `brand_name_present = true`, `logo_used = true`, `user_assets_used = 2 / 2`, `language = ko`, `language_match = true`, `originality_score = 1.0`, `ref_text_overlap = 0.0`.
  - **Visual Contact Sheet Check**: Crisp Hangul (`Pretendard` + `Noto Serif KR`), zero tofu glyphs, UI demo clip + Korean dashboard UI + macro prompt bar + network diagram + `3배 빠른 배포` stat callout + emerald logo lockup.

### 2. English SaaS (`VectorForge`) Styled from `docs/assets/keepframe-launch-studio.mp4`
- **Reference Visual Read**: Calm dark `#0b0b0c` Instrument Studio launch video (`19.6s`) opening with monochrome kinetic statement, precision two-tone UI detail showcase, 4-card pipeline grid, interactive workspace preview, and centered minimal mark (`5` blueprint shots, `dark` polarity arc, `cinematic` calm motion, `100%` `fade` transitions, `global_motion_share = 0.0276`).
- **Inputs**: English SaaS prompt (`#6366f1`, `vectorforge.dev`), SVG indigo diamond logo (`vectorforge_logo.svg`), VectorForge dashboard PNG (`vectorforge_ui.png`), `--no-sound --ocr-ref`.
- **Measured Output** (`eval/launch-verify/real_en/out/video_silent.mp4`):
  - **1920×1080 @ 30fps**, `19.9s` verified (`597` frames), `dead_air_frac = 0.0`, **`qc_critical = 0`** (`final_issues: []`).
  - **Style fidelity score**: `0.9139` (`polarity_arc_match = 1.0`, `cadence_gap = 0.0287`, `cut_rate_delta_per_minute = 0.0`, `camera_share_gap = 0.0524`, `style_distance.mean = 0.1594`).
  - **Brand & originality**: `passed = true`, `brand_name_present = true`, `logo_used = true`, `user_assets_used = 1 / 1`, `language = en`, `language_match = true`, `originality_score = 1.0`, `ref_text_overlap = 0.0`.
  - **Visual Contact Sheet Check**: Clean kinetic hook, 3D `ui_plane` perspective glide with caption comfortably inside safe bounds, `spotlight` callout on `1.8 ms` KPI card, depth-of-field feature cards preserving `"1.8ms"`, and crisp SVG diamond lockup.

## Defects Caught Visually and Fixed

1. **Preserving user-uploaded UI screenshots (`pipeline.py`)**: Initially `uirecreate` rebuilt user-uploaded dashboard PNGs via OCR, introducing glyph typos (`"皆 19ms"`, `"99.4% Hvbrid"`) and edge `unsafe` boxes. Skipping `uirecreate` when `user_uploaded=True` preserves sharp original UI captures.
2. **Preventing monotonous freeze-frames & `ui_plane` safe-zone clipping (`director.py`, `blueprint.py`, `page.html`)**: Excluded clip poster freeze-frames from static image rotation, rotated consecutive `ui_detail` shots across SaaS templates, required sufficient axis boxes before classifying shot #0 as UI, adjusted `.planecap` to `62px` / `bottom: 14%`, and updated `TRANS.fade` to crossfade cleanly without double-exposure.
3. **Decimal & KV text-parsing fixes (`brief.py`, `director.py`, `story.py`)**: Stopped splitting decimals like `1.8ms` / `99.9%` at `.`, stripped trailing dangling particles, avoided swallowing adjacent digits in Korean stat extraction (`3배 빠른 배포`), and synthesized clean `description` when prompts only contain `Key: Value` lines so literal `"Headline:"` prefixes never appear in kinetic shots.

## Automated Test & Verification Summary

| Check Suite | Command | Outcome | Notes |
|---|---|---|---|
| Frontend Typecheck / Test / Lint / Build | `npm run typecheck; npm test; npm run lint; npm run build` | **Pass** (21 files, 121 tests, 0 lint errors) | Includes `src/lib/launch.test.ts` (4 tests) and React DOM `src/pages/launch/index.test.tsx` (2 tests) |
| Non-Browser Python Suites | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q -m "not browser" ...` | **172 passed, 1 skipped** | Covers `test_launch_*`, `test_web_launch` (validation, SSRF, Range 206/416, E2E create/poll/rerender, 409 lock), `test_creation`, `test_studio_project`, `test_style_dna`, `test_brand_fetch`, `test_polish` |
| Chromium Launch Rendering (`file:///`) | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q tests/test_launch_core.py` | **7 passed** | Renders & probes launch HTML compositions in Playwright Chromium |
| 2×2 Style Discrimination Gate | `.venv/Scripts/python.exe -m keepframe.cli eval-launch --out eval/launch-verify/gate` | **Pass (`2/2`)** | Full details in [reference-style-metrics.json](reference-style-metrics.json) |
| Loopback Playwright (`@pytest.mark.browser` on `http://127.0.0.1`) | `pytest -m browser tests/test_maker_navigation.py tests/test_web_smoke.py tests/test_web_launch.py` | Environmental host block | Pre-existing and new `http://127.0.0.1` Playwright tests hit `net::ERR_CONNECTION_RESET` / stall on this Windows host because local AdGuard HTTP filtering injects into `headless_shell.exe` (reproduced with a minimal 10-line stdlib `ThreadingHTTPServer`); frontend `/launch` UI behavior is verified via Vitest jsdom (`121/121`) and backend endpoints via HTTP API E2E (`172 passed`). |
