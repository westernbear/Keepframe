# Synthetic creation gate

Platform: Windows-11-10.0.26300-SP0 · Python 3.12.11 · **pass**

| Seed | Gates | Palette ΔE | Text overlap | Replaced | Logo |
|---|---|---|---|---|---|
| 1 | pass | 0.697 | 0.000 | 2 | yes |
| 2 | pass | 0.526 | 0.000 | 2 | yes |
| 3 | pass | 0.346 | 0.000 | 2 | yes |

## Gates

- **structure**: all structure flags true (fps, frames, counts, entrances)
- **timing**: ease_hist_l1 == duration_distance == stagger_distance == 0 and motion_mix_l1 < 1e-9
- **typography**: typography_match == 1.0
- **palette**: palette_distance < 8.0 (CIELAB ΔE; content swaps move small area weights)
- **originality**: originality_text_overlap < 0.2 (new copy must not reuse reference copy)
- **replacements**: report.replaced == len(plan.replacements)
- **logo**: report.logo_replaced is True
- **render**: every rendered frame has shape (H, W, 3)
