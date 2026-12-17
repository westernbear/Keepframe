"""Transfer only bounded reference measurements into witnessed editorial direction."""
from __future__ import annotations

import math
from copy import deepcopy

_UI_ARCHETYPES = {"ui_showcase", "ui_detail", "split_showcase", "macro_control"}


def _finite(value) -> bool:
    return type(value) in (int, float) and -1e9 < value < 1e9


def _unit(value) -> bool:
    return _finite(value) and 0 <= value <= 1


def _choice(value, options):
    return value if isinstance(value, str) and value in options else None


def measure_reference_ui_shots(shots: list[dict]) -> list[dict]:
    """Export ordered real UI observations, excluding paths, pixels, and words."""
    profiles = []
    for shot in shots:
        index, start, end = (shot.get(name) for name in ("index", "start_s", "end_s"))
        archetype = _choice(shot.get("archetype"), _UI_ARCHETYPES)
        if not (archetype and type(index) is int and index >= 0 and _finite(start) and _finite(end)
                and 0 <= start < end):
            continue
        motion, composition, transition = (shot.get(key) or {} for key in ("motion", "composition", "transition_in"))
        measurements = {key: value for key, value in {
            "camera_share": motion.get("camera_share"),
            "motion_energy": motion.get("energy_mean"),
            "motion_attack_fraction": motion.get("attack_ratio"),
            "motion_static_fraction": motion.get("static_frac"),
            "text_height_fraction": composition.get("max_text_h_frac"),
            "transition_duration_s": transition.get("td"),
        }.items() if _unit(value)}
        meaning = {"method": "heuristic", "archetype": archetype}
        for key, value, options in (
            ("ease_profile", motion.get("ease_profile"), ("bouncy", "snappy", "smooth", "cinematic")),
            ("layout", composition.get("layout"), ("full_ui", "split", "grid", "macro", "centered")),
            ("polarity", shot.get("polarity"), ("dark", "light", "accent")),
            ("transition", transition.get("type"), ("cut", "whip", "slide", "zoom", "fade")),
            ("transition_direction", transition.get("dir"), ("left", "right", "up", "down", "in", "out")),
        ):
            if (choice := _choice(value, options)) is not None:
                meaning[key] = choice
        profiles.append({"source": "measured_blueprint", "shot_index": index, "interval_s": [start, end],
                         "measurements": measurements, "interpretation": meaning})
    unique = []
    seen = set()
    for profile in sorted(profiles, key=lambda p: (p["interval_s"][0], p["shot_index"])):
        index = profile["shot_index"]
        if index not in seen and (not unique or profile["interval_s"][0] >= unique[-1]["interval_s"][1] - 1e-6):
            unique.append(profile)
            seen.add(index)
    return unique


def _relative_midpoints(spans):
    start, end = spans[0][0], spans[-1][1]
    return [((lo + hi) * .5 - start) / (end - start) for lo, hi in spans]


def _ordered_pairs(demonstrations, reference):
    """Match the smaller sequence in full, minimizing temporal error without repeats."""
    swapped = len(demonstrations) > len(reference)
    short, long = (reference, demonstrations) if swapped else (demonstrations, reference)
    # For each prefix of the shorter list, record the cheapest set of positions
    # in the longer one. Descending updates prevent reusing the same position.
    best = [(0., ())] + [(math.inf, ())] * len(short)
    for j, position in enumerate(long):
        for i in range(min(j + 1, len(short)), 0, -1):
            error, indexes = best[i-1]
            candidate = (error + abs(short[i-1] - position), (*indexes, j))
            best[i] = min(best[i], candidate)
    indexes = best[-1][1]
    return [(j, i) if swapped else (i, j) for i, j in enumerate(indexes)]


def _grammar(profile):
    measurements = profile["measurements"]
    ease = profile["interpretation"].get("ease_profile")
    energy = measurements.get("motion_energy")
    if ease in ("snappy", "bouncy") or (ease is None and _unit(energy) and energy >= .016):
        shape, target = "brisk", .24
    elif ease == "cinematic" or (ease is None and _unit(energy) and energy <= .007):
        shape, target = "gentle", .36
    else:
        shape, target = "smooth", .30
    # Borrow the feel of an entry only as an in-shot easing budget. The caller
    # may use less time; it does not reinstate a reference wipe over the proof.
    measured_entry = measurements.get("transition_duration_s", 0.)
    if measured_entry > 0.:
        target = max(.24, min(.36, .75 * target + .25 * measured_entry))
    result = {"ease": shape, "transition_s": round(target, 3)}
    if (camera := measurements.get("camera_share")) is not None:
        result["camera_strength"] = round(min(1., camera / .60), 3)
    if (text := measurements.get("text_height_fraction", 0.)) > 0.:
        result["type_height_fraction"] = round(max(.045, min(.14, text)), 4)
    return result


def assign_grammar(board: dict) -> None:
    """Assign proposals after witness timings/geometry are fixed; never alter them.

    Each measured UI shot can label at most one demonstration. Steps with no
    unique match use the existing witness presentation instead of invented style.
    """
    profiles = (board.get("workflow") or {}).get("reference_ui_shots") or []
    if not profiles:
        return
    demonstrations = []
    spans = []
    for shot in board.get("shots", []):
        if shot.get("template") != "ui_clip" or shot.get("role") != "demonstrate":
            continue
        direction = (shot.get("params") or {}).get("direction") or {}
        start, duration = shot.get("start"), shot.get("dur")
        if not (direction.get("source") == "editor_annotation" and _finite(start)
                and _finite(duration) and duration > 0.):
            continue
        direction.pop("grammar", None)
        shot.setdefault("evidence", {}).pop("reference", None)
        demonstrations.append((shot, direction))
        spans.append((start, start + duration))
    if not demonstrations:
        return
    reference_spans = [p["interval_s"] for p in profiles]
    for demo, ref in _ordered_pairs(_relative_midpoints(spans), _relative_midpoints(reference_spans)):
        shot, direction = demonstrations[demo]
        profile = profiles[ref]
        shot["evidence"]["reference"] = deepcopy(profile)
        direction["grammar"] = _grammar(profile)
