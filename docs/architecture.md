# Architecture, Review & Limits

## Maker & Admin Routes

- The maker UI opens at `/library`, `/new`, `/review`, `/agent`, and `/demo`.
- When running `keepframe serve` without `--no-admin`, the `/admin` routes are enabled. Configure `KEEPFRAME_ADMIN_EMAIL` and `KEEPFRAME_ADMIN_PASSWORD`, or `KEEPFRAME_ADMIN_USERS` with comma-separated `email:password` pairs.
- The five admin pages share the English/Korean toggle (`Accept-Language` auto-detected on initial load). Entity values and timestamps stay verbatim. The admin queue combines seeded examples with live jobs from the running server; its status and GPU counts reflect those rows.
- CLI-generated project directories placed under the workspace appear in the library even without `meta.json`; the first metadata change creates that file. Analysis creates `overrides.json` without overwriting existing overrides, and frame-stage reruns reuse the recorded source range.

## SaaS launch: reference versus product evidence

Use `/launch` or `keepframe launch` to make a new product demo. Supply a reference for staging, and upload a short
recording of your own product as a demo asset. The reference's shot index, measured time range and motion/framing
measurements are separate from heuristic shot labels. They are style evidence, not evidence that your product behaves
the same way. The launch copy agent receives the bounded shot evidence without reference pixels, speech, text, or
local asset paths. It can only rewrite its allowlisted copy; when no model is available, the local board and copy still render.

The recording supplies the actual interaction. In the storyboard editor, select the recorded shot, trim it in **source
seconds**, and optionally describe the action and the resulting state as they appear in the recording. Mark when the
result first appears in the original recording if the caption should change before the clip ends, and set the last
frame's hold if the viewer needs more time. Those are human edit choices, not facts inferred from the reference.
The runtime measures each action/result caption's continuous reading time separately. The script does not invent a
pointer action or a successful outcome. An optional editor annotation marks a source action time and normalized
left, top, width and height. The director uses the actual before and result frames to protect the visible context,
sets a bounded result reading interval, and can carry the same annotated outcome into the close. The visual treatment
is an editor's attention cue over recorded pixels, not UI press feedback. A readable action outline prepares the
eye before a fast state change and disappears on the first observed outcome frame; no mouse or press is drawn.
When zoom would hide the protected content
or the source cannot be measured, the cut keeps the whole view and may only add a light focus marker. Technical
verification compares equal wide views so camera movement and outlines cannot be mistaken for actual state changes.
Agents can provide the same approved edits with `keepframe launch --demo-witness witness.json`, an object keyed by
uploaded clip ID. All times are in source seconds; no source-image paths are needed:
```json
{"clip_1":{"in_s":0,"out_s":4,"action":"Review access","outcome":"Access granted","outcome_at_s":2.2,
           "takeaway":"A clear access decision","focus":{"at_s":1.8,"rect":[0.5,0.4,0.3,0.12],
           "result_rect":[0.12,0.23,0.46,0.34],"related_result_rects":[[0.68,0.52,0.19,0.13]]}}}
```
The optional closing takeaway is separate from the visible outcome and requires a source timestamp. It is editorial
copy the editor approved, not a newly recognized feature. When the evidence shot precedes the close, the final held
frame carries over. The optional `focus.result_rect` is the region of the source that shows **both what changed and
which item changed**. If a separate native badge, affected item, or preview is part of the same outcome,
mark it in `focus.related_result_rects` (at most three normalized boxes). The editor checks the group together, and
keeps the whole source when a larger framing cannot retain the full group. An editor may additionally mark
`focus.control_group_rect` around the entire real option set, including the focused control. If the complete
controls and result jointly fit at a genuinely larger scale, that same source panel stays onscreen before the
action, at the state change, and into the closing proof. An intermediate step with distant, nonoverlapping controls
and results can instead show two separate views of the **same raw frame**, stacked or side by side. Both complete
regions must gain usable scale, or the renderer stays wide. The verifier requires the two panels to show the
same source frame at each sampled output time, then checks state changes in a single panel across time.
These bounds come from the editor's source-time plan; they do not attest that Keepframe recognized the UI's
meaning. If the complete before controls and after result belong to different pages of the same recording,
mark `focus.navigation: true` with both bounds. A marked step uses recorded pixel evidence to corroborate a
substantial change in the native interface before separating the before and after framing. It does not infer
which URL or feature was opened. The before controls remain protected while they exist; the final result can
then have its own framing without budgeting space for a control on the replaced page. If the recording
doesn't corroborate the change, the normal group protection remains.
The old page can also mark up to two original item/subject boxes in `focus.related_action_rects`.
When the complete control is far from its original subject, those two native views can be enlarged together
before navigation. They retire on the observed native page change, so geometry from the previous page is
never reused as evidence on the new page. The final encoded before and after views are compared to their
original source crops rather than counting a layout change as a product change.
When the next ordered cut already contains the same native result, the director can retire the
now-unneeded controls and track the shared panel into the next fixed frame. It only does so between adjacent
steps of the same recording, after checking the shared source pixels across the cut. The caption follows the
visible panel in that composition. The final MP4 must preserve the source aspect ratio, the protected result,
and its position both immediately before and immediately after the cut. Otherwise a visibly changing source
is not treated as a continuous surface. When a corroborated navigation leaves the same source companion
stable for the next witnessed action, the companion can enlarge near the end of the outgoing shot and
remain pinned through the cut. The previous readiness caption needs its own measured reading area; a
marked native readiness label needs its own full reading time, or this treatment falls back. Only the
supporting native control then appears at the next shot. The final encoded replay probes both sides
against the original and checks the new control aperture before counting the cut as continuous.
After proving the before/after in comparable views, the editor
can hold a larger crop and introduce the takeaway in a separate area. In a paired close, if the real visual
result can gain scale and the full previous control has been read, the director can preserve the exact seam
and move attention to the actual result. It will not retire a control region that still holds a required
native outcome. The rendered value crops and the before/after evidence remain unchanged; extra encoded
samples verify the closing move directly from the original recorded pixels. The approval text remains
the same, and a repeated exact brand prefix can be displayed only once as part of the lockup.
The whole changed screen remains readable before a single tracked
move into the detail. If the outgoing part of the recording still contains visible structure, it leaves as one
stationary surface, with the selected pixels held in place before the camera moves. A quiet periphery can use a
direct continuous crop. The original aspect ratio and protected result stay intact during either move, and the
exact same source rectangle stays visible until the end.
The director compares stacked and side-by-side fits, protects the selected pixels, and keeps the wide view if the
approved area is too small or cannot be enlarged safely. A full-context close keeps a separate safe area for the
approved brand and takeaway. The director compares stacked and side-by-side placements, budgets for the written
copy, and measures the rendered type before video capture. If the caption still won't fit at a readable size,
layout verification reports it instead of accepting clipped text. The final-file gate verifies the matching product surface
and reading time; it does not infer the UI's meaning. To require a specific visible word or value, add up to four
`focus.critical_text` entries per step: `{"phase":"outcome","text":"Approved","rect":[0.1,0.2,0.3,0.08]}`.
A label is tested once a matching phase and original source frame are observable. Action labels can be read
while the real affordance is presented; the near-interaction sample has a separate result so momentary
occlusion by a recorded pointer is not confused with the before-view. The audit first checks the
original evidence crop, then checks the matching product pixels in the final file at 320 pixels of display
width. A caption outside the source rectangle cannot count as proof. The scorecard and verification JSON return
readable, unreadable, cropped, or unverified labels with the reason. This is a strict optional check using existing
local English OCR; other languages or a missing OCR dependency need direct review. A pass is a sampled label check,
not a professional-quality or human readability verdict. A small but complete control-and-result group with
a marked outcome label can compete with larger arrangements. If additional approved proof is far away in the
same original frame, the director can hold a primary controls/status pane beside or above a second proof pane.
It only selects this layout when both grow and there is safe room for the closing copy. Both complete source
regions must stay aligned through the close, including in the exported MP4. For marked English native text,
the director can test a bounded set of balanced apertures with the original UI resampled to the review width
before rendering. Only an option that recovers a missed label, keeps all already legible labels, and does not
shrink the companion result can win. It checks the real state at onset and during the hold. Unknown OCR or
ties keep the existing layout; a matching annotation alone does not shorten the result reading budget.
The same bounded comparison can replace a technically complete but hard-to-read intermediate plate,
or propose a final pair from the native control and the primary visual result without requiring a third marked area.
Compact text views may occupy less of the canvas only when the actual source glyphs predict a strict reading gain
and no required control, result or proof label is lost. A `native_fit` forecast in the storyboard is only a
candidate reason. The final source-aligned H.264 review is still mandatory and can veto the edit.
An intermediate result with two or three distinct approved native values can also hold its complete
original evidence first, then show separate magnified crops of the literal values. Exact words in both
the first and later source result frames must locate to stable pixels. This inspection happens only
after the measured state change and an unchanged-view evidence sample. The final export checks each
crop against the original at two points and reads its true glyphs at 320 pixels; it cannot pass from
editorial captions, recreated labels, or a different product state. Uncertain OCR or insufficient space
keeps the existing complete view.
In a structured brief, `Title:` describes the video;
use `Product:` for a verified name. If no product name is available, the close can present the outcome without one.
`tighten_setup: true` is an editor-selected candidate for a shorter start: the director removes only a visually stable
recorded prefix, reserves time to read the action, and keeps the original approved in/out range in the board.
It retains the setup if real before-state changes appear, or if the evidence is unavailable.

The first recorded step can also carry approved opening copy, for example
`"opening":{"text":"Check the trim","at_s":0.48}`. It must be bound to the recorded before-state and is shown
only if the viewer can read both the reason to act and the action instruction before the actual interaction.
The opening is editorial copy and does not serve as proof of product functionality. The separately validated
native result can share reading time with the closing shot when the same complete proof is held continuously.
The ordinary caption minimum still applies when the exact outcome copy is not supported by a declared native label.

For a witnessed native scene, the director may sample a stable surround from two frames of the
original capture. The resulting editorial canvas uses that hue family and a contrasting ink color,
with no asset import or styling copied from a reference. A palette change may occur only at an
observed native navigation, and the last proof's palette can carry into the branded close. A short
approved reason can occupy genuine empty space above its original evidence; the existing caption
remains the fallback if the type or safe area won't fit. This treatment changes neither the source
timestamp nor the bounds of any native evidence. Motion verification and the 320-pixel proof
gate still take precedence over the presentation.

For a single recording that shows multiple connected actions, provide two to six explicit, nonoverlapping steps
under its clip id. Each step supplies the original in/out seconds, the action, the visible outcome and the first
observed result time. Only the last step may set a closing takeaway. Steps stay bound to the same recording and
appear separately in the review storyboard; a rerender cannot silently omit or reorder them. The planner can spend
the time needed to show the actual evidence rather than speed up the state change to hit an arbitrary duration.
Example:

```json
{"clip_1":{"steps":[
  {"in_s":0.2,"out_s":4.0,"action":"Choose a policy","outcome":"Policy saved","outcome_at_s":3.3},
  {"in_s":4.3,"out_s":8.0,"action":"Review the policy","outcome":"Preview shows the policy","outcome_at_s":7.1,
   "takeaway":"Review before sharing"}
]}}
```

Use `keepframe launch --demo-witness` or paste the same JSON into **Import a recording plan** on `/launch` and upload the
corresponding product video. Clip ids, times, and labels describe evidence already present in the product recording.
An imported plan is not sent to the copy-writing model. View the rendered storyboard and movie before reusing the edit.

A witnessed step can optionally distinguish three source events: `focus.at_s` is the annotated input, `intermediate_states` lists temporarily visible original UI, and `outcome_at_s` is the confirmed ready/result boundary. Each intermediate entry is `{"in_s": 2.10, "out_s": 2.30, "text": "Preparing report", "rect": [0.42, 0.28, 0.24, 0.05]}`; put at most three ordered, nonoverlapping intervals between the input and ready boundary. Keepframe may retain a real source frame inside each marked interval without adding to the clip frame budget. The `native_temporary_states` verification list reports separately if that original text was observed and readable in an exported frame. An observed or missing temporary state never certifies a completed result.

If the action and result belong to the same still-present native panel, `focus.host_panel` can specify `heading_text` (exact original text), `heading_rect` (normalized source), and `surface_rect` (normalized source for the related product surface). Supply a complete `control_group_rect`, a `result_rect`, and at least one original `critical_text` label in the action phase. Mark a separate result as nonoverlapping. For an update inside the original panel, mark the same native panel as the surface and result: either it fully contains the heading and control group together, or it is the separate native body below both. Partial ownership is not enough. The director verifies the heading and controls from the original before/after frames and may select a bounded, original-pixel reading aperture without replacing the complete panel. Review the final decoded 320px text and the original result pixels. For a small update, the verifier checks the changed regions rather than trusting an average over the mostly static panel. A relocated or replaced control should use witnessed navigation instead of insisting on a pinned layout. Cropped presentation does not recreate interface controls, edit pixels in the underlying app, or simulate the input.

Click rerender to apply the draft; the backend keeps the original
asset and evidence bound to that shot. A result caption with a marker is tied to a real sampled frame at or after its
source timestamp. It still describes the user's annotation, not an independently recognized product state.

For recording-only inputs, the normal launcher allocates time to the product and one close before borrowing stylistic
moves from the reference. `keepframe launch --demo-layout proof` opens on the product; `--demo-layout context` adds one
short orienting beat; `--demo-layout reference` retains the reference-shaped editor. Independent uploaded stills retain
the reference-shaped behavior in automatic mode. The storyboard records the chosen roles, candidate layouts and clips
that could not fit. If the recordings cannot fill the target without long repeated holds, the proof-first or
context-first edit is shorter and reports the requested and proposed lengths. It also works without a reference. Source audio is not reused by the recorded shot.

Verification distinguishes a referenced asset from a rendered recording. Chromium samples the actual recorded shot at multiple points
and across annotated action and result landmarks and checks that at least two distinct decoded source frames are visible, each covering at least 10% of the viewport.
The verifier also decodes the final MP4 and compares those crops with the renderer's corresponding frames, including
the pixels that changed. Frozen or replaced recordings and runtime template failures fail verification. This checks
presence and playback, not whether the claimed action is correct or the edit meets a professional creative brief.
When sound is selected, the verifier also checks the intended pre-mux mix against the final encoded audio, with a
50 ms alignment tolerance over the first minute. This catches encoding failures, silence, substituted audio and timing
shifts; it does not judge the music, event placement or mix as a creative choice. Review the actual MP4 too.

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
