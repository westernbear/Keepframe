"""Observe genuine temporary UI separately from the selected action and ready result."""
from __future__ import annotations

import math

from .readability import _is_supported, _read_words, _words


def _number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)


def retain_intermediate_indices(indices,total,fps,marked):
    """Keep explicitly marked transient rasters without retiming or increasing a clip."""
    base=[int(i) for i in indices]
    steps=marked.get("steps") if isinstance(marked,dict) else None
    if steps is None:
        steps=[marked]
    if not isinstance(steps,list) or not 1<=len(steps)<=6 or len(base)<8 or fps<=0:
        return base
    duration=total/fps
    desired=[]
    for step in steps:
        if not isinstance(step,dict) or not isinstance(step.get("focus"),dict):
            continue
        entry,press,ready,exit=(step.get("in_s",0.),step["focus"].get("at_s"),
                                step.get("outcome_at_s"),step.get("out_s",duration))
        intervals=step.get("intermediate_states")
        if (not isinstance(intervals,list) or not 1<=len(intervals)<=3
                or not all(_number(v) for v in (entry,press,ready,exit))
                or not 0<=entry<press<ready<exit<=duration+1e-4):
            continue
        latest=press
        for item in intervals:
            if not isinstance(item,dict):
                continue
            lo,hi=item.get("in_s"),item.get("out_s")
            if not (_number(lo) and _number(hi) and latest<=lo<hi<=ready):
                continue
            first,last=math.ceil((lo-1e-5)*fps),math.ceil((hi-1e-5)*fps)-1
            if 0<=first<=last<total:
                desired.append((first+last)//2)
            latest=hi
    if not desired:
        return base
    kept=set(base)
    protect={base[0],base[-1],*desired[:max(1,len(base)//4)]}
    kept|=protect
    while len(kept)>len(base):
        values=sorted(kept)
        removable=[(values[j+1]-values[j-1],j) for j in range(1,len(values)-1) if values[j] not in protect]
        if not removable:
            break
        kept.remove(values[min(removable)[1]])
    return sorted(kept)


def _recorded_text(path,mark):
    from .action_entry import _crop
    from .witness import _read_frame

    frame=_crop(_read_frame(path),mark["rect"])
    return _read_words(frame,timeout=.50) if frame is not None else None


def observed_intermediate(clip, markers, *, reader=None):
    """Return measured original observations, never readiness or a simulated click."""
    read=reader or _recorded_text
    times=clip.get("frame_times_s") or []
    files=clip.get("frames") or []
    if not markers or len(times)!=len(files):
        return []
    rows=[]
    for mark in markers:
        start,end=mark["in_s"],mark["out_s"]
        candidates=[i for i,t in enumerate(times) if start-1e-5<=t<end-1e-6]
        matched=[]
        target=_words(mark["text"])
        if _is_supported(mark["text"]) and candidates:
            for i in sorted(set([candidates[0],candidates[len(candidates)//2],candidates[-1]])):
                reading=read(files[i],mark)
                if reading and reading[1]>=45 and f" {target} " in f" {_words(reading[0])} ":
                    matched.append(i)
        status=("observed_in_source" if matched else "label_not_verified_in_source" if candidates
                else "no_sample_in_temporary_interval")
        rows.append({**mark,"source_status":status,"source_indices":matched})
    return rows


def audit_rendered_intermediate(video,board,source_witness):
    """Known source/transitional frames do not count as a verified ready result."""
    import cv2

    from .readability import audit_native_label
    from .witness import _read_frame

    probes={item["shot_id"]:item for item in source_witness}
    report=[]
    cap=None
    try:
        for shot in board.get("shots",[]):
            p=shot.get("params") or {}
            d=p.get("direction") or {}
            files=(p.get("clip") or {}).get("frames") or []
            for mark in d.get("intermediate_native",[]):
                eligible=[i for i in probes.get(shot["id"],{}).get("samples",[])
                          if i.get("source_index") in mark["source_indices"] and i.get("plane")]
                good=[]
                for sample in eligible:
                    i=sample["source_index"]
                    if not 0<=i<len(files):
                        continue
                    if cap is None:
                        cap=cv2.VideoCapture(str(video))
                    cap.set(cv2.CAP_PROP_POS_FRAMES,sample["frame"])
                    ok,frame=cap.read()
                    if ok and audit_native_label(_read_frame(files[i]),frame,{**mark,"phase":"temporary"},
                                                 sample["plane"],sample["box"])["state"]=="readable":
                        good.append(sample["frame"])
                report.append({"shot_id":shot["id"],**mark,
                               "encoded_status":"readable_temporary_state" if good else
                                 "source_state_not_readable_in_sampled_output" if eligible else
                                 "no_visible_output_sample_for_temporary_state",
                               "encoded_frames":sorted(set(good)),"annotated_input_s":d.get("action_s"),
                               "confirmed_ready_source_s":d.get("result_sample_s")})
    finally:
        if cap:
            cap.release()
    return report
