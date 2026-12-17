import json
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

from keepframe.cli import _build_parser, main
from keepframe.gates import m1_gate

def run(*args):
    return subprocess.run([sys.executable, "-m", "keepframe.cli", *args], capture_output=True, text=True)

@pytest.fixture
def launch_sizes(monkeypatch):
    from keepframe.launch import pipeline

    sizes = []

    def capture_size(_out, *, size, **_kwargs):
        sizes.append(size)
        return {}

    monkeypatch.setattr(pipeline, "run", capture_size)
    return sizes


@pytest.mark.parametrize(("preset", "width", "height"), [
    ("youtube", 1920, 1080),
    ("reels", 1080, 1920),
    ("square", 1080, 1080),
])
def test_launch_preset_matches_explicit_size(tmp_path, launch_sizes, preset, width, height):
    args = ["launch", "--out", str(tmp_path)]
    assert main(args + ["--preset", preset]) == 0
    assert main(args + ["--size", f"{width}x{height}"]) == 0
    assert launch_sizes == [(width, height), (width, height)]


def test_launch_default_size_is_unchanged(tmp_path, launch_sizes):
    assert main(["launch", "--out", str(tmp_path)]) == 0
    assert launch_sizes == [(1920, 1080)]


def test_launch_rejects_conflicting_size_flags(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["launch", "--out", str(tmp_path), "--size", "1280x720", "--preset", "reels"])
    assert exc.value.code == 2
    assert "argument --preset: not allowed with argument --size" in capsys.readouterr().err


def test_serve_help_exposes_host():
    r = run("serve", "--help")
    assert r.returncode == 0 and "--host" in r.stdout
    assert "--admin" in r.stdout and "--no-admin" in r.stdout


def test_serve_defaults_admin_on(tmp_path):
    args = _build_parser().parse_args(["serve", "--workspace", str(tmp_path)])
    assert args.admin is True
    args = _build_parser().parse_args(["serve", "--workspace", str(tmp_path), "--no-admin"])
    assert args.admin is False


def test_serve_starts_and_stops_cleanly(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, "-m", "keepframe.cli", "serve", "--workspace", str(tmp_path),
         "--port", str(port), "--no-admin"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.monotonic() + 15
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=2) as r:
                    assert r.status == 200
                break
            except OSError:
                if time.monotonic() > deadline or proc.poll() is not None:
                    proc.terminate()
                    out, _ = proc.communicate(timeout=10)
                    raise AssertionError(f"server did not come up: {out}")
                time.sleep(0.1)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    with socket.socket() as s:  # the listener is gone with the process (TIME_WAIT may linger)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", port))


def test_synth_compose_verify_cli(tmp_scene_dir):
    d = tmp_scene_dir / "s"
    assert run("synth", "--out", str(d), "--seed", "11").returncode == 0
    assert (d / "scene.json").exists()
    assert run("compose", "--scene", str(d / "scene.json"), "--out", str(d / "c.html")).returncode == 0
    assert run("render", "--scene", str(d / "scene.json"), "--html", str(d / "c.html"), "--out", str(d / "render")).returncode == 0
    r = run("verify", "--scene", str(d / "scene.json"), "--render-json", str(d / "render" / "render.json"))
    assert r.returncode == 0 and json.loads(r.stdout)["passed"] is True

@pytest.mark.browser
def test_m1_gate_small(tmp_scene_dir):
    res = m1_gate(tmp_scene_dir, n=3)
    assert res["passed"], res
