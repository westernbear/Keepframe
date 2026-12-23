"""Shared test helpers: server/client plumbing and scene builders that several test
files used to import from each other. Import from here instead of cross-test imports."""
from __future__ import annotations

import http.client
import io
import json
import struct
import threading
import time
import zlib
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cv2
import numpy as np
import pytest

from keepframe.brand.schema import Brand, LogoRef
from keepframe.ir.colour import delta_e, srgb_to_lab
from keepframe.fonts.registry import FontRegistry
from keepframe.analyze.regions import Region
import hashlib
from keepframe.web.workspace import create_project
from keepframe.ir.gradient import render_gradient
from keepframe.ir.schema import (Background, Canonical, Element, FontGuess, Gradient, GradientStop, Keyframe,
                                 Scene, Track)
from keepframe.ir.synth import render_frames
from keepframe.analyze.plate import PlateModel


def start(tmp_path, **kwargs):
    from keepframe.web.server import make_server
    srv = make_server(tmp_path, port=0, **kwargs)
    import threading
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def get(srv, path):
    url = f"http://127.0.0.1:{srv.server_address[1]}{path}"
    try:
        with urlopen(url) as r:
            return r.status, r.headers.get_content_type(), r.read()
    except HTTPError as e:
        return e.code, e.headers.get_content_type(), e.read()

def post_json(srv, path, payload, origin="same"):
    """POST JSON to a test server; origin="same" sends the server's own Origin, None omits it."""
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    headers = {"Content-Type": "application/json"}
    if origin == "same":
        headers["Origin"] = base
    elif origin is not None:
        headers["Origin"] = origin
    req = Request(base + path, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with urlopen(req) as r:
            return r.status, json.loads(r.read())
    except HTTPError as e:
        return e.code, json.loads(e.read())

INFO = {"ae_version": "25.0", "extension_version": "1.0.0", "os": "Windows", "fonts": []}

EXTENSION = {"X-Keepframe-Extension": "1.0.0", "Host": "keepframe.tailnet.ts.net:443"}

def request(server, method, path, data=None, *, headers=None, body=None, browser=False):
    headers = dict(headers or {})
    if browser:
        headers.setdefault("Origin", f"http://127.0.0.1:{server.server_address[1]}")
    if data is not None:
        body = json.dumps(data).encode()
        headers.setdefault("Content-Type", "application/json")
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        payload = response.read()
        return response.status, dict(response.getheaders()), payload
    finally:
        conn.close()

def json_request(*args, **kwargs):
    status, _, body = request(*args, **kwargs)
    return status, json.loads(body) if body else None

def _ae_state(server):
    status, value = json_request(server, "GET", "/api/ae/state?project=p1&scene=s1", browser=True)
    assert status == 200
    return value

def verify_request(server, **changes):
    return json_request(server, "POST", "/api/ae/verify", {"project": "p1", "scene": "s1", **changes},
                        browser=True)

def poll(server, headers, wait=0):
    return json_request(server, "GET", f"/api/ae/next?wait={wait}", headers=headers)

def upload_verify_frames(server, headers, job, *, skip=()):
    for frame in job["params"]["frames"]:
        if frame not in skip:
            assert json_request(server, "PUT", f'/api/ae/jobs/{job["id"]}/files/frame_{frame:04d}.png',
                                headers=headers, body=b"png")[0] == 204

def wait_verify(server, expected="done"):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        report = _ae_state(server)["verify"]
        if report["state"] == expected:
            return report
        time.sleep(0.01)
    pytest.fail(f"verification did not reach {expected}: {report}")

EASE = (0.25, 0.5, 0.75, 0.5)

def ae_track(*keys):
    return Track(keys=[Keyframe(t=k[0], v=k[1], ease=k[2] if len(k) > 2 else None) for k in keys])

def element(eid="e1", kind="sprite", *, tracks=None, z=None, visible=(2, 30), **canonical):
    return Element(id=eid, kind=kind, canonical=Canonical(width=10, height=6, **canonical),
                   visible=visible, tracks=tracks or {}, z=z or ae_track((0, 0)))

def scene(*elements, **kwargs):
    return Scene(id="stored-id", size=(320, 180), fps=30, frames=60,
                 background=kwargs.pop("background", Background(value="#AbC")),
                 elements=list(elements), **kwargs)

def png(path, width=20, height=12):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    path.parent.mkdir(parents=True, exist_ok=True)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress((b"\0" + b"\xff\0\0\xff" * width) * height))
    data += chunk(b"IEND", b"")
    path.write_bytes(data)
    return data

def triangle_glb() -> bytes:
    positions = struct.pack("<9f", -0.8, -0.7, 0, 0.8, -0.7, 0, 0, 0.8, 0)
    indices = struct.pack("<3H", 0, 1, 2) + b"\0\0"
    binary = positions + indices
    document = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(positions), "target": 34962}, {"buffer": 0, "byteOffset": len(positions), "byteLength": 6, "target": 34963}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [-0.8, -0.7, 0], "max": [0.8, 0.8, 0]}, {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"}],
    }
    encoded = json.dumps(document, separators=(",", ":")).encode("utf-8")
    encoded += b" " * (-len(encoded) % 4)
    length = 12 + 8 + len(encoded) + 8 + len(binary)
    return b"glTF" + struct.pack("<II", 2, length) + struct.pack("<II", len(encoded), 0x4E4F534A) + encoded + struct.pack("<II", len(binary), 0x004E4942) + binary

def gradient_ramp(h, w, picture=False):
    """A horizontal ramp (a linear gradient); picture=True adds a vertical blue ramp no single gradient fits."""
    ramp = np.linspace(0, 255, w, dtype=np.uint8)
    out = np.stack([np.stack([ramp, ramp[::-1], np.full(w, 80, np.uint8)], -1)] * h)
    if picture:
        out[..., 2] = np.linspace(40, 140, h, dtype=np.uint8)[:, None]
    return out

def gradient_clip(n=12, h=60, w=120, picture=False):
    frames = np.repeat(gradient_ramp(h, w, picture)[None], n, 0).copy()
    for i in range(n):
        frames[i, 20:36, 5 + i * 8: 21 + i * 8] = (255, 255, 255)   # one moving square
    return frames

def mp4_clip(path: Path, solid=True):
    w, h, n = 64, 36, 10
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    wr = cv2.VideoWriter(str(path), fourcc, 10, (w, h))
    for i in range(n):
        if solid:
            fr = np.full((h, w, 3), (20, 40, 80), np.uint8)
        else:
            fr = np.random.randint(0, 255, (h, w, 3), np.uint8)
        wr.write(fr)
    wr.release()

def matting_grad(a, b, angle=90.0):
    return Gradient(kind="linear", angle=angle, stops=[GradientStop(offset=0, color=a), GradientStop(offset=1, color=b)])

def matting_glyphs(text, rgb, scale=1.3, thick=3):
    """Straight RGBA glyphs with true anti-aliased edges (4× supersampled), even width and height."""
    s = 4
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, scale * s, thick * s)
    w, h = (tw // s + 10) // 2 * 2, ((th + base) // s + 10) // 2 * 2
    a = np.zeros((h * s, w * s), np.uint8)
    cv2.putText(a, text, (5 * s, 5 * s + th), cv2.FONT_HERSHEY_DUPLEX, scale * s, 255, thick * s, cv2.LINE_AA)
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., :3] = rgb
    rgba[..., 3] = np.rint(cv2.resize(a.astype(np.float32) / 255, (w, h), interpolation=cv2.INTER_AREA) * 255)
    return rgba

def matting_disc(d=40, rgb=(6, 214, 160), accent=(255, 209, 102), outline=None):
    s = 4
    a = np.zeros((d * s, d * s), np.uint8)
    cv2.circle(a, (d * s // 2, d * s // 2), d * s // 2 - s, 255, -1, cv2.LINE_AA)
    c = np.zeros((d * s, d * s, 3), np.uint8)
    c[:] = rgb
    cv2.circle(c, (d * s // 3, d * s // 3), d * s // 6, accent, -1, cv2.LINE_AA)
    if outline is not None:   # a rim ~2.5 px wide in its own colour, out to (beyond) the α edge
        cv2.circle(c, (d * s // 2, d * s // 2), d * s // 2 - s, outline, 5 * s, cv2.LINE_AA)
    af = a.astype(np.float32) / 255
    A = cv2.resize(af, (d, d), interpolation=cv2.INTER_AREA)
    Pm = cv2.resize(c.astype(np.float32) * af[..., None], (d, d), interpolation=cv2.INTER_AREA)
    C = np.where(A[..., None] > 1e-4, Pm / np.maximum(A, 1e-4)[..., None], 0)
    return np.dstack([C, A * 255]).round().clip(0, 255).astype(np.uint8)

def matting_scene(root, items, bg, n):
    """items: (id, rgba, tracks, z). Textures are written as BGRA PNGs under root/assets."""
    (root / "assets").mkdir(parents=True, exist_ok=True)
    els = []
    for eid, rgba, tracks, z in items:
        cv2.imwrite(str(root / "assets" / f"{eid}.png"), cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
        h, w = rgba.shape[:2]
        els.append(Element(id=eid, kind="sprite", canonical=Canonical(width=w, height=h, texture=f"assets/{eid}.png"),
                           visible=(0, n - 1), tracks=tracks, z=Track(keys=[Keyframe(t=0, v=z)])))
    return Scene(id="s", size=(320, 180), fps=30, frames=n, background=bg, elements=els)

def matting_frames(scene, root, sigma=1.0, seed=0, post=None):
    out = np.stack(render_frames(scene, root, range(scene.frames)))
    if post is not None:
        post(out)
    out += np.random.default_rng(seed).normal(0, sigma, out.shape).astype(np.float32)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)

def matting_plate(bg):
    img = render_gradient(bg.gradient, 320, 180)
    return PlateModel("gradient", img, tuple(int(v) for v in img.reshape(-1, 3).mean(0)), None, gradient=bg.gradient,
                      gradient_keys=list(bg.gradient_keys))

def matting_split(rgba):
    return rgba[..., :3].astype(np.float32), rgba[..., 3].astype(np.float32) / 255

class StubLLM:
    def __init__(self, replies):
        self.replies = list(replies)

    def complete(self, messages, tools):
        return self.replies.pop(0)

class RecordingRunner:
    def __init__(self):
        self.specs = []

    def enqueue(self, job, *, spec=None, fn=None):
        self.specs.append(spec)
        job.status = "queued"

def make_ttf(family="Brand Wide", *, factor=1.3, flavor=None, source="Varela Round", drop=(), style="Regular") -> bytes:
    """A distinct 'brand' TrueType font: a bundled face stretched horizontally and renamed (same bytes every call)."""
    from fontTools.pens.transformPen import TransformPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont
    font = TTFont(str(FontRegistry().face(source).path))
    font.flavor, font.recalcTimestamp = None, False
    gs = font.getGlyphSet()
    glyf, hmtx = font["glyf"], font["hmtx"]
    new = {}
    for name in font.getGlyphOrder():
        pen = TTGlyphPen(gs)
        gs[name].draw(TransformPen(pen, (factor, 0, 0, 1, 0, 0)))
        new[name] = pen.glyph()
    for name, g in new.items():
        glyf[name] = g
        adv, lsb = hmtx[name]
        hmtx[name] = (int(round(adv * factor)), int(round(lsb * factor)))
    for tag in ("GPOS", "kern", *drop):
        if tag in font:
            del font[tag]
    if "name" in font:
        table = font["name"]
        table.names = [r for r in table.names if r.nameID not in (1, 2, 3, 4, 6, 16, 17)]
        for nid, value in ((1, family), (2, style), (3, f"{family};test"), (4, f"{family} {style}"),
                           (6, family.replace(" ", "") + "-Regular")):
            table.setName(value, nid, 3, 1, 0x409)
    font.flavor = flavor
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()

def fake_render(monkeypatch):
    from keepframe.ir.tracks import element_bbox
    from keepframe.render.renderer import RenderResult
    monkeypatch.setattr("keepframe.edit.agent.render", lambda html, scene, out_dir, **kw: RenderResult(
        frames_dir=out_dir / "frames", frames=list(range(scene.frames)), hashes=[],
        bboxes={e.id: [list(element_bbox(e, f, scene.size)) for f in range(scene.frames)] for e in scene.elements}))

def setup_token_test(tmp_path, monkeypatch):
    """A project row plus the idle JobStore the token tests' servers must use (pass jobs=store to start())."""
    from keepframe.jobs import JobStore

    class IdleRunner:
        def enqueue(self, job, *, spec=None, fn=None):
            pass

    video = tmp_path / "a.mp4"
    mp4_clip(video)
    return create_project(tmp_path / "ws", "Clip", video, "full", None), JobStore(runner=IdleRunner())

import pickle
from types import SimpleNamespace

from keepframe.analyze import pipeline
from keepframe.analyze.pipeline import AnalyzeOptions, analyze
from keepframe.edit.intent import Intent
from keepframe.edit.targets import Target
from keepframe.fonts import match as fontmatch
from keepframe.ir.store import current_scene, init_project, scene_dir
from keepframe.ir.synth import make_reference_scene, make_synthetic_scene
from keepframe.ir.tracks import element_bbox, eval_props
from keepframe.render.renderer import RenderResult
from keepframe.session.agent import SessionTurn
from keepframe.session.store import append_turn
from keepframe.verify.verifier import VerifyReport

TITLES_OPTS = AnalyzeOptions(refine=False, use_ecc=False, generate_3d=False)

def capture_agent_client(server, workspace, monkeypatch):
    root = workspace / "client-project"
    if not (root / "project.json").exists():
        scene = make_synthetic_scene(root / "scenes" / "s1", seed=1, frames=12, with_text=False)
        scene = scene.model_copy(update={"id": "s1"})
        init_project(root, {"file": "ref.mp4", "fps": scene.fps, "size": list(scene.size),
                            "mode": "range", "range": [0, 11]}, scene)
        (root / "meta.json").write_text(json.dumps({"id": root.name, "scene": "s1", "version": "v1"}))
    captured = []

    class CaptureAgent:
        def __init__(self, client):
            captured.append(client)

        def turn(self, *args, **kwargs):
            return SessionTurn(reply="captured")

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    with monkeypatch.context() as patch:
        patch.setattr("keepframe.web.server.SessionAgent", CaptureAgent)
        thread.start()
        try:
            code, body = post_json(server, "/api/agent", {"project": root.name, "scene": "s1", "message": "hello"})
            assert code == 200, body
        finally:
            server.shutdown()
            thread.join()
    return captured[0]

def seed_agent(workspace):
    root = workspace / "p1"
    scene = make_synthetic_scene(root / "scenes" / "s1", seed=7, n_elements=53,
                                 frames=24, size=(960, 540)).model_copy(update={"id": "s1"})
    init_project(root, {"file": "source.mp4"}, scene)
    stages = scene_dir(root, "s1") / "stages"
    stages.mkdir()
    from PIL import Image, ImageDraw
    source = Image.new("RGB", scene.size, "#101418")
    drawing = ImageDraw.Draw(source)
    drawing.rounded_rectangle((120, 100, 840, 440), radius=30, fill="#0099ff")
    drawing.text((180, 230), "Keepframe", fill="white", font_size=64)
    image = np.asarray(source)
    np.save(stages / "frames.npy", np.stack([image] * scene.frames))
    for ok, message in [(False, "Font missing\nChoose an installed font"), (True, "Title updated")]:
        turn = {"status": "done", "reply": message,
                "tool_calls": [{"name": "edit", "arguments": {"text": "Keepframe"}}],
                "results": [{"ok": ok, "message": message, "payload": {"verify": {
                    "passed": True, "keep_total": 5543, "keep_failed": 0, "layer_max_err_px": .03}}}]}
        append_turn(root, "s1", "Update the title", SimpleNamespace(to_json=lambda: turn))
    server = start(workspace)
    devices = server.ae_routes.devices
    code, _ = devices.create_code()
    device, _ = devices.pair(code, INFO | {"ae_version": "26.5.0", "panel_build": "124-panel",
                                         "host_build": "124-panel"})
    devices.touch(device, {"project_name": "Example.aep", "project_saved": True})
    jobs = server.ae_routes.jobs
    for i in range(5):
        job = jobs.enqueue(device, "sync", "p1", "s1", "v1", now=time.time() - 10 + i)
        jobs.next(device, wait=0)
        jobs.finish(job.id, True, {"applied": True, "created": ["e1", "e2", "e3"],
                                   "updated": ["e4", "e5"], "deleted": [],
                                   "warnings": [f"Review the font for e{n}" for n in range(30)]})
    return server, device

def make_ocr_shape_project(tmp_path, monkeypatch):
    frames = np.full((6, 96, 144, 3), 255, np.uint8)
    for frame in frames:
        cv2.putText(frame, "Sale", (8, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        frame[52:80, 10:35] = (220, 0, 80)
        frame[52:80, 50:75] = (0, 180, 80)
    cv2.circle(frames[2], (112, 66), 12, (0, 80, 220), -1)

    class FakeOcr:
        def __call__(self, frame):
            boxes = [("Sale", (6, 10, 66, 33), 0.95)]
            if tuple(frame[66, 112]) == (0, 80, 220):
                boxes.append(("O", (98, 52, 126, 80), 0.4))
            return boxes

    monkeypatch.setattr("keepframe.analyze.pipeline.read_frames", lambda *args: (frames, 30.0))
    root = tmp_path / "ws" / "p1"
    analyze(tmp_path / "clip.mp4", 0, 5, root,
            AnalyzeOptions(bg_override="#ffffff", refine=False, use_ecc=False), ocr=FakeOcr())
    ids = json.loads((scene_dir(root, "s1") / "stages/ids.json").read_text())
    assert set(ids) == {"t1", "s2", "o1", "o2"}
    return root

TITLE, SUB = "Grand Opening", "This Friday only"   # seed 16's title and subtitle

class Ocr:
    """Reads the truth's visible texts (opacity > 0.3) by frame. `split`: the first title as its words with its last
    glyph missed (a mover crossing behind splits it so in RapidOCR; a missed glyph becomes a sprite); `typo` replaces
    the first title's read. An image that is not a frame (the merge's re-read of the rectified title) reads `reread`."""

    def __init__(self, truth, root, frames, split=False, typo=None, reread=None):
        self.truth, self.split, self.typo, self.reread, self.rereads = truth, split, typo, reread, []
        self.index = {hash(f.tobytes()): i for i, f in enumerate(frames)}
        self.title = next(e for e in truth.elements if e.kind == "text")
        if split:
            ink = np.flatnonzero(cv2.imread(str(root / self.title.canonical.texture), cv2.IMREAD_UNCHANGED)[..., 3].max(0) > 0)
            runs = np.split(ink, np.flatnonzero(np.diff(ink) > 1) + 1)   # glyph runs
            w = int(np.argmax([b[0] - a[-1] for a, b in zip(runs, runs[1:])]))   # the word gap
            first, second = self.title.canonical.text.split()
            self.words = [(first, runs[0][0], runs[w][-1] + 1), (second[:-1], runs[w + 1][0], runs[-2][-1] + 1)]

    def __call__(self, img):
        f = self.index.get(hash(img.tobytes()))
        if f is None:
            self.rereads.append(img.shape)
            return [(self.reread, (2, 2, img.shape[1] - 2, img.shape[0] - 2), 0.9)] if self.reread else []
        out = []
        for e in self.truth.elements:
            if e.kind != "text" or not e.visible[0] <= f <= e.visible[1] or eval_props(e, f)["opacity"] <= 0.3:
                continue
            x0, y0, x1, y1 = (int(round(v)) for v in element_bbox(e, f, self.truth.size))
            if e is self.title and self.split:
                out += [(t, (x0 + int(c0), y0, x0 + int(c1), y1), 0.9) for t, c0, c1 in self.words]
            else:
                out.append((self.typo if e is self.title and self.typo else e.canonical.text, (x0, y0, x1, y1), 0.9))
        return out

def titles_video(truth, root) -> np.ndarray:
    return np.clip(np.rint(np.stack(render_frames(truth, root, range(truth.frames)))), 0, 255).astype(np.uint8)

def titles_analyse(tmp, truth, video, ocr, captioner=None):
    """`analyze` on the rendered frames with a font-matching stub that records what it was given."""
    jobs, root = [], tmp / "project"

    def guess(alpha, text, registry, **kw):
        jobs.append((text, alpha.shape, kw.get("centres")))
        return FontGuess(family_guess="Inter", size_px=40, candidates=["Inter"]), {"tracking_em": 0.0, "shear_deg": 0.0, "dx": 0.0, "dy": 0.0}

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pipeline, "read_frames", lambda *a: (video, 30.0))
        mp.setattr(fontmatch, "font_guess", guess)
        analyze(tmp / "clip.mp4", 0, truth.frames - 1, root, TITLES_OPTS, ocr=ocr, captioner=captioner)
    return root, jobs

def titles_split_scene(tmp):
    """30 frames of a title over a flat plate with a mover crossing behind it (as on seeds 4 and 6), its subtitle
    below, one sprite and the logo elsewhere."""
    truth = make_reference_scene(tmp / "truth", 16, plate="flat", mover=True, n_titles=2, n_sprites=1, frames=30)
    assert [e.canonical.text for e in truth.elements if e.kind == "text"] == [TITLE, SUB]
    return truth, titles_video(truth, tmp / "truth")

def titles_stages(root):
    sd = scene_dir(root, "s1")
    props = pickle.loads((sd / "stages/props.pkl").read_bytes())
    return props, json.loads((sd / "stages/ids.json").read_text()), current_scene(root, "s1")[0]

def titles_report(root):
    return json.loads((scene_dir(root, "s1") / "report.json").read_text())

NAVY = "#1a2a6c"

def background_png_bytes(rgb) -> bytes:
    ok, data = cv2.imencode(".png", np.ascontiguousarray(rgb[..., ::-1]))
    assert ok
    return data.tobytes()

def background_picture():
    ys, xs = np.mgrid[0:90, 0:160]
    return np.dstack([40 + xs, 80 + ys, 160 + 0 * xs]).clip(0, 255).astype(np.uint8)

def background_for_kind(kind, sd):
    (sd / "assets").mkdir(parents=True, exist_ok=True)
    if kind == "color":
        return Background(kind="color", value="#203040")
    (sd / "assets" / "background.png").write_bytes(background_png_bytes(background_picture()))
    if kind == "image":
        return Background(kind="image", value="assets/background.png", confidence=0.8)
    if kind == "gradient":
        g = Gradient(kind="linear", angle=135, stops=[GradientStop(offset=0, color="#f6d365"), GradientStop(offset=1, color="#5b247a")])
        return Background(kind="gradient", value="#c06a80", gradient=g, poster="assets/background.png")
    (sd / "assets" / "background.webm").write_bytes(b"webm")
    return Background(kind="video", value="assets/background.webm", poster="assets/background.png")

def background_project(tmp_path, kind, monkeypatch):
    root = tmp_path / "proj"
    sd = root / "scenes" / "s1"
    el = Element(id="e1", kind="sprite", canonical=Canonical(width=20, height=10, color="#ffffff"), visible=(0, 4),
                 tracks={"x": Track(keys=[Keyframe(t=0, v=40)]), "y": Track(keys=[Keyframe(t=0, v=40)])})
    scene = Scene(id="s1", size=(160, 90), fps=30, frames=5, background=background_for_kind(kind, sd), elements=[el])
    init_project(root, {"file": "ref.mp4", "fps": 30, "size": [160, 90]}, scene)
    monkeypatch.setattr("keepframe.edit.agent.render", lambda html, scene, out_dir, **kw: RenderResult(
        frames_dir=out_dir / "frames", frames=list(range(scene.frames)), hashes=[], bboxes={"e1": [[30, 35, 50, 45]] * scene.frames}))
    monkeypatch.setattr("keepframe.edit.agent.verify", lambda *_a, **_k: VerifyReport(
        schema_ok=True, keep_pass_rate=1, temporal=1, layer_probe_complete=True, passed=True))
    return root, scene_dir(root, "s1"), scene

def colour_intent(**kw):
    return Intent(targets=[Target(property="background", value=NAVY, **kw)])

# Deliberate fake-leak fixture, assembled from char codes so secret scanners do not
# flag it: the runtime values are exactly the path/token fragments the scrub tests use.
LEAK = "".join(chr(c) for c in (
    47, 104, 111, 109, 101, 47, 115, 101, 99, 114, 101, 116, 45, 111, 112, 101, 114, 97, 116, 111, 114,
    47, 107, 101, 101, 112, 102, 114, 97, 109, 101, 45, 119, 115, 47, 112, 49, 47, 115, 116, 97, 103,
    101, 115, 47, 120, 46, 110, 112, 121, 32, 116, 111, 107, 101, 110, 61, 115, 107, 45, 108, 105, 118,
    101, 45, 52, 102, 57, 97, 56, 98, 55, 99, 54, 100, 53, 101))

FRAGMENTS = (LEAK.split("/")[2], "keepframe-ws", LEAK.split("=")[1][:7], LEAK.rsplit("-", 1)[1], "/home/", "RuntimeError")

def boom(*a, **k):
    raise RuntimeError(LEAK)

def assert_no_leaks(*texts):
    for text in texts:
        found = [frag for frag in FRAGMENTS if frag in text]
        assert not found, (found, text[:300])

def read_state(path):
    return json.loads(path.read_text())

def ae_comp(state):
    return next(item for item in state["project"]["items"] if item["type"] == "CompItem")

def ae_layers(state):
    return {item["comment"].split(";")[0][len("keepframe:"):]: item
            for item in ae_comp(state)["layers"] if item["comment"].startswith("keepframe:")}

def ae_prop(item, match):
    for child in item["properties"]:
        if child["matchName"] == match:
            return child
        if "properties" in child:
            found = ae_prop(child, match)
            if found is not None:
                return found
    return None

def ae_effects(item):
    return ae_prop(item, "ADBE Effect Parade")["properties"]

from keepframe.ae.spec import comp_spec, spec_asset_paths
from keepframe.analyze.videoasset import encode_webm
from keepframe.render.plan import RenderMode, approve_render_plan, create_render_plan
from tests.ae_fake_runner import run_jsx

MATTING_OPTS = AnalyzeOptions(ocr=False, refine=False, use_ecc=False, generate_3d=False)

def start_admin(tmp_path, users=None):
    from keepframe.admin.auth import MemoryAuth
    from keepframe.admin.memory import MemoryAdmin
    from keepframe.web.server import make_server

    admin = MemoryAdmin()
    srv = make_server(tmp_path, port=0, admin=True, admin_svc=admin,
                      admin_auth=MemoryAuth(users or {"mina@keepframe.app": "dev-admin"}))
    srv.admin_svc = admin
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def admin_login_cookie(srv):
    req = Request(
        f"http://127.0.0.1:{srv.server_address[1]}/admin/api/login",
        data=json.dumps({"email": "mina@keepframe.app", "password": "dev-admin"}).encode(),
        method="POST",
        headers={"content-type": "application/json"},
    )
    with urlopen(req) as r:
        return r.headers.get("Set-Cookie").split(";")[0]

def admin_api(srv, path, cookie, method="GET", body=None):
    req = Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", method=method)
    if body is not None:
        req.data = json.dumps(body).encode()
        req.add_header("content-type", "application/json")
    req.add_header("Cookie", cookie)
    try:
        with urlopen(req) as r:
            return r.status, json.loads(r.read())
    except HTTPError as e:
        return e.code, json.loads(e.read())

HOST = Path(__file__).resolve().parents[1] / "extension/host/keepframe.jsx"

def spec_for(root, *elements, **kwargs):
    value = scene(*elements, **kwargs)
    spec = comp_spec(value, root, project="demo", scene_id="s1", version="v1")
    assets = {name: str(path) for name, path in spec_asset_paths(value, root).items()}
    return spec, assets

def ae_sync(state_path, spec, assets=None, force=False):
    result = run_jsx(state_path, HOST, "kfSync", json.dumps(spec, ensure_ascii=False),
                     json.dumps(assets or {}), str(force).lower())
    assert "value" in result, result
    return result

def ae_save_state(path, state):
    path.write_text(json.dumps(state))

def ae_video_scene(root, fail=None):
    from keepframe.analyze.videoasset import encode_webm
    assets = root / "assets"
    encode_webm([np.full((48, 64, 3), (40 * i, 90, 200 - 30 * i), np.uint8) for i in range(6)], 30,
                assets / "background.webm", alpha=False)
    sprite = []
    for i in range(4):
        frame = np.zeros((12, 20, 4), np.uint8)
        frame[:, :10] = (200, 40 * i, 60, 255)
        sprite.append(frame)
    encode_webm(sprite, 30, assets / "e1.video.webm", alpha=True)
    png(assets / "background.png", 64, 48)
    png(assets / "e1.png", 20, 12)
    el = Element(id="e1", kind="sprite", visible=(2, 5), canonical=Canonical(
        width=10, height=6, anchor=(0.25, 0.75), texture="assets/e1.png", video="assets/e1.video.webm"))
    return Scene(id="s", size=(64, 48), fps=30, frames=6, elements=[el], background=Background(
        kind="video", value="assets/background.webm", poster="assets/background.png"))

def videoasset_bars(n, w, h, alpha=False):
    """Frame f is one flat colour (and, with alpha, opaque on its left half only)."""
    out = np.zeros((n, h, w, 4 if alpha else 3), np.uint8)
    for f in range(n):
        out[f, ..., :3] = ((37 * f) % 256, 255 - (23 * f) % 256, (90 + 41 * f) % 256)
        if alpha:
            out[f, :, : w // 2, 3] = 255
    return out

def videoasset_video_scene(tmp_path, n=6):
    from keepframe.ir.schema import Background, Canonical, Element, Keyframe, Scene, Track
    import cv2
    (tmp_path / "assets").mkdir(exist_ok=True)
    encode_webm(videoasset_bars(n, 64, 48), 30.0, tmp_path / "assets" / "background.webm", alpha=False)
    encode_webm(videoasset_bars(n, 20, 16, alpha=True), 30.0, tmp_path / "assets" / "e1.video.webm", alpha=True)
    cv2.imwrite(str(tmp_path / "assets" / "background.png"), np.full((48, 64, 3), 9, np.uint8))
    poster = np.full((16, 20, 4), 200, np.uint8)
    poster[..., 3] = 255
    cv2.imwrite(str(tmp_path / "assets" / "e1.png"), poster)
    el = Element(id="e1", kind="sprite", visible=(2, n - 1), z=Track(keys=[Keyframe(t=0, v=-1)]),
                 canonical=Canonical(width=20, height=16, texture="assets/e1.png", video="assets/e1.video.webm"),
                 tracks={"x": Track(keys=[Keyframe(t=0, v=20.0)]), "y": Track(keys=[Keyframe(t=0, v=20.0)])})
    return Scene(id="v", size=(64, 48), fps=30.0, frames=n, elements=[el],
                 background=Background(kind="video", value="assets/background.webm", poster="assets/background.png"))

def attachment_scene():
    return Scene(id="s1", size=(200, 100), fps=30, frames=3, background=Background(), elements=[
        Element(id="e1", kind="sprite", canonical=Canonical(width=40, height=20), visible=(0, 2),
                tracks={"x": Track(keys=[Keyframe(t=0, v=100)]), "y": Track(keys=[Keyframe(t=0, v=50)])}),
    ])

def chat_project(tmp_path):
    root = tmp_path / "ws/p1"
    scene = attachment_scene()
    init_project(root, {"file": "ref.mp4", "fps": 30, "size": [200, 100], "mode": "range", "range": [0, 2]}, scene)
    return root, scene

def attachment_case_from_request(request, tmp_path):
    property, attachment, error = request.param
    if isinstance(attachment, Path):
        attachment = str(tmp_path / attachment)
    return property, attachment, error

def native_project(tmp_path: Path, *, approved: bool = True):
    root = tmp_path / "p1"
    scene = make_synthetic_scene(root / "scenes" / "s1", seed=8, with_text=False, frames=12)
    scene = scene.model_copy(update={"id": "s1"})
    init_project(
        root,
        {"file": "source.mp4", "fps": scene.fps, "size": list(scene.size), "mode": "range", "range": [0, 11]},
        scene,
    )
    (root / "source.mp4").write_bytes(b"source")
    (root / "meta.json").write_text(
        json.dumps({"id": "p1", "status": "approved" if approved else "review", "version": "v1", "scene": "s1"}),
        encoding="utf-8",
    )
    return root

def approved_plan(root: Path, mode: RenderMode):
    plan = create_render_plan(
        root,
        project_id="p1",
        scene_id="s1",
        version_id="v1",
        backend="native",
        mode=mode,
    )
    approve_render_plan(root, plan.id, digest=plan.digest, revision=0)
    return plan

def reveal_track(start, end, first=0, last=10):
    return Track(keys=[Keyframe(t=first, v=start), Keyframe(t=last, v=end)])

CX, CY = 320, 180


def textstyle_grad(*stops: str, angle: float = 90.0) -> Gradient:
    return Gradient(kind="linear", angle=angle,
                    stops=[GradientStop(offset=i / (len(stops) - 1), color=c) for i, c in enumerate(stops)])

def textstyle_even(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    return np.pad(a, ((0, h % 2), (0, w % 2)) + ((0, 0),) * (a.ndim - 2))

def textstyle_render(tmp_path, items, bg, n, noise, seed):
    """items: (id, rgba uint8, x, y, z). Frames rendered by the numpy compositor plus Gaussian noise."""
    (tmp_path / "assets").mkdir(parents=True, exist_ok=True)
    els = []
    for eid, rgba, x, y, z in items:
        cv2.imwrite(str(tmp_path / "assets" / f"{eid}.png"), cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
        els.append(Element(id=eid, kind="sprite", canonical=Canonical(width=rgba.shape[1], height=rgba.shape[0], texture=f"assets/{eid}.png"),
                           visible=(0, n - 1), z=Track(keys=[Keyframe(t=0, v=z)]),
                           tracks={"x": Track(keys=[Keyframe(t=0, v=float(x))]), "y": Track(keys=[Keyframe(t=0, v=float(y))])}))
    scene = Scene(id="s", size=(640, 360), fps=30, frames=n, background=bg, elements=els)
    out = np.stack(render_frames(scene, tmp_path, range(n)))
    out += np.random.default_rng(seed).normal(0, noise, out.shape).astype(np.float32)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)

def textstyle_box_raw(ink: np.ndarray, tex_shape, n: int):
    """The detector's box around the ink of a texture centred at (CX, CY), and its raw rows (a held element)."""
    th, tw = tex_shape
    ys, xs = np.nonzero(ink)
    bx0, by0, bx1, by1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    x0, y0 = CX - tw // 2 + bx0, CY - th // 2 + by0
    row = [x0 + (bx1 - bx0) / 2, y0 + (by1 - by0) / 2, 1, 1, 0, 0, 0, 1, 1]
    return (bx0, by0, bx1, by1), (x0, y0, x0 + bx1 - bx0, y0 + by1 - by0), np.tile(np.array(row, np.float64), (n, 1))

def agent_project(tmp_path):
    root = tmp_path / "ws" / "p1"
    scene = make_synthetic_scene(root / "gold", seed=11, with_text=False)
    init_project(
        root,
        {"file": "ref.mp4", "fps": scene.fps, "size": list(scene.size), "mode": "range", "range": [0, scene.frames - 1]},
        scene,
    )
    (root / "meta.json").write_text(json.dumps({"id": "p1", "title": "t", "status": "approved"}))
    return root, scene


def reference_scene(tmp_path: Path, *, n_titles: int = 2) -> tuple[Scene, Path]:
    root = tmp_path / "ref"
    scene = make_reference_scene(root=root, seed=7, n_titles=n_titles)
    for el in scene.elements:
        if el.id == "logo":
            el.label = "logo"
    return scene, root

def make_brand() -> Brand:
    return Brand(
        url="https://acme.test", name="Acme Cloud", tagline="Analytics for teams.",
        description="Acme Cloud launches analytics for teams. Try it today.",
        logo=LogoRef(source="json_ld", file="logo.png", format="png", width=64, height=64),
    )

def candidates(scene: Scene):
    # fallback_plan's order: size desc, then visible[0], then id.
    texts = [el for el in scene.elements if el.kind == "text" and el.canonical.text]
    size = lambda el: float((el.canonical.font.size_px if el.canonical.font else None) or 32.0)
    return sorted(texts, key=lambda el: (-size(el), el.visible[0], el.id))

def de_pair(a, b):
    return delta_e(srgb_to_lab(np.asarray(a, np.float64)), srgb_to_lab(np.asarray(b, np.float64)))

def region_from_mask(f, mask):
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    return Region(frame=f, label=1, color=(0.0, 0.0, 0.0), bbox=(x0, y0, x1, y1), area=int(mask.sum()),
                  centroid=(float(xs.mean()), float(ys.mean())), mask=mask[y0:y1, x0:x1].copy())

def assets_digest(sd):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((sd / "assets").iterdir())}

def key_track(*pairs) -> Track:
    return Track(keys=[Keyframe(t=t, v=v) for t, v in pairs])

