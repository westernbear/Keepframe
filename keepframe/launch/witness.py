"""Editorial direction linked to a user's witnessed action in an uploaded recording."""
from __future__ import annotations

import math


def _number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def clean_demo_edit(demo: dict, duration: float) -> dict:
    """Allowlist source-time annotations. Neither region nor outcome is machine-certified."""
    if not isinstance(demo, dict):
        raise ValueError("Invalid demo edit.")
    start, end = demo.get("in_s", 0), demo.get("out_s", duration)
    hold = demo.get("end_hold_s", .25)
    if not all(_number(x) for x in (start, end, hold)):
        raise ValueError("Product clip timing must be finite.")
    if not (0 <= start < end <= duration and 0 <= hold <= 2):
        raise ValueError("Product clip range must be ordered and remain inside the recording.")
    out = {"in_s": start, "out_s": end, "end_hold_s": hold}
    out.update({k: demo[k].strip()[:72] for k in ("action", "outcome") if isinstance(demo.get(k), str)})
    marker = demo.get("outcome_at_s")
    if marker is not None:
        if not (_number(marker) and start < marker < end):
            raise ValueError("The outcome timestamp must be inside the selected recording range.")
        out["outcome_at_s"] = marker
    focus = demo.get("focus")
    if focus is not None:
        t = focus.get("at_s") if isinstance(focus, dict) else None
        rect = focus.get("rect") if isinstance(focus, dict) else None
        if not (_number(t) and marker is not None and start < t < marker):
            raise ValueError("The action focus must be after the selected start and before the outcome.")
        if not isinstance(rect, (list, tuple)) or len(rect) != 4 or not all(_number(x) for x in rect):
            raise ValueError("The action focus needs four finite source coordinates.")
        x, y, w, h = rect
        if not (0 <= x < 1 and 0 <= y < 1 and .025 <= w <= 1 and .025 <= h <= 1
                and x + w <= 1 + 1e-8 and y + h <= 1 + 1e-8):
            raise ValueError("The action focus must stay within the recorded UI.")
        out["focus"] = {"at_s": t, "rect": list(rect), "source": "editor_annotation"}
    return out


def apply_witness_edits(board: dict, edits: dict) -> None:
    """Apply explicit local/agent-approved edits by uploaded clip id, never by reference shot."""
    if not isinstance(edits, dict) or len(edits) > 30:
        raise ValueError("Demo witnesses must be an object keyed by uploaded clip id.")
    eligible = {s.get("evidence", {}).get("product", {}).get("clip_id"): s for s in board["shots"]
                if s.get("template") == "ui_clip"}
    for clip_id, edit in edits.items():
        shot = eligible.get(clip_id)
        if not shot or not isinstance(edit, dict):
            raise ValueError(f"No approved product recording for witness {clip_id!r}.")
        params = shot["params"]
        params["demo"] = clean_demo_edit({**(params.get("demo") or {}), **edit}, params["clip"]["duration"])


def direct_recorded_edit(board: dict) -> None:
    """Propose a bounded action/result cut and reuse only that annotated payoff."""
    close = None
    payoff = None
    altered = False
    fps = max(1., float(board.get("fps") or 30))
    for shot in board["shots"]:
        params = shot.get("params") or {}
        if shot.get("template") == "logo" and params.get("compact"):
            close = shot
            params.pop("payoff", None)
        if shot.get("template") != "ui_clip":
            continue
        params.pop("direction", None)
        demo = params.get("demo") or {}
        if demo.get("focus") is None:
            continue
        clip = params["clip"]
        demo = clean_demo_edit(demo, clip["duration"])
        params["demo"] = demo
        focus = demo["focus"]
        times = clip.get("frame_times_s") or []
        if len(times) != len(clip.get("frames") or []):
            continue  # Don't time a focus on footage without sampled source timestamps.
        marker = demo["outcome_at_s"]
        begin, end = demo["in_s"], demo["out_s"]
        result = next((float(t) for t in times if marker - 1e-6 <= t <= end), None)
        if result is None:
            continue
        # Include a little recorded progression after the result first appears;
        # the remainder is bounded reading time, not unrelated tails or freeze.
        tail = min(end, result + .55)
        words = len(demo.get("outcome", "").split())
        read = max(.95, min(2.5, words * .35 + .15))
        hold = max(.10, read - (tail - result))
        length = math.ceil((tail - begin + hold) * fps - 1e-8) / fps
        shot["dur"] = round(length, 4)
        params["direction"] = {"source": "editor_annotation", "focus_rect": focus["rect"],
                               "action_s": focus["at_s"], "result_sample_s": result,
                               "play_out_s": tail, "outcome_read_s": read, "end_hold_s": hold}
        altered = True
        if demo.get("outcome"):
            payoff = {"text": demo["outcome"], "from_shot": shot["id"], "from_sample_s": result,
                      "source": "editor_annotation"}

    if not altered:
        return
    if close is not None and payoff:
        close["params"]["payoff"] = payoff
        # Label plus brand are one message. Avoid multiple outro reveals.
        close["dur"] = round(math.ceil(max(.9, min(2.4, len(payoff["text"].split()) * .35 + .12)) * fps) / fps, 4)
    position = 0.
    for shot in board["shots"]:
        shot["start"] = round(position, 4)
        position += shot["dur"]
    board["duration"] = round(position, 4)
    workflow = board.get("workflow")
    if isinstance(workflow, dict):
        workflow["planned_duration_s"] = board["duration"]
        workflow["unused_duration_s"] = round(max(0.0, workflow["requested_duration_s"] - position), 4)
