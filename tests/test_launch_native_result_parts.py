from __future__ import annotations

from keepframe.launch.proof_layout import partition_verified_result


def test_partition_keeps_the_entire_declared_result_and_both_native_labels():
    result=[.31,.43,.62,.10]
    labels=[{"phase":"outcome","text":"First value","rect":[.33,.45,.24,.057]},
            {"phase":"outcome","text":"Second value","rect":[.65,.45,.24,.058]}]
    parts=partition_verified_result(result,labels)
    assert len(parts)==2
    a,b=parts
    assert abs(a[0]-.31)<1e-6 and abs((a[0]+a[2])-b[0])<1e-6
    assert abs(b[0]+b[2]-.93)<1e-6 and a[1]==b[1]==.43
    assert a[3]==b[3]==.10
    assert a[0]+a[2]>=.57 and b[0]<=.65


def test_overlapping_or_unverified_labels_do_not_partition_a_result():
    result=[.30,.40,.60,.20]
    first={"phase":"outcome","text":"A first value","rect":[.31,.42,.38,.08]}
    overlap={"phase":"outcome","text":"Same overlapping area","rect":[.62,.44,.18,.1]}
    only_action={"phase":"action","text":"Not a result","rect":[.77,.47,.12,.07]}
    assert partition_verified_result(result,[first,overlap]) is None
    assert partition_verified_result(result,[first,only_action]) is None
    assert partition_verified_result(result,[first]) is None


def test_wide_visual_companion_is_not_cut_into_label_pieces():
    result=[.10,.10,.74,.77]
    first={"phase":"outcome","text":"A field","rect":[.12,.20,.13,.04]}
    second={"phase":"outcome","text":"Another field","rect":[.48,.20,.15,.04]}
    assert partition_verified_result(result,[first,second]) is None


def test_inspection_registers_verified_phrases_and_avoids_trailing_field_blanks():
    import numpy as np

    from keepframe.launch.native_inspect import plan_inspection

    native=np.zeros((720,1280,3),np.uint8)
    bounds=[.18,.36,.65,.14]
    fields=[{"phase":"outcome","text":"First selected value","rect":[.20,.40,.28,.08]},
            {"phase":"outcome","text":"Second selected value","rect":[.52,.40,.28,.08]}]
    def actual_box(image,rect,text,limit):
        return ([rect[0]+.02,rect[1]+.023,.15,.030],18)
    views=plan_inspection({"w":1280,"h":720},(960,540),bounds,fields,native,native,locate=actual_box)
    assert views and len(views)==2
    assert all(v["crop"][2]<.27 for v in views)
    assert views[0]["viewport"][1]<views[1]["viewport"][1]
    assert plan_inspection({"w":1280,"h":720},(960,540),bounds,fields,native,None,locate=actual_box) is None
