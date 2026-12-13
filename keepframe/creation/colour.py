from __future__ import annotations

import colorsys
from pathlib import Path

import numpy as np

from ..brand.schema import Brand
from ..edit.apply import _apply_color
from ..fonts.registry import FontRegistry
from ..ir.colour import delta_e, hex_to_rgb8, rgb8_to_hex, srgb_to_lab
from ..ir.schema import Scene
from ..ir.tracks import element_bbox
from ..log import get, scrub_paths
# Reused WCAG helpers (importable with no side effects): relative luminance/contrast, the
# nearest-stop-by-centre-y background rule, and the rest-frame definition all live in polish.
from ..polish.check import _background_colour, _contrast, _rest_frame, _sample_image_bg

log = get(__name__)

_DELTA_E_THRESHOLD = 12.0
_LARGE_TEXT_PX = 24.0


def _parse(colour: object) -> tuple[int, int, int] | None:
    if not isinstance(colour, str) or not colour.strip():
        return None
    try:
        return hex_to_rgb8(colour.strip())
    except (ValueError, IndexError):
        return None


def _saturation(rgb: tuple[int, int, int]) -> float:
    return colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)[1]


def _most_saturated(items: list[tuple[str, tuple[int, int, int]]]) -> tuple[str, tuple[int, int, int]] | None:
    best: tuple[str, tuple[int, int, int]] | None = None
    best_sat = -1.0
    for hex_value, rgb in items:
        sat = _saturation(rgb)
        if sat > best_sat:  # strictly greater: ties keep the first
            best, best_sat = (hex_value, rgb), sat
    return best


def _font_size(el) -> float:
    font = el.canonical.font
    return float((font.size_px if font is not None else None) or 32.0)


def _centre_y(scene: Scene, el, height: int) -> tuple[float, int]:
    rest = _rest_frame(el)
    try:
        _, y0, _, y1 = element_bbox(el, rest, scene.size)
        return (y0 + y1) / 2, rest
    except Exception:
        return (height / 2 if height > 0 else 0.0), rest


def _choose(scene: Scene, el, accent_order: list[tuple[str, tuple[int, int, int]]],
            height: int, *, scene_dir: Path | None = None,
            img_cache: dict[Path, np.ndarray | None] | None = None) -> tuple[str | None, bool]:
    """(chosen brand hex, background known?) for `el` on its CURRENT geometry: vivid-first walk
    against the background sampled behind its centre at its rest frame. Image/video backgrounds
    sample the actual background image when available, else unknown (known=False)."""
    centre_y, rest = _centre_y(scene, el, height)
    if scene.background.kind == "image":
        try:
            box = element_bbox(el, rest, scene.size)
        except Exception:
            w = float(scene.size[0]) if scene.size else 0.0
            box = (0.0, 0.0, w, float(height))
        bg = _sample_image_bg(scene_dir, scene.background.value, box, img_cache)
    else:
        bg = _background_colour(scene.background, rest, centre_y, height)
    if bg is None:
        return None, False
    threshold = 3.0 if el.kind == "sprite" or _font_size(el) >= _LARGE_TEXT_PX else 4.5
    for accent_hex, _ in accent_order:  # vivid first; the first that passes wins
        ratio = _contrast(accent_hex, bg)
        if ratio is not None and ratio >= threshold:
            return accent_hex, True
    return None, True


def select_brand_accent(scene: Scene, brand: Brand, *, scene_dir: Path | None = None):
    """Brand-accent SELECTION (review #7): choose which elements are accent candidates and a
    tentative brand colour for each, on the scene's current geometry. Returns
    (selections, early_codes, accent_order) where each selection is (element, tentative_hex,
    background_known). Elements with role == "background" are excluded explicitly. Text contrast
    is NOT settled here: create_scene re-validates text on the fitted geometry at apply time."""
    if scene is None or brand is None:
        raise ValueError("scene and brand are required")
    brand_items: list[tuple[str, tuple[int, int, int]]] = []
    for entry in brand.colors or []:
        hex_value = getattr(entry, "hex", None)
        rgb = _parse(hex_value)
        if rgb is not None:
            brand_items.append((rgb8_to_hex(rgb), rgb))
    if not brand_items:
        return [], ["colour:no_brand_accent"], []
    # Vivid-first order, but not single-colour: when the most vivid accent fails the contrast
    # gate against the background behind an element, the next brand colour is tried before
    # giving up (professional recolour keeps the brand ON the page, not just in the palette).
    accent_order = sorted(brand_items, key=lambda item: _saturation(item[1]), reverse=True)
    brand_rgbs = {rgb for _, rgb in brand_items}

    ref_items: list[tuple[str, tuple[int, int, int]]] = []
    for el in scene.elements:
        if el.kind not in ("text", "sprite") or getattr(el, "role", None) == "background":
            continue
        colour = el.canonical.color
        rgb = _parse(colour)
        if rgb is not None:
            ref_items.append((str(colour), rgb))
    if not ref_items:
        return [], ["colour:no_reference_accent"], accent_order
    ref_picked = _most_saturated(ref_items)
    assert ref_picked is not None  # ref_items is non-empty
    _, ref_rgb = ref_picked
    ref_lab = srgb_to_lab(np.asarray(ref_rgb, dtype=np.float64))
    height = int(scene.size[1]) if scene.size and len(scene.size) > 1 else 0

    selections = []
    img_cache: dict[Path, np.ndarray | None] = {}
    for el in scene.elements:
        if el.kind not in ("text", "sprite") or getattr(el, "role", None) == "background":
            continue
        rgb = _parse(el.canonical.color)
        if rgb is None:
            continue
        if el.kind == "text":
            if rgb != ref_rgb:
                lab = srgb_to_lab(np.asarray(rgb, dtype=np.float64))
                if float(delta_e(lab, ref_lab)) >= _DELTA_E_THRESHOLD:
                    continue
        elif rgb != ref_rgb:  # sprites: exact colour match only, never an approximation
            continue
        if rgb in brand_rgbs:  # already a brand colour: nothing to do (silent)
            continue
        tentative, known = _choose(scene, el, accent_order, height, scene_dir=scene_dir, img_cache=img_cache)
        selections.append((el, tentative, known))
    return selections, [], accent_order


def apply_brand_accent_selection(scene: Scene, scene_dir: Path, selections, accent_order, *,
                                 fonts: FontRegistry | None = None,
                                 kinds: tuple[str, ...] = ("text", "sprite")) -> list[str]:
    """Apply a selection from select_brand_accent. Text elements are RE-validated here — the
    vivid-first walk re-runs on their current (fitted) geometry, so a colour chosen pre-fit
    never survives a background the fitted box no longer passes against. Sprites use their
    selection-time choice (fit never moves them). Unknown sampled backgrounds record
    `colour:unknown_bg:<id>` instead of a contrast failure."""
    scene_dir = Path(scene_dir)
    height = int(scene.size[1]) if scene.size and len(scene.size) > 1 else 0
    codes: list[str] = []
    img_cache: dict[Path, np.ndarray | None] = {}
    for el, tentative, known in selections:
        if el.kind not in kinds:
            continue
        try:
            if el.kind == "text":
                chosen, known_now = _choose(scene, el, accent_order, height, scene_dir=scene_dir, img_cache=img_cache)
            else:
                chosen, known_now = tentative, known
            if not known_now:
                codes.append(f"colour:unknown_bg:{el.id}")
                continue
            if chosen is None:
                codes.append(f"colour:contrast:{el.id}")
                continue
            _apply_color(el, scene_dir, chosen, fonts)
            codes.append(f"colour:applied:{el.id}")
        except Exception as exc:
            log.warning("brand accent failed for %s: %s", el.id, scrub_paths(exc))
            codes.append(f"colour:failed:{el.id}")
    return codes


def apply_brand_accent(scene: Scene, scene_dir: Path, brand: Brand, *,
                       fonts: FontRegistry | None = None) -> list[str]:
    """Recolour the reference scene's accent role to the brand's most vivid colour, in place.

    Roles, never tints: text elements whose colour is the reference accent (or within a
    CIELAB ΔE of 12 of it) and sprites whose colour is exactly the reference accent are
    candidates. The background (role == "background") is never recoloured, and a candidate is
    only recoloured when the brand accent still passes WCAG contrast against the background
    behind it. Creation uses the staged select/apply pair so text contrast is validated on the
    fitted geometry (review #7); this one-shot form selects and applies on the same geometry.
    """
    selections, early_codes, accent_order = select_brand_accent(scene, brand, scene_dir=scene_dir)
    if early_codes:
        return early_codes
    return apply_brand_accent_selection(scene, scene_dir, selections, accent_order, fonts=fonts)
