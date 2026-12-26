"""General `aes` (`ae.comp` / `keepframe.scene/3`) synthesis & closed-loop render-critique agent.

Replaces the fixed 26-template ceiling with an agentic, compiler-and-vision-grounded loop:
1. Supplies a concise typed `ae.comp` language card + the assimilated `ReferenceDossier`.
2. Generates a modular `aes` program (`theme.py`, `shot_*.py`, `main.py`).
3. Compiles with `aes compile` (feeding exact `DSL00x`/`IR00x` line errors back to repair).
4. Inspects layout (`aes inspect`) + renders fast keyframe samples (`samples=1`) into a
   side-by-side comparison sheet against the reference's study sheet.
5. Scores general, domain-agnostic assimilation metrics (layout health, dead air, polarity &
   perceptual palette ΔE, spatial fill balance, shot cadence gap) + optional VLM visual craft
   critique, keeping the highest-scoring take across repair iterations.
"""
from __future__ import annotations

import base64
import colorsys
import json
import re
import shutil
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from ..log import describe, get
from .sequence import check_sequence, plan_sequence, shot_windows, timing_module
from ..render.aes import compile_aes, inspect_aes_program, render_aes_program

log = get("keepframe.launch.aes_agent")

SCHEMA = "keepframe.aes-critique/1"


def aes_language_card() -> str:
    """Concise, typed reference card for the `ae.comp(...)` (`keepframe.scene/3`) DSL."""
    return (
        "# aesthetic++ (`aes`) Composition DSL Reference (`keepframe.scene/3`)\n"
        "Strict typed Python subset: NO while/lambda/try/with/f-strings/augmented-assign/classes-with-methods.\n"
        "Allowed imports: `import aesthetic as ae`, `from aesthetic.comp import ...`, `import math`, "
        "and local sibling `.py` modules in the same folder (e.g., `import theme`, `import shot_01`).\n"
        "Bind the final `ae.comp(...)` value to module-level `scene`.\n\n"
        "## Root, Shots, Transitions, Camera, Tracks\n"
        "- `ae.comp(id, size=(W, H), fps=30.0, shots=[...], audio=[...], post=ae.fx.post(grain=ae.fx.grain(0.02), vignette=ae.fx.vignette(0.15)), motion_blur=...)`\n"
        "- `ae.shot(id, frames=N, elements=[...], background=bg_color('#000000'), camera=..., ui=..., transition_in=...)`\n"
        "- `ae.transition(kind='cut'|'crossfade'|'slide'|'match_move'|'dip'|'whip_pan'|'zoom_through'|'wipe'|'flash'|'tile_matrix'|'halftone_wave'|'mosaic_ring'|'iris', duration=10, direction=0.0, color=None, tile_size=None, match_id=None, reverse=False)`\n"
        "- `camera(x=..., y=..., zoom=..., roll=..., rx=..., ry=..., shake=camera_shake(...))`\n"
        "- `track([key(frame, val, ease=(0.22,1,0.36,1), hold=False), ...], modifiers=[wiggle(...), loop_track(...), speed_ramp(...)])`\n"
        "- `tracks(x=..., y=..., sx=..., sy=..., rot=..., skx=..., opacity=..., reveal=..., rx=..., ry=..., tracking=...)`\n"
        "- Import camera, track, tracks, key, bg_color from aesthetic.comp. A root camera spans cuts, shot cameras use local time. "
        "Use match_move with the same visible top-level match_id in both shots. reverse=True closes an iris or pulls out of zoom_through. "
        "slide and whip_pan at 0 degrees move the image left, wipe at 0 reveals toward the right.\n"
        "- Backgrounds: `bg_color('#hex')`, `bg_gradient(gradient([(0,'#a'),(1,'#b')], kind='linear'|'radial', angle=180))`, `bg_image('path')`, `bg_video('path')`\n\n"
        "## Layers (`ae.layer.*`)\n"
        "- `shape(id, width, height, fill='#hex', fill_gradient=..., stroke='#hex', stroke_width=1.5, corner_radius=16, anim_width=..., anim_height=..., anim_radius=..., beam=border_beam(...), backdrop_blur=..., shadow=[...], vfx=[...], tracks=...)`\n"
        "- `text(id, content, width, height, font_spec=font('Inter', size_px=48, weight=600, source='bundled'), color='#fff', kinetic_anim=kinetic(unit='word'|'char'|'line', stagger_frames=4, duration_frames=14, from_y=24, from_blur=8), mode=typewriter_mode(...)|scramble_mode(...)|counter_mode(start_frame, duration_frames, start_val, end_val, decimals=0, suffix='')|path_text_mode(...)|slot_wheel_mode(items=[...], active_index=track(...)), tracks=...)`\n"
        "- `rich_text(id, spans=[span('A '), span('B', color='#000', highlight_color='#38bdf8', highlight_progress=...)], width, height, align='center'|'left'|'right', ...)`\n"
        "- `svg(id, view_box=(0,0,100,100), paths=[svg_path(d, stroke=..., fill=..., dash=svg_dash(...), morph_keys=[morph_key(t, d2)])], width, height, ...)`\n"
        "- `shader(id, 'aurora'|'swirl'|'noise'|'dot_grid'|'crosshair_grid'|'checkerboard'|'radial_glow'|'liquid_wave', width, height, colors=(...), scale=1.0, speed=1.0, corner_radius=0, blend=..., tracks=...)`\n"
        "- `group(id, children=[...], width, height, overflow_clip=False, corner_radius=0, scroll_x=..., scroll_y=..., tracks=...)` / `viewport(...)`\n"
        "- `adjustment(id, width, height, blur=..., grayscale=..., invert=..., tint=..., chromatic_aberration=..., clip=..., tracks=...)`\n"
        "- `particles(id, width, height, shape_kind='bokeh'|'sparkle'|'petal'|'circle'|'ring', count=80, size=(6.0,18.0), velocity=(0,-40), colors=(...), attractor_svg=..., attract_progress=..., blend='add', tracks=...)`\n"
        "- `sprite(id, texture, width, height, ...)` / `video(id, path, width, height, ...)`\n"
        "- `scene3d(id, scene=ae.scene(...), width, height, live_textures=[live_texture('key', comp=...)], tracks=...)`\n"
        "- Clips & Mattes: `clip_inset`, `clip_anim_inset`, `clip_circle`, `clip_path`, `clip_gradient`, `matte(source_el, mode='alpha'|'alpha_invert'|'luma'|'luma_invert')`, `path_follow(d, progress)`\n\n"
        "## UI & Cursor (`ae.ui.*`), VFX (`ae.fx.*`), Audio (`ae.audio.*`)\n"
        "- `ae.ui.model([ae.ui.flex_row(...) / flex_col(...) / grid(...) / card(...) / button(id, bbox, text=...) / component(..., ui_chart=chart('gauge'|'bar'|'spline'|'equalizer', values=[...], max_value=100.0, progress=track(...), color='#5b6cff', track_color='#222', accent_color='#38bdf8'), ui_code=code(lines=[...], reveal_chars=..., glow_line=...))])` + `ae.ui.ui_layer(id, width, height, tracks=...)`\n"
        "- `ae.ui.cursor(id, tracks=..., style='arrow'|'pointer'|'hand', click_frames=[...], tag='You', tag_bg='#7c3aed', velocity_tilt=0.35)`\n"
        "- `ae.fx`: `bloom`, `sheen`, `chromatic`, `refract`, `barrel`, `halftone`, `mosaic`, `echo`, `filter`, `shadow`, `grain`, `vignette`, `post`\n"
        "- `ae.audio`: `track(id, path, start, volume, fade_in, fade_out)`, `sfx(id, path, at, volume)`, `vo(id, path, start, volume)`\n"
    )


def _hex_to_lab(hx: str | None) -> np.ndarray | None:
    if not isinstance(hx, str):
        return None
    s = hx.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) < 6:
        return None
    try:
        r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except ValueError:
        return None
    bgr = np.uint8([[[b, g, r]]])
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)[0, 0].astype(np.float32)


def _lab_dist(hx_a: str | None, hx_b: str | None) -> float:
    la, lb = _hex_to_lab(hx_a), _hex_to_lab(hx_b)
    if la is None or lb is None:
        return 0.0
    return float(np.linalg.norm(la - lb))


def _track_is_animated(tr: Any) -> bool:
    if not isinstance(tr, dict):
        return False
    if tr.get("modifiers"):
        return True
    keys = tr.get("keys") or []
    if len(keys) < 2:
        return False
    vals = [float(k.get("v", 0.0)) for k in keys if isinstance(k, dict)]
    return bool(vals and (max(vals) - min(vals)) > 1e-3)


def _ir_dynamism_and_depth(ir: dict[str, Any]) -> dict[str, Any]:
    """Inspect compiled `CompScene` IR for real camera/transform motion, 2.5D/3D depth, and asset richness."""
    shots = ir.get("shots") or []
    if not shots:
        shots = [{"elements": ir.get("elements") or [], "camera": ir.get("camera"), "background": ir.get("background"), "transition_in": None}]

    layer_kinds: set[str] = set()
    used_assets: set[str] = set()

    def _walk_elements(els: list[dict[str, Any]]) -> dict[str, int]:
        stats = {
            "total_els": 0,
            "animated_els": 0,
            "tilt_2_5d": 0,
            "scene_3d": 0,
            "live_tex": 0,
            "elevated_fx": 0,
            "sprites": 0,
            "svgs": 0,
            "shaders": 0,
            "particles": 0,
            "ui": 0,
            "vfx": 0,
        }
        for el in els:
            if not isinstance(el, dict):
                continue
            stats["total_els"] += 1
            trs = el.get("tracks") or {}
            anim = any(_track_is_animated(trs.get(k)) for k in ("x", "y", "sx", "sy", "rot", "skx", "rx", "ry", "opacity", "reveal"))
            canon = el.get("canonical") or {}
            kind = str(el.get("kind") or "")
            if kind:
                layer_kinds.add(kind)
            if canon.get("texture") or canon.get("sprite") or kind == "sprite":
                stats["sprites"] += 1
                layer_kinds.add("sprite")
                sp = canon.get("texture") or canon.get("sprite")
                if isinstance(sp, str) and sp:
                    used_assets.add(sp.replace("\\", "/"))
            if canon.get("video") or kind == "video":
                stats["sprites"] += 1
                layer_kinds.add("video")
                vp = canon.get("video")
                if isinstance(vp, str) and vp:
                    used_assets.add(vp.replace("\\", "/"))
            if el.get("svg"):
                stats["svgs"] += 1
                layer_kinds.add("svg")
            if el.get("shader"):
                stats["shaders"] += 1
                layer_kinds.add("shader")
            if el.get("particles"):
                stats["particles"] += 1
                layer_kinds.add("particles")
            if kind == "ui":
                stats["ui"] += 1
            if el.get("cursor"):
                layer_kinds.add("cursor")
            if canon.get("rich_text"):
                layer_kinds.add("rich_text")
            if el.get("vfx") or el.get("backdrop_blur") or ((el.get("shape") or {}).get("beam") if isinstance(el.get("shape"), dict) else None):
                stats["vfx"] += 1
            if canon.get("kinetic") or canon.get("text_mode") or el.get("shader") or el.get("particles") or el.get("cursor") or el.get("path_follow"):
                anim = True
            if el.get("svg") and any((p.get("morph_keys") or (p.get("dash") or {}).get("offset")) for p in (el["svg"].get("paths") or [])):
                anim = True
            if el.get("shape") and any(_track_is_animated((el["shape"] or {}).get(k)) for k in ("width", "height", "corner_radius")):
                anim = True
            if anim:
                stats["animated_els"] += 1
            if _track_is_animated(trs.get("rx")) or _track_is_animated(trs.get("ry")):
                stats["tilt_2_5d"] += 1
            else:
                for ax in ("rx", "ry"):
                    ks = (trs.get(ax) or {}).get("keys") or []
                    if any(abs(float(k.get("v", 0.0))) >= 2.0 for k in ks if isinstance(k, dict)):
                        stats["tilt_2_5d"] += 1
                        break
            if el.get("scene_3d") is not None or canon.get("model"):
                stats["scene_3d"] += 1
                layer_kinds.add("scene3d")
            if el.get("live_textures"):
                stats["live_tex"] += len(el["live_textures"])
            if el.get("shadow") or el.get("backdrop_blur") or el.get("vfx"):
                stats["elevated_fx"] += 1
            if el.get("children"):
                sub = _walk_elements(el["children"])
                for k in stats:
                    stats[k] += sub[k]
        return stats

    cam_moves = 0
    cam_3d_moves = 0
    totals = {
        "total_els": 0, "animated_els": 0, "tilt_2_5d": 0, "scene_3d": 0,
        "live_tex": 0, "elevated_fx": 0, "sprites": 0, "svgs": 0,
        "shaders": 0, "particles": 0, "ui": 0, "vfx": 0,
    }
    transitions: set[str] = set()
    for sh in shots:
        bg = sh.get("background")
        if isinstance(bg, dict):
            for bk in ("image", "video", "path"):
                if isinstance(bg.get(bk), str) and bg.get(bk):
                    used_assets.add(str(bg[bk]).replace("\\", "/"))
                    totals["sprites"] += 1
                    layer_kinds.add("sprite")
        st = _walk_elements(sh.get("elements") or [])
        for k in totals:
            totals[k] += st[k]
        cam = sh.get("camera") or {}
        if any(_track_is_animated(cam.get(k)) for k in ("x", "y", "zoom", "roll", "rx", "ry")) or cam.get("shake"):
            cam_moves += 1
        # Only count true 2.5D/3D perspective camera moves (rx/ry/roll or strong >=18% zoom punch)
        zoom_span = 0.0
        ztr = cam.get("zoom")
        if isinstance(ztr, dict):
            zvals = [float(k.get("v", 1.0)) for k in (ztr.get("keys") or []) if isinstance(k, dict)]
            if len(zvals) >= 2:
                zoom_span = max(zvals) - min(zvals)
        if any(_track_is_animated(cam.get(k)) for k in ("rx", "ry", "roll")) or zoom_span >= 0.18:
            cam_3d_moves += 1
        tr = sh.get("transition_in")
        if isinstance(tr, dict) and tr.get("kind"):
            transitions.add(str(tr["kind"]))

    n = max(1, len(shots))
    avg_layers = totals["total_els"] / n
    ir_depth = min(
        1.0,
        (0.45 if totals["scene_3d"] > 0 else 0.0)
        + (0.15 if totals["live_tex"] > 0 else 0.0)
        + 0.35 * min(1.0, (totals["tilt_2_5d"] + cam_3d_moves) / max(1.0, 0.5 * n))
        + 0.20 * min(1.0, totals["elevated_fx"] / max(1.0, float(n))),
    )
    rich_families = layer_kinds & {"sprite", "video", "svg", "shader", "particles", "ui", "scene3d", "cursor"}
    ir_asset_richness = min(
        1.0,
        0.40 * min(1.0, len(rich_families) / 4.0)
        + 0.25 * min(1.0, (totals["sprites"] + totals["svgs"] + totals["scene_3d"]) / max(1.0, 0.6 * n))
        + 0.20 * min(1.0, avg_layers / 4.5)
        + 0.15 * min(1.0, (totals["vfx"] + totals["particles"] + totals["shaders"]) / max(1.0, float(n))),
    )
    return {
        "n_shots": len(shots),
        "cam_move_shots": cam_moves,
        "cam_3d_shots": cam_3d_moves,
        "animated_elements": totals["animated_els"],
        "tilt_2_5d_elements": totals["tilt_2_5d"],
        "scene_3d_elements": totals["scene_3d"],
        "live_textures": totals["live_tex"],
        "elevated_fx_elements": totals["elevated_fx"],
        "sprite_elements": totals["sprites"],
        "svg_elements": totals["svgs"],
        "shader_elements": totals["shaders"],
        "particle_elements": totals["particles"],
        "ui_elements": totals["ui"],
        "vfx_elements": totals["vfx"],
        "avg_layers_per_shot": round(avg_layers, 2),
        "distinct_layer_kinds": sorted(layer_kinds),
        "used_visual_assets": sorted(used_assets),
        "distinct_transitions": sorted(transitions),
        "ir_depth_score": round(ir_depth, 3),
        "ir_asset_richness": round(ir_asset_richness, 3),
    }


def _frame_metrics(bgr: np.ndarray) -> dict[str, Any]:
    from .blueprint import _border_stats, _foreground_palette

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    bg_rgb, bg_lum, bg_sat, bg_light, border_std, border_mad = _border_stats(bgr)
    lum_mean = float(gray.mean())
    if bg_sat >= 0.35 and 0.15 <= bg_light <= 0.85 and (border_mad < 0.08 or border_std < 0.22):
        pol = "accent"
    else:
        eff_lum = bg_lum if border_std < 0.14 else (0.55 * bg_lum + 0.45 * lum_mean)
        pol = "dark" if eff_lum < 0.45 else "light"
    fg_hex, acc_hex = _foreground_palette(bgr, bg_rgb, pol)
    rgb = bgr[:, :, ::-1].astype(np.float32)
    fg_mask = np.linalg.norm(rgb - bg_rgb.astype(np.float32), axis=2) > 25
    fill_ratio = float(fg_mask.mean())
    ys, xs = np.where(fg_mask)
    h, w = bgr.shape[:2]
    centroid = [round(float(xs.mean()) / max(1, w), 3), round(float(ys.mean()) / max(1, h), 3)] if len(xs) >= 10 else [0.5, 0.5]
    bg_hex = "#%02x%02x%02x" % tuple(int(round(v)) for v in bg_rgb[:3])
    return {
        "polarity": pol,
        "bg": bg_hex,
        "bg_rgb": [float(bg_rgb[0]), float(bg_rgb[1]), float(bg_rgb[2])],
        "fg": fg_hex,
        "accent": acc_hex,
        "fill_ratio": round(fill_ratio, 3),
        "centroid": centroid,
        "std": round(float(gray.std()), 4),
        "dead_air": bool(float(gray.std()) < 0.01),
    }


def _build_compare_sheet(
    ref_sheet_path: Path | None,
    rendered_tiles: list[tuple[int, int, np.ndarray]],
    out_path: Path,
    tile_w: int = 400,
) -> Path | None:
    if not rendered_tiles:
        return None
    h0, w0 = rendered_tiles[0][2].shape[:2]
    tile_h = max(32, int(round(tile_w * h0 / max(1, w0))))
    cols = min(4, len(rendered_tiles))
    rows = (len(rendered_tiles) + cols - 1) // cols
    pad = 6
    out_img = np.full((rows * (tile_h + pad) + pad, cols * (tile_w + pad) + pad, 3), 16, dtype=np.uint8)
    for i, (s_idx, f_idx, bgr) in enumerate(rendered_tiles):
        tile = cv2.resize(bgr, (tile_w, tile_h), interpolation=cv2.INTER_AREA)
        cv2.rectangle(tile, (4, 4), (min(tile_w - 4, 175), 26), (12, 12, 18), -1)
        cv2.putText(tile, f"OUT S{s_idx:02d} f{f_idx}", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (130, 230, 255), 1, cv2.LINE_AA)
        r, c = i // cols, i % cols
        y0, x0 = pad + r * (tile_h + pad), pad + c * (tile_w + pad)
        out_img[y0:y0 + tile_h, x0:x0 + tile_w] = tile

    if ref_sheet_path is not None and ref_sheet_path.is_file():
        ref_img = cv2.imread(str(ref_sheet_path))
        if ref_img is not None:
            tw = out_img.shape[1]
            rh = max(32, int(round(ref_img.shape[0] * tw / max(1, ref_img.shape[1]))))
            ref_resized = cv2.resize(ref_img, (tw, rh), interpolation=cv2.INTER_AREA)
            sep = np.full((8, tw, 3), 50, dtype=np.uint8)
            out_img = np.vstack([ref_resized, sep, out_img])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), out_img, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return out_path


def critique_render(
    program_path: Path,
    dossier: dict[str, Any] | None,
    out_dir: Path,
    *,
    aes_bin: Path | str | None = None,
    font_dirs: list[Path] | None = None,
    workspace: Path | None = None,
    use_vlm: bool = False,
    expect_audio: bool = False,
    sequence: dict | None = None,
) -> dict[str, Any]:
    """Compile, inspect, render shot midpoints, and compute general objective + optional VLM critique."""
    program_path = Path(program_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ir, diags = compile_aes(program_path, aes_bin=aes_bin)
    if ir is None:
        return {
            "schema": SCHEMA,
            "ok": False,
            "stage": "compile",
            "diagnostics": diags,
            "score": 0.0,
            "findings": [f"DSL compile error L{d.get('line')}: {d.get('code')} {d.get('message')}" for d in diags],
        }

    size = ir.get("size") or [1920, 1080]
    W, H = int(size[0]), int(size[1])
    windows = shot_windows(ir)
    ref_bp = (dossier or {}).get("blueprint") or {}
    ref_shots = ref_bp.get("shots") or []
    if sequence is None:
        sequence = plan_sequence(ref_bp, float(ir.get("fps") or 30))
    alignment = check_sequence(ir, sequence)
    mid_frames = sorted({(a + b) // 2 for _, a, b in windows})

    findings: list[str] = list(alignment.get("mismatches", []))
    layout_issues: list[dict[str, Any]] = []
    try:
        insp = inspect_aes_program(program_path, frames=mid_frames, aes_bin=aes_bin)
        margin_x, margin_y = -0.02 * W, -0.02 * H
        for entry in insp.get("at") or []:
            fr = int(entry.get("frame", 0))
            if fr not in mid_frames:
                continue
            for eid, info in (entry.get("elements") or {}).items():
                bbox = info.get("bbox")
                op = float(info.get("opacity", 1.0))
                if bbox and op >= 0.2:
                    x0, y0, x1, y1 = (float(v) for v in bbox)
                    bw, bh = x1 - x0, y1 - y0
                    # Only flag clipping on content-sized elements (not full-bleed backgrounds/shaders)
                    if bw < W * 0.92 and bh < H * 0.92:
                        if x0 < margin_x or y0 < margin_y or x1 > W - margin_x or y1 > H - margin_y:
                            layout_issues.append({"code": "clipped", "element": eid, "frame": fr, "bbox": bbox})
                            findings.append(f"Element `{eid}` clipped outside viewport at frame {fr}: {bbox}")
                sz = info.get("size_px")
                if sz is not None and op >= 0.2 and float(sz) * (1080.0 / max(1, min(W, H))) < 18.0:
                    layout_issues.append({"code": "small_text", "element": eid, "frame": fr, "size_px": sz})
                    findings.append(f"Text `{eid}` too small ({sz:.1f}px) at frame {fr}")
    except Exception as exc:  # noqa: BLE001
        findings.append(f"inspect_warning: {describe(exc)}")

    # Render 3 frames per shot (IN 18%, MID 50%, OUT 82%) at samples=1 to measure true intra-shot
    # motion dynamics, 2.5D/3D depth & parallax cues, and visual variety (never blind to static slides!)
    from .blueprint import _depth_cues

    fps_ir = float(ir.get("fps") or 30.0)
    tiles: list[tuple[int, int, np.ndarray]] = []
    shot_metrics: list[dict[str, Any]] = []
    dead_air_count = 0
    static_shots = 0
    motion_deltas: list[float] = []
    depth_scores_px: list[float] = []

    sample_windows = windows
    if not ref_shots and len(windows) > 10:
        pick = sorted({int(round(i * (len(windows) - 1) / 9.0)) for i in range(10)})
        sample_windows = [windows[idx] for idx in pick]

    for s_idx, a, b in sample_windows:
        if b < a or b >= ir["frames"]:
            findings.append(f"Invalid timeline window S{s_idx} [{a},{b}]")
            continue
        span = max(0, b - a)
        in_f = a + int(round(0.18 * span))
        mf = (a + b) // 2
        out_f = a + int(round(0.82 * span))
        tri_frames = [in_f, mf, out_f] if span >= 4 else [mf]
        shot_bgrs: list[np.ndarray] = []
        shot_grays: list[np.ndarray] = []
        mid_bgr: np.ndarray | None = None
        for tag, fr_num in zip(("in", "mid", "out") if len(tri_frames) == 3 else ("mid",), tri_frames):
            png = out_dir / f"critique_s{s_idx:02d}_{tag}_f{fr_num}.png"
            try:
                render_aes_program(
                    program_path,
                    png,
                    frames=[fr_num],
                    font_dirs=font_dirs,
                    samples=1,
                    spp=8,
                    aes_bin=aes_bin,
                )
                bgr = cv2.imread(str(png))
                if bgr is not None:
                    shot_bgrs.append(bgr)
                    shot_grays.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0)
                    if tag == "mid":
                        mid_bgr = bgr
            except Exception as exc:  # noqa: BLE001
                findings.append(f"render_failed shot {s_idx} f{fr_num}: {describe(exc)}")

        if mid_bgr is None and shot_bgrs:
            mid_bgr = shot_bgrs[len(shot_bgrs) // 2]
        if mid_bgr is not None:
            tiles.append((s_idx, mf, mid_bgr))
            fm = _frame_metrics(mid_bgr)
            fm["shot_index"] = s_idx
            fm["frame"] = mf
            if len(shot_grays) >= 2:
                pair_deltas = [float(np.abs(shot_grays[i] - shot_grays[i - 1]).mean()) for i in range(1, len(shot_grays))]
                mdelta = float(np.mean(pair_deltas))
            else:
                mdelta = 0.0
            fm["motion_delta"] = round(mdelta, 4)
            motion_deltas.append(mdelta)
            ref_motion = (ref_shots[s_idx].get("motion") or {}) if s_idx < len(ref_shots) else {}
            intended_hold = ref_motion.get("active_frac", 1) < 0.25
            if len(tri_frames) == 3 and mdelta < 0.014 and not intended_hold:
                static_shots += 1
                findings.append(
                    f"Shot {s_idx} is visually flat/static across IN->MID->OUT (delta={mdelta:.4f}): "
                    "add real camera movement (zoom/pan/roll), layer travel/scale choreography, or animated shaders/particles."
                )
            d_px = _depth_cues(mid_bgr, shot_grays, np.array(fm["bg_rgb"], dtype=np.float32))
            fm["depth"] = d_px
            depth_scores_px.append(float(d_px["depth_score"]))
            fm.pop("bg_rgb", None)
            if fm["dead_air"]:
                dead_air_count += 1
                findings.append(f"Shot {s_idx} (frame {mf}) has dead air (near-uniform frame).")
            shot_metrics.append(fm)

    # Compare against assimilated ReferenceDossier (domain-agnostic perceptual, tempo, motion & 2.5D/3D metrics)
    ref_rhythm = ref_bp.get("rhythm") or {}
    ref_depth = ref_bp.get("depth_profile") or {}
    ir_dyn = _ir_dynamism_and_depth(ir)

    pol_matches = 0.0
    bg_des: list[float] = []
    acc_des: list[float] = []
    fill_diffs: list[float] = []
    if ref_shots and shot_metrics:
        for om in shot_metrics:
            r_idx = om["shot_index"]
            if r_idx >= len(ref_shots):
                continue
            rs = ref_shots[r_idx]
            rpal = rs.get("palette") or {}
            if om["polarity"] == rs.get("polarity"):
                pol_matches += 1.0
            else:
                findings.append(
                    f"Shot {om['shot_index']} polarity mismatch: rendered={om['polarity']} ({om['bg']}) "
                    f"vs ref={rs.get('polarity')} ({rpal.get('bg')})."
                )
            bg_de = _lab_dist(om["bg"], rpal.get("bg"))
            bg_des.append(bg_de)
            if rpal.get("accent") and om.get("accent"):
                acc_des.append(_lab_dist(om["accent"], rpal.get("accent")))
            r_fill = float((rs.get("composition") or {}).get("fill_ratio", 0.15))
            fill_diffs.append(abs(om["fill_ratio"] - r_fill))

    pol_score = pol_matches / max(1, len(shot_metrics)) if ref_shots else 1.0
    bg_score = max(0.0, 1.0 - (float(np.mean(bg_des)) / 60.0)) if bg_des else 1.0
    acc_score = max(0.0, 1.0 - (float(np.mean(acc_des)) / 70.0)) if acc_des else 1.0
    fill_score = max(0.0, 1.0 - float(np.mean(fill_diffs)) * 2.0) if fill_diffs else 1.0
    dead_air_score = max(0.0, 1.0 - dead_air_count / max(1, len(sample_windows)))
    layout_score = max(0.0, 1.0 - 0.25 * len(layout_issues))

    # 1. Intra-shot Motion Dynamics score (penalizes static/flat PowerPoint-like slides!)
    mean_mdelta = float(np.mean(motion_deltas)) if motion_deltas else 0.0
    non_static_ratio = max(0.0, 1.0 - static_shots / max(1, len(sample_windows)))
    cam_ratio = min(1.0, ir_dyn["cam_move_shots"] / max(1.0, 0.5 * len(windows)))
    motion_mag_score = min(1.0, mean_mdelta / 0.045)
    motion_dynamics = float(np.clip(0.50 * non_static_ratio + 0.35 * motion_mag_score + 0.15 * cam_ratio, 0.0, 1.0))

    # 2. Tempo & Rhythm Contrast score (catches uniform monotone shot durations & under-cut reels!)
    o_durs_s = [max(0.05, float(b - a + 1) / max(1.0, fps_ir)) for _, a, b in windows]
    o_total_s = max(0.1, float(ir.get("frames") or 1) / max(1.0, fps_ir))
    o_cuts_10s = max(0, len(windows) - 1) / max(0.5, o_total_s) * 10.0
    o_dur_cv = float(np.std(o_durs_s) / max(0.05, float(np.mean(o_durs_s)))) if len(o_durs_s) >= 2 else 0.0
    o_dur_ratio = (max(o_durs_s) / max(0.05, min(o_durs_s))) if len(o_durs_s) >= 2 else 1.0

    cadence_score = 1.0
    if ref_shots and windows:
        r_durs = [max(0.05, float(s.get("dur_s") or 1.0)) for s in ref_shots]
        grid = np.linspace(0.0, 1.0, 51)
        rc = np.interp(grid, np.linspace(0.0, 1.0, len(r_durs) + 1), np.r_[0.0, np.cumsum(r_durs)] / sum(r_durs))
        oc = np.interp(grid, np.linspace(0.0, 1.0, len(o_durs_s) + 1), np.r_[0.0, np.cumsum(o_durs_s)] / sum(o_durs_s))
        curve_sim = max(0.0, 1.0 - float(np.abs(rc - oc).mean()) * 4.0)
        r_cuts_10s = float(ref_rhythm.get("cuts_per_10s") or (max(0, len(ref_shots) - 1) / max(0.5, sum(r_durs)) * 10.0))
        r_dur_cv = float(ref_rhythm.get("dur_cv") or (float(np.std(r_durs) / max(0.05, float(np.mean(r_durs)))) if len(r_durs) >= 2 else 0.0))
        cut_rate_sim = max(0.0, 1.0 - abs(o_cuts_10s - r_cuts_10s) / max(3.5, r_cuts_10s))
        cv_sim = max(0.0, 1.0 - abs(o_dur_cv - r_dur_cv) / max(0.30, r_dur_cv + 0.15))
        cadence_score = float(np.clip(0.30 * curve_sim + 0.40 * cut_rate_sim + 0.30 * cv_sim, 0.0, 1.0))
        if r_cuts_10s >= 4.0 and o_cuts_10s < 0.55 * r_cuts_10s:
            findings.append(
                f"Tempo too slow/under-cut: output has {o_cuts_10s:.1f} cuts/10s ({len(windows)} shots) "
                f"vs reference {r_cuts_10s:.1f} cuts/10s ({len(ref_shots)} shots). Add energetic beat cuts."
            )
        if r_dur_cv >= 0.22 and o_dur_cv < 0.14 and len(windows) >= 3:
            findings.append(
                f"Monotone tempo detected (dur_cv={o_dur_cv:.2f}, ratio={o_dur_ratio:.2f} vs ref dur_cv={r_dur_cv:.2f}): "
                "vary shot durations between fast punch cuts (0.5-0.9s) and dramatic hero holds (1.8-2.6s)."
            )
    elif len(windows) >= 4:
        # Standalone multi-shot critique: explicitly flag uniform monotone tempo!
        if o_dur_cv < 0.22:
            cadence_score = float(np.clip(o_dur_cv / 0.26, 0.25, 0.78))
            findings.append(
                f"Monotone tempo detected (dur_cv={o_dur_cv:.2f}, max/min={o_dur_ratio:.2f} across {len(windows)} shots): "
                "mix rapid beat hits (0.45-0.85s) with dramatic hero holds (1.8-2.6s) to create rhythmic contrast."
            )

    # 3. Staging & Transition Variety score (catches consecutive shots repeating the exact same framing)
    staging_variety = 1.0
    if len(shot_metrics) >= 2:
        consec_shifts: list[float] = []
        for i in range(1, len(shot_metrics)):
            prev_m, cur_m = shot_metrics[i - 1], shot_metrics[i]
            c_dist = float(np.hypot(cur_m["centroid"][0] - prev_m["centroid"][0], cur_m["centroid"][1] - prev_m["centroid"][1]))
            f_diff = abs(cur_m["fill_ratio"] - prev_m["fill_ratio"])
            pol_chg = 0.25 if cur_m["polarity"] != prev_m["polarity"] else 0.0
            consec_shifts.append(min(1.0, c_dist * 3.0 + f_diff * 2.5 + pol_chg))
        tr_div = min(1.0, len(ir_dyn["distinct_transitions"]) / max(1.0, min(3.0, len(windows) - 1))) if len(windows) >= 2 else 1.0
        staging_variety = float(np.clip(0.65 * float(np.mean(consec_shifts)) + 0.35 * tr_div, 0.0, 1.0))
        if not ref_shots and staging_variety < 0.40 and len(windows) >= 3:
            findings.append(
                f"Repetitive visual staging (staging_variety={staging_variety:.2f}): "
                "vary framing (split/macro/grid/asymmetric), polarity contrast, and transition mechanics between shots."
            )

    # 4. 2.5D / 3D Depth Craft score: requires genuine 2.5D/3D structure (perspective tilts rx/ry,
    #    camera 2.5D/3D travel, elevated shadows/sheen, or embedded 3D scene_3d) plus optical parallax
    px_parallax_mean = float(np.mean([float((m.get("depth") or {}).get("parallax_cue") or 0.0) for m in shot_metrics])) if shot_metrics else 0.0
    px_oblique_mean = float(np.mean([float((m.get("depth") or {}).get("oblique_share") or 0.0) for m in shot_metrics])) if shot_metrics else 0.0
    px_depth_mean = float(np.mean(depth_scores_px)) if depth_scores_px else 0.0
    combined_depth = float(
        np.clip(
            0.70 * ir_dyn["ir_depth_score"]
            + 0.18 * min(1.0, px_parallax_mean / 0.45)
            + 0.12 * min(1.0, px_oblique_mean / 0.55),
            0.0,
            1.0,
        )
    )
    ref_depth_tier = str(ref_depth.get("tier") or "")
    if ref_depth_tier == "dimensional_3d":
        depth_craft = float(np.clip(combined_depth / 0.65, 0.0, 1.0))
        if combined_depth < 0.45:
            findings.append(
                f"Reference has 3D dimensionality ({ref_depth_tier}) but output reads flat (depth_craft={depth_craft:.2f}): "
                "embed 3D `ae.layer.scene3d(...)` with live textures, animated 2.5D tilts (`rx`/`ry`), perspective camera moves, and drop shadows/sheen."
            )
    elif ref_depth_tier == "layered_2_5d":
        depth_craft = float(np.clip(combined_depth / 0.50, 0.0, 1.0))
        if combined_depth < 0.32:
            findings.append(
                f"Reference has 2.5D depth ({ref_depth_tier}) but output is flat 2D (depth_craft={depth_craft:.2f}): "
                "add animated 2.5D perspective tilts (`rx`/`ry`), multi-plane camera zoom/roll/parallax, and elevated shadows/sheen."
            )
    elif not ref_shots and len(windows) >= 3:
        depth_craft = float(np.clip(combined_depth / 0.50, 0.0, 1.0))
        if combined_depth < 0.35:
            findings.append(
                f"Composition looks flat 2D (depth_craft={depth_craft:.2f}, tilt_2_5d={ir_dyn['tilt_2_5d_elements']}, scene_3d={ir_dyn['scene_3d_elements']}): "
                "add animated 2.5D perspective tilts (`rx`/`ry`), 2.5D/3D camera moves, shadows/sheen, or an embedded 3D `ae.layer.scene3d` hero."
            )
    else:
        depth_craft = 1.0

    # 5. Asset Diversity & Visual Craft Richness (catches sparse "1 box + 1 text" slides & unused staged assets!)
    asset_richness = float(ir_dyn.get("ir_asset_richness") or 0.0)
    staged_visuals: list[str] = []
    assets_dir = program_path.parent / "assets"
    if assets_dir.is_dir():
        for ap in sorted(assets_dir.iterdir()):
            if ap.is_file() and ap.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".webm", ".mov"}:
                staged_visuals.append(f"assets/{ap.name}")
    used_set = set(ir_dyn.get("used_visual_assets") or [])
    if staged_visuals:
        used_staged = [s for s in staged_visuals if s in used_set or Path(s).name in {Path(u).name for u in used_set}]
        staged_util = len(used_staged) / len(staged_visuals)
        asset_richness = float(np.clip(0.65 * asset_richness + 0.35 * staged_util, 0.0, 1.0))
        unused = [s for s in staged_visuals if s not in used_staged]
        if unused and len(windows) >= 2:
            findings.append(
                f"Unused staged visual assets ({', '.join(unused[:4])}): incorporate them via `ae.layer.sprite(...)`, "
                "`bg_image(...)`, or `live_textures` so the composition leverages real visual craft instead of plain boxes."
            )
    elif len(windows) >= 3 and asset_richness < 0.45:
        findings.append(
            f"Sparse visual craft / low asset diversity (asset_richness={asset_richness:.2f}, "
            f"avg_layers={ir_dyn['avg_layers_per_shot']}, kinds={ir_dyn['distinct_layer_kinds']}): "
            "layer staged raster sprites (`ae.layer.sprite`), custom vector icons/marks (`ae.layer.svg`), "
            "atmospheric shaders/particles, detailed UI chrome, and optical VFX (`bloom`/`sheen`/`chromatic`/`backdrop_blur`)."
        )

    transition_fidelity = alignment.get("transitions", 1.0)
    if alignment:
        cadence_score = min(cadence_score, alignment["timing"])
    missing_renders = len(sample_windows) - len(shot_metrics)
    if missing_renders:
        findings.append(f"Missing renders for {missing_renders} shots.")

    has_audio = bool(ir.get("audio") or [])
    audio_score = 1.0 if (not expect_audio or has_audio) else 0.0
    if expect_audio and not has_audio:
        findings.append("Audio track missing: bind the resolved BGM track with `ae.audio.track('bgm', ...)` in `ae.comp(..., audio=[...])`.")

    if expect_audio:
        total_score = round(
            0.14 * layout_score
            + 0.08 * dead_air_score
            + 0.10 * pol_score
            + 0.07 * bg_score
            + 0.05 * acc_score
            + 0.05 * fill_score
            + 0.13 * motion_dynamics
            + 0.09 * cadence_score
            + 0.05 * staging_variety
            + 0.07 * depth_craft
            + 0.06 * asset_richness
            + 0.06 * transition_fidelity
            + 0.05 * audio_score,
            4,
        )
    else:
        total_score = round(
            0.15 * layout_score
            + 0.09 * dead_air_score
            + 0.11 * pol_score
            + 0.07 * bg_score
            + 0.05 * acc_score
            + 0.05 * fill_score
            + 0.14 * motion_dynamics
            + 0.10 * cadence_score
            + 0.05 * staging_variety
            + 0.07 * depth_craft
            + 0.06 * asset_richness
            + 0.06 * transition_fidelity,
            4,
        )

    ref_sheet = Path(dossier["study_sheet"]) if dossier and dossier.get("study_sheet") else None
    compare_sheet = _build_compare_sheet(ref_sheet, tiles, out_dir / "compare_sheet.jpg")

    vlm_notes: dict[str, Any] | None = None
    if use_vlm and compare_sheet is not None and compare_sheet.is_file():
        vlm_notes = _vlm_critique(compare_sheet, dossier, findings, workspace=workspace)
        if isinstance(vlm_notes, dict):
            for rep in vlm_notes.get("repairs") or []:
                if isinstance(rep, str) and rep.strip():
                    findings.append(f"VLM: {rep.strip()}")

    result = {
        "schema": SCHEMA,
        "ok": not missing_renders and not any(f.startswith("render_failed") for f in findings),
        "stage": "critique",
        "sequence": alignment,
        "score": total_score,
        "subscores": {
            "layout": round(layout_score, 3),
            "dead_air": round(dead_air_score, 3),
            "polarity": round(pol_score, 3),
            "bg_color": round(bg_score, 3),
            "accent_color": round(acc_score, 3),
            "fill_balance": round(fill_score, 3),
            "motion_dynamics": round(motion_dynamics, 3),
            "cadence": round(cadence_score, 3),
            "staging_variety": round(staging_variety, 3),
            "depth_craft": round(depth_craft, 3),
            "asset_richness": round(asset_richness, 3),
            "transition_fidelity": round(transition_fidelity, 3),
            **({"audio": round(audio_score, 3)} if expect_audio else {}),
        },
        "rhythm": {
            "n_shots": len(windows),
            "cuts_per_10s": round(o_cuts_10s, 2),
            "dur_cv": round(o_dur_cv, 3),
            "dur_ratio": round(o_dur_ratio, 3),
            "mean_motion_delta": round(mean_mdelta, 4),
            "static_shots": static_shots,
        },
        "depth_summary": {
            **ir_dyn,
            "px_depth_mean": round(px_depth_mean, 3),
            "combined_depth": round(combined_depth, 3),
        },
        "layout_issues": layout_issues,
        "shot_metrics": shot_metrics,
        "findings": findings,
        "compare_sheet": str(compare_sheet) if compare_sheet else None,
        "vlm_critique": vlm_notes,
        "diagnostics": diags,
    }
    (out_dir / "critique.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    return result


def _vlm_critique(
    compare_sheet: Path,
    dossier: dict[str, Any] | None,
    objective_findings: list[str],
    workspace: Path | None = None,
) -> dict[str, Any] | None:
    from .copy import _json
    from .llm import chat

    b64 = base64.b64encode(compare_sheet.read_bytes()).decode()
    msgs = [
        {
            "role": "system",
            "content": (
                "You are a motion-design critique judge. Top rows of the image show the REFERENCE study sheet; "
                "bottom rows show our RENDERED aes composition. Compare visual craft, typography hierarchy, "
                "color discipline, spatial balance, and optical polish (NOT literal brand copy). "
                'Return JSON only: {"verdict": "pass"|"repair", "strengths": [string], "repairs": [string]}'
            ),
        },
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Objective findings so far:\n" + "\n".join(objective_findings[:12])},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ],
        },
    ]
    text, _ = chat(msgs, workspace=workspace, vision=True, max_tokens=800)
    parsed = _json(text) if text else None
    return parsed if isinstance(parsed, dict) else None


def _extract_files_from_reply(reply: str) -> dict[str, str]:
    """Extract ```python path=foo.py ...``` blocks (or a single ```python``` block as `main.py`)."""
    files: dict[str, str] = {}
    pattern = re.compile(r"```python(?:\s+(?:path=|file=)?([A-Za-z0-9_./-]+\.py))?\s*\n(.*?)```", re.S)
    for m in pattern.finditer(reply or ""):
        fname = (m.group(1) or "main.py").strip().replace("\\", "/")
        if "/" in fname or ".." in fname:
            fname = Path(fname).name
        if fname.endswith(".py"):
            files[fname] = m.group(2).strip() + "\n"
    return files


def run_aes_agent(
    dossier: dict[str, Any],
    product: dict[str, Any],
    prompt: str,
    out_dir: Path,
    *,
    size: tuple[int, int] = (1280, 720),
    fps: int = 30,
    max_repairs: int = 2,
    duration: float | None = None,
    workspace: Path | None = None,
    aes_bin: Path | str | None = None,
    font_dirs: list[Path] | None = None,
    render_final: bool = True,
    samples: int = 8,
    music_path: Path | None = None,
    beat_info: dict[str, Any] | None = None,
    product_root: Path | None = None,
    llm_fn: Callable[[list[dict[str, Any]]], str] | None = None,
) -> dict[str, Any]:
    """Closed-loop `aes` composition synthesis & visual critique driver.

    `llm_fn` can be injected for deterministic testing or agentic execution; defaults to `launch.llm.chat`.
    """
    from .assimilate import StyleMemory

    out_dir = Path(out_dir)
    prog_dir = out_dir / "aes_program"
    prog_dir.mkdir(parents=True, exist_ok=True)

    def _ask(messages: list[dict[str, Any]]) -> str:
        if llm_fn is not None:
            return llm_fn(messages)
        from .llm import chat
        text, _ = chat(messages, workspace=workspace, vision=False, max_tokens=6000)
        return text

    bp = dossier.get("blueprint") or {}
    grammar = dossier.get("grammar") or {}
    sequence = plan_sequence(bp, fps, duration)
    if sequence:
        (prog_dir / "sequence.json").write_text(json.dumps(sequence, indent=2, ensure_ascii=False), encoding="utf-8")

    # Recall relevant prior StyleMemory priors/lessons from the workspace (general structural memory)
    recalled: list[dict[str, Any]] = []
    if workspace is not None:
        try:
            dom_tex = ((grammar.get("color_discipline") or {}).get("dominant_bg_texture"))
            recalled = StyleMemory(Path(workspace) / "style_memory").recall(
                theme_mode=bp.get("theme_mode"),
                dominant_bg_texture=dom_tex,
                exclude_hash=dossier.get("ref_hash"),
                limit=3,
            )
        except Exception:  # noqa: BLE001
            recalled = []

    # Collect resolved product assets (logo, screenshots, clips) for self-contained staging inside `assets/`
    staged_sources: list[tuple[str, Path]] = []
    assets_info: dict[str, Any] = {}
    if product_root is not None:
        pr = Path(product_root)
        if product.get("logo"):
            lp = (pr / str(product["logo"])).resolve()
            if lp.is_file():
                rel = f"assets/logo{lp.suffix.lower() or '.png'}"
                staged_sources.append((rel, lp))
                assets_info["logo"] = rel
        shots_rel = []
        for idx, s in enumerate((product.get("screenshots") or [])[:4]):
            if s.get("path"):
                sp = (pr / str(s["path"])).resolve()
                if sp.is_file():
                    rel = f"assets/shot_{idx}{sp.suffix.lower() or '.png'}"
                    staged_sources.append((rel, sp))
                    shots_rel.append({"path": rel, "w": s.get("w"), "h": s.get("h"), "kind": s.get("kind")})
        if shots_rel:
            assets_info["screenshots"] = shots_rel

    audio_info: dict[str, Any] | None = None
    if music_path is not None and Path(music_path).is_file():
        mp = Path(music_path).resolve()
        bgm_rel = f"assets/bgm{mp.suffix.lower() or '.wav'}"
        staged_sources.append((bgm_rel, mp))
        audio_info = {
            "bgm_path": bgm_rel,
            "bpm": (beat_info or {}).get("bpm"),
            "drop_s": (beat_info or {}).get("drop_s"),
        }

    def _stage_into(dest_dir: Path) -> None:
        for rel, src in staged_sources:
            dst = dest_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists() or not src.samefile(dst):
                shutil.copy2(src, dst)

    sys_msg = (
        "You are Keepframe's native `aes` motion-graphics engineer. Write clean, modular, type-safe "
        "`aesthetic++` (`ae.comp`) Python code that faithfully assimilates the reference's visual grammar, "
        "tempo contrast, intra-shot choreography, 2.5D/3D dimensionality, color discipline, and transitions.\n"
        "Craft mandates:\n"
        "- Preserve every state, order, hold, screen direction and overlap. Do not invent extra cuts or effects.\n"
        "- Separate whole-frame camera movement from local object travel. Preserve stationary shots.\n"
        "- When the reference's `depth_profile` is `layered_2_5d` or `dimensional_3d`, use animated 2.5D perspective tilts (`rx`/`ry`), multi-plane parallax, shadows/sheen, and/or embedded 3D `ae.layer.scene3d(id, scene=ae.scene(...), live_textures=[...])`.\n"
        "- Never deliver sparse 1-box + 1-text slides. Build rich multi-plane art direction: combine staged raster/video assets (`ae.layer.sprite` / `bg_image` / `live_textures`), custom vector icons/brand marks/orbital rings/connectors (`ae.layer.svg`), atmospheric depth (`shader` glows/grids/aurora + `particles`), refined UI chrome (window headers, badges, live charts/code, cursors), and optical polish (`backdrop_blur`, `border_beam`, `bloom`, `sheen`, `chromatic`).\n"
        "Output fenced blocks labeled ```python path=main.py``` (and optional sibling modules like `theme.py`).\n"
        "When Audio BGM is provided, bind it in `ae.comp(..., audio=[ae.audio.track('bgm', bgm_path, ...)])`.\n\n"
        + aes_language_card()
    )
    brief_parts = [
        f"Target canvas: {size[0]}x{size[1]} @ {fps}fps.",
        f"Product: {json.dumps({k: product.get(k) for k in ('name', 'headline', 'subheadline', 'cta', 'features')}, ensure_ascii=False)}",
        f"User prompt: {prompt}",
        f"Assimilated Reference Blueprint summary:\n"
        f"{json.dumps({'duration': bp.get('duration'), 'theme_mode': bp.get('theme_mode'), 'polarity_arc': bp.get('polarity_arc'), 'rhythm': bp.get('rhythm'), 'depth_profile': bp.get('depth_profile'), 'transition_mix': bp.get('transition_mix'), 'shots': [{k:s.get(k) for k in ('index','role','archetype','palette','composition','depth')} for s in bp.get('shots', [])]}, ensure_ascii=False)}",
        f"Assimilated Visual Grammar:\n{json.dumps(grammar, ensure_ascii=False)}",
    ]
    if sequence:
        brief_parts.append(
            "Import the provided timing module. Use timing.shot(i, name, elements, background) exactly once per row, "
            "in order. timing.FRAMES[i] includes the outgoing overlap. Keep layers visible through its last frame. "
            "Local camera tracks are applied automatically. For match_move both adjacent shots MUST have a "
            "visible top-level layer or group named lead. Use the product's own assets and copy. "
            "The ordered plan follows (start inclusive, end exclusive).\n"
            + json.dumps([{k:v for k,v in r.items() if k != "camera_keys"} for r in sequence["shots"]], ensure_ascii=False)
        )
    if audio_info:
        brief_parts.append(f"Resolved Audio (bind with ae.audio.track):\n{json.dumps(audio_info, ensure_ascii=False)}")
    if assets_info:
        brief_parts.append(f"Resolved Product Assets:\n{json.dumps(assets_info, ensure_ascii=False)}")
    if recalled:
        brief_parts.append(f"Recalled Workspace StyleMemory Priors:\n{json.dumps(recalled, ensure_ascii=False)}")
    user_brief = "\n\n".join(brief_parts)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": user_brief},
    ]

    best_score = -1.0
    best_rank = (-1, -1, -1.0)
    best_files: dict[str, str] = {}
    best_critique: dict[str, Any] | None = None
    history: list[dict[str, Any]] = []

    for attempt in range(max_repairs + 1):
        reply = _ask(messages)
        files = _extract_files_from_reply(reply)
        if not files or "main.py" not in files:
            history.append({"attempt": attempt, "ok": False, "error": "no_main_py_returned"})
            if attempt >= max_repairs:
                break
            messages.append({"role": "assistant", "content": reply})
            messages.append({"role": "user", "content": "Output valid ```python path=main.py``` binding `scene = ae.comp(...)`."})
            continue

        if sequence:
            files["timing.py"] = timing_module(sequence, size)
        take_dir = prog_dir / f"take_{attempt}"
        take_dir.mkdir(parents=True, exist_ok=True)
        _stage_into(take_dir)
        for fname, content in files.items():
            (take_dir / fname).write_text(content, encoding="utf-8")

        crit = critique_render(
            take_dir / "main.py",
            dossier,
            take_dir / "critique",
            aes_bin=aes_bin,
            font_dirs=font_dirs,
            workspace=workspace,
            use_vlm=(llm_fn is None),
            expect_audio=bool(audio_info),
            sequence=sequence,
        )
        history.append({"attempt": attempt, "ok": crit.get("ok"), "score": crit.get("score", 0.0), "findings": crit.get("findings", [])})
        aligned = (crit.get("sequence") or {}).get("timeline_match", not sequence)
        audio_ok = not audio_info or (crit.get("subscores") or {}).get("audio", 0) == 1.0
        rank = (int(aligned), int(audio_ok), float(crit.get("score", 0.0)))
        if crit.get("ok") and rank > best_rank:
            best_rank = rank
            best_score = float(crit["score"])
            best_files = dict(files)
            best_critique = crit

        if aligned and crit.get("ok") and (crit.get("vlm_critique") or {}).get("verdict") != "repair" and float(crit.get("score", 0.0)) >= 0.88 and not crit.get("layout_issues") and (
            not audio_info or (crit.get("subscores") or {}).get("audio", 1.0) >= 1.0
        ):
            break
        if attempt < max_repairs:
            messages.append({"role": "assistant", "content": reply})
            feedback = (
                f"Attempt {attempt} critique (score={crit.get('score', 0.0)}):\n"
                + "\n".join(f"- {f}" for f in (crit.get("findings") or [])[:15])
                + "\nRepair ONLY the issues above and return updated ```python path=...``` files."
            )
            messages.append({"role": "user", "content": feedback})

    if not best_files:
        return {"ok": False, "error": "aes_agent_no_valid_take", "history": history}

    final_dir = prog_dir / "best"
    final_dir.mkdir(parents=True, exist_ok=True)
    _stage_into(final_dir)
    for fname, content in best_files.items():
        (final_dir / fname).write_text(content, encoding="utf-8")

    # Persist generalized craft outcome back into StyleMemory
    if workspace is not None and dossier.get("ref_hash") and best_critique is not None:
        try:
            lessons = []
            if len(history) > 1:
                lessons.append(f"Closed-loop repair converged to score {best_score:.3f} across {len(history)} takes.")
            vlm_c = best_critique.get("vlm_critique")
            if isinstance(vlm_c, dict):
                lessons.extend(str(s) for s in (vlm_c.get("strengths") or [])[:2])
            StyleMemory(Path(workspace) / "style_memory").record_outcome(
                str(dossier["ref_hash"]),
                score=best_score,
                subscores=best_critique.get("subscores"),
                lessons=lessons,
            )
        except Exception:  # noqa: BLE001
            pass

    final_mp4: str | None = None
    if render_final:
        mp4_path = out_dir / "launch_aes.mp4"
        render_aes_program(
            final_dir / "main.py",
            mp4_path,
            font_dirs=font_dirs,
            samples=samples,
            aes_bin=aes_bin,
        )
        final_mp4 = str(mp4_path)

    return {
        "ok": True,
        "timeline_match": bool(best_rank[0]) if sequence else None,
        "program": str(final_dir / "main.py"),
        "mp4": final_mp4,
        "best_score": best_score,
        "critique": best_critique,
        "history": history,
        "recalled_memories": len(recalled),
        "music": audio_info["bgm_path"] if audio_info else None,
    }
