"""Allocate a launch around actual recordings; reference cuts only supply style evidence."""
from __future__ import annotations


_UI = {"ui_showcase", "ui_detail", "split_showcase", "macro_control"}
DEMO_LAYOUTS = ("auto", "proof", "context", "reference")


def plan_workflow(reference: list[dict], clips: list[dict], duration: float, fps: float,
                  layout: str) -> tuple[list[dict], dict]:
    """Place distinct sources in order and reserve time for proof and the close.

    An editor may lead with proof or add one brief orienting beat. Both retain an
    actual source for each demo role and disclose candidates omitted by the budget.
    """
    if layout not in {"context", "proof"} or not clips:
        raise ValueError("A workflow layout needs at least one recording and a supported opening.")
    total = max(2, round(duration * fps))
    close = min(round(min(2.0, max(1.2, duration * .18)) * fps), max(1, total // 3))
    orientation = round(min(1.8, duration * .18) * fps) if layout == "context" else 0
    if total - close - orientation < round(fps * 1.8):
        orientation = 0
    proof_frames = total - close - orientation

    # Preserve upload order. Long recordings aren't speed-ramped into flashes just
    # to say we used every attachment. If needed, disclose the omitted candidates.
    needs = [max(1, round(max(1.6, min(3.5, float(c["duration"]) / 1.45 + .35)) * fps)) for c in clips]
    count = 1
    for i in range(1, len(needs)):
        if sum(needs[:i+1]) > proof_frames:
            break
        count += 1
    selected = clips[:count]
    floor = needs[:count] if sum(needs[:count]) <= proof_frames else [proof_frames]
    # Beyond the source, only a bounded reading hold is justified. If there is
    # no further recorded action, shorten the proposed cut and tell the editor.
    caps = [max(n, round((float(c["duration"]) + min(1.25, max(.60, float(c["duration"]) * .22))) * fps))
            for c, n in zip(selected, floor)]
    target = min(proof_frames, sum(caps))
    budgets = list(floor)
    while sum(budgets) < target:
        i = max(range(count), key=lambda j: caps[j] - budgets[j])
        budgets[i] += 1
    runtime = (orientation + sum(budgets) + close) / fps

    shots: list[dict] = []
    style_ui = [s for s in reference if s.get("archetype") in _UI]

    def add(role: str, n: int, sample: dict, clip_id: str | None = None) -> None:
        arch = {"orient": "hero_title", "demonstrate": "ui_showcase", "close": "logo_lockup"}[role]
        # A proof shot must be visible before its action. Avoid borrowing transitions
        # that whip, mask or zoom away the very UI we are trying to show.
        trans = sample.get("transition_in") or {}
        td = min(.18, float(trans.get("td") or .0))
        safe = role == "close" and td > 0 and trans.get("type") == "fade"
        shots.append({**sample, "role": role, "archetype": arch, "dur_s": n / fps,
                      "transition_in": {"type": "fade" if safe else "cut", "td": td if safe else 0.0},
                      **({"clip_id": clip_id} if clip_id is not None else {})})

    if orientation:
        add("orient", orientation, reference[0] if reference else {})
    for i, (source, n) in enumerate(zip(selected, budgets)):
        sample = style_ui[min(i, len(style_ui) - 1)] if style_ui else {}
        add("demonstrate", n, sample, source["id"])
    add("close", close, reference[-1] if reference else {})
    return shots, {"layout": layout if orientation else "proof", "alternatives": ["proof", "context"],
                   "requested_duration_s": round(duration, 4), "planned_duration_s": round(runtime, 4),
                   "unused_duration_s": round(max(0.0, duration - runtime), 4),
                   "omitted_clip_ids": [c["id"] for c in clips[count:]]}
