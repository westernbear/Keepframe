"""Static-asset contracts: the committed SPA bundle is offline and complete, and every
literal i18n key the SPA uses exists in both dictionaries. (Copy and source-shape
checks live in the Vitest/browser suites, not here.)"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "keepframe" / "web" / "static"
SRC = ROOT / "frontend" / "src"
FORBIDDEN = (
    "cdn.tailwindcss.com",
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "lh3.googleusercontent.com",
    "material-symbols",
)


def spa_src(*names):
    """SPA sources under frontend/src, joined."""
    return "\n".join((SRC / name).read_text(encoding="utf-8") for name in names)


def bundle():
    """The committed SPA entry (app/index.html) and the /static/ paths of the assets it links."""
    html = (STATIC / "app" / "index.html").read_text(encoding="utf-8")
    return html, re.findall(r"(?:src|href)=\"/static/([^\"?#]+)", html)


I18N = SRC / "i18n"


def strings(lang):
    """The SPA's dictionary (frontend/src/i18n/<lang>.json)."""
    return json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))


def test_spa_dictionaries_have_the_same_keys():
    assert len(strings("ko")) > 400
    assert set(strings("ko")) == set(strings("en"))


def test_spa_bundle_is_offline():
    html, assets = bundle()
    assert any(a.endswith(".js") for a in assets) and any(a.endswith(".css") for a in assets)
    for name, text in [("app/index.html", html), *((a, (STATIC / a).read_text(encoding="utf-8"))
                                                    for a in assets if a.endswith((".js", ".css")))]:
        for bad in FORBIDDEN:
            assert bad not in text, f"{name} still loads {bad}"


def test_all_linked_runtime_assets_exist_locally():
    html, assets = bundle()
    for asset in assets:
        assert (STATIC / asset).is_file(), f"app/index.html links missing /static/{asset}"
        if asset.endswith(".css"):
            for ref in re.findall(r"url\(/static/([^)?#]+)", (STATIC / asset).read_text(encoding="utf-8")):
                assert (STATIC / ref).is_file(), f"{asset} links missing /static/{ref}"


def test_pages_include_logo_and_favicon():
    assert (STATIC / "logo.png").stat().st_size > 100
    assert (STATIC / "icon.png").stat().st_size > 100
    assert 'href="/static/icon.png"' in bundle()[0]


def test_i18n_keys_used_by_the_spa_exist_in_both_langs():
    # literal T('key') / Tf('key') calls; template keys are pinned by their own tests
    ko, en = strings("ko"), strings("en")
    used = set()
    for path in SRC.rglob("*.ts*"):
        if ".test." not in path.name:
            used.update(re.findall(r"""\bTf?\(\s*['"]([^'"]+)['"]""", path.read_text(encoding="utf-8")))
    assert len(used) > 200
    assert [k for k in sorted(used) if k not in ko or k not in en] == []


def test_agent_previews_render_only_text():
    # model-supplied preview values reach the page as React text, never as markup (field picking is in Vitest)
    for name in ("pages/agent/index.tsx", "pages/agent/chat.tsx", "pages/agent/ui.tsx",
                 "lib/agent-corrections.ts", "lib/agent-chat.ts"):
        src = spa_src(name)
        assert "dangerouslySetInnerHTML" not in src and "innerHTML" not in src, name


def test_ae_routes_and_keys_contract():
    ae = spa_src("pages/agent/ae-core.ts", "lib/ae.ts")
    assert set(re.findall(r"/api/ae/[a-z_/-]+", ae)) == {
        "/api/ae/codes", "/api/ae/devices", "/api/ae/devices/", "/api/ae/send", "/api/ae/state",
        "/api/ae/verify", "/api/ae/verify-image",
    }
    assert "visibilitychange" in ae
    for src in (ae, spa_src("pages/agent/ae-card.tsx")):
        assert "console." not in src and "innerHTML" not in src and "window.confirm" not in src
    ko, en = strings("ko"), strings("en")
    used = set(re.findall(r"""['"`](ae\.[A-Za-z0-9_.]+)""", spa_src("pages/agent/ae-card.tsx") + ae)) - {"ae.count."}
    # Dynamic job keys must also have both translations.
    used |= {f"ae.{value}" for value in (
        "sync", "render_frames", "render_final", "package", "queued", "running", "done", "failed", "superseded",
    )}
    used |= {f"ae.count.{value}" for value in ("created", "updated", "deleted")}
    used |= {f"ae.verify{value}" for value in (
        "", "Rendering", "Verifying", "Passed", "Differs", "Over", "Failed", "Interrupted",
        "Limits", "Frame", "AE", "KF", "Diff", "ImageAlt", "Masked",
    )}
    assert len(used) > 40
    for key in used:
        assert key in ko and key in en, key


def test_agent_and_ae_removed_copy_stays_unused():
    for key in ("ae.warnings", "ae.connected", "agent.toolCall", "agent.job"):
        assert key not in strings("ko") and key not in strings("en")
