"""User-provided service asset ingestion: logo (PNG/JPG/SVG), UI/media images, and demo video clips."""
from __future__ import annotations

import colorsys
import json
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np

from ..log import describe, get
from .ingest import ASSET_DIR, _ui_metrics

log = get("keepframe.launch")

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}


def _msg(product: dict, code: str, text: str) -> None:
    product.setdefault("messages", []).append({"code": code, "text": str(text)[:300]})


def _dominant_brand_color(bgr: np.ndarray) -> str | None:
    """Extract strongest saturated non-neutral color from a BGR(A) logo."""
    if bgr is None or bgr.size == 0:
        return None
    if bgr.ndim == 3 and bgr.shape[2] == 4:
        mask = bgr[:, :, 3] > 60
        px = bgr[:, :, :3][mask]
    else:
        px = bgr[:, :, :3].reshape(-1, 3)
    if len(px) == 0:
        return None
    if len(px) > 4000:
        px = px[np.linspace(0, len(px) - 1, 4000).astype(int)]
    best = None
    best_score = 0.0
    for b, g, r in px[::max(1, len(px) // 300)]:
        rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
        _, l, s = colorsys.rgb_to_hls(rf, gf, bf)
        if s >= 0.30 and 0.18 <= l <= 0.85:
            score = s * (1.0 - abs(l - 0.5))
            if score > best_score:
                best_score = score
                best = f"#{int(r):02x}{int(g):02x}{int(b):02x}"
    return best


def _load_image_bytes(path: Path, *, max_dim: int = 1920) -> tuple[bytes, int, int, np.ndarray] | None:
    if path.suffix.lower() == ".svg":
        from ..edit.svgraster import rasterize_svg
        png = rasterize_svg(path.read_bytes(), 1024, 1024)
        arr = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if arr is None or arr.size == 0:
            return None
        return png, arr.shape[1], arr.shape[0], arr
    raw = path.read_bytes()
    arr = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if arr is None or arr.size == 0:
        return None
    h, w = arr.shape[:2]
    if max(w, h) > max_dim:
        scale = max_dim / max(w, h)
        arr = cv2.resize(arr, (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                         interpolation=cv2.INTER_AREA)
        h, w = arr.shape[:2]
    ok, buf = cv2.imencode(".png", arr)
    if not ok:
        return None
    return buf.tobytes(), w, h, arr


def _ingest_video_clip(path: Path, assets_dir: Path, idx: int, max_frames: int, witness: dict | None = None) -> dict[str, Any] | None:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return None
    try:
        src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if not np.isfinite(src_fps) or src_fps <= 0:
            src_fps = 30.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        raw_frames: list[np.ndarray] = []
        # Read sequentially up to 600 source frames (~20s@30fps), then subsample cleanly
        cap_read = min(total if total > 0 else 600, 600)
        while len(raw_frames) < cap_read:
            ok, fr = cap.read()
            if not ok:
                break
            raw_frames.append(fr)
    finally:
        cap.release()

    if len(raw_frames) < 2:
        return None

    dur = len(raw_frames) / src_fps
    target_n = min(max_frames, max(2, int(round(dur * min(15.0, src_fps)))))
    indices = np.linspace(0, len(raw_frames) - 1, target_n).astype(int)
    if witness:
        from .source_phase import retain_intermediate_indices

        indices = retain_intermediate_indices(indices,len(raw_frames),src_fps,witness)
    clip_sub = assets_dir / "clips" / f"clip_{idx}"
    clip_sub.mkdir(parents=True, exist_ok=True)

    h0, w0 = raw_frames[0].shape[:2]
    scale = min(1.0, 1280.0 / max(w0, h0))
    tw, th = max(2, int(round(w0 * scale))), max(2, int(round(h0 * scale)))

    rel_frames: list[str] = []
    poster_rel = f"{ASSET_DIR}/user_clip_{idx}_poster.png"
    for k, fi in enumerate(indices):
        fr = raw_frames[int(fi)]
        if scale < 1.0:
            fr = cv2.resize(fr, (tw, th), interpolation=cv2.INTER_AREA)
        out_jpg = clip_sub / f"f_{k:04d}.jpg"
        cv2.imwrite(str(out_jpg), fr, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        rel_frames.append(f"{ASSET_DIR}/clips/clip_{idx}/f_{k:04d}.jpg")
        if k == len(indices) // 3:
            cv2.imwrite(str(assets_dir / f"user_clip_{idx}_poster.png"), fr)

    if not (assets_dir / f"user_clip_{idx}_poster.png").exists():
        first_fr = raw_frames[0]
        if scale < 1.0:
            first_fr = cv2.resize(first_fr, (tw, th), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(assets_dir / f"user_clip_{idx}_poster.png"), first_fr)

    return {
        "id": f"clip_{idx}",
        "poster": poster_rel,
        "frames": rel_frames,
        "frame_times_s": [round(int(i) / src_fps, 6) for i in indices],
        "n_frames": len(rel_frames),
        "fps": round(len(rel_frames) / max(0.1, dur), 2),
        "duration": round(dur, 3),
        "w": tw,
        "h": th,
        "source": "user_asset",
    }


def ingest_user_assets(
    product: dict,
    out_dir: Path,
    *,
    logo: Path | None = None,
    assets: Sequence[Path] = (),
    max_clip_frames: int = 90,
    demo_witnesses: dict | None = None,
) -> dict:
    """Ingest user-supplied logo, images/UI screenshots, and demo video clips into `out_dir/assets/`."""
    out_dir = Path(out_dir)
    assets_dir = out_dir / ASSET_DIR
    assets_dir.mkdir(parents=True, exist_ok=True)
    src = dict(product.get("source") or {})

    if logo is not None:
        lp = Path(logo)
        if not lp.is_file():
            _msg(product, "user_logo_missing", f"logo file not found: {lp.name}")
        else:
            try:
                loaded = _load_image_bytes(lp, max_dim=1024)
                if loaded is None:
                    _msg(product, "user_logo_unreadable", f"could not decode logo: {lp.name}")
                else:
                    png_bytes, _w, _h, arr = loaded
                    dest = assets_dir / "user_logo.png"
                    dest.write_bytes(png_bytes)
                    product["logo"] = f"{ASSET_DIR}/user_logo.png"
                    src["logo"] = "user_asset"
                    if not (product.get("colors") or {}).get("primary"):
                        dom = _dominant_brand_color(arr)
                        if dom:
                            product.setdefault("colors", {})["primary"] = dom
                            src["colors"] = "user_asset"
            except Exception as exc:  # noqa: BLE001
                _msg(product, "user_logo_failed", f"{lp.name}: {describe(exc)}")

    img_idx = 0
    clip_idx = 0
    uploaded_shots: list[dict] = []
    product.setdefault("video_clips", [])

    for item in assets or ():
        ap = Path(item)
        if not ap.is_file():
            _msg(product, "user_asset_missing", f"asset not found: {ap.name}")
            continue
        ext = ap.suffix.lower()
        if ext in IMAGE_EXTS:
            img_idx += 1
            try:
                loaded = _load_image_bytes(ap, max_dim=1920)
                if loaded is None:
                    _msg(product, "user_asset_unreadable", f"could not decode image: {ap.name}")
                    continue
                png_bytes, w, h, _arr = loaded
                dest = assets_dir / f"user_asset_{img_idx}.png"
                dest.write_bytes(png_bytes)
                met = _ui_metrics(png_bytes)
                is_ui = (not met.get("drop")) or float(met.get("score") or 0.0) >= 0.22
                kind = "ui" if is_ui else "section"
                boost = 0.35 if is_ui else 0.20
                score = round(min(1.0, max(0.65 if is_ui else 0.55, float(met.get("score") or 0.0) + boost)), 3)
                uploaded_shots.append({
                    "path": f"{ASSET_DIR}/user_asset_{img_idx}.png",
                    "kind": kind,
                    "w": w,
                    "h": h,
                    "ui_score": score,
                    "user_uploaded": True,
                    "name": ap.stem,
                })
            except Exception as exc:  # noqa: BLE001
                _msg(product, "user_asset_failed", f"{ap.name}: {describe(exc)}")
        elif ext in VIDEO_EXTS:
            clip_idx += 1
            try:
                hints = demo_witnesses.get(f"clip_{clip_idx}") if isinstance(demo_witnesses,dict) else None
                clip = (_ingest_video_clip(ap, assets_dir, clip_idx, max_clip_frames, witness=hints)
                        if isinstance(hints,dict) else _ingest_video_clip(ap, assets_dir, clip_idx, max_clip_frames))
                if clip is None:
                    _msg(product, "user_clip_unreadable", f"could not decode clip: {ap.name}")
                    continue
                product["video_clips"].append(clip)
                uploaded_shots.append({
                    "path": clip["poster"],
                    "kind": "ui",
                    "w": clip["w"],
                    "h": clip["h"],
                    "ui_score": 0.9,
                    "user_uploaded": True,
                    "from_clip": clip["id"],
                })
            except Exception as exc:  # noqa: BLE001
                _msg(product, "user_clip_failed", f"{ap.name}: {describe(exc)}")
        else:
            _msg(product, "user_asset_unsupported", f"unsupported asset type: {ap.name}")

    if uploaded_shots:
        existing = [s for s in (product.get("screenshots") or []) if not s.get("user_uploaded")]
        product["screenshots"] = uploaded_shots + existing
        src["screenshots"] = "user_asset"

    product["source"] = src
    (out_dir / "product.json").write_text(json.dumps(product, indent=2, ensure_ascii=False), encoding="utf-8")
    return product
