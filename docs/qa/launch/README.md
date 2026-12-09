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
