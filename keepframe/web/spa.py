"""SPA shell serving: the built index plus the Accept-Language default language it carries."""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).parent / "static"
_SUPPORTED_LANGS = {"ko", "en"}

PAGES = {  # pages ported to the React SPA serve its index; the rest still serve their legacy HTML
    "/": "app/index.html",
    "/library": "app/index.html",
    "/new": "app/index.html",
    "/launch": "app/index.html",
    "/analyze": "app/index.html",
    "/review": "app/index.html",
    "/agent": "app/index.html",
}


def detect_lang(accept_language: str | None) -> str:
    """Pick 'ko' or 'en' from an HTTP Accept-Language header, defaulting to 'en'."""
    if not accept_language:
        return "en"
    candidates: list[tuple[float, int, str]] = []
    for idx, raw in enumerate(accept_language.split(",")):
        parts = [p.strip() for p in raw.split(";") if p.strip()]
        if not parts:
            continue
        base = parts[0].lower().split("-", 1)[0]
        if base not in _SUPPORTED_LANGS:
            continue
        q = 1.0
        valid_q = True
        for param in parts[1:]:
            if param.lower().startswith("q="):
                try:
                    q = float(param[2:].strip())
                except ValueError:
                    valid_q = False
                break
        if not valid_q or not 0.0 < q <= 1.0:
            continue
        candidates.append((q, -idx, base))
    if not candidates:
        return "en"
    candidates.sort(reverse=True)
    return candidates[0][2]


def render_spa_html(path: Path, accept_language: str | None) -> bytes:
    """Inject the Accept-Language detected default language into the SPA shell HTML."""
    lang = detect_lang(accept_language)
    html = path.read_text(encoding="utf-8")
    if '<html lang="en"' in html:
        html = html.replace('<html lang="en"', f'<html lang="{lang}" data-default-lang="{lang}"', 1)
    else:  # shell markup changed: tag the <html> element instead of silently keeping the bundled default
        html = re.sub(r"<html([^>]*)>", rf'<html\1 data-default-lang="{lang}"', html, count=1)
    return html.encode("utf-8")
