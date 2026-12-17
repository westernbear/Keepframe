from __future__ import annotations

import numpy as np

from keepframe.launch.proof_layout import choose_native_layout


def pane(role, x, source_w, view_x, view_w):
    return {"role":role,"crop":[x,.04,source_w,.75],"viewport":[view_x,.12,view_w,.65]}


action={"phase":"action","text":"Native action","rect":[.13,.17,.12,.045]}
outcome={"phase":"outcome","text":"Native result","rect":[.63,.36,.14,.05]}
source=np.full((810,1440,3),120,np.uint8)
source[:, 720:,:]=185
samples={"action":source,"outcome":source}
baseline=[pane("control",.06,.34,.07,.43),pane("result",.56,.38,.54,.37)]


def recognizer(img):
    # The actual preflight only sees original, downsampled positions.
    # This deterministic substitute isolates selection behavior from host OCR.
    action_pixels = img.mean() < 150
    expected = "native action" if action_pixels else "native result"
    needed = 53 if action_pixels else 35
    return (expected, 91) if img.shape[1] >= needed else ("", 0.)


def test_projected_native_readability_ranks_fits_without_losing_other_evidence():
    eligible=[pane("control",.06,.34,.05,.53),pane("result",.56,.38,.60,.36)]
    eligible_loses_result=[pane("control",.06,.34,.04,.63),pane("result",.65,.30,.69,.25)]
    new=choose_native_layout(baseline,[eligible_loses_result,eligible],[action,outcome],
                             samples,(540,960),ocr=recognizer)
    assert new and new["panes"]==eligible
    assert new["predicted_before"]==[False,True]
    assert new["predicted_after"]==[True,True]


def test_native_fit_unavailable_keeps_default_and_does_not_spend_style_on_captions():
    alt=[pane("control",.06,.34,.05,.59),pane("result",.56,.38,.65,.28)]
    assert choose_native_layout(baseline,[alt],[action,outcome],samples,
                               (540,960),ocr=lambda img:None) is None
    assert choose_native_layout(baseline,[alt],[],samples,(540,960),ocr=recognizer) is None
    assert choose_native_layout(baseline,[alt],[action,outcome],{"outcome":source},
                               (540,960),ocr=recognizer) is None


def test_inconclusive_candidate_does_not_keep_probing():
    calls = []
    def expires(img):
        calls.append(img.shape[:2])
        if len(calls)>4:
            return None
        return recognizer(img)
    options=[]
    for extra in (.02,.04,.06,.08):
        options.append([pane("control",.06,.34,.05,.52+extra),pane("result",.56,.38,.72,.23+extra)])
    assert choose_native_layout(baseline,options,[action,outcome],samples,(540,960),ocr=expires) is None
    assert len(calls)==5


def test_transient_native_status_cannot_qualify_as_sustained_proof():
    without_status = np.full_like(source,120)
    alt=[pane("control",.06,.34,.05,.53),pane("result",.56,.38,.60,.36)]
    assert choose_native_layout(baseline,[alt],[action,outcome],
        {**samples,"outcome_hold":without_status},(540,960),ocr=recognizer) is None
