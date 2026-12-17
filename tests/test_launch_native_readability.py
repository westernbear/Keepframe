"""A rendered caption does not establish readability of the underlying product text."""
import numpy as np
import pytest

from keepframe.launch.readability import audit_native_label
from keepframe.launch.witness import clean_demo_edit


@pytest.fixture
def labelled_frames():
    native = np.full((120, 240, 3), 120, dtype=np.uint8)
    output = np.full((270, 480, 3), 230, dtype=np.uint8)
    output[20:85,25:145]=110
    label = {"text":"Dispatch confirmed","rect":[.10,.10,.78,.70],"phase":"outcome"}
    return native,output,label


def test_rejects_visible_caption_as_proof_for_unreadable_original_text(labelled_frames):
    native,output,label=labelled_frames
    def ocr(img):
        return ("dispatch confirmed", 92.) if img.mean() >= 120 else ("",0.)
    a=audit_native_label(native,output,label,[25,20,145,85],[25,20,145,85],ocr=ocr)
    assert a["state"] == "unreadable"
    assert a["source_read"]
    assert a["render_read"] is False


def test_unreadable_source_and_missing_ocr_are_not_false_passes(labelled_frames):
    native,output,label=labelled_frames
    a=audit_native_label(native,output,label,[25,20,145,85],[25,20,145,85],ocr=lambda _: ("misc",20.))
    assert a["state"] == "source_unverified"
    missing=audit_native_label(native,output,label,[25,20,145,85],[25,20,145,85],ocr=lambda _: None)
    assert missing["state"] == "ocr_unavailable"


def test_known_label_cropped_from_output_is_an_explicit_failure(labelled_frames):
    native,output,label=labelled_frames
    a=audit_native_label(native,output,label,[25,20,145,85],[100,20,145,85],
                         ocr=lambda _: ("Dispatch confirmed",93.))
    assert a["state"]=="cropped"
    assert a["source_read"]


def test_editor_label_must_name_phase_and_use_bounded_same_source_rectangle():
    draft={"in_s":.1,"out_s":2.,"action":"Open the log","outcome":"Saved",
      "outcome_at_s":1.,"focus":{"at_s":.66,"rect":[.1,.3,.4,.2],"critical_text":[
       {"phase":"outcome","text":"Dispatch confirmed","rect":[.15,.38,.33,.08],"extra":"not a prompt"}]}}
    assert clean_demo_edit(draft,3.)["focus"]["critical_text"] == [
       {"phase":"outcome","text":"Dispatch confirmed","rect":[.15,.38,.33,.08]}]
    draft["focus"]["critical_text"][0]["phase"]="inferred"
    with pytest.raises(ValueError,match="phase"):
        clean_demo_edit(draft,3.)


def test_units_require_the_same_number_but_allow_inline_spacing(labelled_frames):
    native,output,label=labelled_frames
    label["text"] = "3 mm"
    render=[25,20,145,85]
    ok = audit_native_label(native,output,label,render,render,ocr=lambda _: ("3mm",89.))
    assert ok["state"] == "readable"
    scores=iter([("3mm",89.),("8 mm",93.)])
    bad=audit_native_label(native,output,label,render,render,ocr=lambda _: next(scores))
    assert bad["state"]=="unreadable"
