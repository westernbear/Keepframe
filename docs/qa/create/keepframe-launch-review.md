# Keepframe SaaS Product Launch Video — Creation, Review & Pipeline Improvement

Date: 2026-12-13 · Base commit: `1a9833a` · Platform: Windows 11 (`10.0.26300`), Python `3.12.11`

## 1. Reference & Brand Inputs

- **Reference reel (`ig1`)**: Instagram Reel `https://www.instagram.com/reel/DdZPXX6tQgH/` (`1916×1080 @ 30.0 fps`, `3691` frames / `123.03 s`).
  - **5-Act SaaS launch structure (from `CLAUDE.md` §1 read on burned-in-frame sheets)**:
    1. *Act 1 (`f0–f150`)*: Dark opener (`"Every day,"`) + orb transition into bright gradient centered kinetic thesis (`"Every day, ideas are born inside your walls."`) flanked by orbiting UI cards (`s2`, `124` frames, `107` analyzed elements: `41` text, `66` sprite).
    2. *Act 2 (`f880–f1080`)*: High-contrast dark statement (`"No growth."`) transitioning to traced brand logo reveal.
    3. *Act 3 (`f1340–f1680`)*: Radial capability nodes (`Post ideas / Find collaborators / Build projects together`) leading into connected 1px hairline workflow cards (`Student → Faculty → Researcher`).
    4. *Act 4 (`f2400–f2900`)*: Live product UI showcase (`Quarterly Reports`) + interactive state toggle reveal.
    5. *Act 5 (`f3150–f3690`)*: Rapid closing thesis lines + symmetrical converging hairline rails into central logo lockup & CTA.
- **Target brand**: **Keepframe** (`DESIGN.md` "Keepframe Instrument" + `PRODUCT.md`), palette `#0b0b0c` canvas, `#121214` surface-1, `#2c2c31` hairline, `#eeeef0` ink, `#9c9ca5` muted ink, `#ffb020` amber signal, `#3dd68c` verified success; bundled typography `Inter` (`wght 100–900`) and `JetBrains Mono` (`wght 100–800`).

---

## 2. Quantitative Before / After Comparison

| Run | Mode / Scope | Polish (c / h / m) | Verify (`passed`) | Keep Pass | Max Probe Err | Text Overlap vs `ig1` | Visual Verdict |
|---|---|---|---|---|---|---|---|
| **`v0` Baseline** | Raw `ig1 s2` (`4.13 s`) via unmodified `create_scene` | `37 / 835 / 20` (`892` total; pre-new-checks) | `true` *(legacy gaps)* | `100%` (`3522`) | `0.060 px` | `0.066` | Unusable: `'hhhh'` hijacked Title → split `"Keep\nframe"`, squished `sx/sy` text (`0.21×`), 12-font soup, `colour:unknown_bg`, smudged plate + leftover UI cutouts |
| **`v1-direct` Improved** | Raw `ig1 s2` (`4.13 s`) via `keepframe create --clean --brand-accent` | `43 / 641 / 20` (`704` total, incl. 4 new checks) | `false` *(keep shifted on fit/sanitize)* | `69.7%` (`3110`) | `0.041 px` | `0.093` | Major jump: `'hhhh'` & 28 noise artifacts dropped, `"Keepframe"` intact & centered, `Inter` unified (`39`), `sx/sy` unsquished (`29`), clean gradient plate, `5` accent recolours — but raw translucent card sprites (`66`) limit studio finish |
| **`v3-studio` Final** | 5-scene Keepframe Instrument launch (`19.60 s`, `588 f`, `1920×1080 @ 30 fps`) via `creation.studio` + `render-project` | **`0 / 0 / 0`** (`0` across all 5 scenes) | **`true` (`5/5` scenes)** | **`100%` (`5/5`)** | **`0.489 px`** (`<= 2.0 px`) | **`0.057`** | **Studio-grade**: razor-sharp `Inter` + `JetBrains Mono`, faithful `DESIGN.md` Instrument craft, zero overlaps/clipping/distortion, clean black-through fade transitions |

Raw numbers and per-scene Style DNA metrics are recorded in [`keepframe-launch-metrics.json`](keepframe-launch-metrics.json).

---

## 3. Codebase Improvements Shipped

1. **Brand font preferences (`keepframe/brand/schema.py`)**: Added validated optional `Brand.fonts` (`<= 4` families via `validate_font_family`).
2. **Studio-grade polish rules + gated aspect autofix (`keepframe/polish/check.py`)**:
   - Added `text_aspect_distortion` (`critical`, `max(sx/sy, sy/sx) > 1.15` + predicate-gated `autofix`), `text_clipped` (`critical`), `duplicate_copy` (`high`, sorted pair identity), and `font_soup` (`medium`, `> 3` distinct font families).
   - Added `scene_dir` optional image-background contrast sampling (`_sample_image_bg`, shared with `creation/colour.py`).
3. **Word-safe text fitting (`keepframe/creation/fit.py`)**: Single-word copy (`"Keepframe"`) never wraps mid-word into `"Keep\nframe"`; wraps only when whitespace is present.
4. **Noise-aware & multi-beat narrative planning (`keepframe/creation/plan.py`, `narrative.py`)**:
   - Added `_is_noise_text` (rejects OCR gibberish like `'hhhh'` / `'obppg'` from stealing hero Title/Tagline slots).
   - Partitioned dense `> 1.5 s` scenes across `len(beats)` chronological waves in `assign_from_beats` and avoided duplicating simultaneous copy within a wave pool.
5. **Image-plate contrast sampling & `--clean` creation flags (`keepframe/creation/colour.py`, `apply.py`, `cli.py`)**:
   - `colour.py` samples actual image background patches behind element boxes when available on disk (preserving `colour:unknown_bg` when absent).
   - `create_scene(..., sanitize_tracks, brand_fonts, clean_plate, drop_noise)` and `keepframe create --clean` fix distorted `sx/sy` ratios (converting horizontal growth to clean `reveal`), unify typography to `brand.fonts[0]`, synthesize clean 2-stop vertical gradients from smudged image plates, and prune OCR noise / low-confidence (`< 0.55`) non-logo sprite fragments.
6. **Multi-scene Studio Launch Engine & Project Renderer (`keepframe/creation/studio.py`, `cli.py render-project`)**:
   - `build_launch_project` builds a canonical 5-scene `keepframe.project/1` (`s1..s5`) using Keepframe's own `Inter`/`JetBrains Mono` fonts, `natural_box` layout, `out_cubic`/`out_quad` easing, 2× Chromium-rasterised vector UI panels, and `content_only` keep predicates.
   - `keepframe render-project` composes, renders, verifies (`probe=True`), and stitches all scenes with FFmpeg (`cut` or normalized `fade` `xfade`).

---

## 4. Studio Creative Director Review (Pass 2B → Pass 3 Iteration)

### 8-Dimension Quality Scorecard (`v3-studio`)

| Dimension | Review #1 (`v0`) | Review #2 (`v2-studio`) | Final (`v3-studio`) |
|---|---|---|---|
| **1. Typography & Hierarchy** | Poor (12-font soup, `Keep\nframe` split, `0.21×` squash) | Crisp `Inter` + `JetBrains Mono` (`natural_box`) | **Pass** — `-0.03em` display tracking, clean contrast (`> 7:1`–`17:1`) |
| **2. Layout & Safe Margins** | Broken (clipped edges, colliding cards) | `4px` needle offset on `s4` timeline; `-10px` asymmetry | **Pass** — 20px Instrument gutters, exact pixel-aligned status & diamond needle (`x=484px`) |
| **3. Motion & Easing Craft** | Robotic (`15` linear residuals, `829` duration violations) | `s2`/`s3` minor `exit_longer`/`simultaneous_movers` fixed in unit tests | **Pass** — `0` polish findings across `s1..s5`; `out_cubic` / `in_out_cubic` / `out_quad` / `in_quad` |
| **4. Visual Cleanliness** | Smudged plate + ragged bitmap cutouts | Floating stem gap under `s3` pipeline track | **Pass** — 2× retina vector UI, ticks aligned on `y=425` rail, diamonds in card headers |
| **5. Pacing & Transitions** | Single `4.13 s` fragment | Subtle headline ghosting at `s3→s4` `0.25 s` crossfade (`f322`) | **Pass** — `fade_end_pad=3` frames + `0.15 s` black-through fades eliminate cross-ghosting |
| **6. Brand Fidelity (`DESIGN.md`)** | Generic purple/white leftovers | Authentic Instrument dark surfaces + amber `#ffb020` | **Pass** — `sample-*` colors strictly scoped inside Scene 4's live Comp Viewer |
| **7. Product Truth (`PRODUCT.md`)** | Generic filler copy (`"Is not a black box"`) | Card `c3` showed `"802 / 802"` count | **Pass** — replaced with `"KEEP LOCKED"`; zero invented testimonials, logos, or pricing |
| **8. Technical Verifiability** | Legacy pass only | `5/5` scenes verified | **Pass** — `schema_ok=True`, `keep_pass_rate=1.0`, worst `layer_max_err_px=0.489 px` |

### Final Studio Render Gallery (`v3-studio`, Keepframe-rendered output)

![Full 5-scene contact sheet (588 frames, 19.60s)](launch/contact_sheet.png)

| Scene 1 — Hook (`s1`, `f45`) | Scene 2 — Thesis + Cards (`s2`, `f96`) |
|---|---|
| ![Scene 1 Hook](launch/s1_hook_f45.png) | ![Scene 2 Wave 2](launch/s2_wave2_f96.png) |

| Scene 3 — Pipeline Track (`s3`, `f96`) | Scene 4 — Instrument Showcase (`s4`, `f84`) |
|---|---|
| ![Scene 3 Pipeline](launch/s3_pipeline_f96.png) | ![Scene 4 Showcase](launch/s4_showcase_f84.png) |

![Scene 5 Closing Brand Lockup](launch/s5_lockup_f80.png)

---

## 5. Verification & Remaining Limits

- **Unit & Integration Tests**: `tests/test_brand_fetch.py`, `tests/test_creation.py`, `tests/test_creation_groups.py`, `tests/test_fit_colour.py`, `tests/test_narrative.py`, `tests/test_polish.py`, `tests/test_polish_review.py`, `tests/test_style_dna.py`, `tests/test_studio_project.py` — **100 passed, 0 failed**.
- **Synthetic Creation Gate**: `keepframe eval-create --seeds 3` — **pass** (`seeds 1..3`, all 9 gates green).
- **Multi-Scene Render Verification**: `keepframe render-project` on `v3-studio` — **5/5 scenes `passed: true`**, worst `layer_max_err_px = 0.489 px` (`<= 2.0 px`).
- **Known Remaining Limit**: Direct single-pass re-skinning of raw pixel-analyzed clips containing dozens of translucent overlapping UI bitmap cards (`v1-direct` on `ig1 s2`) still retains jagged card sprite cutouts (`66 -> 40`) and dense `duration_band` micro-segments (`630`) until the `kf-script` P3/P4 shape-primitive and hold-fitting stages (`docs/superpowers/specs/2026-10-13-kf-script-design.md`) replace bitmap region fragmentation.
