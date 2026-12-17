"""A separate native reading column for an embedded host on wide canvases."""
from __future__ import annotations

import time

from .coherent_proof import _bounds, _padded
from .native_inspect import _similar
from .proof_layout import _contains
from .readability import _is_supported

_LEFT=[.05,.07,.49,.86]
_RIGHT=[.565,.175,.385,.65]
_FRAME=[.04,.06,.92,.88]


def _fit(crop, box, source, size, *, max_scale=float("inf")):
    """Center a source aperture in a slot without changing native aspect."""
    w,h=size
    sw,sh=source
    rw,rh=crop[2]*sw,crop[3]*sh
    scale=min(box[2]*w/rw,box[3]*h/rh,max_scale)
    dw,dh=rw*scale/w,rh*scale/h
    return [box[0]+(box[2]-dw)/2,box[1]+(box[3]-dh)/2,dw,dh],scale


def _has(label, frames, view, size, readable):
    return _contains(view["crop"],label["rect"]) and all(readable(label,frame,[view],size) for frame in frames)


def _lens(size, source, slot, owner, label, tight, glyph, frames, readable, crops):
    if glyph<=0:
        return None
    phone=min(320.,size[0])/size[0]
    for crop in crops:
        if not _contains(owner,crop) or not _contains(crop,tight["rect"]):
            continue
        viewport,scale=_fit(crop,slot,source,size,max_scale=12.5/(glyph*phone))
        if glyph*scale*phone<7.5:
            continue
        view={"crop":crop,"protected_rect":tight["rect"],"viewport":viewport}
        if _has(label,frames,view,size,readable) or _has(tight,frames,view,size,readable):
            return view
    return None


def _result_anchors(focus, ready, held, locate):
    owner=focus["result_rect"]
    rows=[(i,x) for i,x in enumerate(focus.get("critical_text",[])) if x["phase"]=="outcome"]
    if not 1<=len(rows)<=3:
        return None
    deadline=time.monotonic()+2.
    measured=[]
    for index,label in rows:
        rect,text=label["rect"],label["text"]
        if not _is_supported(text) or not _contains(owner,rect):
            return None
        a=locate(ready,rect,text,deadline-time.monotonic())
        b=locate(held,rect,text,deadline-time.monotonic())
        if not a or not b or not _similar(a[0],b[0]):
            return None
        combined=_bounds([a[0],b[0]])
        # OCR uses integer source pixels. Avoid inventing a fit when it
        # reports an unrelated fragment outside the approved region.
        if not _contains(owner,combined) or not _contains(rect,combined):
            return None
        tight={**label,"rect":_padded(combined,rect,(.005,.005),(.005,.005))}
        crops=[r for r in focus.get("related_result_rects",[])
               if _contains(owner,r) and _contains(r,rect)]
        crops.sort(key=lambda r:r[2]*r[3])
        crops.append(_padded(combined,owner,(.011,.012),(.013,.014)))
        measured.append((index,label,tight,min(a[1],b[1]),crops))
    return sorted(measured,key=lambda row:(row[2]["rect"][1],row[2]["rect"][0]))


def plan_side_read(clip,size,focus,heading,title_glyph,controls,anchored,frames,*,locate,readable):
    """Keep the whole registered host; magnify only confirmed original pixels."""
    w,h=size
    source=clip["w"],clip["h"]
    opening,action,ready,held=frames
    if min(w,h,*source)<=0 or w/h<1.5 or held is None:
        return None
    result=focus["result_rect"]
    host=focus["host_panel"]
    scope=_bounds([host["surface_rect"],result]) if host["surface_rect"]!=result else result
    control=focus["control_group_rect"]
    if not _contains([0.,0.,1.,1.],scope) or not all(
        _contains(scope,r) for r in (heading["rect"],control,result)
    ):
        return None
    viewport,scale=_fit(scope,_LEFT,source,size)
    phone=min(320.,w)/w
    glyph=title_glyph*scale*phone
    if glyph<6.1 or viewport[2]*w*phone<128 or viewport[3]*h*phone<67:
        return None
    host_view={"role":"result","crop":scope,"viewport":viewport,"protected_rect":scope,
               "visible_before_ready":True}
    if not _has(heading,frames,host_view,size,readable):
        return None

    # One native control owns the column. Other marked action words must
    # remain readable on the retained host rather than spilling into it.
    missing=[i for i,(label,tight) in enumerate(zip(controls,anchored))
             if not (_has(label,(action,),host_view,size,readable)
                     or _has(tight,(action,),host_view,size,readable))]
    if len(missing)>1:
        return None
    idx=missing[0] if missing else 0
    label,tight=controls[idx],anchored[idx]
    if not _contains(label["rect"],tight["rect"]):
        return None
    button=focus.get("rect")
    if not button or not (_contains(control,button) and _contains(button,tight["rect"])):
        return None
    crops=[button,tight["rect"]]
    x,y,span,height=_RIGHT
    # Native evidence and the eventual caption share bounds, not layers.
    column=[x+.01,y,span-.02,height]
    lens=_lens(size,source,column,button,label,tight,tight["glyph"],(action,opening),readable,crops)
    if not lens:
        return None
    action_view={"role":"host-action-lens-0","label_text":label["text"],**lens}

    rows=_result_anchors(focus,ready,held,locate)
    if not rows:
        return None
    gap=.035
    slot=(height-gap*(len(rows)-1))/len(rows)
    values=[]
    for row,(index,label,tight,glyph_size,crops) in enumerate(rows):
        available=[column[0],y+row*(slot+gap),column[2],slot]
        view=_lens(size,source,available,result,label,tight,glyph_size,(ready,held),readable,crops)
        if not view:
            return None
        values.append({"role":f"in-place-native-ready-{index}",**view,
                       "native_rect":tight["rect"],"label_index":index})

    evidence=[{"role":role,"protected_rect":r} for role,r in (
        ("host-heading",heading["rect"]),("control",control),("result",scope))]
    return {"views":[host_view],"proof_views":evidence,"host_layout":"side_read",
            "side_read_box":_RIGHT.copy(),"frame_box":_FRAME.copy(),"embedded":True,"result_in_place":True,
            "forecast_heading_glyph_px":round(glyph,3),"action_lenses":[action_view],
            "ready_lenses":{"views":values,"basis":"verified_native_ready_values_after_original_update",
                            "retain_native_stage":True}}
