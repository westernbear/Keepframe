from __future__ import annotations

import numpy as np

from keepframe.launch.proof_layout import fit_witness_pair


def test_real_label_can_select_two_readable_strips_over_the_whole_ui():
    capture=np.zeros((900,1440,3),np.uint8)
    capture[395:470,520:1298]=185
    action={"phase":"action","text":"Open that report","rect":[.43,.175,.145,.042]}
    outcome={"phase":"outcome","text":"Selected report","rect":[.375,.45,.18,.045]}
    labels=[action,outcome]
    primary=[.31,.11,.34,.14]
    result=[.35,.43,.57,.09]
    whole=[{"crop":[0.,0.,1.,1.],"viewport":[.1,.2,.74,.64]}]
    def demo_ocr(im):
        native_outcome=im.mean()>140
        expected="selected report" if native_outcome else "open that report"
        return (expected,95) if im.shape[1]>=58 else ("",20)
    fit=fit_witness_pair({"w":1440,"h":900},(960,540),primary,result,whole,labels,
                         {"action":capture,"outcome":capture,"outcome_hold":capture},
                         bottom=.78,ocr=demo_ocr)
    assert fit and fit["predicted_after"]==[True,True]
    assert all(p['protected_rect']==r for p,r in zip(fit['panes'],[primary,result]))
    assert all(p["viewport"][1]+p["viewport"][3] <= .78 for p in fit["panes"])


def test_missing_or_overlapping_proof_uses_the_existing_proposal():
    clip={"w":1440,"h":900}; state=np.full((900,1440,3),160,np.uint8)
    item={"phase":"action","text":"Read the active control","rect":[.15,.18,.35,.05]}
    a=[.09,.13,.69,.43]; b=[.11,.15,.58,.37]
    nomination=fit_witness_pair(clip,(960,540),a,b,[],[item],
        {"action":state},bottom=.78,ocr=lambda im:("Read the active control",99))
    assert nomination is None
    assert fit_witness_pair(clip,(960,540),a,[.77,.56,.19,.25],[],[],
        {"action":state},bottom=.78) is None
