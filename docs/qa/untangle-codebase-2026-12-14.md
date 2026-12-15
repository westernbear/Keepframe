# Untangle-codebase decision log (2026-12-14)

Skill: untangle-codebase. User chose both additions: **Comments** (remove comments
that only restate the code) and **Tests** (remove tests that wouldn't catch a real
bug, and fix the ones that fail without one; done last).

Baseline before any change (this machine, `.venv` py3.12,
`pytest -q -m 'not browser and not gpu and not ocr' -n auto`):
3185 passed, 11 failed, 3 skipped (24m). Failures: version literals
(`test_scaffold::test_package_imports` expects `0.1.0`, UA test likewise),
docs-grep (`test_final_fixes::test_core_flow_docs_state_verified_semantics`
expects keep-table in slimmed README; it now lives in `docs/architecture.md`),
perf/budget under parallel load (font_match ×2, matting, plane, textstyle,
solids ×1), `test_perspective::test_composite_untilted_is_bitwise_unchanged`,
`test_solids::test_analysis_keeps_one_texture_turning_in_the_plane_out`
(last two also fail on master per PR #2 record).

Repo rules that bound the refactor: schema stays `keepframe.scene/1`, legacy
scenes render bit-identically, fail-soft stays (messages with codes), no new
dependencies, generated bundle (`keepframe/web/static/app/`) only via rebuild,
vendored JS untouched.

## Fixes (redesign) and the problems each one solves

- Single-source duplicated values in their owning layer.
  - `COLOUR_DE` defined 3× (`analyze/titles.py:24`, `analyze/shots.py:78 GROUND_DE`, `fonts/match.py:1860 TWIN_DE`) → define once in `ir/colour.py`, import in all three.
  - Inverted ease-name dict 4× (`style/extract.py:13`, `polish/check.py:28`, `ir/score.py:13`, `session/brief.py:9`, variant `kfscript/emit.py:24`) → `EASE_NAMES` next to `PRESET_EASES` in `ir/tracks.py`.
  - `_rgb`/`_hex` reimplemented ~15× with divergent bodies (`_a01` ×2 textstyle/match is the same pattern) → use `ir.colour` helpers where semantics match exactly; keep genuinely different ones (AE `_rgba` float list, lottie `_hex` float list, pydantic validators).
  - Font cap 20 MiB ×2 (`fonts/css.py:50 MAX_SOURCE_BYTES`, `fonts/upload.py:32 MAX_FONT_BYTES`) + frontend copy (`lib/agent-view.ts:5`) → one Python definition; frontend uses server-returned `max_bytes` where available.
  - `ASSET_GEN_CAP=2` in `assets/__init__.py:3` (enforced) vs `admin/policy.py:2` (displayed), `policy_note()` hardcodes "2회", `session/agent.py` SYSTEM hardcodes both caps → canonical constants (`assets` for asset cap, `jobs/spec` for retry cap), policy/agent format from them.
  - Correction ops `{reassign,mask,bbox,text}` ×4 (`web/server.py:75`, `cli.py:57`, `session/tools.py:120,368`) → `CORRECTION_OPS` in `review/corrections.py`, all consumers read it.
  - LLM env read twice (`session/provider.py:162 from_env` vs `session/llm.py:70`), default model copied → client falls back to `ProviderConfig.from_env()`.
  - `KEEPFRAME_ASSET_API_URL` raw-env gates ×3 (`analyze/pipeline.py:795`, `analyze/solid_assets.py:201,228`) vs `assets/client.py:167` → `configured_assets_url()` helper in assets client.
  - `KEEPFRAME_WORKSPACE` fallback duplicated in one function (`launch/pipeline.py:95,130`) → one local helper.
  - Frontend: `SECONDS_PER_MINUTE` exported twice (`lib/ingest.ts:4`, `lib/analyze.ts:5`); poll constants renamed not shared are accepted (different semantics, both 800 ms by coincidence — logged, not touched).

- Move shared helpers below both users, breaking import cycles (SCCs) without changing behaviour.
  - `analyze/textstyle.py ↔ fonts/match.py`: shared pure measures (`_a01`, `stroke_width`, `cap_height`, `_components`, `_line_groups`) → new `analyze/textmeasure.py`; match's `_cache_parts` hashes the moved functions' source. The two `_a01` bodies differ only by match's 3-channel strip; unify on the stripping version (no-op for 2-D inputs).
  - `analyze/plate.py ↔ movers.py`: movers borrows plate utilities (top-level import), plate defers movers imports; `MASK_DE` lives in movers, used by plate → utilities + constants to new `analyze/plateutil.py`; plate re-exports names others import from it.
  - `analyze/pipeline.py ↔ solid_assets.py ↔ titles.py`: solid_assets imports `pipeline._elements_from_props` ×3 deferred → move `_elements_from_props` (+ `_pin_font`, `_font_registry`, `_write_replacing`) to new `analyze/elements.py`; solid_assets no longer imports pipeline.
  - `review/overlay.py` snapshot half imported by `ir/store.py:29`, `analyze/pipeline.py:9`, `web/demo.py:62` (ir→review inversion) → snapshot/publish/freeze helpers move to `ir/store.py` (persistence layer); `frame_overlay`/`read_manifest` stay in review.
  - `edit/apply.py ↔ intent.py`: intent defers `apply._group_items/text_width`, apply imports `intent.attachment_index` → move `Target`, `attachment_index` and `_group_items` (renamed `group_items`) to new `edit/targets.py`; `text_width` stays in apply (it needs the raster helpers) and intent imports it at top level — the cycle is gone either way.
  - `creation/plan.py ↔ narrative.py`: narrative imports 7 plan privates → move them to new `creation/planparts.py`; plan re-exports.
  - `fonts/registry.py:115` imports `edit/textraster._font_match/resolve_families` (fontconfig lookup in edit layer) → move to new `fonts/system.py`; registry and textraster import downward.
  - `session/llm.py ↔ chatgpt_client.py`: move `AssistantReply` to `session/reply.py`; llm re-exports.
  - `render/plan.py ↔ lottie.py`: plan deferred-imported `lottie.preflight_lottie`, lottie top-imports plan loaders → move `preflight_lottie` itself into `render/plan.py` (its only deps are `PlanConflict` + the scene schema); lottie imports it back, plan's deferred call becomes a direct one. No planload module needed.
  - `launch/style.py:115` imports eval-script `prometrics._global_motion` → move `_global_motion` into `launch/style.py`; prometrics imports it from style.
  - `admin/http.py:17` imports `render_spa_html` from 2028-line `web/server.py`; server defers `AdminRoutes` → spa helpers (`detect_lang`, `render_spa_html`, `PAGES`) to `web/spa.py`; server re-exports.
  - Handler private API (`handler._json/_send/_read_body/_host_allowed`, 53 calls in admin/ae route modules) → public names on the handler (`json`, `send`, `read_body`, `host_allowed`) with private aliases kept for internal/test compatibility during the move.

- Pipeline structure: one stage sequence, no out-param.
  - `analyze_scene_frames` (`pipeline.py:866`), `rerun` (`:1082`) hand-duplicate the stage order and the props→scene→messages tail; `web/demo.py:60` calls stage functions directly with a fake background/OCR (accepted fixture special case, documented there).
  - `_deferred_finish` out-param (sole caller `analyze:1051`) silently reroutes finishing → split into `_analyze_stages(...) -> PendingScene` and public `analyze_scene_frames` = stages + finish. `analyze()` uses the pending form directly.
  - Shared tail (`_elements_from_props` → messages → `_apply_ui`) → one `_scene_from_props` helper used by both paths. Analyze/rerun stage runs unified behind one `_run_stages(boundary, load)` runner.
  - `AnalyzeOptions.refine_iters/min_area` never set by any caller (defaults read at `pipeline.py:220,428,650`) → inline defaults, drop fields, tolerant `options.json` load (filter unknown keys so old projects still rerun).
  - Props keys encode kind by prefix (`m{id}`, `t{id}`, `s{id}`, `o{id}`, `solid{i}`, `title_*`) minted in pipeline, re-derived by `startswith` in `review/corrections.py:38,41,50,105`, `review/overlay.py:109`, `solid_assets._solids:51` → encoding documented once in new `analyze/propkeys.py` with `key_kind`/`is_title_key`/`element_keys` used by consumers. Persisted key format unchanged.
  - `progress.STAGES` string contract (~30 `report_stage` sites) → validate stage names in `report_stage` so a rename fails loudly in tests instead of silently breaking rerun boundaries/ETAs.

- Replace module-global side channels with instances.
  - `session/chatgpt_oauth.py:341 FLOW` singleton set by `cli.py:536-539`, read by `admin/http.py:203` → `ChatGPTOAuth(workspace, bind_host)` instance created in `make_server(..., oauth_flow=...)`, passed to `AdminRoutes`, attached to the server; cli calls `ensure_listener()` on it. Global deleted.
  - `launch/audio.py:106 last_mix_messages` global written ×2, read nowhere in repo → deleted (return value/`messages` out-param already carry it).
  - `web/server.py` `ae_routes` monkey-set on server instance with `hasattr` guard for the failure path → construct `AERoutes` first, `Server.__init__` takes it; `server.ae_routes` stays as a normal attribute (tests use it).

- Declare untyped shared structures once.
  - `jobs/spec.py JobSpec.args` untyped; producers `web/server.py:1668,1877`, `render/native.py:566`, `render/lottie.py:334`; consumer `jobs/dispatch.py` filters keys by hand → `ARG_KEYS` per kind in spec.py, `run_job` rejects unknown keys loudly.
  - `meta.json` untyped dict written by `web/workspace.py` (×3 row builders), `web/demo.py:83`, `jobs/dispatch.py` partial updates → documented key schema + `base_meta()` builder in workspace.py used by all row builders (dict shapes unchanged).
  - `jobs/runner.py:84 load_runner` dynamic `module:Class` + env never varies (only `ThreadRunner` exists; compose sets it to `thread`) → always `ThreadRunner`; env/compose entries removed.

- Launch audio: delete the legacy synth path (surplus special case).
  - `synth()`/`music()` generators (~900 lines) only serve `mix()` without `sounds` ("kept for tests/demo only", `audio.py:1214`), `_music_bed` test seam (`launch/pipeline.py:14`), and the `python -m keepframe.launch.audio` demo. Prod always passes licensed `sounds=` (`pipeline.py:182`); sounds-mode already skips+reports missing kinds.
  - → `mix()` requires `sounds` (missing kind = skipped + reported, as sounds-mode already does); delete synth/music/demo entrypoints and `_music_bed`; tests that synthesized tones are rewritten to licensed-sound WAV fixtures or deleted with the path. `run()` params `product/board/use_read/qc_pass` stay: tests/programmatic callers vary them (accepted seam, not surplus).

- CLI: separate declaration from dispatch.
  - `cli.py main()` 525 lines: parser block + dispatch chain; `render-project` branch (~80 lines incl. ffmpeg stitch) inline.
  - → `_build_parser()` extraction; `_render_project(args)` module-level handler; serve branch uses the oauth_flow instance. Dispatch chain itself stays (each branch is thin; a dict-of-handlers rewrite was judged churn > benefit, logged).
  - `creation/studio.py` (867 lines, `build_launch_project` zero production callers, only `tests/test_studio_project.py`) is a documented QA generator for the README studio film → move to `scripts/build_studio_launch.py` (where one-off generators live), out of the shipped package.

- Frontend surplus and drift (verified by import graph).
  - 16 smoothui components + 2 unlumen-ui with zero importers (3,055 lines) → delete. `@fontsource-variable/geist` unused dep → remove. `frontend/components.json` aliases point at nonexistent dirs → remove dead alias entries.
  - ~29 dead i18n keys ×2 locales → delete (parity test kept).
  - Dead exports: `lib/api.ts fetchBboxes` (route stays server-side), `i18n` `keepframe:lang` CustomEvent dispatch with no listener, same-file window event in `command-menu.tsx` → direct callback.
  - `KEEP_PRESETS` diverged: server has `"all"`, frontend (`lib/corrections.ts:4,83`) cannot offer it → presets served with review state (`review_state_payload` gains `keep_presets`), frontend prefers payload, mirror updated to include `all` as fallback (static demo).
  - `lib/edit-status.ts` (5 lines, one importer) → inline into `corrections.ts`. `lib/files.ts` dynamic `reader[method]()` → two explicit functions.
  - Static-demo literal `view.projectId === 'demo'` (`pages/review/index.tsx:53`) → `STATIC_DEMO_PROJECT`. The 34 `IS_STATIC_DEMO` branches are the mode's adapter (router + api swaps); remaining UI hides are legitimate mode behaviour (accepted, logged).
  - Storage keys: agent disclosure keys inline with mixed prefixes (`kf.agent.*` vs `keepframe.*`) → named constants, `keepframe.agent.*`. Extension panel bare `localStorage` keys (`serverUrl/deviceId/token`) → namespaced with read-migration from old keys.
  - App `Button` `shape` prop with zero callers → removed; smoothui registry primitives left as-is (accepted).

- Launch runtime (`keepframe/launch/runtime/`).
  - `clamp`/`showAtZero` copied in all 5 shot files, `COLORS`/`col` in 2 files with one divergence (kinetic allows `linear-gradient(`) → shared helpers on the `KF` bag in `runtime.js`; shot files destructure them.
  - Dead `KF` exports (`browser`, `ICONS`, `T`, `TRANS` — zero shot-file references) → unexported (internal uses stay).
  - Dead templates `orbit` (`shots_hero.js:286`) and `grid_reveal` (`shots_more.js:253`) never planned by `story.py` (only an orphan `"orbit": 3` weight) → delete registrations + weight.
  - Unknown template silently becomes title card (`runtime.js:482 (SHOTS[s.template] || SHOTS.title)`) → report `unknown_template` via `window.__messages`, then fall back (boards from older planners must not hard-fail renders).

- Extension structured status (highest-risk hidden link).
  - `extension/js/core.js` emits English sentences (`'Syncing …'`, `'Rendered N frames — …'`, …); `panel.js translate()` regex-matches them back to Korean. Any wording edit silently breaks Korean.
  - → core `status()` emits `{key, vars}` (English text kept only as the Error message for server payloads/logs); panel renders from its en/ko table (single source). String statuses (dynamic diagnostics) still pass through exact-match translation. Failure errors carry `statusPayload` via the existing `failure(message, properties)` seam. Panel table gains `buildMismatch` ×2 locales.

- Dead code (verified zero references repo-wide).
  - `_device_required` (`analyze/device.py:11`), `_frame_chunk` (`analyze/refine.py:110`), `_text_elements` (`creation/plan.py:48`), `tint_stats` (`edit/tint.py:64`), `_jpeg` (`web/server.py:418`).
  - `admin/service.py AdminService` Protocol (1 ref, concrete class annotated instead), `web/jobs.py` re-export shim (prod 0), `analyze/fonts.py` wrapper (prod 0 — verify test use before deleting), `admin/policy.remaining_retries` (prod 0), `session/oauth.clear_token_cache` (prod 0), `creation/colour.apply_brand_accent` (prod 0 — verify), `session/__init__ TOOLS` re-export (internal only).
  - Unused `__init__` re-exports: `admin`, `brand`, `polish`, `style`, `edit` packages (0 package-path imports), `creation` lazy re-exports except `create_scene` (used by test). Live ones (`jobs`, `assets`, `session`, `kfscript`, `fonts`) stay.
  - `scripts/m1_gate.py`/`m2_gate.py` wrappers duplicating `keepframe gate-m1/gate-m2`; `scripts/profile_sprite_refine.py` (0 refs anywhere).
  - NOT deleted: `launch/judge.py`/`evaluate.py` (`python -m` entrypoints to verify), `scripts/train_assoc.py` etc. (documented dev tooling).

- Swallowed exceptions: per-site audit, no blanket change. Fail-soft with message codes is spec (CLAUDE §7) and stays. Only sites that swallow *user-visible* failure silently (pipeline log-only stage failures `pipeline.py:197,211,227`) gain report messages where the report channel exists. Frontend poll catches that hide a dead server forever gain a visible stale/error state only if a cheap existing surface exists; otherwise logged as accepted.

## Comments (chosen addition)

Remove: section banners restating the next function (~70 headers in keepframe py,
launch runtime JS, frontend lib), name-restating docstrings/JSDoc (verified
examples; keep clauses stating real rules, e.g. precedence in `agent-chat.ts`),
short inline restatements of the adjacent expression (verified examples).
Keep: all `ponytail:`/`shortcut:` notes, external-fact comments (proxy/DNS/
litellm/WCAG/Hangul byte facts), fail-soft rationale, vendored/registry comments.

## Tests (chosen addition, done last)

- Extract `tests/support.py` for helpers already shared via cross-test imports
  (`start`/`get` from `test_web_server`, AE scene builders from `test_ae_spec`,
  `_mp4`, `_triangle_glb`, `_gradient_clip`, matting helpers, `StubLLM`);
  kill the 97 cross-test import lines. Per-file local helpers stay (they change
  with their file only).
- Delete frozen-copy equivalence harnesses (`test_report_speed` old-algorithm
  copies, `test_solids` legacy autouse fixture, `test_region_merge` snapshot):
  they pin the implementation, not behaviour; direct behaviour assertions in
  those files stay.
- Source-grep tests: `test_web_static` keeps i18n parity; shell/asset asserts
  rewritten against the served page or deleted; CSS-hex/docs-prose/copy asserts
  deleted. Constant-literal asserts (`RETRY_CAP == 4`, `MAX_ELEMENTS == 40`, …)
  deleted line-wise, behavioural parts kept. Version literals fixed to derive
  from `keepframe.__version__` (the 2 baseline failures above).
  `test_admin_policy` AST tautology deleted. `test_zxp_stamp` SPEC_LEVEL assert
  rewritten to compare parsed values (spec.py vs core.js), not the literal `4`.
- Private-only tests: promote genuinely cross-module helpers to public names in
  prod (mechanical accompaniment), convert what has a public path, delete
  exercise-only no-assert tests (`test_text.py:124`).
- `test_cli` mock-wiring tests replaced by existing real-server/subprocess
  coverage; delete the two `assert_called` tests.
- Perf tests: mark `perf`; skip under pytest-xdist workers (load, not code,
  was failing them locally; CI runs its subset serially). `time.sleep(1.6)` in
  `test_fonts_raster` → condition poll with deadline.
- Kept untouched as the safety net while refactoring: pipeline e2e, score
  round-trips, ae_fake Node suite, frontend pure-logic suites, browser tests.

## Explicitly accepted residuals (not worth the risk/churn)

- `compose/template.html` JS re-implements Python gradient/z/glyph math (deliberate
  numpy↔Chromium parity; dedup needs a parity harness).
- Launch `window.__seek/__ready/__qc` contract and `page.html` script order
  (Playwright-driven; renaming is cross-language breaking).
- Extension version/spec/build stamp points (single-sourced at packaging time by
  `scripts/zxp/stamp.py` by design).
- Review page `{view, core}` god-object props (page-private controller; narrowing
  = large churn, one page).
- `Slider`/`Tabs` dual import APIs (registry components used both ways).
- Frontend↔Python API route lists remain hand-duplicated (no contract generator
  exists; a runtime route-agreement test was judged out of scope vs. risk).
- `creation/*` importing `edit`/`polish` privates that are promoted to public
  names rather than relocated to `ir/` (relocation risk > benefit now that they
  are named API).
- `JobStore.submit(fn=...)` test-only alternative path stays (15 test sites).
- 266 `except Exception` fail-soft sites stay; only silent user-visible ones change.

## Outcome

Done on branch `t3/untangle-codebase` (task commits `untangle: …`).

**Tests** (fast suite, `-m 'not browser and not gpu and not ocr' -n auto`, this machine):
baseline 3185 passed / 11 failed / 3 skipped → final **3058 passed / 2 failed / 11 skipped**.
The 2 remaining failures are the pre-existing master failures in this environment
(`test_perspective::test_composite_untilted_is_bitwise_unchanged`,
`test_solids::test_analysis_keeps_one_texture_turning_in_the_plane_out`, both also
failing before the refactor). Of the other 9 baseline failures: 3 were stale-literal
tests (now deriving expectations from the package version / current docs), 6 were
perf budgets failing under xdist load (now `perf`-marked and skipped under xdist;
they pass serially). ~120 test instances were deleted as frozen-copy/source-grep/
constant-mirror tests; CI subset files, browser files, extension Node suites
(136 tests) and Vitest (118) all pass; the SPA bundle was rebuilt and `python -m build`
+ `twine check` pass.

**Special cases removed**: the synth audio path (~1,100 lines incl. demo entrypoints
and the `last_mix_messages` global), `_deferred_finish` out-param, the `FLOW` singleton,
the `JOBS` module global, 15 dead smoothui components + 2 unlumen (~3,000 lines),
28 dead i18n keys, 148 banner lines, the extension's sentence-matching status contract
(now structured `{key, vars}`), and cross-test imports (97 lines → `tests/support.py`;
one parametrized-fixture import remains by design).

**Deferred / accepted after re-audit**: extension `progress.stage` is still a sentence
contract between core/panel/server (needs a coordinated protocol change); the re-audit's
medium-risk items were otherwise landed (JOBS store, sounds message propagation,
busy-plate failure messages). The `simulate`-style instrumented tests that patch
privates to observe call counts (weight-search evaluation) were kept deliberately.
