"""Evaluate launch videos against references: style distance matrix and side-by-side contact sheets.

The discrimination check: a video made from reference A should be closer (in measured style) to A than to B.
Nothing here is tuned on one reference; distances use `style.distance` unchanged.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

from .style import distance, measure


def sheet(video: Path, out: Path, step_s: float = 0.5, cols: int = 8, width: int = 240) -> Path:
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    ims = []
    for f in np.arange(0, n, step_s * fps).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
        ok, im = cap.read()
        if not ok:
            break
        h = int(im.shape[0] * width / im.shape[1])
        im = cv2.resize(im, (width, h), interpolation=cv2.INTER_AREA)
        cv2.putText(im, f"{f / fps:.1f}s", (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
        ims.append(im)
    cap.release()
    if not ims:
        return out
    while len(ims) % cols:
        ims.append(np.zeros_like(ims[0]))
    cv2.imwrite(str(out), np.vstack([np.hstack(ims[i:i + cols]) for i in range(0, len(ims), cols)]))
    return out


def matrix(outputs: dict[str, Path], refs: dict[str, Path]) -> dict:
    """outputs[name] was made from refs[name]; returns distances and whether each output is closest to its own ref."""
    ms_ref = {k: measure(v) for k, v in refs.items()}
    ms_out = {k: measure(v) for k, v in outputs.items()}
    table = {o: {r: distance(ms_out[o], ms_ref[r]) for r in refs} for o in outputs}
    own = {o: min(table[o], key=lambda r: table[o][r]["mean"]) == o for o in outputs if o in refs}
    return {"distance": table, "closest_is_own": own, "style_out": ms_out, "style_ref": ms_ref}


if __name__ == "__main__":
    pairs = [a.split("=", 1) for a in sys.argv[1:]]   # name=output.mp4,ref.mp4
    outs = {k: Path(v.split(",")[0]) for k, v in pairs}
    refs = {k: Path(v.split(",")[1]) for k, v in pairs}
    res = matrix(outs, refs)
    print(json.dumps({"distance": {o: {r: d["mean"] for r, d in row.items()} for o, row in res["distance"].items()},
                      "closest_is_own": res["closest_is_own"]}, indent=1))
