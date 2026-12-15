"""R52 on the server and job paths: exception text (paths, tokens) never reaches a client-visible value — only a code."""
import json
import time

import pytest

from keepframe.analyze.pipeline import AnalyzeOptions, analyze_scene_frames
from keepframe.ir.store import init_project
from keepframe.ir.synth import make_synthetic_scene
from keepframe.jobs import JobStore
from tests.support import json_request
from tests.support import gradient_clip as _gradient_clip
from tests.support import FRAGMENTS, LEAK, assert_no_leaks as _clean, boom
from tests.support import post_json as _post
from tests.support import get, start


def _project(tmp_path):
    root = tmp_path / "ws" / "p1"
    scene = make_synthetic_scene(root / "gold", seed=11, with_text=False)
    init_project(root, {"file": "ref.mp4", "fps": scene.fps, "size": list(scene.size), "mode": "range",
                        "range": [0, scene.frames - 1]}, scene)
    (root / "meta.json").write_text(json.dumps({"id": "p1", "title": "t", "status": "review"}))
    return tmp_path / "ws", scene


def test_job_runner_generic_error_is_a_code():
    store = JobStore()
    job = store.submit("x", fn=lambda: boom(), project_id="p1")
    for _ in range(100):
        if job.status == "error":
            break
        time.sleep(0.05)
    assert job.error == "job_failed"
    _clean(job.error)


def test_state_500_is_a_code(tmp_path, monkeypatch):
    ws, scene = _project(tmp_path)
    monkeypatch.setattr("keepframe.web.server.review_state_payload", boom)
    srv = start(ws)
    try:
        code, _, body = get(srv, f"/api/state?project=p1&scene={scene.id}")
    finally:
        srv.shutdown()
    assert code == 500 and json.loads(body) == {"error": "internal_error"}
    _clean(body.decode())


def test_edit_unexpected_failure_is_a_500_code(tmp_path, monkeypatch):
    ws, scene = _project(tmp_path)
    monkeypatch.setattr("keepframe.web.server.run_edit", boom)
    srv = start(ws)
    try:
        code, body = _post(srv, "/api/edit", {"project": "p1", "scene": scene.id, "prompt": "make it red"}, "same")
    finally:
        srv.shutdown()
    assert code == 500 and body == {"error": "internal_error"}
    _clean(json.dumps(body))


def test_edit_value_error_is_a_400_code(tmp_path, monkeypatch):
    ws, scene = _project(tmp_path)

    def bad(*a, **k):
        raise ValueError(LEAK)
    monkeypatch.setattr("keepframe.web.server.run_edit", bad)
    srv = start(ws)
    try:
        code, body = _post(srv, "/api/edit", {"project": "p1", "scene": scene.id, "prompt": "make it red"}, "same")
    finally:
        srv.shutdown()
    assert code == 400 and body == {"error": "invalid_request"}
    _clean(json.dumps(body))


def test_agent_turn_failure_is_a_502_code(tmp_path, monkeypatch):
    from keepframe.session.llm import NullClient
    ws, scene = _project(tmp_path)
    monkeypatch.setattr("keepframe.web.server.make_llm", lambda *_: NullClient())
    monkeypatch.setattr("keepframe.web.server.SessionAgent.turn", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("secret /home/x/key")))
    srv = start(ws)
    try:
        code, body = _post(srv, "/api/agent", {"project": "p1", "scene": scene.id, "message": "hi"}, "same")
    finally:
        srv.shutdown()
    assert code == 502 and body == {"error": "agent_failed"}
    assert "secret" not in json.dumps(body) and "/home/x" not in json.dumps(body)


def test_agent_unreachable_llm_is_its_own_code(tmp_path, monkeypatch):
    from keepframe.session.llm import NullClient
    ws, scene = _project(tmp_path)
    monkeypatch.setattr("keepframe.web.server.make_llm", lambda *_: NullClient())
    monkeypatch.setattr("keepframe.web.server.SessionAgent.turn", lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("litellm.InternalServerError: OpenAIException - Connection error.")))
    srv = start(ws)
    try:
        code, body = _post(srv, "/api/agent", {"project": "p1", "scene": scene.id, "message": "hi"}, "same")
    finally:
        srv.shutdown()
    assert code == 502 and body == {"error": "llm_unreachable"}


def test_agent_tls_failure_is_its_own_code(tmp_path, monkeypatch):
    from keepframe.session.llm import NullClient
    ws, scene = _project(tmp_path)

    def turn(*a, **k):
        try:
            raise ConnectionError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol")
        except ConnectionError as cause:
            raise RuntimeError("litellm.InternalServerError: OpenAIException - Connection error.") from cause
    monkeypatch.setattr("keepframe.web.server.make_llm", lambda *_: NullClient())
    monkeypatch.setattr("keepframe.web.server.SessionAgent.turn", turn)
    srv = start(ws)
    try:
        code, body = _post(srv, "/api/agent", {"project": "p1", "scene": scene.id, "message": "hi"}, "same")
    finally:
        srv.shutdown()
    assert code == 502 and body == {"error": "llm_tls_failed"}


def test_ae_validation_error_is_a_code(tmp_path, monkeypatch):
    from pydantic import BaseModel

    class M(BaseModel):
        x: int

    def leak(*a, **k):
        M.model_validate({"x": LEAK})
    monkeypatch.setattr("keepframe.ae.api.AERoutes._post", leak)
    srv = start(tmp_path)
    try:
        status, body = json_request(srv, "POST", "/api/ae/codes", browser=True)
    finally:
        srv.shutdown()
    assert status == 400 and body == {"error": "invalid_request"}
    _clean(json.dumps(body))


def test_refine_failure_is_a_code(tmp_path, monkeypatch):
    monkeypatch.setattr("keepframe.analyze.refine.torch_available", lambda: True)
    monkeypatch.setattr("keepframe.analyze.refine.refine_affine", boom)
    monkeypatch.setattr("keepframe.analyze.device.resolve_device", lambda: "cpu")
    analyze_scene_frames(_gradient_clip(h=320, w=640, picture=True), 30, tmp_path, "s1",
                         AnalyzeOptions(ocr=False, refine=True, use_ecc=False))
    report = (tmp_path / "scenes" / "s1" / "report.json").read_text()
    assert "refine skipped (refine_failed)" in report
    _clean(report)


def _raw(srv, method_path, headers, body=b""):
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    conn.putrequest("POST", method_path)
    for k, v in headers.items():
        conn.putheader(k, v)
    conn.endheaders(body)
    r = conn.getresponse()
    return r.status, json.loads(r.read())


def test_oversize_video_upload_is_413_before_any_project_exists(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    srv = start(ws)
    before = set(ws.rglob("*"))
    try:   # headers only: nothing of the body is sent, nothing may be created
        status, body = _raw(srv, "/api/projects", {"Content-Type": "multipart/form-data; boundary=x",
                                                    "Content-Length": str((512 << 20) + 1)})
    finally:
        srv.shutdown()
    assert (status, body) == (413, {"error": "request_too_large"})
    assert set(ws.rglob("*")) == before


def test_admin_login_2mib_body_is_413(tmp_path):
    from tests.support import start_admin
    srv = start_admin(tmp_path)
    try:
        status, body = _raw(srv, "/admin/api/login", {"Content-Type": "application/json",
                                                       "Content-Length": str(2 << 20)})
    finally:
        srv.shutdown()
    assert (status, body) == (413, {"error": "request_too_large"})


def test_admin_invalid_settings_does_not_echo_the_api_key(tmp_path, caplog):
    from tests.support import admin_api as _api, admin_login_cookie as _login, start_admin
    srv = start_admin(tmp_path)
    try:
        cookie = _login(srv)
        status, body = _api(srv, "/admin/api/llm", cookie, method="POST",
                            body={"settings": {"provider": "openai", "api_key": {"k": "sk-SECRET-123"}}})
    finally:
        srv.shutdown()
    assert (status, body) == (400, {"error": "invalid_settings"})
    assert "sk-SECRET-123" not in json.dumps(body) and "sk-SECRET-123" not in caplog.text


def test_agent_thinking_is_readable_while_the_turn_runs(tmp_path, monkeypatch):
    from keepframe.session.agent import SessionTurn
    from keepframe.session.llm import NullClient
    ws, scene = _project(tmp_path)
    seen = {}

    def turn(self, ctx, message, history, on_reasoning=None, **_):
        on_reasoning(0, "먼저 ")
        on_reasoning(0, "본다")
        on_reasoning(1, "답한다")
        seen["mid"] = get(srv, "/api/agent/thinking?turn=t-0123456789abcdef")
        return SessionTurn(reply="끝")
    monkeypatch.setattr("keepframe.web.server.make_llm", lambda *_: NullClient())
    monkeypatch.setattr("keepframe.web.server.SessionAgent.turn", turn)
    srv = start(ws)
    try:
        code, body = _post(srv, "/api/agent", {"project": "p1", "scene": scene.id, "message": "hi", "turn_id": "t-0123456789abcdef"}, "same")
        after = get(srv, "/api/agent/thinking?turn=t-0123456789abcdef")
    finally:
        srv.shutdown()
    assert code == 200 and body["reply"] == "끝"
    assert json.loads(seen["mid"][2]) == {"steps": ["먼저 본다", "답한다"]}
    assert json.loads(after[2]) == {"steps": []}
