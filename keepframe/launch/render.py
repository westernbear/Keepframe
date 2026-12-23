"""Render a launch page: parallel Chromium workers, GPU raster, adaptive sub-frame motion blur, NVENC encode."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from ..render import aes as aes_mod
from ..render.renderer import RenderError

GPU_ARGS = ["--enable-gpu-rasterization", "--ignore-gpu-blocklist", "--use-angle=d3d11", "--enable-zero-copy"]
BASE_ARGS = ["--hide-scrollbars", "--force-color-profile=srgb", "--font-render-hinting=none"]


def effective_launch_engine(engine: str | None = None,
                            aes_bin: str | Path | None = None) -> Literal["browser", "aes"]:
    """Resolve the launch render engine: explicit aes/browser, else KEEPFRAME_LAUNCH_ENGINE,
    else auto (aes when the binary is available, browser otherwise)."""
    if engine not in (None, "auto"):
        if engine not in ("aes", "browser"):
            raise ValueError(f"unknown launch engine: {engine!r}")
        return engine  # type: ignore[return-value]
    env = os.environ.get("KEEPFRAME_LAUNCH_ENGINE")
    if env not in (None, "", "auto"):
        if env not in ("aes", "browser"):
            raise ValueError(f"unknown KEEPFRAME_LAUNCH_ENGINE: {env!r}")
        return env  # type: ignore[return-value]
    return "aes" if aes_mod.is_aes_available(aes_bin) else "browser"


def _launch(p, gpu: bool, webgl: bool = True):
    args = BASE_ARGS + (GPU_ARGS if gpu else ["--disable-gpu"])
    if not webgl:
        args = args + ["--disable-webgl", "--disable-webgl2"]
    try:   # new headless (full Chromium) keeps the GPU process; the headless shell falls back to software
        return p.chromium.launch(channel="chromium", args=args)
    except Exception:  # noqa: BLE001
        return p.chromium.launch(args=args)


def _open(p, html: Path, size, gpu: bool, webgl: bool = True):
    browser = _launch(p, gpu, webgl)
    page = browser.new_page(viewport={"width": size[0], "height": size[1]}, device_scale_factor=1)
    page.goto(Path(html).resolve().as_uri())
    page.wait_for_function("window.__ready === true", timeout=120_000)
    return browser, page


def _grab(page, f: float, size) -> np.ndarray:
    page.evaluate("f => window.__seek(f)", f)
    # JPEG q95 from the GPU compositor is ~12x faster than PNG (0.043 vs 0.518 s per 1080p grab, RTX 4070 SUPER)
    jpg = page.screenshot(type="jpeg", quality=95, clip={"x": 0, "y": 0, "width": size[0], "height": size[1]},
                          animations="disabled")
    return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)


def _changed(a: np.ndarray, b: np.ndarray) -> float:
    """Fraction of pixels that differ by more than 12 levels (sub-pixel drift and grain stay below it)."""
    return float((cv2.absdiff(a[::2, ::2], b[::2, ::2]).max(axis=2) > 12).mean())


def _worker(job: dict) -> dict:
    from playwright.sync_api import sync_playwright
    size, n, shutter, out = job["size"], job["samples"], job["shutter"], Path(job["frames_dir"])
    stats = {"frames": 0, "samples": 0, "blurred": 0}
    with sync_playwright() as p:
        browser, page = _open(p, Path(job["html"]), size, job["gpu"], job.get("webgl", True))
        for f in job["frames"]:
            mid = _grab(page, f, size)
            img = mid
            stats["samples"] += 1
            if n > 1:
                # cheap motion probe: the shutter's two ends; still frames skip the remaining samples
                a = _grab(page, f - shutter / 2, size)
                b = _grab(page, f + shutter / 2, size)
                stats["samples"] += 2
                # sub-pixel drift needs no blur: blur only when >0.2% of pixels change by more than 12 levels
                if _changed(a, b) > 0.002:
                    # adaptive temporal supersampling: split any sample interval whose images still differ visibly,
                    # so a whip pan gets up to `n` samples and a slow move stays at 3 (no stepped ghost copies)
                    smp = {-shutter / 2: a, 0.0: mid, shutter / 2: b}
                    while len(smp) < n:
                        offs = sorted(smp)
                        gaps = [(_changed(smp[o0], smp[o1]), o0, o1) for o0, o1 in zip(offs, offs[1:])]
                        worst, o0, o1 = max(gaps)
                        if worst < 0.004:
                            break
                        smp[(o0 + o1) / 2] = _grab(page, f + (o0 + o1) / 2, size)
                        stats["samples"] += 1
                    offs = sorted(smp)
                    # trapezoid weights over the shutter interval: uneven sample spacing still averages correctly
                    wts = [((offs[min(i + 1, len(offs) - 1)] - offs[max(i - 1, 0)]) / 2) for i in range(len(offs))]
                    acc = sum(smp[o].astype(np.float32) * w for o, w in zip(offs, wts))
                    img = np.clip(acc / sum(wts) + 0.5, 0, 255).astype(np.uint8)
                    stats["blurred"] += 1
            cv2.imwrite(str(out / f"f_{f:05d}.png"), img, [cv2.IMWRITE_PNG_COMPRESSION, 1])
            stats["frames"] += 1
        browser.close()
    return stats


def probe(html: Path, size, gpu: bool = True, webgl: bool = True) -> dict:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = _open(p, html, size, gpu, webgl)
        info = page.evaluate("({events: window.__events, duration: window.__duration, messages: window.__messages})")
        info["gpu"] = page.evaluate("""() => { const c = document.createElement('canvas').getContext('webgl');
            const d = c && c.getExtension('WEBGL_debug_renderer_info'); return d ? c.getParameter(d.UNMASKED_RENDERER_WEBGL) : null; }""")
        browser.close()
    return info


def has_nvenc() -> bool:
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20).stdout
        return "h264_nvenc" in out
    except Exception:  # noqa: BLE001
        return False


def encode(frames_dir: Path, fps: float, out: Path, nvenc: bool | None = None) -> Path:
    nvenc = has_nvenc() if nvenc is None else nvenc
    codec = (["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", "18", "-b:v", "0"] if nvenc
             else ["-c:v", "libx264", "-preset", "medium", "-crf", "18"])
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(frames_dir / "f_%05d.png"),
           *codec, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode and nvenc:   # NVENC busy or missing at runtime: software encode
        return encode(frames_dir, fps, out, nvenc=False)
    if r.returncode:
        raise RuntimeError(r.stderr.strip())
    return out


def _render_aes(html, size, fps: float, duration: float, out_dir: Path, *, samples: int, shutter: float,
                frames: list[int] | None, board: dict | None, scene_dir: Path | None,
                aes_bin: str | Path | None, pass_motion_blur_flags: bool = False) -> dict:
    """`engine="aes"`: lower (or reuse) a keepframe.scene/2 folder and render it with the `aes`
    binary — positional `f_{i:05d}.png` frames, `render.json`, the browser result's exact shape."""
    from .lower import lower

    out_dir = Path(out_dir)
    events: list[dict] = []
    messages: list[dict] = []
    temp_scene: Path | None = None
    if scene_dir is None:
        if board is None:
            raise ValueError("board or scene_dir is required for aes engine")
        if frames is not None:                # validate before writing out_dir/scene
            b_fps = float(board["fps"]) if board.get("fps") is not None else float(fps)
            b_dur = float(board["duration"]) if board.get("duration") is not None else float(duration)
            est_total = max(1, int(round(b_dur * b_fps)))
            for f in frames:
                if not 0 <= f < est_total:
                    raise RenderError(f"aes_failed: frame {f} out of range 0..{est_total}")
        lowered = lower(board, out_dir / "scene", samples=samples, shutter=shutter)
        scene_dir, events, messages = lowered.scene_dir, lowered.events, lowered.messages
        scene_path = lowered.scene_path
    else:
        scene_dir = Path(scene_dir)
        scene_path = scene_dir / "scene.json"
        if not scene_path.is_file():
            raise RenderError(f"aes_failed: {scene_path} is missing a scene.json")
        ev_path = scene_dir / "events.json"
        events = json.loads(ev_path.read_text(encoding="utf-8")) if ev_path.is_file() else []
    bin = aes_mod.find_aes_bin(aes_bin)
    scene = json.loads(scene_path.read_text(encoding="utf-8"))
    total = int(scene.get("frames") or max(1, round(duration * fps)))
    target = list(range(total)) if frames is None else list(frames)
    for f in target:                       # before the rmtree: a bad frame must not destroy out_dir
        if not 0 <= f < total:
            raise RenderError(f"aes_failed: frame {f} out of range 0..{total}")
    try:
        if samples <= 1 and "motion_blur" in scene:   # reused scene: disable its blur for samples=1
            patched = dict(scene)
            patched.pop("motion_blur", None)
            temp_scene = scene_dir / f".aes_noblur_{uuid.uuid4().hex}.json"
            temp_scene.write_text(json.dumps(patched, indent=1, sort_keys=True, ensure_ascii=False),
                                  encoding="utf-8")
            scene_path = temp_scene
        frames_dir = out_dir / "frames"
        if frames_dir.exists():
            shutil.rmtree(frames_dir)
        frames_dir.mkdir(parents=True)
        staging = out_dir / ".aes_frames"
        diagnostics: list[dict] = []
        samples_total, blurred_total = 0, 0
        t0 = time.time()
        try:
            if target:
                staging.mkdir(parents=True, exist_ok=True)
                for pos, end in aes_mod._runs(target):
                    run = target[pos:end + 1]
                    cmd = ["render", str(scene_path)]
                    cmd += ["--fonts", str(aes_mod.BUNDLED_FONTS)]
                    if pass_motion_blur_flags and samples > 1:   # PR-A4 overrides; scene motion_blur is default
                        cmd += ["--shutter", str(shutter), "--samples", str(samples)]
                    cmd += ["--out", str(staging), "--json", *aes_mod._pick_args(run)]
                    proc = aes_mod._run(bin, cmd)
                    evs = aes_mod._jsonl(proc.stdout)
                    diagnostics += aes_mod._diagnostics_of(evs)
                    if proc.returncode == 1:
                        raise aes_mod._diagnostics_error(proc.stdout, proc.stderr)
                    if proc.returncode != 0:
                        raise RenderError(f"aes_failed: {proc.stderr.strip()[:300] or f'aes exited {proc.returncode}'}")
                    if not any(e.get("event") == "done" for e in evs):
                        raise RenderError("aes_failed: render ended without a done event")
                    done = next((e for e in reversed(evs) if e.get("event") == "done"), {})
                    samples_total += int(done["samples"]) if isinstance(done.get("samples"), (int, float)) else len(run)
                    blurred_total += int(done.get("blurred") or 0)
                    for i, f in zip(range(pos, end + 1), run):
                        os.replace(staging / f"f_{f:05d}.png", frames_dir / f"f_{i:05d}.png")
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        for d in diagnostics:
            messages.append({"code": d.get("code") or "aes_diagnostic", "message": d.get("message") or ""})
        stats = {"frames": len(target), "samples": samples_total, "blurred": blurred_total,
                 "render_s": round(time.time() - t0, 2), "workers": 1, "gpu_renderer": "aes-cpu"}
        result = {"frames_dir": str(frames_dir), "events": events, "messages": messages,
                  "duration": duration, "fps": fps, "stats": stats}
        (out_dir / "render.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        return result
    finally:
        if temp_scene is not None:
            temp_scene.unlink(missing_ok=True)


def render(html: Path | None, size, fps: float, duration: float, out_dir: Path, *, workers: int | None = None,
           samples: int = 16, shutter: float = 0.5, gpu: bool = True, frames: list[int] | None = None,
           engine: Literal["auto", "browser", "aes"] = "browser", board: dict | None = None,
           scene_dir: Path | None = None, aes_bin: str | Path | None = None,
           pass_motion_blur_flags: bool = False, webgl: bool = True) -> dict:
    engine = effective_launch_engine(engine, aes_bin)
    if engine == "aes":
        return _render_aes(html, size, fps, duration, Path(out_dir), samples=samples, shutter=shutter,
                           frames=frames, board=board, scene_dir=scene_dir, aes_bin=aes_bin,
                           pass_motion_blur_flags=pass_motion_blur_flags)
    if html is None:
        raise ValueError("html is required for browser engine")
    out_dir = Path(out_dir)
    frames_dir = out_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    t0 = time.time()
    info = probe(html, size, gpu, webgl)
    n = int(round(duration * fps))
    frames = list(range(n)) if frames is None else frames
    workers = workers or max(1, min(8, (os.cpu_count() or 4) // 4))
    chunks = [frames[i::workers] for i in range(workers)]   # interleaved: equal load across busy and still parts
    jobs = [{"html": str(html), "size": list(size), "frames": c, "samples": samples, "shutter": shutter,
             "frames_dir": str(frames_dir), "gpu": gpu, "webgl": webgl} for c in chunks if c]
    stats = {"frames": 0, "samples": 0, "blurred": 0}
    with ProcessPoolExecutor(len(jobs)) as ex:
        for s in ex.map(_worker, jobs):
            for k in stats:
                stats[k] += s[k]
    stats.update(render_s=round(time.time() - t0, 1), workers=len(jobs), gpu_renderer=info.get("gpu"))
    result = {"frames_dir": str(frames_dir), "events": info["events"], "messages": info["messages"],
              "duration": duration, "fps": fps, "stats": stats}
    (out_dir / "render.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result
