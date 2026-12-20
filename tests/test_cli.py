import json
import subprocess
import sys
from unittest.mock import MagicMock, patch

import pytest

from keepframe.cli import main
from keepframe.gates import m1_gate

def run(*args):
    return subprocess.run([sys.executable, "-m", "keepframe.cli", *args], capture_output=True, text=True)

@pytest.mark.parametrize("args, expected", [
    (["--preset", "youtube"], (1920, 1080)),
    (["--preset", "reels"], (1080, 1920)),
    (["--preset", "square"], (1080, 1080)),
    (["--size", "1280x720"], (1280, 720)),
    ([], (1920, 1080)),
])
def test_launch_size_resolution(tmp_path, args, expected):
    with patch("keepframe.launch.pipeline.run", return_value={}) as launch:
        assert main(["launch", "--out", str(tmp_path), *args]) == 0
    assert launch.call_args.kwargs["size"] == expected


def test_launch_rejects_size_with_preset():
    r = run("launch", "--out", "out", "--size", "1920x1080", "--preset", "reels")
    assert r.returncode == 2
    assert "not allowed with argument" in r.stderr


def test_launch_help_lists_presets():
    r = run("launch", "--help")
    assert r.returncode == 0
    for name in ("youtube", "reels", "square"):
        assert name in r.stdout

def test_serve_help_exposes_host():
    r = run("serve", "--help")
    assert r.returncode == 0 and "--host" in r.stdout
    assert "--admin" in r.stdout and "--no-admin" in r.stdout


def test_serve_defaults_admin_on(tmp_path):
    srv = MagicMock()
    with patch("keepframe.web.server.make_server", return_value=srv) as ms:
        assert main(["serve", "--workspace", str(tmp_path)]) == 0
    kwargs = ms.call_args.kwargs
    assert kwargs["admin"] is True
    assert kwargs["admin_svc"] is not None
    assert kwargs["admin_svc"]._workspace == tmp_path
    assert kwargs["admin_auth"] is not None
    srv.serve_forever.assert_called_once()


def test_serve_no_admin_skips_svc(tmp_path):
    srv = MagicMock()
    with patch("keepframe.web.server.make_server", return_value=srv) as ms:
        assert main(["serve", "--workspace", str(tmp_path), "--no-admin"]) == 0
    kwargs = ms.call_args.kwargs
    assert kwargs["admin"] is False
    assert "admin_svc" not in kwargs
    assert "admin_auth" not in kwargs


def test_serve_closes_listener_when_startup_check_fails(tmp_path):
    server = MagicMock()
    with (
        patch("keepframe.web.server.make_server", return_value=server),
        patch("keepframe.analyze.device.gpu_status", side_effect=RuntimeError("GPU probe failed")),
        pytest.raises(RuntimeError, match="GPU probe failed"),
    ):
        main(["serve", "--workspace", str(tmp_path), "--no-admin"])
    server.server_close.assert_called_once()
    server.serve_forever.assert_not_called()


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
