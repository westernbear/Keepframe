"""Gaze-guided multi-scene stitcher (`portal_zoom`, `spatial_pan`, protagonist cursor handoff) for `render-project`."""
from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np

from ..ir.colour import hex_to_rgb8
from ..ir.schema import Scene
from ..ir.tracks import eval_props


def _ease_inout(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def _ease_in(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * u


def _ease_out(u: float) -> float:
    u = max(0.0, min(1.0, u))
    v = 1.0 - u
    return 1.0 - v * v * v


def infer_scene_anchors(scene: Scene) -> tuple[tuple[float, float], tuple[float, float]]:
    """Infer normalized `(focal_in, focal_out)` from a `keepframe.scene/1` element graph."""
    W, H = max(1.0, float(scene.size[0])), max(1.0, float(scene.size[1]))
    non_bg = [e for e in scene.elements if e.role != "background"]
    if not non_bg:
        return (0.5, 0.5), (0.5, 0.5)

    # Entry anchor: earliest primary/text element
    first_el = sorted(non_bg, key=lambda e: (e.visible[0], 0 if e.role == "primary" else 1))[0]
    p_in = eval_props(first_el, max(0, first_el.visible[0] + min(8, first_el.visible[1] - first_el.visible[0])))
    fin = (
        round(max(0.12, min(0.88, float(p_in.get("x", W * 0.5)) / W)), 4),
        round(max(0.12, min(0.88, float(p_in.get("y", H * 0.5)) / H)), 4),
    )

    # Exit anchor: prefer cursor/playhead or last-moved non-background element near scene end
    movers = [
        e for e in non_bg
        if ("cursor" in e.id.lower() or "playhead" in e.id.lower() or len((e.tracks.get("x") or e.tracks.get("y") or first_el.z).keys) >= 2)
    ]
    last_el = movers[-1] if movers else sorted(non_bg, key=lambda e: (-e.visible[1], 0 if e.role == "primary" else 1))[0]
    f_end = max(last_el.visible[0], min(last_el.visible[1], scene.frames - 4))
    p_out = eval_props(last_el, f_end)
    fout = (
        round(max(0.12, min(0.88, float(p_out.get("x", W * 0.5)) / W)), 4),
        round(max(0.12, min(0.88, float(p_out.get("y", H * 0.5)) / H)), 4),
    )
    return fin, fout


def _warp_scale_around(img: np.ndarray, scale: float, cx: float, cy: float, taps: int = 3) -> np.ndarray:
    h, w = img.shape[:2]
    if abs(scale - 1.0) < 1e-4:
        return img
    if taps <= 1 or abs(scale - 1.0) < 0.06:
        m = np.array([[scale, 0.0, cx * (1.0 - scale)], [0.0, scale, cy * (1.0 - scale)]], dtype=np.float32)
        return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    acc = np.zeros((h, w, 3), dtype=np.float32)
    for k in range(taps):
        frac = (k - (taps - 1) / 2.0) / max(1.0, float(taps))
        sk = max(0.2, scale * (1.0 + frac * 0.045 * (scale - 1.0)))
        m = np.array([[sk, 0.0, cx * (1.0 - sk)], [0.0, sk, cy * (1.0 - sk)]], dtype=np.float32)
        acc += cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    return np.clip(acc / taps, 0, 255).astype(np.uint8)


def _warp_translate(img: np.ndarray, dx: float, dy: float, taps: int = 4) -> np.ndarray:
    h, w = img.shape[:2]
    if abs(dx) < 0.5 and abs(dy) < 0.5:
        return img
    acc = np.zeros((h, w, 3), dtype=np.float32)
    for k in range(taps):
        frac = (k - (taps - 1) / 2.0) / max(1.0, float(taps))
        tx = dx * (1.0 + frac * 0.08)
        ty = dy * (1.0 + frac * 0.08)
        m = np.array([[1.0, 0.0, tx], [0.0, 1.0, ty]], dtype=np.float32)
        acc += cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    return np.clip(acc / taps, 0, 255).astype(np.uint8)


def _draw_cursor_overlay(
    bgr: np.ndarray,
    x: float,
    y: float,
    *,
    opacity: float = 1.0,
    scale: float = 1.0,
    ripple_u: float | None = None,
    accent_bgr: tuple[int, int, int] = (32, 176, 255),
) -> np.ndarray:
    if opacity <= 0.02:
        return bgr
    h, w = bgr.shape[:2]
    u_scale = min(w, h) / 1080.0 * scale
    overlay = bgr.copy()

    if ripple_u is not None and 0.0 < ripple_u < 1.0:
        rad = int(round((14.0 + 48.0 * _ease_out(ripple_u)) * (min(w, h) / 1080.0)))
        r_alpha = (1.0 - ripple_u) * 0.75 * opacity
        rip_layer = overlay.copy()
        cv2.circle(rip_layer, (int(round(x)), int(round(y))), max(2, rad), accent_bgr, max(2, int(round(3 * u_scale))), lineType=cv2.LINE_AA)
        overlay = cv2.addWeighted(rip_layer, r_alpha, overlay, 1.0 - r_alpha, 0.0)

    # Crisp pointer polygon anchored at (x, y)
    raw_pts = np.array([
        [0.0, 0.0],
        [0.0, 28.0],
        [7.8, 21.6],
        [13.2, 32.0],
        [17.4, 29.8],
        [12.0, 19.4],
        [21.5, 17.5],
    ], dtype=np.float32) * (1.22 * u_scale)
    pts = np.round(raw_pts + np.array([[x, y]], dtype=np.float32)).astype(np.int32)

    cur_layer = overlay.copy()
    shadow_pts = pts + np.array([[int(round(2 * u_scale)), int(round(4 * u_scale))]], dtype=np.int32)
    cv2.fillPoly(cur_layer, [shadow_pts], (0, 0, 0), lineType=cv2.LINE_AA)
    overlay = cv2.addWeighted(cur_layer, 0.35 * opacity, overlay, 1.0 - 0.35 * opacity, 0.0)

    fg_layer = overlay.copy()
    cv2.fillPoly(fg_layer, [pts], (18, 19, 24), lineType=cv2.LINE_AA)
    cv2.polylines(fg_layer, [pts], isClosed=True, color=(255, 255, 255), thickness=max(1, int(round(2.2 * u_scale))), lineType=cv2.LINE_AA)
    return cv2.addWeighted(fg_layer, opacity, overlay, 1.0 - opacity, 0.0)


def _load_clip_frames(clip_or_dir: Path) -> list[np.ndarray]:
    if clip_or_dir.is_dir():
        pngs = sorted(clip_or_dir.glob("*.png"))
        if not pngs and (clip_or_dir / "frames").is_dir():
            pngs = sorted((clip_or_dir / "frames").glob("*.png"))
        if pngs:
            return [im for p in pngs if (im := cv2.imread(str(p), cv2.IMREAD_COLOR)) is not None]
        if (clip_or_dir / "render.mp4").is_file():
            clip_or_dir = clip_or_dir / "render.mp4"
    cap = cv2.VideoCapture(str(clip_or_dir))
    frames: list[np.ndarray] = []
    try:
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            frames.append(fr)
    finally:
        cap.release()
    return frames


def stitch_scenes_continuity(
    scenes: Sequence[Scene],
    frame_sources: Sequence[Path],
    transitions_out: Sequence[dict[str, Any] | None],
    out_mp4: Path,
    *,
    mode_override: str = "continuity",
    transition_s: float = 0.35,
    accent_hex: str = "#ffb020",
) -> Path:
    """Stitch multiple rendered scenes with gaze-guided portal zooms, spatial pans, and protagonist cursor carry."""
    if not scenes or not frame_sources:
        raise ValueError("no scenes to stitch")
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg not found on PATH")

    fps = float(scenes[0].fps or 30.0)
    W, H = int(scenes[0].size[0]), int(scenes[0].size[1])
    r, g, b = hex_to_rgb8(accent_hex)
    accent_bgr = (int(b), int(g), int(r))

    decoded = [_load_clip_frames(Path(src)) for src in frame_sources]
    decoded = [[cv2.resize(f, (W, H), interpolation=cv2.INTER_AREA) if (f.shape[1], f.shape[0]) != (W, H) else f for f in clip] for clip in decoded]
    anchors = [infer_scene_anchors(sc) for sc in scenes]

    n_trans_default = max(4, int(round(transition_s * fps)))
    out_frames: list[np.ndarray] = []

    lead_consumed = 0
    for idx, clip in enumerate(decoded):
        if not clip:
            continue
        is_last = idx == len(decoded) - 1
        tout = transitions_out[idx] or {} if idx < len(transitions_out) else {}
        n_tr = 0 if is_last else min(n_trans_default, len(clip) // 3, len(decoded[idx + 1]) // 3)

        body_end = len(clip) - n_tr
        body_slice = clip[lead_consumed:max(lead_consumed, body_end)]

        # Optional protagonist cursor approach during the final 14 frames before a portal/spatial transition
        want_cursor = bool(tout.get("cursor", mode_override in ("continuity", "portal", "spatial"))) and not is_last and n_tr >= 4
        ax_out, ay_out = tout.get("anchor") or anchors[idx][1]
        ax_in, ay_in = (tout.get("target_anchor") or anchors[idx + 1][0]) if not is_last else (0.5, 0.5)

        approach_n = min(14, len(body_slice)) if want_cursor else 0
        if approach_n > 0:
            out_frames.extend(body_slice[:-approach_n])
            sx0 = max(0.08, min(0.92, ax_out + (0.12 if idx % 2 == 0 else -0.12))) * W
            sy0 = max(0.10, min(0.90, ay_out + 0.16)) * H
            tx0, ty0 = ax_out * W, ay_out * H
            for k_ap, fr in enumerate(body_slice[-approach_n:]):
                u_ap = (k_ap + 1) / float(approach_n)
                e_ap = _ease_out(min(1.0, u_ap * 1.25))
                cx = sx0 + (tx0 - sx0) * e_ap
                cy = sy0 + (ty0 - sy0) * e_ap
                op = min(1.0, u_ap * 2.2) if idx == 0 else 1.0
                press = 0.86 if k_ap >= approach_n - 2 else 1.0
                rip = 0.12 if k_ap == approach_n - 1 else None
                out_frames.append(_draw_cursor_overlay(fr, cx, cy, opacity=op, scale=press, ripple_u=rip, accent_bgr=accent_bgr))
        else:
            out_frames.extend(body_slice)

        if is_last or n_tr <= 0:
            lead_consumed = 0
            continue

        next_clip = decoded[idx + 1]
        if mode_override == "portal":
            tr_mode = "portal_zoom"
        elif mode_override == "spatial":
            tr_mode = "spatial_pan"
        else:
            tr_mode = str(tout.get("mode") or ("portal_zoom" if idx % 2 == 0 else "spatial_pan"))

        pan_dir = str(tout.get("dir") or ("right" if ax_in >= ax_out else "down"))
        cx_px, cy_px = ax_out * W, ay_out * H
        nx_px, ny_px = ax_in * W, ay_in * H

        for k in range(n_tr):
            u = (k + 0.5) / float(n_tr)
            fa = clip[body_end + k]
            fb = next_clip[k]

            if tr_mode == "spatial_pan":
                eu = _ease_inout(u)
                if pan_dir in ("left", "right"):
                    sign = -1.0 if pan_dir == "right" else 1.0
                    wa = _warp_translate(fa, sign * eu * W, 0.0)
                    wb = _warp_translate(fb, -sign * (1.0 - eu) * W, 0.0)
                    cut_x = int(round((1.0 - eu) * W)) if sign < 0 else int(round(eu * W))
                    comp = np.empty_like(fa)
                    if sign < 0:
                        comp[:, :cut_x] = wa[:, :cut_x]
                        comp[:, cut_x:] = wb[:, cut_x:]
                    else:
                        comp[:, :cut_x] = wb[:, :cut_x]
                        comp[:, cut_x:] = wa[:, cut_x:]
                else:
                    sign = -1.0 if pan_dir == "down" else 1.0
                    wa = _warp_translate(fa, 0.0, sign * eu * H)
                    wb = _warp_translate(fb, 0.0, -sign * (1.0 - eu) * H)
                    cut_y = int(round((1.0 - eu) * H)) if sign < 0 else int(round(eu * H))
                    comp = np.empty_like(fa)
                    if sign < 0:
                        comp[:cut_y, :] = wa[:cut_y, :]
                        comp[cut_y:, :] = wb[cut_y:, :]
                    else:
                        comp[:cut_y, :] = wb[:cut_y, :]
                        comp[cut_y:, :] = wa[cut_y:, :]
            else:
                # Anchor-locked portal_zoom centered on the exact outgoing focal coordinate (cx_px, cy_px)
                s_out = 1.0 + 0.95 * _ease_in(u)
                s_in = 0.56 + 0.44 * _ease_out(u)
                wa = _warp_scale_around(fa, s_out, cx_px, cy_px, taps=3)
                wb = _warp_scale_around(fb, s_in, cx_px, cy_px, taps=3)
                alpha = _ease_inout(u)
                comp = cv2.addWeighted(wb, alpha, wa, 1.0 - alpha, 0.0)

            if want_cursor:
                cu = _ease_inout(u)
                # Curved arc handoff from outgoing click point -> incoming target anchor
                dx, dy = nx_px - cx_px, ny_px - cy_px
                dist = math.hypot(dx, dy)
                bow = min(48.0, dist * 0.14) * (1.0 if idx % 2 == 0 else -1.0)
                px_arc = cx_px + dx * cu + (-dy / max(1.0, dist)) * bow * math.sin(math.pi * cu)
                py_arc = cy_px + dy * cu + (dx / max(1.0, dist)) * bow * math.sin(math.pi * cu)
                fade_end = 1.0 - _ease_in(max(0.0, (u - 0.5) * 2.0)) if idx == len(decoded) - 2 else 1.0
                comp = _draw_cursor_overlay(
                    comp, px_arc, py_arc,
                    opacity=fade_end,
                    scale=1.0,
                    ripple_u=min(0.99, 0.15 + u * 0.85),
                    accent_bgr=accent_bgr,
                )

            out_frames.append(comp)

        lead_consumed = n_tr

    if not out_frames:
        raise ValueError("no frames decoded from frame_sources for continuity stitching")

    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", f"{fps:g}", "-i", "-",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for fr in out_frames:
        proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg stitch failed with exit code {rc}")
    return out_mp4
