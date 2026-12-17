"""After showing the complete real result, magnify only its verified native words."""
from __future__ import annotations

import csv
import io
import math
import shutil
import subprocess
import time

import cv2

from .proof_layout import _contains, partition_verified_result
from .readability import _is_supported, _words


def _locate(frame, rect, expected, limit):
    executable=shutil.which("tesseract")
    if frame is None or executable is None or limit<=.060:
        return None
    width,height=frame.shape[1],frame.shape[0]
    x,y,w,h=rect
    x0,y0=math.floor(x*width),math.floor(y*height)
    data=frame[y0:math.ceil((y+h)*height),x0:math.ceil((x+w)*width)]
    if min(data.shape[:2])<7:
        return None
    ok,buf=cv2.imencode(".png",data)
    if not ok:
        return None
    try:
        available=subprocess.run([executable,"stdin","stdout","-l","eng","--psm","6","tsv"],input=buf.tobytes(),
                                 capture_output=True,timeout=min(.9,limit),check=False)
    except (OSError,subprocess.TimeoutExpired):
        return None
    if available.returncode:
        return None
    found=[]
    for row in csv.DictReader(io.StringIO(available.stdout.decode(errors="replace")),delimiter="\t"):
        try:
            if float(row.get("conf",-1))<37:
                continue
            text=_words(row.get("text",""))
            if not text:
                continue
            a,b,w,h=(int(row[n]) for n in ("left","top","width","height"))
            found.append((text,x0+a,y0+b,x0+a+w,y0+b+h,h))
        except (TypeError,ValueError):
            continue
    phrases=[]
    target=_words(expected)
    for i in range(len(found)):
        for j in range(i+1,min(len(found),i+10)+1):
            tokens=found[i:j]
            seen=" ".join(v[0] for v in tokens)
            if seen==target:
                l,t=min(v[1] for v in tokens),min(v[2] for v in tokens)
                r,b=max(v[3] for v in tokens),max(v[4] for v in tokens)
                phrases.append(([l/width,t/height,(r-l)/width,(b-t)/height],min(v[-1] for v in tokens)))
            if not target.startswith(seen):
                break
    return phrases[0] if len(phrases)==1 else None


def _similar(a,b):
    def iou():
        x,y,w,h=a
        l,t,r,bottom=b
        ins=max(0.,min(x+w,l+r)-max(x,l))*max(0.,min(y+h,t+bottom)-max(y,t))
        return ins/max(1e-8,w*h+r*bottom-ins)
    return iou()>=.84


def plan_inspection(clip, size, result, labels, onset, held, *, locate=None):
    """Propose two readable post-state source excerpts while keeping both label phrases authentic.

    Nothing in this function is proof of the encoded image. The renderer uses
    its measurements only after a whole original state has been witnessed.
    """
    if onset is None or held is None or len(labels)<2:
        return None
    if not all(item["phase"]=="outcome" and _is_supported(item["text"]) and _contains(result,item["rect"]) for item in labels):
        return None
    if len(labels)>3 or len({_words(q["text"]) for q in labels}) != len(labels):
        return None
    read=locate or _locate
    deadline=time.monotonic()+2.25
    w,h=size
    review=min(320.,float(w))
    sw,sh=clip["w"],clip["h"]
    # These are the first composited views in this phase. Use the genuine
    # negative space above the existing outcome-caption band rather than
    # limiting every label to an arbitrary fixed height.
    top_margin,bottom_limit,gap=.105,.844,.034
    slot=(bottom_limit-top_margin-(len(labels)-1)*gap)/len(labels)
    parts=partition_verified_result(result,labels)
    views=[]
    sorted_labels=sorted(enumerate(labels),key=lambda v:(round(v[1]["rect"][1]/.11),v[1]["rect"][0]))
    for row,(number,item) in enumerate(sorted_labels):
        early=read(onset,item["rect"],item["text"],deadline-time.monotonic())
        late=read(held,item["rect"],item["text"],deadline-time.monotonic())
        if not early or not late or not _similar(early[0],late[0]):
            return None
        x,y,r,b=late[0]
        x1,y1=x+r,y+b
        ax,ay,aw,ah=item["rect"]
        # Keep recorded antialiasing and field surroundings, not blank
        # plate-width gutters. The independent full context stays in the edit.
        tx,ty=max(ax,x-.012),max(ay,y-.009)
        tw,th=min(ax+aw,x1+.012)-tx,min(ay+ah,y1+.009)-ty
        local_region=next((part for part in parts or [] if _contains(part,item["rect"])),result)
        gx,gy,gw,gh=local_region
        left,top=max(gx,tx-.017),max(gy,ty-.026)
        right,bottom=min(gx+gw,tx+tw+.025),min(gy+gh,ty+th+.011)
        crop=[left,top,right-left,bottom-top]
        max_factor=min(.86*w/(crop[2]*sw),slot*h/(crop[3]*sh))
        glyph_css=late[1]*max_factor*review/w
        if glyph_css < 8.4:
            return None
        preferred=12.6/max(1,late[1])*w/review
        factor=min(max_factor,preferred)
        ww,hh=crop[2]*sw*factor/w,crop[3]*sh*factor/h
        views.append({"label_index":number,"native_rect":[tx,ty,tw,th],"crop":crop,
                      "role":f"inspect-{number}",
                      "viewport":[.09,top_margin+row*(slot+gap)+(slot-hh)/2.,ww,hh]})
    return views
