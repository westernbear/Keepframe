import json
import pytest

from keepframe.session.reply import AssistantReply
from keepframe.session.store import llm_history
from tests.support import agent_project, post_json, start


def test_pipeline_guidance_uses_scene_history_without_editing(tmp_path, monkeypatch):
    root, scene = agent_project(tmp_path)
    calls = []

    class Advisor:
        def complete(self, messages, tools):
            assert not tools
            calls.append(messages)
            return AssistantReply(content="Inspect the timing.", tool_calls=[{"name": "edit"}])

    monkeypatch.setattr("keepframe.web.server.make_llm", lambda *_: Advisor())
    server = start(tmp_path / "ws")
    try:
        payload = {"project": "p1", "scene": scene.id, "phase": "review", "frame": 1,
                   "element": scene.elements[0].id, "message": "What should I check?"}
        for field, invalid in [("frame", scene.frames), ("element", "missing"), ("v", "unknown"), ("phase", "publish")]:
            assert post_json(server, "/api/agent", {**payload, field: invalid})[0] == 400
        assert not calls
        code, response = post_json(server, "/api/agent", payload)
        assert code == 200 and response["tool_calls"] == [] and response["status"] == "done"
        assert scene.elements[0].id in calls[0][0]["content"] and "bbox_xyxy_px" in calls[0][0]["content"]
        assert llm_history(root, scene.id)[-1]["content"] == "Inspect the timing."
        assert post_json(server, "/api/agent", payload)[0] == 200
        assert calls[1][1:3] == llm_history(root, scene.id)[:2]
    finally:
        server.shutdown()
        server.server_close()


def test_analysis_can_use_agent_before_scene_exists(tmp_path, monkeypatch):
    root = tmp_path / "p1"
    root.mkdir()
    (root / "meta.json").write_text(json.dumps({"id": "p1", "status": "analyzing"}))

    class Advisor:
        def complete(self, messages, tools):
            assert not tools and "analyzing" in messages[0]["content"]
            return AssistantReply(content="Analysis is running.")

    monkeypatch.setattr("keepframe.web.server.make_llm", lambda *_: Advisor())
    server = start(tmp_path)
    try:
        payload = {"project": "p1", "phase": "analyze", "message": "Status?"}
        code, response = post_json(server, "/api/agent", payload)
        assert code == 200 and response["reply"] == "Analysis is running."
        assert llm_history(root, "s1")[0]["content"] == "Status?"
        assert not (root / "project.json").exists()
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.browser
def test_agent_history_across_pipeline(tmp_path, monkeypatch):
    from playwright.sync_api import sync_playwright, expect
    from tests.support import seed_agent

    class Advisor:
        def complete(self, messages, tools):
            assert not tools
            return AssistantReply(content="Check the first keyframe." if "review timing" in messages[-1]["content"] else "Check the selected layer.")

    monkeypatch.setattr("keepframe.web.server.make_llm", lambda *_: Advisor())
    server, _ = seed_agent(tmp_path)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 375, "height": 812}, reduced_motion="reduce", locale="ko-KR")
            page.set_default_timeout(10000)
            job = {"id": "j1", "status": "running", "project_id": "p1", "stage": "tracking"}
            page.route("**/api/projects", lambda route: route.fulfill(json={"projects": [{"id": "p1", "job_id": "j1"}]}))
            page.route("**/api/jobs/j1", lambda route: route.fulfill(json=job))
            page.route("**/filmstrip**", lambda route: route.fulfill(json={"frames": []}))
            page.goto(base + "/analyze?project=p1")
            expect(page.locator("#agent-tools-toggle")).to_have_count(0)
            page.locator("#agent-input").fill("How should I review timing?")
            page.locator("#agent-send").click()
            expect(page.locator("#agent-log")).to_contain_text("Check the first keyframe.")
            job["status"] = "done"
            page.wait_for_url("**/review?*")
            expect(page.locator("#agent-log")).to_contain_text("Check the first keyframe.")
            expect(page.locator("#agent-attach-btn")).to_have_count(0)
            page.locator("#agent-input").fill("What about this layer?")
            page.locator("#agent-input").press("Control+Enter")
            expect(page.locator("#agent-log")).to_contain_text("Check the selected layer.")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator("#review-approve").click()
            page.locator("[data-confirm-ok]").click()
            page.wait_for_url("**/agent?*")
            expect(page.locator("#agent-log")).to_contain_text("Check the selected layer.")
            expect(page.locator("#agent-tools-toggle")).to_be_visible()
            expect(page.locator('[data-workflow-step="edit"]')).to_have_attribute("aria-current", "step")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
