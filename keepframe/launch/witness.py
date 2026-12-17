"""Editorial direction linked to a user's witnessed action in an uploaded recording."""
from __future__ import annotations

import math
from copy import deepcopy


def _number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _source_rect(value, label: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 4 or not all(_number(x) for x in value):
        raise ValueError(f"The {label} needs four finite source coordinates.")
    x, y, w, h = value
    if not (0 <= x < 1 and 0 <= y < 1 and .025 <= w <= 1 and .025 <= h <= 1
            and x + w <= 1 + 1e-8 and y + h <= 1 + 1e-8):
        raise ValueError(f"The {label} must stay within the recorded UI.")
    return list(value)


def _union_rect(a, b) -> list[float]:
    x, y = min(a[0], b[0]), min(a[1], b[1])
    return [x, y, max(a[0]+a[2], b[0]+b[2])-x, max(a[1]+a[3], b[1]+b[3])-y]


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
    takeaway = demo.get("takeaway")
    if isinstance(takeaway, str) and takeaway.strip():
        if marker is None or not out.get("outcome"):
            raise ValueError("A closing takeaway needs an annotated outcome and source timestamp.")
        out["takeaway"] = " ".join(takeaway.split())[:72]
    focus = demo.get("focus")
    if focus is not None:
        t = focus.get("at_s") if isinstance(focus, dict) else None
        rect = focus.get("rect") if isinstance(focus, dict) else None
        if not (_number(t) and marker is not None and start < t < marker):
            raise ValueError("The action focus must be after the selected start and before the outcome.")
        out["focus"] = {"at_s": t, "rect": _source_rect(rect, "action focus"), "source": "editor_annotation"}
        if focus.get("result_rect") is not None:
            out["focus"]["result_rect"] = _source_rect(focus["result_rect"], "result anchor")
        if focus.get("control_group_rect") is not None:
            group = _source_rect(focus["control_group_rect"], "control group")
            x,y,w,h = group
            ax,ay,aw,ah = out["focus"]["rect"]
            if not (x <= ax+1e-8 and y <= ay+1e-8 and x+w >= ax+aw-1e-8 and y+h >= ay+ah-1e-8):
                raise ValueError("The control group must contain the observed action and the complete option set.")
            out["focus"]["control_group_rect"] = group
        host=focus.get("host_panel")
        if host is not None:
            heading=host.get("heading_text") if isinstance(host,dict) else None
            if not isinstance(heading,str) or not 2<=len(heading.strip())<=56:
                raise ValueError("The native host heading needs 2–56 source text characters.")
            group=out["focus"].get("control_group_rect")
            if group is None or "result_rect" not in out["focus"]:
                raise ValueError("The host panel needs complete native controls and a marked original result.")
            title=_source_rect(host.get("heading_rect"),"host heading")
            surface=_source_rect(host.get("surface_rect"),"host surface")
            from .host_panel import host_relation

            annotation={"heading_text":" ".join(heading.split()),"heading_rect":title,"surface_rect":surface}
            relation=host_relation(annotation,group,out["focus"]["result_rect"])
            if not relation:
                raise ValueError("The host source must contain complete related areas or remain separate; partial overlap is unproven.")
            out["focus"]["host_panel"]={**annotation,"relation":relation}
        related_action = focus.get("related_action_rects")
        if related_action is not None:
            if not isinstance(related_action,list) or len(related_action)>2:
                raise ValueError("Use at most two original action context regions.")
            if related_action and "control_group_rect" not in out["focus"]:
                raise ValueError("The action context needs a complete control group.")
            if related_action:
                out["focus"]["related_action_rects"] = [
                    _source_rect(rect,"original action context") for rect in related_action]
        if focus.get("navigation") is True:
            if not all(key in out["focus"] for key in ("control_group_rect", "result_rect")):
                raise ValueError("A recorded navigation needs complete before controls and a marked after result.")
            out["focus"]["navigation"] = True
        critical = focus.get("critical_text")
        if critical is not None:
            if not isinstance(critical, list) or len(critical) > 4:
                raise ValueError("Mark no more than four critical native labels per recorded step.")
            normalized = []
            for item in critical:
                if not isinstance(item, dict) or item.get("phase") not in ("action","outcome"):
                    raise ValueError("A critical label needs a recorded action or outcome phase.")
                raw = item.get("text")
                if not isinstance(raw,str) or not (2 <= len(raw.strip()) <= 56):
                    raise ValueError("A critical native label needs between 2 and 56 characters.")
                normalized.append({"phase":item["phase"],"text":" ".join(raw.split()),
                                   "rect":_source_rect(item.get("rect"),"critical native label")})
            if normalized:
                out["focus"]["critical_text"] = normalized
        related = focus.get("related_result_rects")
        if related is not None:
            if not isinstance(related, list) or len(related) > 3:
                raise ValueError("Use up to three related result regions in the same recording.")
            if related and (not out["focus"].get("result_rect") or not out.get("outcome")):
                raise ValueError("A related result region needs the main result region and visible outcome.")
            if related:
                out["focus"]["related_result_rects"] = [_source_rect(rect, "related result region") for rect in related]
    intermediate=demo.get("intermediate_states")
    if intermediate is not None:
        if not isinstance(intermediate,list) or len(intermediate)>3 or "focus" not in out:
            raise ValueError("Mark at most three intermediate native states after a witnessed action.")
        latest=out["focus"]["at_s"]
        normalized=[]
        for item in intermediate:
            a,b,text=(item.get(k) for k in ("in_s","out_s","text")) if isinstance(item,dict) else (None,None,None)
            if not (_number(a) and _number(b) and latest<=a<b<=marker):
                raise ValueError("An intermediate state must be inside the recorded transition and before confirmed readiness.")
            if not isinstance(text,str) or not 2<=len(text.strip())<=56:
                raise ValueError("An intermediate native state needs 2–56 original text characters.")
            rect=_source_rect(item.get("rect"),"intermediate native state")
            normalized.append({"in_s":a,"out_s":b,"text":" ".join(text.split()),"rect":rect})
            latest=b
        if normalized:
            out["intermediate_states"]=normalized
    opening = demo.get("opening")
    if opening is not None:
        title = opening.get("text") if isinstance(opening,dict) else None
        at = opening.get("at_s") if isinstance(opening,dict) else None
        if (not isinstance(title,str) or not (2 <= len(title.strip()) <= 72) or not _number(at)
                or "focus" not in out or not start <= at < out["focus"]["at_s"]):
            raise ValueError("An opening needs approved copy and a recorded time before the focused action.")
        out["opening"] = {"text":" ".join(title.split()),"at_s":at}
    if demo.get("tighten_setup") is True:
        if "focus" not in out:
            raise ValueError("Tightening the setup needs an annotated action focus.")
        out["tighten_setup"] = True
    return out


def _clean_ordered_steps(raw, duration: float, times: list[float]) -> list[dict]:
    if not isinstance(raw, list) or not 2 <= len(raw) <= 6:
        raise ValueError("A recorded workflow needs two to six ordered steps.")
    steps = []
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict) or not {"in_s", "out_s"} <= item.keys():
            raise ValueError("Each step needs an explicit source start and end.")
        try:
            step = clean_demo_edit(item, duration)
        except ValueError as exc:
            raise ValueError(f"Recorded step {index}: {exc}") from exc
        if not step.get("action") or not step.get("outcome") or step.get("outcome_at_s") is None:
            raise ValueError("Each step needs a recorded action, a visible result and its source timestamp.")
        if step.get("takeaway") and index != len(raw):
            raise ValueError("Only the last recorded step can set the closing takeaway.")
        if step.get("opening") and index != 1:
            raise ValueError("Only the first recorded step can introduce an opening.")
        if steps and step["in_s"] < steps[-1]["out_s"] - 1e-7:
            raise ValueError("Recorded steps must stay in source order without overlap.")
        # Falling between sampled frames can make a narrow range unprovable.
        if times and not any(step["outcome_at_s"] - 1e-6 <= t <= step["out_s"] for t in times):
            raise ValueError(f"No product frame shows the annotated result in step {index}.")
        steps.append(step)
    return steps


def apply_witness_edits(board: dict, edits: dict) -> None:
    """Bind approved step ranges to original media; validate the whole plan before changing the board."""
    if not isinstance(edits, dict) or len(edits) > 30:
        raise ValueError("Demo witnesses must be an object keyed by uploaded clip id.")
    eligible: dict[str, list[dict]] = {}
    for shot in board["shots"]:
        if shot.get("template") == "ui_clip":
            clip_id = shot.get("evidence", {}).get("product", {}).get("clip_id")
            if isinstance(clip_id, str):
                eligible.setdefault(clip_id, []).append(shot)
    replacements = {}
    ids = {shot["id"] for shot in board["shots"]}
    new_steps = 0
    for clip_id, edit in edits.items():
        candidates = eligible.get(clip_id, [])
        if len(candidates) != 1 or not isinstance(edit, dict):
            raise ValueError(f"No single approved product recording for witness {clip_id!r}.")
        shot = candidates[0]
        params = shot["params"]
        clip = params["clip"]
        if "steps" not in edit:
            new = deepcopy(shot)
            new["params"]["demo"] = clean_demo_edit({**(params.get("demo") or {}), **edit}, clip["duration"])
            replacements[shot["id"]] = [new]
            continue
        steps = _clean_ordered_steps(edit["steps"], clip["duration"], clip.get("frame_times_s") or [])
        new_steps += len(steps)
        if new_steps > 12:
            raise ValueError("Use at most twelve witnessed steps in one launch.")
        segment = []
        for index, step in enumerate(steps, 1):
            new = deepcopy(shot)
            if index > 1:
                step_id = f"{shot['id']}-step{index}"
                if step_id in ids:
                    raise ValueError("Record step identifiers must be distinct.")
                ids.add(step_id)
                new["id"] = step_id
                new.update({"in": "cut", "td": 0.})
            # The real source path, frames and reference observation are copied from
            # the approved shot. A manifest only supplies editorial annotations.
            new["sequence"] = {"group": shot["id"], "index": index, "count": len(steps)}
            new["params"]["demo"] = step
            new["dur"] = step["out_s"] - step["in_s"] + step.get("end_hold_s", .25)
            segment.append(new)
        replacements[shot["id"]] = segment
    board["shots"] = [part for shot in board["shots"] for part in replacements.get(shot["id"], [shot])]


def validate_ordered_board(board: dict, approved: dict) -> None:
    expected = [s["id"] for s in approved["shots"] if s.get("sequence")]
    actual = [s["id"] for s in board["shots"] if s.get("sequence")]
    if actual != expected:
        raise ValueError("An approved workflow must keep its recorded steps in order.")
    groups: dict[str, list[dict]] = {}
    for shot in board["shots"]:
        if seq := shot.get("sequence"):
            group = groups.setdefault(seq["group"], [])
            step = shot["params"]["demo"]
            group.append(step)
    for part in groups.values():
        end = -1.
        for j, step in enumerate(part, 1):
            if (step["in_s"] < end - 1e-7 or not step.get("action") or not step.get("outcome")
                    or step.get("outcome_at_s") is None or (j<len(part) and step.get("takeaway"))
                    or (j>1 and step.get("opening"))):
                raise ValueError("The edited steps must still show the approved actions and outcomes in source order.")
            end = step["out_s"]


def protected_region(before, result, focus: list[float]) -> list[float]:
    """Bound visible contrast and state changes in real pixels, not UI semantics."""
    import cv2
    import numpy as np

    if before is None or result is None:
        return [0., 0., 1., 1.]  # An unobserved source may get focus, but no crop.
    h, w = before.shape[:2]
    if min(h, w) < 2 or before.shape != result.shape:
        return [0., 0., 1., 1.]
    sw = max(24, int(192 * w / max(h, w)))
    sh = max(24, int(192 * h / max(h, w)))
    a, b = (cv2.GaussianBlur(cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA), (3, 3), .65)
            for img in (before, result))
    gray_a, gray_b = (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) for img in (a, b))
    edges = (cv2.Canny(gray_a, 32, 85) > 0) | (cv2.Canny(gray_b, 32, 85) > 0)
    changed = (cv2.absdiff(a, b).max(axis=2) >= 17).astype(np.uint8)
    # Remove isolated cursor/codec noise, but retain small multi-pixel status pills.
    changed = cv2.morphologyEx(changed, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    x, y, bw, bh = focus
    lo_x, hi_x = min(x, .12), max(x + bw, .88)
    lo_y, hi_y = min(y, .10), max(y + bh, .90)
    for mask in (edges, changed):
        ys, xs = np.nonzero(mask)
        if len(xs) < 8:
            continue
        lo_x = min(lo_x, float(np.quantile(xs, .01)) / sw - .028)
        hi_x = max(hi_x, float(np.quantile(xs + 1, .99)) / sw + .028)
        lo_y = min(lo_y, float(np.quantile(ys, .01)) / sh - .028)
        hi_y = max(hi_y, float(np.quantile(ys + 1, .99)) / sh + .028)
    lo_x, hi_x = max(0., lo_x), min(1., hi_x)
    lo_y, hi_y = max(0., lo_y), min(1., hi_y)
    return [lo_x, lo_y, hi_x - lo_x, hi_y - lo_y]


def _read_frame(uri: str):
    from urllib.parse import urlparse
    from urllib.request import url2pathname

    import cv2

    parsed = urlparse(uri)
    if parsed.scheme != "file" or parsed.netloc:
        return None
    return cv2.imread(url2pathname(parsed.path), cv2.IMREAD_COLOR)


def _protected_source_region(clip: dict, before: int, result: int, focus: list[float]) -> list[float]:
    frames = clip["frames"]
    return protected_region(_read_frame(frames[before]), _read_frame(frames[result]), focus)


def _idle_setup_anchor(clip: dict, times: list[float], begin: float, action: float, words: int) -> tuple[float, str]:
    """Propose a shorter start only if the removed original frames show the same context."""
    import cv2
    import numpy as np

    lead = min(1.6, max(.9, .33 * words + .17))
    eligible = [(i, t) for i, t in enumerate(times) if begin <= t <= action - lead]
    if len(eligible) < 3 or eligible[-1][1] - begin < .4:
        return begin, "retain_readable_setup"

    frames = clip["frames"]
    anchor = None
    for i, _ in eligible:
        image = _read_frame(frames[i])
        if image is None:
            return begin, "retain_unverified_setup"
        image = cv2.resize(image, (144, 90), interpolation=cv2.INTER_AREA)
        image = cv2.GaussianBlur(image, (3, 3), .7)
        if anchor is None:
            anchor = image
            continue
        mask = (cv2.absdiff(anchor, image).max(axis=2) >= 18).astype(np.uint8)
        # Ignore codec grain and isolated cursor pixels; reject a material
        # earlier UI change in any sample, including states that later revert.
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        if float(mask.mean()) > .006:
            return begin, "retain_recorded_setup_change"
    return float(eligible[-1][1]), "trimmed_stable_setup"


def _retire_recorded_context(result, crop: list[float]) -> bool:
    """Detect visible structure which would cross a moving crop, not its meaning."""
    if result is None:
        return True  # A stationary context exit is safer if the pixels aren't available.
    import cv2
    import numpy as np

    w, h = 240, 144
    small = cv2.resize(result, (w, h), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 36, 96)
    x, y, rw, rh = crop
    edges[math.floor(h*y):math.ceil(h*(y+rh)), math.floor(w*x):math.ceil(w*(x+rw))] = 0
    # Ignore the encoded frame's own outer edge; compare density in local
    # neighborhoods so a small genuine status isn't averaged over the canvas.
    edges[:4] = edges[-4:] = 0
    edges[:, :5] = edges[:, -5:] = 0
    density = cv2.boxFilter((edges > 0).astype(np.float32), -1, (23,13), normalize=True)
    return bool(float(density.max(initial=0.)) >= .065)


def _detail_composition(source: dict, size, rect: list[float], minimum_gain: float = 1.30,
                        *, compound_native: bool = False) -> dict | None:
    """Fit an editor-approved result fragment and adjacent copy, or stay wide."""
    sw, sh = source["w"], source["h"]
    if rect[2] * rect[3] < .035 and not compound_native:
        return None  # A bare pill or icon lacks the required readable context.
    if min(rect[2]*sw,rect[3]*sh) < 24:
        return None  # No crop can restore missing spatial detail.
    w, h = size
    x, y, rw, rh = rect
    pad = .045
    x0, y0 = max(0., x - pad), max(0., y - pad)
    x1, y1 = min(1., x + rw + pad), min(1., y + rh + pad)
    cw, ch = sw * (x1 - x0), sh * (y1 - y0)
    wide_scale = min(w * (.92 if h>w else .88) / sw, h * .79 / sh)
    well = {"stack": (.075, .115, .85, .55 if w > h else .48), "side": (.061, .145, .52, .71)}
    candidates = []
    for name, (vx, vy, vw, vh) in well.items():
        if name == "side" and w / h < 1.38:
            continue
        factor = min(w * vw / cw, h * vh / ch, wide_scale * 3.)
        if factor < minimum_gain * wide_scale or cw*ch*factor*factor < .105*w*h:
            continue
        fw, fh = cw * factor, ch * factor
        left, top = (vx + (.5*vw - .5*fw/w), vy + (.5*vh - .5*fh/h))
        candidates.append((factor, {"layout": name, "crop": [x0, y0, x1-x0,y1-y0],
                                  "viewport": [left, top, fw/w, fh/h], "protected_rect": rect}))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def _paired_composition(source: dict, size, control, result, *, minimum_area: float = .21,
                        compact_text: bool = False) -> list[dict] | None:
    """Find separate, legible windows onto the same raw frame; never duplicate an overlapping view."""
    a, b = control, result
    shared = max(0., min(a[0]+a[2],b[0]+b[2])-max(a[0],b[0])) * max(0.,min(a[1]+a[3],b[1]+b[3])-max(a[1],b[1]))
    if shared > .14 * min(a[2]*a[3],b[2]*b[3]):
        return None
    sw, sh = source["w"], source["h"]
    w,h = size
    wide = min(w*(.92 if h>w else .88)/sw,h*.79/sh)
    slots = (
        ((.06,.12,.42,.64),(.52,.12,.42,.64)),
        ((.075,.075,.85,.35),(.075,.45,.85,.33)),
    )
    candidates = []
    for wells in slots:
        panes, gains, area = [], [], 0.
        for role, rect, (vx,vy,vw,vh) in zip(("control","result"),(a,b),wells):
            x,y,rw,rh = rect
            # Complete native text groups can be much shallower than artwork.
            # Their geometry, safe destination well, and real pixel evidence
            # govern scale; incidental adjacent UI must not consume the well.
            padding = max(.012,min(.033,.17*min(rw,rh))) if compact_text else .033
            x0,y0 = max(0.,x-padding),max(0.,y-padding)
            x1,y1 = min(1.,x+rw+padding),min(1.,y+rh+padding)
            cw,ch = sw*(x1-x0), sh*(y1-y0)
            factor = min(w*vw/cw,h*vh/ch)
            if not compact_text:
                factor = min(factor,3*wide)
            fw,fh = cw*factor/w,ch*factor/h
            if factor < 1.2*wide or fw*fh < .061:
                break
            gains.append(factor/wide)
            area += fw*fh
            panes.append({"role":role,"viewport":[vx+(vw-fw)/2,vy+(vh-fh)/2,fw,fh],
                          "crop":[x0,y0,x1-x0,y1-y0],"protected_rect":rect})
        if len(panes)==2 and area>=minimum_area:
            candidates.append((min(gains),panes))
    return max(candidates,key=lambda item:item[0])[1] if candidates else None


def _pre_navigation_composition(source: dict, size, focus: dict) -> list[dict] | None:
    """Show the original subject and full control on the current page only."""
    context = focus.get("related_action_rects") or []
    control = focus.get("control_group_rect")
    if not context or not control:
        return None
    subject = context[0]
    for rect in context[1:]:
        subject = _union_rect(subject,rect)
    # Two native UI strips need less canvas than an artwork/result spread.
    # Each aperture must still independently gain scale and keep its whole group.
    before = _paired_composition(source,size,subject,control,minimum_area=.15,compact_text=True)
    if not before:
        return None
    a,b = (pane["viewport"] for pane in before)
    if min(a[0]+a[2],b[0]+b[2]) > max(a[0],b[0]):
        extent = a[3]+b[3]+.053
        first = max(.10,.43-extent/2)
        a[1],b[1] = first,first+a[3]+.053
    return [{**before[1],"role":"control"},{**before[0],"role":"context"}]


def _wrapped_copy_height(name: str, takeaway: str, width: float, u: float) -> float:
    """Conservatively reserve both visible lines; actual text is measured again in the browser."""
    from unicodedata import east_asian_width

    def lines(text, px):
        if not text:
            return 0
        advance = sum(1.05 if east_asian_width(ch) in {"W", "F"} else .58 for ch in text)
        return max(1, math.ceil(advance * px / width))

    brand_px, takeaway_px = max(13., 42*u), max(20., 77*u)
    return (lines(name, brand_px)*brand_px*1.24 + lines(takeaway, takeaway_px)*takeaway_px*1.13
            + (max(8., 18*u) if name else 0.) + 8*u)


def _paired_close_composition(source: dict, size, primary, companion, name: str,
                              takeaway: str, fixed: dict | None, *, labels=(), frames=None,
                              explicit_readability_fit=False) -> dict | None:
    """Hold two source panes only if their complete evidence and approved copy fit."""
    w,h = size
    u = min(w,h)/1080*(1.3 if h>w else 1.)
    def make_layout(panes):
        if not panes:
            return None
        scale=panes[0]["viewport"][2]/panes[0]["crop"][2]
        if fixed and scale < 1.14 * fixed["viewport"][2]/fixed["crop"][2]:
            return None
        end=max(p["viewport"][1]+p["viewport"][3] for p in panes)
        top=end+.040
        remaining=.92-top
        type_scale=next((factor for factor in (1.,.89,.78,.71)
                         if remaining*h>=_wrapped_copy_height(name,takeaway,.84*w,u*factor)),None)
        if type_scale is None:
            return None
        return {"panes":panes,"copy_viewport":[.08,top,.84,remaining],"copy_type_scale":type_scale}

    usual=None if explicit_readability_fit else make_layout(_paired_composition(source,size,primary,companion))
    if not labels or not frames:
        return usual
    from .proof_layout import balanced_pairs, choose_native_layout

    # Reserve real closing type first. A wider evidence crop must not steal
    # reading room or downgrade a complete partner to decorative thumbnail.
    bottom=.92-.044-_wrapped_copy_height(name,takeaway,.84*w,u*.71)/h
    packs=balanced_pairs(source,size,primary,companion,bottom,legacy=(usual or {}).get("panes"),
                         compact_text=explicit_readability_fit)
    options=[p for option in packs if (p:=make_layout(option))]
    wide_scale=min(w*(.92 if h>w else .88)/source["w"],.79*h/source["h"])
    current=usual["panes"] if usual else [fixed or {"crop":[0.,0.,1.,1.],
                                                    "viewport":[0.,0.,wide_scale*source["w"]/w,1.]}]
    best=choose_native_layout(current,[x["panes"] for x in options],labels,frames,size)
    if not best:
        return usual
    planned=next(x for x in options if x["panes"] == best["panes"])
    return {**planned,"native_fit":{key:value for key,value in best.items() if key!="panes"}}


def _whole_result_composition(source: dict, size, protected: list[float],
                              name: str = "", takeaway: str = "") -> dict:
    """Find separate legal space for real evidence and approved closing copy."""
    w, h = size
    aspect = source["w"]/source["h"]
    u = min(w,h)/1080*(1.3 if h>w else 1.)
    safe_end, grace = .92, .047
    need = min(.48, (_wrapped_copy_height(name, takeaway, .84*w, u)+.03*h)/h)
    max_h = min(.71, safe_end-.07-grace-need)
    width = min(.88*w, max_h*h*aspect)
    height = width/aspect
    y = .07
    copy_top = max(.46, y+height/h+grace)
    alternatives = [(width, "stack", [(1.-width/w)/2, y, width/w, height/h],
                     [.08, copy_top, .84, safe_end-copy_top])]
    if w/h >= 1.38:
        copy = [.638,.115,.302,.77]
        needed = _wrapped_copy_height(name, takeaway, copy[2]*w, u)+.02*h
        if needed <= copy[3]*h:
            side_width = min(.544*w,.79*h*aspect)
            side_height = side_width/aspect
            alternatives.append((side_width,"side",[.058+(.544-side_width/w)/2,
                                                     .50-side_height/h/2,side_width/w,side_height/h],copy))
    _, layout, viewport, copy = max(alternatives,key=lambda option:option[0])
    return {"layout":layout,"crop":[0.,0.,1.,1.],"viewport":viewport,"copy_viewport":copy,
            "protected_rect":protected,"composition":"whole_result"}


def observed_navigation(before, after, control: list[float], result: list[float] | None = None) -> bool:
    """A native page change needs changed structure well beyond one focused control."""
    import cv2
    import numpy as np

    if before is None or after is None or before.shape != after.shape:
        return False
    w,h = 192,108
    a,b=(cv2.resize(img,(w,h),interpolation=cv2.INTER_AREA) for img in (before,after))
    gray=[cv2.cvtColor(img,cv2.COLOR_BGR2GRAY) for img in (a,b)]
    mask=((cv2.absdiff(a,b).max(axis=2)>24) |
          ((cv2.Canny(gray[0],38,96)>0) != (cv2.Canny(gray[1],38,96)>0)))
    def region(rect):
        x, y, rw, rh = rect
        return np.s_[math.floor(y*h):math.ceil((y+rh)*h), math.floor(x*w):math.ceil((x+rw)*w)]

    before_region_changed = float(mask[region(control)].mean())
    if result:
        # A replaced document in a static app shell may affect little of the
        # whole canvas. Require two distinct, materially replaced native zones.
        cx, cy, cw, ch = control
        rx, ry, rw, rh = result
        shared = max(0., min(cx+cw,rx+rw)-max(cx,rx))*max(0.,min(cy+ch,ry+rh)-max(cy,ry))
        if (shared <= .10*min(cw*ch,rw*rh) and before_region_changed >= .24
                and float(mask[region(result)].mean()) >= .24 and float(mask.mean()) >= .035):
            return True

    mask[region(control)] = False
    blocks = mask.reshape(6,18,8,24).mean(axis=(1,3)) > .065
    return (float(mask.mean()) >= .035 and int(blocks.sum()) >= 7
            and int(blocks.any(axis=1).sum())>=2 and int(blocks.any(axis=0).sum())>=2)


def _matches_native_panel(source: dict, rect: list[float], start_s: float, end_s: float) -> bool:
    """Refuse to match across unobserved or visibly different source states."""
    import cv2
    import numpy as np

    times = source["frame_times_s"]
    before = max((i for i, t in enumerate(times) if t <= start_s + 1e-6), default=None)
    after = max((i for i, t in enumerate(times) if t <= end_s + 1e-6), default=None)
    if before is None or after is None or before > after or end_s - start_s > 2.5:
        return False
    x, y, w, h = rect
    anchor = None
    for uri in source["frames"][before:after + 1]:
        img = _read_frame(uri)
        if img is None:
            return False
        ih, iw = img.shape[:2]
        panel = img[math.floor(y*ih):math.ceil((y+h)*ih), math.floor(x*iw):math.ceil((x+w)*iw)]
        if min(panel.shape[:2]) < 12:
            return False
        image = cv2.resize(panel, (224, 160), interpolation=cv2.INTER_AREA)
        if anchor is None:
            anchor = image
            continue
        mask = (cv2.absdiff(anchor, image).max(axis=2) >= 22).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        local = cv2.boxFilter(mask.astype(np.float32), -1, (17, 13))
        if float(mask.mean()) > .018 or float(local.max()) > .26:
            return False
    return anchor is not None


def _contains_rect(outer: list[float], inner: list[float]) -> bool:
    x, y, w, h = outer
    left, top, width, height = inner
    return x <= left + 1e-6 and y <= top + 1e-6 and x + w + 1e-6 >= left + width and y + h + 1e-6 >= top + height


def _viewport_safe_plane(view, protected):
    """Return an endpoint's normalized original image plane only if fully supported."""
    viewport,crop=view.get("viewport"),view.get("crop")
    if not all(isinstance(r,(list,tuple)) and len(r)==4 and
               all(_number(x) for x in r) and min(r[2:])>0 for r in (viewport,crop)):
        return None
    unit=[0.,0.,1.,1.]
    if not (_contains_rect(unit,viewport) and _contains_rect(unit,crop)
            and _contains_rect(crop,protected)):
        return None
    sx,sy=viewport[2]/crop[2],viewport[3]/crop[3]
    return [viewport[0]-crop[0]*sx,viewport[1]-crop[1]*sy,sx,sy]


def _continuable_native_plane(old, target, protected, seconds):
    """Check aperture, subject placement, and time before taking the moving cut.

    Planes and visible viewport edges are both linear in the same ease
    parameter. Every intermediate protected edge remains between the moving
    viewport edges whenever both endpoints agree. Scaling a changing crop
    instead is nonlinear and can leave the canvas even with safe endpoints.
    """
    a,b=(_viewport_safe_plane(v,protected) for v in (old,target))
    if a is None or b is None:
        return None,"protected_native_view_unsafe"
    size_step=max(abs(math.log(x/y)) for x,y in zip(a[2:],b[2:]))
    # An evidence shot needs enough time to retain the viewer's fixation.
    # This is a conservative default cost, not a quality score.
    if seconds<=0 or size_step>math.log(2.)*seconds/.38:
        return None,"native_reframe_too_fast"
    return [a,b],None


def link_stable_panel_handoffs(shots: list[dict], fps: float) -> None:
    """Connect consecutive cuts only when the same native result remains proven onscreen."""
    for current, following in zip(shots, shots[1:]):
        a, b = current.get("sequence"), following.get("sequence")
        if (not a or not b or a["group"] != b["group"] or b["index"] != a["index"]+1
                or following.get("in") != "cut"):
            continue
        pa, pb = current["params"], following["params"]
        da, db = pa.get("direction", {}), pb.get("direction", {})
        if da.get("coherent_proof") or db.get("coherent_proof"):
            continue  # The fixed native cluster is not either legacy aperture.
        paired, target = da.get("paired_panels"), db.get("present_frame")
        if not paired or not target or pa["clip"]["frames"] != pb["clip"]["frames"]:
            continue
        original = paired[1]
        protected = original["protected_rect"]
        if not _contains_rect(target["protected_rect"], protected):
            continue
        lead = max(da["play_out_s"] - da["play_in_s"], current["dur"] - .59)
        end = current["dur"] - 1. / fps
        if (end - lead < max(.32, 7. / fps)
                or not _matches_native_panel(pa["clip"], protected, da["play_out_s"], db["play_in_s"])):
            continue
        motion=lead+min(.15,.36*(end-lead))
        planes,reason=_continuable_native_plane(original,target,protected,end-motion)
        if planes is None:
            db["native_entry_cut"]={"reason":reason,"from_shot":current["id"],
                                    "retained_source_in_s":db["play_in_s"]}
            continue
        da["panel_handoff"] = {
            "target": {key: target[key] for key in ("crop", "viewport", "layout") if key in target},
            "source_planes":planes,"from_s":round(lead,6),"motion_s":round(motion,6),
            "until_s":round(end,6),"next_shot":following["id"],
        }
        db["panel_handoff_entry"] = current["id"]


def link_stable_split_entries(shots: list[dict], fps: float) -> None:
    """Split the old native image plane only if the incoming footage remains the same UI."""
    for prev, shot in zip(shots,shots[1:]):
        a,b=prev.get("sequence"),shot.get("sequence")
        if (not a or not b or a["group"] != b["group"] or b["index"] != a["index"]+1
                or shot.get("in")!="cut" or prev.get("template")!="ui_clip" or shot.get("template")!="ui_clip"):
            continue
        pp,sp=prev["params"],shot["params"]
        pa,pb=pp.get("direction",{}),sp.get("direction",{})
        if (pa.get("coherent_proof") or pb.get("coherent_proof")
                or not pb.get("paired_panels") or pb.get("pre_navigation_panels")
                or pp["clip"]["frames"] != sp["clip"]["frames"]
                or any(pa.get(key) for key in ("paired_panels","present_frame","detail"))):
            continue
        settling = max(.39, 9/fps)
        runway = pb.get("action_s",pb["play_in_s"])-pb["play_in_s"]
        if runway < settling+.68:
            continue
        if not _matches_native_panel(pp["clip"],[0.,0.,1.,1.],pa["play_out_s"],pb["play_in_s"]):
            continue
        pb["split_entry"]={"from_shot":prev["id"],"fade_s":min(.15,4/fps),"settled_s":settling}


def link_pinned_hero(shots: list[dict], size, fps: float) -> None:
    """Move the graphic's exact pixels before the cut, then pin them across it."""
    for previous, following in zip(shots,shots[1:]):
        p,q=previous["params"],following["params"]
        old,new=p.get("direction",{}),q.get("direction",{})
        split=new.get("split_entry")
        if (not split or split["from_shot"]!=previous["id"] or not old.get("observed_navigation")
                or old.get("detail") or old.get("present_frame") or old.get("paired_panels")):
            continue
        hero=next((pane for pane in new.get("paired_panels",[]) if pane["role"]=="result"),None)
        if not hero:
            continue
        w,h=size
        aspect=p["clip"]["w"]/p["clip"]["h"]
        original_width=min(w*(.92 if h>w else .88),h*.79*aspect)/w
        later_scale=hero["viewport"][2]/hero["crop"][2]
        if later_scale < 1.54*original_width or hero["viewport"][2]*hero["viewport"][3] < .16:
            continue
        marked=p.get("demo") or {}
        needs_complete_read=any(item["phase"]=="outcome" for item in (marked.get("focus") or {}).get("critical_text",[]))
        keep=max(.52,min(.84,.23+.13*len(marked.get("outcome","").split())))
        if needs_complete_read:
            keep=max(keep,float(old.get("outcome_read_s",0.)))
        ready=old["result_sample_s"]-old["play_in_s"]+keep
        end=previous["dur"]-1/fps
        start=max(ready,end-.49)
        if end-start < max(.34,8/fps):
            continue
        # The native readiness caption has its own legible area throughout the
        # navigation/hero beat; a camera move must not spend its read time.
        full_h=original_width*w/aspect/h
        clearance=min((1.-full_h)/2.,hero["viewport"][1])-.041
        type_u=min(w,h)/1080*(1.3 if h>w else 1.)
        text_min=_wrapped_copy_height("",marked.get("outcome") or "",.84*w,type_u*.53)/h
        if clearance-.076 < max(.082,text_min):
            continue
        old["hero_exit"]={"start_s":round(start,6),"settled_s":round(end,6),"pane":hero,
                          "caption_viewport":[.08,.076,.84,round(clearance-.076,6)],
                          "to_shot":following["id"]}
        split["pinned_hero"]=True


def _plan_opening(opening: dict, action: str, begin: float, fire: float) -> dict | None:
    """Use an approved before-state caption only if both distinct ideas have room."""
    start = max(begin, opening["at_s"])
    need = max(.8,min(3.,.35*len(opening["text"].split())))
    action_need = max(.8,min(3.,.35*len(action.split())))
    # Reserve whole review-sampling intervals so a sound edit isn't rejected
    # solely because its caption switches between two sampled display times.
    finish = start + math.ceil(need/.25)*.25 + .02
    if finish+action_need>fire:
        return None
    return {"text":opening["text"],"start_s":round(start,6),"end_s":round(finish,6),
            "source":"approved_opening_copy"}


def _result_read_budget(read_s: float, words: int, *, shared: bool) -> float:
    """A continuously visible result need not wait twice for the same words."""
    return min(.91,max(.63,words*.14)) if shared else read_s


def direct_recorded_edit(board: dict) -> None:
    """Propose a bounded action/result cut and reuse only that annotated payoff."""
    from .focus_ownership import integrate_orientation, restore_orientation

    restore_orientation(board)
    close = None
    payoff = None
    bridge = None
    altered = False
    fps = max(1., float(board.get("fps") or 30))
    for shot in board["shots"]:
        params = shot.get("params") or {}
        if shot.get("template") == "logo" and params.get("compact"):
            close = shot
            params.pop("payoff", None)
            params.pop("handoff", None)
            params.pop("closing_art", None)
        if shot.get("template") != "ui_clip":
            continue
        params.pop("direction", None)
        demo = params.get("demo") or {}
        if demo.get("focus") is None and not demo.get("takeaway") and not shot.get("sequence"):
            continue
        clip = params["clip"]
        demo = clean_demo_edit(demo, clip["duration"])
        params["demo"] = demo
        focus = demo.get("focus")
        times = clip.get("frame_times_s") or []
        if len(times) != len(clip.get("frames") or []):
            continue  # Don't time a focus on footage without sampled source timestamps.
        marker = demo["outcome_at_s"]
        begin, end = demo["in_s"], demo["out_s"]
        original_begin = begin
        rhythm = "keep_editor_range"
        if focus and demo.get("tighten_setup"):
            begin, rhythm = _idle_setup_anchor(clip, times, begin, focus["at_s"], len(demo.get("action", "").split()))
        if focus and (shot.get("sequence") or {}).get("index",0)>1 and times:
            from .action_entry import find_action_entry

            entry=find_action_entry(clip,begin,focus["at_s"],focus,demo.get("action") or "")
            if entry is not None:
                begin,rhythm=entry,"settled_native_action_destination"
        opening = demo.get("opening")
        if opening and begin > opening["at_s"]:
            begin, rhythm = opening["at_s"], "keep_approved_opening"
        opening_plan = _plan_opening(opening,demo.get("action") or "",begin,focus["at_s"]) if opening else None
        result_index = next((i for i, t in enumerate(times) if marker - 1e-6 <= t <= end), None)
        if result_index is None:
            continue
        result = float(times[result_index])
        result_rect = focus.get("result_rect") if focus else None
        companions = focus.get("related_result_rects", []) if focus else []
        control = focus.get("control_group_rect") if focus else None
        protected_regions = [region for region in [result_rect, control, *companions] if region is not None]
        proof_group = None
        for region in protected_regions:
            proof_group = _union_rect(proof_group, region) if proof_group else region
        # A fixed, enlarged control panel is preferable when it can show ALL
        # options and genuine results at once. Otherwise keep the full context.
        compound_native = bool(control and result_rect and any(
            item["phase"] == "outcome" and _contains_rect(result_rect, item["rect"])
            for item in focus.get("critical_text", [])))
        present = (_detail_composition(clip, board["size"], proof_group, 1.23, compound_native=compound_native)
                   if result_rect and control else None)
        if present:
            present.update({"view_mode":"fixed_control_panel", "protected_regions": protected_regions,
                            "composition":"complete_controls_and_result", "compound_native":compound_native})
        last_step = not shot.get("sequence") or shot["sequence"]["index"] >= shot["sequence"]["count"]
        together = result_rect
        for necessary in companions:
            together = _union_rect(together,necessary)
        paired = (_paired_composition(clip, board["size"], control, together)
                  if not last_step and control and result_rect and not present else None)
        framing = {}
        navigated = False
        if focus:
            before_index = max((i for i, t in enumerate(times) if begin <= t < focus["at_s"]), default=0)
            guard = _protected_source_region(clip, before_index, result_index, focus["rect"])
            if focus.get("navigation"):
                navigated = observed_navigation(_read_frame(clip["frames"][before_index]),
                                                 _read_frame(clip["frames"][result_index]), control, result_rect)
            if proof_group:
                guard = _union_rect(guard, proof_group)
            action = focus["at_s"]
            lead = min(.42, max(0., (action-begin) * .60))
            stable_lead = min(.19, lead * .56)
            framing = {"focus_rect": focus["rect"], "keep_rect": guard, "action_s": action,
                       "attention": {"source": "editorial_attention_not_a_press",
                                     "prepare_s": action - lead, "readable_s": action - stable_lead,
                                     "release_s": min(result, action + .20)}}
        before_navigation = _pre_navigation_composition(clip,board["size"],focus) if navigated else None
        # Include a little recorded progression after the result first appears;
        # the remainder is bounded reading time, not unrelated tails or freeze.
        tail = min(end, result + .55)
        words = len(demo.get("outcome", "").split())
        read = max(.95, min(2.5, words * .35 + .15))
        final_ui = len(board["shots"]) > 1 and shot is board["shots"][-2]
        ready_to_close = (final_ui and proof_group and demo.get("takeaway")
                          and board["shots"][-1]["template"] == "logo"
                          and board["shots"][-1]["params"].get("compact"))
        paired_close = None
        native_fit = None
        labels=focus.get("critical_text") or [] if focus else []
        frames=None
        if control and result_rect and labels and not navigated:
            # Sample the visible pre-click affordance and two verified native
            # result points separately, never a copy or recreated control.
            read_index=min(range(before_index+1),key=lambda i:abs(times[i]-max(begin,focus["at_s"]-.28)))
            hold_index=max((i for i,t in enumerate(times) if result<=t<=tail+1e-6),default=result_index)
            frames={"action":_read_frame(clip["frames"][read_index]),
                    "outcome":_read_frame(clip["frames"][result_index]),
                    **({"outcome_hold":_read_frame(clip["frames"][hold_index])} if hold_index!=result_index else {})}
            if not last_step and together:
                from .proof_layout import fit_witness_pair

                canvas_w,canvas_h=board["size"]
                canvas_scale=min(canvas_w*(.92 if canvas_h>canvas_w else .88)/clip["w"],.79*canvas_h/clip["h"])
                prior=paired or [present or {"crop":[0.,0.,1.,1.],
                    "viewport":[0.,0.,canvas_scale*clip["w"]/canvas_w,1.]}]
                native_fit=fit_witness_pair(clip,board["size"],control,together,prior,labels,frames,bottom=.80)
                if native_fit:
                    present=None
                    paired=native_fit["panes"]
        if ready_to_close and not navigated and compound_native and companions:
            related = companions[0]
            for region in companions[1:]:
                related = _union_rect(related, region)
            paired_close = _paired_close_composition(
                clip, board["size"], _union_rect(control,result_rect), related,
                board["shots"][-1]["params"].get("name") or "",demo["takeaway"],present,
                labels=labels,frames=frames)
        elif ready_to_close and not navigated and frames and together:
            paired_close = _paired_close_composition(
                clip,board["size"],control,together,board["shots"][-1]["params"].get("name") or "",
                demo["takeaway"],present,labels=labels,frames=frames,explicit_readability_fit=True)
        if paired_close:
            present = None
            paired = paired_close["panes"]
        # A control on the previous, replaced page is essential until navigation,
        # but must not dictate the reading scale of the separately witnessed result.
        after_group = together if navigated else proof_group
        if navigated and present:
            present = None
        detail = (dict(present) if ready_to_close and present else
                  _detail_composition(clip, board["size"], after_group, 1.04 if companions else 1.30)
                  if ready_to_close and (not control or navigated) else None)
        if ready_to_close and (companions or control) and detail is None and not paired_close:
            detail = _whole_result_composition(clip, board["size"], after_group,
                                               board["shots"][-1]["params"].get("name") or "", demo["takeaway"])
        if detail:
            detail["protected_regions"] = [result_rect,*companions] if navigated else protected_regions
            detail.setdefault("composition", "group_crop" if companions else "single_crop")
        # Let viewers register the full changed state. Then move once
        # towards the still-protected evidence; keep the same native pixels.
        duplicate_verified_copy = False
        if paired_close:
            from .readability import _words

            from .proof_layout import native_copy_forecast

            matching=next(((i,item) for i,item in enumerate(labels) if item["phase"]=="outcome"
                           and _words(item["text"])==_words(demo.get("outcome") or "")),None)
            if matching:
                i,item=matching
                prediction=(paired_close.get("native_fit") or {}).get("predicted_after")
                duplicate_verified_copy=(bool(prediction[i]) if prediction is not None else all(
                    native_copy_forecast(item,frames[moment],paired_close["panes"],board["size"])
                    for moment in ("outcome","outcome_hold") if moment in frames))
        read_before_close = _result_read_budget(read, words, shared=duplicate_verified_copy or bool(detail and present))
        if detail and present:
            onset = result - begin
            detail.update({"edge_transition":"fixed_control_panel", "context_fade_from_s":onset+.18,
                           "motion_from_s":onset,"start_s":onset})
        elif detail:
            full_read = min(.52, max(.36, .17 + .07 * words, 3.5 / fps))
            view_width = detail["viewport"][2]
            enlargement = view_width / detail["crop"][2]
            push = min(.36, max(.24, .22 + max(0., enlargement - .8) * .14))
            retire = _retire_recorded_context(_read_frame(clip["frames"][result_index]), detail["crop"])
            # Position-match the selected pixels first. The unselected area
            # leaves as one surface rather than running text into the frame edge.
            fade = max(.16, 3. / fps) if retire else 0.
            detail["edge_transition"] = "retire_context" if retire else "track"
            detail["context_fade_from_s"] = round(result - begin + full_read, 5)
            detail["motion_from_s"] = round(result - begin + full_read + fade, 5)
            detail["start_s"] = round(result - begin + full_read + fade + push, 5)
            read_before_close = full_read + fade + push + .16
        hold = max(.10, read_before_close - (tail - result))
        length = math.ceil((tail - begin + hold) * fps - 1e-8) / fps
        shot["dur"] = round(length, 4)
        inspection=None
        coherent=None
        if not final_ui and not navigated and result_rect and frames and not paired_close:
            outcome_labels=[(i,label) for i,label in enumerate(labels) if label["phase"]=="outcome"]
            opens=result-begin+.46
            settles=opens+.22
            if 2<=len(outcome_labels)<=3 and shot["dur"]-settles>=1.02:
                from .native_inspect import plan_inspection
                from .proof_layout import native_copy_forecast

                geometry=paired or ([present] if present else [])
                if not geometry or not all(native_copy_forecast(label,frames["outcome"],geometry,board["size"])
                                            for _,label in outcome_labels):
                    if (control and not companions and not focus.get("related_action_rects")
                            and focus["at_s"]-begin>=1.05 and "outcome_hold" in frames):
                        from .coherent_proof import plan_coherent

                        entry_index=min(range(before_index+1),key=lambda i:abs(times[i]-begin))
                        proof_frames={**frames,"early":_read_frame(clip["frames"][entry_index])}
                        coherent=plan_coherent(clip,board["size"],control,focus["rect"],result_rect,
                                               outcome_labels,proof_frames)
                    views=None if coherent else plan_inspection(
                        clip,board["size"],result_rect,[label for _,label in outcome_labels],
                        frames["outcome"],frames.get("outcome_hold",frames["outcome"]))
                    if views:
                        for view in views:
                            view["label_index"]=outcome_labels[view["label_index"]][0]
                        inspection={"open_s":round(opens,6),"settle_s":round(settles,6),"views":views,
                                    "basis":"verified_native_value_rasters_after_full_state"}
        host_plan=None
        if (ready_to_close and frames and not navigated and focus.get("host_panel")
                and all(_contains_rect(result_rect,i) for i in companions)):
            from .host_panel import plan_host_panel

            entry_index=min(range(before_index+1), key=lambda i:abs(times[i]-begin))
            host_plan=plan_host_panel(clip,board["size"],focus,_read_frame(clip["frames"][entry_index]),
                                      frames["action"],frames["outcome"],source_held=frames.get("outcome_hold"))
            if host_plan and (paired_close or host_plan.get("result_in_place")):
                host_plan["visible_result_hold_s"]=.52
                if host_plan.get("embedded"):
                    shared=host_plan["views"][0]
                    visible_at=round(result-begin,6)
                    present={**shared,"layout":"stack","view_mode":"fixed_control_panel",
                             "composition":"embedded_original_host","compound_native":True,
                             "protected_regions":[result_rect],
                             **({"side_read_box":host_plan["side_read_box"]} if host_plan.get("side_read_box") else {})}
                    detail={**present,"start_s":visible_at,"motion_from_s":visible_at,
                            "context_fade_from_s":visible_at,"edge_transition":"track"}
                    paired=None
                    paired_close=None
                else:
                    paired=[pane for pane in host_plan["views"] if pane["role"] in ("control","result")]
                    paired_close={**(paired_close or {"copy_viewport":[.07,.902,.86,.072],"copy_type_scale":.76}),
                                  "panes":paired}
                    detail=present=None
                lenses=host_plan.get("ready_lenses")
                opens=result-begin+.51
                settles=opens+.21
                if lenses and host_plan.get("embedded"):
                    from .host_panel import native_ready_timing

                    schedule=native_ready_timing(lenses,labels,result_s=result-begin,tail_s=tail-begin,
                                                 duration_s=shot["dur"],fps=fps)
                    if schedule:
                        shot["dur"]=round(schedule.pop("duration_s"),4)
                        hold=schedule.pop("end_hold_s")
                        inspection=schedule
                elif lenses and shot["dur"]-settles>=.87:
                    inspection={**lenses,"open_s":round(opens,6),"settle_s":round(settles,6)}
            else:
                host_plan=None
        phases=[]
        if demo.get("intermediate_states"):
            from .source_phase import observed_intermediate

            phases=observed_intermediate(clip,demo["intermediate_states"])
        if (frames and not host_plan and not coherent and not navigated and not inspection
                and not paired_close and not opening_plan and not focus.get("navigation")
                and (not final_ui or ready_to_close)
                and (focus.get("related_result_rects") or focus.get("host_panel"))):
            from .dense_stage import try_dense

            rescue = try_dense(
                clip,board["size"],focus,paired or ([present] if present else []),
                begin=begin,action=action,result=result,tail=tail,length=shot["dur"],fps=fps,
                close=bool(ready_to_close),protected=[v["rect"] for v in phases],
            )
            if rescue:
                (host_plan,present,detail,inspection,shot["dur"],hold),frames = rescue
                paired = native_fit = None
        copy_plan = None
        entry_hold = 0.
        if (frames and not coherent and not navigated and
                (host_plan or (paired and not paired_close and not inspection))):
            from .focus_ownership import attached_action, compact_pair, plan_copy

            host = host_plan or {}
            if host and not inspection and not opening_plan and not host.get("side_read_box"):
                attached = attached_action(host, focus, begin, fps, source=(clip["w"],clip["h"]),
                                               canvas=board["size"])
                if attached:
                    host["action_lenses"] = [attached]
                    entry_hold = attached["entry_hold_s"]
                    if entry_hold:
                        shot["dur"] = round(shot["dur"] + entry_hold, 4)
                        for key in ("start_s", "motion_from_s", "context_fade_from_s"):
                            detail[key] = round(detail[key] + entry_hold, 6)
            if paired and not host and not opening_plan:
                paired = compact_pair(paired, board["size"])
            copy_plan = plan_copy(
                demo, frames, host.get("views") or paired, board["size"],
                anchors=host.get("anchored_action_labels") or (), lenses=host.get("action_lenses") or (),
                outcome_lenses=inspection["views"] if inspection and inspection.get("retain_native_stage") else (),
            )
            if host and copy_plan["outcome"] == "editorial":
                # A distinct editorial sentence still owes a complete read.
                display = max(.8, min(3., .35 * words))
                min_duration = result - begin + entry_hold + math.ceil(display * 4) / 4 + 1./fps
                if shot["dur"] < min_duration:
                    shot["dur"] = round(math.ceil(min_duration*fps)/fps, 4)
                    hold = shot["dur"] - entry_hold - (tail - begin)
        params["direction"] = {"source": "editor_annotation", **framing, "result_sample_s": result,
                               **({"intermediate_native":phases} if phases else {}),
                               **({"host_context":host_plan} if host_plan else {}),
                               **({"copy_plan":copy_plan} if copy_plan else {}),
                               **({"entry_hold_s":entry_hold} if entry_hold else {}),
                               "play_in_s": begin, "play_out_s": tail, "outcome_read_s": read, "end_hold_s": hold,
                               "cut_idle_setup_s": round(begin-original_begin,4), "setup_reason": rhythm,
                               **({"opening":opening_plan} if opening_plan else {}),
                               **({"opening_reason":"kept" if opening_plan else "not_enough_action_read_time"} if opening else {}),
                               **({"native_result_supplies_copy":True} if duplicate_verified_copy else {}),
                               **({"detail": detail} if detail else {}),
                               **({"present_frame": present} if present else {}),
                               **({"paired_panels": paired} if paired and not navigated else {}),
                               **({"paired_close":paired_close} if paired_close else {}),
                               **({"native_fit":{k:v for k,v in native_fit.items() if k!="panes"}} if native_fit else {}),
                               **({"native_inspection":inspection} if inspection else {}),
                               **({"coherent_proof":coherent} if coherent else {}),
                               **({"observed_navigation":True} if navigated else {}),
                               **({"pre_navigation_panels":before_navigation} if before_navigation else {}),
                               **({"control_framing":"enlarged_complete_panel" if present else
                                   "paired_native_panels" if paired and not navigated else "full_context_retained"}
                                  if control else {}),
                               **({"outcome_framing": "detail" if detail else "wide_context_preserved"}
                                  if result_rect else {})}
        stage = None
        # Art direction follows the approved capture, never the style reference.
        # Keep every source time and proof aperture exactly as planned above.
        if focus and (before_navigation or present or paired or detail):
            from .demo_art import stage_presentation

            def load_window(lo, hi):
                indexes = [i for i, t in enumerate(times) if lo - 1e-6 <= t <= hi + 1e-6]
                return [_read_frame(clip["frames"][i]) for i in (indexes[0],indexes[-1])] if len(indexes)>1 else []

            original_views = before_navigation or paired or ([present] if present else [])
            stage = stage_presentation(
                board["size"], load_window(begin,min(focus["at_s"],begin+.55)),
                load_window(result,min(tail,result+.38)) if navigated else [],
                navigated, opening_plan, original_views,
            )
            if stage:
                params["direction"]["editorial_stage"] = stage
        altered = True
        if demo.get("outcome"):
            payoff = {"text": demo["outcome"], "from_shot": shot["id"], "from_sample_s": result,
                      "source": "editor_annotation",
                      **({"editor_takeaway": demo["takeaway"]} if demo.get("takeaway") else {})}
            last_sample = max((i for i, t in enumerate(times) if t <= tail + 1e-6), default=result_index)
            closing_theme = shot.get("theme")
            if stage:
                from .demo_art import final_theme

                closing_theme = final_theme(closing_theme,stage)
            bridge = {"source": "recorded_frame", "from_shot": shot["id"], "frame": clip["frames"][last_sample],
                      "width": clip["w"], "height": clip["h"], "source_time_s": times[last_sample],
                      "theme": closing_theme,
                      **({"result_rect": result_rect} if result_rect else {}),
                      **({"detail": detail} if detail else {}),
                      **({"paired": paired_close} if paired_close else {})}

    if not altered:
        return
    if close is not None and payoff:
        close["params"]["payoff"] = payoff
        if bridge is not None and close is board["shots"][-1] and len(board["shots"]) > 1 \
                and bridge["from_shot"] == board["shots"][-2]["id"]:
            close["params"]["handoff"] = {key: value for key, value in bridge.items() if key != "theme"}
            if bridge.get("theme"):
                close["theme"] = bridge["theme"]
            # The actual final recorded pixels carry over onto the same
            # canvas. Let this transition own the time instead of a reference wipe.
            close.update({"in": "cut", "td": 0.})
        detail = (close["params"].get("handoff") or {}).get("detail")
        lead = .19 if detail or (close["params"].get("handoff") or {}).get("paired") else (.36 if close["params"].get("handoff") else .12)
        words = len((payoff.get("editor_takeaway") or payoff["text"]).split())
        read_close = max(.85, min(2.45, words * .35))
        if detail and detail.get("composition") == "embedded_original_host":
            lead = .30
            read_close = math.ceil(max(.8, min(3., words * .35)) * 4) / 4
        # The first read and the close share the same pixels. Don't charge both
        # a full standalone pause if the original outcome remains visible.
        carried_pair = (close["params"].get("handoff") or {}).get("paired")
        if detail or carried_pair:
            direction = board["shots"][-2]["params"]["direction"]
            proof_start = detail["start_s"] if detail else direction["result_sample_s"] - direction["play_in_s"]
            visible_so_far = board["shots"][-2]["dur"] - proof_start
            read_close = max(read_close, direction["outcome_read_s"] - visible_so_far + 2./fps)
        close["dur"] = round(math.ceil((lead + read_close) * fps) / fps, 4)
        if carried_pair:
            from .close_art import plan_close_art

            proven=board["shots"][-2]["params"]
            old=proven["direction"]
            readable_before=board["shots"][-2]["dur"]-(old["result_sample_s"]-old["play_in_s"])
            art=plan_close_art(
                carried_pair,proven["clip"],board["size"],close["params"].get("name") or "",
                payoff.get("editor_takeaway") or "",
                (proven.get("demo",{}).get("focus") or {}).get("critical_text",[]),
                readable_before,old["outcome_read_s"],close["dur"],
            )
            if art:
                close["params"]["closing_art"]=art
    integrate_orientation(board)
    link_stable_panel_handoffs(board["shots"], fps)
    from .shared_stage import link_shared_stage

    link_shared_stage(board["shots"],board["size"],fps)
    link_stable_split_entries(board["shots"],fps)
    link_pinned_hero(board["shots"],board["size"],fps)
    position = 0.
    for shot in board["shots"]:
        shot["start"] = round(position, 4)
        position += shot["dur"]
    board["duration"] = round(position, 4)
    from .shot_grammar import assign_grammar

    assign_grammar(board)
    workflow = board.get("workflow")
    if isinstance(workflow, dict):
        workflow["planned_duration_s"] = board["duration"]
        workflow["unused_duration_s"] = round(max(0.0, workflow["requested_duration_s"] - position), 4)
        if any(s.get("sequence") for s in board["shots"]):
            workflow["witnessed_steps"] = [s["id"] for s in board["shots"] if s.get("sequence")]
            workflow["duration_overrun_s"] = round(max(0., position - workflow["requested_duration_s"]),4)
