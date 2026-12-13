from __future__ import annotations
from typing import Any, Optional, Sequence
import numpy as np
from scipy.stats import wasserstein_distance
from ..ir.colour import hex_to_rgb8, srgb_to_lab

# Every function accepts either a StyleDNA (or a DNA-like object) or the bare
# sub-structure (palette list, histogram dict, value list, typography list), so
# callers can compare whole scenes or single facets with the same helpers.


def _palette_of(value: Any) -> list[Any]:
    palette = getattr(value, "palette", value)
    return list(palette) if palette else []


def _hist_of(value: Any, attr: str) -> dict[str, float]:
    hist = getattr(value, attr, value)
    return dict(hist) if isinstance(hist, dict) else {}


def _values_of(value: Any, attr: str) -> list[float]:
    values = getattr(value, attr, value)
    if values is None or isinstance(values, (str, bytes, dict)):
        return []
    return [float(v) for v in values]


def _lab(colour: Any) -> np.ndarray:
    try:
        return srgb_to_lab(np.array([hex_to_rgb8(str(colour))], dtype=np.float64))
    except Exception:
        return srgb_to_lab(np.zeros((1, 3), dtype=np.float64))


def _hist_l1(a: dict[str, float], b: dict[str, float]) -> float:
    return float(sum(abs(a.get(key, 0.0) - b.get(key, 0.0)) for key in set(a) | set(b)))


def palette_distance(a: Any, b: Any) -> float:
    """Symmetric mass-weighted nearest-neighbour CIELAB ΔE in [0, 100]; 0.0 when both are empty.

    Semantics fixed per review: an optimal one-to-one ASSIGNMENT lets unmatched mass disappear
    (100% white vs 1% white + 99% black scored 0.0 — a false pass). Each colour's distance to the
    OTHER palette's nearest colour is weighted by its own mass on BOTH sides, so unmatched colour
    mass costs its full distance: identical palettes stay 0.0 (weight reshuffles are invisible),
    missing mass and unmatched dominant colours score high. Empty-vs-populated scores 100."""
    def colours_and_weights(entries: list[Any]) -> tuple[list[Any], np.ndarray]:
        def weight_of(entry: Any) -> float:
            return float(entry.get("weight", 0.0) if isinstance(entry, dict) else getattr(entry, "weight", 0.0))

        entries = sorted(entries, key=lambda e: -weight_of(e))
        colours = [(e.get("color", "#000000") if isinstance(e, dict) else getattr(e, "color", "#000000")) for e in entries]
        weights = np.array([weight_of(e) for e in entries], dtype=np.float64)
        return colours, weights

    colours_a, weights_a = colours_and_weights(_palette_of(a))
    colours_b, weights_b = colours_and_weights(_palette_of(b))
    if not colours_a and not colours_b:
        return 0.0
    if not colours_a or not colours_b:
        return 100.0   # one side describes colour and the other describes none: maximal mismatch
    labs_a = np.vstack([_lab(c) for c in colours_a])
    labs_b = np.vstack([_lab(c) for c in colours_b])
    deltas = np.linalg.norm(labs_a[:, None, :] - labs_b[None, :, :], axis=-1)   # pairwise (na, nb)
    total_mass = float(weights_a.sum() + weights_b.sum())
    if total_mass <= 0:
        return 0.0
    score = (float((weights_a * deltas.min(axis=1)).sum()) + float((weights_b * deltas.min(axis=0)).sum())) / total_mass
    return float(min(score, 100.0))


def ease_hist_l1(a: Any, b: Any) -> float:
    return _hist_l1(_hist_of(a, "ease_hist"), _hist_of(b, "ease_hist"))


def _duration_like(a: Any, b: Any, attr: str) -> float:
    values_a, values_b = _values_of(a, attr), _values_of(b, attr)
    if not values_a and not values_b:
        return 0.0
    if not values_a or not values_b:
        return 1.0
    return float(wasserstein_distance(values_a, values_b))


def duration_distance(a: Any, b: Any) -> float:
    return _duration_like(a, b, "durations_s")


def stagger_distance(a: Any, b: Any) -> float:
    return _duration_like(a, b, "stagger_gaps_s")


def motion_mix_l1(a: Any, b: Any) -> float:
    return _hist_l1(_hist_of(a, "motion_mix"), _hist_of(b, "motion_mix"))


def _typeface_keys(value: Any) -> set[tuple[str, int]]:
    faces = getattr(value, "typography", value)
    keys: set[tuple[str, int]] = set()
    for face in faces or []:
        if isinstance(face, dict):
            family, weight = face.get("family", ""), face.get("weight", 0)
        else:
            family, weight = getattr(face, "family", ""), getattr(face, "weight", 0)
        keys.add((str(family).casefold(), int(weight)))
    return keys


def typography_match(a: Any, b: Any) -> float:
    keys_a, keys_b = _typeface_keys(a), _typeface_keys(b)
    if not keys_a and not keys_b:
        return 1.0
    return len(keys_a & keys_b) / len(keys_a | keys_b)


def structure_identity(a: Any, b: Any) -> dict[str, bool]:
    counts_a = getattr(a, "counts", None) or {}
    counts_b = getattr(b, "counts", None) or {}
    entrances_a = list(getattr(a, "entrance_starts_s", None) or [])
    entrances_b = list(getattr(b, "entrance_starts_s", None) or [])
    return {
        "fps_match": abs(float(getattr(a, "fps", 0.0)) - float(getattr(b, "fps", 0.0))) < 1e-6,
        "frames_match": getattr(a, "frames", None) == getattr(b, "frames", None),
        "counts_match": all(counts_a.get(key, 0) == counts_b.get(key, 0) for key in ("elements", "text", "sprite")),
        "entrances_match": len(entrances_a) == len(entrances_b)
        and all(abs(float(x) - float(y)) <= 1e-6 for x, y in zip(entrances_a, entrances_b)),
    }


def _ngrams(texts: Sequence[str]) -> tuple[str, set[str]]:
    joined = " ".join(" ".join(str(t).split()) for t in texts).strip()
    return joined, {joined[i:i + 3] for i in range(len(joined) - 2)} if len(joined) >= 3 else set()


def text_overlap(ref_texts: list[str], new_texts: list[str]) -> float:
    if not ref_texts or not new_texts:
        return 0.0
    joined_a, grams_a = _ngrams(ref_texts)
    joined_b, grams_b = _ngrams(new_texts)
    if not joined_a or not joined_b:
        return 0.0
    if not grams_a and not grams_b:
        return 1.0 if joined_a == joined_b else 0.0
    union = grams_a | grams_b
    return len(grams_a & grams_b) / len(union) if union else 0.0


def compare(ref: Any, new: Any, *, ref_texts: Optional[Sequence[str]] = None,
            new_texts: Optional[Sequence[str]] = None) -> dict[str, Any]:
    return {
        "palette_distance": palette_distance(ref, new),
        "ease_hist_l1": ease_hist_l1(ref, new),
        "duration_distance": duration_distance(ref, new),
        "stagger_distance": stagger_distance(ref, new),
        "motion_mix_l1": motion_mix_l1(ref, new),
        "typography_match": typography_match(ref, new),
        "structure": structure_identity(ref, new),
        "originality_text_overlap": text_overlap(list(ref_texts or []), list(new_texts or [])),
    }
