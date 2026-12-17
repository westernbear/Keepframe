"""Render a launch page: parallel Chromium workers, GPU raster, adaptive sub-frame motion blur, NVENC encode."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

GPU_ARGS = ["--enable-gpu-rasterization", "--ignore-gpu-blocklist", "--use-angle=d3d11", "--enable-zero-copy"]
BASE_ARGS = ["--hide-scrollbars", "--force-color-profile=srgb", "--font-render-hinting=none"]


def _launch(p, gpu: bool):
    args = BASE_ARGS + (GPU_ARGS if gpu else ["--disable-gpu"])
    try:   # new headless (full Chromium) keeps the GPU process; the headless shell falls back to software
        return p.chromium.launch(channel="chromium", args=args)
    except Exception:  # noqa: BLE001
        return p.chromium.launch(args=args)


def _open(p, html: Path, size, gpu: bool):
    browser = _launch(p, gpu)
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
        browser, page = _open(p, Path(job["html"]), size, job["gpu"])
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


_PRODUCT_MOTION_PROBE = """() => {
    const b = window.BOARD;
    return b.shots.filter(s => s.template === 'ui_clip').map(s => {
        const indices = new Set(), fractions = [], samples = [];
        for (const position of [0.12, 0.50, 0.88]) {
            const frame = Math.round((s.start + s.dur * position) * b.fps);
            window.__seek(frame);
            const image = document.getElementById(s.id)?.querySelector('img[data-demo-frame]:not([hidden])');
            if (!image?.complete || !image.naturalWidth) continue;
            let visible = true;
            for (let node = image; node && node.id !== 'stage'; node = node.parentElement) {
                const css = getComputedStyle(node);
                if (css.visibility !== 'visible' || css.display === 'none' || +css.opacity < 0.65) visible = false;
            }
            const r = image.getBoundingClientRect();
            const width = Math.max(0, Math.min(b.size[0], r.right) - Math.max(0, r.left));
            const height = Math.max(0, Math.min(b.size[1], r.bottom) - Math.max(0, r.top));
            const fraction = width * height / (b.size[0] * b.size[1]);
            if (!visible || fraction < 0.10) continue;
            fractions.push(fraction);
            indices.add(image.dataset.demoFrame);
            samples.push({frame, box: [Math.max(0, Math.ceil(r.left)), Math.max(0, Math.ceil(r.top)),
                                       Math.min(b.size[0], Math.floor(r.right)), Math.min(b.size[1], Math.floor(r.bottom))]});
        }
        return {shot_id: s.id, visible_samples: fractions.length, distinct_frames: indices.size, samples,
                min_visible_fraction: fractions.length ? +Math.min(...fractions).toFixed(4) : 0};
    });
}"""


def probe(html: Path, size, gpu: bool = True) -> dict:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = _open(p, html, size, gpu)
        info = page.evaluate("({events: window.__events, duration: window.__duration, messages: window.__messages})")
        info["product_motion"] = page.evaluate(_PRODUCT_MOTION_PROBE)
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


def render(html: Path, size, fps: float, duration: float, out_dir: Path, *, workers: int | None = None,
           samples: int = 16, shutter: float = 0.5, gpu: bool = True, frames: list[int] | None = None) -> dict:
    out_dir = Path(out_dir)
    frames_dir = out_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    t0 = time.time()
    info = probe(html, size, gpu)
    n = int(round(duration * fps))
    frames = list(range(n)) if frames is None else frames
    workers = workers or max(1, min(8, (os.cpu_count() or 4) // 4))
    chunks = [frames[i::workers] for i in range(workers)]   # interleaved: equal load across busy and still parts
    jobs = [{"html": str(html), "size": list(size), "frames": c, "samples": samples, "shutter": shutter,
             "frames_dir": str(frames_dir), "gpu": gpu} for c in chunks if c]
    stats = {"frames": 0, "samples": 0, "blurred": 0}
    with ProcessPoolExecutor(len(jobs)) as ex:
        for s in ex.map(_worker, jobs):
            for k in stats:
                stats[k] += s[k]
    stats.update(render_s=round(time.time() - t0, 1), workers=len(jobs), gpu_renderer=info.get("gpu"))
    result = {"frames_dir": str(frames_dir), "events": info["events"], "messages": info["messages"],
              "product_motion": info["product_motion"],
              "duration": duration, "fps": fps, "stats": stats}
    (out_dir / "render.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result
