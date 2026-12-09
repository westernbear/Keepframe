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
    with sync_playwright() as p:
        browser, page = _open(p, Path(html), size, True)
        for t in np.arange(0, duration, step_s):
            page.evaluate("f => window.__seek(f)", float(t * fps))
            for d in page.evaluate("() => window.__qc()"):
                key = (d["code"], d.get("shot"), d.get("txt"))
                if key not in found:
                    found[key] = {**d, "t": round(float(t), 2), "n": 0}
                found[key]["n"] += 1
        browser.close()
    # a defect visible for one sample is an in-between frame of a move; two or more is a held layout problem
    return [d for d in found.values() if d["n"] >= 2]


def dead_air(frames_dir: Path, fps: float, min_s: float = 0.35, edge_frac: float = 0.0015) -> list[dict]:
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
    Returns what was changed. Layout issues are reported, not repaired."""
    changed = []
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
