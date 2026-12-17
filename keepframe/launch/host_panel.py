"""Arrange the original host panel, complete controls, and real new result."""
from __future__ import annotations

import time

from .proof_layout import _contains, native_copy_forecast


def _positive_overlap(a,b):
    return all(max(a[i],b[i]) < min(a[i]+a[i+2],b[i]+b[i+2])-1e-6 for i in range(2))


def layout_host_panel(size,source,host,control,result, *, title_glyph_px, accept=None):
    """Role-specific apertures with original aspect and a recognizable host."""
    w,h=size
    sw,sh=source
    if min(w,h,sw,sh,title_glyph_px)<=0:
        return None
    title,surface=host["heading_rect"],host["surface_rect"]
    rects=[title,control,surface,result]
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
        pa,pb=dims[2]
        ra,rb=dims[3]
        room=.895*h-start-gap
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


def plan_host_panel(clip,size,focus,source_open,source_action,source_ready,*,locate=None):
    """A source title persists across a true result before the editorial view changes."""
    from .native_inspect import _locate, _similar
    from .readability import _is_supported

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
    for label in controls:
        if not _is_supported(label["text"]) or not _contains(focus["control_group_rect"],label["rect"]):
            return None
        before=read(source_action,label["rect"],label["text"],deadline-time.monotonic())
        after=read(source_ready,label["rect"],label["text"],deadline-time.monotonic())
        if not before or not after or not _similar(before[0],after[0]):
            return None
    heading={"text":text,"phase":"action","rect":word_aperture}
    def accepts(candidate):
        views=candidate["views"]
        return (native_copy_forecast(heading,source_action,views,size)
                and all(native_copy_forecast(label,source_action,views,size) for label in controls))
    plan=layout_host_panel(size,(clip["w"],clip["h"]),targeted,focus["control_group_rect"],focus["result_rect"],
                           title_glyph_px=min(i[1] for i in samples),accept=accepts)
    if not plan:
        return None
    plan["heading_native_rect"]=word_aperture
    plan["heading_text"]=text
    plan["basis"]="verified_source_heading_controls_and_result"
    return plan
