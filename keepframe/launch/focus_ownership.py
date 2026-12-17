"""Plan a single readable owner for each witnessed message.

A native owner is a proposal from source pixels, never a verification pass.
The encoded file still has to pass the independent native-label audit.
"""
from __future__ import annotations

import math

from .host_panel import _positive_overlap
from .proof_layout import _contains, native_copy_forecast


def _identity(text):
    # OCR tokenizers collapse signs and units. Copy ownership must not.
    return " ".join(str(text).casefold().split())


def plan_copy(demo, frames, views, size, *, anchors=(), lenses=(), outcome_lenses=(),
              forecast=native_copy_forecast):
    labels = (demo.get("focus") or {}).get("critical_text") or []
    plan = {}
    for phase in ("action", "outcome"):
        content = _identity(demo.get(phase) or "")
        owner = "editorial"
        if content and frames and views:
            # Reuse a separately located native control only when it is inside
            # the user-marked box. Never use a partial/substring match.
            matches = [k for k in labels if k["phase"] == phase and _identity(k["text"]) == content]
            if phase == "action":
                matches.extend(a for a in anchors if a["phase"] == phase and _identity(a["text"]) == content
                               and any(_contains(k["rect"], a["rect"]) for k in labels
                                       if k["phase"] == phase and _identity(k["text"]) == content))
            else:
                for lens in outcome_lenses:
                    index, rect = lens.get("label_index"), lens.get("native_rect")
                    if not (type(index) is int and 0 <= index < len(labels) and rect):
                        continue
                    mark = labels[index]
                    if (mark in matches and _contains(mark["rect"],rect)
                            and _contains(lens["crop"],rect)):
                        matches.append({**mark,"rect":rect})
            panes = [*views, *(lenses if phase == "action" else outcome_lenses)]
            moments = ("action",) if phase == "action" else ("outcome", "outcome_hold")
            if any(all(frames.get(k) is not None and forecast(label, frames[k], panes, size)
                       for k in moments) for label in matches):
                owner = "native"
        plan[phase] = owner
    return plan


def _project(box, pane):
    x, y, w, h = pane["viewport"]
    a, b, c, d = pane["crop"]
    return [x+(box[0]-a)*w/c, y+(box[1]-b)*h/d, box[2]*w/c, box[3]*h/d]


def register_lens(lens, source, canvas, bounds):
    """Align the *rendered* source plane to real pixel boundaries at rest.

    Rounding the text witness instead causes one high-contrast edge to drift
    relative to the encoded image. Preserve the actual aspect ratio and fit.
    """
    if not _contains(bounds, lens["viewport"]):
        return None
    sw, sh = source
    width, height = canvas
    x, y, w, h = lens["viewport"]
    a, b, cw, ch = lens["crop"]
    sx, sy = w * width / cw, h * height / ch
    if abs(sx/sy - sw/sh) > .0001:
        return None
    divisor = math.gcd(sw, sh)
    # Only accept a small upscale so the established glyph size cannot fall.
    steps = math.ceil(sx * divisor / sw - 1e-7)
    px, py = steps * (sw // divisor), steps * (sh // divisor)
    if px > sx * 1.015:
        return None
    def fit(position, size, crop, extent, lo, span, scale):
        first = math.ceil(lo * size - crop*scale - 1e-7)
        last = math.floor((lo+span)*size - (crop+extent)*scale + 1e-7)
        if first > last:
            return None
        origin = min(last, max(first, round(position*size - crop*scale)))
        return (origin + crop*scale) / size
    tx = fit(x,width,a,cw,bounds[0],bounds[2],px)
    ty = fit(y,height,b,ch,bounds[1],bounds[3],py)
    if tx is None or ty is None:
        return None
    return [tx, ty, cw*px/width, ch*py/height]


def attached_action(host, focus, begin, fps, *, source=None, canvas=None):
    """Magnify the one witnessed, fully contained control over its own footprint.

    Move towards, never across, the native location. The entire rectangle
    shrinks in place before the real press. On ambiguity, retain the separate
    reading lane. No paint-out, generated button or retimed source.
    """
    lenses = host.get("action_lenses") or []
    if not host.get("embedded") or len(lenses) != 1 or len(host["views"]) != 1:
        return None
    lens, surface, button = lenses[0], host["views"][0], focus["rect"]
    if not (_contains(surface["crop"], button) and _contains(focus["control_group_rect"], button)
            and _contains(button, lens["protected_rect"])):
        return None
    # Keep the same source-plane scale whose small-screen OCR already passed.
    base = _project(button, surface)
    wide = button[2]*lens["viewport"][2]/lens["crop"][2]
    high = button[3]*lens["viewport"][3]/lens["crop"][3]
    sx, sy, sw, sh = surface["viewport"]
    if wide <= base[2] or high <= base[3] or wide > sw or high > sh:
        return None
    x = min(max(sx, base[0] - (wide-base[2])/2), sx+sw-wide)
    y = min(max(sy, base[1] - (high-base[3])/2), sy+sh-high)
    view = [x, y, wide, high]
    if source and canvas:
        aligned = register_lens({"crop":button,"viewport":view}, source, canvas, surface["viewport"])
        if aligned:
            view = aligned
    if not _contains(view, base):
        return None
    protected = [focus["host_panel"]["heading_rect"], *focus.get("related_action_rects", []),
                 *focus.get("related_result_rects", []),
                 *(k["rect"] for k in focus.get("critical_text", []) if not _contains(button, k["rect"]))]
    if any(_positive_overlap(view, _project(box, surface)) for box in protected):
        return None
    rest = focus["at_s"] - max(.10, 3./fps)
    # Never steal the reading interval from the actual button to make a move.
    needed = max(.80, min(3., .35 * len(lens["label_text"].split())))
    available = rest - begin - needed
    # If necessary, hold the actual *first* frame briefly for reading before
    # starting playback. Never shorten/reorder the witnessed action itself.
    move = max(.24, 5./fps)
    entry = math.ceil(max(0., move-available) * fps - 1e-7) / fps
    if entry > .25 or available < 0:
        return None
    return {**lens, "crop": button, "viewport": view, "rest_viewport": base,
            "rest_s": rest, "return_s": min(.36, available + entry), "entry_hold_s": entry}


def compact_pair(panels, size):
    """Group vertically separated source fragments without changing scale."""
    if len(panels) != 2 or size[1] <= size[0]:
        return panels
    first, second = (pane["viewport"] for pane in panels)
    if abs(first[0]-second[0]) > .045 or second[1] - first[1] - first[3] < .10:
        return panels
    gap = .042
    top = .5 - .5*(first[3]+second[3]+gap)
    if top < .12:
        return panels
    return [{**p, "viewport": [v[0], y, *v[2:]]}
            for p, v, y in zip(panels, (first, second), (top, top + first[3] + gap))]


def restore_orientation(board):
    """Re-evaluate the automatic layout after each approved storyboard edit."""
    workflow = board.get("workflow") or {}
    original = workflow.pop("integrated_orientation", None)
    if original and not any(s["id"] == original["id"] for s in board["shots"]):
        board["shots"].insert(0, original)


def integrate_orientation(board):
    """Use the first native shot as the stage for an automatic short title."""
    from .demo_art import opening_placement

    workflow = board.get("workflow") or {}
    if not workflow.get("automatic_layout") or len(board["shots"]) < 2:
        return
    title, demo = board["shots"][:2]
    if title.get("role") != "orient" or title.get("template") != "title" or demo.get("template") != "ui_clip":
        return
    d = demo["params"].get("direction") or {}
    text = str(title["params"].get("text") or "").strip()
    if (not text or title["params"].get("sub") or title["params"].get("kicker")
            or d.get("opening") or demo["params"].get("demo", {}).get("opening")
            or (d.get("copy_plan") or {}).get("action") != "native"
            or d.get("editorial_stage") is None or not d.get("paired_panels")):
        return
    begin = d["play_in_s"]
    end = d["action_s"] - .32
    need = math.ceil(max(.80, min(3., .35*len(text.split()))) * 4) / 4
    if end - begin < need + .26:
        return
    views = [pane["viewport"] for pane in d["paired_panels"]]
    fit = opening_placement(board["size"], text, views)
    if not fit:
        return
    d["opening"] = {"text": text, "start_s": begin, "end_s": end, "source": "brief_orientation"}
    d["editorial_stage"]["lockup"] = {**fit, "text": text, "font_fraction": fit["font_px"] / board["size"][0]}
    workflow["integrated_orientation"] = board["shots"].pop(0)
