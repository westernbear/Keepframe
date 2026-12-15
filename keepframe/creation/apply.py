from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from ..brand.schema import Brand
# Reuse edit.apply's private text/colour raster helpers (same package tree): they
# re-render an element's texture into the given scene directory.
from ..edit.apply import _apply_color, _apply_text, _drop_text_fragment_members, _named
from ..edit.svgraster import rasterize_svg
from ..fonts.registry import FontRegistry
from ..ir.colour import rgb8_to_hex
from ..ir.schema import Background, FontGuess, Gradient, GradientStop, Group, Keyframe, Scene, TextStyle, Track
from ..ir.tracks import PRESET_EASES, element_bbox, eval_props
from ..log import get, scrub_paths
from .colour import apply_brand_accent_selection, select_brand_accent
from .fit import fit_texts
from .planparts import _is_noise_text
from .schema import ContentPlan

log = get(__name__)


def _logo_element_id(scene: Scene) -> Optional[str]:
    # Labelled logo elements win; synthetic reference scenes name the logo sprite by id instead.
    for el in scene.elements:
        if el.label == "logo":
            return el.id
    for el in scene.elements:
        if el.id == "logo":
            return el.id
    return None


def _resolve_logo_path(brand: Brand, brand_dir: Optional[Path]) -> Optional[Path]:
    logo = getattr(brand, "logo", None)
    file = getattr(logo, "file", None) if logo is not None else None
    if not file or not str(file).strip():
        return None
    path = Path(str(file).strip())
    if path.is_absolute() or brand_dir is None:
        return path
    return Path(brand_dir) / path


def _load_logo_pixels(path: Path, brand: Brand, box_w: float, box_h: float):
    logo = getattr(brand, "logo", None)
    is_svg = (getattr(logo, "format", None) == "svg") or path.suffix.lower() == ".svg"
    try:
        if is_svg:
            data = rasterize_svg(path.read_bytes(), math.ceil(box_w), math.ceil(box_h))
            img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        else:
            img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    except Exception as exc:  # fail soft: a bad logo asset is a skip code, not an error
        log.warning("brand logo could not be loaded: %s", scrub_paths(exc))
        return None
    if img is None or img.size == 0:
        return None
    return img


def _copy_ref_assets(ref_dir: Optional[Path], out_dir: Path) -> None:
    """Copy the reference's `assets/` so the created directory is self-contained and helpers
    that resolve textures/fonts against `out_dir` (styled text, sprite recolour) find them."""
    if ref_dir is None:
        return
    try:
        src = Path(ref_dir) / "assets"
        dst = out_dir / "assets"
        if src.is_dir() and src.resolve() != dst.resolve():
            shutil.copytree(src, dst, dirs_exist_ok=True)
    except Exception as exc:
        log.warning("reference assets could not be copied: %s", scrub_paths(exc))


def _prune_elements(scene: Scene, drop_ids: set[str]) -> None:
    if not drop_ids:
        return
    scene.elements = [el for el in scene.elements if el.id not in drop_ids]
    scene.groups = [
        g for g in (g.model_copy(update={"members": [m for m in g.members if m not in drop_ids]}) for g in scene.groups)
        if len(g.members) > 1
    ]
    scene.constraints = [c for c in scene.constraints if not (drop_ids & _named(c.pred))]


def _unify_brand_fonts(scene: Scene, brand: Brand, fonts: FontRegistry) -> int:
    if not brand.fonts:
        return 0
    family = brand.fonts[0]
    face = fonts.face(family)
    source = face.source if face is not None and face.source in ("bundled", "uploaded") else "generic"
    changed = 0
    for el in scene.elements:
        if el.kind != "text":
            continue
        base = el.canonical.font or FontGuess()
        weight = int(base.weight)
        if face is not None:
            lo, hi = face.weight_range
            weight = max(lo, min(hi, weight))
        el.canonical.font = base.model_copy(update={
            "family_guess": family,
            "weight": weight,
            "source": source,
            "file": None,
            "postscript": None,
            "fallback": None,
            "fallback_weight": None,
            "fallback_scale": 1.0,
        })
        if float(el.canonical.font.size_px) >= 48.0 and el.canonical.style is None:
            el.canonical.style = TextStyle(tracking_em=-0.025)
        changed += 1
    return changed


def _sanitize_text_tracks(ref: Scene, scene: Scene, target_ids: set[str]) -> int:
    sanitized_ids: set[str] = set()
    for el in scene.elements:
        if el.kind != "text" or el.id not in target_ids:
            continue
        lo, hi = el.visible
        frames = {lo, (lo + hi) // 2, hi}
        for prop in ("sx", "sy"):
            tr = el.tracks.get(prop)
            if tr is not None:
                for k in tr.keys:
                    if lo <= k.t <= hi:
                        frames.add(int(k.t))
        worst = 1.0
        for f in frames:
            p = eval_props(el, f)
            sx, sy = abs(float(p["sx"])), abs(float(p["sy"]))
            if sx > 0.01 and sy > 0.01:
                worst = max(worst, sx / sy, sy / sx)
        if worst <= 1.12:
            continue
        sx_track = el.tracks.get("sx")
        if sx_track is not None and len(sx_track.keys) >= 2 and "reveal" not in el.tracks:
            s0, s1 = abs(float(sx_track.keys[0].v)), abs(float(sx_track.keys[-1].v))
            if s1 > 0.1 and s0 < 0.85 * s1 and sx_track.keys[-1].t > sx_track.keys[0].t:
                el.tracks["reveal"] = Track(keys=[
                    Keyframe(t=sx_track.keys[0].t, v=max(0.0, min(1.0, s0 / s1)), ease=PRESET_EASES["out_cubic"]),
                    Keyframe(t=sx_track.keys[-1].t, v=1.0),
                ])
        sy_track = el.tracks.get("sy")
        if sy_track is not None:
            clean_keys = [
                k.model_copy(update={"v": max(0.65, min(1.5, float(k.v)))})
                for k in sy_track.keys
            ]
            el.tracks["sy"] = Track(keys=clean_keys)
            el.tracks["sx"] = Track(keys=[k.model_copy(deep=True) for k in clean_keys])
        else:
            el.tracks["sx"] = Track(keys=[Keyframe(t=lo, v=1.0)])
        sanitized_ids.add(el.id)
    if sanitized_ids and scene.constraints:
        try:
            from ..verify.matrix import extract_motions
            bad_motion_ids = {
                m.id for m in extract_motions(ref)
                if m.element in sanitized_ids and m.type == "scale"
            }
            if bad_motion_ids:
                scene.constraints = [c for c in scene.constraints if not (bad_motion_ids & _named(c.pred))]
        except Exception as exc:
            log.warning("sanitize constraint prune skipped: %s", scrub_paths(exc))
    return len(sanitized_ids)


def _clean_image_plate(scene: Scene, scene_dir: Path) -> bool:
    if scene.background.kind != "image" or not scene.background.value:
        return False
    raw = Path(scene.background.value)
    path = raw if raw.is_absolute() else (Path(scene_dir) / raw)
    if not path.is_file():
        return False
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if bgr is None or bgr.size == 0:
        return False
    rgb = bgr[:, :, ::-1]
    h = rgb.shape[0]
    band = max(1, int(round(h * 0.15)))
    top_med = np.median(rgb[:band].reshape(-1, 3), axis=0)
    bot_med = np.median(rgb[max(0, h - band):].reshape(-1, 3), axis=0)
    top_hex = rgb8_to_hex([int(round(float(v))) for v in top_med])
    bot_hex = rgb8_to_hex([int(round(float(v))) for v in bot_med])
    scene.background = Background(
        kind="gradient",
        value=top_hex,
        confidence=1.0,
        gradient=Gradient(
            kind="linear",
            angle=180.0,
            stops=[GradientStop(offset=0.0, color=top_hex), GradientStop(offset=1.0, color=bot_hex)],
        ),
    )
    return True


def create_scene(ref: Scene, ref_dir: Path, brand: Brand, plan: ContentPlan, out_dir: Path, *,
                 brand_dir: Path | None = None,
                 fonts: FontRegistry | None = None, fit: bool = True,
                 brand_accent: bool = False,
                 sanitize_tracks: bool = False,
                 brand_fonts: bool = False,
                 clean_plate: bool = False,
                 drop_noise: bool = False) -> tuple[Scene, dict]:
    if ref is None or brand is None or plan is None:
        raise ValueError("ref, brand and plan are required")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fonts = fonts or FontRegistry()
    _copy_ref_assets(ref_dir, out_dir)

    out = ref.model_copy(deep=True)
    out.id = "created"

    dropped_noise: set[str] = set()
    if drop_noise:
        grouped_ok: set[str] = set()
        present_ref = {el.id: el for el in out.elements}
        for g in out.groups:
            if g.reason == "text_fragments":
                members = [present_ref.get(m) for m in g.members]
                if None not in members and any(el is not None and el.kind == "text" and not _is_noise_text(el.canonical.text) for el in members):
                    grouped_ok.update(g.members)
        for el in out.elements:
            if el.kind == "text" and el.id not in grouped_ok and _is_noise_text(el.canonical.text):
                dropped_noise.add(el.id)
            elif el.kind == "sprite" and el.label != "logo" and el.id != "logo" and el.confidence < 0.55:
                dropped_noise.add(el.id)
        _prune_elements(out, dropped_noise)

    plate_cleaned = _clean_image_plate(out, out_dir) if clean_plate else False
    fonts_unified = _unify_brand_fonts(out, brand, fonts) if brand_fonts else 0

    elements = {el.id: el for el in out.elements}
    skipped: list[str] = []
    # _apply_text with no overflow already widens a box to the new copy, so the fit pass
    # would measure against the widened box and never fire. Snapshot the reference boxes
    # (and fonts) here and restore them before fitting, so fit decides against the layout
    # the reference measured. With fit off, the legacy widened boxes stand.
    orig_boxes = {
        el.id: (float(el.canonical.width), float(el.canonical.height),
                el.canonical.font.model_copy(deep=True) if el.canonical.font is not None else None)
        for el in out.elements if el.kind == "text"
    }

    # Group-aware replacement, mirroring edit.apply.apply_edit: a replacement naming any member of a complete
    # text_fragments group lands on the group's first text member (once per group, last replacement wins) and
    # the other pieces are dropped afterwards, exactly as a manual group retext drops them.
    group_of: dict[str, Group] = {}
    rep_of_group: dict[str, str] = {}
    for g in out.groups:
        if g.reason != "text_fragments":
            continue
        members = [elements.get(m) for m in g.members]
        if None in members:
            continue
        rep = next((el for el in members if el is not None and el.kind == "text"), None)
        if rep is None:
            continue
        rep_of_group[g.id] = rep.id
        for m in g.members:
            group_of[m] = g
    last_for_group: dict[str, int] = {}
    for idx, replacement in enumerate(plan.replacements):
        g = group_of.get(replacement.element_id)
        if g is not None:
            last_for_group[g.id] = idx

    replaced = 0
    retexted_ids: set[str] = set()
    dropped: set[str] = set()
    merged_groups: set[str] = set()
    for idx, replacement in enumerate(plan.replacements):
        if replacement.element_id in dropped_noise:
            skipped.append(f"noise:{replacement.element_id}")
            continue
        g = group_of.get(replacement.element_id)
        if g is not None:
            rep_id = rep_of_group[g.id]
            if last_for_group.get(g.id) != idx:
                skipped.append(f"group:merged:{rep_id}")
                continue
            el = elements.get(rep_id)
            if el is None:
                skipped.append(f"missing_element:{rep_id}")
                continue
            if el.kind != "text":
                skipped.append(f"not_text:{rep_id}")
                continue
            try:
                _apply_text(el, out_dir, replacement.text, None, fonts, retext=True)
            except Exception as exc:
                log.warning("text replacement failed for %s: %s", rep_id, scrub_paths(exc))
                skipped.append(f"apply_failed:{rep_id}")
                continue
            replaced += 1
            retexted_ids.add(rep_id)
            if len(g.members) > 1:
                dropped.update(m for m in g.members if m != rep_id)
                merged_groups.add(g.id)
            continue
        el = elements.get(replacement.element_id)
        if el is None:
            skipped.append(f"missing_element:{replacement.element_id}")
            continue
        if el.kind != "text":
            skipped.append(f"not_text:{replacement.element_id}")
            continue
        try:
            _apply_text(el, out_dir, replacement.text, None, fonts, retext=True)
        except Exception as exc:
            log.warning("text replacement failed for %s: %s", replacement.element_id, scrub_paths(exc))
            skipped.append(f"apply_failed:{replacement.element_id}")
            continue
        replaced += 1
        retexted_ids.add(el.id)

    groups_merged = 0
    if dropped:
        # Survivor dimension change BEFORE the re-centre shift (review #5/#6d): the pieces' union
        # box is PROJECTED scene geometry, so it is converted into the survivor's local canonical
        # dimensions — union extents rotated back by the survivor's rot at that frame and divided
        # by its sx/sy — and written to the survivor (and to orig_boxes, which the fit pass later
        # restores) before _drop_text_fragment_members shifts its tracks. The shift therefore
        # measures the survivor at its final dimensions, scaled/rotated or not. ponytail: tilted
        # (rx/ry projective) and skewed survivors are approximate here — the union extents are
        # rotated back affinely (sx/sy/rot only); an exact inversion needs the projective inverse
        # of tracks.element_corners. Upgrade if tilted group titles measure wrong.
        for gid in merged_groups:
            rep_id = rep_of_group[gid]
            orig = orig_boxes.get(rep_id)
            if orig is None:
                continue
            try:
                grp = next(gg for gg in ref.groups if gg.id == gid)
                first = ref.element(rep_id)
                survivor = out.element(rep_id)
                pieces = [ref.element(m) for m in grp.members]
                shown = lambda f: [p for p in pieces if p.visible[0] <= f <= p.visible[1]]
                f = max(range(first.visible[0], first.visible[1] + 1), key=lambda f: (len(shown(f)), -f))
                u = np.array([element_bbox(p, f, ref.size) for p in shown(f)])
                if len(u):
                    proj_w = float(u[:, 2].max() - u[:, 0].min())
                    proj_h = float(u[:, 3].max() - u[:, 1].min())
                    props = eval_props(first, f)
                    sx = float(props.get("sx", 1.0)) or 1.0
                    sy = float(props.get("sy", 1.0)) or 1.0
                    rot = math.radians(float(props.get("rot", 0.0)))
                    cos_r, sin_r = math.cos(rot), math.sin(rot)
                    local_w = abs(cos_r * proj_w + sin_r * proj_h) / abs(sx)
                    local_h = abs(-sin_r * proj_w + cos_r * proj_h) / abs(sy)
                    if local_w > 0:
                        survivor.canonical.width = float(local_w)
                    if local_h > 0:
                        survivor.canonical.height = float(local_h)
                    orig_boxes[rep_id] = (float(local_w), float(local_h), orig[2])
            except Exception as exc:
                log.warning("group union box failed for %s: %s", rep_id, scrub_paths(exc))
        try:
            _drop_text_fragment_members(ref, out, dropped)
        except Exception as exc:   # fail soft: an unmerged creation still beats no creation
            log.warning("group merge failed: %s", scrub_paths(exc))
            skipped.append("group:drop_failed")
        else:
            groups_merged = len(merged_groups)
            elements = {el.id: el for el in out.elements}

    sanitized = _sanitize_text_tracks(ref, out, retexted_ids) if sanitize_tracks else 0

    # Brand accent SELECTION before fitting, application after (review #7): sprites may
    # recolour now (fit never moves them); text recolour is deferred until after fit and
    # re-validated on the fitted geometry inside apply_brand_accent_selection.
    colour_codes: list[str] = []
    brand_selection: list = []
    brand_accent_order: list = []
    if brand_accent:
        try:
            brand_selection, selection_codes, brand_accent_order = select_brand_accent(out, brand, scene_dir=out_dir)
            colour_codes.extend(selection_codes)
            colour_codes.extend(apply_brand_accent_selection(
                out, out_dir, brand_selection, brand_accent_order, fonts=fonts, kinds=("sprite",)))
        except Exception as exc:  # fail soft: the brand pass never fails a creation
            log.warning("brand accent pass failed: %s", scrub_paths(exc))
            colour_codes = ["colour:failed"]
            brand_selection = []

    fit_codes: list[str] = []
    if fit:
        for el in out.elements:
            orig = orig_boxes.get(el.id)
            if orig is not None and el.kind == "text":
                el.canonical.width, el.canonical.height = orig[0], orig[1]
                el.canonical.font = orig[2].model_copy(deep=True) if orig[2] is not None else None
        try:
            fit_codes = fit_texts(out, out_dir, fonts=fonts)
        except Exception as exc:  # fail soft: fitting never fails a creation
            log.warning("text fit pass failed: %s", scrub_paths(exc))
            fit_codes = ["fit:failed"]

    if brand_accent and brand_selection:
        try:
            colour_codes.extend(apply_brand_accent_selection(
                out, out_dir, brand_selection, brand_accent_order, fonts=fonts, kinds=("text",)))
        except Exception as exc:  # fail soft: the brand pass never fails a creation
            log.warning("brand accent text pass failed: %s", scrub_paths(exc))
            colour_codes.append("colour:failed")

    logo_replaced = False
    logo_id = plan.logo_element or _logo_element_id(out)
    logo_el = elements.get(logo_id) if logo_id else None
    if logo_el is None:
        skipped.append("no_logo_element")
    else:
        asset_path = _resolve_logo_path(brand, brand_dir)
        box_w, box_h = float(logo_el.canonical.width), float(logo_el.canonical.height)
        img = None
        if asset_path is not None and asset_path.is_file() and box_w > 0 and box_h > 0:
            img = _load_logo_pixels(asset_path, brand, box_w, box_h)
        if img is None:
            skipped.append("no_logo_asset")
        else:
            name = f"{logo_id}.brand.png"
            dest = out_dir / "assets" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if cv2.imwrite(str(dest), img):  # BGR(A) order as loaded
                h, w = img.shape[:2]
                scale = min(box_w / w, box_h / h)
                logo_el.canonical.texture = f"assets/{name}"
                logo_el.canonical.texture_pad = 0.0
                logo_el.canonical.width = float(w * scale)
                logo_el.canonical.height = float(h * scale)
                logo_replaced = True
            else:
                skipped.append("no_logo_asset")

    recolored = 0
    for item in plan.recolor:
        el = elements.get(item.element_id)
        if el is None:
            skipped.append(f"missing_element:{item.element_id}")
            continue
        try:
            _apply_color(el, out_dir, item.hex, fonts)
        except Exception as exc:
            log.warning("recolour failed for %s: %s", item.element_id, scrub_paths(exc))
            skipped.append(f"apply_failed:{item.element_id}")
            continue
        recolored += 1

    report = {
        "scene_id": "created",
        "replaced": replaced,
        "groups_merged": groups_merged,
        "recolor": recolored,
        "logo_replaced": logo_replaced,
        "skipped": skipped,
        "fit": fit_codes,
        "colour": colour_codes,
        "sanitized": sanitized,
        "fonts_unified": fonts_unified,
        "plate_cleaned": plate_cleaned,
        "dropped_noise": len(dropped_noise),
    }
    return out, report
