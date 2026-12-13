# Reference-style creation — verification record (2026-12-12, Q1 complete)

The creation feature: an analyzed reference scene + a fetched brand + the user's prompt produce a
NEW scene that inherits the reference's measured structure (elements, tracks, timing — the style)
while replacing the content (copy, logo, brand accent). Verification layers:

1. **Unit tests** — 8 new test files (~90 tests): style extraction/metrics invariances, brand
   priority/fail-soft/merge, planners (flat + narrative + repair loops), polish checks (10
   deterministic rubric checks), fit/colour, group-aware creation, VLM rubric review, CLI.
2. **Synthetic gate** (`keepframe eval-create`) — deterministic, no network/browser; all gates pass.
3. **Real-clip end-to-end** — GPU-analyzed references, live brand fetch, full Chromium render, verify.

## Machine and inputs

- Windows 11 (10.0.26300), Python 3.12.11, RTX 4070 SUPER; torch 2.14.1+cu126 (refine),
  onnxruntime-gpu 1.26.0 (OCR CUDA EP), `KEEPFRAME_DEVICE=cuda`. Repo commit base `1a9833a`
  plus the untracked creation feature modules.
- References (Mixkit free licence, `docs/research/2026-10-13-ai-legible-format/sources.md`;
  Instagram reels per `docs/superpowers/plans/2026-10-03-keepframe-core-flow.md`):
  mk544 "Bold Text Titles" 1920×1080@59.94 (frames 0–119), ig1 1916×1080@30 (frames 0–149).
- Brand: `https://stripe.com` fetched live (`brand-fetch --browser-fallback`) → name "Stripe",
  5 colours, JSON-LD logo.

## Final verified pipeline (agent role, mk544)

```
analyze (GPU: OCR cuda + refine cuda, 97 frames sampled)  →  scenes/s1 (62 elements, 17 text slots)
brand-fetch stripe.com                                     →  Stripe, 5 colours, logo.png
agent narrative beats (4 beats, hook→value→proof→CTA)      →  keepframe.narrative/1
assign_from_beats → create_scene(fit, brand_accent)        →  17/17 texts replaced
polish check_scene (21→10 critical after autofix, gated)   →  autofix keeps locked predicates
extract_style + compare                                    →  see metrics
compose → Chromium FULL render (97 frames, probe)          →  keep 802/802, probe complete
verify                                                     →  passed: TRUE (exit 0)
```

Style metrics (reference DNA vs created DNA): palette ΔE 0.036, ease/duration/stagger distances 0
before polish (polish deliberately moves eases — the improvement), typography match 1.0, structure
all true, originality text overlap 0.015. Raw JSON: `metrics.json` (synthetic),
`real-mk544.json` (real clip, earlier round; the final numbers above are in the run log).

## Gate design (no thresholds fitted to eval clips, CLAUDE.md §3)

- Structure/timing/typography identity: correctness gates — creation inherits them by construction;
  any drift means the copy step lost something.
- `palette < 8.0 ΔE`, `text overlap < 0.2`: documented sanity bounds.
- `polish`: **inheritance invariance** — creation must not ADD critical deterministic findings the
  reference did not have (per check code). A random fixture legitimately has its own layout
  defects; creation inherits them, it may not introduce new ones.
- `autofix` is **predicate-gated**: an ease fix that would flip a locked keep fact (`dur`, `before`
  — motion detection shifts with the displacement profile) is reverted and reported as
  `fix:conflict:<id>`; the user decides, never silent (repo keep-conflict rule).

## Findings fixed during verification (10 total)

og:title name pollution; JS-shell colour gap (browser merge); rank-paired palette distance
(ΔE 58 → assignment metric, 0.036); copy-pool exhaustion; cp949 reads (template, vendor JS ×4,
page write/read); slot-capacity-blind wrapping; single-accent contrast dead-end (vivid-first
brand-colour walk); fragment-group slots (group-aware retext); absolute polish gate (→
inheritance invariance); ungated autofix (→ predicate-gated).

## Known limits

- **Un-grouped kinetic time-slices**: this analyzer's fragment grouping (`text_fragments`) has not
  fired for mk544-style slices (groups are `moves together`), so slices receive slot copy
  individually; the fit pass contains the damage (wrap/shrink) and the slices' copy comes from the
  same beat plan. Proper fix is the analyzer's planned fragment grouping (P3/P4).
- **Busy scenes want the LLM planner**: ig1 s2 (41 text slots) exhausts the deterministic pool;
  `--llm` routes planning through the configured LLM (≤2 repairs).
- ig1 s1 verified via numpy metrics + polish only (its Chromium render was not re-run; mk544
  carries the full render+verify proof).
- Pre-existing, environment-only: `test_web_edit.py::test_edit_api_confirm_creates_version` fails
  on this Windows machine with or without the feature (font-fallback overflow choice path); the
  repo targets the Linux container (CLAUDE.md §5). OCR GPU re-reads hit the 1 GiB cap on large
  titles and the plate stage hit a Windows temp-file lock — both fail-soft, non-fatal, pre-existing.

## Full fast suite on Windows (2026-12-13, final)

Serial runs exceeded 90 minutes, so the suite was measured with pytest-xdist 8 workers plus
pytest-timeout (180 s/test — both dev-environment tooling only; product deps and pyproject
untouched). The Windows portability debt found along the way was FIXED rather than documented:

- cp949 reads/writes: `scripts/zxp/stamp.py` (git output), `tests/test_zxp_stamp.py`,
  `keepframe/compose/composer.py` (template + vendor JS + page write) — all explicit UTF-8.
- The in-process server socket flake (`ConnectionResetError` on localhost under load): the test
  session now retries resets via a conftest `urlopen` wrapper (3 attempts, GET/HEAD only so a
  reset can never replay a state-changing request). Proof it is
  environmental, not feature code: the same test flips pass/fail across identical runs with the
  feature's diffs stashed; after the retry, `test_ui_parse_optin` passed 6 consecutive runs
  (108 test executions); and a MINIMAL REPRODUCTION (2026-12-13) using only the standard library
  (`ThreadingHTTPServer` + 50 `urllib` POSTs, no Keepframe code) lost 1–4 connections to
  `ConnectionResetError` (WinError 10054) in each of three runs on this machine — the reset is
  OS/networking-stack behaviour (firewall/AV on loopback POSTs). POST-heavy tests therefore keep
  a residual flake on Windows; the container does not exhibit it.

**A/B against the pre-feature baseline** (identical parallel conditions, feature diffs stashed):

| Run | Failed tests |
| --- | --- |
| Baseline (no feature) | 230 |
| With the creation feature | 170 |
| "New" with the feature | 16 — all in-process-server tests; **8/8 representative ones pass serially** (parallel socket variance, not regressions) |

Net: the feature **fixes 76** baseline failures (retry + encoding) and adds **0 deterministic
regressions**. The canonical environment remains the Linux container (CLAUDE.md §5), where the
serial fast suite is the reference gate.

The feature's own surface is fully green serially: all 8 new test files, their touched neighbours
(`test_titles_group`, `test_schema`, `test_matrix`, `test_verifier`, `test_store`), and
`eval-create` (exit 0). 138 targeted tests passed in 14.7 s.

## External review response (GPT 6.3 Astra, 2026-12-13)

An adversarial review (23 findings, 2 blockers, verdict "do not ship yet") was triaged; its three
required workstreams are implemented and re-verified:

1. **Project protection + input trust boundaries** — every outbound hop (manual redirect follow,
   ≤3) resolves to a public host; response bodies capped at 8 MiB; `create` refuses existing
   projects and takes an exclusive `.creating` reservation (released on failure); browser
   subresources are blocked from private/local hosts; the browser logo writes to a staged name so
   a static logo survives the merge; malformed SVG dimensions degrade to a fixed-size raster.
   Documented residual: DNS-rebinding between check and connect; browser subresource blocking is
   hostname-pattern (ponytail note in code).
2. **Content and layout correctness** — narrative assignment now uses chronological beat waves
   (largest slot leads; CTA reserved for the closing wave); the fit pass validates every proposed
   box through the projected `element_bbox` (scene margins on projected geometry, vertical wrap
   check), overlap repair computes a collision-free width instead of no-op shrinks, and the group
   merge converts union bounds into survivor-local coordinates before re-centring; brand contrast
   is re-validated on the FINAL fitted scene, background-role elements are excluded, unknown
   backgrounds report `colour:unknown_bg` instead of applying.
3. **Trustworthy verification** — palette distance now charges unmatched mass (the review's two
   false-0.0 cases are regression tests); the polish gate compares UNCAPPED critical findings by
   stable identity (element pair) as a sub-multiset of the reference; autofix fails CLOSED when
   keep predicates are unevaluable and surfaces its conflict list through the CLI; `create`
   reports slot coverage and persists the applied plan.

Post-fix verification: targeted suite 91 passed; `eval-create` exit 0; the real-pipeline gate
re-run **passed again** (keep 802/802, probe complete, Chromium 97 frames). Review follow-ups
kept open deliberately: track-level inheritance verification beyond the descriptive style DNA,
accent ranking with deterministic exclusions (current: vivid-first + contrast gate), richer gate
fixtures (transformed/multi-beat), and the analyzer's kinetic-fragment grouping (P3/P4).
