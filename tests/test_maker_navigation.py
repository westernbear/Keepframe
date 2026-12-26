import threading

import pytest
pytest.importorskip("playwright")


@pytest.mark.browser
def test_maker_pages_use_pipeline_without_top_menu(tmp_path):
    from playwright.sync_api import sync_playwright
    from keepframe.web.server import make_server

    pages = ("/", "/library", "/new", "/analyze", "/review", "/agent", "/launch")
    srv = make_server(tmp_path, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"], chromium_sandbox=False)
            page = browser.new_page(viewport={"width": 375, "height": 800}, locale="ko-KR")
            for path in pages:
                page.goto(base + path, wait_until="networkidle")
                assert page.locator("header nav, .maker-nav").count() == 0
                assert page.locator('header .header__brand[href="/"]').is_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if path == "/":
                    assert page.locator('.land-actions a[href="/new"]').is_visible()
                    assert page.locator('.land-actions a[href="/library"]').is_visible()
                    assert page.locator('footer a[href="/admin"]').is_visible()
                    assert page.locator('footer a[href="/launch"]').is_visible()
                if path == "/new":
                    assert page.locator("[data-file-input]").count() == 1
                    assert page.locator("[data-start-btn]").count() == 1
                elif path == "/analyze":
                    assert page.locator("[data-stage]").count() == 1
                elif path == "/review":
                    assert page.locator("#version-select").count() == 1
                    assert page.locator("#review-approve").count() == 1
                assert page.locator("[data-lang-toggle]:visible").count() == 1
                page.locator("[data-lang-toggle]").click()
                assert page.locator("html").get_attribute("lang") == "en"
                page.locator("[data-lang-toggle]").click()
                assert page.locator("html").get_attribute("lang") == "ko"
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.browser
def test_maker_defaults_to_english_for_non_korean_browser_locale(tmp_path):
    from playwright.sync_api import sync_playwright
    from keepframe.web.server import make_server

    srv = make_server(tmp_path, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"], chromium_sandbox=False)
            page = browser.new_page(viewport={"width": 1280, "height": 800}, locale="en-US")
            page.goto(base + "/", wait_until="networkidle")
            assert page.locator("html").get_attribute("lang") == "en"
            primary = page.locator('.land-actions a[href="/new"]')
            assert primary.inner_text().strip() == "New reference"
            assert page.locator('footer a[href="/admin"]').inner_text().strip() == "Admin"
            page.locator("[data-lang-toggle]").click()
            assert page.locator("html").get_attribute("lang") == "ko"
            assert primary.inner_text().strip() == "새 레퍼런스"
            primary.click()
            page.wait_for_selector('[data-workflow-step="ingest"][aria-current="step"]')
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
