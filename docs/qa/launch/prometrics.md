# Pro-likeness of launch outputs (2026-12-09)

Distance to the distribution of the 8 reference films in `eval/refs/launch` (median/MAD robust z per feature, mean clipped |z| at 3). The **pro band** is each reference's distance to the other 7, so it says how far apart studio films are from each other. Lower is closer to the studio set.

Measured at 480 px wide, 10 fps sampling, on this machine. Per-feature numbers are in `eval/launch/prometrics.json`.

## Pro band (leave-one-out)

| min | p25 | median | p75 | max |
| --- | --- | --- | --- | --- |
| 0.766 | 0.925 | 1.102 | 1.379 | 1.735 |

## Our outputs

| output | pro_distance | vs band | worst features (|z|) |
| --- | --- | --- | --- |
| pro/linear__linear_9x16 | 1.033 | inside | dead_frac +5.2, contrast_rms -2.3, sat_mean +2.2, text_dwell +1.6, global_motion_share +1.4 |
| pro/notion__figma | 1.039 | inside | contrast_rms +4.3, cuts_per_s +2.6, sat_mean +2.4, blur_ratio -2.1, global_motion_share +1.7 |
| pro/raycast__raycast | 1.173 | inside | text_dwell +4.2, global_motion_share -4.1, contrast_rms -2.9, sat_mean +2.3, motion_p90 -1.6 |
| xp_read2/linear__linear_9x16 | 1.055 | inside | dead_frac +21.0, sat_mean +2.4, contrast_rms -1.9, text_dwell +1.9, motion_p90 -1.3 |
| xp_read2/notion__figma | 1.215 | inside | dead_frac +7.8, cuts_per_s +3.7, sat_mean +2.9, global_motion_share -2.8, contrast_rms +1.8 |
| xp_read2/raycast__raycast | 1.228 | inside | global_motion_share -8.0, sat_mean +3.6, contrast_rms -2.3, asl_hard +2.2, motion_p90 -1.7 |

## Features furthest from the pros

Reference median with its full range, our value and z, for the 3 current outputs (`eval/launch/pro`).

| output | feature | refs median [min–max] | ours | z |
| --- | --- | --- | --- | --- |
| pro/linear__linear_9x16 | dead_frac | 0.0006 [0–0.0547] | 0.0052 | +5.17 |
| pro/linear__linear_9x16 | contrast_rms | 0.1348 [0.0619–0.2508] | 0.0855 | -2.30 |
| pro/linear__linear_9x16 | sat_mean | 0.076 [0.0043–0.229] | 0.3038 | +2.23 |
| pro/linear__linear_9x16 | text_dwell | 0.8 [0.4–1.75] | 1.5 | +1.57 |
| pro/linear__linear_9x16 | global_motion_share | 0.2348 [0.0917–0.4107] | 0.2694 | +1.37 |
| pro/linear__linear_9x16 | motion_p90 | 0.05731 [0.01272–0.1505] | 0.02063 | -1.26 |
| pro/linear__linear_9x16 | fill_std | 0.1723 [0.0831–0.2841] | 0.0424 | -1.16 |
| pro/linear__linear_9x16 | fill_mean | 0.2602 [0.0825–0.4242] | 0.0702 | -1.16 |
| pro/notion__figma | contrast_rms | 0.1348 [0.0619–0.2508] | 0.2262 | +4.26 |
| pro/notion__figma | cuts_per_s | 0.1055 [0–0.5549] | 0.3673 | +2.56 |
| pro/notion__figma | sat_mean | 0.076 [0.0043–0.229] | 0.3187 | +2.37 |
| pro/notion__figma | blur_ratio | 1.571 [0.3151–2] | 0.2088 | -2.14 |
| pro/notion__figma | global_motion_share | 0.2348 [0.0917–0.4107] | 0.2776 | +1.70 |
| pro/notion__figma | text_dwell | 0.8 [0.4–1.75] | 1.4 | +1.35 |
| pro/notion__figma | asl_hard | 8.287 [1.763–47.5] | 2.45 | -0.96 |
| pro/notion__figma | scene_changes_per_s | 0.217 [0.0842–0.6535] | 0.3673 | +0.89 |
| pro/raycast__raycast | text_dwell | 0.8 [0.4–1.75] | 2.65 | +4.16 |
| pro/raycast__raycast | global_motion_share | 0.2348 [0.0917–0.4107] | 0.1313 | -4.09 |
| pro/raycast__raycast | contrast_rms | 0.1348 [0.0619–0.2508] | 0.0731 | -2.88 |
| pro/raycast__raycast | sat_mean | 0.076 [0.0043–0.229] | 0.3088 | +2.28 |
| pro/raycast__raycast | motion_p90 | 0.05731 [0.01272–0.1505] | 0.01052 | -1.60 |
| pro/raycast__raycast | blur_ratio | 1.571 [0.3151–2] | 0.694 | -1.38 |
| pro/raycast__raycast | moving_regions | 3.972 [0.378–7.067] | 0.688 | -1.01 |
| pro/raycast__raycast | edge_density | 0.02707 [0.01747–0.05218] | 0.01531 | -0.94 |

## Features outside the pro band (min–max of the 8 refs)

| output | feature | band | ours | z |
| --- | --- | --- | --- | --- |
| pro/linear__linear_9x16 | sat_mean | 0.0043–0.229 | 0.3038 | +2.23 |
| pro/linear__linear_9x16 | fill_std | 0.0831–0.2841 | 0.0424 | -1.16 |
| pro/linear__linear_9x16 | fill_mean | 0.0825–0.4242 | 0.0702 | -1.16 |
| pro/notion__figma | sat_mean | 0.0043–0.229 | 0.3187 | +2.37 |
| pro/notion__figma | blur_ratio | 0.3151–2 | 0.2088 | -2.14 |
| pro/raycast__raycast | text_dwell | 0.4–1.75 | 2.65 | +4.16 |
| pro/raycast__raycast | sat_mean | 0.0043–0.229 | 0.3088 | +2.28 |
| pro/raycast__raycast | motion_p90 | 0.01272–0.1505 | 0.01052 | -1.60 |
| pro/raycast__raycast | edge_density | 0.01747–0.05218 | 0.01531 | -0.94 |
| pro/raycast__raycast | static_frac | 0.1182–0.5907 | 0.6089 | +0.90 |
| xp_read2/linear__linear_9x16 | sat_mean | 0.0043–0.229 | 0.3246 | +2.43 |
| xp_read2/linear__linear_9x16 | static_frac | 0.1182–0.5907 | 0.5971 | +0.86 |
| xp_read2/notion__figma | sat_mean | 0.0043–0.229 | 0.3763 | +2.94 |
| xp_read2/raycast__raycast | global_motion_share | 0.0917–0.4107 | 0.0317 | -8.03 |
| xp_read2/raycast__raycast | sat_mean | 0.0043–0.229 | 0.4477 | +3.64 |
| xp_read2/raycast__raycast | motion_p90 | 0.01272–0.1505 | 0.00913 | -1.65 |
| xp_read2/raycast__raycast | static_frac | 0.1182–0.5907 | 0.7488 | +1.41 |

## References

| reference | LOO distance | duration s |
| --- | --- | --- |
| figma-config25 | 1.735 | 81.1 |
| framer-f1-v | 1.224 | 31.4 |
| framer-thats | 0.979 | 37.5 |
| linear-agent | 0.766 | 54.9 |
| notion-agents-v | 1.529 | 67.0 |
| notion-agents | 0.962 | 90.0 |
| raycast-2026 | 0.815 | 38.6 |
| vercel-v0 | 1.329 | 47.5 |
