"""Plan one pinned composition from real controls and both native value states."""
from __future__ import annotations

from .proof_layout import _contains


MIN_REVIEW_GLYPH_PX=7.0
WORD_FRAME_PAD=(.004,.005)


def _bounds(rects):
    left, top = min(i[0] for i in rects), min(i[1] for i in rects)
    return [left, top, max(i[0]+i[2] for i in rects)-left, max(i[1]+i[3] for i in rects)-top]


def _padded(rect, limits, before=(.012,.014), after=(.021,.012)):
    x,y,w,h=rect
    ax,ay,aw,ah=limits
    left,top=max(ax,x-before[0]),max(ay,y-before[1])
    return [left,top,min(ax+aw,x+w+after[0])-left,min(ay+ah,y+h+after[1])-top]


def _overlap(a,b):
    x,y,w,h=a
    l,t,u,v=b
    return max(0.,min(x+w,l+u)-max(x,l))*max(0.,min(y+h,t+v)-max(y,t))


def fit_coherent_layout(size, source_size, control, values):
    """Keep a full control and both value states in a common, fixed visible cluster."""
    if not 2 <= len(values) <= 3 or not _contains([0.,0.,1.,1.],control):
        return None
    sw,sh=source_size
    w,h=size
    if min(w,h,sw,sh)<=0:
        return None
    action=_padded(control,[0.,0.,1.,1.],(.009,.008),(.009,.008))
    values=list(values)
    for value in values:
        if not all(_contains(value["roi"],state) for state in (value["before"],value["after"])):
            return None
    crops=[_padded(_bounds([value["before"],value["after"]]),value.get("limits",value["roi"]),(.012,.010),(.021,.013))
           for value in values]
    if any(_overlap(a,b)>1e-7 for i,a in enumerate([action,*crops]) for b in [action,*crops][i+1:]):
        return None
    review=min(320.,float(w))
    # The product plate, not three independent UI cards, is the only surround.
    # Both variants preserve native aspect ratios and render types at one scale.
    gutter=.019*w
    space=.835*w
    room=.71*h
    action_pw,action_ph=action[2]*sw,action[3]*sh
    action_scale=min(space/action_pw, .28*h/action_ph, 2.35*w/(3*review))
    glyph_min=min(v["glyph"] for v in values)
    value_max=13.3/max(1.,glyph_min)*w/review
    measure=[(x[2]*sw,x[3]*sh) for x in crops]
    options=[]
    for mode in ("together","stacked"):
        if mode=="together":
            scale=min(value_max,(space-gutter*(len(crops)-1))/sum(m[0] for m in measure),
                      (room-action_ph*action_scale-gutter)/max(m[1] for m in measure))
            body_height=max(m[1] for m in measure)*scale
        else:
            scale=min(value_max,space/max(m[0] for m in measure),
                      (room-action_ph*action_scale-gutter*len(crops))/sum(m[1] for m in measure))
            body_height=sum(m[1] for m in measure)*scale+gutter*(len(crops)-1)
        glyph=glyph_min*scale*review/w
        if glyph < MIN_REVIEW_GLYPH_PX:
            continue
        content_height=action_ph*action_scale+gutter+body_height
        # Give the line of action/result one shared left edge. Leave the title
        # band unoccupied even if the project does not supply approved copy.
        x=.0825*w
        y=.191*h+max(0., (room-content_height)*.24)
        control_viewport=[x/w,y/h,action_pw*action_scale/w,action_ph*action_scale/h]
        views=[{"role":"coherent-control","crop":action,"viewport":control_viewport,
                "protected_rect":control}]
        first=y+action_ph*action_scale+gutter
        row_x=x
        for v,crop,(a,b) in zip(values,crops,measure):
            before=_padded(v["before"],v["roi"],WORD_FRAME_PAD,WORD_FRAME_PAD)
            after=_padded(v["after"],v["roi"],WORD_FRAME_PAD,WORD_FRAME_PAD)
            views.append({"role":f"coherent-value-{v['label_index']}","label_index":v["label_index"],
                          "crop":crop,"native_rect":after,"before_native_rect":before,
                          "viewport":[row_x/w,first/h,a*scale/w,b*scale/h],
                          "protected_rect":_bounds([after,before]),
                          "forecast_glyph_css":round(v["glyph"]*scale*review/w,3)})
            if mode=="together":
                row_x+=a*scale+gutter
            else:
                first+=b*scale+gutter
        frame=_padded(_bounds([v["viewport"] for v in views]),[.048,.12,.904,.81],(.027,.028),(.027,.029))
        if any(not _contains(frame,v["viewport"]) for v in views):
            continue
        options.append((glyph+(0.4 if mode=="together" else 0.),{"views":views,"frame_box":frame,"layout":mode}))
    return max(options, key=lambda v:v[0])[1] if options else None


def _line(frame, rect, expected, limit):
    """Read a single measured native row, retaining the raster coordinates."""
    import csv
    import io
    import math
    import shutil
    import subprocess

    import cv2
    from .readability import _words

    executable=shutil.which("tesseract")
    if not executable or limit<=.07:
        return None
    h,w=frame.shape[:2]
    x,y,a,b=rect
    x0,y0=math.floor(x*w),math.floor(y*h)
    crop=frame[y0:math.ceil((y+b)*h),x0:math.ceil((x+a)*w)]
    if min(crop.shape[:2])<8:
        return None
    ok,img=cv2.imencode(".png",crop)
    if not ok:
        return None
    try:
        run=subprocess.run([executable,"stdin","stdout","-l","eng","--psm","6","tsv"],
                           input=img.tobytes(),capture_output=True,timeout=min(.85,limit),check=False)
    except (OSError,subprocess.TimeoutExpired):
        return None
    if run.returncode:
        return None
    rows={}
    for node in csv.DictReader(io.StringIO(run.stdout.decode("utf-8",errors="replace")),delimiter="\t"):
        text=_words(node.get("text",""))
        if not text:
            continue
        try:
            a,b,c,d=(int(node[k]) for k in ("left","top","width","height"))
            confidence=float(node["conf"])
        except (ValueError,TypeError,KeyError):
            continue
        row=tuple(node[k] for k in ("block_num","par_num","line_num"))
        rows.setdefault(row,[]).append((text,a,b,c,d,confidence))
    # A non-guessed before row must have a single clear line. A verified
    # result must match all words, not a substring of the wrong UI field.
    found=[]
    for words in rows.values():
        text=" ".join(z[0] for z in words)
        if (expected is not None and text!=_words(expected)) or min(z[5] for z in words)<36:
            continue
        a,b=min(z[1] for z in words),min(z[2] for z in words)
        c,d=max(z[1]+z[3] for z in words),max(z[2]+z[4] for z in words)
        found.append((text,[(x0+a)/w,(y0+b)/h,(c-a)/w,(d-b)/h],min(z[4] for z in words)))
    return found[0] if len(found)==1 else None


def _same_raster(a,b,rect, *, fraction=.095):
    import cv2
    from .action_entry import _crop

    a,b=_crop(a,rect),_crop(b,rect)
    if a is None or b is None or a.shape!=b.shape:
        return False
    return float((cv2.absdiff(a,b).max(axis=2)>25).mean()) <= fraction


def plan_coherent(clip,size,control,target,result,labels,samples,*,inspect=None):
    """Refuse from unknown source rows rather than recreating a result."""
    import time
    from .native_inspect import _similar
    from .proof_layout import partition_verified_result
    from .readability import _is_supported, _words

    if not all(obj is not None for obj in (control,target,result)) or not _contains(control,target):
        return None
    if not 2<=len(labels)<=3 or any(
        row["phase"]!="outcome" or not _is_supported(row["text"]) or not _contains(result,row["rect"])
        for _,row in labels
    ):
        return None
    prior,early,post,held=[samples.get(k) for k in ("action","early","outcome","outcome_hold")]
    if any(v is None for v in (prior,early,post,held)):
        return None
    if not (_same_raster(early,prior,control)
            and same_control_geometry(prior,post,control,target)
            and _same_raster(post,held,control)):
        return None
    read=inspect or _line
    deadline=time.monotonic()+3.
    layout_labels=[row for _,row in labels]
    limits=partition_verified_result(result,layout_labels) or [result]
    values=[]
    any_changed=False
    for number,row in labels:
        rect,expected=row["rect"],row["text"]
        if not _same_raster(early,prior,rect, fraction=.13):
            return None
        before=read(prior,rect,None,deadline-time.monotonic())
        after=read(post,rect,expected,deadline-time.monotonic())
        last=read(held,rect,expected,deadline-time.monotonic())
        if not (before and after and last and _similar(after[1],last[1])
                and _words(after[0])==_words(last[0])==_words(expected)):
            return None
        any_changed |= _words(before[0])!=_words(after[0])
        if abs(before[1][1]-after[1][1]) > .030:
            return None
        bounds=next((box for box in limits if _contains(box,rect)),rect)
        values.append({"label_index":number,"before":before[1],"after":last[1],"roi":rect,
                       "limits":bounds,"glyph":min(before[2],after[2],last[2]),
                       "prior_text":before[0],"result_text":last[0]})
    if not any_changed:
        return None
    plan=fit_coherent_layout(size,(clip["w"],clip["h"]),control,values)

    if plan and inspect is None and not _both_states_read(plan,size,clip,values,prior,held,bounds_from=labels):
        return None
    if plan:
        plan["basis"]="original_action_and_both_native_value_states"
    return plan


def _both_states_read(plan,size,clip,values,prior,held,*,bounds_from):
    """A geometric fit is insufficient; both actual source rasters must read at output review scale."""
    import math
    import time

    import cv2
    from .readability import _read_words, _words

    values={v["label_index"]:v for v in values}
    labels={index:item["rect"] for index,item in bounds_from}
    want=min(320.,float(size[0]))
    h,w=prior.shape[:2]
    deadline=time.monotonic()+2.3
    for view in plan["views"]:
        if view["role"]=="coherent-control":
            continue
        v=values[view["label_index"]]
        for frame,key,rect in ((prior,"prior_text",v["before"]),(held,"result_text",v["after"])):
            padded=_padded(rect,labels[view["label_index"]],WORD_FRAME_PAD,WORD_FRAME_PAD)
            x,y,a,b=padded
            crop=frame[math.floor(y*h):math.ceil((y+b)*h),math.floor(x*w):math.ceil((x+a)*w)]
            sx=view["viewport"][2]*want/(view["crop"][2]*w)
            dest=[max(1,round(crop.shape[1]*sx)),max(1,round(crop.shape[0]*sx))]
            if min(dest)<6 or deadline-time.monotonic()<.07:
                return False
            pixels=cv2.resize(crop,tuple(dest),interpolation=cv2.INTER_AREA if sx<1 else cv2.INTER_CUBIC)
            seen=_read_words(pixels,timeout=min(.6,deadline-time.monotonic()))
            if not seen or seen[1]<40 or _words(seen[0])!=_words(v[key]):
                return False
    return True


def same_control_geometry(before, after, group, target):
    """Verify shared control layout when native selection changes its palette."""
    import cv2
    import numpy as np

    from .action_entry import _crop

    if _same_raster(before,after,group,fraction=.32):
        return True
    a,b=_crop(before,group),_crop(after,group)
    if a is None or b is None or a.shape!=b.shape or min(a.shape[:2])<28:
        return False
    normal_w=256
    normal_h=max(40,min(192,round(normal_w*a.shape[0]/a.shape[1])))
    gx,gy,gw,gh=group
    x0,y0=max(0,round((target[0]-gx)*normal_w/gw)-2),max(0,round((target[1]-gy)*normal_h/gh)-2)
    x1=min(normal_w,round((target[0]+target[2]-gx)*normal_w/gw)+2)
    y1=min(normal_h,round((target[1]+target[3]-gy)*normal_h/gh)+2)
    if max(0,x1-x0)*max(0,y1-y0)>.64*normal_w*normal_h:
        return False

    def edges(frame):
        scaled=cv2.resize(frame,(normal_w,normal_h),interpolation=cv2.INTER_AREA)
        gray=cv2.cvtColor(scaled,cv2.COLOR_BGR2GRAY)
        # Pick local contrast but disregard gradient polarity: filling an
        # existing native option dark can invert its letters without moving it.
        gray=cv2.createCLAHE(clipLimit=2.1,tileGridSize=(8,4)).apply(gray)
        edge=cv2.Canny(cv2.GaussianBlur(gray,(3,3),.58),32,92)
        edge[y0:y1,x0:x1]=0
        edge[:2,:]=0
        edge[-2:,:]=0
        edge[:,:2]=0
        edge[:,-2:]=0
        return edge

    x,y=edges(a),edges(b)
    xi,yi=x>0,y>0
    n,m=int(xi.sum()),int(yi.sum())
    if min(n,m)<80:
        return False
    kernel=np.ones((3,3),np.uint8)
    # Outlines and distinct text landmarks must register in both directions.
    hit_x=xi & (cv2.dilate(y,kernel)>0)
    hit_y=yi & (cv2.dilate(x,kernel)>0)
    if min(float(hit_x.sum()/n),float(hit_y.sum()/m)) < .62:
        return False
    support=[]
    for row in range(3):
        for col in range(4):
            region=np.s_[row*normal_h//3:(row+1)*normal_h//3,col*normal_w//4:(col+1)*normal_w//4]
            if min(int(hit_x[region].sum()),int(hit_y[region].sum()))>=11:
                support.append((row,col))
    return len({r for r,_ in support})>=2 and len({c for _,c in support})>=2
