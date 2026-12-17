"""Carry a verified, unchanging part of the app across two related changes."""
from __future__ import annotations

from .focus_ownership import _project, register_lens
from .host_panel import _positive_overlap
from .proof_layout import _contains, native_copy_forecast


def _registered(before, after):
    """Detect content changes on a still landmark, not a pan or a replacement."""
    import cv2
    import numpy as np

    if (before is None or after is None or before.shape != after.shape
            or min(before.shape[:2]) < 20 or min(before.std(),after.std()) < 6):
        return False
    diff = cv2.absdiff(before, after)
    if np.mean(diff.max(axis=2) >= 22) > .018:
        return False
    # Some symbols can change when the control updates. Require the entire
    # textured panel to remain highly correlated at its exact position.
    return float(cv2.matchTemplate(before, after, cv2.TM_CCOEFF_NORMED)[0,0]) >= .96


def _motionless_landmark(clip, rect, a, b):
    from .action_entry import _crop
    from .witness import _read_frame

    if b-a > 2.5 or b < a:
        return False
    times = clip["frame_times_s"]
    start = max((i for i,t in enumerate(times) if t <= a+1e-6),default=None)
    stop = max((i for i,t in enumerate(times) if t <= b+1e-6),default=None)
    if start is None or stop is None or start >= stop:
        return False
    def crop(index):
        source = _read_frame(clip["frames"][index])
        return _crop(source, rect) if source is not None else None
    reference = crop(start)
    return all(_registered(reference, crop(i)) for i in range(start+1,stop+1))


def _stable(clip, rect, points):
    """Require textured captured content in every adjacent source interval."""
    from .action_entry import _crop
    from .witness import _matches_native_panel, _read_frame

    times = clip["frame_times_s"]
    index = max((i for i, t in enumerate(times) if t <= points[0] + 1e-6), default=None)
    if index is None:
        return False
    source = _read_frame(clip["frames"][index])
    raw = _crop(source, rect) if source is not None else None
    if raw is None or raw.std() < 6:
        return False
    return all(_matches_native_panel(clip, rect, a, b) for a, b in zip(points, points[1:]))


def _readable(clip, label, moments, view, size):
    from .witness import _read_frame

    for moment in moments:
        i = max((i for i, t in enumerate(clip["frame_times_s"]) if t <= moment + 1e-6), default=None)
        if i is None or not native_copy_forecast(label, _read_frame(clip["frames"][i]), [view], size):
            return False
    return True


def _lens(role, source, surface, forbidden, dimensions, size):
    """Enlarge an entire original widget over itself, never its sibling."""
    rest = _project(source, surface)
    x, y, w, h = surface["viewport"]
    for scale in (1.8, 1.65, 1.50, 1.35):
        factor = min(scale, .45/rest[2])
        ww = rest[2]*factor
        hh = ww * size[0] * source[3] * dimensions[1] / (size[1]*source[2]*dimensions[0])
        if factor < 1.25 or ww*hh < .012 or ww > w or hh > h:
            continue
        left = min(max(x, rest[0]-(ww-rest[2])/2), x+w-ww)
        top = min(max(y, rest[1]-(hh-rest[3])/2), y+h-hh)
        provisional = {"role":role,"crop":source,"protected_rect":source,
                       "viewport":[left,top,ww,hh],"rest_viewport":rest}
        view = register_lens(provisional, dimensions, size, surface["viewport"])
        if view is not None:
            provisional["viewport"] = view
        candidate = provisional["viewport"]
        if not _contains(candidate, rest) or any(_positive_overlap(other, candidate) for other in forbidden):
            continue
        return provisional
    return None


def plan_landmarks(previous, following, size, *, stable=_stable, readable=_readable,
                   registered=_motionless_landmark):
    """Use a later, explicitly marked original host only when already present.

    The heading, independent pictorial anchor and the prior result must all
    be visible at their original coordinates. A text coincidence is not enough.
    """
    a, b = previous.get("sequence"), following.get("sequence")
    if (not a or not b or a["group"] != b["group"] or b["index"] != a["index"]+1
            or previous.get("template") != "ui_clip" or following.get("template") != "ui_clip"
            or following.get("in") != "cut"):
        return None
    p, q = previous["params"], following["params"]
    d, nxt = p.get("direction") or {}, q.get("direction") or {}
    host = nxt.get("host_context") or {}
    if (not host.get("embedded") or not host.get("heading_text") or host.get("side_read_box")
            or not d.get("paired_panels") or d.get("native_inspection") or d.get("coherent_proof")
            or d.get("paired_close") or d.get("pre_navigation_panels") or d.get("panel_handoff")
            or d.get("copy_plan") != {"action":"native","outcome":"native"}
            or p["clip"]["frames"] != q["clip"]["frames"]):
        return None
    focus, future = p["demo"]["focus"], q["demo"]["focus"]
    if focus.get("related_result_rects") or focus.get("related_action_rects"):
        return None
    labels = focus.get("critical_text") or []
    if len(labels) != 2 or {k["phase"] for k in labels} != {"action","outcome"}:
        return None
    surface = host["views"][0]
    crop = surface["crop"]
    control, result = focus["control_group_rect"], focus["result_rect"]
    title = host["heading_native_rect"]
    if not all(_contains(crop,r) for r in (title,control,result,future["rect"])):
        return None
    anchors = [r for r in future.get("related_result_rects", []) if _contains(crop,r)
               and min(r[2:]) >= .08 and r[2]*r[3] >= .012
               and not any(_positive_overlap(r,s) for s in (title,control,result,future["rect"]))]
    if not anchors:
        return None
    anchor = max(anchors,key=lambda r:r[2]*r[3])
    points = [d["play_in_s"], d["action_s"]-.16, d["result_sample_s"],
              d["play_out_s"], nxt["play_in_s"], nxt["action_s"]-.12]
    clip = p["clip"]
    if (any(b < a for a,b in zip(points, points[1:])) or
            not stable(clip,title,points) or not stable(clip,anchor,points[:2])
            or not stable(clip,anchor,points[2:])
            or not registered(clip,anchor,points[1],points[2])
            or not all(stable(clip, rect, points[3:5]) for rect in (control,result))):
        return None
    free = [_project(r,surface) for r in (anchor,title,future["rect"],*future.get("related_result_rects",[]))]
    views = [{**surface,"role":"registered-host","protected_rect":anchor}]
    measured = {"text":host["heading_text"],"rect":title,"phase":"action"}
    if not readable(clip,measured,[points[0],points[3]],surface,size):
        return None
    for role, phase, source, moments in (
        ("control", "action", control, points[:2]),
        ("result", "outcome", result, points[2:4]),
    ):
        mark = next(i for i in labels if i["phase"] == phase)
        if not _contains(source,mark["rect"]):
            return None
        view = _lens(role,source,surface,free,(clip["w"],clip["h"]),size)
        if not view or not readable(clip,mark,moments,view,size):
            return None
        free.append(view["viewport"])
        views.append(view)
    return {"views":views,"layout":"registered_host","basis":"same_source_identity_and_landmark",
            "heading":measured,"next_shot":following["id"]}


def link_shared_stage(shots, size, fps=None):
    for previous, following in zip(shots,shots[1:]):
        proposal = plan_landmarks(previous,following,size)
        if not proposal:
            continue
        d = previous["params"]["direction"]
        if d.get("opening"):
            from .demo_art import opening_placement

            x,y,w,h = proposal["views"][0]["viewport"]
            text = d["opening"]["text"]
            fit = opening_placement(size, text, [[x,y,w,h]])
            if not fit:
                fit = opening_placement(size, text, [[x,1-y-h,w,h]])
                if not fit:
                    continue
                box = fit["box"]
                box[1] = round(1-box[1]-box[3],6)
            d.setdefault("editorial_stage",{})["lockup"] = {
                **fit,"text":text,"font_fraction":fit["font_px"]/size[0]}
        d["coherent_proof"] = proposal
        d.pop("paired_panels", None)
        d.pop("native_fit", None)
        d["control_framing"] = "registered_native_host"
        nxt = following["params"]["direction"]
        nxt.pop("native_entry_cut", None)
        nxt["registered_entry"] = previous["id"]
        if fps and direct_transfer(previous,following,proposal,fps):
            proposal["directed"] = True


def direct_transfer(previous, following, proof, fps, *, stable=_stable):
    """Release the prior widgets, establish a bare host, then lead into a real press.

    Any additional source time comes from the approved, previously trimmed
    setup. No interpolated product frames and no new hold at the action.
    """
    import math

    params = following["params"]
    d = params["direction"]
    host = d["host_context"]
    lenses = host.get("action_lenses") or []
    if (not fps or fps < 15 or d.get("native_inspection") or d.get("opening")
            or len(lenses) != 1 or not lenses[0].get("rest_viewport")
            or d.get("copy_plan",{}).get("action") != "native"
            or len(proof.get("views",[])) != 3 or not d.get("detail")):
        return False
    lens = lenses[0]
    begin = params["demo"]["in_s"]
    action = d["action_s"]
    release = min(.28,d["result_sample_s"]-action)
    needed = max(.8,min(3.,.35*len(lens["label_text"].split())))
    until = begin + max(.19,5/fps)
    unmasked = until + 1.5/fps
    expand = unmasked + 1.5/fps
    expanded = expand + max(.22,5/fps)
    if (expanded+needed > action or release < 4/fps or begin > d["play_in_s"]
            or d["play_in_s"]-begin > .75):
        return False
    # The incoming emphasis must not obscure the prior mark, even as
    # that mark returns to normal. Both strokes use the same original plane.
    carried = proof["views"][1:]
    old_out = previous["params"]["direction"]["play_out_s"]
    points = [old_out,begin,d["play_in_s"]]
    if old_out > begin or any(
        _positive_overlap(v["rest_viewport"],lens["viewport"])
        or _positive_overlap(v["viewport"],lens["rest_viewport"])
        or not stable(params["clip"],v.get("crop"),points) for v in carried
    ):
        return False
    change = d["play_in_s"]-begin-d.get("entry_hold_s",0.)
    new_duration = math.ceil((following["dur"]+change)*fps-1e-3)/fps
    for key in ("start_s", "motion_from_s", "context_fade_from_s"):
        d["detail"][key] = round(d["detail"][key]+change,6)
    d.pop("entry_hold_s",None)
    lens.pop("entry_hold_s",None)
    lens.update(expand_s=expand, expanded_s=expanded, unmasked_s=unmasked,
                rest_s=action+release, return_s=release)
    d.update(play_in_s=begin,cut_idle_setup_s=0.,setup_reason="original_setup_for_verified_transfer",
             end_hold_s=new_duration-(d["play_out_s"]-begin),
             registered_transfer={"panes":carried,"until_s":until})
    following["dur"] = round(new_duration,4)
    return True
