# Launch Story Beats, Object Chains, One Big Component — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Launch films tell problem → turn → use cases → payoff with one object morphing across shots and one large UI component per use case, while the reference supplies only rhythm.

**Architecture:**
- A pure planner (`storyline.py`) maps the reference's scaled shots ("slots") to story beats.
- `director.direct` turns each beat into a template. Asset beats reuse the existing archetype branches.
- `plan_continuity` links chain shots with a new `object_morph` mode, which the runtime draws with the existing `#bridge` card plus a label.
- A new runtime template `ux_focus` shows one big control.

**Tech Stack:** Python 3.12, GSAP runtime in headless Chromium (Playwright), pytest.

**Spec:** `docs/superpowers/specs/2026-12-21-launch-story-chains-design.md`

## Global Constraints

- No new Python dependency.
- Storyboard keys are optional additions only: `beat`, `use`, `stage`, `chain`, `continuity.object`, board `story`.
- No threshold fitted to eval or reference clips. `bridge_s` = 60 / bpm; slot counts are structural.
- Fail soft: unknown `control` → `button`. A template exception goes through the existing `shot_failed` message.
- Never commit `eval/`, `*.mp4` outside `docs/assets/`, `uv.lock`, or `graphify-out/`.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Ask the user before each commit or push (global rule).
- On Windows, run pytest with `PYTHONUTF8=1` and `.venv/Scripts/python.exe`.
- Browser tests are marked `@pytest.mark.browser`.

## Review Focus

1. **Product with no features** (`n_feats=0`): still one use beat, never an empty film. Covered in Task 1.
2. **Short reference** (1–3 slots, including the director's synthetic 3-slot fallback): beats in the spec's fixed order, no `turn` at n = 3. Covered in Tasks 1 and 5.
3. **Rapid reference with few features** (15 slots, 2 features): slots merge and total duration is unchanged to 1e-6. Covered in Task 1.
4. **Long Korean labels at 9:16**: `ux_focus` and the bridge label stay QC-clean (no `small`, `overlap` or `unsafe`). Covered in Tasks 3 and 4, which run at 540×960 with a 22-char Korean label.
5. **Asset shot between chain shots**: a `ui_detail` shot breaks the chain, so continuity falls back to the existing modes and `object_morph` never points at a non-chain shot. Covered in Task 5.

---

### Task 1: Story planner (`storyline.py`)

**Files:**
- Create: `keepframe/launch/storyline.py`
- Test: `tests/test_launch_storyline.py`

**Interfaces:**
- Produces: `allot(n_slots: int, n_feats: int, has_stat: bool) -> list[dict]`. Each dict is `{"beat": str, "use": int | None, "stage": "action" | "statement" | None}`, ordered. Its length is ≤ `n_slots` (shorter when the 3-per-use cap bites).
- Produces: `merge_slots(slots: list[dict], n: int) -> list[dict]`. It returns a new list of length `min(n, len(slots))`. It repeatedly merges the adjacent pair with the smallest summed `dur_s`; the result keeps the first slot's keys and sums `dur_s`. The input is not mutated.

- [ ] **Step 1: Write the failing tests**

```python
from keepframe.launch.storyline import allot, merge_slots

def beats(rows): return [(r["beat"], r["use"], r["stage"]) for r in rows]

def test_allot_small_counts():
    assert beats(allot(1, 3, True)) == [("payoff", None, None)]
    assert beats(allot(2, 3, True)) == [("hook", None, None), ("payoff", None, None)]
    assert beats(allot(3, 3, True)) == [("hook", None, None), ("use", 0, "action"), ("payoff", None, None)]

def test_allot_four_slots_no_proof():
    assert [r["beat"] for r in allot(4, 3, True)] == ["hook", "turn", "use", "payoff"]

def test_allot_ten_slots_three_uses_and_proof():
    rows = allot(10, 4, True)
    assert [r["beat"] for r in rows] == ["hook", "turn", "use", "use", "use", "use", "use", "use", "proof", "payoff"]
    assert [(r["use"], r["stage"]) for r in rows if r["beat"] == "use"] == [
        (0, "action"), (0, "statement"), (1, "action"), (1, "statement"), (2, "action"), (2, "statement")]

def test_allot_zero_features_still_one_use():
    assert [r["beat"] for r in allot(5, 0, False)] == ["hook", "turn", "use", "use", "payoff"]

def test_allot_caps_three_per_use():
    rows = allot(15, 2, False)          # middle 12, k=2, cap 3 each
    assert len(rows) == 3 + 6
    assert [r["stage"] for r in rows if r["use"] == 0] == ["action", "statement", "action"]

def test_merge_keeps_total_and_first_keys():
    slots = [{"dur_s": d, "polarity": p} for d, p in [(1.0, "a"), (0.3, "b"), (0.4, "c"), (2.0, "d")]]
    out = merge_slots(slots, 3)
    assert [s["polarity"] for s in out] == ["a", "b", "d"]
    assert abs(sum(s["dur_s"] for s in out) - 3.7) < 1e-6
    assert slots[1]["dur_s"] == 0.3
```

- [ ] **Step 2: Run the tests to confirm they fail**

Run: `PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest tests/test_launch_storyline.py -q`
Expected: FAIL, `ModuleNotFoundError: keepframe.launch.storyline`.

- [ ] **Step 3: Implement `allot` and `merge_slots`**

Follow the allotment rules in spec §1 exactly. The order is hook, turn, use beats, proof, payoff. Use stages cycle over `("action", "statement", "action")`.

- [ ] **Step 4: Run the tests to confirm they pass**

Run the same command. Expected: 6 passed.

- [ ] **Step 5: Commit** `feat(launch): story beat allotment over reference slots`

---

### Task 2: `ux_focus` params and beat-aware copy

**Files:**
- Modify: `keepframe/launch/uxsim.py` (add a branch to `build_ux_params`).
- Modify: `keepframe/launch/copy.py`: `SLOTS`, `PURPOSE`, a new `BEAT_PURPOSE`, and its use in `request()`.
- Test: `tests/test_launch_storyline.py`, appended.

**Interfaces:**
- Produces: `build_ux_params("ux_focus", f, feats, product, stats, lang=..., feat_idx=...)` returns:
  - `control`, from `classify_feature(f)` via the spec §3 table; unknown → `"button"`;
  - `label` (≤ 22 chars), `after` (≤ 18), `caption` (≤ 44), `icon`;
  - `query` only for `search`; `metric` only for `metric`, and only when a stat exists, else control `button`.
- Produces: `copy.SLOTS["ux_focus"] = {"label": 22, "after": 18, "caption": 44, "query": 32}`.
- Produces: `copy.BEAT_PURPOSE: dict[str, str]` with keys `hook`, `turn`, `statement`. In `request()`, the purpose is looked up as `BEAT_PURPOSE.get(s.get("stage") or s.get("beat"))`, then `PURPOSE.get(template)`.

- [ ] **Step 1: Write the failing tests**

```python
from keepframe.launch.uxsim import build_ux_params
from keepframe.launch import copy as kcopy

PRODUCT = {"name": "VectorForge", "headline": "Search faster", "language": "en"}

def test_ux_focus_controls_follow_feature_kind():
    search = {"title": "Hybrid Retrieval", "body": "Search dense vectors with BM25 filters"}
    alert = {"title": "Instant Alerts", "body": "Notify Slack channels in real time"}
    p = build_ux_params("ux_focus", search, [search, alert], PRODUCT, [], lang="en", feat_idx=0)
    assert p["control"] == "search" and p["query"] and len(p["label"]) <= 22
    q = build_ux_params("ux_focus", alert, [search, alert], PRODUCT, [], lang="en", feat_idx=1)
    assert q["control"] == "toast" and q["after"]

def test_ux_focus_metric_without_stat_falls_back_to_button():
    f = {"title": "Edge Latency", "body": "Trace p99 latency per region"}
    p = build_ux_params("ux_focus", f, [f], PRODUCT, [], lang="en", feat_idx=0)
    assert p["control"] in {"metric", "button"} and ("metric" in p) == (p["control"] == "metric")

def test_copy_request_uses_beat_purpose():
    board = {"theme": {"lang": "en"}, "shots": [
        {"id": "s1", "template": "kinetic_sentence", "beat": "hook", "dur": 2.0, "params": {"lines": ["a"]}},
        {"id": "s2", "template": "ux_focus", "beat": "use", "stage": "action", "dur": 2.0, "params": {"label": "Run"}}]}
    user = kcopy.request(board, PRODUCT)[1]["content"]
    assert kcopy.BEAT_PURPOSE["hook"] in user and kcopy.PURPOSE["ux_focus"] in user
```

- [ ] **Step 2: Run the tests to confirm they fail**

Run: `PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest tests/test_launch_storyline.py -q`
Expected: the 3 new tests FAIL. `build_ux_params` falls through to its toggle default, and `BEAT_PURPOSE` is missing.

- [ ] **Step 3: Implement**

- Add a `kind == "ux_focus"` branch in `build_ux_params` before the toggle fallback. Reuse `_clean_phrase` for lengths.
- `after` comes from a small per-control word list in the product language. For example, button → "Done"/"완료" and toggle → "On"/"켜짐".
- Extend `copy.SLOTS` and `copy.PURPOSE`, add `BEAT_PURPOSE`, and switch the purpose lookup in `request()`.

- [ ] **Step 4: Run the tests to confirm they pass**

Run the same command. Expected: 9 passed.

- [ ] **Step 5: Commit** `feat(launch): ux_focus params and beat-aware copy purposes`

---

### Task 3: Runtime `ux_focus`, `c.handoff`, kinetic chain icon

**Files:**
- Create: `keepframe/launch/runtime/shots_focus.js`
- Modify: `keepframe/launch/runtime/runtime.js` (add `handoff` to the `c` object in `KF.build`).
- Modify: `keepframe/launch/runtime/shots_kinetic.js`: when `p.chain` is set and huge-mode `accent` exists, call `c.shell(accent, accentRadius)` and `c.handoff(accent)`.
- Test: `tests/test_launch_ux_continuity.py`, a new browser test.

**Interfaces:**
- Consumes: the Task 2 params shape.
- Produces: `KF.SHOTS.ux_focus(root, p, c)`.
  - It calls `c.shell(controlEl, radius)` before any transform.
  - It calls `c.way({node: controlEl, t: ≈0.35·dur, action: "click"})`.
  - It calls `c.handoff(controlEl)` after the state change.
  - The control's short side is about `0.56 × min(W, H)`.
- Produces: `c.handoff(node)` sets `meta.exitBox = measureBox(node)` and `meta.exitAnchor` to its centre. It adds no waypoint.
- Produces: the shot parameter `params.chain: true` on `kinetic_sentence`, which enables the shell and handoff above.

- [ ] **Step 1: Write the failing browser test**

The test is `test_ux_focus_controls_render_qc_clean`, parametrized over `(960,540), (540,540), (540,960)`.

- The board holds 5 `ux_focus` shots of 2.0 s each, one per control: `button`, `search`, `toggle`, `metric`, `toast`. The labels are Korean, and one is a 22-char label.
- It reuses the page-building and `_open` path of `test_all_ux_and_restored_templates_render_qc_clean_with_continuous_cursor`.

Assertions:
- `window.__messages` has no `unknown_template` and no `shot_failed`.
- `__qc()` reports no `overlap`, `unsafe` or `small` at each shot's 70% frame.
- At 70% of each shot, the `.fx-control` element's bounding-box short side is ≥ `0.40 × min(W, H)`.

- [ ] **Step 2: Run it to confirm it fails**

Run: `PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest tests/test_launch_ux_continuity.py -m browser -k ux_focus -q`
Expected: FAIL with an `unknown_template` message.

- [ ] **Step 3: Implement**

`shots_focus.js` follows the `shots_ux.js` contract: deterministic under `__seek`, CSS units from `--U`, and a portrait size branch. The control class is `fx-control`. Its state changes per control:

| control | state change |
| --- | --- |
| button | label → `after` plus check icon |
| search | `query` typed per character, then an `after` chip |
| toggle | knob slides and fill switches to `--primary` |
| metric | counter tween to `metric.value` |
| toast | card slides up with `after` |

The `caption` sits under the control.

- [ ] **Step 4: Run it to confirm it passes**

Run the same command. Expected: 3 passed.

- [ ] **Step 5: Commit** `feat(launch): ux_focus single-component template and handoff boxes`

---

### Task 4: Runtime `object_morph` transition

**Files:**
- Modify: `keepframe/launch/runtime/runtime.js`:
  - in `computeSpans`, treat `object_morph` like `shared_morph`;
  - in `scheduleTransition`, give `object_morph` its own branch next to `shared_morph`;
  - add CSS for `.bridge-obj`.
- Test: `tests/test_launch_ux_continuity.py`, a new browser test.

**Interfaces:**
- Consumes: `continuity = {"mode": "object_morph", "anchor", "bridge_s", "object": {"from_label", "to_label"}, "cursor_handoff"}` on the incoming shot, with `in: "cut"`. Also consumes `prevMeta.exitBox` and `currMeta.entryBox` from Task 3, and falls back to `from_box`/`to_box` as today.
- Produces: the bridge card element has class `bridge-card bridge-obj`, a `--primary` fill, and two spans: `.bo-from` and `.bo-to`.
  - Box, radius and label crossfade run over exactly `bridge_s`, starting at `tmeta.tStart`.
  - The card is hidden by `tStart + bridge_s + 1/fps`.
  - The outgoing section fades out under the card in the first half, and the incoming section fades in during the second half.

- [ ] **Step 1: Write the failing browser test**

The test is `test_object_morph_bridges_exit_to_entry_with_label`, parametrized over the 3 sizes. The board is a chain of 3 shots, built by hand:
- `kinetic_sentence` (huge, `chain: true`, 1 line);
- `ux_focus` button;
- `ux_focus` toast.

Shots 2 and 3 carry `object_morph` with `bridge_s = 0.5`.

Assertions:
- At `tStart + 0.25 s`, `.bridge-obj` is visible with opacity > 0.5.
- Its centre lies on the segment between the outgoing exit-box centre and the incoming entry-box centre, within 12% of W. Read both centres from the DOM at the boundary frames.
- At `tStart + 0.45 s`, `.bo-to` has opacity > `.bo-from` opacity, and its text equals `to_label`.
- At `tStart + 0.6 s`, `.bridge-obj` is hidden.
- `__qc()` reports no `cursor_jump` at any of these frames.

- [ ] **Step 2: Run it to confirm it fails**

Run: `PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest tests/test_launch_ux_continuity.py -m browser -k object_morph -q`
Expected: FAIL, because no `.bridge-obj` element exists.

- [ ] **Step 3: Implement the branch, the spans change and the CSS**

- [ ] **Step 4: Run it to confirm it passes, then rerun the whole file with `-m browser`**

Expected: all browser tests in the file pass, including the existing ones at 3 sizes.

- [ ] **Step 5: Commit** `feat(launch): object_morph bridge carries one object across shots`

---

### Task 5: Director wiring (`story="beats"`) and chain continuity

**Files:**
- Modify: `keepframe/launch/director.py`:
  - `direct` gains a `story` keyword;
  - add the beats path before the pass-1 loop;
  - `plan_continuity` gains a `beat_s` keyword;
  - add `ux_focus` to `INTERACTIVE_TEMPLATES` and a `_shot_geometry` case for it.
- Modify: `keepframe/launch/story.py`: `board(..., story="beats")` passes the value through to `direct`.
- Modify: `tests/test_launch_ux_continuity.py`. In `test_director_eliminates_static_screenshot_monotony_and_builds_continuity_graph`, call `direct(..., story="reference")`; it pins the old path.
- Test: `tests/test_launch_storyline.py` gains director tests. `tests/test_launch_director.py` stays unchanged and must still pass under the default `beats`.

**Interfaces:**
- Consumes: `allot` and `merge_slots` (Task 1), `build_ux_params("ux_focus", …)` (Task 2), and the runtime keys from Tasks 3–4.
- Produces:
  - `direct(product, blueprint, *, …, story: str = "beats") -> dict`;
  - `plan_continuity(shots, *, size=(1920,1080), beat_s: float | None = None) -> list[dict]`.

Beats path inside `direct` when `story == "beats"`:
1. Call `rows = allot(len(scaled_shots), len(feats), bool(stats_list))`. If `len(rows) < len(scaled_shots)`, set `scaled_shots = merge_slots(scaled_shots, len(rows))`.
2. Map rows to archetypes:

   | row | archetype |
   | --- | --- |
   | `payoff` | `logo_lockup` |
   | `proof` | `stat_callout` |
   | `turn`, when `clip_pool` or `shots_img` is non-empty | `ui_showcase` |
   | `use`/`action`, while a user asset in `clip_pool`, `native_pool` or user-uploaded `shots_img` has not been shown | `ui_detail` |

   These run through the existing loop branches. Any other row gets `tpl` and `params` built directly:
   - hook → `kinetic_sentence {lines: hook_lines, size: "huge"}`;
   - turn → `kinetic_sentence {lines: [name], size: "huge", chain: True}`;
   - action → `ux_focus` with the feature `feats[use % len(feats)]`;
   - statement → `kinetic_sentence {lines: [_first_phrase(f["body"] or f["title"], 6, 40)], size: "huge", chain: True}`.
3. Every shot gets `beat`, plus `use` and `stage` on use beats.
   - `ux_focus` shots get `chain = {"in": label, "out": after}`.
   - Chain kinetic shots get `chain = {"in": "", "out": ""}`.
   - The board gets `"story": "beats"`.
4. Call `plan_continuity(out_shots, size=size, beat_s=60.0 / eff_bpm)`.

`plan_continuity` rule: when shot i−1 and shot i both have `chain`:
- set `continuity = {"mode": "object_morph", "anchor": prev focal_out, "cursor_handoff": both interactive, "bridge_s": round(beat_s or 0.5, 3), "object": {"from_label": prev.chain.out, "to_label": cur.chain.in}, "from_box": prev exit_box, "to_box": cur entry_box}`;
- set `s["in"] = "cut"` and `s["td"] = 0.0`.

All other boundaries keep today's logic.

- [ ] **Step 1: Write the failing tests**

```python
def test_beats_board_tells_story_and_chains(tmp_path):
    # product: 4 features + 1 stat, no assets; blueprint: _multi_shot_blueprint(10) from test_launch_ux_continuity
    board = direct(product, bp, size=(1920, 1080), fps=30, root=tmp_path)
    shots = board["shots"]
    assert board["story"] == "beats"
    assert [s["beat"] for s in shots] == ["hook", "turn", "use", "use", "use", "use", "use", "use", "proof", "payoff"]
    assert shots[0]["template"] == "kinetic_sentence" and shots[0]["params"]["size"] == "huge"
    assert {s["template"] for s in shots if s.get("stage") == "action"} == {"ux_focus"}
    morphs = [s for s in shots if (s.get("continuity") or {}).get("mode") == "object_morph"]
    assert len(morphs) == 6 and all(s["in"] == "cut" for s in morphs)
    assert all(s["continuity"]["bridge_s"] == round(60.0 / board["bpm"], 3) for s in morphs)
    assert abs(board["duration"] - sum(s["dur"] for s in shots)) < 1e-3

def test_asset_shot_breaks_chain(tmp_path):
    # same product plus one user UI png via ingest_user_assets → first action becomes an asset template
    shots = direct(product_with_png, bp, size=(1920, 1080), fps=30, root=prod_dir)["shots"]
    first_action = next(s for s in shots if s.get("stage") == "action")
    assert first_action["template"] != "ux_focus" and "chain" not in first_action
    for prev, cur in zip(shots, shots[1:]):
        if (cur.get("continuity") or {}).get("mode") == "object_morph":
            assert "chain" in prev and "chain" in cur

def test_synthetic_three_slot_fallback_is_hook_use_payoff(tmp_path):
    shots = direct(product, {"duration": 12.0}, size=(1080, 1920), fps=30, root=tmp_path)["shots"]
    assert [s["beat"] for s in shots] == ["hook", "use", "payoff"]
```

The chain count in the first test: shots 2–8 are chain shots (turn, then 3×(action, statement)), which gives 6 consecutive chain pairs.

- [ ] **Step 2: Run the tests to confirm they fail**

Run: `PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest tests/test_launch_storyline.py -q -k "beats or chain or fallback"`
Expected: FAIL, with a `KeyError: 'beat'` or an unexpected `story` keyword.

- [ ] **Step 3: Implement**

Put the `ponytail:` comment above the `story == "reference"` branch: `# ponytail: old per-reference-shot loop kept for the A/B in docs/qa; delete after it`.

- [ ] **Step 4: Run the launch suite**

Run: `PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider -m "not browser and not gpu and not ocr" tests/test_launch_*.py tests/test_web_launch.py tests/test_progress.py`
Expected: all pass. `test_launch_director.py` passes unchanged: 4 slots → hook, turn (`ui_clip` from the clip), use action (`ui_detail` from the user PNG), payoff `logo`, with polarity and transitions kept.

- [ ] **Step 5: Run the browser tests**

Run: `PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest -q -m browser tests/test_launch_ux_continuity.py tests/test_web_launch.py`
Expected: all pass.

- [ ] **Step 6: Commit** `feat(launch): story beats drive shot content; reference drives rhythm`

---

### Task 6: Acceptance (§3) and showcase refresh

**Files:**
- Create: `docs/qa/2026-12-21-story-chains.json` and `docs/qa/2026-12-21-story-chains.md`.
- Modify: `docs/assets/*.mp4|gif` (the 7 showcases), `README.md` demo metric lines 69–77.

Steps:

- [ ] **Step 1: Run the synthetic gate**

Run: `.venv/Scripts/python.exe -m keepframe eval-launch --out eval/eval-launch-beats`
Expected: the gate result is `pass`, as it was before the change. Record the JSON path.

- [ ] **Step 2: Render the before/after pair on identical inputs**

For each showcase dir in `eval/studio-3d-showcases/demo-*`:
- copy `product/` and `blueprint.json` into `eval/ab-story/<slug>/{reference,beats}`;
- render both with `keepframe launch --reuse --ref <same ref as result.json> --out …`.

The `reference` side gets `story="reference"` through a one-off Python call to `pipeline.run(..., story=…)`. If `pipeline.run` lacks the keyword, add a passthrough to `story.board`, with no CLI flag. Leave out the two studio films (`keepframe-launch`, `keepframe-studio`); they are not launch-pipeline boards.

- [ ] **Step 3: Measure**

Run: `.venv/Scripts/python.exe -m keepframe.launch.prometrics --refs eval/reels-test/clips --pro eval/ab-story/beats --old eval/ab-story/reference --out docs/qa/2026-12-21-story-chains.json --md docs/qa/2026-12-21-story-chains.md`

Add machine, commit and inputs to the md header. This is a report, not a gate: the beats film is not required to clear any number.

- [ ] **Step 4: Read before trusting**

Make contact sheets of 2 beats films with burned-in source frame numbers (CLAUDE.md §1). Write down the beat order and chain morphs you see *before* opening their storyboards. Then put any disagreement with the storyboard in a table in the md.

- [ ] **Step 5: Regenerate the 7 README showcases with the default (`beats`)**

Recompress with CRF 27 as in 592ed6c and update the README metric lines from each `verification.json`.

- [ ] **Step 6: Ask the user before committing and pushing**

The commit covers `docs/qa/2026-12-21-story-chains.*`, `docs/assets/` and `README.md`.
