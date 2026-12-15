from pathlib import Path

import json
import re
import pytest

STATIC = Path("keepframe/web/static")
SRC = Path("frontend/src")
ADMIN = SRC / "pages/admin"
FORBIDDEN = ("cdn.tailwindcss.com", "fonts.googleapis.com", "lh3.googleusercontent.com", "material-symbols")
SHELL_PAGES = ("tenants", "queue", "quarantine", "audit", "llm")   # login.tsx is the only admin page without the shell


def src(*names):
    return "\n".join((SRC / name).read_text(encoding="utf-8") for name in names)


def admin_src(*pages):
    return src(*(f"pages/admin/{page}.tsx" for page in pages))


def test_admin_pages_offline():
    """The built SPA (which serves the admin pages) and its sources load no CDN fonts, Tailwind or icon hosts."""
    app = STATIC / "app"
    files = [app / "index.html", *app.glob("assets/*.js"), *app.glob("assets/*.css"),
             *SRC.rglob("*.ts"), *SRC.rglob("*.tsx"), *SRC.rglob("*.css")]
    for path in files:
        text = path.read_text(encoding="utf-8")
        for bad in FORBIDDEN:
            assert bad not in text, f"{path} {bad}"




@pytest.mark.browser
def test_admin_navigation_is_reachable_and_dense_data_scrolls_on_mobile(tmp_path):
    pytest.importorskip("playwright")
    from keepframe.admin.auth import MemoryAuth
    from keepframe.admin.memory import MemoryAdmin
    from keepframe.web.server import make_server
    from playwright.sync_api import sync_playwright
    import threading

    auth = MemoryAuth({"operator@example.test": "safe-test-password"})
    session_id = auth.login("operator@example.test", "safe-test-password")
    server = make_server(tmp_path, port=0, admin=True, admin_svc=MemoryAdmin(), admin_auth=auth)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=["--no-sandbox"], chromium_sandbox=False)
            page = browser.new_page(viewport={"width": 375, "height": 812}, locale="ko-KR")
            page.context.add_cookies([{"name": "keepframe_admin", "value": session_id, "url": base}])
            page.goto(base + "/admin")
            assert page.get_by_label("이메일").is_visible()
            assert page.get_by_label("비밀번호").is_visible()
            assert page.locator("#email").evaluate("el => el.getBoundingClientRect().height >= 44")
            assert page.locator("#password").evaluate("el => el.getBoundingClientRect().height >= 44")
            assert page.locator('a[href="/"]').first.is_visible()
            assert "dev-admin" not in page.content() and "mina@keepframe.app" not in page.content()
            for route in ("/admin/tenants", "/admin/queue", "/admin/quarantine", "/admin/audit", "/admin/llm"):
                page.goto(base + route)
                page.wait_for_load_state("networkidle")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), route
                for label in ("테넌트", "작업 큐", "검역", "감사 로그", "LLM"):
                    assert page.get_by_role("link", name=label).count() == 1, (route, label)
                assert page.locator("nav a").evaluate_all("links => links.every(el => { const r=el.getBoundingClientRect(); return r.width >= 44 && r.height >= 44 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight; })"), route
                assert page.locator("nav a").last.evaluate("el => { el.focus(); const style=getComputedStyle(el); return style.outlineStyle !== 'none' && style.outlineWidth !== '0px'; }"), route
            for route, table in (
                ("/admin/queue", ".data-table"),
                ("/admin/audit", ".audit-table"),
            ):
                page.goto(base + route)
                page.wait_for_load_state("networkidle")
                assert page.locator(table).evaluate("el => { const r=el.parentElement; return r.scrollWidth >= r.clientWidth && ['auto', 'scroll'].includes(getComputedStyle(r).overflowX); }"), route
            for route, selector in (("/admin/tenants", "#tenant-rows"), ("/admin/quarantine", ".quarantine-rows-scroll")):
                page.goto(base + route)
                page.wait_for_load_state("networkidle")
                assert page.locator(selector).is_visible(), route
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.browser
def test_admin_data_rows_support_keyboard_selection(tmp_path):
    pytest.importorskip("playwright")
    from keepframe.admin.auth import MemoryAuth
    from keepframe.admin.memory import MemoryAdmin
    from keepframe.web.server import make_server
    from playwright.sync_api import sync_playwright
    import threading

    auth = MemoryAuth({"operator@example.test": "safe-test-password"})
    session_id = auth.login("operator@example.test", "safe-test-password")
    server = make_server(tmp_path, port=0, admin=True, admin_svc=MemoryAdmin(), admin_auth=auth)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=["--no-sandbox"], chromium_sandbox=False)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.context.add_cookies([{"name": "keepframe_admin", "value": session_id, "url": base}])
            for route, selector, selected_class in (
                ("/admin/tenants", ".admin-table-row", "admin-table-row--selected"),
                ("/admin/queue", "#job-rows tr", "row-selected"),
                ("/admin/quarantine", ".quarantine-row", "quarantine-row--selected"),
            ):
                page.goto(base + route)
                row = page.locator(selector).first
                assert row.evaluate("el => el.tabIndex >= 0"), route
                row.focus()
                row.press("Enter")
                page.wait_for_timeout(30)
                if selected_class not in (row.get_attribute("class") or ""):
                    assert page.locator(selector).first.get_attribute("class") and selected_class in page.locator(selector).first.get_attribute("class"), route
            browser.close()
    finally:
        server.shutdown()
        server.server_close()





MAKER_PAGES = ("landing", "library", "ingest", "analyze", "review", "agent")




