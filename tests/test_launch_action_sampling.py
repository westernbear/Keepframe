from __future__ import annotations

import numpy as np

from keepframe.launch import action_sampling


def step(start, end, press, result):
    return {"in_s":start,"out_s":end,"focus":{"at_s":press},"outcome_at_s":result}


def test_original_frames_at_real_transitions_are_retained_inside_same_parse_budget():
    got=action_sampling.sample_indices(517, 30, 90, {"steps":[
        step(.33,4.68,2.34936,2.55486),step(5.42,10.1,7.73566,7.77326)
    ]})
    assert len(got)==90 and sorted(set(got))==got and (got[0],got[-1])==(0,516)
    for base in (70,232):
        assert set(range(base-1,base+4)) <= set(got)
    assert max(np.diff(got)) <= 15
    assert any(.4<i/30<1.4 for i in got)
    assert any(14.<i/30<16. for i in got)


def test_unmarked_or_malformed_evidence_leaves_original_sampling_identical():
    original=np.linspace(0,499,90).astype(int).tolist()
    assert action_sampling.sample_indices(500,30,90,None)==original
    assert action_sampling.sample_indices(500,30,90,{"steps":[
         step(0.,99.,float("nan"),99.),step(3.,2.,3.1,4.)
    ]})==original
    assert action_sampling.sample_indices(500,30,90,{"steps":[step(0.,9.,True,8.)]})==original


def test_supported_sequence_keeps_context_under_conflicting_local_windows():
    mark={"steps":[step(i,i+.88,i+.28,i+.55) for i in range(1,7)]}
    result=action_sampling.sample_indices(570,60,90,mark)
    assert len(result)==90 and sorted(set(result))==result
    for i in range(1,7):
        assert abs(min(result,key=lambda t:abs(t/60-(i+.28)))/60-(i+.28)) <= 1/60
    assert len([i for i in result if i>8*60])>=6
