"""Quality control for a launch render: layout defects from the live page, dead air from the frames.

Deterministic checks a motion designer would flag in review: text outside the 4% safe area, text too small to read
(< 22 px at 1080p), colliding text, and stretches of near-empty frames (> 0.35 s) that read as a mistake.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

_WORD_KEYS = ("text", "headline", "title", "caption", "label", "sub", "body", "tagline")


def layout(html: Path, size, fps: float, duration: float, step_s: float = 0.25, *,
           engine: Literal["auto", "browser", "aes"] = "browser", board: dict | None = None,
           aes_bin: str | Path | None = None) -> list[dict]:
    from .render import effective_launch_engine
    engine = effective_launch_engine(engine, aes_bin)
    if engine == "aes":
        return layout_aes(Path(html), size, fps, duration, step_s, board=board, aes_bin=aes_bin)
    from playwright.sync_api import sync_playwright

    from .render import _open
    found: dict[tuple, dict] = {}
    dwell: dict[str, dict] = {}
    words_by_shot: dict[str, list[str]] = {}
    with sync_playwright() as p:
        browser, page = _open(p, Path(html), size, True)
        for t in np.arange(0, duration, step_s):
            page.evaluate("f => window.__seek(f)", float(t * fps))
            got = page.evaluate("() => window.__qc()")
            for v in got["seen"]:
                d = dwell.setdefault(v["id"], {"shot": v["shot"], "n": 0})
                d["n"] += 1
                words_by_shot.setdefault(v["shot"], []).append(v["id"])
            for d in got["issues"]:
                key = (d["code"], d.get("shot"), d.get("txt"))
                if key not in found:
                    found[key] = {**d, "t": round(float(t), 2), "n": 0}
                found[key]["n"] += 1
        # Protagonist cursor continuity check across cursor_handoff transitions (no teleportation across cuts)
        for shot_id, t_cut in _handoff_cuts(html):
            if 2.0 / fps < t_cut < duration - 2.0 / fps:
                page.evaluate("f => window.__seek(f)", float((t_cut - 1.0 / fps) * fps))
                a0 = page.evaluate("() => window.__actorState ? window.__actorState() : null")
                page.evaluate("f => window.__seek(f)", float((t_cut + 1.0 / fps) * fps))
                a1 = page.evaluate("() => window.__actorState ? window.__actorState() : null")
                if a0 and a1 and a0.get("visible") and a1.get("visible"):
                    jump = float(np.hypot(float(a1["x"]) - float(a0["x"]), float(a1["y"]) - float(a0["y"])))
                    if jump > float(size[0]) * 0.35:
                        key = ("cursor_jump", shot_id, f"{round(jump, 1)}px")
                        found[key] = {"code": "cursor_jump", "shot": shot_id, "txt": f"{round(jump, 1)}px", "t": round(t_cut, 2), "n": 2}
        browser.close()
    out = [d for d in found.values() if d["n"] >= 2 or d["code"] in ("unknown_template", "shot_failed", "cursor_jump")]
    # reading time (pro-craft rule 1): each shot's on-screen copy must be readable for max(1.2 s, 0.35 s/word);
    # measured as the time the shot's copy is fully visible (any text node at >= 90% opacity)
    by_shot: dict[str, float] = {}
    for d in dwell.values():
        by_shot[d["shot"]] = max(by_shot.get(d["shot"], 0.0), d["n"] * step_s)
    nwords, ref_paced_shots = words_needed(html)
    for shot, held in by_shot.items():
        nw = nwords.get(shot, 0)
        if shot in ref_paced_shots and nw <= 3:
            need = max(0.55, min(3.0, 0.35 * nw))
        else:
            need = max(1.2, min(3.0, 0.35 * nw))
        if held + 1e-6 < need:
            out.append({"code": "short_read", "shot": shot, "held": round(held, 2), "need": round(need, 2)})
    return out


def _handoff_cuts(html: Path) -> list[tuple[str, float]]:
    import json
    import re
    t = Path(html).read_text(encoding="utf-8")
    m = re.search(r"window.BOARD = (\{.*?\});</script>", t, re.S)
    if not m:
        return []
    b = json.loads(m.group(1).replace("<\\/", "</"))
    cuts: list[tuple[str, float]] = []
    for i, s in enumerate(b.get("shots") or []):
        if i > 0 and (s.get("continuity") or {}).get("cursor_handoff"):
            cuts.append((str(s.get("id") or f"s{i+1}"), float(s.get("start") or 0.0)))
    return cuts


def _layout_bbox(bbox) -> tuple[float, float, float, float] | None:
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        l, t, r, b = (float(v) for v in bbox)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (l, t, r, b)):
        return None
    return l, t, r, b


def _shot_word_count(shot: dict) -> int:
    p = shot.get("params") or {}
    if str(shot.get("template") or "").startswith("ux_"):
        txt = " ".join(str(p.get(k, "")) for k in ("title", "lead", "tail"))
    else:
        txt = " ".join(str(p.get(k, "")) for k in _WORD_KEYS)
    return len(txt.split())


def _layout_words(board: dict) -> tuple[dict[str, int], set[str]]:
    nwords: dict[str, int] = {}
    ref_paced: set[str] = set()
    for s in board.get("shots") or []:
        nwords[s.get("id")] = _shot_word_count(s)
        if s.get("ref_paced"):
            ref_paced.add(s.get("id"))
    return nwords, ref_paced


def layout_aes(scene_dir: Path, size, fps: float, duration: float, step_s: float = 0.25, *,
               board: dict | None = None, aes_bin: str | Path | None = None) -> list[dict]:
    """`layout()` over a lowered `keepframe.scene/2` folder: element boxes from one `aes inspect`
    call, copy facts from `launch_qc.json`, no browser."""
    from ..render import aes as aes_mod
    from ..render.renderer import RenderError

    scene_dir = Path(scene_dir)
    if scene_dir.is_file():
        scene_dir = scene_dir.parent
    scene_path = scene_dir / "scene.json"
    if not scene_path.is_file():
        raise RenderError(f"aes_failed: {scene_path} is missing a scene.json")
    try:
        scene = json.loads(scene_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise RenderError(f"aes_failed: unreadable scene.json ({e})") from e
    qc_path = scene_dir / "launch_qc.json"
    try:
        manifest = json.loads(qc_path.read_text(encoding="utf-8")) if qc_path.is_file() else []
    except (OSError, json.JSONDecodeError) as e:
        raise RenderError(f"aes_failed: unreadable launch_qc.json ({e})") from e
    total_frames = int(scene.get("frames") or max(1, int(round(duration * fps))))
    sc_size = scene.get("size")
    W, H = (int(sc_size[0]), int(sc_size[1])) if sc_size else (int(size[0]), int(size[1]))
    sample_times = np.arange(0, duration, step_s)
    f_idx = [min(max(int(round(float(t) * fps)), 0), total_frames - 1) for t in sample_times]
    if not f_idx:
        return []
    bin = aes_mod.find_aes_bin(aes_bin)
    proc = aes_mod._run(bin, ["inspect", str(scene_path), "--frames", f"{min(f_idx)}..{max(f_idx) + 1}"])
    if proc.returncode == 1:
        raise aes_mod._diagnostics_error(proc.stdout, proc.stderr)
    if proc.returncode != 0:
        raise RenderError(f"aes_failed: {proc.stderr.strip()[:300] or f'aes exited {proc.returncode}'}")
    try:
        data = json.loads(proc.stdout)
        if not isinstance(data, dict):
            raise ValueError("inspect output is not a JSON object")
        at = data.get("at") or []
        if not isinstance(at, list):
            raise ValueError("inspect output 'at' is not a list")
        by_frame = {}
        for a in at:
            if not isinstance(a, dict) or not isinstance(a.get("frame"), (int, float)):
                raise ValueError("inspect output 'at' entry has no frame")
            by_frame[int(a["frame"])] = a.get("elements") if isinstance(a.get("elements"), dict) else {}
    except (json.JSONDecodeError, ValueError) as e:
        raise RenderError(f"aes_inspect_failed: malformed inspect JSON ({e})") from e
    parents = {e["id"]: e.get("parent") for e in manifest if e.get("parent")}
    ancestor_cache: dict[str, set] = {}

    def ancestors_of(eid: str) -> set:
        if eid not in ancestor_cache:
            seen, p = set(), parents.get(eid)
            while p is not None and p not in seen:
                seen.add(p)
                p = parents.get(p)
            ancestor_cache[eid] = seen
        return ancestor_cache[eid]

    if board is not None:
        nwords, ref_paced = _layout_words(board)
    else:
        nwords = {}
        for e in manifest:
            sid = e.get("shot")
            nwords[sid] = nwords.get(sid, 0) + int(e.get("words") or 0)
        ref_paced = set()
    found: dict[tuple, dict] = {}
    dwell: dict[str, dict] = {}
    for t, f in zip(sample_times, f_idx):
        els = by_frame.get(f, {})
        boxes: list[dict] = []
        for entry in manifest:
            eid = entry.get("id")
            elem = els.get(eid)
            if not isinstance(elem, dict):
                continue
            bbox = _layout_bbox(elem.get("bbox"))
            if bbox is None:
                continue
            l, top, r, b = bbox
            w, h = r - l, b - top
            if w < 2 or h < 2:
                continue
            try:
                shown = float(elem.get("opacity", 1.0))
            except (TypeError, ValueError):
                shown = 1.0
            if shown < 0.6:
                continue
            if r < 0 or l > W or b < 0 or top > H:   # off-frame: moving in/out
                continue
            txt = str(entry.get("copy") or "").strip()[:40]
            shot = entry.get("shot")
            if (l < W * 0.04 or r > W * 0.96 or top < H * 0.04 or b > H * 0.96) \
                    and not (entry.get("bleed") or entry.get("exempt_unsafe")):
                d = {"code": "unsafe", "shot": shot, "txt": txt}
                key = (d["code"], d.get("shot"), d.get("txt"))
                if key not in found:
                    found[key] = {**d, "t": round(float(t), 2), "n": 0}
                found[key]["n"] += 1
            px = elem.get("size_px")
            if px is None:
                px = entry.get("size_px")
            try:
                px_eff = float(px) if px is not None else None
            except (TypeError, ValueError):
                px_eff = None
            if px_eff is not None and math.isfinite(px_eff) and px_eff * 1080.0 / min(W, H) < 22.0 \
                    and not entry.get("exempt_small"):
                d = {"code": "small", "shot": shot, "txt": txt, "px": round(px_eff, 1)}
                key = (d["code"], d.get("shot"), d.get("txt"))
                if key not in found:
                    found[key] = {**d, "t": round(float(t), 2), "n": 0}
                found[key]["n"] += 1
            boxes.append({"id": eid, "x0": l, "y0": top, "x1": r, "y1": b, "area": w * h,
                          "shot": shot, "txt": txt})
            if shown >= 0.9 and not entry.get("exempt_seen"):
                d = dwell.setdefault(eid, {"shot": shot, "n": 0})
                d["n"] += 1
        for i in range(len(boxes)):
            a = boxes[i]
            for j in range(i + 1, len(boxes)):
                bx = boxes[j]
                if bx["id"] in ancestors_of(a["id"]) or a["id"] in ancestors_of(bx["id"]):
                    continue
                ix = min(a["x1"], bx["x1"]) - max(a["x0"], bx["x0"])
                iy = min(a["y1"], bx["y1"]) - max(a["y0"], bx["y0"])
                if ix > 4 and iy > 4 and ix * iy > 0.25 * min(a["area"], bx["area"]):
                    d = {"code": "overlap", "shot": a["shot"], "txt": a["txt"] + " | " + bx["txt"]}
                    key = (d["code"], d.get("shot"), d.get("txt"))
                    if key not in found:
                        found[key] = {**d, "t": round(float(t), 2), "n": 0}
                    found[key]["n"] += 1
    out = [d for d in found.values() if d["n"] >= 2 or d["code"] in ("unknown_template", "shot_failed", "cursor_jump")]
    by_shot: dict[str, float] = {}
    for d in dwell.values():
        by_shot[d["shot"]] = max(by_shot.get(d["shot"], 0.0), d["n"] * step_s)
    for shot, held in by_shot.items():
        nw = nwords.get(shot, 0)
        if shot in ref_paced and nw <= 3:
            need = max(0.55, min(3.0, 0.35 * nw))
        else:
            need = max(1.2, min(3.0, 0.35 * nw))
        if held + 1e-6 < need:
            out.append({"code": "short_read", "shot": shot, "held": round(held, 2), "need": round(need, 2)})
    return out


def words_needed(html: Path) -> tuple[dict[str, int], set[str]]:
    """Words of copy per shot from the board embedded in the page (title/headline/caption/label/sub texts)."""
    import json
    import re
    t = Path(html).read_text(encoding="utf-8")
    m = re.search(r"window.BOARD = (\{.*?\});</script>", t, re.S)
    if not m:
        return {}, set()
    b = json.loads(m.group(1).replace("<\\/", "</"))
    out = {}
    ref_paced = set()
    for s in b["shots"]:
        out[s["id"]] = _shot_word_count(s)
        if s.get("ref_paced"):
            ref_paced.add(s["id"])
    return out, ref_paced


def dead_air(frames_dir: Path, fps: float, min_s: float = 0.15, edge_frac: float = 0.0015) -> list[dict]:   # studio dead_frac median 0.0006
    files = sorted(Path(frames_dir).glob("f_*.png"))
    empty = []
    for f in files:
        g = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
        g = cv2.resize(g, (g.shape[1] // 3, g.shape[0] // 3), interpolation=cv2.INTER_AREA)
        empty.append((cv2.Canny(g, 50, 140) > 0).mean() < edge_frac)
    out, start = [], None
    for i, e in enumerate(empty + [False]):
        if e and start is None:
            start = i
        if not e and start is not None:
            if (i - start) / fps >= min_s:
                out.append({"code": "dead_air", "t0": round(start / fps, 2), "t1": round(i / fps, 2)})
            start = None
    return out


def report(html: Path, size, fps: float, duration: float, frames_dir: Path | None = None, *,
           engine: Literal["auto", "browser", "aes"] = "browser", board: dict | None = None,
           aes_bin: str | Path | None = None) -> dict:
    from .render import effective_launch_engine
    engine = effective_launch_engine(engine, aes_bin)
    issues = layout(html, size, fps, duration, engine=engine, board=board, aes_bin=aes_bin)
    if frames_dir:
        issues += dead_air(frames_dir, fps)
    counts: dict[str, int] = {}
    for d in issues:
        counts[d["code"]] = counts.get(d["code"], 0) + 1
    return {"issues": issues, "counts": counts, "score": max(0, 100 - 5 * len(issues))}


def preview(board: dict, out_dir: Path, gpu: bool = True, *, engine: Literal["auto", "browser", "aes"] = "browser",
            aes_bin: str | Path | None = None) -> dict:
    """Half-size, every-second-frame render without blur, plus the layout pass: cheap enough to run before the
    real render."""
    import copy as _copy
    from .render import effective_launch_engine
    engine = effective_launch_engine(engine, aes_bin)
    if engine == "aes":
        from .lower import lower
        from .render import render
        out_dir = Path(out_dir)
        b = _copy.deepcopy(board)
        b["size"] = [board["size"][0] // 2, board["size"][1] // 2]
        low = lower(b, out_dir / "qc_scene", samples=1, shutter=0.0)
        n = int(round(b["duration"] * b["fps"]))
        r = render(None, b["size"], b["fps"], b["duration"], out_dir / "qc_render", samples=1, gpu=gpu,
                   frames=list(range(0, n, 2)), engine="aes", scene_dir=low.scene_dir, aes_bin=aes_bin)
        issues = layout_aes(low.scene_dir, b["size"], b["fps"], b["duration"], board=b, aes_bin=aes_bin) \
            + dead_air(Path(r["frames_dir"]), b["fps"] / 2)
        return {"issues": issues}
    from .compose import compose
    from .render import render
    b = _copy.deepcopy(board)
    b["size"] = [board["size"][0] // 2, board["size"][1] // 2]
    html = compose(b, Path(out_dir) / "qc_page.html")
    n = int(round(b["duration"] * b["fps"]))
    r = render(html, b["size"], b["fps"], b["duration"], Path(out_dir) / "qc_render", samples=1, gpu=gpu,
               frames=list(range(0, n, 2)))
    frames = sorted(Path(r["frames_dir"]).glob("f_*.png"))
    for i, f in enumerate(frames):   # renumber so dead_air sees consecutive frames at fps/2
        f.rename(f.with_name(f"g_{i:05d}.png"))
    for f in sorted(Path(r["frames_dir"]).glob("g_*.png")):
        f.rename(f.with_name("f_" + f.name[2:]))
    issues = layout(html, b["size"], b["fps"], b["duration"]) + dead_air(Path(r["frames_dir"]), b["fps"] / 2)
    return {"issues": issues}


def repair(board: dict, issues: list[dict]) -> list[dict]:
    """Dead air at the start of a shot: give the shot a lead so its entrance is already under way when it appears.
    Copy held too briefly: lengthen that shot by whole beats and move the later shots. Returns what was changed.
    Other layout issues are reported, not repaired."""
    changed = []
    beat = board.get("beat") or 60 / board.get("bpm", 120)
    step = beat * 0.5 if beat > 0.6 else beat
    orig_dur = float(board.get("_orig_duration") or board.get("duration") or 20.0)
    board.setdefault("_orig_duration", orig_dur)
    budget = max(0.0, min(4.0, max(1.5, orig_dur * 0.12)) - max(0.0, float(board.get("duration") or orig_dur) - orig_dur))
    for d in issues:
        if d["code"] != "short_read" or budget < step * 0.5:
            continue
        idx = next((i for i, s in enumerate(board["shots"]) if s["id"] == d["shot"]), None)
        if idx is None or board["shots"][idx].get("_read_fixed"):
            continue
        add = step * max(1, -(-(d["need"] - d["held"]) // step))
        add = min(add, budget)
        if add < 0.1:
            continue
        budget = max(0.0, budget - add)
        board["shots"][idx]["dur"] = round(board["shots"][idx]["dur"] + add, 4)
        board["shots"][idx]["_read_fixed"] = True
        for s in board["shots"][idx + 1:]:
            s["start"] = round(s["start"] + add, 4)
        board["duration"] = round(board["duration"] + add, 4)
        changed.append({"shot": d["shot"], "added_s": round(add, 3), "short_read": [d["held"], d["need"]]})
    starts = [s["start"] - (0 if s.get("in", "cut") == "cut" or i == 0 else s.get("td", 0.3)) for i, s in enumerate(board["shots"])]
    for d in issues:
        if d["code"] != "dead_air":
            continue
        for s, st in zip(board["shots"], starts):
            if st - 0.15 <= d["t0"] <= st + 0.8 and s["template"] != "logo":
                lead = round(min(0.8, s.get("lead", 0) + min(0.6, d["t1"] - d["t0"] + 0.05)), 3)
                if lead > s.get("lead", 0):
                    s["lead"] = lead
                    changed.append({"shot": s["id"], "lead": lead, "dead_air": [d["t0"], d["t1"]]})
                break
    return changed
