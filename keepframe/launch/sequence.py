"""One clock for the reference read, ae.comp authoring and rendered critique.

Spans are half open. A boundary is the first frame of the incoming action, including
any transition. aes subtracts the overlap from the timeline, so it belongs on the
tail of the *outgoing* shot. A match_move uses a shared top-level layer named lead.
"""
from __future__ import annotations

import math
from typing import Any


TRANSITIONS = {
    "cut": "cut", "fade": "crossfade", "dip": "dip", "flash": "flash",
    "whip": "whip_pan", "slide": "slide", "wipe": "wipe", "zoom": "zoom_through",
    "iris": "iris", "tile_wave": "tile_matrix", "halftone_wave": "halftone_wave",
    "mosaic_ring": "mosaic_ring", "morph_match": "match_move",
}
DIRECTIONS = {"right": 0, "down": 90, "left": 180, "up": 270}


def checked_edits(edits: Any, frames: int, fps: float) -> list[dict]:
    """Validate a complete human read from an optional .dossier.json sidecar."""
    if not isinstance(edits, list) or not edits or not all(isinstance(e, dict) for e in edits):
        raise ValueError("edits must be a non-empty list of shot descriptions")
    starts = [e.get("start_frame") for e in edits]
    if any(type(f) is not int for f in starts) or starts[0] != 0:
        raise ValueError("start_frame must be an integer source frame, starting at zero")
    result = []
    for i, (e, a, b) in enumerate(zip(edits, starts, starts[1:] + [frames])):
        if a >= b:
            raise ValueError(f"shot {i} must have a positive span inside the source")
        kind = e.get("type", "cut")
        direction = e.get("dir")
        length = e.get("frames", 0)
        if not isinstance(kind, str) or kind not in TRANSITIONS or (not i and kind != "cut"):
            raise ValueError(f"invalid transition at shot {i}")
        if direction is not None and direction not in (*DIRECTIONS, "in", "out"):
            raise ValueError(f"invalid direction at shot {i}")
        if type(length) is not int or not 0 <= length <= b - a or (kind == "cut") != (length == 0):
            raise ValueError(f"invalid transition duration in source frames at shot {i}")
        result.append({
            "start_frame": a, "end_frame": b, "role": str(e.get("role", "")),
            "transition_in": {"type": kind, "dir": direction, "td": length / fps, "frames": length},
        })
    return result


def plan_sequence(bp: dict, fps: float, duration: float | None = None) -> dict:
    """Resample absolute source boundaries once, avoiding per-shot rounding drift."""
    shots = bp.get("shots") or []
    if not shots:
        return {}
    src_fps = float(bp.get("fps") or fps)
    seconds = float(bp.get("duration") or sum(float(s.get("dur_s", 0)) for s in shots))
    n_src = int(bp.get("source_frames") or round(seconds * src_fps))
    if not math.isfinite(fps) or fps <= 0 or src_fps <= 0 or n_src < 1:
        raise ValueError("invalid sequence clock")
    total = round((duration if duration is not None else n_src / src_fps) * fps)
    if total < len(shots):
        raise ValueError("the requested duration cannot fit one frame per reference shot")
    starts, elapsed = [], 0.0
    for i, s in enumerate(shots):
        source = s.get("start_frame", round(float(s.get("start_s", elapsed)) * src_fps))
        earliest = starts[-1] + 1 if starts else 0
        starts.append(min(total - len(shots) + i, max(earliest, round(source * total / n_src))) if i else 0)
        elapsed += float(s.get("dur_s") or 0)
    rows: list[dict] = []
    for i, (s, a, b) in enumerate(zip(shots, starts, starts[1:] + [total])):
        trans = s.get("transition_in") or {}
        kind = trans.get("type", "cut") if i else "cut"
        native = TRANSITIONS.get(kind, "cut")
        direction = trans.get("dir")
        degrees = DIRECTIONS.get(direction)
        # A whip samples the outgoing image in the opposite direction to its travel.
        if native in ("whip_pan", "slide") and degrees is not None:
            degrees = (degrees + 180) % 360
        if native not in ("whip_pan", "slide", "wipe", "tile_matrix", "halftone_wave"):
            degrees = None
        span = trans.get("frames", float(trans.get("td") or 0) * src_fps)
        bridge = min(b - a, max(1, round(span * total / n_src))) if kind != "cut" else 0
        overlap = bridge if native != "cut" else 0
        if overlap:
            rows[-1]["frames"] += overlap
        rows.append({
            "index": i, "start": a, "end": b, "frames": b - a,
            "role": s.get("role") or s.get("archetype"),
            "type": kind, "dir": direction, "bridge": bridge,
            "kind": native, "direction": degrees, "overlap": overlap,
            "reverse": (kind == "zoom" and direction == "out") or (kind in ("iris", "mosaic_ring") and direction == "in"),
        })
    for row, shot in zip(rows, shots):
        camera = (shot.get("motion") or {}).get("camera") or {}
        keys = {}
        for t, x, y, zoom, roll in camera.get("keys", []):
            frame = min(row["end"] - row["start"] - 1, round(t * src_fps * total / n_src))
            keys[frame] = [frame, x, y, zoom, roll]
        row["camera_keys"] = list(keys.values())
        row["camera_moves"] = camera.get("moves", [])
    return {"fps": fps, "frames": total, "shots": rows, "source": bp.get("timing_source", "measured")}


def timing_module(plan: dict, size: tuple[int, int] = (1280, 720)) -> str:
    """Small plain aes module shared by synthesis and subsequent repairs."""
    rows = plan["shots"]
    lines = ["import aesthetic as ae", "", f"FPS = {float(plan['fps'])!r}",
             f"FRAMES = {[r['frames'] for r in rows]}", "TRANSITIONS = ["]
    for row in rows:
        n = row["overlap"]
        if not n:
            lines.append("    None,")
            continue
        extras = ", match_id='lead'" if row["kind"] == "match_move" else ""
        if row["reverse"]:
            extras += ", reverse=True"
        lines.append(f"    ae.transition({row['kind']!r}, duration={n}, direction={row['direction'] or 0}.0{extras}),")
    lines.extend(["]", "from aesthetic.comp import camera as view, track", "CAMERAS = ["])
    for row in rows:
        keys = row["camera_keys"]
        if len(keys) < 2:
            lines.append("    None,")
            continue
        tracks = []
        for j, (prop, factor) in enumerate(zip(("x", "y", "zoom", "roll"), (*size, 1, 1)), 1):
            pairs = [(k[0], round(k[j] * factor, 5)) for k in keys]
            tracks.append(f"{prop}=track({pairs!r})")
        lines.append("    view(" + ", ".join(tracks) + "),")
    lines.extend(["]", "", "def shot(i, name, elements, background, camera=None, ui=None, post=None):",
                  "    return ae.shot(name, frames=FRAMES[i], elements=elements, background=background,",
                  "                   camera=CAMERAS[i] if camera is None else camera, ui=ui, post=post,",
                  "                   transition_in=TRANSITIONS[i])", ""])
    return "\n".join(lines)


def shot_windows(ir: dict) -> list[tuple[int, int, int]]:
    """Return inclusive, non-overlapping editorial windows on the rendered clock."""
    shots = ir.get("shots") or []
    total = int(ir.get("frames") or 1)
    if not shots:
        return [(0, 0, total - 1)]
    starts, cursor, available = [], 0, 0
    for i, sh in enumerate(shots):
        frames = int(sh["frames"])
        tr = sh.get("transition_in") or {}
        overlap = min(int(tr.get("duration") or 0), frames, available) if i and tr.get("kind") != "cut" else 0
        starts.append(cursor - overlap)
        available = frames - overlap
        cursor += available
    return [(i, a, b - 1) for i, (a, b) in enumerate(zip(starts, starts[1:] + [total]))]


def check_sequence(ir: dict, plan: dict) -> dict:
    """Check each ordinal. An omitted shot cannot be replaced by reusing a neighbour."""
    if not plan:
        return {}
    expected, windows = plan["shots"], shot_windows(ir)
    mismatches: list[str] = []
    shots = ir.get("shots") or [ir]
    for field in ("fps", "frames"):
        if ir.get(field) != plan[field]:
            mismatches.append(f"Timeline {field}: expected {plan[field]}, got {ir.get(field)}.")
    if len(expected) != len(windows):
        mismatches.append(f"Shot count: expected {len(expected)}, got {len(windows)}. Preserve each state in order.")
    aligned = matched = 0
    for ref, (i, start, end), shot in zip(expected, windows, shots):
        if (start, end + 1) != (ref["start"], ref["end"]):
            mismatches.append(f"S{i} timing: expected [{ref['start']},{ref['end']}), got [{start},{end+1}).")
        else:
            aligned += 1
        if not i:
            continue
        tr = shot.get("transition_in") or {}
        kind = tr.get("kind") or "cut"
        duration = int(tr.get("duration") or 0) if kind != "cut" else 0
        direction = ref["direction"]
        errors = []
        if kind != ref["kind"]:
            errors.append(f"{kind} instead of {ref['kind']}")
        if duration != ref["overlap"]:
            errors.append(f"overlap {duration}f instead of {ref['overlap']}f")
        if direction is not None and (float(tr.get("direction") or 0) - direction) % 360:
            errors.append(f"expected direction {direction}° ({ref['dir']})")
        if bool(tr.get("reverse")) != ref["reverse"]:
            errors.append(f"expected reverse={ref['reverse']}")
        if kind == "match_move":
            key = tr.get("match_id")
            for j, first in ((i-1, start - windows[i-1][1]), (i, 0)):
                el = next((e for e in shots[j].get("elements", []) if e.get("id") == key), None)
                if not key or not el or el["visible"][0] > first or el["visible"][1] < first + duration - 1:
                    errors.append(f"shared layer {key!r} must remain visible in S{j} during the overlap")
        if errors:
            mismatches.append(f"S{i} transition at f{ref['start']}: " + ", ".join(errors) + ".")
        else:
            matched += 1
    count = max(len(expected), len(windows))
    return {
        "timeline_match": not mismatches, "mismatches": mismatches,
        "expected_shots": len(expected), "actual_shots": len(windows),
        "timing": aligned / count, "transitions": matched / (count - 1) if count > 1 else 1.0,
    }
