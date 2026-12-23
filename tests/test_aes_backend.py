"""The `aes` backend: binary resolution, font roots, bbox probing, rendering, and its wiring
into `render`, `verify` and `render_frames`. Unit tests run against a fake binary; the
`real_only` ones need the actual `aes` (KEEPFRAME_AES_BIN or the local build)."""
from __future__ import annotations
import json, os, subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

import keepframe.render.aes as A
from keepframe.ir.schema import (Background, Canonical, Element, FontGuess, Gradient, GradientStop, Keyframe,
                                 Scene, Track, load_scene_json)
from keepframe.ir.tracks import PRESET_EASES, element_bbox
from keepframe.ir.store import save_scene
from keepframe.ir.synth import make_texture
from keepframe.render.renderer import RenderError, RenderResult, frame_hash, render
from keepframe.verify.verifier import verify

REAL_BIN = (os.environ.get("KEEPFRAME_AES_BIN")
            or next((c for c in (r"E:\ProjectStorage\Rust\aesthetic-plusplus\target\release\aes.exe",
                                 r"E:\ProjectStorage\Rust\aesthetic-plusplus\target\debug\aes.exe",
                                 "/home/singlerr/aesthetic++/target/debug/aes") if Path(c).is_file()),
                    "/home/singlerr/aesthetic++/target/debug/aes"))
real_only = pytest.mark.skipif(not (Path(REAL_BIN).is_file() and os.access(REAL_BIN, os.X_OK)),
                               reason="aes binary not available")


def tiny_scene(tmp: Path, frames: int = 12) -> Scene:
    """Two sprites; e2 only shows from frame 4, so early frames probe as null."""
    make_texture(tmp / "assets" / "e1.png", "rect", 50, 30, (255, 0, 0))
    make_texture(tmp / "assets" / "e2.png", "ellipse", 40, 40, (0, 200, 60))
    e1 = Element(id="e1", kind="sprite", visible=(0, frames - 1),
                 canonical=Canonical(width=50, height=30, texture="assets/e1.png"),
                 tracks={"x": Track(keys=[Keyframe(t=0, v=100.0)]), "y": Track(keys=[Keyframe(t=0, v=80.0)])},
                 z=Track(keys=[Keyframe(t=0, v=1)]))
    e2 = Element(id="e2", kind="sprite", visible=(3, frames - 1),
                 canonical=Canonical(width=40, height=40, texture="assets/e2.png"),
                 tracks={"x": Track(keys=[Keyframe(t=0, v=200.0)]), "y": Track(keys=[Keyframe(t=0, v=60.0)])},
                 z=Track(keys=[Keyframe(t=0, v=2)]))
    return Scene(id="tiny", size=(320, 180), fps=30.0, frames=frames,
                 background=Background(kind="color", value="#101418"), elements=[e1, e2])


class FakeAes:
    """Stands in for the binary at `keepframe.render.aes._run`: canned bboxes (null outside the
    element's visible range), PNGs whose pixels encode the frame, JSONL events on stdout."""

    def __init__(self, monkeypatch, exit_code=0, stderr="", warn_codes=(), omit_done=False, stdout_override=None):
        self.calls: list[list[str]] = []
        self.exit_code, self.stderr = exit_code, stderr
        self.warn_codes, self.omit_done, self.stdout_override = list(warn_codes), omit_done, stdout_override
        monkeypatch.setattr(A, "_run", self)
        monkeypatch.setattr(A, "find_aes_bin", lambda bin=None: Path("/fake/aes"))

    def __call__(self, bin, args):
        self.calls.append([str(bin), *map(str, args)])
        scene = load_scene_json(Path(args[1]).read_text())
        pick = self._pick(args)
        if args[0] == "inspect":
            stdout = self.stdout_override if self.stdout_override is not None else json.dumps({
                "fps": scene.fps, "size": list(scene.size), "frames": scene.frames,
                "duration": scene.frames / scene.fps, "diagnostics": [],
                "at": [{"frame": f, "time": f / scene.fps, "elements": {
                    el.id: {"bbox": self._bbox(el, f) if el.visible[0] <= f <= el.visible[1] else None,
                            "opacity": 1.0} for el in scene.elements}} for f in pick]})
            return subprocess.CompletedProcess(args, self.exit_code, stdout=stdout, stderr=self.stderr)
        out = Path(args[args.index("--out") + 1])
        if self.stdout_override is not None:
            return subprocess.CompletedProcess(args, self.exit_code, stdout=self.stdout_override, stderr=self.stderr)
        for f in pick:
            ok, png = cv2.imencode(".png", np.full((4, 6, 3), (f * 7) % 256, np.uint8))
            assert ok
            (out / f"f_{f:05d}.png").write_bytes(png.tobytes())
        lines = ([{"event": "diagnostics", "diagnostics": [
            {"code": c, "severity": "warning", "message": f"{c} from the fake", "at": None} for c in self.warn_codes]}]
            if self.warn_codes else [])
        lines += [{"event": "frame", "frame": int(f), "done": i + 1, "total": len(pick)} for i, f in enumerate(pick)]
        if not self.omit_done:
            lines.append({"event": "done", "out": str(out)})
        return subprocess.CompletedProcess(args, self.exit_code,
                                           stdout="".join(json.dumps(l) + "\n" for l in lines), stderr=self.stderr)

    @staticmethod
    def _pick(args) -> list[int]:
        if "--frame" in args:
            return [int(args[args.index("--frame") + 1])]
        a, b = args[args.index("--frames") + 1].split("..")
        return list(range(int(a), int(b)))

    @staticmethod
    def _bbox(el: Element, f: float) -> list[float]:
        return [float(f), 10.0, float(f) + el.canonical.width, 10.0 + el.canonical.height]


# --- binary resolution ---------------------------------------------------------------------------


def test_find_aes_bin_arg_env_and_path(tmp_path, monkeypatch):
    bin = tmp_path / "aesbin"; bin.write_bytes(b""); bin.chmod(0o755)
    monkeypatch.delenv("KEEPFRAME_AES_BIN", raising=False)
    assert A.find_aes_bin(bin) == bin
    other = tmp_path / "other"; other.write_bytes(b""); other.chmod(0o755)
    monkeypatch.setenv("KEEPFRAME_AES_BIN", str(other))
    assert A.find_aes_bin() == other
    monkeypatch.delenv("KEEPFRAME_AES_BIN")
    monkeypatch.setattr(A.shutil, "which", lambda n: str(bin))
    assert A.find_aes_bin() == bin


def test_find_aes_bin_missing(monkeypatch):
    monkeypatch.delenv("KEEPFRAME_AES_BIN", raising=False)
    monkeypatch.setattr(A.shutil, "which", lambda n: None)
    with pytest.raises(RenderError) as e:
        A.find_aes_bin()
    assert "aes_not_found" in str(e.value)
    assert not A.is_aes_available()


def test_is_aes_available_true(tmp_path, monkeypatch):
    bin = tmp_path / "aesbin"; bin.write_bytes(b""); bin.chmod(0o755)
    monkeypatch.delenv("KEEPFRAME_AES_BIN", raising=False)
    assert A.is_aes_available(bin)


# --- font roots ----------------------------------------------------------------------------------


def test_default_font_dirs_priority(tmp_path, monkeypatch):
    proj = tmp_path / "proj"; (proj / "fonts").mkdir(parents=True); (proj / "project.json").write_text("{}")
    scene_dir = proj / "scenes" / "s1"; scene_dir.mkdir(parents=True)
    extra = tmp_path / "extra"; extra.mkdir()
    (tmp_path / "fonts").mkdir()
    monkeypatch.setattr(A, "BUNDLED_FONTS", tmp_path / "bundled")
    got = A.default_font_dirs(scene_dir, extra_fonts=[extra, tmp_path / "gone"])
    assert got == [extra, proj / "fonts"]          # missing dirs skipped, project fonts inferred from project.json
    assert A.default_font_dirs(scene_dir, project_root=tmp_path, extra_fonts=None) == [tmp_path / "fonts"]


def test_default_font_dirs_scene_local_and_bundled(tmp_path, monkeypatch):
    scene_dir = tmp_path / "alone"; (scene_dir / "fonts").mkdir(parents=True)
    bundled = tmp_path / "bundled"; bundled.mkdir()
    monkeypatch.setattr(A, "BUNDLED_FONTS", bundled)
    assert A.default_font_dirs(scene_dir) == [scene_dir / "fonts", bundled]


# --- inspect_bboxes ------------------------------------------------------------------------------


def test_inspect_bboxes_passthrough_and_null(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    boxes = A.inspect_bboxes(scene, tmp_path / "s", frames=[2, 6])
    assert fake.calls[0][1:] == ["inspect", fake.calls[0][2], "--frames", "2..7"]   # exclusive end
    assert boxes["e1"] == [[2.0, 10.0, 52.0, 40.0], [6.0, 10.0, 56.0, 40.0]]         # [l, t, r, b] untouched
    assert boxes["e2"][0] == [0.0, 0.0, 0.0, 0.0]                                   # hidden: null becomes zeros
    assert boxes["e2"][1] == [6.0, 10.0, 46.0, 50.0]
    assert not list((tmp_path / "s").glob(".aes_scene*"))                            # temp scene cleaned up


def test_inspect_bboxes_single_frame_uses_frame_flag(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    A.inspect_bboxes(scene, tmp_path / "s", frames=[5])
    assert fake.calls[0][-2:] == ["--frame", "5"]


def test_inspect_bboxes_sparse_shuffled_frames(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    boxes = A.inspect_bboxes(scene, tmp_path / "s", frames=[10, 0, 5])
    assert fake.calls[0][-2:] == ["--frames", "0..11"]                              # one call, whole span
    assert boxes["e1"] == [[10.0, 10.0, 60.0, 40.0], [0.0, 10.0, 50.0, 40.0], [5.0, 10.0, 55.0, 40.0]]


def test_inspect_bboxes_all_frames_without_frames(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    boxes = A.inspect_bboxes(scene, tmp_path / "s")
    assert fake.calls[0][-2:] == ["--frames", "0..12"]
    assert len(boxes["e1"]) == scene.frames == 12


def test_inspect_bboxes_scene_error_and_io_error(tmp_path, monkeypatch):
    diag = json.dumps([{"code": "COMP001", "severity": "error", "message": "the schema is wrong"}])
    FakeAes(monkeypatch, exit_code=1, stdout_override=diag)
    scene = tiny_scene(tmp_path / "s")
    with pytest.raises(RenderError, match="COMP001"):
        A.inspect_bboxes(scene, tmp_path / "s", frames=[0])
    FakeAes(monkeypatch, exit_code=2, stderr="scene.json: no such file")
    with pytest.raises(RenderError, match="aes_failed"):
        A.inspect_bboxes(scene, tmp_path / "s", frames=[0])


def test_inspect_bboxes_rejects_out_of_range_frames(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    for bad in ([12], [3, -1], [0, 99]):
        with pytest.raises(RenderError, match=f"frame (12|-1|99) out of range 0..{scene.frames}"):
            A.inspect_bboxes(scene, tmp_path / "s", frames=bad)
    assert fake.calls == []                                    # rejected before any aes run


# --- render_aes ----------------------------------------------------------------------------------


def test_render_aes_full_scene_and_render_json(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    res = A.render_aes(scene, tmp_path / "s", tmp_path / "out")
    assert fake.calls[0][-2:] == ["--frames", "0..12"]
    names = sorted(p.name for p in res.frames_dir.glob("f_*.png"))
    assert names == [f"f_{i:05d}.png" for i in range(scene.frames)]                  # renderer.py naming parity
    assert res.frames == list(range(scene.frames))
    assert res.hashes == [frame_hash((res.frames_dir / f"f_{i:05d}.png").read_bytes()) for i in range(scene.frames)]
    saved = json.loads((tmp_path / "out" / "render.json").read_text())
    assert saved["hashes"] == res.hashes and saved["frames"] == res.frames
    assert not list((tmp_path / "s").glob(".aes_scene*")) and not (tmp_path / "out" / ".aes_frames").exists()


def test_render_aes_contiguous_slice_renumbers_from_zero(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    res = A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[5, 6, 7])
    assert fake.calls[0][-2:] == ["--frames", "5..8"]
    pixel = lambda i: int(cv2.imread(str(res.frames_dir / f"f_{i:05d}.png"))[0, 0, 0])
    assert [pixel(i) for i in range(3)] == [(f * 7) % 256 for f in (5, 6, 7)]        # position-named, frame-numbered content


def test_render_aes_sparse_shuffled_frames(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    res = A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[10, 0, 5], probe=False)
    picks = [c[-2:] for c in fake.calls]
    assert picks == [["--frame", "10"], ["--frame", "0"], ["--frame", "5"]]          # coalesced into per-frame runs
    pixel = lambda i: int(cv2.imread(str(res.frames_dir / f"f_{i:05d}.png"))[0, 0, 0])
    assert [pixel(i) for i in range(3)] == [(f * 7) % 256 for f in (10, 0, 5)]      # requested order kept


def test_render_aes_mixed_runs(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[0, 1, 5, 6, 2], probe=False)
    assert [c[-2:] for c in fake.calls] == [["--frames", "0..2"], ["--frames", "5..7"], ["--frame", "2"]]
    assert sorted(p.name for p in (tmp_path / "out" / "frames").glob("f_*.png")) == \
        [f"f_{i:05d}.png" for i in range(5)]


def test_render_aes_probe_and_no_probe(tmp_path, monkeypatch):
    scene = tiny_scene(tmp_path / "s")
    fake = FakeAes(monkeypatch)
    res = A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[2, 3], probe=True)
    assert [c[1] for c in fake.calls] == ["render", "inspect"]
    assert res.bboxes["e2"] == [[0.0, 0.0, 0.0, 0.0], [3.0, 10.0, 43.0, 50.0]]     # null at 2, live at 3
    fake = FakeAes(monkeypatch)
    res = A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[2, 3], probe=False)
    assert [c[1] for c in fake.calls] == ["render"]
    assert res.bboxes == {"e1": [], "e2": []}


def test_render_aes_mp4_path_matches_renderer(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(A, "write_mp4", lambda frames_dir, fps, out: seen.append((frames_dir, fps, out)) or out)
    monkeypatch.setattr(A, "find_aes_bin", lambda bin=None: Path("/fake/aes"))
    FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    res = A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[0, 1], mp4=True, probe=False)
    assert seen == [(tmp_path / "out" / "frames", scene.fps, tmp_path / "out" / "render.mp4")]
    assert res.mp4 == tmp_path / "out" / "render.mp4"
    assert json.loads((tmp_path / "out" / "render.json").read_text())["mp4"] == str(res.mp4)


def test_render_aes_keeps_warnings_and_requires_done(tmp_path, monkeypatch):
    scene = tiny_scene(tmp_path / "s")
    fake = FakeAes(monkeypatch, warn_codes=["COMP004", "COMP006"])
    res = A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[0], probe=False)
    assert [d["code"] for d in res.diagnostics] == ["COMP004", "COMP006"]           # exit 0 with warnings
    FakeAes(monkeypatch, omit_done=True)
    with pytest.raises(RenderError, match="aes_failed"):
        A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[0], probe=False)
    assert not list((tmp_path / "s").glob(".aes_scene*"))                           # cleaned up on failure too


def test_render_aes_error_paths(tmp_path, monkeypatch):
    scene = tiny_scene(tmp_path / "s")
    diag = json.dumps({"event": "diagnostics", "diagnostics": [
        {"code": "COMP002", "severity": "error", "message": "assets/gone.png missing"}]})
    FakeAes(monkeypatch, exit_code=1, stdout_override=diag)
    with pytest.raises(RenderError, match="COMP002"):
        A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[0], probe=False)
    FakeAes(monkeypatch, exit_code=2, stderr="ffmpeg not found")
    with pytest.raises(RenderError, match="aes_failed"):
        A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[0], probe=False)
    assert not list((tmp_path / "s").glob(".aes_scene*"))


def test_render_aes_font_dirs_passed_in_order(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    fonts = [tmp_path / "f1", tmp_path / "f2"]
    A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[0], probe=False, font_dirs=fonts)
    call = fake.calls[0]
    assert [call[i + 1] for i, c in enumerate(call) if c == "--fonts"] == [str(f) for f in fonts]


def test_render_aes_empty_frames(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    res = A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[], probe=True)
    assert fake.calls == [] and res.frames == [] and res.hashes == [] and res.bboxes == {"e1": [], "e2": []}


def test_render_aes_rejects_out_of_range_frames(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    with pytest.raises(RenderError, match=f"frame 12 out of range 0..{scene.frames}"):
        A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[11, 12])
    with pytest.raises(RenderError, match="frame -1 out of range"):
        A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[-1])
    assert fake.calls == [] and not (tmp_path / "out").exists()   # rejected before aes runs or out_dir is touched


def test_render_aes_scene_path_reused_without_temp(tmp_path, monkeypatch):
    fake = FakeAes(monkeypatch)
    scene = tiny_scene(tmp_path / "s")
    sp = tmp_path / "s" / "scene.json"; sp.write_text(json.dumps(scene.model_dump(by_alias=True)))
    A.render_aes(scene, tmp_path / "s", tmp_path / "out", frames=[0], probe=False, scene_path=sp)
    assert Path(fake.calls[0][2]) == sp
    assert sp.exists()                                                              # an existing scene file is left alone


# --- verify wiring -------------------------------------------------------------------------------


def good_probes(scene: Scene, frames, shift: float = 0.0) -> dict[str, list[list[float]]]:
    return {el.id: [[v + shift for v in element_bbox(el, f, scene.size)] for f in frames] for el in scene.elements}


def test_verify_probe_backend_aes_pass_and_fail(tmp_path, monkeypatch):
    import keepframe.verify.verifier as V
    scene = tiny_scene(tmp_path / "s")
    frames = list(range(scene.frames))
    monkeypatch.setattr(V, "inspect_bboxes", lambda *a, **k: good_probes(scene, frames))
    rep = verify(scene, tmp_path / "s", probe_backend="aes")
    assert rep.passed and rep.layer_probe_complete and rep.layer_max_err_px <= 2.0
    monkeypatch.setattr(V, "inspect_bboxes", lambda *a, **k: good_probes(scene, frames, shift=12.0))
    rep = verify(scene, tmp_path / "s", probe_backend="aes")
    assert not rep.passed and rep.layer_errors and rep.layer_max_err_px > 10.0


def test_verify_probe_backend_env_and_fail_soft(tmp_path, monkeypatch):
    import keepframe.verify.verifier as V
    scene = tiny_scene(tmp_path / "s")
    monkeypatch.setattr(V, "inspect_bboxes",
                       lambda *a, **k: (_ for _ in ()).throw(RenderError("aes_not_found: nowhere")))
    monkeypatch.setenv("KEEPFRAME_VERIFY_PROBE", "aes")
    rep = verify(scene, tmp_path / "s")
    assert not rep.passed and not rep.layer_probe_complete
    assert any("layer probe failed" in m for m in rep.messages)                     # fail-soft: a diagnostic, not a crash
    monkeypatch.setattr(V, "inspect_bboxes", lambda *a, **k: good_probes(scene, list(range(scene.frames))))
    rep = verify(scene, tmp_path / "s", probe_backend="none")                      # explicit none beats the env var
    assert not rep.layer_probe_complete
    monkeypatch.delenv("KEEPFRAME_VERIFY_PROBE")
    rep = verify(scene, tmp_path / "s")                                             # default: the aes probe runs
    assert rep.passed and rep.layer_probe_complete


# --- renderer + synth wiring ---------------------------------------------------------------------


def test_render_backend_is_aes_only(tmp_path, monkeypatch):
    scene = tiny_scene(tmp_path / "s")
    sentinel = RenderResult(frames_dir=tmp_path, frames=[], hashes=[], bboxes={})
    seen = []
    monkeypatch.setattr(A, "render_aes",
                        lambda sc, sd, out, frames, **kw: seen.append((sc, sd, out, frames, kw)) or sentinel)
    got = render(tmp_path / "h.html", scene, tmp_path / "o", frames=[1], backend="aes", scene_dir=tmp_path / "s")
    assert got is sentinel and seen[0][:4] == (scene, tmp_path / "s", tmp_path / "o", [1])
    render(None, scene, tmp_path / "o", backend="aes", scene_dir=tmp_path / "s")     # no HTML needed for aes
    render(tmp_path / "h.html", scene, tmp_path / "o", backend="auto", scene_dir=tmp_path / "s")   # auto -> aes
    monkeypatch.setenv("KEEPFRAME_RENDER_BACKEND", "aes")
    render(tmp_path / "h.html", scene, tmp_path / "o", scene_dir=tmp_path / "s")     # env var routes
    assert len(seen) == 4
    monkeypatch.delenv("KEEPFRAME_RENDER_BACKEND")
    with pytest.raises(RenderError, match="render_backend_unsupported"):
        render(tmp_path / "h.html", scene, tmp_path / "o", backend="browser")
    monkeypatch.setenv("KEEPFRAME_RENDER_BACKEND", "browser")
    with pytest.raises(RenderError, match="render_backend_unsupported"):
        render(tmp_path / "h.html", scene, tmp_path / "o")


def test_render_backend_aes_without_scene_dir_or_html_raises(tmp_path):
    scene = tiny_scene(tmp_path / "s")
    with pytest.raises(RenderError, match="aes_failed: scene_dir or html path is required"):
        render(None, scene, tmp_path / "o", backend="aes")


def test_cli_render_env_backend_aes_skips_composition_html(tmp_path, monkeypatch):
    from keepframe.cli import main
    fake = FakeAes(monkeypatch)
    monkeypatch.setenv("KEEPFRAME_RENDER_BACKEND", "aes")
    scene = tiny_scene(tmp_path / "s")
    sp = tmp_path / "s" / "scene.json"; save_scene(scene, sp)
    assert main(["render", "--scene", str(sp), "--out", str(tmp_path / "out")]) == 0
    assert fake.calls and fake.calls[0][1] == "render"                             # rendered via aes
    assert not (tmp_path / "out" / "composition.html").exists()                     # no stray compose output


def test_render_frames_aes_renderer(tmp_path, monkeypatch):
    scene = tiny_scene(tmp_path / "s")
    ok, png = cv2.imencode(".png", np.full((4, 6, 3), 90, np.uint8))
    (tmp_path / "f").mkdir()
    (tmp_path / "f" / "f_00000.png").write_bytes(png.tobytes())
    (tmp_path / "f" / "f_00001.png").write_bytes(png.tobytes())
    monkeypatch.setattr(A, "render_aes",
                        lambda sc, root, out, frames, **kw: RenderResult(frames_dir=tmp_path / "f", frames=list(frames),
                                                                        hashes=["", ""], bboxes={}))
    from keepframe.ir.synth import render_frames
    got = render_frames(scene, tmp_path / "s", [3, 4], renderer="aes")
    assert len(got) == 2 and got[0].shape == (4, 6, 3) and float(got[0].max()) == 90.0


# --- real binary ---------------------------------------------------------------------------------


def motion_scene(root: Path) -> Scene:
    """Sprites on eased tracks (bezier eases the browser feeds CustomEase), a Latin title, a
    Korean subtitle and a gradient plate."""
    make_texture(root / "assets" / "s1.png", "rect", 60, 40, (255, 209, 102))
    s1 = Element(id="s1", kind="sprite", role="secondary", visible=(0, 11),
                 canonical=Canonical(width=60, height=40, texture="assets/s1.png"),
                 tracks={"x": Track(keys=[Keyframe(t=0, v=20.0, ease=PRESET_EASES["out_cubic"]),
                                          Keyframe(t=11, v=240.0)]),
                         "y": Track(keys=[Keyframe(t=0, v=90.0)]),
                         "rot": Track(keys=[Keyframe(t=0, v=0.0), Keyframe(t=11, v=90.0)])},
                 z=Track(keys=[Keyframe(t=0, v=2)]))
    t1 = Element(id="t1", kind="text", role="text", visible=(2, 11),
                canonical=Canonical(width=220, height=60, text="Summer Sale", color="#ffffff",
                                    font=FontGuess(family_guess="Poppins", weight=700, size_px=44)),
                tracks={"x": Track(keys=[Keyframe(t=0, v=50.0)]), "y": Track(keys=[Keyframe(t=0, v=40.0)]),
                        "opacity": Track(keys=[Keyframe(t=2, v=0.0, ease=PRESET_EASES["out_quad"]),
                                               Keyframe(t=6, v=1.0)])},
                z=Track(keys=[Keyframe(t=0, v=5)]))
    t2 = Element(id="t2", kind="text", role="text", visible=(0, 11),
                canonical=Canonical(width=150, height=36, text="안녕하세요", color="#ffd166",
                                    font=FontGuess(family_guess="Poppins", weight=400, size_px=28)),
                tracks={"x": Track(keys=[Keyframe(t=0, v=40.0)]), "y": Track(keys=[Keyframe(t=0, v=130.0)])},
                z=Track(keys=[Keyframe(t=0, v=6)]))
    return Scene(id="aesreal", size=(320, 180), fps=30.0, frames=12,
                 background=Background(kind="gradient", gradient=Gradient(
                     kind="linear", angle=120.0,
                     stops=[GradientStop(offset=0.0, color="#141e30"), GradientStop(offset=1.0, color="#243b55")])),
                 elements=[s1, t1, t2])


@real_only
def test_real_inspect_matches_element_bbox_and_verify_passes(tmp_path):
    scene = motion_scene(tmp_path)
    frames = [0, 3, 7, 11]
    boxes = A.inspect_bboxes(scene, tmp_path, frames=frames, aes_bin=REAL_BIN)
    for el in scene.elements:
        for i, f in enumerate(frames):
            if el.visible[0] <= f <= el.visible[1]:
                err = np.abs(np.array(element_bbox(el, f, scene.size)) - np.array(boxes[el.id][i])).max()
                assert err <= 0.05, (el.id, f, err)
            else:
                assert boxes[el.id][i] == [0.0, 0.0, 0.0, 0.0]
    rep = verify(scene, tmp_path, probe_backend="aes", aes_bin=REAL_BIN)
    assert rep.passed and rep.layer_probe_complete, rep.messages + [str(rep.layer_errors)]
    assert rep.layer_max_err_px <= 2.0


@real_only
def test_real_render_aes_deterministic(tmp_path):
    scene = motion_scene(tmp_path)
    a = A.render_aes(scene, tmp_path, tmp_path / "a", frames=[0, 2, 4], probe=True, aes_bin=REAL_BIN)
    b = A.render_aes(scene, tmp_path, tmp_path / "b", frames=[0, 2, 4], probe=True, aes_bin=REAL_BIN)
    assert a.hashes == b.hashes and len(a.hashes) == 3
    for i in range(3):
        img = cv2.imread(str(a.frames_dir / f"f_{i:05d}.png"), cv2.IMREAD_COLOR)
        assert img.shape == (180, 320, 3)
    saved = json.loads((tmp_path / "a" / "render.json").read_text())
    assert saved["hashes"] == a.hashes and saved["frames"] == [0, 2, 4]
    assert all(len(v) == 3 for v in a.bboxes.values())
    assert not list(tmp_path.glob(".aes_scene*"))


@pytest.mark.browser
@real_only
def test_real_chromium_vs_aes_parity(tmp_path):
    from keepframe.compose.composer import compose
    from keepframe.render.page import render_page
    from keepframe.render.renderer import load_frame
    scene = motion_scene(tmp_path)
    frames = [0, 2, 4]
    rb = render_page(compose(scene, tmp_path, tmp_path / "c.html"), scene, tmp_path / "rb", frames=frames, probe=True)
    ra = A.render_aes(scene, tmp_path, tmp_path / "ra", frames=frames, probe=True, aes_bin=REAL_BIN)
    l1s, worst = [], 0.0
    for i, f in enumerate(frames):
        a, b = (load_frame(rb.frames_dir / f"f_{i:05d}.png") * 255,
                load_frame(ra.frames_dir / f"f_{i:05d}.png") * 255)
        l1 = float(np.abs(a - b).mean())
        l1s.append(l1)
        assert l1 < 3.0, (f, l1)                                   # measured ~0.4 on this scene
    for el in scene.elements:
        for i, f in enumerate(frames):
            if el.visible[0] <= f <= el.visible[1]:
                worst = max(worst, float(np.abs(np.array(rb.bboxes[el.id][i]) - np.array(ra.bboxes[el.id][i])).max()))
    print(f"\nparity: mean L1 per frame {[round(v, 3) for v in l1s]}, max bbox diff {worst:.3f} px")
    assert worst <= 2.0
