import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def pages_url(tmp_path):
    output = os.environ.get("KEEPFRAME_PAGES_DIR")
    if not output:
        pytest.skip("Set KEEPFRAME_PAGES_DIR to a built Pages demo directory")
    site = Path(output).resolve(strict=True)
    (tmp_path / "Keepframe").symlink_to(site, target_is_directory=True)
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=tmp_path)) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}/Keepframe/"
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.browser
@pytest.mark.parametrize(("locale", "language"), [("en-US", "en"), ("ko-KR", "ko")])
def test_pages_demo_under_repository_path(pages_url, locale, language):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(locale=locale, viewport={"width": 1280, "height": 800})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("response", lambda response: errors.append(response.url) if response.status >= 400 else None)
        page.on("request", lambda request: errors.append(request.url) if request.method != "GET" else None)
        page.goto(pages_url)
        expect(page.locator("html")).to_have_attribute("lang", language)
        expect(page.locator("#demo-note")).to_be_visible()
        expect(page.locator("#orig-overlay [data-object-id] path").first).to_be_visible()
        expect(page.locator("#constraints-panel")).to_be_visible()
        expect(page.locator("#review-approve, #region-mode, #forms-panel")).to_have_count(0)

        item = page.locator("#element-list button").first
        item.click()
        expect(item).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#object-detail h2")).to_be_visible()
        page.locator("#step-fwd").click()
        expect(page.locator("#orig")).to_have_attribute("data-frame", "1")
        expect(page.locator("#orig-overlay")).to_have_attribute("data-frame", "1")

        page.locator("[data-lang-toggle]").click()
        expect(page.locator("html")).to_have_attribute("lang", "ko" if language == "en" else "en")
        assert page.url.startswith(pages_url)
        assert not errors
        browser.close()
