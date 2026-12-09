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
| pro/linear__linear_9x16 | 1.055 | inside | dead_frac +21.0, sat_mean +2.4, contrast_rms -1.9, text_dwell +1.9, motion_p90 -1.3 |
| pro/notion__figma | 1.215 | inside | dead_frac +7.8, cuts_per_s +3.7, sat_mean +2.9, global_motion_share -2.8, contrast_rms +1.8 |
| pro/raycast__raycast | 1.228 | inside | global_motion_share -8.0, sat_mean +3.6, contrast_rms -2.3, asl_hard +2.2, motion_p90 -1.7 |
| xp_read2/linearapp__figma | 0.928 | inside | dead_frac +27.4, sat_mean +4.2, global_motion_share -2.3, cuts_per_s +1.4, blur_ratio -1.4 |
| xp_read2/linearapp__linear | 0.855 | inside | dead_frac +33.1, sat_mean +2.1, global_motion_share -2.1, contrast_rms -1.9, motion_p90 -1.3 |
| xp_read2/linearapp__notionref | 0.775 | inside | global_motion_share -6.3, blur_ratio -1.8, static_frac +1.5, motion_p90 -1.5, moving_regions -1.0 |
| xp_read2/notion__figma | 1.148 | inside | dead_frac +4.8, cuts_per_s +3.7, global_motion_share -3.5, sat_mean +3.3, contrast_rms +2.1 |
| xp_read2/notion__linear | 1.152 | inside | dead_frac +33.1, contrast_rms +4.5, global_motion_share -3.7, sat_mean +2.9, text_dwell +1.9 |
| xp_read2/notion__notionref | 0.926 | inside | global_motion_share -6.2, text_dwell +2.0, blur_ratio -1.6, motion_p90 -1.4, static_frac +1.3 |

## Features furthest from the pros

Reference median with its full range, our value and z, for the 3 current outputs (`eval/launch/pro`).

| output | feature | refs median [min–max] | ours | z |
| --- | --- | --- | --- | --- |
| pro/linear__linear_9x16 | dead_frac | 0.0006 [0–0.0547] | 0.0193 | +21.02 |
| pro/linear__linear_9x16 | sat_mean | 0.076 [0.0043–0.229] | 0.3246 | +2.43 |
| pro/linear__linear_9x16 | contrast_rms | 0.1348 [0.0619–0.2508] | 0.0935 | -1.93 |
| pro/linear__linear_9x16 | text_dwell | 0.8 [0.4–1.75] | 1.65 | +1.91 |
| pro/linear__linear_9x16 | motion_p90 | 0.05731 [0.01272–0.1505] | 0.0204 | -1.26 |
| pro/linear__linear_9x16 | fill_mean | 0.2602 [0.0825–0.4242] | 0.0908 | -1.03 |
| pro/linear__linear_9x16 | global_motion_share | 0.2348 [0.0917–0.4107] | 0.2091 | -1.01 |
| pro/linear__linear_9x16 | static_frac | 0.3651 [0.1182–0.5907] | 0.5971 | +0.86 |
| pro/notion__figma | dead_frac | 0.0006 [0–0.0547] | 0.0075 | +7.76 |
| pro/notion__figma | cuts_per_s | 0.1055 [0–0.5549] | 0.4851 | +3.71 |
| pro/notion__figma | sat_mean | 0.076 [0.0043–0.229] | 0.3763 | +2.94 |
| pro/notion__figma | global_motion_share | 0.2348 [0.0917–0.4107] | 0.164 | -2.80 |
| pro/notion__figma | contrast_rms | 0.1348 [0.0619–0.2508] | 0.1725 | +1.76 |
| pro/notion__figma | motion_p90 | 0.05731 [0.01272–0.1505] | 0.1068 | +1.69 |
| pro/notion__figma | blur_ratio | 1.571 [0.3151–2] | 0.6529 | -1.44 |
| pro/notion__figma | scene_changes_per_s | 0.217 [0.0842–0.6535] | 0.4478 | +1.36 |
| pro/raycast__raycast | global_motion_share | 0.2348 [0.0917–0.4107] | 0.0317 | -8.03 |
| pro/raycast__raycast | sat_mean | 0.076 [0.0043–0.229] | 0.4477 | +3.64 |
| pro/raycast__raycast | contrast_rms | 0.1348 [0.0619–0.2508] | 0.0849 | -2.33 |
| pro/raycast__raycast | asl_hard | 8.287 [1.763–47.5] | 21.6 | +2.19 |
| pro/raycast__raycast | motion_p90 | 0.05731 [0.01272–0.1505] | 0.00913 | -1.65 |
| pro/raycast__raycast | palette90 | 8 [2–30.5] | 21 | +1.59 |
| pro/raycast__raycast | static_frac | 0.3651 [0.1182–0.5907] | 0.7488 | +1.41 |
| pro/raycast__raycast | moving_regions | 3.972 [0.378–7.067] | 0.442 | -1.09 |

## Features outside the pro band (min–max of the 8 refs)

| output | feature | band | ours | z |
| --- | --- | --- | --- | --- |
| pro/linear__linear_9x16 | sat_mean | 0.0043–0.229 | 0.3246 | +2.43 |
| pro/linear__linear_9x16 | static_frac | 0.1182–0.5907 | 0.5971 | +0.86 |
| pro/notion__figma | sat_mean | 0.0043–0.229 | 0.3763 | +2.94 |
| pro/raycast__raycast | global_motion_share | 0.0917–0.4107 | 0.0317 | -8.03 |
| pro/raycast__raycast | sat_mean | 0.0043–0.229 | 0.4477 | +3.64 |
| pro/raycast__raycast | motion_p90 | 0.01272–0.1505 | 0.00913 | -1.65 |
| pro/raycast__raycast | static_frac | 0.1182–0.5907 | 0.7488 | +1.41 |
| xp_read2/linearapp__figma | sat_mean | 0.0043–0.229 | 0.5005 | +4.15 |
| xp_read2/linearapp__linear | sat_mean | 0.0043–0.229 | 0.2932 | +2.12 |
| xp_read2/linearapp__linear | static_frac | 0.1182–0.5907 | 0.593 | +0.84 |
| xp_read2/linearapp__notionref | global_motion_share | 0.0917–0.4107 | 0.0758 | -6.29 |
| xp_read2/linearapp__notionref | static_frac | 0.1182–0.5907 | 0.7784 | +1.52 |
| xp_read2/linearapp__notionref | motion_p50 | 0.00087–0.02269 | 0.00044 | -0.74 |
| xp_read2/notion__figma | sat_mean | 0.0043–0.229 | 0.4097 | +3.26 |
| xp_read2/notion__linear | sat_mean | 0.0043–0.229 | 0.3677 | +2.85 |
| xp_read2/notion__notionref | global_motion_share | 0.0917–0.4107 | 0.0772 | -6.23 |
| xp_read2/notion__notionref | static_frac | 0.1182–0.5907 | 0.7113 | +1.28 |
| xp_read2/notion__notionref | motion_p50 | 0.00087–0.02269 | 0.00064 | -0.72 |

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
