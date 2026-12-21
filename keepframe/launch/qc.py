"""Quality control for a launch render: layout defects from the live page, dead air from the frames.

Deterministic checks a motion designer would flag in review: text outside the 4% safe area, text too small to read
(< 22 px at 1080p), colliding text, and stretches of near-empty frames (> 0.35 s) that read as a mistake.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def layout(html: Path, size, fps: float, duration: float, step_s: float = 0.25) -> list[dict]:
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
        p = s.get("params", {})
        if str(s.get("template") or "").startswith("ux_"):
            txt = " ".join(str(p.get(k, "")) for k in ("title", "lead", "tail"))
        else:
            txt = " ".join(str(p.get(k, "")) for k in ("text", "headline", "title", "caption", "label", "sub", "body", "tagline"))
        out[s["id"]] = len(txt.split())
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


def report(html: Path, size, fps: float, duration: float, frames_dir: Path | None = None) -> dict:
    issues = layout(html, size, fps, duration)
    if frames_dir:
        issues += dead_air(frames_dir, fps)
    counts: dict[str, int] = {}
    for d in issues:
        counts[d["code"]] = counts.get(d["code"], 0) + 1
    return {"issues": issues, "counts": counts, "score": max(0, 100 - 5 * len(issues))}


def preview(board: dict, out_dir: Path, gpu: bool = True) -> dict:
    """Half-size, every-second-frame render without blur, plus the layout pass: cheap enough to run before the
    real render."""
    import copy as _copy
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
