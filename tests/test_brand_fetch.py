from __future__ import annotations

import json

import cv2
import numpy as np
import pytest

from keepframe.brand.fetch import fetch_brand
from keepframe.brand.schema import Brand, ColorEntry, LogoRef, save

URL = "https://example.com/"

HTML = """<!doctype html>
<html><head>
<title>Acme Cloud | Home</title>
<meta property="og:site_name" content="Acme Cloud">
<meta property="og:description" content="Acme Cloud launches analytics for teams. Try it today.">
<meta name="theme-color" content="#533Afd">
<link rel="manifest" href="/manifest.json">
<link rel="stylesheet" href="/style.css">
<link rel="icon" href="/icon.png">
<script type="application/ld+json">{"@context": "https://schema.org", "@type": "Organization", "logo": "https://assets.example.com/logo.png"}</script>
<style>.hero{color:#533afd}</style>
</head>
<body><header><img src="/header.png"></header></body></html>
"""

CSS = ".btn{color:#00ff88;background:#ffffff;border:1px solid #eeeeee}"
MANIFEST = {"theme_color": "#533afd", "background_color": "#0b1220"}


def _png() -> bytes:
    """A 64x64 solid mid-blue PNG (BGR), identical for every logo URL."""
    image = np.zeros((64, 64, 4), dtype=np.uint8)
    image[:, :, 0] = 204
    image[:, :, 1] = 102
    image[:, :, 2] = 51
    image[:, :, 3] = 255
    ok, buffer = cv2.imencode(".png", image)
    assert ok
    return buffer.tobytes()


PNG = _png()
PAGES = {
    URL: (200, "text/html; charset=utf-8", HTML.encode()),
    "https://example.com/manifest.json": (200, "application/json", json.dumps(MANIFEST).encode()),
    "https://example.com/style.css": (200, "text/css", CSS.encode()),
    "https://example.com/logo.png": (200, "image/png", PNG),
    "https://assets.example.com/logo.png": (200, "image/png", PNG),
    "https://example.com/icon.png": (200, "image/png", PNG),
    "https://example.com/header.png": (200, "image/png", PNG),
}


def _fetch(url: str, timeout: float) -> tuple[int, str, bytes]:
    return PAGES.get(url, (404, "text/plain", b"not found"))


def _hexes(brand: Brand) -> list[str]:
    return [entry.hex for entry in brand.colors]


def test_extracts_brand(tmp_path):
    brand = fetch_brand(URL, tmp_path, fetch_fn=_fetch)

    assert brand.name == "Acme Cloud"
    assert brand.description.startswith("Acme Cloud launches")
    assert brand.tagline == "Acme Cloud launches analytics for teams."

    assert brand.logo.source == "json_ld"
    assert brand.logo.file == "logo.png"
    assert brand.logo.format == "png"
    assert brand.logo.width == 64
    assert brand.logo.height == 64
    assert (tmp_path / "logo.png").is_file()

    hexes = _hexes(brand)
    assert "#533afd" in hexes
    assert "#00ff88" in hexes
    assert "#ffffff" not in hexes
    assert "#eeeeee" not in hexes
    assert "#0b1220" not in hexes
    assert hexes == sorted(hexes, key=lambda h: next(c.weight for c in brand.colors if c.hex == h), reverse=True)
    assert len(hexes) <= 8


def test_save_round_trips(tmp_path):
    brand = fetch_brand(URL, tmp_path, fetch_fn=_fetch)
    path = save(brand, tmp_path / "out")

    assert path == tmp_path / "out" / "brand.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema"] == "keepframe.brand/1"
    assert Brand.model_validate(data) == brand


def test_logo_fetch_failure_is_soft(tmp_path):
    # Review #10 fall-through: the first (json_ld) candidate's fetch fails, the next priority
    # candidate (icon) decodes and is kept — and logo_failed is recorded ONLY when no candidate
    # decodes, so it must NOT appear here (the old expectation `logo_failed in codes` predates
    # the fall-through and is changed for exactly this reason).
    def flaky(url: str, timeout: float) -> tuple[int, str, bytes]:
        if "logo" in url:
            raise OSError("network down")
        return _fetch(url, timeout)

    brand = fetch_brand(URL, tmp_path, fetch_fn=flaky)

    assert brand.name == "Acme Cloud"
    assert brand.logo.source == "icon"
    assert brand.logo.file == "logo.png"
    assert "logo_failed" not in brand.codes


def test_unreadable_first_logo_falls_through_to_next_candidate(tmp_path):
    """Review #10 remainder: a first candidate that fetches fine but does not DECODE
    (logo_unreadable) no longer stops the loop — the next priority candidate is kept."""
    def garbage_first(url: str, timeout: float) -> tuple[int, str, bytes]:
        if url == "https://assets.example.com/logo.png":
            return (200, "image/png", b"not a png at all")
        return _fetch(url, timeout)

    brand = fetch_brand(URL, tmp_path, fetch_fn=garbage_first)

    assert brand.logo.source == "icon"
    assert brand.logo.file == "logo.png"
    assert brand.logo.width == 64
    assert "logo_unreadable" in brand.codes
    assert "logo_failed" not in brand.codes
    assert cv2.imread(str(tmp_path / "logo.png")) is not None


def test_all_unreadable_logos_record_logo_failed(tmp_path):
    """Only when NO candidate decodes is logo_failed recorded (and no logo is kept)."""
    def garbage_all(url: str, timeout: float) -> tuple[int, str, bytes]:
        if url.endswith(".png"):
            return (200, "image/png", b"not a png at all")
        return _fetch(url, timeout)

    brand = fetch_brand(URL, tmp_path, fetch_fn=garbage_all)

    assert brand.logo.source == "none"
    assert brand.logo.file is None
    assert "logo_failed" in brand.codes


def test_main_fetch_failure_is_soft(tmp_path):
    def broken(url: str, timeout: float) -> tuple[int, str, bytes]:
        raise OSError("network down")

    brand = fetch_brand(URL, tmp_path, fetch_fn=broken)

    assert brand.url == URL
    assert "fetch_failed" in brand.codes
    assert brand.logo.source == "none"


def test_invalid_url_raises(tmp_path):
    with pytest.raises(ValueError):
        fetch_brand("ftp://example.com", tmp_path, fetch_fn=_fetch)


def test_brand_model_round_trip():
    brand = Brand(
        url="https://example.test",
        name="Example",
        tagline="A tagline.",
        description="A description.",
        logo=LogoRef(source="icon", file="logo.png", format="png", width=32, height=32),
        colors=[ColorEntry(hex="#112233", weight=0.5, source="css")],
        codes=["no_colors"],
    )
    data = brand.model_dump(by_alias=True)

    assert data["schema"] == "keepframe.brand/1"
    assert Brand.model_validate(data) == brand


def test_browser_module_imports():
    import keepframe.brand.browser  # noqa: F401  (Playwright must stay a lazy import)


OG_TITLE_HTML = """<!doctype html>
<html><head>
<title>Stripe | Financial Infrastructure to Grow Your Revenue</title>
<meta property="og:title" content="Stripe | Financial Infrastructure to Grow Your Revenue">
<meta name="theme-color" content="#635bff">
</head><body></body></html>
"""


def test_og_title_splits_name_and_tagline(tmp_path):
    """Real-site shape (stripe.com): og:title is 'Brand | tagline', so the name is the leading
    segment and the rest is tagline material ??never the whole title."""
    brand = fetch_brand(URL, tmp_path, fetch_fn=lambda url, timeout: (200, "text/html", OG_TITLE_HTML.encode()))
    assert brand.name == "Stripe"
    assert brand.tagline == "Financial Infrastructure to Grow Your Revenue"


def test_merge_fills_identity_and_unions_colors():
    from keepframe.brand.browser import merge

    static = Brand(url=URL, name="Acme", logo=LogoRef(source="json_ld", file="logo.png", format="png", width=64, height=64),
                   codes=["no_colors"])
    browser = Brand(url=URL, name="Acme | A tagline", tagline="A tagline.",
                    colors=[ColorEntry(hex="#635bff", weight=0.5, source="css"),
                            ColorEntry(hex="#533afd", weight=0.4, source="css")])
    merged = merge(static, browser)
    assert merged.name == "Acme"                       # static wins
    assert merged.tagline == "A tagline."              # filled from the browser read
    assert merged.logo.source == "json_ld"             # static logo kept
    assert [c.hex for c in merged.colors] == ["#635bff", "#533afd"]
    assert "no_colors" not in merged.codes             # cleared now that colours exist

    # dedupe by hex keeps the higher weight; the union stays capped by the schema validator
    merged2 = merge(merged, Brand(url=URL, colors=[ColorEntry(hex="#635bff", weight=0.9, source="css")]))
    assert sum(c.hex == "#635bff" for c in merged2.colors) == 1
    assert next(c for c in merged2.colors if c.hex == "#635bff").weight == 0.9
