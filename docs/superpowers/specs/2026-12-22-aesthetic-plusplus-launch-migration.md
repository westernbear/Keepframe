# Launch video off Chromium onto aesthetic++

Date: 2026-12-22 · Status: design (Phase 3) · aesthetic++ @ `dde9aab` (audited at `/tmp/aesthetic-plusplus-audit-v2`)

## Goal

`keepframe/launch/` renders its storyboard through Headless Chromium today: `compose.py` writes one HTML
page, a GSAP runtime animates it, Playwright seeks and grabs frames. This spec replaces that browser
with the `aes` binary (aesthetic++): a deterministic Python **Launch Lowerer** compiles `storyboard.json`
into an extended `keepframe.scene/2` that `aes render` draws with `vello_cpu`, and `qc.py` / `audio.py` /
`verify.py` consume Python-side artifacts instead of browser probes.

Success is defined by parity, not by taste: the same storyboard rendered by both engines, compared
frame by frame (mean L1, worst frame, residual sheet, per CLAUDE.md §1/§3), plus the existing
2×2 discrimination gate (`verify.eval_launch`) passing on the `aes` path.

## 1. Context and current baseline (post-Phase 1 & 2)

### What `aes-comp` already solves

`crates/aes-comp/src/` draws `keepframe.scene/1` browser-free, matched pixel-wise against Chromium on
`fixtures/comp` (`tests/chromium.rs`):

- Text: harfrust shaping + skrifa outlines with Chromium's layout rules (`text.rs`, "the rules are those
  of Keepframe's `fonts/raster.py`"); gradient fills, stroke/shadow/glow effects with blur, `glyphs`
  column reveals (typewriter), tracking, skew.
- Elements: `Kind::{Text, Sprite, Ui, Model, Group}` with per-frame `tracks` (`x, y, sx, sy, rot, skx,
  opacity, reveal, rx, ry`) and a stepped `z` track; keys take CSS cubic-Bézier eases (`eval.rs::ease`).
- Flat and 3D placement: `Place::Flat(Affine)` and `Place::Tilted(Homography)` with CSS perspective
  (`PERSPECTIVE_PER_WIDTH = 50/36`, `eval.rs`) — the same math as `.persp { perspective: 2200px·U }`
  within 20%.
- Backgrounds: color, image, animated gradient keys, video (ffmpeg clip layers, `video.rs`).
- Pipeline pieces: `picture::blurred` (Chromium's 3-box-pass blur), mipmap halving, per-thread `Pen`,
  `Stage::play` parallel over cores, `aes inspect` (per-frame element `bbox` + `opacity` JSON),
  `aes render --out mp4 --nvenc`, NDJSON `--json` progress.

### Why `keepframe/launch/` still depends on Chromium

The launch path is a *generator*, not a reconstruction: `story.py`/`director.py` produce
`storyboard.json`, and `compose.py` + `runtime/page.html` + `runtime.js` + `shots_*.js` build a live DOM
animated by GSAP. The browser supplies things `keepframe.scene/1` cannot express:

- `__seek(f)` fractional seeking for sub-frame motion blur, `__events` (sound cues) probed by
  `render.probe`, `__qc()` layout checks probed by `qc.layout` — a JS runtime as the source of truth.
- CSS the compositor lacks: `backdrop-filter` (`.pbox`, `.s-halo`), `mix-blend-mode` (screen/overlay),
  animated `box-shadow`, multi-stop/repeating gradients, `clip-path: circle()` (iris), `mask-image`,
  element-level `blur()/brightness()` filters, `stroke-dashoffset`/`getPointAtLength`, `color-mix()`.
- DOM text mutation over time (typing, count-ups, result relabeling) via `KF.after` callbacks.

### Out of scope (non-rendering Playwright, unchanged)

`launch/ingest.py` (product page screenshots, one Playwright pass), `brand/browser.py`, and
`uirecreate.py`'s capture rebuild keep Playwright: they browse the *user's* web page, not our render.
The migration touches only the render/QC/audio loop: `compose.py`, `render.py`, `qc.py`, `audio.py`'s
event source, and `pipeline.py`'s wiring.

## 2. Launch template feature audit

22 shot templates in `runtime.js` + `shots_{more,kinetic,space,hero,ui}.js`, 7 transitions in
`runtime.js::TRANS`, plus stage globals (`page.html`: bg blobs/gridlines, `#grain` canvas, `.vignette`).
Every feature listed is read from the named file. `color-mix(in srgb, …)` appears throughout and is
**not** an engine feature — the lowerer resolves it to concrete rgba in Python (it owns the theme).

| Template (file) | Layout | CSS / VFX | SVG | Media | Motion / cues | Tier |
|---|---|---|---|---|---|---|
| `title` (runtime.js) | flex column, word-mask spans | `.uline` scaleX, text color hl | — | — | kfOut word rises (masked), kicker/sub fades, `drift` camera, swoosh/pop | 1 |
| `words` (runtime.js) | absolute slot cycling | — | — | — | hard yPercent swaps on beat, tick/pop | 1 |
| `stat` (runtime.js) | centered number + label | tabular-nums | — | — | numeric count-up via `after` state, back.out scale, tick cascade, pop | 1 (baked) |
| `features` (runtime.js) | flex grid of cards | card box-shadow, icon tiles | icon strokes | — | rotationX card entrances, alternating float, panned pops | 1 |
| `flash` (shots_more.js) | flex row + progress segs | mono label pill | — | — | hard `set` switches (1-frame glitch offset), seg scaleX, ticks | 1 |
| `typewriter_hero` (shots_more.js) | one nowrap line | per-char hl color | — | — | char-by-char display toggle + caret blink, type cues | 1 |
| `logo` (runtime.js) | lockup flex, fit-to-`scrollWidth` type | `.burst` radial, CTA pill | cursor/icons | logo PNG | mark anticipation→snap on beat, per-char stagger, riser/impact/shimmer | 1 |
| `grid_reveal` (shots_more.js) | CSS grid, bloom order | pill shadows | icon strokes | — | grid rx/ry tilt + per-pill back.out, panned pops | 1 |
| `blur_title` (shots_more.js) | centered type | `filter: blur(26px→0)`, letterSpacing tween | — | — | kfOut, typed sub + caret, shimmer/type | 2 |
| `kinetic_sentence` (shots_kinetic.js) | centered lines, huge nowrap track | word `blur(12px→0)`, gradient text (`.k-em-color`), italic serif emphasis, accent badge | icons/cursor | — | word stagger + blur-out, swoosh/tick/pop | 2 |
| `prompt` (runtime.js) | pbox panel, auto-growing result list | **backdrop-filter: blur(20px)**, caret, dots | icons | — | typing state, list `height:0→auto`, click/type/tick | 2 |
| `ui_hero` (runtime.js) | browser frame (`.win` chrome) | glow `blur(80px)`, win shadow | url pill text | screenshot | rotationX 38→10→0 entrance, inner img scroll, whoosh/shimmer | 2 |
| `ui_zoom` (runtime.js) | browser frame, focus ring, chip | ring `box-shadow 9999px` dim, cursor drop-shadow, ripple | cursor | screenshot | camera scale+translate to focus (kfInOut), cursor arc, click/pop | 2 |
| `ui_clip` (shots_hero.js) | browser frame + chip | glow, chip shadow | cursor | **frame sequence** (`clip.frames[]` URIs) | rotationX entrance, per-frame img swap, whoosh/pop | 2 |
| `split` (runtime.js) | two columns; float crops | float box-shadows, rotationY −18→−8 | — | screenshot + background-position crops | word reveal, crop z-lift `back.out`, pops | 2 |
| `mobile` (runtime.js) | phone frame + notch | inset ring shadow | — | mobile screenshot | rotationY −25→−10 entrance, inner scroll, whoosh | 2 |
| `spotlight` (shots_hero.js) | panel + callout card, connector | hole `box-shadow 9999px` dim, card shadow, clone glow | **line + dot, `stroke-dashoffset` draw-on** | screenshot + crop clone | hole/clone/card staggers, blip/swoosh | 2 |
| `orbit` (shots_hero.js) | ellipse ring + pills | pill shadows, glow blur(80px) | dashed ellipse | — | angle state per seek → scale/blur/opacity by depth, z-order by depth, shimmer | 2 |
| `network` (shots_space.js) | equal-arc-length pills on ellipse, glossy core | node shadows, line drop-shadow | **Q-curved links, dashoffset, travelling dots (`getPointAtLength`)** | — | core/pill pops, link draw-on, dot clocks, ticks | 2 |
| `cards_dof` (shots_more.js) | card row (`width:max-content`, bleeds frame) | per-card `blur+brightness` DOF recomputed per seek, focus ring glow | icons | — | row x pan, per-card scale/ring pops, tail drift, tick/pop | 2 |
| `macro_ui` (shots_kinetic.js) | ghost neighborhood + pill/round/rect control | ghost `blur(26→15px)` + brightness, radial vig, control shadows/glow | giant cursor, icons | — | cursor arc → click → ripple → state swap → typed text + caret, whoosh/click/type | 2 |
| `orbs` (shots_space.js) | depth-sorted sphere field | 3-stop radial gloss, **inset box-shadows**, sheen `mix-blend-mode:screen`, **halo `backdrop-filter` + `mask-image`**, DOF blur | — | — | LCG-anchored drift + parallax camera, cross orb eased pass, whoosh/shimmer | 2 |
| `ui_native` (shots_ui.js) | **full DOM from `ui.json`**: panels/rows/texts, crop-to-content, zoom-to-fit, safe-area-clamped camera push | highlight overlay, chip placement solver | cursor | node crops (file URIs) | staggered rows, typing, results filter/relabel, row click + chip | 3 |
| `device3d` (shots_hero.js) | **CSS-3D laptop**: lid `rotateX(-8°)` origin-bottom + base `rotateX(80°)`, preserve-3d | layered gradients, inset/cast shadows, cam dot, **sweep `mix-blend-mode:screen`**, glow | — | screenshot | rotationY/rotationX/scale entrance, sweep pan, tail easing, whoosh/shimmer | 3 |
| `layers` (shots_hero.js) | board tilts isometric `rotationX 55 / rotationZ −35`, crops lift on z | crop shadows tween on lift | — | screenshot + background-position crops | tilt → per-crop z-lift → settle, whoosh/pop | 3 |
| TRANS `cut/fade/whip/zoom/slide` (runtime.js) | — | — | — | — | baked opacity/x/y/scale tracks, whoosh/swoosh/tick | 1 |
| TRANS `iris` (runtime.js) | — | **`clip-path: circle(0→75%)`** | — | — | circle radius track, swoosh | 2 |
| TRANS `panel` (runtime.js) | full-frame brand rect | — | — | — | scaleX 0→1→0 sweep, whoosh | 1 |
| Stage: blobs/gridlines (runtime.js) | absolute | radial blobs `blur(60px)`, gridlines repeating-gradient + `mask-image` | — | — | sine drift over whole duration | 1 (pre-baked sprites) |
| Stage: grain/vignette (page.html) | `#fx` overlay | **canvas LCG tiles, 6 variants per frame, `mix-blend-mode:overlay`**, vignette radial | — | — | redrawn per `__seek` | 2 (post pass) |

Tier reading (deviation from the task brief, reported per CLAUDE.md: never resolve silently):

- **Tier 1** — expressible in `keepframe.scene/1` today: tracks + canonical + `glyphs` covers all
  motion; layout arithmetic moves to Python.
- **Tier 2** — needs the targeted `aes-comp` primitives of §3 (Filter, BoxShadow, Blend, ClipShape,
  BackdropBlur, Svg, text mutation, post pass). This includes `cards_dof`: the brief guessed Tier 3,
  but its per-seek DOF is pure arithmetic over the row's x — it lowers to per-card `filter` tracks
  (≈40 keys/card), so it is Tier 2 by measurement.
- **Tier 3** — genuinely heavy: `ui_native` (a layout engine: crop-to-content, zoom-fit, chip placement
  solver with 6 candidates), `device3d` (a constructed 3D object from CSS gradients and shadows),
  `layers` (shared-perspective z-lift of independent planes). All three are deterministic arithmetic —
  none needs a CSS cascade engine — but each is a lowerer module of its own (§3.7).

## 3. Architecture: lowering `storyboard.json` → extended `aes-comp` IR

### 3.1 Two lowering models

**Option 1 (recommended): a Python Launch Lowerer, `keepframe/launch/lower.py`.**
The lowerer compiles `storyboard.json` + resolved fonts/assets into one self-contained scene folder:
a `scene.json` (`keepframe.scene/2`), copied asset files, and side artifacts (`events.json`,
`launch_qc.json`). It computes in Python everything the JS templates compute at build time (layout,
font fits, per-template cue schedules), and emits baked keyframe tracks. `aes-comp` stays what it is:
a clean, deterministic 2D(+tilt) compositor with no CSS engine, no DOM, no JS. The GSAP runtime,
`page.html`, `__seek`/`__events`/`__qc` are deleted at the end of the migration, not ported.

**Option 2: a CSS/flex/grid layout + template runtime inside aesthetic++.**
Rejected: it drags a cascade engine, flexbox/grid, selector matching and a JS-equivalent template
library into a Rust crate whose value is being a small deterministic compositor with pixel parity
tests. Every launch template already lays out by explicit arithmetic (`U` units, `W*0.66` widths,
em-based fits) — there is no reflow to model. Option 1 also keeps the GPL boundary a subprocess
(§6) and lets Keepframe's own Python (theme, copy, beats, events) stay MIT.

### 3.2 What `lower.py` owns

Per shot `s` in `board["shots"]`, with `t0 = s.start - (0 if cut else s.td)`, `lead = s.lead or 0`,
`U = min(W,H)/1080 · (1.3 if portrait)`:

1. **Layout**: port each template's build-time arithmetic (the `el(...)` sizes, `clamp` fits,
   `scrollWidth` font fits) to Python. Text measurement reuses Keepframe's own font stack
   (`keepframe/fonts`, the same manifest `compose.py` reads, and the measurement rules `aes-comp`
   `text.rs` documents as "Keepframe's `fonts/raster.py`") so a fit in Python matches the drawn glyph
   run the same way the Chromium page did.
2. **Motion**: GSAP tweens → track keys. `CustomEase("kfOut" = "M0,0 C0.16,1 0.3,1 1,1")` is exactly
   cubic-bezier `[0.16, 1, 0.3, 1]` and `kfInOut` `[0.7, 0, 0.2, 1]`, `kfIn` `[0.6, 0, 0.9, 0.4]`;
   standard eases (`power1..4`, `back.out(s)`, `expo.out`, `sine.inOut`, `none`) are emitted as their
   Bézier form where exact and otherwise **baked per-frame** (sampled at `fps`, linear keys) so parity
   is sub-pixel by construction.
3. **Text mutation over time** (every `KF.after` callback): one new primitive covers all of them —
   `canonical.text_steps` (§3.4). Typing, `stat` count-ups, `macro_ui`/`ui_native` input text,
   `prompt`/`blur_title` subs, results relabeling.
4. **Word masks** (`title` etc.): each word is a text element with a static `clip` rect (the mask box)
   and a `y` track — the mask line never moves, so a static clip + moving text is the exact effect.
5. **Assets**: `aes-comp` reads only files inside the scene folder (`picture::inside`). The lowerer
   copies screenshots, logo, clip frames and pre-cropped PNGs (`split`/`layers`/`spotlight` crops are
   baked to files with `PIL`, replacing `background-position` tricks) into `out_dir/scene/assets/`
   and references them relatively. `ui_native` node `crop: file://…` URIs are copied the same way.
   Fonts are not copied: `aes render --fonts keepframe/fonts` already reads the manifest
   (`docs/cli.md`, "Keepframe scenes").
6. **Events**: each template's `c.ev(...)` schedule ports verbatim to Python (same `t0 + local − lead`
   arithmetic as `runtime.js:527`), emitting `events.json` with the unchanged contract
   `{"t": s, "kind": whoosh|swoosh|pop|click|tick|type|riser|impact|shimmer|blip|glitch, "gain_db",
   "pan", "shot"}`. **No browser probe ever runs again for sound.**
7. **QC manifest** `launch_qc.json`: per text element `{id, shot, words, size_px, copy}` so `qc.py`
   can join `aes inspect` bboxes with design facts (§4).
8. **Transitions**: baked (§3.6). **Post**: grain amount/seed, vignette from theme.

Fail soft (CLAUDE.md §7): a template that cannot lower emits a `shot_unlowered` message and lowers a
plain title card in its place; `pipeline.py` keeps reporting codes.

### 3.3 Schema: `keepframe.scene/1` → `keepframe.scene/2`

Backwards compatible by the house rules (the "Code" section of CLAUDE.md: additive optional fields,
`exclude_if`, **scene/1 files render bit-identically**). Deliberate deviation, recorded per those same
rules: the schema string is bumped to `keepframe.scene/2` even though CLAUDE.md's Code section says
"Schema stays `keepframe.scene/1`" — `/1` remains accepted and renders bit-identically; `/2` only names
the extended field set below. `aes-comp` accepts both schema strings; new fields are all
`Option`/defaulted. Exact additions:

```jsonc
// scene level
{ "schema": "keepframe.scene/2", "size": [1920,1080], "fps": 30, "frames": 900,
  "background": {…}, "elements": […],
  "post": {                                  // optional; replaces page.html #fx
    "grain":   { "amount": 0.05, "seed": 1234567, "variants": 6, "blend": "overlay" },
    "vignette":{ "amount": 0.35 }
  },
  "motion_blur": {                           // optional; port of render.py's algorithm
    "shutter": 0.5, "max_samples": 16, "start_threshold": 0.002, "split_threshold": 0.004
  } }

// element level (Kind gains "svg")
{ "id": "s3-chip", "kind": "text|sprite|ui|3d|group|svg", "canonical": {…},
  "visible": [0, 89], "tracks": {…}, "z": {…},
  "filter":  { "blur": {"keys":[…]}, "brightness": {"keys":[…]}, "saturate": {"keys":[…]} },
  "shadow":  [ { "dx": 0, "dy": 46, "blur": 110, "spread": 0, "color": "#00000073",
                "inset": false, "opacity": 0.42 } ],          // Chromium box-shadow list
  "blend":   "normal|screen|overlay|multiply",
  "clip":    { "kind": "inset", "rect": [x,y,w,h], "round": 16 },        // static mask box
  "clip":    { "kind": "circle", "cx": 960, "cy": 540, "radius": {"keys":[…]} },  // iris
  "backdrop_blur": 20.0,                                          // px, before own content
  "svg":     { "view_box": [0,0,1920,1080], "paths": [
                 { "d": "M 412 190 L 811 240", "stroke": "#5b6cff", "stroke_width": 2.5,
                   "line_cap": "round", "fill": "none",
                   "dash": { "len": 438.2, "offset": {"keys":[…]} } } ] },
  "qc":      { "text": true, "words": 6, "size_px": 34.1 } }    // ignored by draw, read by inspect

// canonical gains
{ "canonical": { …,
  "text_steps": [ { "t": 12.0, "text": "Plan" }, { "t": 15.0, "text": "Planning" } ],
  "tracking":   { "keys": [ … ] } }      // letter-spacing as a track (blur_title)

// Prop gains: Tracking (above). No others: rot/skx cover rotationZ; rx/ry cover tilt.
```

`text_steps` uses `Track::step` semantics (hold last value at or before `f`) — it replaces every
`after.push` text mutation in the runtime in one field.

### 3.4 Rust additions in `crates/aes-comp/src/`

| Module | Addition |
|---|---|
| `scene.rs` | The schema/2 structs above (all optional; `/1` deserializes unchanged), validation mirrors `Element::check`, new diagnostic codes follow the `aes_ir::codes!` pattern (e.g. `COMP007 BAD_FILTER`, `COMP008 BAD_SVG`). |
| `draw.rs` | Pass order per element (below); `Look::Svg(Box<Svg>)`; post pass after the element loop. |
| `eval.rs` | `Prop::Tracking`; nothing else — `Place`, eases, `step` already cover launch motion. |
| `svg.rs` (new) | `Svg { paths }` → `vello_cpu` strokes. **No new dependency**: `kurbo::BezPath::from_svg` parses `d`; dashes via `Stroke` options with per-path `offset` from its track; circles/ellipses from the lowerer as arc paths. Upgrade path: `usvg`/`resvg` if arbitrary user SVG ever lands. |
| `picture.rs` | Reuse `blurred` for element/backdrop blur (same 3-box-pass as Chromium); add a small brightness/saturate per-pixel pass over an element's raster region. |
| `video.rs` | Unchanged — launch's `ui_clip` lowers to a frame-sequence of sprites (each visible 1 frame) which is exactly what `storyboard.params.clip.frames` already is; a real file with `canonical.video` remains available if ingest ever keeps the source clip. |

**Per-element compositing pass order** (`Stage::element` → new `element_pass`), matching Chromium:

1. `place` (existing Affine/Homography) — nothing before this changes.
2. Push clip layer when `clip` present (inset rect / rounded rect / circle from its radius track).
3. When `backdrop_blur`: render the current target region to a pixmap, blur it
   (`picture::blurred`-style box passes), paint it back clipped to the element rect — what
   `backdrop-filter` does under the element before its own background.
4. Draw `shadow` entries behind content: `blurred` shape fills, inset shadows clipped to the box.
5. Draw content (existing `Look` dispatch + new `Svg`).
6. Wrap 3–5 in `push_blend_layer` when `blend != normal` (`Mix::Screen` for the sweep/sheen,
   `Mix::Overlay` for grain; `peniko::BlendMode` is already in scope in `draw.rs`).
7. Element `filter` passes on the element's raster: blur (box passes), then brightness/saturate.
8. Pop layers; existing `columns`/glyph mask logic unchanged.

**Post pass** (once, after the element stack): grain — regenerate the launch page's exact LCG tiles
(`seed = 1234567`, `rnd = (seed·1103515245+12345) & 0x7fffffff`, 6 256×256 variants, variant =
`round(f) % 6`, half-res, `overlay` blend); vignette — radial gradient overlay. Both optional, both
seeded: identical output on every run and machine.

**Motion blur** (`Stage::play` or a `render.rs` wrapper): port `render.py::_worker` verbatim —
mid grab at `f`, ends at `f ± shutter/2`, `_changed` probe (absdiff > 12 levels on the /2 decimated
frame), adaptive bisection while `worst > split_threshold` up to `max_samples`, trapezoid weights.
Stats (`frames/samples/blurred`) reported through `--json` exactly as `render.json` does today, so
`result.json.render_stats` keeps its shape.

### 3.5 CLI (`crates/aes/src/render.rs`)

- `inspect` on a comp scene additionally reports each element's `qc` block and, for text elements, the
  effective `size_px` — one line in `inspect_comp`'s element map. Everything else exists
  (`--frames A..B`, `--json`, per-frame `at[].elements.{bbox, opacity}`).
- `render` gains `--shutter F` / `--samples N` overrides of the scene's `motion_blur` (defaults:
  the scene's). `--nvenc`, parallel `Stage::play`, `.mp4/.mov/folder` sinks, `.part` semantics all
  stay as `docs/cli.md` documents.
- `docs/cli.md` gains a "Launch scenes" note: schema `/2`, `post`, `motion_blur`, and that events/QC
  artifacts are the caller's (Python), not the engine's.

### 3.6 Transitions, baked

The runtime's `TRANS` decides *when* each shot section appears; the lowerer already knows both
timelines, so it bakes them as ordinary tracks on the shots' elements (no `Sequence`/`Transition`
struct, no new control flow in Rust — the cleaner of the two models the task proposed):

- `cut`: visibility boundary at `s.start`; a `tick` event.
- `fade/whip/zoom/slide`: opacity / `x|y ± span` / scale keys on the outgoing and incoming groups
  over `[s.start − td, s.start]`, eases as in `TRANS`.
- `iris`: the incoming group gets `clip {kind: circle, radius track 0→75%·diag}` over `2·td`.
- `panel`: one full-frame brand-colored sprite with `sx` keys, `visible` bounded.

### 3.7 Tier 3 modules in the lowerer

- **`ui_native`**: port `shots_ui.js`'s deterministic pipeline — region crop (`inter`/`union`),
  scale solve (`repSize` 20th percentile → `needed`, crop-to-focus fallback), safe-area-clamped
  camera push (`tBoxes` spread solver), the 6-candidate chip placement — to Python. Panels become
  rounded-rect sprites with `shadow`; texts become text elements with `text_steps` (typing) and
  per-row visible spans; the row highlight is a translucent rounded sprite. Acceptance is the
  Chromium parity gate on the Notion-style specs, not eyeballing.
- **`device3d`**: not rebuilt as geometry. The lid/base/sweep is a fixed piece of brand-tinted scenery;
  the lowerer pre-renders the laptop frame (one PNG per `(bg, primary)` pair, offline, from the
  current CSS) and lowers the shot as: tilted sprite pair (lid with screenshot, base) sharing one
  `ry/rx` entrance + the sweep as a `blend: screen` gradient sprite panned across. Parity gate
  decides if the approximation holds; fallback is a single pre-rendered sprite sequence.
  `shortcut: sweep/base parallax is approximated by 2 planes, upgrade to a real 3D model (aes `Model`)
  if a reference ever demands more.`
- **`layers`**: the board tilts as one tilted element (`rx/rot` tracks, `Place::Tilted`); crops lift
  as independent sprites whose z-lift lowers to scale+translate keys computed by projecting the
  shared perspective in Python (same Homography math as `eval.rs`, evaluated at lower time).

## 4. Audio, QC and verification parity

### 4.1 `audio.py` — unchanged, probe-free

The event contract is untouched (`{"t","kind","gain_db","pan","dur","intensity"}` plus the runtime's
`shot` tag, consumed only by QC). `lower.py` writes `events.json`; `pipeline.py` passes it straight to
`audio.mix` / `sounds.pick_for_events` / `beats` exactly as it passed `render()`'s probe result
(`pipeline.py:225–238`). The music-fit logic (`fit_music` on the last impact) reads the same list.
Zero Playwright, zero `__events`.

### 4.2 `qc.py` — `aes inspect` + a cheap render

- **Layout (`unsafe`, `small`, `overlap`, `short_read`)**: `aes inspect --frames 0..N --json` gives
  per-element `{bbox, opacity}` per frame without drawing anything; Python samples it at 0.25 s
  (every 7.5 frames at 30 fps). Join with `launch_qc.json` for `words`/`size_px`/`shot`:
  - `unsafe`: bbox outside the 4% margins, excluding elements the lowerer tagged as bleed
    (`.bleed`/`.winview`/`.plane` equivalents — the manifest carries the same exclusions
    `window.__qc` applies).
  - `small`: `size_px · 1080/min(W,H) < 22`.
  - `overlap`: pairwise bbox intersection > 25% of the smaller box, ancestors excluded (text elements
    are siblings in the lowered scene, so the DOM-containment test becomes a manifest `parent` tag).
  - `short_read`: dwell where opacity ≥ 0.9, against `max(1.2, 0.35/word)` (`ref_paced` honored from
    the manifest).
- **`dead_air`**: unchanged code path — half-size, every-2nd-frame `aes render --out qc_frames`
  (folder of PNGs), then the existing Canny check (`edge_frac 0.0015`, `min_s  0.15`, 1/3 resize).
  `qc.preview`'s compose→render→repair loop keeps its shape with `lower()` in place of `compose()`.
- **`repair()`** is untouched: it edits `storyboard.json`; the loop re-lowers, exactly as it re-composes
  today.

### 4.3 `verify.py` — unchanged, plus the parity harness

`verify_launch` already judges the *output video* (cv2 decode, dead-air std, LUFS/dBTP probe,
blueprint extraction, style distance, polarity arc, cadence gap, originality, brand grounding) —
none of it knows the renderer. It keeps working verbatim on the `aes` MP4.

The renderer swap gets its own gate, per CLAUDE.md §1/§3 (owner-of-truth table, one change per
comparison, artifacts in `docs/qa/`):

1. **Read + measure before IR**: contact sheets of the Chromium render of a fixed storyboard.
2. **Parity**: the same storyboard lowered and rendered by `aes`; per-frame mean L1, worst frame,
   residual sheet; events diffed exactly (`t` to the frame, `kind`, `gain_db`, `pan`).
3. **No thresholds fitted to the eval clips**: parity budgets are set on synthetic boards
   (`verify.make_synthetic_references` inputs), and the eval clips (`eval/clips/`) are only checked
   through the unchanged `verify.eval_launch` 2×2 discrimination gate.

## 5. Performance budget and GPU strategy

Workload: 1080p @ 30 fps, 20–35 s → 600–1,050 frames; typical shot 20–60 elements; transitions add
two live groups for ≤ 0.35 s.

| Cost driver | Estimate / budget | Notes |
|---|---|---|
| Base 2D frame (`vello_cpu`, 8 threads) | target ≤ 0.2 s/frame single-thread measured in PR-K1; ≤ 0.35 s accepted | text shaped once per element (`Text::set` at open), pictures mipmap-cached (`Picture::halves`), per-thread `Pen` |
| Motion blur multiplier | ~1.3× average (3 samples), ≤ 16× on whip frames | adaptive bisection skips still frames; grain is per-frame, not per-sample (sub-frames share the frame's tile, same as `drawGrain`) |
| `backdrop_blur` (prompt pbox) | 3 box passes over ~1320×700 | one element per shot; QC preview at half size pays 1/4 |
| DOF (`cards_dof`, `orbs`) | ≤ 7 blurred regions/frame ≤ 520×440 | blur windows are small; `blurred()` clips to the shape bbox |
| NVENC | `--nvenc` (existing `aes_media::nvenc()` probe, p6/hq/vbr cq 18 — same settings as `render.encode`) | CPU libx264 fallback identical to today |
| `kind: "3d"` | **unused by launch** — no GLB assets anywhere in the storyboard; `device3d` is CSS-3D, lowered to sprites | no `Gpu`, no tracer, no `--spp`; draft-spp tuning does not apply |
| Wall-clock budget | ≤ the Chromium path's 2–4 min for 30 s on the 4070 SUPER host (PR-K1 measures) | Chromium pays 0.043 s/grab (JPEG q95) per sample plus 8 browser workers' memory; `aes` pays full-quality raster but no grab, no GSAP seek, no DOM |

GPU strategy: **CPU-only rendering** (deterministic, machine-independent output, no driver variance —
`aes-comp`'s whole parity story) with NVENC for encode. A `wgpu`/`vello` GPU 2D pass is a possible
later acceleration *behind a flag*, accepted only if frame-identical to CPU (same acceptance as any
other change: synthetic round trip + parity gate, CLAUDE.md §3). Disk discipline (CLAUDE.md §5): the
lowered scene folder is deleted with the qc render after `pipeline.run` finishes.

## 6. Phased PR roadmap and license governance

Ordered, each PR independently green (fast suite `-m 'not browser and not gpu and not ocr'` plus the
named acceptance), one comparison per change.

### aesthetic++

| PR | Contents | Acceptance |
|---|---|---|
| **PR-A1** | Schema `/2` in `scene.rs` + draw-pass order in `draw.rs`: `filter`, `shadow`, `blend`, `clip` (inset/circle), `backdrop_blur`, `Prop::Tracking`, `canonical.text_steps` | every existing test green; scene/1 fixtures **bit-identical**; new `fixtures/comp` scenes for each primitive pass the Chromium pixel-diff tolerance |
| **PR-A2** | `svg.rs` + `Kind::Svg` (kurbo `from_svg`, dash-offset tracks, no new dependency) | spotlight-connector and network link fixtures diff vs Chromium; icon strokes match at 1× and 2× |
| **PR-A3** | Post pass (seeded grain variants, vignette) + `motion_blur` (adaptive supersampling, trapezoid weights, stats) | grain sequence byte-identical across runs/machines; whip-pan synthetic matches `render.py`'s blur within the parity tolerance; still frames cost exactly 1 sample |
| **PR-A4** | CLI: `inspect` emits `qc`/`size_px`; `render --shutter/--samples`; `docs/cli.md` launch note; diagnostic codes for the new fields | `inspect` JSON consumed by PR-K2's tests; `--json` stats shape documented and stable |
| **PR-A5** | Parity pack: golden scene/2 boards covering every Tier-1/2 feature, wired into `tests/chromium.rs`; version/negotiation doc | the pack is the regression suite Keepframe's lowerer is developed against |

### Keepframe

| PR | Contents | Acceptance |
|---|---|---|
| **PR-K1** | `launch/lower.py` skeleton + all Tier-1 templates + transitions (cut/fade/whip/zoom/slide/panel) + `events.json`/`launch_qc.json`; `render.py` gains `engine="aes"` (subprocess `aes render`, `--fonts keepframe/fonts`); storyboard→scene asset copying | fixed synthetic board: `aes` output vs Chromium output mean L1 under the docs/qa budget, events equal to the Chromium probe's, `render_stats` populated; unit tests in the fast suite |
| **PR-K2** | Tier-2 templates (blur_title, kinetic_sentence, prompt, ui_hero, ui_zoom, ui_clip, split, mobile, spotlight, orbit, network, cards_dof, macro_ui, orbs, grid_reveal) + `iris`; `qc.py` on `inspect` + half-size frames; `pipeline.py` wires audio to the lowerer's events | per-template parity sheet in `docs/qa/` (one template per comparison); `qc.preview/repair` loop behaves identically on a board with seeded defects |
| **PR-K3** | Tier-3: `ui_native` lowering (full `shots_ui.js` port incl. chip solver); `device3d` sprite approximation; `layers` projection lowering | parity gate on the Notion-style and hero-style specs; `ui_native` typing/results flows emit the same events as Chromium |
| **PR-K4** | Switch `pipeline.run` to the `aes` path (`--engine` keeps Chromium behind a flag for regression); delete the GSAP seek path from the default flow; docs; eval gate | `verify.eval_launch` 2×2 discrimination gate passes end-to-end on the `aes` path; disk rules applied; `launch-video-design.md` updated to the new pipeline table |

### License governance (MIT vs GPL-3.0-or-later)

`docs/cli.md`'s "License boundary" already states the position: starting `aes` as a process and
exchanging JSON/files keeps the programs separate works (FSF mere-aggregation reading); linking the
crates would make one GPL work. The migration is built to keep that boundary:

- **Recommended (status quo)**: Keepframe (MIT) shells out to the `aes` binary; scene folders, PNGs
  and MP4s cross. No Rust code is copied into Python; where Python must reproduce a behavior
  (box-blur reach, GSAP ease curves, perspective math), it reimplements documented, measured
  behavior — and the parity gate, not the code, is the proof. The CLAUDE.md commit and spec record
  that the blur/ease constants are behavior-matched.
- **Option B (only if embedding ever required)**: aesthetic++'s holder re-licenses `aes-comp` (or
  adds a linking exception) under MIT/Apache-2.0. That needs every contributor's assent and is a
  project-side decision; it buys nothing the subprocess does not already give, so it is explicitly
  *not* planned.
- **Never**: static linking or vendoring `aes-comp` sources into Keepframe; `device3d` pre-rendered
  sprites are generated offline by Keepframe's own pipeline from its own CSS, not extracted from
  aesthetic++ code.
