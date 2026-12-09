# What the literature says about getting automated motion graphics to professional quality (2026-12-09)

Retrieved with alphaXiv (motion graphics + LLM, product/ad video generation, VLM critique loops, music-synced editing);
the four papers below were opened and read. Others are listed as candidates only.

| Paper | What it shows | What Keepframe takes from it |
| --- | --- | --- |
| MotionGraphicsBench (Stanford/Figma, 2611.10592) | Deterministic, human-readable verification programs agree with human judges 93.3%, beating frontier VLM judges by 4.4–12.8 points; generated animations often miss poses, trajectories and the coordination of related events. Verification programs used as GRPO rewards raise pass@1 30.3% → 52.2%. | Judge motion with programs, not a VLM: `launch/qc.py` checks safe area, minimum type size, text collisions and dead air on the live page and the frames; the VLM only names and critiques. |
| ReelCodeBench (2611.36565) | Rebuild-then-edit of motion-graphics videos as HTML/SVG/Three.js code; motion and timing are the main bottleneck in both stages; scoring is a VLM rubric (layout, motion, timing, style, text) plus completion/keep/quality for edits. | Timing comes from measurement and the beat grid, never from the model; the rubric dimensions are a usable checklist for the read of each output. |
| ManimCode (2611.08294) | A render → review → revise loop with layout checks (overlaps, out-of-frame objects) and visual critique turns failing programs into finished videos (completed 19/117 → 107/117 in one system). | Keepframe's QC preview → repair → render loop; layout defects are reported per shot. |
| PRProducer (2612.05608) | Follows the professional editor workflow: collect assets, organise a nested sequence hierarchy, plan per asset its function, temporal placement, spatial layout, relations and effect behaviour, then execute tool calls and check the render after each insertion. | The storyboard should carry per-element intent (function, placement, relation), not only template names; next step for `story.py`. |

Candidates not yet read: MG-Gen (2504.02361, image → layered HTML motion graphics), AdSpark (2610.10047, product-centric ad video benchmark), AdProducer (2611.31466), CutAgent (2611.22418, creative planning + self-refinement for e-commerce ads), "Multimodal Judges Flag, Humans Decide" (2611.13178, review-and-edit for product video ads), CutClaw (2603.29664) and BEAT (2605.27067) for music-synchronised editing, Vision-Guided Iterative Refinement for Frontend Code (2604.05839).

Practice-side rules (studio craft, timing, typography, sound) are collected separately in `pro-craft.md`.
