"""Optional, local-only readability evidence for selected text inside recorded app pixels."""
from __future__ import annotations

import csv
import io
import math
import shutil
import subprocess
import unicodedata
from pathlib import Path

import cv2


def _words(value: str) -> str:
    normalized = unicodedata.normalize("NFKC",value).casefold()
    spaced = []
    prior = ""
    for ch in normalized:
        if (prior.isdigit() and ch.isalpha()) or (prior.isalpha() and ch.isdigit()):
            spaced.append(" ")
        spaced.append(ch if ch.isalnum() else " ")
        prior = ch
    return " ".join("".join(spaced).split())


def _read_words(image, *, timeout: float = 6.0):
    """Use installed English OCR only. No web service or automatic installation."""
    executable = shutil.which("tesseract")
    if executable is None:
        return None
    ok, png = cv2.imencode(".png",image)
    if not ok:
        return None
    try:
        completed = subprocess.run([executable, "stdin", "stdout", "-l", "eng", "--psm", "6", "tsv"],
                                   input=png.tobytes(),capture_output=True,timeout=timeout,check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode:
        return None
    lines = csv.DictReader(io.StringIO(completed.stdout.decode(errors="replace")), delimiter="\t",quoting=csv.QUOTE_NONE)
    words, scores = [], []
    for line in lines:
        try:
            text, conf = line.get("text","").strip(), float(line.get("conf",-1))
        except (TypeError, ValueError):
            continue
        if text and conf>=0:
            words.append(text)
            if any(ch.isalnum() for ch in text):
                scores.append(conf)
    return " ".join(words), sum(scores)/max(1,len(scores))


def _is_supported(text: str) -> bool:
    return all(not ch.isalpha() or "LATIN" in unicodedata.name(ch,"") for ch in text)


def audit_native_label(native, output, label: dict, plane: list[float],
                       aperture: list[float], *, ocr=None, display_width: int = 320) -> dict:
    """Compare an original UI crop to the same recorded region in the final display.

    Coordinates on the output image come from the product surface's geometry,
    never from a caption or the reference image. Preserve uncertainty if the
    original, the actual displayed frame, or the installed OCR cannot attest a label.
    """
    recognizer = ocr or _read_words
    target = _words(label["text"])
    info = {"text": label["text"], "phase": label["phase"], "display_width_px": display_width,
            "source_read": False, "render_read": False}
    if not target or not _is_supported(label["text"]):
        return {**info,"state":"ocr_language_unverified"}
    if native is None or output is None:
        return {**info,"state":"source_unverified"}

    def matches(read, minimum):
        return read is not None and read[1]>=minimum and (
            f" {target} " in f" {_words(read[0])} ")

    x,y,w,h = label["rect"]
    nh,nw = native.shape[:2]
    native_crop = native[math.floor(y*nh):math.ceil((y+h)*nh), math.floor(x*nw):math.ceil((x+w)*nw)]
    source = recognizer(native_crop)
    if source is None:
        return {**info,"state":"ocr_unavailable"}
    if not matches(source,48) and min(native_crop.shape[:2]) < 96:
        # OCR on a small original crop can be sensitive to its tokenizer.
        # Upsampling the original does not add evidence to the *display* test.
        enlarged = cv2.resize(native_crop,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
        source = recognizer(enlarged)
    if not matches(source,48):
        return {**info,"state":"source_unverified"}
    info["source_read"] = True
    left,top,right,bottom = plane
    iw,ih = right-left,bottom-top
    ax,ay,bx,by = aperture
    oh,ow = output.shape[:2]
    tx0,ty0,tx1,ty1 = left+x*iw,top+y*ih,left+(x+w)*iw,top+(y+h)*ih
    ix0,iy0,ix1,iy1 = max(0,ax,tx0),max(0,ay,ty0),min(ow,bx,tx1),min(oh,by,ty1)
    visible = max(0.,ix1-ix0)*max(0.,iy1-iy0)/max(1.,(tx1-tx0)*(ty1-ty0))
    info["visible_fraction"] = round(visible,4)
    if visible<.95:
        return {**info,"state":"cropped"}

    scale = min(1.,display_width/ow)
    shown = cv2.resize(output,(round(scale*ow),round(scale*oh)),interpolation=cv2.INTER_AREA) if scale<1 else output
    crop = shown[math.ceil(scale*iy0):math.floor(scale*iy1),math.ceil(scale*ix0):math.floor(scale*ix1)]
    if min(crop.shape[:2])<5:
        return {**info,"state":"unreadable"}
    rendered = recognizer(crop)
    if rendered is None:
        return {**info,"state":"ocr_unavailable"}
    success = matches(rendered,40)
    return {**info,"render_read":success,"state":"readable" if success else "unreadable"}


def audit_labels(video: Path, board: dict, playback: list[dict]) -> dict:
    from .witness import _read_frame

    by_shot = {s["shot_id"]:s for s in playback}
    checks = []
    cap = None
    try:
        for shot in board.get("shots",[]):
            params = shot.get("params",{})
            demo = params.get("demo") or {}
            labels = (demo.get("focus") or {}).get("critical_text") or []
            d = params.get("direction") or {}
            if not labels and not d.get("host_context"):
                continue
            clip = params["clip"]
            times = clip["frame_times_s"]
            raw_frames = clip["frames"]
            for label_index,label in enumerate(labels):
                after = label["phase"] == "outcome"
                marker = d.get("result_sample_s",demo["outcome_at_s"])
                judged = []
                samples = by_shot.get(shot["id"],{}).get("samples",[])
                samples = [s for s in samples if "plane" in s and type(s.get("source_index")) is int
                           and 0<=s["source_index"]<len(times)
                           and ((times[s["source_index"]] >= marker - 1e-6) == after)]
                if (d.get("coherent_proof") or {}).get("layout") == "registered_host":
                    role="result" if after else "control"
                    samples=[i for i in samples if i.get("view")==role]
                # At most two timestamps. Separate windows at a sampled time
                # are inspected independently, never composited to rescue OCR.
                frames = {s["frame"] for s in samples}
                near = None
                if after:
                    candidates = sorted(frames,reverse=True)[:2]
                else:
                    action = (demo.get("focus") or {}).get("at_s",marker)
                    instruction = (d.get("opening") or {}).get("end_s",d.get("play_in_s",demo.get("in_s",0.)))
                    reading_time = max(instruction+.08,action-.64)
                    start = d.get("play_in_s",demo.get("in_s",0.))
                    establishing = min(start+.45,action-.20)
                    # A native affordance can be read while it is being
                    # established, then temporarily covered by the actual mouse.
                    # Keep that real interaction sample visible in diagnostics.
                    available = [s for s in samples if times[s["source_index"]] <= action+.15]
                    candidates = []
                    if available:
                        def nearest(target):
                            return min(available,key=lambda s:abs(times[s["source_index"]]-target))["frame"]
                        near = nearest(action)
                        candidates = [nearest(establishing),nearest(reading_time),near]
                for s in (s for s in samples if s["frame"] in candidates):
                    if cap is None:
                        cap = cv2.VideoCapture(str(video))
                    cap.set(cv2.CAP_PROP_POS_FRAMES,s["frame"])
                    ok, out = cap.read()
                    if not ok:
                        continue
                    actual = _read_frame(raw_frames[s["source_index"]])
                    result = audit_native_label(actual,out,label,s["plane"],s["box"])
                    judged.append({**result, "frame":s["frame"], "source_s":times[s["source_index"]]})
                    if result["state"]=="readable" and after:
                        break
                if after and not any(x["state"]=="readable" for x in judged):
                    from .proof_layout import _contains

                    lensed=(by_shot.get(shot["id"],{}).get("native_inspection") or {}).get("samples",[])
                    anchored=(by_shot.get(shot["id"],{}).get("coherent_proof") or {}).get("samples",[])
                    for sample in [*lensed,*(i for i in anchored if i["phase"]=="after")]:
                        if sample.get("label_index")!=label_index or not _contains(label["rect"],sample["native_rect"]):
                            continue
                        i=sample["source_index"]
                        if not 0<=i<len(raw_frames) or times[i]<marker-1e-6:
                            continue
                        if cap is None:
                            cap=cv2.VideoCapture(str(video))
                        cap.set(cv2.CAP_PROP_POS_FRAMES,sample["frame"])
                        got,out=cap.read()
                        if not got:
                            continue
                        actual=_read_frame(raw_frames[i])
                        focused={**label,"rect":sample["native_rect"]}
                        result=audit_native_label(actual,out,focused,sample["plane"],sample.get("visible_aperture",sample["box"]))
                        judged.append({**result,"frame":sample["frame"],"source_s":times[i],
                                       "presentation":"verified_original_native_value_crop"})
                        if result["state"]=="readable":
                            break
                if not after and not any(x["state"]=="readable" for x in judged) and d.get("host_context"):
                    from .proof_layout import _contains

                    anchors=d["host_context"].get("anchored_action_labels") or []
                    anchor=next((k for k in anchors if k["text"]==label["text"]
                                 and _contains(label["rect"],k["rect"])),None)
                    proof=(by_shot.get(shot["id"],{}).get("native_host_context") or {}).get("samples",[])
                    for item in proof if anchor else []:
                        i=item["source_index"]
                        role=item.get("role")
                        proper=role=="control" or (isinstance(role,str) and role.startswith("host-action-lens-")
                                                   and item.get("label_text")==anchor["text"])
                        if (not proper or item.get("phase") not in ("before", "reading")
                                or not 0<=i<len(raw_frames) or times[i]>=d["action_s"]-1e-6):
                            continue
                        if cap is None:
                            cap=cv2.VideoCapture(str(video))
                        cap.set(cv2.CAP_PROP_POS_FRAMES,item["frame"])
                        ok,output=cap.read()
                        if ok:
                            # The integer pixel intersection is not the visible
                            # aperture. Audit the same original text rectangle
                            # against the actual DOM mask, also for small labels.
                            aperture=item.get("visible_aperture",item["box"])
                            read=audit_native_label(_read_frame(raw_frames[i]),output,anchor,item["plane"],aperture)
                            judged.append({**read,"frame":item["frame"],"source_s":times[i],
                                           "presentation":"verified_original_control_words"})
                rank = {"readable":0,"unreadable":1,"cropped":2,"source_unverified":3,
                        "ocr_unavailable":4,"ocr_language_unverified":5}
                best = min(judged,key=lambda x:rank.get(x["state"],9)) if judged else {
                    "text":label["text"],"phase":label["phase"],"state":"phase_not_sampled","display_width_px":320}
                fixes = {
                    "unreadable":"Enlarge the native evidence, or record a narrower responsive UI with larger text.",
                    "cropped":"Keep the entire marked native label in the protected viewport.",
                    "source_unverified":"Check the marked text and source interval or provide a clearer original capture.",
                    "phase_not_sampled":"Supply a visible original frame for this phase before approving the edit.",
                    "ocr_unavailable":"Review the marked native text manually; local OCR was unavailable.",
                    "ocr_language_unverified":"Review this language manually; the installed OCR cannot verify it.",
                }
                neighborhood = [x for x in judged if x.get("frame")==near] if near is not None else []
                closest = min(neighborhood,key=lambda x:rank.get(x["state"],9)) if neighborhood else None
                checks.append({"shot_id":shot["id"],**best,
                               **({"near_interaction_state":closest["state"]} if closest else {}),
                               **({"next_edit":fixes[best["state"]]} if best["state"] in fixes else {})})
            native_host=d.get("host_context")
            if native_host and native_host.get("heading_text"):
                text=native_host["heading_text"]
                heading={"text":text,"phase":"host_context","rect":native_host["heading_native_rect"]}
                proof=(by_shot.get(shot["id"],{}).get("native_host_context") or {}).get("samples",[])
                states={}
                for sample in proof:
                    if sample.get("role")!="host-heading":
                        continue
                    i=sample["source_index"]
                    if not 0<=i<len(raw_frames):
                        continue
                    if cap is None:
                        cap=cv2.VideoCapture(str(video))
                    cap.set(cv2.CAP_PROP_POS_FRAMES,sample["frame"])
                    ok,output=cap.read()
                    if ok:
                        actual=_read_frame(raw_frames[i])
                        aperture=sample.get("visible_aperture",sample["box"])
                        states[sample["phase"]]=audit_native_label(actual,output,heading,sample["plane"],aperture)
                checks.append({"shot_id":shot["id"],"text":text,"phase":"host_context","display_width_px":320,
                               "state":"readable" if len(states)==2 and all(r["state"]=="readable" for r in states.values())
                                       else "unreadable" if states else "phase_not_sampled",
                               "source_read":len(states)==2 and all(r["source_read"] for r in states.values()),
                               "render_read":len(states)==2 and all(r["render_read"] for r in states.values()),
                               "before_and_after":{k:v["state"] for k,v in states.items()}})
    finally:
        if cap is not None:
            cap.release()
    return {"checked":bool(checks), "ok":all(s["state"]=="readable" for s in checks), "labels":checks}
