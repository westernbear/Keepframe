# Launch story beats, object chains, one big component — design

Date: 2026-12-21 · Status: approved for planning ("그래", 2026-12-21) · Area: `keepframe/launch`

## Why

The evidence is a frame-by-frame read plus measurement of 15 studio reels against 4 Keepframe showcases. The inputs live in `eval/reels-test/`, which is never committed.

| Root cause (read + measured) | Evidence |
| --- | --- |
| One template per reference shot, with features cycled through widgets | `director.direct` loop; Loom board: `ux_search_filter` ×4, `ux_telemetry` ×4 in 16 shots |
| No object that lives across shots | Refs 01, 02, 13, 14 chain dot→Face ID→check, sphere→button→pill→check, Upload→Analyzing→doc. Ours: whip, fade, or rebuild |
| No narrative | Refs go problem → turn → use cases → payoff. Ours names features on widgets |
| Whole dashboards instead of one component, and no giant type | fg bbox 0.77 vs 0.50 (ref p75 exceeded); text-h max 0.10 vs 0.19 |
| Half the motion | mean frame diff 4.8 vs 9.5 |

Positional continuity (centroid jump at cuts) is already at reference level, so it is not a goal. Luminance (0.25 vs 0.48) is out of scope.

## What changes

### 1. Story beats decide content; the reference decides rhythm

New module `keepframe/launch/storyline.py`. It is pure: no I/O and no DOM.

- The reference's scaled shots (`_scale_shots`) become **slots**. A slot keeps its `dur_s`, `polarity`, `transition_in` and `motion`. Its `archetype` no longer chooses the template.
- Slots are assigned to beats in this order: `hook`, `turn`, `use`×k, `proof`?, `payoff`.
- Slot allotment, for n slots, F features and S = whether a stat exists:
  - n = 1 → `[payoff]`.
  - n = 2 → `[hook, payoff]`.
  - n = 3 → `[hook, use0/action, payoff]`.
  - n ≥ 4 → `hook`, `turn`, then the middle, then `payoff`:
    - middle = n − 3.
    - `proof` takes 1 slot if S and middle ≥ 4.
    - k = min(3, max(1, F), middle) use beats.
    - The middle is split evenly over the use beats; earlier uses take the remainder.
    - Each use beat is capped at 3 slots. Its stages run `action`, `statement`, `action`.
- Slots beyond the cap are **merged**. Repeatedly join the adjacent pair with the smallest summed `dur_s`; the merged slot keeps the first slot's transition and polarity. Total duration is unchanged.

Content per beat:

| Beat / stage | With user assets | Without |
| --- | --- | --- |
| hook | `kinetic_sentence`, `size:"huge"`, the problem lines (`hook_lines`) | same |
| turn | archetype `ui_showcase` (existing clip, native or image branch) | `kinetic_sentence` huge, `lines:[name]`, chain seed |
| use / action | archetype `ui_detail` while unused user assets remain | `ux_focus` (new, §3) for that feature |
| use / statement | `kinetic_sentence` huge, 1 line = the feature's outcome, chain icon | same |
| proof | archetype `stat_callout` (existing) | same |
| payoff | archetype `logo_lockup` (existing) | same |

Beats that resolve to an archetype reuse the existing branches of the director loop unchanged. This keeps user clips, images and logos in the film.

Storyboard additions (optional, new keys only):
- Each shot gets `beat` (`hook|turn|use|proof|payoff`), plus `use` (int) and `stage` on use beats.
- The board gets `"story": "beats"`.

`direct(..., story="beats")` is the default. `story="reference"` keeps today's loop for one release so before/after can be compared on identical inputs. It carries a `ponytail:` comment and is deleted after the A/B.

### 2. One object morphs across shots (`object_morph`)

- **Chain shots.** `turn` and `use` shots whose template is `ux_focus` or a chain-carrying `kinetic_sentence` get `chain = {"in": label, "out": label}`.
  - `ux_focus`: in = `label`, out = `after`.
  - Kinetic: both are `""`, because its accent icon is the object.
- **Continuity.** `plan_continuity(shots, size, beat_s)` sets `continuity.mode = "object_morph"` between two consecutive chain shots. It also sets:
  - `object = {"from_label", "to_label"}`, taken from prev.out and next.in.
  - `bridge_s = beat_s`, which is one musical beat (60 / bpm). It comes from tempo, not from fitting.
  - The incoming shot's `in` is forced to `"cut"`, because the morph is the transition.
- **Runtime.** `object_morph` reuses the `shared_morph` bridge card with three differences:
  - It is filled with `--primary`.
  - It carries a label that crossfades from `from_label` to `to_label`.
  - Its duration is exactly `bridge_s`, not `d × 1.15`.

  `computeSpans` treats `object_morph` like `shared_morph`.
- **Measured boxes.** `ux_focus` and the chain `kinetic_sentence` report them through two calls:
  - `c.shell(node)` for the entry box (existing).
  - `c.handoff(node)` for the exit box. This is new: it sets `meta.exitBox` from `measureBox(node)` and adds no cursor waypoint.

### 3. One big component (`ux_focus`) and hero type

`ux_focus` is a new template in `runtime/shots_focus.js`; `compose.py` already globs `shots_*.js`.
- It shows one control at about 56% of the short canvas side, centred, with no window chrome, no title and no rows.
- Below it is one `caption` line.
- The cursor clicks the control, and the control changes state.

`params` come from `build_ux_params("ux_focus", f, …)`. The `control` value follows from `classify_feature(f)`:

| feature kind | `control` | state change |
| --- | --- | --- |
| ux_workflow / ux_exploded_3d | `button` | label → `after` + check |
| ux_search_filter | `search` | `query` types in → `after` result chip |
| ux_toggle_sentence / ux_tactile_3d | `toggle` | off → on, `after` |
| ux_telemetry | `metric` | counts to `metric.value` |
| ux_notify_sync | `toast` | toast slides in with `after` |

Fields: `{control, label, after, caption, icon, query?, metric?}`.

Hero type means `kinetic_sentence` with `size:"huge"` on hook, turn and statement. That mode already exists (`shots_kinetic.js`); the director now always uses it there instead of gating it on `max_text_h_frac`.

Copy: `copy.SLOTS` and `copy.PURPOSE` gain `ux_focus`. A new `BEAT_PURPOSE` overrides the purpose of `hook`, `turn` and `statement` shots, for example: hook = "the problem the viewer has today; never the product name".

## Rules this keeps (CLAUDE.md)

- §3: no threshold is fitted to the eval or reference clips. The beat weights are structural (counts), and `bridge_s` comes from tempo.
- §3 acceptance:
  - unit and browser tests;
  - `keepframe eval-launch` (the synthetic 2×2 gate) still passes;
  - a before/after `prometrics` report on identical inputs (`story=reference` vs `beats`), saved to `docs/qa/`.
- §7: no new dependency. Fail soft: an unknown control falls back to `button`, and a failed `ux_focus` is caught by the existing `shot_failed` path. New fields are optional.

## Not in scope

- Global luminance or polarity changes.
- New 3D work.
- Deleting the `story="reference"` path. That happens after the A/B, in its own change.
- VLM roles.
