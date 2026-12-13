from __future__ import annotations

import re
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import Optional

from ..log import get
from .fetch import (
    _clean_title,
    _default_fetch,
    _first_sentence,
    _host,
    _rank,
    _save_logo,
    _split_title,
    _validate_url,
    _validate_outbound,
    colors_in,
)
from .schema import Brand

log = get(__name__)

_JS = """() => {
  const meta = {};
  document.querySelectorAll('meta').forEach((m) => {
    const key = (m.getAttribute('name') || m.getAttribute('property') || '').toLowerCase();
    const content = m.getAttribute('content');
    if (key && content && !(key in meta)) meta[key] = content;
  });
  const styles = [];
  for (const el of Array.from(document.querySelectorAll('body *'))) {
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    const s = getComputedStyle(el);
    styles.push([s.color, s.backgroundColor, s.fontFamily]);
    if (styles.length >= 300) break;
  }
  let logo = null;
  const region = document.querySelector('header, nav');
  if (region) {
    const imgs = Array.from(region.querySelectorAll('img'));
    const match = imgs.find((img) =>
      (((img.className || '') + ' ' + (img.src || '') + ' ' + (img.alt || '')).toLowerCase().includes('logo')));
    const chosen = match || imgs[0];
    if (chosen && chosen.src) logo = chosen.src;
  }
  return { meta, styles, logo, title: document.title };
}"""


_LOCAL_HOST_RE = re.compile(
    r"^(localhost|.*\.local|.*\.internal|127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|\[?::1\]?)",
    re.I,
)


def _block_private(route):
    """Subresource policy for the untrusted page: private/local hosts never get a request. Hostname
    pattern only (ponytail: DNS-level checks + rebinding need a validating proxy)."""
    try:
        host = urllib.parse.urlparse(route.request.url).hostname or ""
    except Exception:
        route.abort()
        return
    if _LOCAL_HOST_RE.match(host):
        route.abort()
        return
    route.continue_()


def browser_extract(url: str, out_dir: Path, *, timeout: float = 30.0) -> Optional[Brand]:
    """Render `url` in headless Chromium and read its brand identity; None on any browser failure.
    The page is untrusted input: its top URL must be a public host and its subresources are blocked
    from private/local hosts."""
    try:
        _validate_url(url)   # scheme + outbound host policy
        _validate_outbound(url)
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.route("**/*", _block_private)
                page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
                data = page.evaluate(_JS)
            finally:
                browser.close()
    except Exception:
        log.warning("brand: browser_failed")
        return None

    try:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        meta = {str(key).lower(): str(value) for key, value in (data.get("meta") or {}).items()}
        brand = Brand(url=url)
        og_site = meta.get("og:site_name")
        og_title = meta.get("og:title")
        og_tagline = ""
        if og_site:
            brand.name = og_site.strip()
        elif og_title:
            brand.name, og_tagline = _split_title(og_title)
            brand.name = brand.name or _clean_title(str(data.get("title") or "")) or _host(url)
        else:
            brand.name = _clean_title(str(data.get("title") or "")) or _host(url)
        brand.description = meta.get("og:description") or meta.get("description") or ""
        brand.tagline = _first_sentence(brand.description) or og_tagline

        counts: Counter[str] = Counter()
        for style in data.get("styles") or []:
            for value in list(style)[:2]:  # computed color + background-color
                counts.update(colors_in(str(value)))
        total = sum(counts.values())
        entries: list[tuple[str, float, str]] = (
            [(hex_color, 0.5 * count / total, "css") for hex_color, count in counts.items()] if total else []
        )

        logo_url = data.get("logo")
        logo_color: Optional[str] = None
        if logo_url:
            try:
                status, content_type, body = _default_fetch(urllib.parse.urljoin(url, str(logo_url)), timeout)
                if status >= 400 or not body:
                    raise ValueError("logo status")
                brand.logo, logo_color, extra = _save_logo(body, content_type, out_dir, "header_img",
                                                           stem="logo-browser")
                brand.codes.extend(extra)
            except Exception:
                log.warning("brand: logo_failed")
                brand.codes.append("logo_failed")
        if logo_color:
            entries.append((logo_color, 0.4, "logo"))
        brand.colors = _rank(entries)
        if not brand.colors:
            brand.codes.append("no_colors")
        return brand
    except Exception:
        log.warning("brand: browser_failed")
        return None


def merge(base: Brand, extra: Brand) -> Brand:
    """Fill `base`'s missing identity from `extra` (the browser read): the static read wins where it
    has a field, colours dedupe by hex keeping the higher weight, and `no_colors` clears when the
    merge found some. This is how a JS-shell site (static CSS/manifest unreadable) still gets a palette."""
    out = base.model_copy(deep=True)
    out.name = out.name or extra.name
    out.tagline = out.tagline or extra.tagline
    out.description = out.description or extra.description
    if out.logo.source == "none" and extra.logo.source != "none":
        out.logo = extra.logo.model_copy()
    by_hex = {entry.hex: entry for entry in out.colors}
    for entry in extra.colors:
        seen = by_hex.get(entry.hex)
        if seen is None or entry.weight > seen.weight:
            by_hex[entry.hex] = entry
    out.colors = sorted(by_hex.values(), key=lambda entry: entry.weight, reverse=True)[:8]
    if out.colors:
        out.codes = [code for code in out.codes if code != "no_colors"]
    out.codes = list(dict.fromkeys(out.codes + extra.codes))
    return out
