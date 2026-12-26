"""The `aes` binary (aesthetic-plusplus) as a browser-free render and bbox-probe backend.

`aes inspect` returns element bboxes as `[left, top, right, bottom]` — exactly the form
Chromium's `window.__bbox` (compose/template.html) reports and `verify()` compares against
`element_bbox`, so they pass through unchanged; a `null` (element outside its `visible`
range) becomes `[0, 0, 0, 0]`, which the verifier ignores for frames it does not check.
"""
from __future__ import annotations
import json, os, shutil, subprocess, uuid
from dataclasses import asdict
from pathlib import Path
from typing import Sequence
from ..ir.schema import Scene, dump
from .renderer import RenderError, RenderResult, frame_hash, write_mp4

BUNDLED_FONTS = Path(__file__).resolve().parent.parent / "fonts"   # manifest.json + files/, as `aes --fonts` reads it


def find_aes_bin(aes_bin: Path | str | None = None) -> Path:
    if aes_bin is not None:
        bin = Path(aes_bin)
    elif os.environ.get("KEEPFRAME_AES_BIN"):
        bin = Path(os.environ["KEEPFRAME_AES_BIN"])
    else:
        bin = Path(shutil.which("aes") or "aes")
    if not (bin.is_file() and os.access(bin, os.X_OK)):
        raise RenderError(f"aes_not_found: {bin}")
    return bin


def is_aes_available(aes_bin: Path | str | None = None) -> bool:
    try:
        find_aes_bin(aes_bin)
        return True
    except RenderError:
        return False


def default_font_dirs(scene_dir: Path, project_root: Path | None = None,
                     extra_fonts: Sequence[Path] | None = None) -> list[Path]:
    """Font roots for `--fonts`, first-match-wins: uploads, then the project's `fonts/`
    (given, or inferred from the `project.json` above `scene_dir`), then the bundled set."""
    scene_dir = Path(scene_dir)
    roots: list[Path] = [Path(f) for f in (extra_fonts or [])]
    if project_root is not None:
        roots.append(Path(project_root) / "fonts")
    else:
        for parent in scene_dir.parents:
            if (parent / "project.json").is_file():
                roots.append(parent / "fonts")
                break
    roots.append(scene_dir / "fonts")
    roots.append(BUNDLED_FONTS)
    out: list[Path] = []
    for r in roots:
        if r.is_dir() and r not in out:
            out.append(r)
    return out


def _scene_file(scene: Scene, scene_dir: Path, scene_path: Path | None) -> tuple[Path, Path | None]:
    """A scene JSON inside `scene_dir` (`aes` resolves assets relative to it), written to a
    unique temp name unless the caller already has one. Returns (path, temp_to_delete|None)."""
    if scene_path is not None:
        return Path(scene_path), None
    tmp = Path(scene_dir) / f".aes_scene_{uuid.uuid4().hex}.json"
    tmp.write_text(dump(scene), encoding="utf-8")
    return tmp, tmp


def _run(bin: Path, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([str(bin), *args], capture_output=True, text=True)


def _diagnostics_error(stdout: str, stderr: str) -> RenderError:
    """Exit 1: `aes` printed a diagnostics JSON (array or JSONL event); keep the first code."""
    text = stdout.strip()
    try:
        found = json.loads(text)
        if isinstance(found, dict):
            found = found.get("diagnostics", [])
        first = next((d for d in found if d.get("severity") == "error"), found[0] if found else None)
        if first:
            return RenderError(f"aes_scene_error: {first.get('code')}: {first.get('message')}")
    except (ValueError, IndexError, TypeError):
        pass
    return RenderError(f"aes_failed: {(stderr or stdout).strip()[:300] or 'aes exited 1'}")


def _pick_args(frames: list[int]) -> list[str]:
    """`--frame F`, or `--frames A..B+1` (exclusive end) covering exactly a contiguous run."""
    if len(frames) == 1:
        return ["--frame", str(frames[0])]
    return ["--frames", f"{frames[0]}..{frames[-1] + 1}"]


def inspect_bboxes(scene: Scene, scene_dir: Path, frames: list[int] | None = None, *,
                   aes_bin: Path | str | None = None, scene_path: Path | None = None) -> dict[str, list[list[float]]]:
    """Element bboxes per frame (Chromium `__bbox` form: `[l, t, r, b]`, null → `[0, 0, 0, 0]`),
    one entry per requested frame in the requested order."""
    bin = find_aes_bin(aes_bin)
    ids = [e.id for e in scene.elements]
    wanted = _checked_frames(scene, frames)
    if not wanted:
        return {i: [] for i in ids}
    contiguous = wanted == list(range(wanted[0], wanted[0] + len(wanted)))
    pick = _pick_args(wanted) if contiguous else ["--frames", f"{min(wanted)}..{max(wanted) + 1}"]
    path, tmp = _scene_file(scene, Path(scene_dir), scene_path)
    try:
        proc = _run(bin, ["inspect", str(path), *pick])
        if proc.returncode == 1:
            raise _diagnostics_error(proc.stdout, proc.stderr)
        if proc.returncode != 0:
            raise RenderError(f"aes_failed: {proc.stderr.strip()[:300] or f'aes exited {proc.returncode}'}")
        out = json.loads(proc.stdout)
        by_frame = {int(a["frame"]): a["elements"] for a in out["at"]}
        boxes: dict[str, list[list[float]]] = {i: [] for i in ids}
        for f in wanted:
            els = by_frame.get(f, {})
            for i in ids:
                b = els.get(i, {}).get("bbox")
                boxes[i].append([float(v) for v in b] if b else [0.0, 0.0, 0.0, 0.0])
        return boxes
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _checked_frames(scene: Scene, frames: list[int] | None) -> list[int]:
    """`frames` (all of them when None), or a RenderError naming the first out-of-range frame."""
    frames = list(range(scene.frames)) if frames is None else list(frames)
    for f in frames:
        if not 0 <= f < scene.frames:
            raise RenderError(f"aes_failed: frame {f} out of range 0..{scene.frames}")
    return frames


def _runs(frames: list[int]) -> list[tuple[int, int]]:
    """Maximal contiguous-ascending (position range, frame range) pairs of the frame list."""
    runs = []
    pos = 0
    while pos < len(frames):
        end = pos
        while end + 1 < len(frames) and frames[end + 1] == frames[end] + 1:
            end += 1
        runs.append((pos, end))
        pos = end + 1
    return runs


def render_aes(scene: Scene, scene_dir: Path, out_dir: Path, frames: list[int] | None = None, *,
               mp4: bool = False, probe: bool = True, project_root: Path | None = None,
               font_dirs: Sequence[Path] | None = None, spp: int | None = None, nvenc: bool = False,
               aes_bin: Path | str | None = None, scene_path: Path | None = None) -> RenderResult:
    """`renderer.render` with `backend="aes"`: PNGs named `f_{i:05d}.png` by position in
    `frames` (as the Chromium backend names them), `render.json`, and optional mp4/probe."""
    bin = find_aes_bin(aes_bin)
    out_dir, scene_dir = Path(out_dir), Path(scene_dir)
    frames = _checked_frames(scene, frames)   # before the rmtree: a bad frame must not destroy an existing out_dir
    frames_dir = out_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    fonts = [Path(f) for f in font_dirs] if font_dirs is not None else default_font_dirs(scene_dir, project_root)
    diagnostics: list[dict] = []
    path, tmp = _scene_file(scene, scene_dir, scene_path)
    staging = out_dir / ".aes_frames"
    try:
        if frames:
            staging.mkdir(parents=True, exist_ok=True)
            for pos, end in _runs(frames):
                run = frames[pos:end + 1]
                cmd = ["render", str(path)]
                cmd += [part for f in fonts for part in ("--fonts", str(f))]
                if spp is not None:
                    cmd += ["--spp", str(spp)]
                # shortcut: nvenc only reaches aes's own mp4 encoder, which write_mp4 replaces; pass it there if mp4 encoding is ever delegated
                cmd += ["--out", str(staging), "--json", *_pick_args(run)]
                proc = _run(bin, cmd)
                events = _jsonl(proc.stdout)
                diagnostics += _diagnostics_of(events)
                if proc.returncode == 1:
                    raise _diagnostics_error(proc.stdout, proc.stderr)
                if proc.returncode != 0:
                    raise RenderError(f"aes_failed: {proc.stderr.strip()[:300] or f'aes exited {proc.returncode}'}")
                if not any(e.get("event") == "done" for e in events):
                    raise RenderError(f"aes_failed: render ended without a done event")
                for i, f in zip(range(pos, end + 1), run):
                    os.replace(staging / f"f_{f:05d}.png", frames_dir / f"f_{i:05d}.png")
        hashes = [frame_hash((frames_dir / f"f_{i:05d}.png").read_bytes()) for i in range(len(frames))]
        bboxes = ({i: [] for i in (e.id for e in scene.elements)} if not (probe and frames) else
                  inspect_bboxes(scene, scene_dir, frames, aes_bin=aes_bin, scene_path=path))
        result = RenderResult(frames_dir=frames_dir, frames=frames, hashes=hashes, bboxes=bboxes)
        result.diagnostics = diagnostics   # warnings (COMP004–COMP006) and notices; undeclared, so render.json keeps its shape
        if mp4:
            result.mp4 = write_mp4(frames_dir, scene.fps, out_dir / "render.mp4")
        (out_dir / "render.json").write_text(json.dumps({**asdict(result), "frames_dir": str(frames_dir),
                                                        "mp4": str(result.mp4) if result.mp4 else None}, indent=2))
        return result
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)


def _jsonl(stdout: str) -> list[dict]:
    out = []
    for line in stdout.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def _diagnostics_of(events: list[dict]) -> list[dict]:
    return [d for e in events if e.get("event") == "diagnostics" for d in e.get("diagnostics", [])]


def compile_aes(program_path: Path, *, aes_bin: Path | str | None = None,
                bases: dict[str, Path] | None = None) -> tuple[dict | None, list[dict]]:
    """Compile an `aes` Python program (`ae.scene(...)` or `ae.comp(...)`) via `aes compile`.

    Returns `(ir_dict, diagnostics)`. On compile failure (exit 1), `ir_dict` is `None` and
    `diagnostics` carries the exact structured `DSL00x`/`IR00x` findings with line numbers.
    """
    bin = find_aes_bin(aes_bin)
    cmd = ["compile", str(Path(program_path))]
    for name, base_path in (bases or {}).items():
        cmd += ["--base", f"{name}={base_path}"]
    proc = _run(bin, cmd)
    text = (proc.stdout or "").strip()
    if proc.returncode == 0:
        try:
            return json.loads(text), []
        except ValueError as exc:
            raise RenderError(f"aes_compile_bad_json: {exc}") from exc
    if proc.returncode == 1:
        try:
            found = json.loads(text)
            if isinstance(found, list):
                return None, found
            if isinstance(found, dict) and isinstance(found.get("diagnostics"), list):
                return None, found["diagnostics"]
        except ValueError:
            pass
        return None, [{"code": "DSL000", "severity": "error", "line": None,
                       "message": (proc.stderr or text).strip()[:400] or "aes compile exited 1"}]
    raise RenderError(f"aes_failed: {(proc.stderr or text).strip()[:300] or f'aes exited {proc.returncode}'}")


def inspect_aes_program(program_or_json: Path, frames: Sequence[int] | None = None, *,
                        aes_bin: Path | str | None = None) -> dict:
    """Run `aes inspect` directly on an `ae.comp` `.py` program or `keepframe.scene/{1,2,3}` JSON."""
    bin = find_aes_bin(aes_bin)
    cmd = ["inspect", str(Path(program_or_json))]
    if frames:
        f_list = [int(f) for f in frames]
        contiguous = f_list == list(range(f_list[0], f_list[0] + len(f_list)))
        cmd += _pick_args(f_list) if contiguous else ["--frames", f"{min(f_list)}..{max(f_list) + 1}"]
    proc = _run(bin, cmd)
    if proc.returncode == 1:
        raise _diagnostics_error(proc.stdout, proc.stderr)
    if proc.returncode != 0:
        raise RenderError(f"aes_failed: {(proc.stderr or proc.stdout).strip()[:300] or f'aes exited {proc.returncode}'}")
    return json.loads(proc.stdout)


def render_aes_program(program_or_json: Path, out_path: Path, *,
                       frames: Sequence[int] | None = None,
                       font_dirs: Sequence[Path] | None = None,
                       spp: int | None = None,
                       samples: int | None = None,
                       shutter: float | None = None,
                       nvenc: bool = False,
                       aes_bin: Path | str | None = None) -> dict:
    """Render an `ae.comp` `.py` program or `keepframe.scene/{1,2,3}` JSON directly via `aes render`.

    `out_path` may be a `.mp4`/`.mov`, a single `.png` (when 1 frame is requested), or a folder.
    Returns `{"out": str, "events": [...], "diagnostics": [...], "done": {...}}`.
    """
    bin = find_aes_bin(aes_bin)
    src = Path(program_or_json)
    out = Path(out_path)
    if out.suffix.lower() in (".mp4", ".mov", ".png"):
        out.parent.mkdir(parents=True, exist_ok=True)
    else:
        out.mkdir(parents=True, exist_ok=True)
    fonts = [Path(f) for f in font_dirs] if font_dirs is not None else default_font_dirs(src.parent)
    cmd = ["render", str(src)]
    cmd += [part for f in fonts for part in ("--fonts", str(f))]
    if spp is not None:
        cmd += ["--spp", str(spp)]
    if samples is not None:
        cmd += ["--samples", str(samples)]
    if shutter is not None:
        cmd += ["--shutter", str(shutter)]
    if nvenc and out.suffix.lower() == ".mp4":
        cmd.append("--nvenc")
    if frames is not None and len(frames) > 0:
        f_list = [int(f) for f in frames]
        contiguous = f_list == list(range(f_list[0], f_list[0] + len(f_list)))
        cmd += _pick_args(f_list) if contiguous else ["--frames", f"{min(f_list)}..{max(f_list) + 1}"]
    cmd += ["--out", str(out), "--json"]
    proc = _run(bin, cmd)
    events = _jsonl(proc.stdout)
    diagnostics = _diagnostics_of(events)
    if proc.returncode == 1:
        raise _diagnostics_error(proc.stdout, proc.stderr)
    if proc.returncode != 0:
        raise RenderError(f"aes_failed: {(proc.stderr or proc.stdout).strip()[:300] or f'aes exited {proc.returncode}'}")
    done_ev = next((e for e in reversed(events) if e.get("event") == "done"), None)
    if done_ev is None:
        raise RenderError("aes_failed: render ended without a done event")
    return {"out": str(out), "events": events, "diagnostics": diagnostics, "done": done_ev}
