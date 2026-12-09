# Evaluating reference-guided SaaS launch videos

The [style evaluation protocol](reference-style-evaluation.md) adds a crossed
reference and brief experiment with independent measurements of the delivered video.

The first target is an original 20–30 second, 16:9 launch video with a hook, one product demonstration, and a call to action. Inputs are a reference video and a target-brand brief. The brief can include typography, a palette, a logo, UI captures, and product claims with supporting facts. The render should carry over the reference's pacing, typography, composition, and transition vocabulary while using the target product's story and assets.

## Technical baseline

Run `bash scripts/check_launch_video.sh` on a fresh Linux worker with `uv` and access to install system packages. On a provisioned machine, set `KEEPFRAME_CHECK_PYTHON` to the path to a Python 3.12 interpreter with `.[dev,ocr]`, FFmpeg, and Playwright Chromium installed. The script checks analysis of a generated reference through the production pipeline, browser-to-MP4 rendering and motion sensitivity, and the native final-render API. It then runs seed 1 of the synthetic edit suite and emits gate counts plus `out/launch-check/metrics.json`. Existing failed quality gates are measurements to compare against. A failed smoke check aborts the run. Use a fresh output directory for any extra manual checks.

The earlier experiments recorded fragmented zoomed and kinetic headlines, missed logo and UI roles, and weak results for single-crop image-to-3D substitution. The real-clip A/B supported keeping the existing kf-script summary, with roughly 40% read overlap for both views. Those results motivate targeted grouping and new scene construction. See `docs/qa/round2/README.md` and `docs/qa/kfscript/ab-real.md` for the previous evaluation and its limits.

## Product quality review

Freeze an immutable manifest before comparing variants. Record the reference and brand-asset hashes, brief, must-use exact strings, requested output, and which cases are development or held out. Start with one development case and three held-out reference/brief pairs. The draft held-out set covers kinetic typography, a dashboard-led demo, and a minimal product reveal. Use authorized references with distinct editing styles and pair each with an unrelated fictional SaaS brand until the user supplies real inputs. Put at least one Korean brief in the set and keep the reference brand visibly identifiable for residual-brand checks.

Run the reference and brief through the current user workflow and each candidate with the same assets and user actions. Capture errors, human interventions, elapsed time, costs, output files, and renderer details. Report delivery rate out of all cases. A failed or missing output contributes zero to release readiness. In pairwise comparisons, report missing outputs separately and compare only valid pairs.

Have reviewers who did not author the candidate independently view the entire video at playback speed, with audio when specified. Give them the reference and brief, blind the system names, randomize candidate order, and have them cite timestamps for material defects. Use a human motion designer for the final verdict. Cross-lab model reviews are preliminary evidence.

Score each dimension on a 1–5 scale. A 1 means unusable, 3 means a coherent internal draft, 4 means client-ready with only minor polish, and 5 means comparable to the professional calibration examples. Freeze examples and anchors before scoring.

| Dimension | Weight | Evidence |
| --- | ---: | --- |
| Reference style | 30% | Pacing, typography behavior, compositions, motion curves and transitions |
| Product communication | 25% | Clear hook, a credible demonstration, accurate claims, readable CTA |
| Motion and visual finish | 30% | Hierarchy, legibility, easing, continuity, and typography precision |
| Brand and audio direction | 15% | Target brand consistency and appropriate audio or intentional silence per brief |

The primary metric is the fraction of held-out briefs that pass both the technical delivery gates and the quality review. A quality pass requires a median reviewer-weighted score of at least 4.0/5 and no dimension with a reviewer median below 3/5. The initial target is three valid renders and at least two quality passes on three held-out cases, with an increase in passes over the current workflow. Report counts and dimension scores with the metric. This small pilot supports choosing what to develop next. A commercial release decision needs broader coverage and human review.

## Delivery gates

- The standard workflow accepts the reference and brief, and delivers a playable, fully decodable 1920×1080 H.264 MP4 at 30 fps in the brief's 20–30 second duration window.
- Review the full video and cut boundaries for black or frozen frames, flicker, broken transitions, clipped text, or unreadable UI. Honor intentional pauses and black frames specified by the brief.
- The required copy and CTA match the brief. The featured UI, logo, assets, and factual claims belong to the target product. Review the frames for reference-brand remnants and visible copying of distinctive artwork.
- The render respects the brief's audio direction, with audible speech and no clipping when audio is requested. Retain the editable scene or render plan and record the generation configuration and asset provenance.
