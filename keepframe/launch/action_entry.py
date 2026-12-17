"""Ground an ordered cut's entry in readable, settled original controls."""
from __future__ import annotations

import math

import cv2
import numpy as np

from .readability import _is_supported, _read_words, _words


def _crop(frame, rect):
    if frame is None:
        return None
    H,W=frame.shape[:2]
    x,y,w,h=rect
    pix=frame[math.floor(y*H):math.ceil((y+h)*H),math.floor(x*W):math.ceil((x+w)*W)]
    return pix if min(pix.shape[:2])>=6 else None


def settled_action_entry(times, frames, begin, on, protect, label, *, read_s, ocr=None):
    """Only omit a changing lead-in when original controls plainly settle and remain readable."""
    if (not protect or label.get("phase")!="action" or not _is_supported(label.get("text",""))
        or not _words(label.get("text","")) or on-begin>3.8):
        return None
    available=[i for i,t in enumerate(times) if begin-1e-6<=t<=on-.045]
    if len(available)<4:
        return None

    def get(i):
        return frames(i) if callable(frames) else frames[i]

    def fingerprint(img):
        crops=[]
        for r in protect:
            pixels=_crop(img,r)
            if pixels is None:
                return []
            crops.append(cv2.GaussianBlur(cv2.resize(pixels,(144,76),interpolation=cv2.INTER_AREA),(3,3),.65))
        return crops

    pointer_free=available[-1]
    baseline=fingerprint(get(pointer_free))
    if len(baseline)!=len(protect):
        return None
    settled=[]
    for i in reversed(available):
        signature=fingerprint(get(i))
        if len(signature)!=len(baseline):
            break
        if any(float((cv2.absdiff(x,y).max(axis=2)>24).mean())>.061 for x,y in zip(signature,baseline)):
            break
        settled.append(i)
    if len(settled)<3 or len(settled)==len(available):
        return None
    start=times[settled[-1]]
    if start-begin<.32 or on-start < read_s or times[settled[0]]-start < max(.48,read_s-.22):
        return None
    read=ocr or (lambda img:_read_words(img,timeout=.75))
    expected=_words(label["text"])
    for i in (settled[-1],pointer_free):
        crop=_crop(get(i),label["rect"])
        if crop is None:
            return None
        s=read(crop)
        if not s or s[1]<48 or f" {expected} " not in f" {_words(s[0])} ":
            return None
    return start


def find_action_entry(clip, begin, action, focus: dict, approved_action: str):
    from .witness import _read_frame

    control=focus.get("control_group_rect")
    marks=focus.get("critical_text") or []
    labels=[i for i in marks if i["phase"]=="action"]
    if not control or not labels:
        return None
    # Require the marked native label to live in the complete real control,
    # not in editorial copy, the app title, or an unrelated status panel.
    a,b,e,f=control
    label=next((i for i in labels if (
        (x:=i["rect"][0])>=a-1e-6 and (y:=i["rect"][1])>=b-1e-6 and
        x+i["rect"][2]<=a+e+1e-6 and y+i["rect"][3]<=b+f+1e-6)),None)
    if not label:
        return None
    original=clip["frames"]
    cache={}
    def load(i):
        if i not in cache:
            cache[i]=_read_frame(original[i])
        return cache[i]
    hold=max(.84,min(1.65,.35*len(approved_action.split())+.09))
    return settled_action_entry(clip["frame_times_s"],load,begin,action,
        [control,*focus.get("related_action_rects",[])],label,read_s=hold)
