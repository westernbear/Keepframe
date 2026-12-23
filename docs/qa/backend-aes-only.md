# Single render backend: aesthetic-plusplus (`aes`)

Date: 2026-12-23 · Branch: `master` (working tree) · Machine: Windows 11, RTX host, `.venv` Python 3.12.11
`aes` binary: `E:\ProjectStorage\Rust\aesthetic-plusplus\target\release\aes.exe` (repo HEAD `1be78b4`, scene v2)

## What changed

- **`keepframe/render/renderer.py`**: `render()` always draws with the `aes` binary (aesthetic-plusplus).
  `effective_backend()` resolves `None`/`auto`/`aes` to `aes` and raises `RenderError("render_backend_unsupported: …")`
  for `browser`; the Playwright scene-screenshot path is gone. `--backend` on `keepframe render` accepts `{aes, auto}`;
  `--spp N` passes path-trace samples for `kind: "3d"` elements.
- **`keepframe/verify/verifier.py`**: layer geometry is probed with `aes inspect` by default
  (`--probe-backend none` / `KEEPFRAME_VERIFY_PROBE=none` disables).
- **`keepframe/render/page.py` (new)**: `render_page()` — Playwright screenshots of the HTML *view* pages Keepframe
  emits (compose template, kf-script pages) through their `__ready`/`__seek`/`__bbox` contract. Not a scene render
  backend: it is used by `kfscript/check.py`, `kfscript/synth.py` and the browser-marked view-parity tests.
- **Launch (`keepframe/launch/`)**:
  - `render.py` / `qc.py` / `pipeline.py`: `aes` is the only engine; the Chromium workers, `probe()`, the live-page
    `qc.layout()` and the `compose.py` + `runtime/` GSAP page (12 files) are deleted; `_resolve_family` moved into
    `lower.py`.
  - `qc.preview` now renders the whole preview as one contiguous `aes` run (previously one process per sampled
    frame: ~326 s → ~8 s on the same board).
  - `lower_tier2.py`: new `ux_focus` lowerer (port of `shots_focus.js`: button / search / toggle / metric / toast,
    state change on click, outcome chip, caption, local pointer + ripple; `ponytail:` note for the global actor
    timeline). `TIER2_TEMPLATES` is now 15, `SUPPORTED_TEMPLATES` 26.
- **Lottie removed**: `keepframe/render/lottie.py` and its vendor bundle deleted; render-plan `RenderBackend` is
  `Literal["native"]` (executed by `aes`); stored Lottie plans read as retired/absent; web `/api/lottie/artifacts`
  route, job-spec `lottie_plan_id`, `session/tools.py` enum, frontend option/URL/test removed; SPA rebuilt
  (`keepframe/web/static/app/assets/index-DZNXCqSl.js`).
- **Frontend**: render-card backend select keeps `native` + `ae`; `modeForBackend`/`lottieArtifactUrl` removed.
- **Docs**: README, `docs/cli.md`, `docs/installation.md`, `docs/superpowers/specs/2026-12-09-launch-video-design.md`.

## Checks

- Frontend: `npm test` (vitest) 124/124 passed; `npm run build` OK.
- Python fast suite (`-m "not browser and not gpu and not ocr"`, `KEEPFRAME_AES_BIN` set), Windows 11 host:
  - full run before the test-stub fixes: 219 failed / 2963 passed / 14 skipped (22m47s).
  - the 40 previously failing files rerun after the fixes: 165 failed / 1223 passed — 54 fixed. Zero remaining
    failures reference the changed APIs (`scene_dir`, `edit.agent.compose`, launch engine, lottie); the remaining
    165 are the repo's pre-existing Windows/platform failures: AE host/e2e tests reading UTF-8 with the cp949
    default codec, POSIX permission assertions (`0o600`/`0o700` vs Windows `0o666`), `litellm` not installed
    (`test_chatgpt_client`, `test_session_llm`, `test_captions`), missing `DejaVu Sans` system font
    (`test_glyph_reveal`, `test_reveal_track`, `test_qa_metrics`, `test_fonts_raster`), ffmpeg without libvpx-vp9
    (`test_movers`, `test_plate_classify`), CRLF checkout (`test_ae_spec`), and text-metric dependent expectations
    (`test_edit_font`, `test_web_edit`).
  - tests updated for the new APIs: `edit.agent.render` stubs take `**kw` and `edit.agent.compose` stubs are gone
    (`tests/support.py`, `test_edit*`, `test_keep_conflict`, `test_temporal_floor`, `test_titles_guard`,
    `test_retime`, `test_font_upload`, `test_eval_prompts`, `test_background_plate`, `test_asset_prompt`,
    `test_solid_assets`, `test_ae_verify`, `test_jobs_dispatch`); `verify` tests pass `probe_backend="none"` where
    they assert unprobed failure; launch tests follow the aes-only engine; Lottie tests removed; browser-marked
    view tests capture compose/kf-script HTML through `keepframe.render.page.render_page`.
  - real-binary checks pass: `test_pipeline_run_aes_real_binary_end_to_end` (launch pipeline end to end with `aes`),
    `test_real_inspect_matches_element_bbox_and_verify_passes`, `test_real_render_aes_deterministic`.
- New test: `tests/test_launch_lower_tier2.py::test_ux_focus_lowers_all_controls_states_and_events`.

## Known gaps (reported, not hidden)

- 10 launch runtime templates from `f897b18` are still not ported to the lowerer and fall back to a title card with
  `shot_unlowered`: `ux_toggle_sentence`, `ux_workflow`, `ux_search_filter`, `ux_telemetry`, `ux_notify_sync`,
  `ux_exploded_3d`, `ux_tactile_3d`, `ux_carousel_3d`, `ui_interactive`, `ui_plane`. The story-beat director
  (`allot` + `story="beats"`) only picks `ux_focus` for action beats, so the default launch path is fully lowered;
  `story="reference"` or reference blueprints whose archetypes map to the other templates can still hit them.
- Pre-existing Windows-only test failures (unchanged by this work): `test_glyph_reveal::test_text_edit_resamples_glyphs`
  and two `test_reveal_track` tests need the `DejaVu Sans` system font (missing here); `test_perspective::
  test_composite_untilted_is_bitwise_unchanged` pins an OpenCV digest from another machine.
