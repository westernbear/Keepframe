# Pro-likeness of launch outputs (machine DESKTOP-T34U2TG (Windows 11), base commit 592ed6c + working tree (branch launch-story-chains), inputs: eval/studio-3d-showcases/demo-*/{product,blueprint.json}, refs eval/reels-test/clips (15 studio reels))

> **Run notes (2026-12-21).** A/B on identical inputs: each `eval/studio-3d-showcases/demo-*` `product/` + `blueprint.json`,
> rendered silent at the stored size, 30 fps, 4 samples, with `story="reference"` (`reference/*`) and `story="beats"`
> (`beats/*`). References are the **15 studio reels in `eval/reels-test/clips`**; the boilerplate below that says
> "8 reference films in `eval/refs/launch`" and points to `eval/launch/prometrics.json` is prometrics' fixed text, not this run.
> Numbers are after the final-review fixes (bridge cap, per-use feature, closing toast). The full JSON is `docs/qa/2026-12-21-story-chains.json`. This is a report, not a gate (CLAUDE.md §3).
>
> | | mean pro_distance | closer to the studio set on |
> | --- | --- | --- |
> | reference | 0.786 | dark-ko, cloudpulse-ko, vectorforge-en, loom-en |
> | beats | 0.818 | 1x1-ko, 9x16-en |
>
> The beats films hold hero lines longer (`text_dwell` up on every 16:9 film); that is the main cost in this metric.
> Synthetic gate (`keepframe eval-launch --out eval/eval-launch-beats`): PASS 2/2 (out_a 0.331 vs 0.785, out_b 0.365 vs 0.969),
> unchanged from before (`eval/launch-verify/gate`: PASS 2/2).

Distance to the distribution of the 8 reference films in `eval/refs/launch` (median/MAD robust z per feature, mean clipped |z| at 3). The **pro band** is each reference's distance to the other 7, so it says how far apart studio films are from each other. Lower is closer to the studio set.

Measured at 480 px wide, 10 fps sampling, on this machine. Per-feature numbers are in `eval/launch/prometrics.json`.

## Pro band (leave-one-out)

| min | p25 | median | p75 | max |
| --- | --- | --- | --- | --- |
| 0.480 | 0.783 | 0.945 | 1.070 | 1.624 |

## Our outputs

| output | pro_distance | vs band | worst features (|z|) |
| --- | --- | --- | --- |
| reference/demo-cloudpulse-1x1-ko | 0.657 | inside | cuts_per_s +2.5, motion_p90 +1.1, global_motion_share -1.0, edge_density -0.9, contrast_rms -0.9 |
| reference/demo-cloudpulse-dark-ko | 0.613 | inside | text_dwell +2.7, text_area +2.0, motion_p90 -1.2, scene_changes_per_s -1.0, moving_regions -0.8 |
| reference/demo-cloudpulse-ko | 0.546 | inside | motion_p90 -1.2, sat_mean +1.0, motion_p50 -0.9, moving_regions -0.7, global_motion_share -0.7 |
| reference/demo-vectorforge-9x16-en | 0.972 | inside | scene_changes_per_s -1.8, blur_ratio +1.8, motion_p90 -1.6, fill_std -1.4, edge_density -1.3 |
| reference/demo-vectorforge-en | 1.106 | upper band | text_dwell +3.4, asl_hard +2.3, static_frac +1.7, motion_p90 -1.5, sat_mean +1.2 |
| reference/demo-vectorforge-loom-en | 0.821 | inside | fill_mean +1.9, text_dwell +1.7, motion_p50 -1.2, moving_regions -1.1, motion_p90 -1.1 |
| beats/demo-cloudpulse-1x1-ko | 0.498 | inside | cuts_per_s +1.7, edge_density -1.3, motion_p90 -0.7, static_frac -0.7, moving_regions -0.7 |
| beats/demo-cloudpulse-dark-ko | 0.641 | inside | text_dwell +2.7, text_area +1.9, motion_p90 -1.3, scene_changes_per_s -1.1, moving_regions -0.9 |
| beats/demo-cloudpulse-ko | 0.800 | inside | blur_ratio +1.8, text_area +1.3, motion_p90 -1.1, sat_mean +1.1, edge_density -1.1 |
| beats/demo-vectorforge-9x16-en | 0.840 | inside | blur_ratio +1.8, motion_p90 -1.5, edge_density -1.4, contrast_rms -1.4, scene_changes_per_s -1.1 |
| beats/demo-vectorforge-en | 1.218 | upper band | text_dwell +5.1, asl_hard +2.3, static_frac +2.2, scene_changes_per_s -1.7, contrast_rms -1.5 |
| beats/demo-vectorforge-loom-en | 0.910 | inside | text_dwell +3.9, text_area +1.6, motion_p90 -1.5, moving_regions -1.2, fill_mean +1.1 |

## Features furthest from the pros

Reference median with its full range, our value and z, for the 3 current outputs (`eval/launch/pro`).

| output | feature | refs median [min–max] | ours | z |
| --- | --- | --- | --- | --- |

## Features outside the pro band (min–max of the 8 refs)

| output | feature | band | ours | z |
| --- | --- | --- | --- | --- |
| reference/demo-vectorforge-9x16-en | scene_changes_per_s | 0.1818–0.7453 | 0.0813 | -1.85 |
| reference/demo-vectorforge-9x16-en | motion_p90 | 0.02226–0.1698 | 0.01473 | -1.57 |
| reference/demo-vectorforge-9x16-en | fill_std | 0.0528–0.3156 | 0.0385 | -1.44 |
| reference/demo-vectorforge-9x16-en | cuts_per_s | 0.1081–1.304 | 0.0813 | -0.90 |
| reference/demo-vectorforge-en | asl_hard | 0.7318–6.675 | 9.75 | +2.34 |
| reference/demo-vectorforge-en | motion_p90 | 0.02226–0.1698 | 0.016 | -1.55 |
| reference/demo-vectorforge-en | cuts_per_s | 0.1081–1.304 | 0.0513 | -1.05 |
| reference/demo-vectorforge-loom-en | fill_mean | 0.0469–0.4142 | 0.4545 | +1.86 |
| beats/demo-vectorforge-9x16-en | motion_p90 | 0.02226–0.1698 | 0.0159 | -1.55 |
| beats/demo-vectorforge-9x16-en | cuts_per_s | 0.1081–1.304 | 0.0813 | -0.90 |
| beats/demo-vectorforge-en | text_dwell | 0.4–1.9 | 2.2 | +5.06 |
| beats/demo-vectorforge-en | asl_hard | 0.7318–6.675 | 9.75 | +2.34 |
| beats/demo-vectorforge-en | static_frac | 0–0.4359 | 0.4485 | +2.17 |
| beats/demo-vectorforge-en | scene_changes_per_s | 0.1818–0.7453 | 0.1026 | -1.74 |
| beats/demo-vectorforge-en | cuts_per_s | 0.1081–1.304 | 0.0513 | -1.05 |
| beats/demo-vectorforge-loom-en | motion_p90 | 0.02226–0.1698 | 0.01836 | -1.50 |

## References

| reference | LOO distance | duration s |
| --- | --- | --- |
| 01_Dg5CxsKSo3p | 0.680 | 34.0 |
| 02_Dg0inTsAvtr | 0.480 | 34.0 |
| 03_Dg12XiLxczt | 1.624 | 16.1 |
| 04_DaIq2aZTlln | 1.037 | 11.0 |
| 05_Dg50k6Rx-dA | 0.945 | 30.2 |
| 06_Dg42aeOTH1Z | 0.971 | 15.8 |
| 07_Dg5gyIANllN | 0.621 | 26.8 |
| 08_Ded5mkEMC_V | 0.758 | 18.5 |
| 09_Dg5hTGBMhea | 0.820 | 26.0 |
| 10_DfE_gkKJakB | 0.808 | 26.7 |
| 11_DekGW1-tCoi | 1.163 | 18.6 |
| 12_Dg8TqL2zGp- | 1.453 | 15.7 |
| 13_Dg91aYYSfeJ | 0.923 | 14.0 |
| 14_DgrHDhTAz50 | 1.055 | 11.2 |
| 15_DhBYa3dzcX8 | 1.085 | 18.8 |

## §1 read vs storyboard (beats films)

Read first from 1-frame-per-second contact sheets with burned-in source frame numbers (`demo-cloudpulse-ko`, `demo-vectorforge-loom-en`, `demo-vectorforge-9x16-en`), then compared with `storyboard.json`.

Read (cloudpulse-ko): blurred hook words (장애 · 배포 병목) → product dashboard (deploy check → 분산 트레이스) → huge "장애 감지 후" whose ✦ turns into a green object → one button (완료) → "마이크로서비스 지연 즉시 추적" → 실시간 알림 toast → "슬랙과 텔레그램 연동" → giant "3배" → logo lockup. No dashboards after the turn.

Read (loom-en): tilted product plane with one caption → one search field typing "Hybrid Retrieval" → huge "Combine dense semantic" → the same search on a blue ground → Live Sharding button → huge "Rebalance" → the same button → Edge Latency 0.0→1.8 ms counter → "Deliver 1.8ms P99" → the same counter on light ground → giant "10x" → logo.

| # | read | storyboard | owner of truth | verdict |
| --- | --- | --- | --- | --- |
| 1 | cloudpulse hook shows 2 lines (장애…, 배포 병목) | 3 lines, first "3배 빠른 배포와" (frames 0–27) | storyboard (1 s sampling skipped line 1) | read missed it; not a defect |
| 2 | cloudpulse turn = one dashboard (frames 90–180) | two shots: `ui_clip` turn (82–128) + `ui_interactive` use0/action (128–186) | read (structure) | the asset shot of use0 reads as part of the turn |
| 3 | use0's action shows 분산 트레이스, its statement and closing action are 자동 롤백 | same: `ui_detail` asset branch picks its own feature | read | **disagreement → fixed**: asset shots of a use beat now take that beat's feature (`test_asset_action_shows_its_use_beats_feature`) |
| 4 | button label already "완료" at frame 270 | `ux_focus` 자동 롤백, 1.0 s; click at 0.3 s | measurement | feature name is on screen ≈ 0.5 s: short reference slots leave little reading time; the bridge is now capped at 0.35× the shorter shot |
| 5 | loom: search, button and counter each appear twice | stages action/statement/action reuse the same control (s3/s5, s6/s8, s9/s11) | read | **disagreement → fixed**: the closing action is now a toast with the outcome (`test_closing_action_differs_from_opening_action`); loom s5/s8/s11 verified on frames 352–384, 800–878 |
| 6 | loom statement is one word "Rebalance" | `_first_phrase(body, 3, 22)` of "Rebalance multi-million embedding clusters" | storyboard | phrase cut to the char budget; meaning thinner than the body (deferred) |
| 7 | 9x16 hook lines read small | huge type fit to 540 px width | measurement (~28 px cap height) | deferred: split long huge lines in portrait |
