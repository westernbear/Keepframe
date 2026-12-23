# Launch video: first evaluation (2026-12-09)

Machine: Windows 11, Ryzen 9 7950X3D, RTX 4070 SUPER (Chromium ANGLE/D3D11 raster, NVENC). Spec:
`docs/superpowers/specs/2026-12-09-launch-video-design.md`. Research: `docs/research/2026-12-09-launch-video/`.

## What exists

`keepframe launch --ref REF.mp4 --url URL [--prompt ...] --out DIR` runs ingest → style (measure) → read → storyboard →
copy → compose → GPU render with motion blur → sound → MP4.

| Step | Module | State |
| --- | --- | --- |
| Product ingest | `launch/ingest.py` | copy, brand colours, header logo, scored product-UI shots (`kind: ui`), mobile shot |
| Measure | `launch/style.py` | hard cuts, shot lengths, motion energy, palette, luminance, tempo (onset autocorrelation) |
| Read | `launch/read.py` | closed vocabulary; a hand `<ref>.read.json` wins, else one VLM call |
| Storyboard | `launch/story.py` | 13 templates on a beat grid; pace, transitions, motifs, theme from measure + read |
| Copy | `launch/copy.py` | one LLM call with slot limits; heuristic phrase cutting as fallback |
| Runtime | `launch/runtime/` | one paused GSAP timeline; 13 shot templates, 7 transitions, grain, mesh/grid backgrounds |
| Render | `launch/render.py` | 8 Chromium workers, GPU raster, JPEG grabs, adaptive 3-16 sub-frame motion blur, NVENC |
| Sound | `launch/audio.py` | 11 synthesised SFX spotted from the timeline's own events, procedural bed ending on the logo hit, −14 LUFS |

SFX licensing (`sfx-licensing.md`): everything shipped is synthesised in code (MIT). Kenney CC0 packs may be vendored;
freesound CC0 via the user's API key; Mixkit/Pixabay/Sonniss/Zapsplat/Artlist only as user-supplied files.

## Speed (GPU, 1920×1080, 30 fps)

| Change | 15 s board |
| --- | --- |
| PNG grabs, 6 workers, fixed 6 sub-frames, `--disable-gpu`-equivalent load | 236.8 s |
| JPEG q95 grabs (0.043 s vs 0.518 s per grab on the GPU; CPU raster 0.217 s) | 41.1 s |
| adaptive sub-frames up to 16 (no stepped ghosts on whips) | 63.5 s |

## Style transfer: does a video made from reference A look like A?

Two products (Notion, Linear; ingested pages) × three references (Linear agent launch: calm/dark; Figma Config 2025:
energetic/colourful; Notion agents: light). 20 s target. Distance = `style.distance` (relative ASL, cuts/s, motion
mean, motion fraction, luminance, saturation, palette ΔE), unchanged across runs; nothing fitted to these clips.
Copy was heuristic in all runs (the configured free LLM was rate-limited), so only style varies.

| Run | Commit | Closest reference is its own | Mean distance to own ref | motion_frac gap | lum gap |
| --- | --- | --- | --- | --- | --- |
| measure only | d2e90a0 | 3/6 | 0.366 | 0.361 | 0.174 |
| + read | d2e90a0 | 3/6 | 0.339 | 0.345 | 0.154 |
| + pace (drift/grain off when calm, 3-beat shots, ≤25% stretch, colourful palettes) | 5c35f75 | **5/6** | **0.313** | **0.112** | 0.094 |

Per-output rows and features: `xp_matrix.json`. The one miss is Notion-from-Linear, closer to the Notion reference
(0.251 vs 0.307).

## Three-way check (CLAUDE.md §1)

Reads written from contact sheets before metrics (`eval/refs/launch/*.read.json`, not committed):

- Linear agent: one tilted UI plane, slow camera glide, typed prompt, blur-in end title "Linear. At your command.".
- Raycast 2026: recreated UI on an abstract dark backdrop, typing, depth-of-field emoji grid, rapid "NEW — …" list.
- Figma Config: colourful solid backgrounds per shot, kinetic product names, cursor clicks, fast montage.
- Notion agents: light, recreated UI, giant typed prompt, cursor clicks, agent card grid, "Get started at notion.com".

| Item | Read | Measurement | Verdict |
| --- | --- | --- | --- |
| Linear pace | "calm glide" | motion_frac 0.08, 4 hard cuts in 55 s | agree; our first outputs measured 0.92 (grain + constant drift) → fixed (0.17) |
| Vercel v0 cuts | ~6 transitions | 0 hard cuts | measure blind to soft transitions; read owns structure |
| Figma pace | fast montage | ASL 1.62 s, 0.60 cuts/s | agree; ours still 0.56 relative gap in cuts/s (content runs out, see limits) |

Output reads (contact sheets in `eval/launch/xp_*/*/sheet.jpg`): found and fixed invisible highlights and white-on-white
cards on per-shot colour backgrounds, wordmark logos doubled by the name, logo-wall images taken as logos, empty
frames at whip transitions (incoming content now moves during the transition).

## Limits

- Copy quality depends on the LLM; the heuristic fallback produces stiff phrases ("Notion knows what").
- Energetic references want ~13 shots in 20 s; with 1-2 product-UI shots the montage ends early instead of slowing.
- Palette distance is the worst feature by design: the product's brand colours win over the reference's.
- Music is procedural; no human listening test yet. n = 6 outputs, 3 references.

## Round 2: toward studio quality (2026-12-09, commits 413beb8?)

Research behind this round: `docs/research/2026-12-09-launch-video/pro-craft.md` (studio craft rules with sources)
and `literature.md` (MotionGraphicsBench, ReelCodeBench, ManimCode, PRProducer).

| Change | Why (evidence) | Result |
| --- | --- | --- |
| QC preview ? repair ? render loop (`qc.py`, `__qc()` in the runtime): safe area 4 %, type ? 22 px at 1080p, text collisions, dead air ? 0.35 s, reading time max(1.2 s, 0.35 s/word) | Programmatic checks agree with human judges better than VLM judges (MotionGraphicsBench: 93.3 %, +4.4?12.8 pts); render-review-revise loops finish far more videos (ManimCode 19/117 ? 107/117); reading-time rule from pro-craft.md | Raycast/Linear showcases: 0 final issues; Notion/Figma: unsafe device title found and fixed (maxH 0.58 ? 0.50 H), short reads lengthened by whole beats |
| Copy through the workspace LLM, else the HF router (`llm.py`), JSON parsed with `raw_decode`, word budget per shot (dur / 0.35 s) | the free workspace model returned 429/504 on every call | copy now reads as launch copy ("One shared brain for teams and AI", "Find my last invoice") |
| Product-UI shots from DOM-built mockups (ingest) | homepages show their product as HTML, not images | UI shots: Linear 1 ? 2, Notion 1 ? 3, Raycast 2 ? 6, Vercel 0 ? 0 |
| Hero templates: laptop (`device3d`), `layers`, `spotlight`, `orbit` | studio reveals put the product at 70?85 % of the frame with depth and light | used per the read's `ui_treatment` |
| Sound: only real recordings found on the web (Freesound CC0/CC BY, Kenney CC0, Incompetech CC BY), credits.txt + licenses.json per video; synthesis removed from the pipeline | user decision 2026-12-09 | all event kinds covered; ?14.9 LUFS / ?0.76 dBTP on the Raycast showcase |
| User music (`--music`) with beat tracking (`beats.py`) | tempo error ? 0.26 %, beat recall 100 % within 50 ms on synthetic tracks | the edit follows the track; the logo lands on a drop/downbeat |

### Disagreements to keep in view

| Claim | Source | Measurement here | Verdict |
| --- | --- | --- | --- |
| "Every cut on a beat" (pro-craft rule 13) | practice articles | 26/120 hard cuts in the 8 professional references fall within 60 ms of a beat (21.7 %), about chance (~26 %) | not supported for hard cuts in these films; Keepframe keeps cuts on the grid as a style choice, not as a rule |
| VLM read of a reference | `read.py` (Qwen3-VL via HF) | scalar fields match the hand read 9/12 on Linear and Raycast; list fields (motifs, transitions) Jaccard 0.14?0.5, over-reporting glow/kinetic type; Figma and Notion scalars were lost to a parsing bug, fixed but not re-measured | the hand-written read stays preferred; the VLM read is a fallback |

### Still short of a studio

- Music choice by tag is crude: the first pick for a dark, calm reference was a horror cue ("Eerie, Unnerving"); horror/comedy tags are now excluded, but nobody has listened yet.
- Calm references produce few shots (Raycast: 4 shots in 20 s) because duration fitting drops lower-priority shots.
- 9:16: the UI-plane caption sat on busy UI text; it now has a scrim (not yet re-rendered).
- No human or audience test of any output.

## Round 3: measured against the studio distribution (2026-12-09, commits 2e562f1?55145b8)

New measuring sticks:

- `prometrics.py`: 18 frame-level features (camera vs element motion, dead frames, fill, saturation, contrast, cut and
  scene rates, text dwell, blur, ?) robust-scaled by the 8 studio films; `pro_distance` = mean clipped |z|. The pro
  band (each studio film against the other 7) is 0.766?1.735, median 1.102.
- `judge.py`: blind VLM comparison of contact sheets, both orders. It called our sheets "studio-made" 5 of 6 times and
  scored ours above Figma Config, while misreading typing-in-progress as "inconsistent text". Consistent with
  MotionGraphicsBench (VLM judges trail programmatic checks), it is not used as evidence of quality.
- A human blind A/B page: `D:\openresearch\files\keepframe\blind-test\index.html` (three ours-vs-studio pairs and
  one studio-vs-studio anchor; answer key separate). No answers yet.

| Output (20 s target) | pro_distance before round 3 (pro, b635d2d) | after (pro8, 55145b8) | Worst remaining features |
| --- | --- | --- | --- |
| Linear product, Linear-agent style, 9:16 | 1.055 | **0.965** | dead_frac +5.2, contrast ?2.3, saturation +2.2 |
| Notion product, Figma Config style | 1.215 | **0.966** | contrast +4.1, cuts/s +2.4, saturation +2.2 |
| Raycast product, Raycast style | 1.228 | **1.123** | text dwell +5.3, camera motion share ?4.9, contrast ?2.9 |

What moved the numbers (each traced to a feature): dead frames (QC min 0.35 ? 0.15 s, logo mark visible from the cut:
linear dead_frac z +21 ? +5.2, notion +7.8 ? 0); camera glide per shot instead of a 3 % scale drift (Raycast camera
motion share z ?8.0 ? ?4.9); saturation from the reference and neutral grounds (z +2.9?+3.6 ? +2.2?+2.3).

Other changes this round: product UI rebuilt natively from the live DOM (`ingest.py` ? `ui_<k>.json`; render L1 vs the
capture 0.023?0.069 on Raycast, 0.037 Linear, 0.088?0.108 Notion where neighbouring carousel cards overlap) and played by
`ui_native` (push to focus, typing, filtering, highlight); mix closed-loop on the AAC file (?14.17/?14.24/?14.20 LUFS,
?1.65/?1.30/?1.58 dBTP); invented demo copy dropped by a grounding check (`copy_ungrounded`).

Still open: saturation and contrast remain outside the studios' typical range; the Raycast-style edit lingers on text
and barely moves the camera; the rebuilt Notion UI leaves a large empty white panel; nobody has watched or listened in
a blind test yet, which is the only test that can say "studio level".

## Round 4: closing measured gaps (2026-12-09, commits dc3658d?60b2d92)

| Change (feature it targets) | Evidence |
| --- | --- |
| Text-only shots last 0.35 s/word + 1 s, not a fixed shot length (text dwell) | Raycast text_dwell z +5.3 ? +1.3 (pro9) |
| Camera glide on all text templates; glide strength from the reference's measured camera-motion share, k = share/0.20 (global motion) | Raycast camera share z ?4.9 ? ?2.3 (pro11); /0.16 overshot Figma (0.35 vs 0.22) |
| Exact grey grounds for near-monochrome references (saturation) | a 2-level hue tint on near-black measured HSV S ? 0.3 per pixel (our ground 7,5,5 vs Raycast's 46,46,46) |
| Rebuilt UI cropped to its content; screenshot-only UI rebuilt from pixels (`uirecreate.py`, Raycast mean L1 0.029, OCR text coverage 1.00) | Notion's empty white panel; media shots now also play natively |

pro_distance (studio band median 1.102):

| Output | round 3 (pro8) | pro9 | pro11 |
| --- | --- | --- | --- |
| Linear, 9:16 | 0.965 | 0.999 | 1.031 |
| Notion, Figma style | 0.966 | 0.873 | 1.002 |
| Raycast | 1.123 | 0.919 | **0.881** |

Run-to-run differences of ?0.05 come from the LLM copy and music choice changing between runs, so changes below that
are not claimed. Remaining consistent gaps: contrast (dark styles z ?2.3, Figma style +4.0), saturation z +1.6?+2.3
(not from the grounds any more), Linear 9:16 fills only 6 % of the frame vs the studios' 26 %.

## Round 5: three Instagram references (2026-12-09, user msg_7b1da083; commits b039618?2b0d9fe)

Reads (written from contact sheets before metrics; `eval/refs/launch/ig/*.read.json`):

| Reel | Read | Measured |
| --- | --- | --- |
| Dd2qxQYvPcp, Codex (21 s, 16:9) | huge kinetic words cropped by the frame, colour-gradient emphasis, macro close-ups of a mic button and a giant cursor, blob morphs into the app icon, landscape-photo end card | 6 shots, ASL 3.6 s, motion_frac 0.77, saturation 0.18, camera share 0.17 |
| DdZPXX6tQgH, Researchly (90 s, 16:9) | story told in centred sentences built word by word, one word per sentence in italic serif/script, glossy blue 3D spheres, a node network of roles, floating cards and a phone | 13 shots, ASL 6.9 s, saturation 0.31, camera share 0.28 |
| DdypTtRsFSm, AutoInvoice (60 s, 9:16 frame) | a screen recording of a post with the 16:9 promo inside (dark blue/orange, counters "350K+", rebuilt UI) | measurement is of the post, not the promo: 1 shot, camera share 0.02; excluded from the metric set |

Disagreement: earlier references suggested "near-monochrome is the studio look" (saturation median 0.08); Codex 0.18 and
Researchly 0.31 are colourful. Saturation is a property of the reference, which Keepframe now follows.

New vocabulary and templates: `kinetic_sentence` (word-built lines, serif/colour/script emphasis, `huge` cropped words),
`macro_ui` (one control in extreme close-up, giant cursor, depth of field), `orbs`, `network`; narrative hooks of 2-3
lines (the LLM writes them; the emphasis word must be in its line); commercial-use photo grounds from Openverse
(CC0/PDM/CC BY, credited) when the read says `background: photo`.

pro_distance against 10 studio films (8 earlier + Codex + Researchly; band 0.587-1.573, median 1.063):

| Output | Distance | Worst features |
| --- | --- | --- |
| Notion in Researchly style | 0.905 | text dwell +5.1, palette size +4.0 |
| Linear in Codex style (before the 3-words-per-huge-line fix) | 1.041 | contrast +6.7, blur ?2.9 |
| Raycast in AutoInvoice style | 1.250 | text dwell +9.6, camera share ?6.1 (style measured on the framed post, so the edit came out calm) |

My read of the outputs: the Researchly-style hook ("Lost *context*. Missed *knowledge*. Not *anymore*.") reads like
the reference; the Codex-style huge type carried 6-word lines and became unreadable pans; fixed in two steps (at most 2 words per
huge line, words sized to ~1.1x the frame with a 6 % pan) and re-rendered: lines now read, edges crop; the photo end card works; network and orbs were dropped by duration fitting in
20 s edits.

35 s Researchly-style edit of Notion (commit after b2a8d76): all new shot types now appear (kinetic hook with serif
emphasis "Never lose team *knowledge*. Know what *everyone* knows.", laptop reveal, rebuilt UI, split, card row,
network, orbs, counter, blur title, logo). Two spec gates came from reading it: DOM rebuilds are now measured and
dropped above L1 0.09 (Notion's overlapping carousel card rebuilt as an empty panel with cut-off text), and a spec
whose image crops cover more than half of the capture is not a rebuild (Notion's hero image scored L1 0.003 because
it was the image). Orbs use one hue; the reference's blue spheres read as a set, red-and-blue read as a clash.

## Round 6: Keepframe's own launch video (2026-12-09)

`keepframe launch` applied to Keepframe itself: reference DdZPXX6tQgH (AutoInvoice reel read: narrative kinetic
hook, macro/rebuilt UI, network, orbs, blur-in sign-off), product ingested from the local app, 1920x1080, 35 s.
All app pages were captured (home, library, new, review, agent); the agent page's frame panels were black in the
capture (localhost frame responses stall), so Agent is explained by card/network/prompt instead of a screenshot.

Shots: kinetic hook ("Upload a clip. / Keepframe measures every move. / Keep what matters."), laptop reveal of the
review screen, two native UI rebuilds (review screen, home page), split, card row (Upload, Analyze, Review, Agent,
Export, Verify, Library), network of the six core features, gold orbs, blur title, logo end card with the GitHub URL.
Copy is heuristic (no LLM token in the run): product fields were written as complete short sentences so the
word-truncation in `_short`/`_words` cannot cut a line mid-thought.

Remaining QC issues, accepted for this round: `unsafe` text in the two rebuilt-UI shots (review labels "Graphic"/
"Type" overlap after the zoom; home headline crop cuts "Pick" at the left edge for 13 frames) and 0.4 s dead air
before the logo shot. Output: `docs/assets/keepframe-launch.mp4` (720p, 1.8 MB, embedded in the README) with
`docs/assets/keepframe-launch-poster.jpg`; full-res master and credits stay in the eval workspace.

## Round 7: aes-only backend + Keepframe launch video on aesthetic++ (2026-12-23)

References found in the project (downloaded to `eval/clips/`, not committed):
`ig1` = Instagram reel `DdZPXX6tQgH` (Researchly, 90 s 16:9), `ig2` = `Dd1aHaXz1_5`, `ig3` = `Dd2qxQYvPcp` (Codex, 21 s),
`autoinvoice` = `DdypTtRsFSm` (AutoInvoice, 9:16 post); `docs/assets/example/reference.mp4` is the tiny doc example.
The Chromium/GSAP launch runtime (`compose.py` + `runtime/`, 37 templates) was removed; `aes` is the only engine and
the Lottie render-plan backend is gone (see `docs/qa/backend-aes-only.md`).

Gap found while producing the video: the story-beat director picks `ux_focus` for every action beat, but the
lowerer had no `ux_focus` port (all 6-7 action shots fell back to title cards with `shot_unlowered`). Ported
`ux_focus` from `shots_focus.js` to `lower_tier2.py` (button/search/toggle/metric/toast, state change, outcome chip,
caption, pointer + ripple; `TIER2_TEMPLATES` 15, `SUPPORTED_TEMPLATES` 26). 10 other `f897b18` templates
(`ux_toggle_sentence`, `ux_workflow`, `ux_search_filter`, `ux_telemetry`, `ux_notify_sync`, `ux_exploded_3d`,
`ux_tactile_3d`, `ux_carousel_3d`, `ui_interactive`, `ui_plane`) are still unported and fall back with
`shot_unlowered`. `qc.preview` now renders the preview as one contiguous `aes` run (326 s → 26 s on this board).

Run: `keepframe launch` on Keepframe itself, reference `ig1` (Researchly), product ingested from
`https://westernbear.github.io/Keepframe/`, Korean brief (hook: "클립을 올리세요. / 모든 움직임을 측정합니다. /
중요한 모션만 남기세요."; features: 릴스 업로드와 측정 / 레이어와 타이포 복원 / 프레임 단위 리뷰; stat 100% 로컬 렌더),
1920x1080, 30 fps, 35 s target, `--engine aes`, `samples=16` (aes adaptive motion blur).

| Metric | Value |
| --- | --- |
| Engine / shots | `aes`, 13 shots, all lowered (`shot_unlowered` 0) |
| Output | `eval/launch-keepframe/launch.mp4`, 1920x1080, 30 fps, 1157 frames, 38.57 s |
| aes render | 33.7 s, 5840 samples, 527 blurred frames (adaptive motion blur), `gpu_renderer: aes-cpu` |
| Wall clock | 143 s total (QC 25.6 s, render 39.3 s, sound 11.4 s, verify 66.2 s) |
| QC | 3 repairs (2 short_read, 1 dead_air lead); final issues: 1 `dead_air` 26.20–26.43 s (0.23 s) |
| Verification | `passed: true`, style_fidelity 0.789, polarity arc 0.75, cadence gap 0.042, camera share gap 0.012, originality 1.0, audio -14.0 LUFS / -1.1 dBTP, visual_ux_ratio 0.727, handoffs 3 |
| Copy | heuristic (no LLM credentials; `copy_heuristic`); sound: CC music (Incompetech) + web SFX (`freesound_no_key`, `sfx_dropped_dense` notices) |
