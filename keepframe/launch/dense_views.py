"""Preflight fixed, synchronized native apertures for a dense recorded step."""
from __future__ import annotations

import math
import time

import cv2
import numpy as np

from .coherent_proof import _bounds, _overlap, _padded
from .native_inspect import _locate, _similar
from .proof_layout import _contains, native_copy_forecast
from .readability import _is_supported, _read_words, _words


_SOURCE = [0., 0., 1., 1.]
_SAFE = [.055, .105, .890, .785]
_PHASES = {
    "action": ("early", "action"),
    "outcome": ("outcome", "outcome_hold"),
    "host_context": ("early", "action", "outcome", "outcome_hold"),
}


def _valid(rect):
    return (isinstance(rect, (list, tuple)) and len(rect) == 4
            and all(isinstance(v, (int, float)) and math.isfinite(v) for v in rect)
            and min(rect[2:]) > 0 and _contains(_SOURCE, rect))


def _area(box):
    return box[2] * box[3]


def _fit(role, crop, box, source, size, *, cap=math.inf):
    sw, sh = source
    w, h = size
    x, y, bw, bh = box
    scale = min(bw*w/(crop[2]*sw), bh*h/(crop[3]*sh), cap)
    dw, dh = crop[2]*sw*scale/w, crop[3]*sh*scale/h
    return {"role": role, "crop": list(crop), "viewport": [x+(bw-dw)/2, y+(bh-dh)/2, dw, dh],
            "protected_rect": list(crop)}


def _split(box, side, share, gap):
    x, y, w, h = box
    if side:
        a = (w-gap)*share
        return [x, y, a, h], [x+a+gap, y, w-a-gap, h]
    a = (h-gap)*share
    return [x, y, w, a], [x, y+a+gap, w, h-a-gap]


def _slots(box, count, size, side):
    x, y, w, h = box
    gap = .024 * min(size) / size[int(not side)]
    if side:
        a = (w-gap*(count-1))/count
        return [[x+i*(a+gap), y, a, h] for i in range(count)]
    a = (h-gap*(count-1))/count
    return [[x, y+i*(a+gap), w, a] for i in range(count)]


def _all_or_none(crop, region):
    """A source inset must not include a fragment of any independent sibling."""
    return _overlap(crop, region) <= 1e-8 or _contains(crop, region) or _contains(region, crop)


def _source_choices(label, target, control, result, action_siblings, result_siblings, other_marks):
    rect = label["rect"]
    if label["phase"] == "action":
        # Keep the complete original operated widget; the fixed context also
        # keeps its option group. Other labels can use a complete marked sibling.
        choices = [target] if _contains(target, rect) else sorted(
            (s for s in action_siblings if _contains(s, rect)), key=_area)
        if not choices and _contains(control, rect):
            choices = [control]
    else:
        owners = sorted((s for s in result_siblings if _contains(s, rect)), key=_area)
        if _contains(result, rect):
            owners.append(result)
        if not owners:
            return []
        narrow = owners[0]
        choices = [narrow, _padded(rect, narrow, (.010, .009), (.013, .010)), rect]
    sibling_regions = [*action_siblings, *result_siblings, *other_marks]
    return [list(crop) for crop in choices if all(_all_or_none(crop, r) for r in sibling_regions)]


def _reads_projected(label, source, view, size, deadline):
    """Measure the same inward-rounded review crop used by the encoded audit."""
    if deadline-time.monotonic() < .065:
        return False
    w, h = map(int, size)
    vx, vy, vw, vh = view["viewport"]
    x, y, cw, ch = view["crop"]
    sw, sh = source.shape[1], source.shape[0]
    sx, sy = vw*w/cw, vh*h/ch
    origin_x, origin_y = vx*w-x*sx, vy*h-y*sy
    rx, ry, rw, rh = label["rect"]
    left, top = max(vx*w, origin_x+rx*sx), max(vy*h, origin_y+ry*sy)
    right, bottom = min((vx+vw)*w, origin_x+(rx+rw)*sx), min((vy+vh)*h, origin_y+(ry+rh)*sy)
    scale = min(1., 320./w)
    box = (math.ceil(left*scale), math.ceil(top*scale), math.floor(right*scale), math.floor(bottom*scale))
    if (min(box[2]-box[0], box[3]-box[1]) < 5
            or (right-left)*(bottom-top) < .95*rw*rh*sx*sy):
        return False
    # Project the original full plane first: resampling a precropped label
    # misses the real subpixel placement and the subsequent 320 px review.
    transform = np.array([[sx/sw, 0., origin_x], [0., sy/sh, origin_y]])
    surface = cv2.warpAffine(source, transform, (w, h), flags=cv2.INTER_LINEAR)
    if scale < 1.:
        surface = cv2.resize(surface, (round(scale*w), round(scale*h)), interpolation=cv2.INTER_AREA)
    reading = _read_words(surface[box[1]:box[3], box[0]:box[2]], timeout=max(.065,min(.65, deadline-time.monotonic())))
    return bool(reading and reading[1] >= 40 and f" {_words(label['text'])} " in f" {_words(reading[0])} ")


def _host_mark(host, frames, forecast, deadline):
    if not host:
        return None
    mark = {"text": host["heading_text"], "phase": "host_context", "rect": host["heading_rect"]}
    if forecast is not native_copy_forecast:
        return mark
    # The declared heading band can include an adjacent real status badge.
    # Find the unique phrase at the same original coordinates before/after;
    # do not make a separate strip from guessed words or one good frame.
    matches = [_locate(frames[key], mark["rect"], mark["text"], deadline-time.monotonic())
               for key in _PHASES["host_context"]]
    if not all(matches) or not all(_similar(matches[0][0], m[0]) for m in matches[1:]):
        return None
    ink = _bounds([m[0] for m in matches])
    sh, sw = frames["early"].shape[:2]
    # OCR boundaries are integer raster edges; a normalized editor crop
    # rounds out by at most one original row or column during the OCR read.
    expanded = _padded(mark["rect"], _SOURCE, (1/sw, 1/sh), (1/sw, 1/sh))
    if not _contains(expanded, ink):
        return None
    return {**mark, "rect": _padded(ink, mark["rect"], (.006, .006), (.006, .006)),
            "marked_rect": mark["rect"]}


def plan_dense_views(clip, size, focus, baseline, frames, *, protected=(), forecast=native_copy_forecast):
    """Offer a rescue only if every used native label reads in its source phase.

    The unoccluded context is permanent. The separate lane reuses its bounds for
    action, ready values, and optional close copy. It carries live source pixels,
    never retimes playback, and leaves the encoded proof gates to the caller.
    """
    source = (clip.get("w", 0), clip.get("h", 0))
    if len(size) != 2 or not all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0
                                  for v in (*source, *size)) or focus.get("navigation"):
        return None
    target, control, result = (focus.get(k) for k in ("rect", "control_group_rect", "result_rect"))
    labels = focus.get("critical_text") or []
    actions = focus.get("related_action_rects") or []
    outcomes = focus.get("related_result_rects") or []
    host = focus.get("host_panel")
    regions = [target, control, result, *actions, *outcomes, *protected]
    if host:
        regions += [host.get("heading_rect"), host.get("surface_rect")]
    if (not 2 <= len(labels) <= 4 or not all(_valid(r) for r in regions)
            or not _contains(control, target)
            or any(not _valid(v.get("rect")) or v.get("phase") not in ("action", "outcome")
                   or not _is_supported(v.get("text", "")) for v in labels)
            or (host and not _is_supported(host.get("heading_text", "")))):
        return None
    if not all(getattr(frames.get(k), "shape", ())[:2] == (source[1], source[0])
               for k in _PHASES["host_context"]):
        return None
    if {v["phase"] for v in labels} != {"action", "outcome"}:
        return None
    rows = []
    for i, label in enumerate(labels):
        crops = _source_choices(label, target, control, result, actions, outcomes,
                                [v["rect"] for j, v in enumerate(labels) if j != i])
        if not crops:
            return None
        rows.append((i, label, crops))
        regions.append(label["rect"])

    end = time.monotonic()+12.
    w, h = size
    review = min(float(w), 320.)
    cache = {}
    display_cache = {}

    def reads(label, panes):
        bounding = [p for p in panes if _contains(p["crop"], label["rect"])]
        if not bounding:
            return False
        pane = max(bounding, key=lambda p: p["viewport"][2]/p["crop"][2])
        factor = pane["viewport"][2]/pane["crop"][2]
        if forecast is native_copy_forecast:
            # The forecaster tests the same integer downsampled crop at a
            # given pixel size even when its containing native view changes.
            x, y, a, b = label["rect"]
            sw, sh = source
            shape = (math.ceil((x+a)*sw)-math.floor(x*sw), math.ceil((y+b)*sh)-math.floor(y*sh))
            projection = tuple(math.floor(d*factor*review/sw) for d in shape)
            if min(projection) < 5:
                return False
        else:
            projection = factor
        for phase in _PHASES[label["phase"]]:
            key = (label["text"], tuple(label["rect"]), phase, projection)
            if key not in cache:
                if time.monotonic() >= end:
                    return False
                cache[key] = bool(forecast(label, frames[phase], panes, size))
            if not cache[key]:
                return False
            if forecast is native_copy_forecast:
                encoded_key = (key, tuple(pane["crop"]), tuple(pane["viewport"]))
                if encoded_key not in display_cache:
                    display_cache[encoded_key] = _reads_projected(label, frames[phase], pane, size, end)
                if not display_cache[encoded_key]:
                    return False
        return True

    prior = [p for p in baseline if _valid(p.get("crop")) and _valid(p.get("viewport"))]
    before = [reads(label, prior) for label in labels]
    if all(before):
        return None
    heading = _host_mark(host, frames, forecast, end)
    if host and not heading:
        return None
    bounds = _bounds(regions)
    context_crop = _padded(bounds, _SOURCE, (.026, .030), (.026, .030))

    def lane(rows, box, style):
        if len(rows) == 0:
            return None
        rows = sorted(rows, key=lambda row: (row[1]["rect"][1], row[1]["rect"][0]))
        views = []
        for (index, label, crops), slot in zip(rows, _slots(box, len(rows), size, style)):
            for crop in crops:
                # Keep reading-scale ink comfortable rather than filling the
                # lane with a magnified single UI word. Final OCR is empirical.
                height = label["rect"][3]*source[1]
                for pixels in (24., 29., 34., math.inf):
                    view = _fit(f"dense-{label['phase']}-{index}", crop, slot, source, size,
                                cap=pixels*w/(height*review))
                    x, y, vw, vh = view["viewport"]
                    if vh*h*review/w * label["rect"][3]/crop[3] < 15.:
                        continue
                    # Preserve the exact crop/scale while giving the display
                    # optimizer bounded slack to align it with the pixel grid.
                    for dx, dy in ((0., 0.), (.8, .5), (-.6, .7)):
                        aligned = {**view, "viewport": [x+dx/w, y+dy/h, vw, vh]}
                        if _contains(slot, aligned["viewport"]) and reads(label, [aligned]):
                            views.append({**aligned, "label_index": index, "label_text": label["text"],
                                          "native_rect": list(label["rect"])})
                            break
                    if views and views[-1]["label_index"] == index:
                        break
                if views and views[-1]["label_index"] == index:
                    break
            else:
                return None
        return views

    action_rows, outcome_rows = ([row for row in rows if row[1]["phase"] == p]
                                 for p in ("action", "outcome"))
    portraitish = w / h < 1.38
    for side in (not portraitish, portraitish):
        for share in ((.51, .45, .57) if side else (.57, .50, .64)):
            for with_strip in ((False, True) if heading else (False,)):
                field = list(_SAFE)
                views = []
                if with_strip:
                    header, field = _split(field, False, .21, .018*min(size)/h)
                    title_box = heading.get("marked_rect", heading["rect"])
                    title_box = _padded(heading["rect"], title_box, (.014, .013), (.014, .013))
                    title = _fit("dense-heading", title_box, header, source, size,
                                 cap=25*w/(heading["rect"][3]*source[1]*review))
                    if not reads(heading, [title]):
                        continue
                    views.append({**title, "label_text": heading["text"], "native_rect": list(heading["rect"])})
                body, read_box = _split(field, side, share, .039*min(size)/size[int(not side)])
                ctx = _fit("dense-context", context_crop, body, source, size)
                display_width = ctx["viewport"][2]*review
                display_height = ctx["viewport"][3]*h*review/w
                if display_width < 118 or display_height < 48:
                    continue
                if heading and not with_strip and not reads(heading, [ctx]):
                    continue
                views.insert(0, {**ctx, "protected_rect": bounds, "protected_regions": [list(r) for r in regions]})
                action_views = lane(action_rows, read_box, False)
                if not action_views:
                    continue
                outcome_views = lane(outcome_rows, read_box, False) or (
                    lane(outcome_rows, read_box, True) if len(outcome_rows)>1 else None)
                if not outcome_views:
                    continue
                return {"views": views, "action_views": action_views, "outcome_views": outcome_views,
                        "labels": [{**v, "rect": list(v["rect"])} for v in labels],
                        "basis": "retained_original_context_with_phase_native_lenses",
                        "layout": "side" if side else "stack", "read_box": read_box,
                        "frame_box": list(_SAFE), "display_width_px": int(review),
                        "predicted_before": before, "predicted_after": [True for _ in labels],
                        **({"heading": heading} if heading else {})}
    return None
