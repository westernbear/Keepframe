"""Unified launch verification and 2x2 Reference Style Discrimination Gate (`keepframe.launch-verify/1`)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..log import describe
from ..verify.launch_style import _clip_profile, compare_profiles
from .blueprint import extract_blueprint
from .pipeline import run as run_pipeline
from .style import distance as style_distance

SCHEMA = "keepframe.launch-verify/1"


def _collect_strings(obj: Any) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        s = obj.strip()
        if s and not s.startswith(("file://", "http://", "https://", "assets/")):
            out.append(s)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("path", "poster", "frames", "logo", "shot", "clip", "ui", "theme", "motion", "icon", "style", "size", "accent"):
                continue
            out.extend(_collect_strings(v))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(_collect_strings(item))
    return out


def _tokens(text: str) -> set[str]:
    return {t.casefold() for t in re.findall(r"[A-Za-z0-9가-힣]{2,}", text or "")}


def _probe_audio(video: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe:
        return {"has_audio": False, "lufs": None, "true_peak_dbtp": None}
    try:
        r = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "json", str(video)],
            capture_output=True, text=True, timeout=20,
        )
        streams = (json.loads(r.stdout or "{}").get("streams") or [])
        has_audio = len(streams) > 0
    except Exception:
        return {"has_audio": False, "lufs": None, "true_peak_dbtp": None}
    if not has_audio or not ffmpeg:
        return {"has_audio": has_audio, "lufs": None, "true_peak_dbtp": None}
    try:
        r2 = subprocess.run(
            [ffmpeg, "-i", str(video), "-af", "ebur128=peak=true", "-f", "null", "-"],
            capture_output=True, text=True, timeout=60,
        )
        stderr = r2.stderr or ""
        m_i = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", stderr)
        m_p = re.findall(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", stderr)
        return {
            "has_audio": True,
            "lufs": float(m_i[-1]) if m_i else None,
            "true_peak_dbtp": float(m_p[-1]) if m_p else None,
        }
    except Exception:
        return {"has_audio": True, "lufs": None, "true_peak_dbtp": None}


def _encoded_audio_alignment(video: Path, expected_mix: Path) -> dict[str, Any]:
    """Compare the output timeline to the pre-mux mix, allowing gain/mastering changes.

    This verifies delivery of the planned audio, not whether the plan used good
    music or synchronized its events well with the edit in the first place.
    """
    rate = 8000
    limit_s = 60
    max_lag = int(0.75 * rate)
    lag_tolerance_ms = 50.0
    result: dict[str, Any] = {"checked": True, "ok": False, "lag_ms": None, "correlation": None}
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {**result, "reason": "ffmpeg_unavailable"}

    def decode(path: Path) -> np.ndarray:
        run = subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(path), "-map", "0:a:0", "-vn",
             "-af", f"aresample={rate}:async=1:first_pts=0", "-ac", "1",
             "-t", str(limit_s), "-f", "f32le", "pipe:1"],
            capture_output=True, check=True, timeout=25,
        )
        return np.frombuffer(run.stdout, dtype="<f4").astype(np.float64)

    try:
        observed, expected = decode(video), decode(expected_mix)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {**result, "reason": "audio_decode_failed"}

    # Mux intentionally trims the longer mix to the picture endpoint.
    n = min(len(observed), len(expected))
    if n < rate // 2:
        return {**result, "reason": "insufficient_audio"}
    observed, expected = observed[:n].copy(), expected[:n].copy()
    if any(not np.isfinite(x).all() for x in (observed, expected)):
        return {**result, "reason": "audio_not_finite"}
    observed -= observed.mean()
    expected -= expected.mean()
    energy = [np.linalg.norm(x) for x in (observed, expected)]
    if min(energy) < 1e-4 * np.sqrt(n):
        return {**result, "reason": "silent_audio"}

    from scipy.signal import correlate

    radius = min(max_lag, n // 3)
    scores = correlate(observed, expected, method="fft")[n - 1 - radius:n + radius] / (energy[0] * energy[1])
    # A periodic signal can have tied peaks. Prefer the smallest plausible lag.
    near_top = np.flatnonzero(scores >= scores.max() - 0.002)
    best = int(min(near_top, key=lambda j: abs(j - radius)))
    lag_ms = (best - radius) * 1000.0 / rate
    similarity = float(scores[best])
    ok = similarity >= 0.8 and abs(lag_ms) <= lag_tolerance_ms
    return {**result, "ok": ok, "lag_ms": round(lag_ms, 2), "correlation": round(similarity, 4),
            "checked_seconds": round(n / rate, 3),
            **({} if ok else {"reason": "low_correlation" if similarity < 0.8 else "audio_out_of_sync"})}


def _polarity_at(shots: list[dict], total_dur: float, u: float) -> tuple[str, float]:
    if not shots or total_dur <= 0:
        return "dark", 0.0
    t = u * total_dur
    for s in shots:
        if s["start_s"] <= t <= s["end_s"] + 1e-6:
            return s.get("polarity", "dark"), float((s.get("palette") or {}).get("lum_mean", 0.0))
    last = shots[-1]
    return last.get("polarity", "dark"), float((last.get("palette") or {}).get("lum_mean", 0.0))


def _polarity_arc_similarity(ref_bp: dict, out_bp: dict, k: int = 20) -> dict[str, float]:
    ref_shots = ref_bp.get("shots") or []
    out_shots = out_bp.get("shots") or []
    ref_dur = float(ref_bp.get("duration") or 1.0)
    out_dur = float(out_bp.get("duration") or 1.0)
    if not ref_shots or not out_shots:
        return {"exact": 0.0, "weighted": 0.0}
    exact_hits = 0.0
    weighted_hits = 0.0
    for i in range(k):
        u = (i + 0.5) / k
        rp, rlum = _polarity_at(ref_shots, ref_dur, u)
        op, olum = _polarity_at(out_shots, out_dur, u)
        if rp == op:
            exact_hits += 1.0
            weighted_hits += 1.0
        elif (rlum < 0.45) == (olum < 0.45):
            weighted_hits += 0.6
    return {
        "exact": round(exact_hits / k, 4),
        "weighted": round(weighted_hits / k, 4),
    }


def _cadence_gap(ref_bp: dict, out_bp: dict) -> float:
    r_shots = [max(0.01, float(s.get("dur_s") or 1.0)) for s in (ref_bp.get("shots") or [])]
    o_shots = [max(0.01, float(s.get("dur_s") or 1.0)) for s in (out_bp.get("shots") or [])]
    if not r_shots or not o_shots:
        return 1.0
    grid = np.linspace(0.0, 1.0, 101)
    rc = np.interp(grid, np.linspace(0.0, 1.0, len(r_shots) + 1), np.r_[0.0, np.cumsum(r_shots)] / sum(r_shots))
    oc = np.interp(grid, np.linspace(0.0, 1.0, len(o_shots) + 1), np.r_[0.0, np.cumsum(o_shots)] / sum(o_shots))
    return round(float(np.abs(rc - oc).mean()), 4)


def _verify_outcome_surface(cap, rendered_frames: Path, detail: dict) -> dict:
    """Check the protected real outcome crop in the exported file itself."""
    errors = []
    sampled = set()
    for sample in detail.get("samples", []):
        n = sample["frame"]
        if n in sampled:
            continue
        sampled.add(n)
        x0, y0, x1, y1 = sample["box"]
        expected = cv2.imread(str(rendered_frames / f"f_{n:05d}.png"))
        cap.set(cv2.CAP_PROP_POS_FRAMES, n)
        got, actual = cap.read()
        if not got or expected is None or expected.shape != actual.shape:
            continue
        if not (0 <= x0 < x1 <= actual.shape[1] and 0 <= y0 < y1 <= actual.shape[0]):
            continue
        crop = np.s_[y0:y1, x0:x1]
        errors.append(float(cv2.absdiff(expected[crop], actual[crop]).mean()))
    held = float(detail.get("held_s") or 0)
    need = float(detail.get("required_read_s") or .95)
    return {"ok": bool(detail.get("same_surface") and len(errors) >= 3 and held >= need
                        and max(errors, default=255) <= 9),
            "encoded_samples": len(errors), "held_s": round(held,4), "required_read_s": round(need,4),
            "same_surface": bool(detail.get("same_surface")),
            "pixel_error_max": round(max(errors), 3) if errors else None}


def _encoded_panel_handoff(cap, render_frames: Path, transition: dict) -> dict:
    errors = []
    seam = {}
    for sample in transition.get("samples", []):
        n = sample["frame"]
        x0, y0, x1, y1 = sample["box"]
        expected = cv2.imread(str(render_frames / f"f_{n:05d}.png"))
        cap.set(cv2.CAP_PROP_POS_FRAMES, n)
        got, actual = cap.read()
        if (not got or expected is None or expected.shape != actual.shape
                or not (0 <= x0 < x1 <= actual.shape[1] and 0 <= y0 < y1 <= actual.shape[0])):
            continue
        area = np.s_[y0:y1, x0:x1]
        errors.append(float(cv2.absdiff(expected[area], actual[area]).mean()))
        if n in (transition["boundary"]-1, transition["boundary"]):
            seam[n] = cv2.resize(actual[area], (160, 112), interpolation=cv2.INTER_AREA)
    gap = None
    if len(seam) == 2:
        gap = float(cv2.absdiff(seam[transition["boundary"]-1], seam[transition["boundary"]]).mean())
    unsafe=transition.get("unsafe_motion_frames",[])
    return {"ok": bool(transition.get("same_view") and len(errors) == 4 and max(errors) <= 8
                       and gap is not None and gap <= 4.5 and not unsafe
                       and transition.get("path_checked_frames",1)>0),
            "encoded_samples":len(errors),"same_view":bool(transition.get("same_view")),
            "pixel_error_max":round(max(errors),3) if errors else None,
            "boundary_average_difference":round(gap,3) if gap is not None else None,
            "path_checked_frames":transition.get("path_checked_frames",0),
            "unsafe_motion_frames":unsafe}


def _navigation_source_error(actual, box, plane, source) -> float:
    if source is None or len(plane)!=4:
        return 255.
    x0,y0,x1,y1=box
    l,t,r,b=plane
    sh,sw=source.shape[:2]
    if l>=r or t>=b:
        return 255.
    a,z=(max(0,min(sw,round((x-l)*sw/(r-l)))) for x in (x0,x1))
    c,d=(max(0,min(sh,round((y-t)*sh/(b-t)))) for y in (y0,y1))
    if a>=z or c>=d:
        return 255.
    native=cv2.resize(source[c:d,a:z],(96,54),interpolation=cv2.INTER_AREA)
    emitted=cv2.resize(actual[y0:y1,x0:x1],(96,54),interpolation=cv2.INTER_AREA)
    return float(cv2.absdiff(native,emitted).mean())


def _native_projection(actual, box, plane, source):
    """Map the original plane to the exact output pixel centers."""
    if source is None or len(plane)!=4 or not all(np.isfinite(v) for v in plane):
        return None
    x0,y0,x1,y1=box
    l,t,r,b=plane
    ah,aw=actual.shape[:2]
    sh,sw=source.shape[:2]
    if not (0<=x0<x1<=aw and 0<=y0<y1<=ah and l<r and t<b):
        return None
    if x0<l-1.01 or y0<t-1.01 or x1>r+1.01 or y1>b+1.01:
        return None
    ax=(np.arange(x0,x1,dtype=np.float32)+.5-l)*sw/(r-l)-.5
    ay=(np.arange(y0,y1,dtype=np.float32)+.5-t)*sh/(b-t)-.5
    mx,my=np.meshgrid(ax,ay)
    return cv2.remap(source,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)


def _subpixel_native_error(actual, box, plane, source) -> float:
    projected=_native_projection(actual,box,plane,source)
    if projected is None:
        return 255.
    x0,y0,x1,y1=box
    prior=cv2.resize(projected,(96,54),interpolation=cv2.INTER_AREA)
    encoded=cv2.resize(actual[y0:y1,x0:x1],(96,54),interpolation=cv2.INTER_AREA)
    return float(cv2.absdiff(prior,encoded).mean())


def native_change_agreement(before,ready,actual):
    """The emitted pixels must match ready specifically where real product state changed."""
    no={"ok":False,"changed_fraction":0.,"checked_tiles":0,"failed_tiles":0,
        "error_to_before":None,"error_to_ready":None}
    if any(i is None for i in (before,ready,actual)) or not before.shape==ready.shape==actual.shape:
        return no
    mask=cv2.absdiff(before,ready).max(axis=2)>24
    n=int(mask.sum())
    if n<36:
        return no
    older=cv2.absdiff(actual,before).mean(axis=2)
    newer=cv2.absdiff(actual,ready).mean(axis=2)
    source=cv2.absdiff(before,ready).mean(axis=2)

    def agrees(region):
        prior=float(older[region].mean())
        post=float(newer[region].mean())
        shift=float(source[region].mean())
        return prior-post>=max(3.,.15*shift) and post<=max(17.,.47*shift)

    h,w=mask.shape
    tested,failed=0,0
    limit=max(15,round(n*.064))
    for j in range(4):
        for i in range(4):
            box=np.s_[j*h//4:(j+1)*h//4,i*w//4:(i+1)*w//4]
            if int(mask[box].sum())<limit:
                continue
            area=np.zeros_like(mask)
            area[box]=mask[box]
            tested+=1
            failed+=not agrees(area)
    return {"ok":bool(tested and not failed and agrees(mask)),"changed_fraction":round(n/mask.size,4),
            "checked_tiles":tested,"failed_tiles":failed,
            "error_to_before":round(float(older[mask].mean()),3),
            "error_to_ready":round(float(newer[mask].mean()),3)}

def _encoded_split_entry(cap, roi, source_frames) -> dict:
    from .witness import _read_frame
    errors = []
    for item in roi.get("samples",[]):
        i = item.get("source_index")
        source = _read_frame(source_frames[i]) if type(i) is int and 0<=i<len(source_frames) else None
        cap.set(cv2.CAP_PROP_POS_FRAMES,item["frame"])
        got, frame = cap.read()
        if got:
            errors.append(_navigation_source_error(frame,item["box"],item["plane"],source))
    return {"ok": bool(roi.get("ok") and len(errors)==4 and max(errors)<=12),
            **({"basis":roi["basis"]} if roi.get("basis") else {}),
            "encoded_samples":len(errors),"seam_px":roi["seam_px"],"arrival_px":roi["arrival_px"],
            "source_error_max":round(max(errors),3) if errors else None}


def _encoded_native_inspection(cap, evidence, sources) -> dict:
    from .witness import _read_frame

    compare=_subpixel_native_error if evidence.get("subpixel_original_plane") else _navigation_source_error
    errors=[]
    for sample in evidence["samples"]:
        i=sample["source_index"]
        source=_read_frame(sources[i]) if type(i) is int and 0<=i<len(sources) else None
        cap.set(cv2.CAP_PROP_POS_FRAMES,sample["frame"])
        ok,frame=cap.read()
        if ok:
            errors.append(compare(frame,sample["box"],sample["plane"],source))
    return {"ok": len(errors)==evidence["expected_samples"] and bool(errors) and max(errors)<=12,
            "encoded_samples":len(errors), "source_error_max":round(max(errors),3) if errors else None}


def _encoded_coherent_proof(cap, evidence, sources) -> dict:
    measured=_encoded_native_inspection(cap,evidence,sources)
    measured.update(ok=bool(measured["ok"] and evidence["has_before_and_after"]
                            and evidence["geometry_error_px"]<=1.1),
                    geometry_error_px=evidence["geometry_error_px"],basis=evidence.get("basis"))
    return measured


def _encoded_embedded_heading(cap,evidence,source_frames):
    from .readability import audit_native_label
    from .witness import _read_frame

    states={}
    for sample in evidence["samples"]:
        if sample["role"]!="host-heading" or "visible_aperture" not in sample:
            continue
        i=sample["source_index"]
        if not 0<=i<len(source_frames):
            continue
        cap.set(cv2.CAP_PROP_POS_FRAMES,sample["frame"])
        decoded,frame=cap.read()
        if decoded:
            src=_read_frame(source_frames[i])
            label={"text":evidence["title"],"phase":"host_context","rect":sample["native_rect"]}
            states[sample["phase"]]=audit_native_label(src,frame,label,sample["plane"],
                                                      sample["visible_aperture"])["state"]
    return {"ok": set(states)=={"before","after"} and all(v=="readable" for v in states.values()),
            "states":states,"display_width_px":320}


def _encoded_host_context(cap,evidence,source_frames):
    from .action_entry import _crop
    from .witness import _read_frame

    # In one embedded host, the exact title pixels are already covered
    # by the whole original raster. In addition require separate exact
    # heading text at 320px twice, rather than double-counting the same
    # tight text-only pixels' rasterization, which overweights antialiasing.
    raster=evidence
    identity=None
    if evidence.get("mode")=="embedded_original_host":
        identity=_encoded_embedded_heading(cap,evidence,source_frames)
        raster={**evidence,"expected_samples":evidence["expected_samples"]-2,
                "samples":[p for p in evidence["samples"] if p["role"]!="host-heading"]}
    result=_encoded_native_inspection(cap,{**raster,"subpixel_original_plane":True},source_frames)
    if identity is not None:
        result["encoded_heading_identity"]=identity
        result["ok"]=bool(result["ok"] and identity["ok"])
    before={s["source_index"] for s in evidence["samples"] if s["phase"]=="before"}
    after=next((s for s in evidence["samples"] if s["phase"]=="after" and s["role"]=="result"),None)
    changed=0.
    readiness={"ok":False,"checked_tiles":0}
    if len(before)==1 and after:
        index=next(iter(before))
        if 0<=index<len(source_frames) and 0<=after["source_index"]<len(source_frames):
            old=_read_frame(source_frames[index])
            new=_read_frame(source_frames[after["source_index"]])
            a=_crop(old,after["native_rect"])
            b=_crop(new,after["native_rect"])
            if a is not None and b is not None and a.shape==b.shape:
                changed=float((cv2.absdiff(a,b).max(axis=2)>22).mean())
            cap.set(cv2.CAP_PROP_POS_FRAMES,after["frame"])
            decoded,f=cap.read()
            if decoded:
                box,plane=after["box"],after["plane"]
                older=_native_projection(f,box,plane,old)
                newer=_native_projection(f,box,plane,new)
                x0,y0,x1,y1=box
                readiness=native_change_agreement(older,newer,f[y0:y1,x0:x1])
    result.update(ok=bool(result["ok"] and changed>=.019 and readiness["ok"]),
                  original_result_changed_fraction=round(changed,4),encoded_ready_change=readiness,
                  title=evidence.get("title"),basis=evidence["basis"],
                  mode=evidence.get("mode","separate_original_result"))
    return result

def _encoded_product_playback(video: Path, frames_dir: Path, proof: list[dict],
                              source_clips: dict | None = None) -> list[dict]:
    """Verify viewport witnesses against the final file after encode/mux.

    Compare decoded pixels to the corresponding media crop in the actual
    renderer's frame, not to board fields or reference pixels. The stronger
    witness is the changing region, so a small changed badge isn't averaged
    away by a mostly static app. This checks visible change, not UI semantics.
    """
    if not proof:
        return []
    from .witness import _read_frame
    source_clips = source_clips or {}
    results = []
    cap = cv2.VideoCapture(str(video))
    try:
        for shot in proof:
            pairs = []
            retained_fractions = []
            navigation_phases = {"before":set(),"after":set()}
            nav_errors = []
            source_frames = source_clips.get(shot["shot_id"], [])
            for sample in shot.get("samples", []):
                index = int(sample["frame"])
                x0, y0, x1, y1 = sample["box"]
                expected = cv2.imread(str(frames_dir / f"f_{index:05d}.png"))
                cap.set(cv2.CAP_PROP_POS_FRAMES, index)
                got, actual = cap.read()
                if expected is None or not got or expected.shape != actual.shape:
                    continue
                if not (0 <= x0 < x1 <= actual.shape[1] and 0 <= y0 < y1 <= actual.shape[0]):
                    continue

                def crop(frame):
                    return cv2.resize(frame[y0:y1, x0:x1], (96, 54), interpolation=cv2.INTER_AREA).astype(np.float32)

                neutral = abs(float(sample.get("camera_scale", 1)) - 1) <= .015 and not sample.get("editor_effect", False)
                pairs.append((crop(expected), crop(actual), neutral, sample.get("view","single"), index))
                retained_fractions.append(float(sample.get("protected_fraction", 1.)))
                if sample.get("navigation_phase") in navigation_phases and type(sample.get("source_index")) is int:
                    source_index = sample["source_index"]
                    navigation_phases[sample["navigation_phase"]].add(source_index)
                    raw = _read_frame(source_frames[source_index]) if 0<=source_index<len(source_frames) else None
                    nav_errors.append(_navigation_source_error(actual,[x0,y0,x1,y1],sample.get("plane",[]),raw))
            errors = [float(np.abs(want - got).mean()) for want, got, *_ in pairs]
            strongest_mask = strongest_pair = None
            changed_pixels = 0
            for i, (a, _, neutral, view, frame) in enumerate(pairs):
                if not neutral:
                    continue
                for j in range(i + 1, len(pairs)):
                    # Camera movement alone cannot establish a product state change.
                    if not pairs[j][2] or pairs[j][3] != view or pairs[j][4] == frame:
                        continue
                    mask = np.abs(a - pairs[j][0]).max(axis=2) > 18
                    count = int(mask.sum())
                    if count > changed_pixels:
                        changed_pixels, strongest_mask, strongest_pair = count, mask, (i, j)
            moving_error = None if strongest_pair is None else max(
                float(np.abs(pairs[i][0][strongest_mask] - pairs[i][1][strongest_mask]).mean())
                for i in strongest_pair
            )
            # Mean errors are in 8-bit channel levels. Allow ordinary encoder
            # loss; require a real, locally visible state change, not an index change.
            retained = min(retained_fractions, default=0.)
            nav = shot.get("native_navigation")
            navigation_ok = bool(
                nav and nav.get("corroborated") and navigation_phases["before"]
                and navigation_phases["after"] and nav_errors and max(nav_errors) <= 12
                and max(navigation_phases["before"]) < min(navigation_phases["after"]))
            # A real page transition uses different apertures before and after.
            # A comparison between unlike crops cannot prove the change.
            # Instead require the earlier native-source navigation check and
            # both matching sets of exported proof views with distinct indices.
            state_ok = navigation_ok if nav is not None else (
                changed_pixels >= 26 and moving_error is not None and moving_error <= 16)
            ok = len(errors) >= 2 and max(errors) <= 8 and retained >= .99 and state_ok
            detail = (_verify_outcome_surface(cap, frames_dir, shot["detail"])
                      if shot.get("detail") else None)
            handoff = (_encoded_panel_handoff(cap, frames_dir, shot["panel_handoff"])
                       if shot.get("panel_handoff") else None)
            paired = [{"role":p["role"], **_verify_outcome_surface(cap,frames_dir,p)}
                      for p in shot.get("paired_outcome",[])]
            split = _encoded_split_entry(cap,shot["split_entry"],source_frames) if shot.get("split_entry") else None
            inspect = _encoded_native_inspection(cap,shot["native_inspection"],source_frames) if shot.get("native_inspection") else None
            coherent=(_encoded_coherent_proof(cap,shot["coherent_proof"],source_frames)
                      if shot.get("coherent_proof") else None)
            host_evidence=shot.get("native_host_context")
            host=(_encoded_host_context(cap,host_evidence,source_frames) if host_evidence else None)
            if host and host["ok"] and len(errors)>=2 and max(errors)<=8 and retained>=.99:
                ok=True  # before/result counts use different visible apertures by design
            end_focus = _encoded_split_entry(cap,shot["closing_focus"],source_frames) if shot.get("closing_focus") else None
            results.append({"shot_id": shot["shot_id"],
                            "ok": bool(ok and (detail is None or detail["ok"]) and (handoff is None or handoff["ok"])
                                       and (split is None or split["ok"]) and (inspect is None or inspect["ok"])
                                       and (end_focus is None or end_focus["ok"])
                                       and (host is None or host["ok"])
                                       and (coherent is None or coherent["ok"])
                                       and all(p["ok"] for p in paired)),
                            **({"split_entry":split} if split is not None else {}),
                            **({"native_inspection":inspect} if inspect is not None else {}),
                            **({"coherent_proof":coherent} if coherent is not None else {}),
                            **({"closing_focus":end_focus} if end_focus is not None else {}),
                            **({"native_host_context":host} if host is not None else {}),
                            **({"paired_outcome": paired} if paired else {}),
                            **({"native_navigation":navigation_ok,
                                "navigation_source_error_max":round(max(nav_errors),3) if nav_errors else None}
                               if nav is not None else {}),
                            **({"outcome_detail": detail} if detail is not None else {}),
                            **({"panel_handoff": handoff} if handoff is not None else {}),
                            "encoded_samples": len(errors),
                            "wide_samples": sum(item[2] for item in pairs),
                            "min_protected_fraction": round(retained, 4),
                            "mean_error_max": round(max(errors), 3) if errors else None,
                            "changed_fraction": round(changed_pixels / (96 * 54), 4),
                            "changing_region_error": round(moving_error, 3) if moving_error is not None else None})
    finally:
        cap.release()
    return results


def verify_launch(
    out_video: Path,
    *,
    ref_video: Path | None = None,
    board: dict | None = None,
    blueprint: dict | None = None,
    product: dict | None = None,
    qc_issues: list | None = None,
    require_audio: bool = False,
    expected_audio: Path | None = None,
    product_motion: list[dict] | None = None,
    render_messages: list[dict] | None = None,
    rendered_frames_dir: Path | None = None,
) -> dict[str, Any]:
    """Verify craft health, reference style fidelity, originality, and user brand grounding."""
    out_video = Path(out_video)
    msgs: list[dict[str, str]] = []

    # 1. Craft health
    decodable = False
    dead_air_frac = 1.0
    width = height = n_frames = 0
    fps = 0.0
    duration = 0.0

    if out_video.is_file():
        cap = cv2.VideoCapture(str(out_video))
        try:
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            sample_n = min(150, max(2, total)) if total > 0 else 150
            step = max(1, total // sample_n) if total > 0 else 1
            stds: list[float] = []
            idx = 0
            while len(stds) < 150:
                ok, fr = cap.read()
                if not ok:
                    break
                if idx % step == 0:
                    g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
                    stds.append(float(g.std()))
                idx += 1
            n_frames = total if total > 0 else idx
            duration = round(n_frames / fps, 3) if fps > 0 else 0.0
            if idx >= 2 and width > 0 and height > 0 and stds:
                decodable = True
                dead_air_frac = round(float(np.mean([s < 0.01 for s in stds])), 4)
        except Exception as exc:  # noqa: BLE001
            msgs.append({"code": "verify_decode_failed", "text": describe(exc)})
        finally:
            cap.release()

    dead_air_ok = decodable and dead_air_frac <= 0.10
    crit_codes = {"overlap", "unsafe", "small", "short_read"}
    layout_crit_codes = {"overlap", "unsafe", "small"}
    qc_critical = sum(1 for item in (qc_issues or []) if isinstance(item, dict) and item.get("code") in crit_codes)
    qc_layout_critical = sum(1 for item in (qc_issues or []) if isinstance(item, dict) and item.get("code") in layout_crit_codes)
    demo_read_failures = [item for item in (qc_issues or []) if isinstance(item, dict)
                          and item.get("code") == "short_read" and item.get("phase") in {"opening", "action", "outcome", "takeaway"}]
    layout_ok = qc_layout_critical == 0 and not demo_read_failures

    audio_info = _probe_audio(out_video) if decodable else {"has_audio": False, "lufs": None, "true_peak_dbtp": None}
    audio_ok = True
    if require_audio:
        lufs = audio_info.get("lufs")
        tp = audio_info.get("true_peak_dbtp")
        audio_ok = bool(audio_info.get("has_audio")) and (lufs is None or -22.0 <= lufs <= -8.0) and (tp is None or tp <= 0.2)
    audio_alignment = (_encoded_audio_alignment(out_video, expected_audio)
                       if decodable and expected_audio is not None else {"checked": False})
    if audio_alignment.get("checked") and not audio_alignment["ok"]:
        audio_ok = False
        msgs.append({"code": "encoded_audio_mismatch", "text": "The encoded audio did not match the intended mix timing."})

    runtime_failures = [m for m in (render_messages or []) if m.get("code") in {
        "unknown_template", "shot_failed", "demo_clip_missing",
    }]
    runtime_ok = not runtime_failures
    clip_ids = {s["id"] for s in (board or {}).get("shots", []) if s.get("template") == "ui_clip"}
    seen = {m["shot_id"] for m in (product_motion or [])
            if m.get("visible_samples", 0) >= 2 and m.get("distinct_frames", 0) >= 2
            and m.get("min_visible_fraction", 0) >= 0.10}
    requires_demo = bool(clip_ids or (product or {}).get("video_clips"))
    media_ok = product_motion is None or not requires_demo or bool(clip_ids and clip_ids <= seen)
    source_clips = {s["id"]:((s.get("params") or {}).get("clip") or {}).get("frames") or []
                    for s in (board or {}).get("shots",[]) if s.get("template")=="ui_clip"}
    encoded = (_encoded_product_playback(out_video, rendered_frames_dir, product_motion or [], source_clips)
               if rendered_frames_dir is not None else [])
    if rendered_frames_dir is not None and requires_demo:
        media_ok = media_ok and bool(clip_ids and clip_ids <= {m["shot_id"] for m in encoded if m["ok"]})
    if product_motion is not None and not media_ok:
        msgs.append({"code": "product_motion_missing", "text": "The storyboard did not show the required recorded product frames."})
    craft = {
        "decodable": decodable,
        "runtime_checked": render_messages is not None,
        "runtime_ok": runtime_ok,
        "runtime_failures": runtime_failures,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "frames": n_frames,
        "duration": duration,
        "dead_air_frac": dead_air_frac,
        "dead_air_ok": dead_air_ok,
        "qc_critical": qc_critical,
        "qc_layout_critical": qc_layout_critical,
        "layout_ok": layout_ok,
        "demo_read_failures": demo_read_failures,
        "audio": audio_info,
        "audio_alignment": audio_alignment,
        "audio_ok": audio_ok,
    }

    # 2. Style fidelity
    style_fidelity: dict[str, Any] = {"checked": False}
    ref_bp = blueprint if (blueprint and blueprint.get("shots")) else (
        extract_blueprint(Path(ref_video)) if ref_video and Path(ref_video).is_file() else None
    )
    out_bp = extract_blueprint(out_video) if decodable else None

    if ref_bp and out_bp and not ref_bp.get("error") and not out_bp.get("error"):
        try:
            sdist = style_distance(out_bp, ref_bp)
        except Exception:
            sdist = {"mean": 1.0}
        pol_sim = _polarity_arc_similarity(ref_bp, out_bp)
        c_gap = _cadence_gap(ref_bp, out_bp)
        cam_gap = round(abs(float(out_bp.get("global_motion_share") or 0.0) - float(ref_bp.get("global_motion_share") or 0.0)), 4)

        pacing: dict[str, Any] = {}
        if ref_video and Path(ref_video).is_file():
            try:
                rp = _clip_profile(Path(ref_video))
                op = _clip_profile(out_video)
                pacing = {k: (round(float(v), 4) if v is not None else None) for k, v in compare_profiles(rp, op).items()}
            except Exception as exc:  # noqa: BLE001
                msgs.append({"code": "pacing_profile_skipped", "text": describe(exc)})

        score = max(
            0.0,
            min(
                1.0,
                0.45 * (1.0 - min(1.0, float(sdist.get("mean", 1.0))))
                + 0.35 * pol_sim["weighted"]
                + 0.20 * (1.0 - min(1.0, c_gap * 2.5)),
            ),
        )
        style_fidelity = {
            "checked": True,
            "style_distance": sdist,
            "polarity_exact_match": pol_sim["exact"],
            "polarity_arc_match": pol_sim["weighted"],
            "cadence_gap": c_gap,
            "camera_share_gap": cam_gap,
            "pacing": pacing,
            "style_fidelity_score": round(score, 4),
        }

    # 3. Originality & Brand Grounding
    out_strings = _collect_strings(board.get("shots", []) if board else [])
    out_text_blob = " ".join(out_strings)
    out_toks = _tokens(out_text_blob)

    brand_name = ((product or {}).get("name") or "").strip()
    brand_toks = _tokens(brand_name)
    ref_texts = list((blueprint or {}).get("ref_texts") or (ref_bp or {}).get("ref_texts") or [])
    ref_toks = _tokens(" ".join(ref_texts)) - brand_toks
    if ref_toks and out_toks:
        overlap = len(out_toks & ref_toks) / max(1, len(out_toks | ref_toks))
    else:
        overlap = 0.0
    originality_score = round(1.0 - overlap, 4)
    originality_ok = originality_score >= 0.85

    brand_name_present = (not brand_name) or (brand_name.casefold() in out_text_blob.casefold())
    logo_provided = bool((product or {}).get("logo"))
    shots_list = (board or {}).get("shots", []) if board else []
    logo_used = (not logo_provided) or any(
        s.get("template") == "logo" and bool((s.get("params") or {}).get("logo"))
        for s in shots_list
    )

    board_json_str = json.dumps(shots_list, ensure_ascii=False)
    shot_asset_paths = {str(s.get("asset_path") or "") for s in shots_list if s.get("asset_path")}
    for s in shots_list:
        ui_src = (((s.get("params") or {}).get("ui") or {}).get("src") or {}).get("path")
        if ui_src:
            shot_asset_paths.add(str(ui_src))
    user_assets_total = 0
    user_assets_used = 0
    if product:
        uploaded_imgs = [s for s in (product.get("screenshots") or []) if s.get("user_uploaded") and not s.get("from_clip")]
        uploaded_clips = list(product.get("video_clips") or [])
        user_assets_total = len(uploaded_imgs) + len(uploaded_clips)
        for s in uploaded_imgs:
            spath = str(s.get("path") or "")
            stem = Path(spath).name
            if spath in shot_asset_paths or stem in board_json_str or (s.get("spec") and Path(s["spec"]).stem in board_json_str):
                user_assets_used += 1
        for cl in uploaded_clips:
            cposter = str(cl.get("poster") or "")
            if (cposter and cposter in shot_asset_paths) or (cposter and Path(cposter).name in board_json_str):
                user_assets_used += 1
            elif cl.get("frames") and Path(cl["frames"][0]).parent.name in board_json_str:
                user_assets_used += 1

    lang = (product or {}).get("language") or ((board or {}).get("theme") or {}).get("lang")
    language_match = True
    if lang == "ko" and out_strings:
        language_match = any("\uac00" <= ch <= "\ud7a3" for ch in out_text_blob)

    brand_ok = bool(brand_name_present and logo_used and language_match)

    from .readability import audit_labels

    readability = audit_labels(out_video, board or {}, product_motion or [])
    passed = bool(decodable and dead_air_ok and layout_ok and runtime_ok and media_ok and audio_ok
                  and originality_ok and brand_ok and readability["ok"])

    from .source_phase import audit_rendered_intermediate

    temporary_states=audit_rendered_intermediate(out_video,board or {},product_motion or []) if decodable else []
    return {
        "schema": SCHEMA,
        "passed": passed,
        "craft": craft,
        "native_readability": readability,
        "native_temporary_states": temporary_states,
        "product_motion": {"checked": product_motion is not None, "required": requires_demo, "ok": media_ok,
                           "shots": [{key: value for key, value in shot.items() if key != "samples"}
                                     for shot in (product_motion or [])],
                           "encoded_checked": rendered_frames_dir is not None and requires_demo,
                           "encoded_shots": encoded},
        "style_fidelity": style_fidelity,
        "originality": {
            "ref_text_overlap": round(overlap, 4),
            "originality_score": originality_score,
            "ok": originality_ok,
        },
        "brand": {
            "brand_name": brand_name or None,
            "brand_name_present": brand_name_present,
            "logo_provided": logo_provided,
            "logo_used": logo_used,
            "user_assets_total": user_assets_total,
            "user_assets_used": user_assets_used,
            "language": lang,
            "language_match": language_match,
            "ok": brand_ok,
        },
        "messages": msgs,
    }


def make_synthetic_references(out_dir: Path) -> tuple[Path, Path]:
    """Deterministically generate two contrasting SaaS motion-graphics references (calm-dark vs energetic-bright)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = 30
    w, h = 640, 360

    # 1. Calm dark reference: 3 long shots (4.5s, 4.5s, 3.0s = 12s), dark canvas, fade transitions, low motion
    calm_path = out_dir / "ref_calm_dark.mp4"
    wr1 = cv2.VideoWriter(str(calm_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for f in range(360):
        img = np.full((h, w, 3), (18, 13, 12), np.uint8)  # BGR #0c0d12
        if f < 135:
            alpha = min(1.0, f / 24.0)
            col = tuple(int(c * alpha) for c in (235, 235, 240))
            dx = int(round((f / 135.0) * 14))
            cv2.putText(img, "Quiet Architecture", (120 + dx, 185), cv2.FONT_HERSHEY_SIMPLEX, 1.1, col, 2, cv2.LINE_AA)
        elif f < 270:
            t = f - 135
            alpha = min(1.0, t / 24.0)
            dy = int(round((1.0 - alpha) * 16))
            panel = np.full((220, 440, 3), (34, 30, 28), np.uint8)
            cv2.rectangle(panel, (0, 0), (439, 219), (75, 70, 68), 2)
            for row in range(4):
                cv2.rectangle(panel, (28, 36 + row * 42), (380 - row * 30, 56 + row * 42), (160, 145, 130), -1)
            y0 = 70 + dy
            img[y0:y0 + 220, 100:540] = (panel * alpha + img[y0:y0 + 220, 100:540] * (1 - alpha)).astype(np.uint8)
        else:
            t = f - 270
            alpha = min(1.0, t / 20.0)
            col = tuple(int(c * alpha) for c in (240, 240, 245))
            cv2.circle(img, (240, 180), 26, (int(200 * alpha), int(150 * alpha), int(90 * alpha)), -1)
            cv2.putText(img, "Apex Studio", (285, 190), cv2.FONT_HERSHEY_SIMPLEX, 1.0, col, 2, cv2.LINE_AA)
        wr1.write(img)
    wr1.release()

    # 2. Energetic bright/colorful reference: 6 rapid 2.0s shots alternating bright white and vivid accent colors, whip wipes
    bright_path = out_dir / "ref_energetic_bright.mp4"
    wr2 = cv2.VideoWriter(str(bright_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    palettes = [
        ((248, 245, 242), (25, 25, 30), "Build Fast"),
        ((235, 99, 37), (255, 255, 255), "Ship Now"),      # vivid blue BGR
        ((248, 246, 244), (20, 20, 28), "Zero Friction"),
        ((40, 120, 248), (255, 255, 255), "Live Sync"),     # vivid orange BGR
        ((246, 246, 248), (20, 22, 26), "Scale Up"),
        ((180, 75, 120), (255, 255, 255), "LaunchToday"),
    ]
    for f in range(360):
        si = min(5, f // 60)
        lt = f % 60
        bg, fg, label = palettes[si]
        img = np.full((h, w, 3), bg, np.uint8)
        # Fast horizontal slide/whip motion during first 15 frames and steady energetic bounce
        x_off = int(round((1.0 - min(1.0, lt / 10.0)) * 280))
        box_x = 110 + x_off
        if si % 2 == 0:
            cv2.rectangle(img, (box_x, 85), (box_x + 420, 275), fg, 3)
            cv2.rectangle(img, (box_x + 24, 115), (box_x + 140, 140), (235, 99, 37), -1)
        else:
            cv2.circle(img, (w // 2 + x_off, 125), 34, fg, -1)
        cv2.putText(img, label, (140 + x_off, 215), cv2.FONT_HERSHEY_SIMPLEX, 1.35, fg, 3, cv2.LINE_AA)
        wr2.write(img)
    wr2.release()

    return calm_path, bright_path


def _synthetic_product_inputs(out_dir: Path) -> dict[str, Any]:
    in_dir = Path(out_dir) / "inputs"
    in_dir.mkdir(parents=True, exist_ok=True)

    # Original logo PNG (emerald diamond + ring)
    logo = np.zeros((256, 256, 4), np.uint8)
    cv2.circle(logo, (128, 128), 104, (129, 185, 16, 255), -1)   # BGR #10b981
    pts = np.array([[128, 56], [192, 128], [128, 200], [64, 128]], np.int32)
    cv2.fillPoly(logo, [pts], (255, 255, 255, 255))
    logo_path = in_dir / "logo.png"
    cv2.imwrite(str(logo_path), logo)

    # Original SaaS UI dashboard PNG
    ui = np.full((720, 1280, 3), (244, 245, 248), np.uint8)
    cv2.rectangle(ui, (0, 0), (240, 720), (255, 255, 255), -1)
    cv2.rectangle(ui, (240, 0), (1280, 64), (255, 255, 255), -1)
    cv2.rectangle(ui, (268, 92), (1240, 340), (255, 255, 255), -1)
    cv2.rectangle(ui, (268, 92), (1240, 340), (218, 222, 230), 2)
    for row in range(4):
        y = 128 + row * 48
        cv2.rectangle(ui, (300, y), (324, y + 24), (129, 185, 16), -1)
        cv2.rectangle(ui, (344, y + 4), (720 - row * 40, y + 20), (45, 50, 60), -1)
        cv2.rectangle(ui, (980, y + 2), (1180, y + 22), (225, 235, 230), -1)
    cv2.rectangle(ui, (268, 372), (740, 680), (255, 255, 255), -1)
    cv2.rectangle(ui, (768, 372), (1240, 680), (255, 255, 255), -1)
    for b in range(5):
        bh = 60 + b * 36
        cv2.rectangle(ui, (310 + b * 80, 640 - bh), (360 + b * 80, 640), (129, 185, 16), -1)
    ui_path = in_dir / "dashboard.png"
    cv2.imwrite(str(ui_path), ui)

    prompt = (
        "Product: NexusCloud\n"
        "Headline: Ship workflows without bottlenecks\n"
        "Subheadline: Real-time telemetry and instant rollbacks for engineering teams\n"
        "Color: #10b981\n"
        "CTA: nexuscloud.dev\n"
        "- Instant Pipelines: Trigger deploys on every commit with 3x faster builds\n"
        "- Live Telemetry: Spot latency regressions across regions in seconds\n"
        "- Safe Rollbacks: Recover any cluster state in one click"
    )
    return {"logo": logo_path, "assets": [ui_path], "prompt": prompt}


def _composite_dist(out_bp: dict, ref_bp: dict) -> float:
    sd = float(style_distance(out_bp, ref_bp)["mean"])
    pol = _polarity_arc_similarity(ref_bp, out_bp)["weighted"]
    cgap = _cadence_gap(ref_bp, out_bp)
    return round(sd + 0.40 * (1.0 - pol) + 0.30 * min(1.0, cgap * 2.5), 4)


def eval_launch(
    out_dir: Path,
    *,
    ref_a: Path | None = None,
    ref_b: Path | None = None,
    gpu: bool = True,
    samples: int = 2,
) -> dict[str, Any]:
    """Run the 2x2 Reference Style Discrimination Gate on calm-dark vs energetic-bright references."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if ref_a is None or ref_b is None:
        gen_a, gen_b = make_synthetic_references(out_dir / "refs")
        ref_a = ref_a or gen_a
        ref_b = ref_b or gen_b
    ref_a, ref_b = Path(ref_a), Path(ref_b)
    inp = _synthetic_product_inputs(out_dir)

    res_a = run_pipeline(
        out_dir / "out_a",
        ref=ref_a,
        prompt=inp["prompt"],
        logo=inp["logo"],
        assets=inp["assets"],
        size=(1280, 720),
        fps=30,
        duration=10.0,
        samples=samples,
        sound=False,
        gpu=gpu,
        use_read=False,
        qc_pass=True,
        run_verify=True,
        ocr_ref=True,
    )
    res_b = run_pipeline(
        out_dir / "out_b",
        ref=ref_b,
        prompt=inp["prompt"],
        logo=inp["logo"],
        assets=inp["assets"],
        size=(1280, 720),
        fps=30,
        duration=10.0,
        samples=samples,
        sound=False,
        gpu=gpu,
        use_read=False,
        qc_pass=True,
        run_verify=True,
        ocr_ref=True,
    )

    bp_ref_a = json.loads((out_dir / "out_a" / "blueprint.json").read_text(encoding="utf-8"))
    bp_ref_b = json.loads((out_dir / "out_b" / "blueprint.json").read_text(encoding="utf-8"))
    bp_out_a = extract_blueprint(Path(res_a["video"]))
    bp_out_b = extract_blueprint(Path(res_b["video"]))

    ver_a = json.loads((out_dir / "out_a" / "verification.json").read_text(encoding="utf-8"))
    ver_b = json.loads((out_dir / "out_b" / "verification.json").read_text(encoding="utf-8"))

    matrix = {
        "out_a": {"ref_a": _composite_dist(bp_out_a, bp_ref_a), "ref_b": _composite_dist(bp_out_a, bp_ref_b)},
        "out_b": {"ref_a": _composite_dist(bp_out_b, bp_ref_a), "ref_b": _composite_dist(bp_out_b, bp_ref_b)},
    }
    disc_a = matrix["out_a"]["ref_a"] < matrix["out_a"]["ref_b"]
    disc_b = matrix["out_b"]["ref_b"] < matrix["out_b"]["ref_a"]
    passed = bool(ver_a["passed"] and ver_b["passed"] and disc_a and disc_b)

    report = {
        "schema": "keepframe.eval-launch/1",
        "passed": passed,
        "discrimination": {"out_a": disc_a, "out_b": disc_b, "score": f"{int(disc_a) + int(disc_b)}/2"},
        "matrix": matrix,
        "verifications": {"out_a": ver_a, "out_b": ver_b},
    }
    (out_dir / "eval_launch.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# Synthetic Launch Style Discrimination Gate",
        "",
        f"Result: **{'PASS' if passed else 'FAIL'}** · Discrimination: **{int(disc_a) + int(disc_b)}/2**",
        "",
        "| Output \\ Reference | Ref A (`calm_dark`) | Ref B (`energetic_bright`) | Closest is own? | Verify |",
        "|---|---|---|---|---|",
        f"| `out_a` | {matrix['out_a']['ref_a']:.4f} | {matrix['out_a']['ref_b']:.4f} | {'yes' if disc_a else 'no'} | {'pass' if ver_a['passed'] else 'fail'} |",
        f"| `out_b` | {matrix['out_b']['ref_a']:.4f} | {matrix['out_b']['ref_b']:.4f} | {'yes' if disc_b else 'no'} | {'pass' if ver_b['passed'] else 'fail'} |",
        "",
    ]
    (out_dir / "summary.md").write_text("\n".join(md), encoding="utf-8")
    return report
