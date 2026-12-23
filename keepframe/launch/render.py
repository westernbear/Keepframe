"""Render a launch storyboard with aesthetic++ (`aes`): lower to keepframe.scene/2, adaptive sub-frame
motion blur in `aes`, NVENC/ffmpeg encode. This is the only launch render engine."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Literal

from ..render import aes as aes_mod
from ..render.renderer import RenderError


def effective_launch_engine(engine: str | None = None,
                            aes_bin: str | Path | None = None) -> Literal["aes"]:
    """Resolve the launch render engine. `aes` (aesthetic-plusplus) is the only engine; `auto`/None also
    resolve to it. Anything else is a ValueError."""
    if engine in (None, "auto", "aes"):
        return "aes"
    raise ValueError(f"unknown launch engine: {engine!r} (aes is the only launch engine)")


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
    """Lower (or reuse) a keepframe.scene/2 folder and render it with the `aes` binary —
    positional `f_{i:05d}.png` frames, events from the lowerer, and `render.json`."""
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
           engine: Literal["auto", "aes"] = "aes", board: dict | None = None,
           scene_dir: Path | None = None, aes_bin: str | Path | None = None,
           pass_motion_blur_flags: bool = False, webgl: bool = True) -> dict:
    """Render a launch video with `aes` (the only launch engine). `html` is unused (kept for the call
    shape): pass `board` (lowered here) or a prepared `scene_dir`."""
    effective_launch_engine(engine, aes_bin)
    return _render_aes(html, size, fps, duration, Path(out_dir), samples=samples, shutter=shutter,
                       frames=frames, board=board, scene_dir=scene_dir, aes_bin=aes_bin,
                       pass_motion_blur_flags=pass_motion_blur_flags)
