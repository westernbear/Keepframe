from __future__ import annotations
import hashlib, json, os, shutil, subprocess
from dataclasses import dataclass, asdict
from pathlib import Path
import cv2, numpy as np
from ..ir.schema import Scene


class RenderError(RuntimeError):
    """A render that cannot be made frame-exact: `code` (also the message), e.g. "video_seek_failed"."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class RenderResult:
    frames_dir: Path
    frames: list[int]
    hashes: list[str]
    bboxes: dict[str, list[list[float]]]
    mp4: Path | None = None


def frame_hash(png_bytes: bytes) -> str:
    rgb = cv2.imdecode(np.frombuffer(png_bytes, np.uint8), cv2.IMREAD_COLOR)[:, :, ::-1]
    return hashlib.sha256(np.ascontiguousarray(rgb).tobytes()).hexdigest()


def load_frame(path: Path) -> np.ndarray:
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0


def write_mp4(frames_dir: Path, fps: float, out: Path) -> Path:
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg not found on PATH")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(frames_dir / "f_%05d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(out)], check=True)
    return out


def effective_backend(backend: str | None = None, aes_bin: Path | str | None = None) -> str:
    """Resolve `--backend`, then KEEPFRAME_RENDER_BACKEND. `aes` (aesthetic-plusplus) is the only
    render backend; `auto`/None also resolve to it. Anything else is a coded RenderError."""
    backend = backend or os.environ.get("KEEPFRAME_RENDER_BACKEND", "aes")
    if backend in ("auto", "aes"):
        return "aes"
    raise RenderError(f"render_backend_unsupported: {backend} (aes is the only render backend)")


def render(html: Path | None, scene: Scene, out_dir: Path, frames: list[int] | None = None,
           mp4: bool = False, probe: bool = True, *, backend: str | None = None, scene_dir: Path | None = None,
           project_root: Path | None = None, font_dirs: list[Path] | None = None, spp: int | None = None,
           nvenc: bool = False, aes_bin: Path | str | None = None) -> RenderResult:
    """Draw `scene` with the `aes` binary (aesthetic-plusplus). `html` is optional: it only names the
    scene folder (`html.parent`) when `scene_dir` is not given; nothing is composed for rendering."""
    effective_backend(backend, aes_bin)
    from .aes import render_aes
    if scene_dir is None and html is None:
        raise RenderError("aes_failed: scene_dir or html path is required")
    return render_aes(scene, Path(scene_dir) if scene_dir is not None else Path(html).parent, out_dir, frames,
                      mp4=mp4, probe=probe, project_root=project_root, font_dirs=font_dirs,
                      spp=spp, nvenc=nvenc, aes_bin=aes_bin)


def render_result_from_json(path: Path) -> RenderResult:
    d = json.loads(Path(path).read_text())
    return RenderResult(frames_dir=Path(d["frames_dir"]), frames=d["frames"], hashes=d["hashes"],
                        bboxes=d["bboxes"], mp4=Path(d["mp4"]) if d.get("mp4") else None)
