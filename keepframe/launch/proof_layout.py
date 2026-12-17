"""Choose among honest native-pixel apertures before the final 320 px proof audit."""
from __future__ import annotations

import math
import time

import cv2

from .readability import _is_supported, _read_words, _words


def _contains(outer, inner) -> bool:
    x,y,w,h = outer
    a,b,r,s = inner
    return a>=x-1e-8 and b>=y-1e-8 and a+r<=x+w+1e-8 and b+s<=y+h+1e-8


def _scale_for(panes, label):
    # Candidate score is the exact source-image scale of a containing viewport,
    # not the area of the surrounding branded rectangle.
    found = [p["viewport"][2]/p["crop"][2] for p in panes if _contains(p["crop"],label["rect"])]
    return max(found, default=0.)


def _crop(frame, box):
    x,y,w,h = box
    sh,sw = frame.shape[:2]
    return frame[math.floor(y*sh):math.ceil((y+h)*sh),math.floor(x*sw):math.ceil((x+w)*sw)]


def _matches(ocr, rgb, target, threshold):
    if min(rgb.shape[:2]) < 5:
        return False
    seen=ocr(rgb)
    return None if seen is None else seen[1]>=threshold and f" {target} " in f" {_words(seen[0])} "


def _bounded_ocr(seconds):
    deadline=time.monotonic()+seconds
    def read(image):
        left=deadline-time.monotonic()
        return _read_words(image,timeout=min(1.0,left)) if left>.065 else None
    return read


def _source_item(label, source, ocr):
    if source is None or not _is_supported(label["text"]):
        return None
    crop=_crop(source,label["rect"])
    exact=_words(label["text"])
    identified=_matches(ocr,crop,exact,48)
    if identified is False and min(crop.shape[:2])>=5:
        identified=_matches(ocr,cv2.resize(crop,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC),exact,48)
    return (label,source.shape[1],crop,exact) if identified else None


def _projected_label(item, panes, width):
    label,sw,crop,_=item
    scale=_scale_for(panes,label)*width/sw
    return math.floor(crop.shape[1]*scale),math.floor(crop.shape[0]*scale)


def native_copy_forecast(label, source, panes, size) -> bool:
    """Require positive evidence before shortening a duplicate result caption."""
    read=_bounded_ocr(.85)
    item=_source_item(label,source,read)
    if not item:
        return False
    w,h=_projected_label(item,panes,min(size[0],320))
    if min(w,h)<5:
        return False
    return bool(_matches(read,cv2.resize(item[2],(w,h),interpolation=cv2.INTER_AREA),item[3],40))


def choose_native_layout(baseline, candidates, labels, frames, size, *, ocr=None, display_width=320):
    """Try a bounded preflight on genuine source pixels. Only strict gains win.

    Missing English OCR, unknown source text, lost evidence, and ties all retain
    the existing presentation. Final H.264/real viewport verification is separate.
    """
    if not labels or not candidates or any(not _is_supported(label["text"]) for label in labels):
        return None
    ocr=ocr or _bounded_ocr(2.0)
    known=[]
    for label in labels:
        phase=label["phase"]
        checks=[_source_item(label,frames.get(phase),ocr)]
        if phase=="outcome" and "outcome_hold" in frames:
            checks.append(_source_item(label,frames["outcome_hold"],ocr))
        if not all(checks):
            return None
        known.append(checks)

    cache={}
    width=min(float(size[0]),float(display_width))
    def assess(panes):
        found=[]
        for index,checks in enumerate(known):
            passes=True
            for moment,item in enumerate(checks):
                _,_,crop,exact=item
                cw,ch=_projected_label(item,panes,width)
                key=index,moment,cw,ch
                if key not in cache:
                    cache[key]=(False if min(cw,ch)<5 else _matches(
                        ocr,cv2.resize(crop,(cw,ch),interpolation=cv2.INTER_AREA),exact,40))
                if cache[key] is None:
                    return [None]  # expire/fail closed without another OCR subprocess
                passes = passes and cache[key]
            found.append(passes)
        return found
    existing=assess(baseline)
    if any(x is None for x in existing) or all(existing):
        return None
    missed=[label for label,passed in zip(labels,existing) if not passed]
    ranked=sorted(candidates,key=lambda pans:(
        min(_scale_for(pans,label) for label in missed),
        sum(_scale_for(pans,label) for label in missed),
    ),reverse=True)
    # Six distinct scale patterns are enough to probe a few substantially
    # different apertures without an open-ended optimizer or per-frame OCR.
    seen=set()
    best=None
    for panes in ranked:
        projection=tuple(round(_scale_for(panes,label),3) for label in labels)
        if projection in seen or not all(projection):
            continue
        seen.add(projection)
        after=assess(panes)
        if any(x is None for x in after):
            break
        if (all(not old or candidate for old,candidate in zip(existing,after)) and
                sum(after)>sum(existing)):
            if best is None or sum(after)>sum(best["predicted_after"]):
                best={"panes":panes,"predicted_before":existing,"predicted_after":after,
                      "display_width_px":int(width),"basis":"resampled_original_pixels_preflight"}
                if all(after):
                    return best
        if len(seen)>=6:
            break
    return best


def balanced_pairs(source, size, controls, companion, bottom, *, legacy=None, compact_text=False):
    """Pack complete source regions in a fixed safe well; do not move behind the close."""
    cw,ch=source["w"],source["h"]
    w,h=size
    def area(r):
        return r[2]*r[3]
    def overlap(a,b):
        return max(0.,min(a[0]+a[2],b[0]+b[2])-max(a[0],b[0]))*max(0.,min(a[1]+a[3],b[1]+b[3])-max(a[1],b[1]))
    if (bottom<=.43 or overlap(controls,companion) > .14*min(area(controls),area(companion))):
        return []
    # Fit source geometry in a common well. Shift spare space towards the target
    # evidence rather than padding a cut or shrinking the second outcome region.
    x, y, gap, extent=.058,.082,.050,.884
    room=bottom-y
    wide=min(w*(.92 if h>w else .88)/cw, h*.79/ch)
    candidates=[]
    old_companion=next((p["viewport"][2]/p["crop"][2] for p in legacy or []
                        if p.get("role")=="result"),0.)
    for padding in (.033,.021,.012):
        crops=[]
        for a,b,r,s in (controls,companion):
            left=max(0.,a-padding); top=max(0.,b-padding)
            crops.append([left,top,min(1.,a+r+padding)-left,min(1.,b+s+padding)-top])
        for orientation in ("stack","side"):
            for share in (.39,.48,.57,.64):
                if orientation=="stack":
                    first=(room-gap)*share
                    slots=((x,y,extent,first),(x,y+first+gap,extent,room-first-gap))
                else:
                    first=(extent-gap)*share
                    slots=((x,y,first,room),(x+first+gap,y,extent-first-gap,room))
                panes=[]
                for role,box,crop,slot in zip(("control","result"),(controls,companion),crops,slots):
                    a,b,bw,bh=slot
                    sw,sh=crop[2]*cw,crop[3]*ch
                    factor=min(w*bw/sw,h*bh/sh)
                    vw,vh=factor*sw/w,factor*sh/h
                    relative=vw/crop[2]
                    if (factor<1.20*wide or vw*vh<(.056 if compact_text else .061) or
                            role=="result" and old_companion and relative < old_companion-1e-6):
                        break
                    panes.append({"role":role,"viewport":[a+(bw-vw)/2,b+(bh-vh)/2,vw,vh],
                                  "crop":crop,"protected_rect":box})
                if len(panes)==2 and sum(area(p["viewport"]) for p in panes)>=(.125 if compact_text else .21):
                    candidates.append(panes)
    return candidates



def fit_witness_pair(source, size, controls, result, fallback, labels, frames, *, bottom, ocr=None):
    """Compare the usual complete view with an OCR-supported two-view plate.

    Thin native text panels need less physical height than a graphic, without
    discarding any declared controls. The lower area floor is allowed only
    where exact source-derived label readability positively improves.
    """
    if not controls or not result or not labels or not frames:
        return None
    existing_pair=fallback if len(fallback)==2 else None
    options=balanced_pairs(source,size,controls,result,bottom,legacy=existing_pair,compact_text=True)
    return choose_native_layout(fallback,options,labels,frames,size,ocr=ocr)


def partition_verified_result(region, labels):
    """Partition compact literal fields without dropping declared result pixels."""
    relevant=[item["rect"] for item in labels if item["phase"]=="outcome"
              and _contains(region,item["rect"])]
    if len(relevant)!=2 or region[2]*region[3] > .24:
        return None
    left,right=sorted(relevant,key=lambda r:r[0])
    gap=right[0]-left[0]-left[2]
    vertical=max(0.,min(left[1]+left[3],right[1]+right[3])-max(left[1],right[1]))
    if gap < .003 or vertical < .5*min(left[3],right[3]):
        return None
    x,y,w,h=region
    cut=left[0]+left[2]+gap/2
    return [[x,y,cut-x,h],[cut,y,x+w-cut,h]]
