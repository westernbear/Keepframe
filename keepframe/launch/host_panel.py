"""Arrange the original host panel, complete controls, and real new result."""
from __future__ import annotations

import time

from .proof_layout import _contains, native_copy_forecast
from .readability import _is_supported


def _positive_overlap(a,b):
    return all(max(a[i],b[i]) < min(a[i]+a[i+2],b[i]+b[i+2])-1e-6 for i in range(2))


def layout_host_panel(size,source,host,control,result, *, title_glyph_px, accept=None, result_bottom=.895):
    """Role-specific apertures with original aspect and a recognizable host."""
    w,h=size
    sw,sh=source
    if min(w,h,sw,sh,title_glyph_px)<=0:
        return None
    title,surface=host["heading_rect"],host["surface_rect"]
    same=max(abs(a-b) for a,b in zip(surface,result))<=.005
    if same:
        # A stable original product surface can change in place. Keep only
        # one raster aperture, covering both independently marked extents.
        from .coherent_proof import _bounds
        result=result if surface==result else _bounds([surface,result])
    rects=[title,control,result] if same else [title,control,surface,result]
    if any(not _contains([0.,0.,1.,1.],r) for r in rects) or any(
        _positive_overlap(a,b) for i,a in enumerate(rects) for b in rects[i+1:]
    ):
        return None
    dims=[(r[2]*sw,r[3]*sh) for r in rects]
    review=min(w,320)
    proposals=[]
    margin,max_width=.073*w,.854*w
    gap=.022*min(w,h)
    layouts=(("inline",.365,.468),("inline",.400,.433),("inline",.449,.384),
             ("wrapped",.62,.80),("split_body",.62,.70),("split_body",.62,.74),("split_body",.62,.79))
    for mode,title_width,control_width in layouts:
        branch=mode=="inline"
        proposed=[title_width*w,control_width*w]
        sizes=[]
        for i,((a,b),width) in enumerate(zip(dims,proposed)):
            limit=.155 if branch or i==0 else .235
            k=min(width/a,limit*h/b)
            sizes.append((a*k,b*k,k))
        (tw,th,ts),(cw,ch,cs)=sizes
        phone_h=title_glyph_px*ts*review/w
        if phone_h < 6.1:
            continue
        top=.15*h
        if branch:
            if tw+cw+gap>max_width+1e-7:
                continue
            start=top+max(th,ch)+gap
            header=[(margin,top,tw,th),(margin+max_width-cw,top,cw,ch)]
        else:
            start=top+th+ch+2*gap
            header=[(margin,top,tw,th),(margin,top+th+gap,cw,ch)]
        room=result_bottom*h-start-gap
        if same:
            if mode=="split_body":
                continue
            ra,rb=dims[2]
            scale=min(max_width/ra,room/rb)
            rw,rh=ra*scale,rb*scale
            if rw*review/w<125 or rh*review/w<43:
                continue
            coords=header+[(w/2-rw/2,start,rw,rh)]
            views=[{"role":role,"crop":r,"viewport":[x/w,y/h,a/w,b/h],
                    "protected_rect":r, **({"visible_before_ready":True} if role=="result" else {})}
                   for role,r,(x,y,a,b) in zip(("host-heading","control","result"),rects,coords)]
            candidate={"views":views,"host_layout":mode,"frame_box":[.05,.12,.90,.797],
                       "forecast_heading_glyph_px":round(phone_h,3),"result_in_place":True}
            proposals.append((phone_h+.8*rw/w+(.4 if branch else 0),candidate))
            continue
        pa,pb=dims[2]
        ra,rb=dims[3]
        preferred=min(.47*w/pa,.375*room/pb,.245*h/pb)
        required=max(91.*w/(review*pa),24.*w/(review*pb))
        player_scale=min(max(preferred,required),.59*w/pa,.665*room/pb,.38*h/pb)
        pw,ph=pa*player_scale,pb*player_scale
        if mode=="split_body":
            player_scale=min(max(required,preferred),.46*w/pa,room/pb)
            pw,ph=pa*player_scale,pb*player_scale
            result_scale=min((max_width-pw-gap)/ra,room/rb)
            rw,rh=ra*result_scale,rb*result_scale
            body=[(margin,start,pw,ph),(margin+pw+gap,start,rw,rh)]
        else:
            result_scale=min(max_width/ra,(room-ph)/rb)
            rw,rh=ra*result_scale,rb*result_scale
            body=[(w/2-pw/2,start,pw,ph),(w/2-rw/2,start+ph+gap,rw,rh)]
        if rw<.285*w or ph*review/w<22 or pw*review/w<90 or rh*review/w<34:
            continue
        coords=header+body
        views=[{"role":role,"crop":r,"viewport":[x/w,y/h,a/w,b/h],"protected_rect":r}
               for role,r,(x,y,a,b) in zip(("host-heading","control","host-surface","result"),rects,coords)]
        candidate={"views":views,"host_layout":mode,"frame_box":[.05,.12,.90,.797],
                   "forecast_heading_glyph_px":round(phone_h,3)}
        proposals.append((phone_h+.8*rw/w+(.4 if branch else 0),candidate))
    for _,proposal in sorted(proposals,key=lambda p:-p[0]):
        if accept is None or accept(proposal):
            return proposal
    return None


def plan_host_panel(clip,size,focus,source_open,source_action,source_ready,*,source_held=None,locate=None):
    """A source title persists across a true result before the editorial view changes."""
    from .native_inspect import _locate, _similar

    host=focus.get("host_panel")
    if not host or any(i is None for i in (source_open,source_action,source_ready)):
        return None
    text=host["heading_text"]
    if not _is_supported(text):
        return None
    read=locate or _locate
    deadline=time.monotonic()+2.1
    samples=[read(image,host["heading_rect"],text,deadline-time.monotonic())
             for image in (source_open,source_action,source_ready)]
    if any(i is None for i in samples) or not all(_similar(samples[0][0],i[0]) for i in samples[1:]):
        return None
    from .coherent_proof import _bounds, _padded
    word_aperture=_padded(_bounds([i[0] for i in samples]),host["heading_rect"],(.011,.012),(.011,.012))
    targeted={**host,"heading_rect":word_aperture}
    controls=[i for i in focus.get("critical_text",[]) if i["phase"]=="action"]
    if not controls:
        return None
    # A solid empty bar can look unchanged when the real button moved.
    # Independently pin the approved actual control words, not the average
    # palette of its host. A native action whose control disappeared/replaced
    # should take the existing navigation/fallback path.
    anchored=[]
    for label in controls:
        if not _is_supported(label["text"]) or not _contains(focus["control_group_rect"],label["rect"]):
            return None
        before=read(source_action,label["rect"],label["text"],deadline-time.monotonic())
        after=read(source_ready,label["rect"],label["text"],deadline-time.monotonic())
        if not before or not after or not _similar(before[0],after[0]):
            return None
        native=_padded(_bounds([before[0],after[0]]),label["rect"],(.0035,.005),(.004,.005))
        anchored.append({**label,"rect":native})
    heading={"text":text,"phase":"action","rect":word_aperture}
    def accepts(candidate):
        views=candidate["views"]
        return (native_copy_forecast(heading,source_action,views,size)
                and all(native_copy_forecast(original,source_action,views,size)
                        or native_copy_forecast(tight,source_action,views,size)
                        for original,tight in zip(controls,anchored)))
    plan=layout_host_panel(size,(clip["w"],clip["h"]),targeted,focus["control_group_rect"],focus["result_rect"],
                           title_glyph_px=min(i[1] for i in samples),accept=accepts)
    if not plan:
        return None
    if plan.get("result_in_place") and source_held is not None:
        missing=[x for x in focus.get("critical_text",[]) if x["phase"]=="outcome"
                 and not native_copy_forecast(x,source_ready,plan["views"],size)]
        if missing:
            footer=plan_inplace_footer(clip,size,{**focus,"host_panel":targeted},source_ready,source_held,
                                       accepts_layout=accepts,locate=read, title_glyph=min(i[1] for i in samples))
            if footer:
                plan=footer
    plan["heading_native_rect"]=word_aperture
    plan["heading_text"]=text
    plan["anchored_action_labels"]=anchored
    plan["basis"]="verified_source_heading_controls_and_result"
    return plan


def plan_inplace_footer(clip,size,focus,ready,held,*,accepts_layout,title_glyph,locate,readable=native_copy_forecast):
    """Use a separated original-pixel reading band only after the result settled."""
    from .coherent_proof import _bounds, _padded
    from .native_inspect import _similar

    rows=[(i,x) for i,x in enumerate(focus.get("critical_text",[])) if x["phase"]=="outcome"]
    if not 1<=len(rows)<=2 or any(not _contains(focus["result_rect"],x["rect"]) for _,x in rows):
        return None
    base=layout_host_panel(size,(clip["w"],clip["h"]),focus["host_panel"],focus["control_group_rect"],
                           focus["result_rect"],title_glyph_px=title_glyph,accept=accepts_layout,
                           result_bottom=.775)
    if not base or not base.get("result_in_place"):
        return None
    w,h=size
    review=min(320.,w)
    tail=time.monotonic()+1.65
    gutter=.033*w
    remaining=.82*w-gutter*(len(rows)-1)
    lane_width=remaining/len(rows)
    start=.085*w
    lenses=[]
    for index,label in rows:
        rect,text=label["rect"],label["text"]
        if not _is_supported(text):
            return None
        a=locate(ready,rect,text,tail-time.monotonic())
        b=locate(held,rect,text,tail-time.monotonic())
        if not a or not b or not _similar(a[0],b[0]):
            return None
        combined=_bounds([a[0],b[0]])
        native=_padded(combined,rect,(.005,.005),(.005,.005))
        chart=_padded(combined,focus["result_rect"],(.010,.012),(.012,.013))
        sw,sh=chart[2]*clip["w"],chart[3]*clip["h"]
        scale=min(lane_width/sw,.127*h/sh,12.5*w/(min(a[1],b[1])*review))
        if scale*min(a[1],b[1])*review/w <8.:
            return None
        view={"role":f"in-place-native-ready-{index}","crop":chart,"native_rect":native,"label_index":index,
              "viewport":[start/w,.790,sw*scale/w,sh*scale/h],"protected_rect":native}
        if not (readable({**label,"rect":native},ready,[view],size)
                and readable({**label,"rect":native},held,[view],size)):
            return None
        lenses.append(view)
        start+=lane_width+gutter
    return {**base,"ready_lenses":{"views":lenses,"basis":"verified_native_ready_values_after_original_update",
                                   "retain_native_stage":True}}
