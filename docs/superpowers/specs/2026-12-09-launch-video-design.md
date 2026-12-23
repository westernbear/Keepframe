# Launch video: reference style + product info → finished SaaS launch video

Date: 2026-12-09 · Status: in progress (user request msg_11668565)

## Goal

A user gives a SaaS motion-graphics reference (launch / demo / product video), a prompt and a product URL. Keepframe
returns an MP4 that looks made by a motion-design team: the reference's pacing, palette logic, type treatment and
transition vocabulary, the user's product (copy, logo, colours, real UI screenshots), VFX (motion blur, camera moves,
depth, glow, grain) and a sound design pass (music bed, whooshes, UI clicks, pops, risers, impacts) using sounds we
either synthesise ourselves or that carry a commercial licence.

The existing pipeline (reference → editable `scene.json` → small edits) reconstructs one clip. A launch video for a
different product needs different structure, so this path **generates** a new composition in the reference's measured
style instead of retexting the reconstruction.

## Pipeline (`keepframe/launch/`)

| Step | Module | Output |
| --- | --- | --- |
| 1 product ingest | `ingest.py` | `product.json` + `assets/` (screenshots, logo) |
| 2 reference style | `style.py` | `style.json`: measured cuts, shot lengths, motion energy, palette, luminance, aspect |
| 3 storyboard | `story.py` | `storyboard.json`: shots (template, copy, params, duration), transitions, beat grid |
| 4 lower | `lower.py` (+ `lower_tier2.py`, `lower_tier3.py`) | `storyboard.json` → `keepframe.scene/2` folder (`scene.json`, `events.json`, `launch_qc.json`, assets) |
| 5 render + VFX | `render.py` → `aes` binary | frames with adaptive sub-frame motion blur, grain, vignette (scene/2 `post`); NVENC when present |
| 6 sound | `audio.py` | SFX spotted from the lowerer's event list, music bed, ducking, −14 LUFS |
| 7 evaluate | `evaluate.py` | style distance output↔reference, contact sheets, the read |

Render engine: `aes` (aesthetic-plusplus) is the only launch render engine (`pipeline.run(..., engine="aes")`;
CLI `keepframe launch --engine aes --aes-bin ...`; `auto`/unset also resolve to `aes`). The lowerer compiles
`storyboard.json` to `keepframe.scene/2` and `aes render` draws it browser-free; `aes inspect` supplies QC boxes;
`result.json` records `engine: "aes"`. The former Chromium/GSAP path (`compose.py` + `runtime/`) and the Lottie
render-plan backend were removed. See `docs/superpowers/specs/2026-12-22-aesthetic-plusplus-launch-migration.md`.

Numbers that describe the reference (timing, colours, sizes) come from `style.py` measurement; meaning (shot roles,
transition type, type treatment) from the read. LLMs write copy and pick templates; they never supply timing.

## Interfaces

`product.json`: `name, url, headline, subheadline, description, cta, features[{title, body}], colors{primary, accent,
background, text}, palette[hex], fonts{heading, body}, logo (path|null), screenshots[{path, kind: hero|full|section|mobile,
w, h}], source{field: dom|css|screenshot|prompt}`.

Events (composition → sound): `{"t": s, "kind": whoosh|swoosh|pop|click|tick|type|riser|impact|shimmer|blip|glitch,
"dur": s, "gain_db": float, "pan": -1..1}`. Because Keepframe writes the timeline, every SFX lands on an exact frame.

## Evaluation

- Style distance: the same `style.py` vector measured on output and reference (ASL, cut count/s, motion-energy
  profile, palette ΔE, luminance, fraction of time in motion).
- The read (CLAUDE.md §1): contact sheets of reference and output, written before looking at metrics.
- Render health: no blank frames, text inside safe area, audio peak ≤ −1 dBTP, loudness −14 ± 1 LUFS.
- No thresholds fitted to one reference.

## GPU (user, 2026-12-09)

Build and test on the local RTX 4070 SUPER: Chromium with GPU rasterisation, `h264_nvenc` encoding when available,
torch CUDA for the `gpu` test marker.
