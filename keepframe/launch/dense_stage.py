"""Schedule a gap-free native reading lane only after an all-label source proof."""
from __future__ import annotations

import math

from .dense_views import plan_dense_views
from .host_panel import _positive_overlap
from .proof_layout import _contains


def _minimum_read(views):
    return max(.8, min(3., .35 * max(len(v["label_text"].split()) for v in views)))


def schedule_dense(plan, focus, *, begin, action, result, tail, length, fps, close):
    if not plan or not plan["predicted_after"] or not all(plan["predicted_after"]):
        return None
    context, *extra = plan["views"]
    lane = plan["read_box"]
    actions = plan["action_views"]
    values = plan["outcome_views"]
    if (not actions or not values or not fps or not begin < action <= result < tail
            or action-begin < _minimum_read(actions)+1/fps or tail-result < .36
            or any(_positive_overlap(v["viewport"],lane) for v in plan["views"])
            or not all(_contains(lane,v["viewport"]) for v in (*actions,*values))):
        return None
    opens = result-begin
    settles = opens+max(.13,4/fps)
    reading = _minimum_read(values)
    duration = math.ceil(max(length,settles+reading+1/fps)*fps-1e-3)/fps
    hold = duration-(tail-begin)
    if not 0 <= hold <= .90+1e-6:
        return None
    surface = {**context,"role":"result","visible_before_ready":True}
    panes = [surface]
    proof = [{"role":"control","protected_rect":focus["control_group_rect"]},
             {"role":"result","protected_rect":focus["result_rect"]},
             {"role":"context","protected_rect":context["protected_rect"]}]
    host = {"views":panes, "proof_views":proof, "result_in_place":True,
            "dense":True, "embedded":True, "side_read_box":lane, "basis":plan["basis"],
            "source_forecast":{k:plan[k] for k in ("predicted_before","predicted_after")},
            "action_lenses":[{**v,"role":f"host-action-lens-{i}","protected_rect":v["native_rect"]}
                             for i,v in enumerate(actions)],
            "anchored_action_labels":[{"text":v["label_text"],"rect":v["native_rect"],"phase":"action"}
                                      for v in actions]}
    if heading := plan.get("heading"):
        host.update(heading_text=heading["text"],heading_native_rect=heading["rect"])
        proof.append({"role":"host-heading","protected_rect":heading["rect"]})
        if extra:
            host["fixed_heading"] = True
            panes.append({**extra[0],"role":"host-heading"})
    present = {**surface, "layout":plan["layout"], "view_mode":"fixed_control_panel",
               "composition":"embedded_original_host","compound_native":True,"side_read_box":lane}
    detail = None
    if close:
        detail = {**present,"start_s":opens,"motion_from_s":opens,
                  "context_fade_from_s":opens,"edge_transition":"track",
                  **({"heading_view":panes[1]} if host.get("fixed_heading") else {})}
    inspection = {"views":values,"retain_native_stage":True,"basis":plan["basis"],
                  "open_s":round(opens,6),"settle_s":round(settles,6),"read_s":reading}
    return host,present,detail,inspection,round(duration,4),hold


def try_dense(clip, size, focus, baseline, *, begin, action, result, tail, length, fps, close, protected):
    from .witness import _read_frame

    times = clip["frame_times_s"]
    first = [i for i,t in enumerate(times) if begin-1e-6 <= t < action-1e-6]
    last = [i for i,t in enumerate(times) if result-1e-6 <= t <= tail+1e-6]
    if len(first) < 2 or len(last) < 2:
        return None
    indices = {"early":first[0],"action":first[-1],"outcome":last[0],"outcome_hold":last[-1]}
    frames = {key:_read_frame(clip["frames"][i]) for key,i in indices.items()}
    if not baseline:
        w,h = size
        scale = min(.92*w/clip["w"],.79*h/clip["h"])
        baseline = [{"crop":[0.,0.,1.,1.],"viewport":[0.,0.,scale*clip["w"]/w,scale*clip["h"]/h]}]
    plan = plan_dense_views(clip,size,focus,baseline,frames,protected=protected)
    timing = schedule_dense(plan,focus,begin=begin,action=action,result=result,tail=tail,
                            length=length,fps=fps,close=close)
    return (timing,frames) if timing else None
