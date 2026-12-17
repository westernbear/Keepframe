"""Prioritize documented source state transitions without enlarging clip assets."""
from __future__ import annotations

import math

import numpy as np


def _finite(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def _valid_marks(witness, duration):
    if not isinstance(witness,dict):
        return []
    steps=witness.get("steps")
    if steps is None:
        steps=[witness]
    if not isinstance(steps,list) or not 1<=len(steps)<=6:
        return []
    prior_end=0.
    marks=[]
    for item in steps:
        if not isinstance(item,dict) or not isinstance(item.get("focus"),dict):
            continue
        start,end=item.get("in_s",0.),item.get("out_s",duration)
        press,result=item["focus"].get("at_s"),item.get("outcome_at_s")
        if (all(_finite(x) for x in (start,end,press,result))
                and prior_end <= start < press < result < end <= duration+.005):
            prior_end=end
            marks.append((start,press,result,min(end,duration)))
    return marks


def sample_indices(total, fps, budget, witness):
    """Use original indices (no interpolated frames) and retain full-span context."""
    budget=max(0,min(total,budget))
    if budget<=1:
        return list(range(budget))
    wide=np.linspace(0,total-1,budget).astype(int).tolist()
    marks=_valid_marks(witness,total/fps) if _finite(fps) and fps>0 else []
    if not marks or budget==total or budget<12:
        return wide

    def clip(i):
        return min(total-1,max(0,i))

    # Each event gets its center and neighbors in round-robin order. A source
    # frame is a visual sample, not a certified user event; direction checks
    # still separately corroborate the approved marked result.
    cap=max(6,int(.63*budget))  # Reserve at least 37% for broad clip coverage.
    active=[(clip(math.floor(press*fps)),clip(math.floor(result*fps)))
            for _,press,result,_ in marks]
    selected={0,total-1}

    def put(index):
        if len(selected)<cap:
            selected.add(clip(index))

    for delta in (0,1,-1,2,3,-2):
        for action,result in active:
            put(action+delta)
            put(result+delta)

    for start,_,_,end in marks:
        put(math.ceil(start*fps))
        put(math.floor(end*fps))

    # Give the remaining samples to the largest uncovered time gaps rather
    # than re-adding uniform indices that may already be near a marked event.
    while len(selected)<budget:
        ordered=sorted(selected)
        left,right=max(zip(ordered,ordered[1:]),key=lambda p:p[1]-p[0])
        if right-left<2:
            break
        selected.add((left+right)//2)
    return sorted(selected)
