# Evaluating style transfer in SaaS launch videos

The experimental unit is a reference video and an independent target brief. A
valid result uses the target's copy, brand assets, and product actions while
showing the reference's editing and audiovisual direction. This protocol
extends the [launch-video benchmark](saas-launch-video.md) with tests for
reference conditioning. The original benchmark keeps its initial thresholds.

## Freeze the evaluation inputs

Use professional reference families with different directing choices, such as
kinetic typography, UI-led product storytelling, and a restrained product
reveal. Freeze a complete clip or contiguous excerpt, its exact timecodes and
file hash, and permitted evaluation access before running generators. Keep
protected media out of the public repo. Use authorized clips or redistributable
procedural fixtures for public tests. Record the briefs, locale, accepted
claims, approved screen captures or structured UI, must-use strings, branding,
and the permitted asset catalog with hashes.

Disjoint production teams and brands form the held-out split. Keep alternate
edits and near-duplicate footage together in the same split. Do not tune
thresholds or repair candidates using results from the held-out split. XTen
and Nordwave serve as development cases.

## Cross the inputs and run controls

Run at least three reference families and three independent brands across a
balanced crossed matrix. Ensure compatibility of the brief and the reference
before enrollment, so that necessary differences in content remain possible.
Repeat conditions using a fixed set of generation seeds or fixed retry
budgets. Use the same standard web workflow, with identical input assets,
renderer, compute budget, and documented operator steps. Keep manual edits
out of the scored outputs.

| Comparison | Hold fixed | Expected evidence |
| --- | --- | --- |
| Change the reference | Brief, assets, seed | Output moves toward the new reference on its distinguishing axes. |
| Change the brief | Reference, seed | Copy, evidence, and branding update. The output retains the reference's directing choices. |
| Current workflow or conditioning ablation | Brief, assets, reference, budget | Correct conditioning improves style without degrading brief fidelity or delivery. |
| Substitute a wrong reference | Brief, assets, seed | Reviewers and the diagnostic recognize the difference. |
| Inject a defect | Otherwise qualified output | A known mistiming, wrong cue, missing CTA or wrong-brand remnant is rejected on its own axis. |

Use reference families as the analysis unit for uncertainty. Report per-cell
delivery, scores, wins, ties, losses and raw timestamps. If sample size
permits, bootstrap over reference/brand clusters. A nine-cell screening matrix
is a discovery tool. For a release-level parity claim, set a noninferiority
margin and size the evaluation using calibration variance before collecting a
separate holdout. Missing renders count as failed deliveries.

## Inspect the final video and audio

Annotate each reference from playback before viewing generated candidates.
Two reviewers reconcile the bounds for hook, demonstration and CTA, then
annotate semantic cuts, switch points and intended relationships between
sound and picture. Compare corresponding shot functions. Normalize time by
shot or section only where planned, and report raw timings as well. Never
infer a visible event from an editable keyframe without checking the render.

| Axis | Measurements and evidence |
| --- | --- |
| Cadence | Cut rate, shot duration distributions in seconds and as a share of runtime, and the ordered shot-function sequence. Annotate softer editorial boundaries by playback. |
| Typography and composition | Display/body size ratio, screen position, UI occupancy, dwell until readable, word-by-word versus phrase reveals, and hierarchy at annotated times. Use OCR for transcription and human checks for hierarchy and masking. |
| Motion and VFX | Track trajectory, image displacement, speed profile, ease, overshoot, transition type and duration. Inspect edge masks, compositing, continuity, and where the next action draws attention. |
| SFX and mix | Match action and sound semantics, compare cue density and use of negative space, measure onset/peak relative to the visible action, and listen for music masking. Use isolated stems to help locate effects. Inspect AAC audio in the delivered MP4. |
| Product accuracy | Approved brand, accurate UI and functionality, exact required copy and CTA, readable holds, and no reference residuals. Mark unverified imagery as illustrative during development. |

Run the independent video diagnostic on normalized constant-frame-rate
comparison files. It uses the existing cut candidate detector if independent
cut annotations are absent. An explicit empty cut list indicates a verified
single shot. For benchmark reporting, use reviewer-confirmed cuts from each
file, including the candidate.

```sh
python -m keepframe.verify.launch_style \
  --reference ref.mp4 --candidate result.mp4 \
  --reference-cuts 3.2 7.1 11.6 --candidate-cuts 3.3 7.0 11.8 \
  --out out/style-evidence.json
python -m pytest tests/test_launch_style_evidence.py
```

The CLI reports Wasserstein distances on shot durations and within-shot
texture-edge optical flow, alongside a cut-rate difference. These distances
are insensitive to ordering within the distributions. The ordered cadence
gap also compares how much runtime has elapsed at equal fractions of the
shot sequence, so early and late acceleration can differ. Optical flow varies
with visual texture and cannot judge easing, attention or compositing by
itself. The test fixture uses known annotations and calibrates two axes in
controlled motion. It neither validates automatic cut discovery nor measures
whether the generation service generalizes. Full MP4 decode with FFmpeg is
a separate delivery check.

## Blind comparison and delivery

Use independent reviewers with motion-design and sound-post experience.
Randomize anonymous candidate order and hold playback display and volume
constant. Show the style target, and share the brief for a dedicated content
pass. Start with normal playback, then use muted playback for motion and
audio-only or stems to inspect the mix. Ask which candidate better follows
the reference, which communicates the brief correctly, and whether either
matches the calibration example's production quality. Allow ties and require
timestamps for failures and important wins. Keep one professional calibration
example distinct from the style target, matched by shot purpose.

The proposed studio tier requires a weighted reviewer median of 4.5/5,
independent VFX, SFX and style medians of 4.5/5 each, product delivery and
technical finish medians of at least 4/5, and zero material defects. Suggested
weights are style 30%, product 20%, VFX 20%, SFX 20% and technical finish 10%.
In paired professional comparisons, calibrate a proposed tolerable quality
gap of 0.25/5 on VFX and SFX against expert repeatability before claiming
noninferiority. Record the median and reviewer spread. A small pilot can
reject poor candidates but cannot establish noninferiority.

Release gates include the output format and full decode, accurate product and
brand, adequate CTA dwell, no visible compositing or audio clipping defects,
and an editable scene. For discrete UI cues use a proposed tolerance of one
frame at 30 fps, and two for transitions around a documented intentional
offset. Semantic fit is a separate decision, including cases with correct
timing but an inappropriate effect. Record each SFX's creator, source,
license, asset hash, cue ID and permitted commercial editing and sync rights.
Missing license evidence blocks the deliverable. Keep reference audio and
footage available for comparison only.

## Research basis

- ASTRA uses blinded pairs to assess style, content, and preference
  separately. Its data is painterly still imagery. The protocol here adapts
  the study design to video. [ASTRA, Fig. 2 and §4](https://www.alphaxiv.org/abs/2610.10003)
- VISTA places style, content, motion tracks and aesthetics on separate axes.
  Its trajectory metric assumes preserved footage and object correspondence,
  so this benchmark compares shot-level descriptors across products.
  [VISTA, Table 1 and Fig. 7](https://www.alphaxiv.org/abs/2605.17312)
- MSAVBench uses whole-video, intra-shot, cross-shot and reference-level
  assessments and distinguishes audio onset offsets from visual quality.
  [MSAVBench, §3.4 and Fig. 3](https://www.alphaxiv.org/abs/2605.20183)
- AV-SyncBench probes temporal and semantic alignment independently. Its
  on-screen sources differ from designed UI Foley, which needs dedicated
  negative controls and listening. [AV-SyncBench, §3](https://www.alphaxiv.org/abs/2607.00726)
