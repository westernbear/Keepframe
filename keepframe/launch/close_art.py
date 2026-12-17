"""Keep the final emphasis on a real product outcome, not an obsolete control."""
from __future__ import annotations

import re
from unicodedata import east_asian_width

from .proof_layout import _contains


def _copy_parts(brand: str, approved: str):
    if not brand or not approved:
        return brand,approved
    # The same approved letterforms, just avoiding two identical brand marks.
    repeated=re.match(r"^"+re.escape(brand)+r"\s*[·:|]\s*(.+)$",approved,re.IGNORECASE)
    return (brand,repeated.group(1)) if repeated else (brand,approved)


def _size_copy(size, box, brand, phrase):
    W,H=size
    width,height=box[2]*W,box[3]*H
    unit=min(W,H)/1080.*(1.30 if H>W else 1.)
    scale=min(320.,W)/W
    def text_lines(text, px, uppercase_bias):
        words=text.split()
        if not words:
            return 0
        widths=[sum(1.03 if east_asian_width(ch) in {"W","F"} else
                    .67 if ch.isupper() or uppercase_bias else .57 for ch in word)*px for word in words]
        lines,remain=1,width
        for advance in widths:
            if advance>width:
                return 99
            if advance>remain:
                lines+=1
                remain=width
            remain-=advance+px*.30
        return lines

    for shrink in (1.,.94,.88,.82,.76,.70):
        head=max(19.,78*unit*shrink)
        mark=max(12.,35*unit*shrink) if brand else 0.
        gap=max(5.,12*unit)
        hn,bn=text_lines(phrase,head,False),text_lines(brand,mark,True)
        room=hn*head*1.12+(bn*mark*1.18+gap if brand else 0.)
        if hn<=2 and bn<=1 and room+max(3.,8*unit) <= height and head*scale >= 10.0:
            return {"headline_px":round(head,2),"brand_px":round(mark,2),"gap_px":round(gap,2)}
    return None


def plan_close_art(layout, clip, size, name, takeaway, labels, readable_before, required_before, duration):
    """Stage literal recorded proof and approved text in separate, validated regions."""
    if not takeover_valid(layout,takeaway):
        return None
    name,phrase=_copy_parts(name,takeaway)
    target=next((p for p in layout["panes"] if p["role"]=="result"),None)
    if not target:
        return None
    baseline_box=layout["copy_viewport"]
    x,y,w,h=baseline_box
    hero_x=target["viewport"][0]
    # Anchor the label to the visible product proof. If that would compress
    # the copy, the existing safe well remains the fallback.
    aligned=[max(x,hero_x),y,w-max(0.,hero_x-x),h]
    baseline_style=_size_copy(size,aligned,name,phrase)
    if not baseline_style:
        aligned=baseline_box
        baseline_style=_size_copy(size,aligned,name,phrase)
    default=({"copy":{"viewport":aligned,"brand":name,"headline":phrase,**baseline_style}}
             if baseline_style else None)
    if (readable_before < required_before-.005 or duration < 1.10 or
            any(item["phase"]=="outcome" and not _contains(target["crop"],item["rect"]) for item in labels)):
        return default

    W,H=size
    cw,ch=clip["w"],clip["h"]
    crop=target["crop"]
    iw,ih=cw*crop[2],ch*crop[3]
    start=target["viewport"][2]*W/iw
    options=[
        ([.07,.08,.86,.57],[.07,.687,.86,.232],"stacked_reveal"),
    ]
    if W/H>1.36:
        options.append(([.42,.09,.51,.77],[.067,.145,.31,.69],"side_reveal"))
    designs=[]
    for frame,copy,kind in options:
        x,y,w,h=frame
        factor=min(w*W/iw,h*H/ih)
        width,height=iw*factor/W,ih*factor/H
        if factor < start*1.15 or width*height < .23:
            continue
        left=x+(w-width)/2
        top=y+(h-height)*.43
        if kind=="stacked_reveal":
            # Follow the stable edge of the proof, not the page's centre line.
            copy=[left,copy[1],.93-left,copy[3]]
        type_spec=_size_copy(size,copy,name,phrase)
        if not type_spec:
            continue
        hold_lead=.055
        reach=min(.37,max(.27,duration*.26))
        designs.append((factor,{
            "copy":{"viewport":copy,"brand":name,"headline":phrase,**type_spec},
            "focus":{"pane":{**target,"viewport":[left,top,width,height]},
                     "start_s":hold_lead,"settle_s":hold_lead+reach,
                     "basis":"reframe_existing_native_result_after_control_read"},
        }))
    return max(designs,key=lambda item:item[0])[1] if designs else default


def takeover_valid(layout,takeaway):
    return bool(layout and isinstance(takeaway,str) and takeaway.strip() and layout.get("panes")
                and layout.get("copy_viewport"))
