"""Story beats over reference rhythm: the reference's shots are slots (duration, polarity, transition,
motion); the beats (hook → turn → use cases → proof → payoff) decide what each slot shows.

Pure: counts in, rows out. Spec: docs/superpowers/specs/2026-12-21-launch-story-chains-design.md §1.
"""
from __future__ import annotations

from typing import Any

USE_STAGES = ("action", "statement", "action")


def _row(beat: str, use: int | None = None, stage: str | None = None) -> dict[str, Any]:
    return {"beat": beat, "use": use, "stage": stage}


def allot(n_slots: int, n_feats: int, has_stat: bool) -> list[dict[str, Any]]:
    """Beat row per slot, in film order. Shorter than `n_slots` when every use beat is full (3 slots)."""
    if n_slots <= 1:
        return [_row("payoff")]
    if n_slots == 2:
        return [_row("hook"), _row("payoff")]
    if n_slots == 3:
        return [_row("hook"), _row("use", 0, "action"), _row("payoff")]
    middle = n_slots - 3
    proof = 1 if has_stat and middle >= 4 else 0
    middle -= proof
    k = min(3, max(1, n_feats), middle)
    rows = [_row("hook"), _row("turn")]
    for u in range(k):
        m = min(len(USE_STAGES), middle // k + (1 if u < middle % k else 0))
        rows += [_row("use", u, USE_STAGES[j]) for j in range(m)]
    rows += [_row("proof")] * proof + [_row("payoff")]
    return rows


def merge_slots(slots: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    """Merge the adjacent pair with the smallest summed `dur_s` until `n` slots remain; total duration is kept."""
    out = [dict(s) for s in slots]
    while len(out) > max(1, n):
        i = min(range(len(out) - 1), key=lambda j: float(out[j]["dur_s"]) + float(out[j + 1]["dur_s"]))
        out[i]["dur_s"] = float(out[i]["dur_s"]) + float(out.pop(i + 1)["dur_s"])
    return out
