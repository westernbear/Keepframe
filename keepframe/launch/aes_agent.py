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
        "- `ae.transition(kind='cut'|'crossfade'|'whip_pan'|'zoom_through'|'wipe'|'flash'|'tile_matrix'|'halftone_wave'|'mosaic_ring'|'iris', duration=10, direction=0.0, color=None, tile_size=None)`\n"
        "- `ae.comp.camera(x=..., y=..., zoom=..., roll=..., rx=..., ry=..., shake=camera_shake(...))`\n"
        "- `ae.comp.track([key(frame, val, ease=(0.22,1,0.36,1), hold=False), ...], modifiers=[wiggle(...), loop_track(...), speed_ramp(...)])`\n"
        "- `ae.comp.tracks(x=..., y=..., sx=..., sy=..., rot=..., skx=..., opacity=..., reveal=..., rx=..., ry=..., tracking=...)`\n"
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
    fill_ratio = float((np.linalg.norm(rgb - bg_rgb.astype(np.float32), axis=2) > 25).mean())
    bg_hex = "#%02x%02x%02x" % tuple(int(round(v)) for v in bg_rgb[:3])
    return {
        "polarity": pol,
        "bg": bg_hex,
        "fg": fg_hex,
        "accent": acc_hex,
        "fill_ratio": round(fill_ratio, 3),
        "std": round(float(gray.std()), 4),
        "dead_air": bool(float(gray.std()) < 0.01),
    }


def _shot_frame_windows(ir: dict[str, Any]) -> list[tuple[int, int, int]]:
    """Return `(shot_index, start_frame, end_frame)` for each shot in a compiled `CompScene`."""
    shots = ir.get("shots") or []
    total = int(ir.get("frames") or 1)
    if not shots:
        return [(0, 0, max(0, total - 1))]
    out: list[tuple[int, int, int]] = []
    cursor = 0
    for idx, sh in enumerate(shots):
        dur = max(1, int(sh.get("frames") or 1))
        overlap = 0
        tr = sh.get("transition_in")
        if idx > 0 and isinstance(tr, dict) and tr.get("kind") != "cut":
            overlap = min(int(tr.get("duration") or 0), dur, cursor)
        start = max(0, cursor - overlap)
        end = min(total - 1, start + dur - 1)
        out.append((idx, start, max(start, end)))
        cursor = start + dur
    return out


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
    windows = _shot_frame_windows(ir)
    mid_frames = sorted({(a + b) // 2 for _, a, b in windows})

    findings: list[str] = []
    layout_issues: list[dict[str, Any]] = []
    try:
        insp = inspect_aes_program(program_path, frames=mid_frames, aes_bin=aes_bin)
        margin_x, margin_y = -0.02 * W, -0.02 * H
        for entry in insp.get("at") or []:
            fr = int(entry.get("frame", 0))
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

    # Render shot midpoint PNGs at samples=1 for fast visual verification
    tiles: list[tuple[int, int, np.ndarray]] = []
    shot_metrics: list[dict[str, Any]] = []
    dead_air_count = 0
    for s_idx, a, b in windows:
        mf = (a + b) // 2
        png = out_dir / f"critique_s{s_idx:02d}_f{mf}.png"
        try:
            render_aes_program(
                program_path,
                png,
                frames=[mf],
                font_dirs=font_dirs,
                samples=1,
                spp=8,
                aes_bin=aes_bin,
            )
            bgr = cv2.imread(str(png))
            if bgr is not None:
                tiles.append((s_idx, mf, bgr))
                fm = _frame_metrics(bgr)
                fm["shot_index"] = s_idx
                fm["frame"] = mf
                if fm["dead_air"]:
                    dead_air_count += 1
                    findings.append(f"Shot {s_idx} (frame {mf}) has dead air (near-uniform frame).")
                shot_metrics.append(fm)
        except Exception as exc:  # noqa: BLE001
            findings.append(f"render_failed shot {s_idx} f{mf}: {describe(exc)}")

    # Compare against assimilated ReferenceDossier (domain-agnostic perceptual metrics)
    ref_bp = (dossier or {}).get("blueprint") or {}
    ref_shots = ref_bp.get("shots") or []
    pol_matches = 0.0
    bg_des: list[float] = []
    acc_des: list[float] = []
    fill_diffs: list[float] = []
    if ref_shots and shot_metrics:
        for i, om in enumerate(shot_metrics):
            r_idx = min(len(ref_shots) - 1, int(round(i * (len(ref_shots) - 1) / max(1, len(shot_metrics) - 1))))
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
            r_fill = float((rs.get("composition") or {}).get("fill_ratio") or 0.15)
            fill_diffs.append(abs(om["fill_ratio"] - r_fill))

    pol_score = pol_matches / max(1, len(shot_metrics)) if ref_shots else 1.0
    bg_score = max(0.0, 1.0 - (float(np.mean(bg_des)) / 60.0)) if bg_des else 1.0
    acc_score = max(0.0, 1.0 - (float(np.mean(acc_des)) / 70.0)) if acc_des else 1.0
    fill_score = max(0.0, 1.0 - float(np.mean(fill_diffs)) * 2.0) if fill_diffs else 1.0
    dead_air_score = max(0.0, 1.0 - dead_air_count / max(1, len(windows)))
    layout_score = max(0.0, 1.0 - 0.25 * len(layout_issues))

    # Cadence alignment (normalized shot duration cumulative curve)
    cadence_score = 1.0
    if ref_shots and windows:
        r_durs = [max(0.05, float(s.get("dur_s") or 1.0)) for s in ref_shots]
        o_durs = [max(1.0, float(b - a + 1)) for _, a, b in windows]
        grid = np.linspace(0.0, 1.0, 51)
        rc = np.interp(grid, np.linspace(0.0, 1.0, len(r_durs) + 1), np.r_[0.0, np.cumsum(r_durs)] / sum(r_durs))
        oc = np.interp(grid, np.linspace(0.0, 1.0, len(o_durs) + 1), np.r_[0.0, np.cumsum(o_durs)] / sum(o_durs))
        cadence_score = max(0.0, 1.0 - float(np.abs(rc - oc).mean()) * 4.0)

    has_audio = bool(ir.get("audio") or [])
    audio_score = 1.0 if (not expect_audio or has_audio) else 0.0
    if expect_audio and not has_audio:
        findings.append("Audio track missing: bind the resolved BGM track with `ae.audio.track('bgm', ...)` in `ae.comp(..., audio=[...])`.")

    if expect_audio:
        total_score = round(
            0.20 * layout_score
            + 0.16 * dead_air_score
            + 0.18 * pol_score
            + 0.14 * bg_score
            + 0.10 * acc_score
            + 0.08 * fill_score
            + 0.06 * cadence_score
            + 0.08 * audio_score,
            4,
        )
    else:
        total_score = round(
            0.22 * layout_score
            + 0.18 * dead_air_score
            + 0.20 * pol_score
            + 0.15 * bg_score
            + 0.10 * acc_score
            + 0.08 * fill_score
            + 0.07 * cadence_score,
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
        "ok": True,
        "stage": "critique",
        "score": total_score,
        "subscores": {
            "layout": round(layout_score, 3),
            "dead_air": round(dead_air_score, 3),
            "polarity": round(pol_score, 3),
            "bg_color": round(bg_score, 3),
            "accent_color": round(acc_score, 3),
            "fill_balance": round(fill_score, 3),
            "cadence": round(cadence_score, 3),
            **({"audio": round(audio_score, 3)} if expect_audio else {}),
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
            if not dst.exists():
                shutil.copy2(src, dst)

    sys_msg = (
        "You are Keepframe's native `aes` motion-graphics engineer. Write clean, modular, type-safe "
        "`aesthetic++` (`ae.comp`) Python code that faithfully assimilates the reference's visual grammar, "
        "rhythm, color discipline, layout proportions, and transition mechanics for the user's product.\n"
        "Output fenced blocks labeled ```python path=main.py``` (and optional sibling modules like `theme.py`).\n"
        "When Audio BGM is provided, bind it in `ae.comp(..., audio=[ae.audio.track('bgm', bgm_path, ...)])`.\n\n"
        + aes_language_card()
    )
    brief_parts = [
        f"Target canvas: {size[0]}x{size[1]} @ {fps}fps.",
        f"Product: {json.dumps({k: product.get(k) for k in ('name', 'headline', 'subheadline', 'cta', 'features')}, ensure_ascii=False)}",
        f"User prompt: {prompt}",
        f"Assimilated Reference Blueprint summary:\n"
        f"{json.dumps({'duration': bp.get('duration'), 'theme_mode': bp.get('theme_mode'), 'polarity_arc': bp.get('polarity_arc'), 'transition_mix': bp.get('transition_mix'), 'shots': bp.get('shots', [])[:10]}, ensure_ascii=False)}",
        f"Assimilated Visual Grammar:\n{json.dumps(grammar, ensure_ascii=False)}",
    ]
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
        )
        history.append({"attempt": attempt, "ok": crit.get("ok"), "score": crit.get("score", 0.0), "findings": crit.get("findings", [])})
        if crit.get("ok") and float(crit.get("score", 0.0)) > best_score:
            best_score = float(crit["score"])
            best_files = dict(files)
            best_critique = crit

        if crit.get("ok") and float(crit.get("score", 0.0)) >= 0.88 and not crit.get("layout_issues") and (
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
        "program": str(final_dir / "main.py"),
        "mp4": final_mp4,
        "best_score": best_score,
        "critique": best_critique,
        "history": history,
        "recalled_memories": len(recalled),
        "music": audio_info["bgm_path"] if audio_info else None,
    }
