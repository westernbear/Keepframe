from __future__ import annotations
import math
from pathlib import Path
from typing import Optional
import cv2
import numpy as np
from ..ir.colour import hex_to_rgb8, rgb8_to_hex
from ..ir.schema import HEX_RE, Scene
from ..ir.tracks import PRESET_EASES
from ..verify.matrix import extract_motions
from .schema import PaletteEntry, StyleDNA, TypeFace

_EASE_NAMES = {tuple(v): k for k, v in PRESET_EASES.items()}
_MAX_PALETTE = 12
_MAX_TYPOGRAPHY = 8
_MAX_SEGMENTS = 512


def _normalise_colour(value: object) -> Optional[str]:
    if not isinstance(value, str) or not HEX_RE.fullmatch(value.strip()):
        return None
    try:
        return rgb8_to_hex(hex_to_rgb8(value.strip()))
    except (ValueError, IndexError):
        return None


def _resolve(scene_dir: Optional[Path], value: Optional[str]) -> Optional[Path]:
    if scene_dir is None or not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = scene_dir / path
    return path if path.is_file() else None


def _texture_mean_colour(path: Path) -> Optional[str]:
    """Alpha-weighted mean RGB (alpha > 10) of a texture, or None when unreadable."""
    try:
        img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if img is None or img.size == 0:
            return None
        if img.ndim == 2:
            mean_gray = float(img.mean())
            return rgb8_to_hex([round(mean_gray)] * 3)
        channels = img.shape[2]
        if channels == 1:
            mean_gray = float(img[:, :, 0].mean())
            return rgb8_to_hex([round(mean_gray)] * 3)
        if channels == 2:  # grey + alpha
            grey = img[:, :, 0].astype(np.float64)
            alpha = img[:, :, 1].astype(np.float64)
            mask = alpha > 10
            if not mask.any() or float(alpha[mask].sum()) <= 0:
                return None
            mean = float((grey[mask] * alpha[mask]).sum() / alpha[mask].sum())
            return rgb8_to_hex([round(mean)] * 3)
        bgr = img[:, :, :3].astype(np.float64)
        if channels >= 4:
            alpha = img[:, :, 3].astype(np.float64)
            mask = alpha > 10
            if not mask.any():
                return None
            weights = alpha[mask]
            if float(weights.sum()) <= 0:
                return None
            mean_bgr = (bgr[mask] * weights[:, None]).sum(axis=0) / weights.sum()
        else:
            mean_bgr = bgr.reshape(-1, 3).mean(axis=0)
        rgb = np.clip(np.rint(mean_bgr[::-1]), 0, 255).astype(int)
        return rgb8_to_hex(rgb.tolist())
    except Exception:
        return None


def _background_image_entries(budget: float, path: Path) -> list[PaletteEntry]:
    """Top-5 colour bins (4 bits/channel) of a background image, weighted by pixel share."""
    try:
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            return []
        rgb = img[:, :, ::-1]
        quantised = rgb >> 4
        keys = (quantised[:, :, 0].astype(np.int32) << 8) | (quantised[:, :, 1].astype(np.int32) << 4) | quantised[:, :, 2].astype(np.int32)
        bins, counts = np.unique(keys, return_counts=True)
        order = np.argsort(-counts, kind="stable")[:5]
        flat_rgb = rgb.reshape(-1, 3)
        flat_keys = keys.ravel()
        total = float(keys.size)
        entries = []
        for idx in order:
            pixels = flat_rgb[flat_keys == bins[idx]]
            if pixels.size == 0:
                continue
            mean_rgb = np.clip(np.rint(pixels.mean(axis=0)), 0, 255).astype(int)
            entries.append(PaletteEntry(color=rgb8_to_hex(mean_rgb.tolist()),
                                        weight=budget * float(counts[idx]) / total,
                                        role="background"))
        return entries
    except Exception:
        return []


def _content_colours(scene: Scene, scene_dir: Optional[Path]) -> list[tuple[str, float]]:
    """(colour, area) per element whose colour resolves; unresolvable elements are skipped."""
    out: list[tuple[str, float]] = []
    for el in scene.elements:
        colour = _normalise_colour(el.canonical.color) if el.canonical.color else None
        if colour is None and scene_dir is not None and el.canonical.texture:
            path = _resolve(scene_dir, el.canonical.texture)
            if path is not None:
                colour = _texture_mean_colour(path)
        if colour is None:
            continue
        area = float(el.canonical.width) * float(el.canonical.height)
        if not math.isfinite(area) or area < 0:
            area = 0.0
        out.append((colour, area))
    return out


def _background_entries(scene: Scene, budget: float, scene_dir: Optional[Path]) -> list[PaletteEntry]:
    bg = scene.background
    if bg.kind == "color":
        colour = _normalise_colour(bg.value)
        return [PaletteEntry(color=colour, weight=budget, role="background")] if colour else []
    if bg.kind == "gradient":
        gradient = bg.gradient
        if gradient is None and bg.gradient_keys:
            gradient = bg.gradient_keys[0].gradient
        if gradient is None or not gradient.stops:
            return []
        share = budget / len(gradient.stops)
        entries = []
        for stop in gradient.stops:
            colour = _normalise_colour(stop.color)
            if colour:
                entries.append(PaletteEntry(color=colour, weight=share, role="background"))
        return entries
    if bg.kind in ("image", "video"):
        if scene_dir is None:
            return []
        path = _resolve(scene_dir, bg.value)
        return _background_image_entries(budget, path) if path is not None else []
    return []


def _merge_palette(entries: list[PaletteEntry]) -> list[PaletteEntry]:
    merged: dict[tuple[str, str], float] = {}
    for entry in entries:
        key = (entry.role, entry.color)
        merged[key] = merged.get(key, 0.0) + entry.weight
    palette = [PaletteEntry(color=colour, weight=weight, role=role)  # type: ignore[arg-type]
               for (role, colour), weight in merged.items()]
    palette.sort(key=lambda e: (-e.weight, e.color, e.role))
    return palette[:_MAX_PALETTE]


def _seconds(frame: float, fps: float) -> float:
    return round(frame / fps, 4) if fps > 0 else 0.0


def _motion_mix(scene: Scene) -> dict[str, float]:
    try:
        motions = extract_motions(scene, steps=True)
    except Exception:
        return {}
    if not motions:
        return {}
    counts: dict[str, int] = {}
    for motion in motions:
        counts[motion.type] = counts.get(motion.type, 0) + 1
    total = sum(counts.values())
    return {name: count / total for name, count in counts.items()} if total else {}


def extract_style(scene: Scene, scene_dir: Path | None = None) -> StyleDNA:
    # Content weights are frame-area fractions (element area / canvas area), so the
    # background budget is the uncovered remainder and palette weights sum to ~1.
    # Normalising content to sum 1 instead would leave the background no budget.
    coloured = _content_colours(scene, scene_dir)
    canvas_area = float(scene.size[0]) * float(scene.size[1]) if len(scene.size) == 2 else 0.0
    total_area = canvas_area if canvas_area > 0 else sum(area for _, area in coloured)
    if total_area > 0:
        content_weights = [area / total_area for _, area in coloured]
    elif coloured:
        content_weights = [1.0 / len(coloured)] * len(coloured)
    else:
        content_weights = []
    content_entries = [PaletteEntry(color=colour, weight=weight, role="content")
                       for (colour, _), weight in zip(coloured, content_weights)]
    budget = max(0.0, 1.0 - sum(content_weights))
    palette = _merge_palette(_background_entries(scene, budget, scene_dir) + content_entries)

    typography_by_key: dict[tuple[str, int], TypeFace] = {}
    for el in scene.elements:
        font = el.canonical.font
        if el.kind != "text" or font is None:
            continue
        key = (font.family_guess.casefold(), int(font.weight))
        face = typography_by_key.get(key)
        if face is None:
            face = TypeFace(family=font.family_guess, weight=int(font.weight))
            typography_by_key[key] = face
        face.sizes.append(float(font.size_px))
        face.tracking_em.append(float(el.canonical.style.tracking_em) if el.canonical.style else 0.0)
        face.count += 1
    typography = sorted(typography_by_key.values(),
                         key=lambda f: (-f.count, f.family.casefold(), f.family))[:_MAX_TYPOGRAPHY]

    ease_counts: dict[str, int] = {}
    durations: list[float] = []
    for el in scene.elements:
        for track in el.tracks.values():
            for a, b in zip(track.keys, track.keys[1:]):
                if abs(b.v - a.v) <= 1e-6:
                    continue
                name = _EASE_NAMES.get(tuple(a.ease)) if a.ease else "linear"
                if name is None:
                    name = "custom"
                ease_counts[name] = ease_counts.get(name, 0) + 1
                # ponytail: the 512 cap keeps the earliest 512 moving segments in
                # element/track order (before the ascending sort); lift it only if
                # long scenes need their full duration tails in the fingerprint.
                if scene.fps > 0 and len(durations) < _MAX_SEGMENTS:
                    durations.append(round((b.t - a.t) / scene.fps, 4))
    segment_total = sum(ease_counts.values())
    ease_hist = {name: count / segment_total for name, count in ease_counts.items()} if segment_total else {}
    durations.sort()

    starts = sorted({el.visible[0] for el in scene.elements})
    entrance_starts_s = [_seconds(frame, scene.fps) for frame in starts]
    stagger_gaps_s = [round((b - a) / scene.fps, 4) if scene.fps > 0 else 0.0
                      for a, b in zip(starts, starts[1:])][:512]

    return StyleDNA(
        scene_id=scene.id,
        size=tuple(scene.size),  # type: ignore[arg-type]
        fps=float(scene.fps),
        frames=int(scene.frames),
        palette=palette,
        typography=typography,
        ease_hist=ease_hist,
        durations_s=durations,
        stagger_gaps_s=stagger_gaps_s,
        entrance_starts_s=entrance_starts_s,
        motion_mix=_motion_mix(scene),
        counts={
            "elements": len(scene.elements),
            "text": sum(1 for el in scene.elements if el.kind == "text"),
            "sprite": sum(1 for el in scene.elements if el.kind == "sprite"),
            "ui": sum(1 for el in scene.elements if el.kind == "ui"),
            "logo": sum(1 for el in scene.elements if el.label == "logo"),
        },
    )
