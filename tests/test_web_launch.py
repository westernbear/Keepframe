"""Web API and Browser UI tests for Keepframe SaaS Launch Studio (`/api/launch/*`, `/launch`)."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe.jobs import JobSpec
from keepframe.launch.verify import make_synthetic_references
from keepframe.web.server import make_server


def _multipart_body(fields: dict[str, str], files: list[tuple[str, str, bytes, str]]) -> tuple[bytes, str]:
    boundary = "----KeepframeLaunchTestBoundary7d9f2a"
    chunks: list[bytes] = []
    for k, v in fields.items():
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
        )
    for field_name, filename, payload, ctype in files:
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field_name}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n".encode("utf-8")
            + payload
            + b"\r\n"
        )
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _req(url: str, *, method: str = "GET", body: bytes | None = None, headers: dict[str, str] | None = None, retry_reset: bool = False):
    attempts = 5 if (retry_reset or method in ("GET", "HEAD")) else 1
    for attempt in range(attempts):
        req = urllib.request.Request(url, data=body, method=method)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()
        except ConnectionResetError:
            if attempt + 1 >= attempts:
                raise
            time.sleep(0.1 * (attempt + 1))


def _make_png_logo(path: Path) -> bytes:
    im = np.zeros((128, 128, 4), np.uint8)
    cv2.circle(im, (64, 64), 48, (129, 185, 16, 255), -1)
    cv2.imwrite(str(path), im)
    return path.read_bytes()


def _make_png_ui(path: Path) -> bytes:
    im = np.full((360, 640, 3), (244, 245, 249), np.uint8)
    cv2.rectangle(im, (0, 0), (140, 360), (255, 255, 255), -1)
    cv2.rectangle(im, (160, 40), (600, 200), (255, 255, 255), -1)
    cv2.rectangle(im, (160, 40), (600, 200), (200, 205, 215), 2)
    cv2.imwrite(str(path), im)
    return path.read_bytes()


def test_launch_api_validation_and_security(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("KEEPFRAME_ALLOW_LOCAL_URLS", raising=False)
    srv = make_server(tmp_path, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        hdrs = {"Origin": base, "Content-Type": "application/json"}

        # 1. Empty payload -> 400 input_required
        st, _, data = _req(f"{base}/api/launch/projects", method="POST", body=b"{}", headers=hdrs, retry_reset=True)
        assert st == 400
        assert json.loads(data)["error"] == "input_required"

        st, _, data = _req(
            f"{base}/api/launch/projects", method="POST",
            body=json.dumps({"prompt":"Acme", "demo_witnesses":"not JSON"}).encode(),
            headers=hdrs, retry_reset=True,
        )
        assert st == 400
        assert json.loads(data)["error"] == "invalid_demo_witness"

        # 2. SSRF local URL blocked when KEEPFRAME_ALLOW_LOCAL_URLS != 1
        st, _, data = _req(
            f"{base}/api/launch/projects",
            method="POST",
            body=json.dumps({"url": "http://127.0.0.1:9999/internal", "prompt": "Acme"}).encode("utf-8"),
            headers=hdrs,
            retry_reset=True,
        )
        assert st == 400
        assert json.loads(data)["error"] == "invalid_url"

        # 3. Invalid brand_color
        st, _, data = _req(
            f"{base}/api/launch/projects",
            method="POST",
            body=json.dumps({"prompt": "Acme", "brand_color": "not-a-color"}).encode("utf-8"),
            headers=hdrs,
            retry_reset=True,
        )
        assert st == 400
        assert json.loads(data)["error"] == "invalid_brand_color"

        # 4. Corrupt reference video -> 422 invalid_reference
        body, ctype = _multipart_body({"prompt": "Acme"}, [("reference", "bad.mp4", b"not-an-mp4", "video/mp4")])
        st, _, data = _req(
            f"{base}/api/launch/projects",
            method="POST",
            body=body,
            headers={"Origin": base, "Content-Type": ctype},
            retry_reset=True,
        )
        assert st == 422
        assert json.loads(data)["error"] == "invalid_reference"

        # 5. Path traversal on artifact endpoint -> 400 or 404
        st, _, _ = _req(f"{base}/api/launch/projects/p0000/artifact/..%2Fmeta.json")
        assert st in (400, 404)
    finally:
        srv.shutdown()
        srv.server_close()


def test_delete_launch_project_blocked_while_job_running(tmp_path: Path) -> None:
    srv = make_server(tmp_path, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    gate = threading.Event()
    try:
        pid = "pdeadlock1"
        pdir = tmp_path / pid
        pdir.mkdir(parents=True)
        (pdir / "meta.json").write_text(json.dumps({"id": pid, "title": "Busy", "kind": "launch", "status": "running"}), encoding="utf-8")

        def hold():
            gate.wait(timeout=5.0)
            return {"ok": True}

        srv.jobs.submit("launch", fn=hold, project_id=pid, stage="render")
        time.sleep(0.05)

        st, _, data = _req(f"{base}/api/projects/{pid}", method="DELETE", headers={"Origin": base})
        assert st == 409
        assert json.loads(data)["error"] == "job_running"
    finally:
        gate.set()
        srv.shutdown()
        srv.server_close()


def test_launch_api_end_to_end_rerender_and_range_streaming(tmp_path: Path) -> None:
    calm_ref, _ = make_synthetic_references(tmp_path / "refs")
    logo_bytes = _make_png_logo(tmp_path / "logo.png")
    ui_bytes = _make_png_ui(tmp_path / "ui.png")

    srv = make_server(tmp_path / "ws", port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        prompt = (
            "제품: 클라우드펄스\n"
            "슬로건: 3배 빠른 배포 자동화\n"
            "부제: 실시간 장애 감지 및 원클릭 복구\n"
            "컬러: #10b981\n"
            "- 즉시 파이프라인: 푸시마다 10초 내 검증\n"
        )
        body, ctype = _multipart_body(
            {"prompt": prompt, "size": "1280x720", "duration": "6.0", "samples": "1", "sound": "0"},
            [
                ("reference", "calm.mp4", calm_ref.read_bytes(), "video/mp4"),
                ("logo", "logo.png", logo_bytes, "image/png"),
                ("assets", "dashboard.png", ui_bytes, "image/png"),
            ],
        )
        st, _, raw = _req(
            f"{base}/api/launch/projects",
            method="POST",
            body=body,
            headers={"Origin": base, "Content-Type": ctype},
        )
        assert st == 201, raw
        created = json.loads(raw)
        pid = created["project"]["id"]
        jid = created["job"]["id"]
        assert created["project"]["kind"] == "launch"

        # Poll until render & verify finish
        deadline = time.time() + 120.0
        job_data = created["job"]
        while job_data["status"] in ("queued", "running") and time.time() < deadline:
            time.sleep(1.0)
            jst, _, jraw = _req(f"{base}/api/jobs/{jid}")
            assert jst == 200
            job_data = json.loads(jraw)
        assert job_data["status"] == "done", job_data

        # Inspect GET /api/launch/projects/<pid>
        st, _, detail_raw = _req(f"{base}/api/launch/projects/{pid}")
        assert st == 200
        detail = json.loads(detail_raw)
        assert detail["project"]["status"] == "done"
        assert detail["blueprint"]["schema"] == "keepframe.blueprint/1"
        assert detail["verification"]["passed"] is True
        assert detail["verification"]["brand"]["brand_name_present"] is True
        assert detail["verification"]["brand"]["logo_used"] is True
        assert detail["verification"]["brand"]["language_match"] is True
        assert "out.mp4" in detail["artifacts"]
        assert "contact_sheet.jpg" in detail["artifacts"]

        # Library thumbnail / frame / filmstrip work on launch projects via reference.mp4
        fst, _, fraw = _req(f"{base}/api/projects/{pid}/filmstrip?n=4")
        assert fst == 200
        assert len(json.loads(fraw)["frames"]) == 4
        ifrm, ihdrs, _ = _req(f"{base}/api/projects/{pid}/frame/0")
        assert ifrm == 200
        assert "image/jpeg" in ihdrs.get("content-type", "")

        # Byte-range streaming for <video controls>
        rst, rhdrs, rbytes = _req(
            f"{base}/api/launch/projects/{pid}/artifact/out.mp4",
            headers={"Range": "bytes=0-511"},
        )
        assert rst == 206
        assert len(rbytes) == 512
        assert rhdrs.get("accept-ranges") == "bytes"
        assert (rhdrs.get("content-range") or "").startswith("bytes 0-511/")

        # Out-of-bounds range returns 416
        rst_bad, _, _ = _req(
            f"{base}/api/launch/projects/{pid}/artifact/out.mp4",
            headers={"Range": "bytes=999999999-"},
        )
        assert rst_bad == 416

        # Re-render with edited storyboard copy
        board = detail["storyboard"]
        board["shots"][0]["params"]["text"] = "클라우드펄스 v2 출시"
        rst2, _, rraw2 = _req(
            f"{base}/api/launch/projects/{pid}/rerender",
            method="POST",
            body=json.dumps({"board": board, "sound": False, "samples": 1}).encode("utf-8"),
            headers={"Origin": base, "Content-Type": "application/json"},
        )
        assert rst2 == 202
        jid2 = json.loads(rraw2)["job"]["id"]
        deadline2 = time.time() + 120.0
        j2 = {"status": "queued"}
        while j2["status"] in ("queued", "running") and time.time() < deadline2:
            time.sleep(1.0)
            _, _, jr2 = _req(f"{base}/api/jobs/{jid2}")
            j2 = json.loads(jr2)
        assert j2["status"] == "done", j2
        _, _, d2_raw = _req(f"{base}/api/launch/projects/{pid}")
        d2 = json.loads(d2_raw)
        assert d2["storyboard"]["shots"][0]["params"]["text"] == "클라우드펄스 v2 출시"
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.browser
def test_launch_studio_browser_ui(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    # Populate a completed synthetic launch project directly for fast interactive UI verification
    pid = "plaunchui1"
    pdir = tmp_path / pid
    out_dir = pdir / "out"
    out_dir.mkdir(parents=True)

    calm_ref, _ = make_synthetic_references(tmp_path / "refs")
    out_mp4 = out_dir / "out.mp4"
    out_mp4.write_bytes(calm_ref.read_bytes())

    sheet = np.full((180, 320, 3), (30, 32, 40), np.uint8)
    cv2.imwrite(str(out_dir / "contact_sheet.jpg"), sheet)

    (pdir / "meta.json").write_text(
        json.dumps({"id": pid, "title": "클라우드펄스", "kind": "launch", "status": "done", "updated": "2026-12-13T10:00:00Z"}),
        encoding="utf-8",
    )
    (out_dir / "blueprint.json").write_text(
        json.dumps({
            "schema": "keepframe.blueprint/1",
            "n_shots": 2,
            "asl": 3.0,
            "theme_mode": "dark",
            "global_motion_share": 0.25,
            "motion_grammar": {"dominant_ease": "snappy"},
            "shots": [
                {"index": 0, "start_s": 0.0, "end_s": 3.0, "dur_s": 3.0, "rel_dur": 0.5, "polarity": "dark", "archetype": "kinetic_hook", "transition_in": {"type": "cut", "dir": None, "td": 0.0}, "motion": {"energy_mean": 0.01, "camera_share": 0.2, "ease_profile": "snappy"}},
                {"index": 1, "start_s": 3.0, "end_s": 6.0, "dur_s": 3.0, "rel_dur": 0.5, "polarity": "light", "archetype": "logo_lockup", "transition_in": {"type": "whip", "dir": "left", "td": 0.25}, "motion": {"energy_mean": 0.012, "camera_share": 0.2, "ease_profile": "snappy"}},
            ],
        }),
        encoding="utf-8",
    )
    (out_dir / "storyboard.json").write_text(
        json.dumps({
            "size": [1280, 720],
            "fps": 30,
            "duration": 6.0,
            "shots": [
                {"id": "s1", "template": "title", "start": 0.0, "dur": 3.0, "params": {"text": "병목 없는 배포 자동화"}},
                {"id": "s2", "template": "logo", "start": 3.0, "dur": 3.0, "params": {"name": "클라우드펄스", "cta": "cloudpulse.kr"}},
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / "verification.json").write_text(
        json.dumps({
            "passed": True,
            "craft": {"decodable": True, "dead_air_frac": 0.0, "audio": {"has_audio": False}},
            "style_fidelity": {"checked": True, "style_fidelity_score": 0.91, "polarity_arc_match": 1.0, "cadence_gap": 0.01},
            "originality": {"originality_score": 1.0, "ok": True},
            "brand": {"brand_name": "클라우드펄스", "ok": True, "language": "ko", "user_assets_used": 1, "user_assets_total": 1},
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    srv = make_server(tmp_path, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1366, "height": 900}, locale="ko-KR")
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            # Empty studio checks (Korean default + EN toggle)
            page.goto(f"{base}/launch")
            page.wait_for_selector("[data-launch-title]")
            assert "SaaS 런치 영상 스튜디오" in page.locator("[data-launch-title]").inner_text()
            assert page.locator("[data-launch-form]").count() == 1
            assert page.locator("[data-launch-stages]").count() == 1
            assert page.locator("[data-launch-submit]").is_disabled()

            # Typing prompt unlocks submit
            page.locator("[data-launch-prompt]").fill("CloudPulse automation platform")
            assert not page.locator("[data-launch-submit]").is_disabled()

            # Language toggle KO <-> EN
            page.locator("[data-lang-toggle]").click()
            assert "SaaS Launch Video Studio" in page.locator("[data-launch-title]").inner_text()
            page.locator("[data-lang-toggle]").click()
            assert "SaaS 런치 영상 스튜디오" in page.locator("[data-launch-title]").inner_text()

            # Existing completed project loads player, blueprint, scorecard, and shot editor
            rerender_payloads: list[dict] = []

            def intercept_rerender(route):
                rerender_payloads.append(json.loads(route.request.post_data or "{}"))
                route.fulfill(
                    status=202,
                    content_type="application/json",
                    body=json.dumps({
                        "project": {"id": pid, "status": "done", "kind": "launch"},
                        "job": {"id": "jmock", "kind": "launch", "status": "done", "project_id": pid, "stage": "verify"},
                    }),
                )

            page.route(f"**/api/launch/projects/{pid}/rerender", intercept_rerender)
            page.goto(f"{base}/launch?project={pid}")
            page.wait_for_selector("[data-launch-player] video")
            assert f"/api/launch/projects/{pid}/artifact/out.mp4" in (page.locator("[data-launch-player] video").get_attribute("src") or "")
            assert page.locator("[data-launch-scorecard]").inner_text().find("91%") != -1
            assert page.locator("[data-launch-blueprint]").inner_text().find("snappy") != -1

            # Edit s1 copy and trigger re-render
            page.locator('[data-shot-tab="s1"]').click()
            page.locator('[data-shot-field="text"]').fill("수정된 런치 카피")
            page.locator("[data-launch-rerender]").click()
            page.wait_for_timeout(100)
            assert rerender_payloads
            assert rerender_payloads[0]["board"]["shots"][0]["params"]["text"] == "수정된 런치 카피"

            # Verify Library card links directly to /launch?project=<id>
            page.goto(f"{base}/library")
            page.wait_for_selector("#project-list .row")
            link = page.locator(f'a[href="/launch?project={pid}"]')
            assert link.count() >= 1

            assert page_errors == []
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
