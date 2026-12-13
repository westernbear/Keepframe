from __future__ import annotations

import colorsys
import ipaddress
import json
import math
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from ..log import get
from .schema import Brand, ColorEntry, LogoRef, normalize_hex

log = get(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; Keepframe/0.1)"
FetchFn = Callable[[str, float], tuple[int, str, bytes]]
_MAX_BODY = 8 << 20        # encoded bytes per response: fetched documents are untrusted input
_MAX_REDIRECTS = 3


def _host_allowed(host: str) -> bool:
    """Outbound trust boundary (SSRF): the fetched document controls manifest/logo/redirect URLs,
    so every hop must be a public HTTP(S) host. Resolves the name and rejects loopback, private,
    link-local, reserved and unspecified addresses. DNS-rebinding between check and connect is a
    documented residual (ponytail: upgrade to a validating resolver or proxy if brand fetch ever
    runs server-side against third-party URLs)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified
                or ip.is_reserved or ip.is_multicast):
            return False
    return True


def _validate_outbound(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("outbound url must be http(s) with a host")
    if not _host_allowed(parsed.hostname):
        raise ValueError(f"outbound url host is not public: {parsed.hostname}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects are followed MANUALLY so every hop passes the outbound policy."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)

_META_KEYS = {"og:site_name", "og:title", "og:image", "description", "og:description", "theme-color"}
_HEX_RE = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})(?![0-9a-fA-F])")
_RGB_RE = re.compile(
    r"rgba?\(\s*([0-9.]+%?)\s*[, ]\s*([0-9.]+%?)\s*[, ]\s*([0-9.]+%?)\s*(?:[,/]\s*([0-9.]+%?)\s*)?\)",
    re.I,
)
_SVG_WIDTH_RE = re.compile(r"<svg[^>]*\bwidth\s*=\s*[\"']\s*([0-9.]+)", re.I)
_SVG_HEIGHT_RE = re.compile(r"<svg[^>]*\bheight\s*=\s*[\"']\s*([0-9.]+)", re.I)
_SVG_VIEWBOX_RE = re.compile(
    r"viewBox\s*=\s*[\"']\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)", re.I
)


# --------------------------------------------------------------------------- fetch


def _default_fetch(url: str, timeout: float) -> tuple[int, str, bytes]:
    """GET `url` under the outbound trust boundary; an HTTP error is a status tuple (the caller
    decides), other URL errors propagate. Redirects are followed manually (max 3) so every hop is
    policy-checked, and response bodies are capped at _MAX_BODY bytes."""
    current = url
    for _ in range(_MAX_REDIRECTS + 1):
        _validate_outbound(current)
        request = urllib.request.Request(current, headers={"User-Agent": USER_AGENT})
        try:
            with _OPENER.open(request, timeout=timeout) as response:
                body = response.read(_MAX_BODY + 1)
                if len(body) > _MAX_BODY:
                    raise ValueError("response exceeds the size limit")
                return response.status, response.headers.get("Content-Type", ""), body
        except urllib.error.HTTPError as exc:
            location = exc.headers.get("Location") if exc.headers else None
            if exc.code in (301, 302, 303, 307, 308) and location:
                current = urllib.parse.urljoin(current, location)
                continue
            try:
                body = exc.read(_MAX_BODY + 1)
            except Exception:
                body = b""
            content_type = exc.headers.get("Content-Type", "") if exc.headers else ""
            return exc.code, content_type, body
    raise ValueError("too many redirects")


def _validate_url(url: str) -> None:
    if not isinstance(url, str):
        raise ValueError("invalid url")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("invalid url")
    _validate_outbound(url)   # the top-level page is untrusted input too: public hosts only


# --------------------------------------------------------------------------- html


class _PageParser(HTMLParser):
    """Collect the handful of head/body facts brand extraction needs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.meta: dict[str, str] = {}
        self.links: list[tuple[str, str]] = []
        self.json_ld: list[str] = []
        self.styles: list[str] = []
        self.header_img: Optional[str] = None
        self._title: Optional[list[str]] = None
        self._script: Optional[list[str]] = None
        self._style: Optional[list[str]] = None
        self._regions = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        tag = tag.lower()
        values = {key.lower(): (value or "") for key, value in attrs}
        if tag in ("header", "nav"):
            self._regions += 1
        if tag == "title":
            self._title = []
        elif tag == "meta":
            key = (values.get("name") or values.get("property") or "").strip().lower()
            content = values.get("content", "").strip()
            if key in _META_KEYS and content and key not in self.meta:
                self.meta[key] = content
        elif tag == "link":
            href = values.get("href", "").strip()
            rel = values.get("rel", "").strip().lower()
            if href and rel:
                self.links.append((rel, href))
        elif tag == "script" and values.get("type", "").strip().lower() == "application/ld+json":
            self._script = []
        elif tag == "style":
            self._style = []
        elif tag == "img" and self._regions and self.header_img is None:
            src = values.get("src", "").strip()
            if src:
                self.header_img = src

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("header", "nav"):
            self._regions = max(0, self._regions - 1)
        elif tag == "title" and self._title is not None:
            self.title = " ".join("".join(self._title).split())
            self._title = None
        elif tag == "script" and self._script is not None:
            self.json_ld.append("".join(self._script))
            self._script = None
        elif tag == "style" and self._style is not None:
            self.styles.append("".join(self._style))
            self._style = None

    def handle_data(self, data: str) -> None:
        if self._title is not None:
            self._title.append(data)
        if self._script is not None:
            self._script.append(data)
        if self._style is not None:
            self._style.append(data)


# --------------------------------------------------------------------------- colours


def _rgb_hex(red: float, green: float, blue: float) -> str:
    channels = (max(0, min(255, round(value))) for value in (red, green, blue))
    return "#%02x%02x%02x" % tuple(channels)


def _channel(text: str) -> float:
    return float(text[:-1]) * 255.0 / 100.0 if text.endswith("%") else float(text)


def colors_in(text: str) -> list[str]:
    """Every `#hex` and `rgb()/rgba()` colour in `text`, normalized to lowercase `#rrggbb`."""
    found = [normalize_hex("#" + match.group(1)) for match in _HEX_RE.finditer(text)]
    for match in _RGB_RE.finditer(text):
        try:
            red, green, blue = (_channel(match.group(index)) for index in (1, 2, 3))
            alpha = match.group(4)
            if alpha is not None and _channel(alpha) == 0:
                continue
        except ValueError:
            continue
        found.append(_rgb_hex(red, green, blue))
    return found


def _brandish(hex_color: str) -> bool:
    """True for saturated, mid-bright colors; near-grey, near-black and near-white are dropped."""
    red, green, blue = (int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5))
    _, saturation, _ = colorsys.rgb_to_hsv(red, green, blue)
    # The brightness gates use HSL lightness, not HSV value: literal HSV value
    # (max channel) rejects bright brand colors (#533afd -> 0.992, #00ff88 -> 1.0)
    # and keeps near-black backgrounds (#0b1220 -> 0.125), which is the opposite
    # of what "saturated brand color" means. Lightness keeps mid-tone hues and
    # drops both extremes.
    lightness = colorsys.rgb_to_hls(red, green, blue)[1]
    return saturation >= 0.15 and 0.12 <= lightness <= 0.92


def _rank(entries: list[tuple[str, float, str]]) -> list[ColorEntry]:
    """Filter, dedupe (max weight wins), sort by weight desc and cap at eight."""
    best: dict[str, tuple[float, str]] = {}
    for hex_color, weight, source in entries:
        if not _brandish(hex_color):
            continue
        if hex_color not in best or weight > best[hex_color][0]:
            best[hex_color] = (weight, source)
    ranked = sorted(best.items(), key=lambda item: item[1][0], reverse=True)[:8]
    return [ColorEntry(hex=hex_color, weight=weight, source=source) for hex_color, (weight, source) in ranked]


# --------------------------------------------------------------------------- logo


def _is_svg(content_type: str, body: bytes) -> bool:
    if "svg" in (content_type or "").lower():
        return True
    head = body.lstrip()[:512].lower()
    return (head.startswith(b"<?xml") or head.startswith(b"<svg")) and b"<svg" in body.lower()


def _svg_size(body: bytes) -> tuple[Optional[int], Optional[int]]:
    text = body[:8192].decode("utf-8", "ignore")
    # Malformed dimensions ("1.2.3", 1e999-digit strings) must degrade, never overflow (review).
    def _dim(raw: str) -> int:
        value = float(raw)
        if not math.isfinite(value) or value > 1e6:
            raise ValueError("unreasonable svg dimension")
        return max(1, round(value))

    width = _SVG_WIDTH_RE.search(text)
    height = _SVG_HEIGHT_RE.search(text)
    if width and height:
        return _dim(width.group(1)), _dim(height.group(1))
    view = _SVG_VIEWBOX_RE.search(text)
    if view:
        return _dim(view.group(1)), _dim(view.group(2))
    return None, None


def _decode(body: bytes):
    return cv2.imdecode(np.frombuffer(body, dtype=np.uint8), cv2.IMREAD_UNCHANGED)


def _dominant(image) -> Optional[str]:
    """Alpha-weighted dominant colour of a decoded BGR/BGRA image."""
    if image is None or image.size == 0:
        return None
    if image.ndim == 2:
        blue = green = red = image
        alpha = np.full(image.shape, 255, dtype=np.uint8)
    elif image.shape[2] == 4:
        blue, green, red, alpha = cv2.split(image)
    else:
        blue, green, red = cv2.split(image)
        alpha = np.full(blue.shape, 255, dtype=np.uint8)
    if int(alpha.max()) == 0:
        return None
    keys = ((blue.astype(np.int32) >> 4) << 8) | ((green.astype(np.int32) >> 4) << 4) | (red.astype(np.int32) >> 4)
    weights = np.bincount(keys.ravel(), weights=alpha.ravel().astype(np.float64), minlength=4096)
    bucket = int(weights.argmax())
    mask = keys == bucket
    total = float(alpha[mask].astype(np.float64).sum())
    if total <= 0:
        return None
    channels = [float((part[mask] * alpha[mask]).sum() / total) for part in (red, green, blue)]
    return _rgb_hex(*channels)


def _save_logo(body: bytes, content_type: str, out_dir: Path, source: str, *, stem: str = "logo") -> tuple[LogoRef, Optional[str], list[str]]:
    """Write the logo under `<stem>.png/.svg`; return its ref, its dominant colour and soft-failure
    codes. The `stem` keeps concurrent extraction paths from clobbering each other's bytes (the
    browser fallback writes "logo-browser" so a static logo survives the merge decision)."""
    codes: list[str] = []
    if _is_svg(content_type, body):
        (out_dir / f"{stem}.svg").write_bytes(body)
        try:
            width, height = _svg_size(body)
        except (ValueError, ZeroDivisionError):
            width = height = 0   # malformed dimensions: still try a fixed-size raster below
        target_w = 512
        target_h = max(1, round(target_w * height / width)) if width and height else target_w
        try:
            from ..edit.svgraster import rasterize_svg

            png = rasterize_svg(body, target_w, target_h)
            (out_dir / f"{stem}.png").write_bytes(png)
            image = _decode(png)
            if image is None:
                codes.append("logo_unreadable")
                return LogoRef(source=source, file=f"{stem}.png", format="png"), None, codes
            return (
                LogoRef(source=source, file=f"{stem}.png", format="png", width=image.shape[1], height=image.shape[0]),
                _dominant(image),
                codes,
            )
        except Exception:
            log.warning("brand: svg_raster_failed")
            codes.append("svg_raster_failed")
            return LogoRef(source=source, file=f"{stem}.svg", format="svg", width=width or 0, height=height or 0), None, codes
    (out_dir / f"{stem}.png").write_bytes(body)
    image = _decode(body)
    if image is None:
        log.warning("brand: logo_unreadable")
        codes.append("logo_unreadable")
        return LogoRef(source=source, file=f"{stem}.png"), None, codes
    return (
        LogoRef(source=source, file=f"{stem}.png", format="png", width=image.shape[1], height=image.shape[0]),
        _dominant(image),
        codes,
    )


def _find_logo(node: object) -> Optional[str]:
    """First `logo` value (string or `{"url": ...}`) anywhere in a parsed JSON-LD document."""
    if isinstance(node, dict):
        if "logo" in node:
            value = node["logo"]
            if isinstance(value, str) and value:
                return value
            if isinstance(value, dict):
                for key in ("url", "contentUrl", "@id"):
                    candidate = value.get(key)
                    if isinstance(candidate, str) and candidate:
                        return candidate
        for value in node.values():
            found = _find_logo(value)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find_logo(value)
            if found:
                return found
    return None


# --------------------------------------------------------------------------- text


def _clean_title(title: str) -> str:
    """`Acme Cloud | Home` / `Home – Acme Cloud` -> the leading segment, trailing site parts stripped."""
    parts = re.split(r"\s+[|\u2013\u2014]\s+", title.strip())
    return parts[0].strip() if parts else ""


def _split_title(value: str) -> tuple[str, str]:
    """`Stripe | Financial Infrastructure...` -> ("Stripe", "Financial Infrastructure...").
    og:title conventions put the brand first, so the remainder is tagline material."""
    parts = [part.strip() for part in re.split(r"\s+[|\u2013\u2014]\s+", value.strip()) if part.strip()]
    if not parts:
        return "", ""
    return parts[0], " ".join(parts[1:])


def _first_sentence(text: str) -> str:
    text = " ".join(text.split())
    if not text:
        return ""
    return re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0][:120].rstrip()


def _host(url: str) -> str:
    host = urllib.parse.urlparse(url).netloc
    return host[4:] if host.lower().startswith("www.") else host


def _link_url(page: _PageParser, base: str, *rels: str) -> Optional[str]:
    wanted = set(rels)
    for rel, href in page.links:
        if wanted & set(rel.replace(",", " ").split()):
            return urllib.parse.urljoin(base, href)
    return None


# --------------------------------------------------------------------------- brand


def _finish(brand: Brand, codes: list[str]) -> Brand:
    brand.codes = list(dict.fromkeys(codes))
    return brand


def fetch_brand(
    url: str,
    out_dir: Path,
    *,
    fetch_fn: Optional[FetchFn] = None,
    timeout: float = 15.0,
    max_css: int = 3,
) -> Brand:
    """Fetch a site's brand identity (name, tagline, description, logo, colors) without ever raising on
    network or parsing problems: partial results carry failure codes instead."""
    _validate_url(url)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fetch = fetch_fn or _default_fetch
    codes: list[str] = []
    brand = Brand(url=url, logo=LogoRef(source="none"))

    try:
        status, _, body = fetch(url, timeout)
    except Exception as exc:
        log.warning("brand: fetch_failed (%s)", type(exc).__name__)
        codes.append("fetch_failed")
        return _finish(brand, codes)
    if status >= 400:
        log.warning("brand: fetch_failed (HTTP %s)", status)
        codes.append("fetch_failed")
        return _finish(brand, codes)

    page = _PageParser()
    try:
        page.feed(body.decode("utf-8", "replace"))
        page.close()
    except Exception:
        log.warning("brand: html_parse_failed")
        codes.append("html_parse_failed")

    og_site = page.meta.get("og:site_name")
    og_title = page.meta.get("og:title")
    og_tagline = ""
    if og_site:
        brand.name = og_site.strip()
    elif og_title:
        brand.name, og_tagline = _split_title(og_title)
        brand.name = brand.name or _clean_title(page.title) or _host(url)
    else:
        brand.name = _clean_title(page.title) or _host(url)
    brand.description = page.meta.get("og:description") or page.meta.get("description") or ""
    brand.tagline = _first_sentence(brand.description) or og_tagline

    entries: list[tuple[str, float, str]] = []

    if page.meta.get("theme-color"):
        for hex_color in colors_in(page.meta["theme-color"]):
            entries.append((hex_color, 1.0, "meta"))

    manifest_url = _link_url(page, url, "manifest")
    if manifest_url:
        try:
            status, _, raw = fetch(manifest_url, timeout)
            if status >= 400:
                raise ValueError("manifest status")
            manifest = json.loads(raw.decode("utf-8", "replace"))
            if not isinstance(manifest, dict):
                raise ValueError("manifest shape")
            for key in ("theme_color", "background_color"):
                value = manifest.get(key)
                if isinstance(value, str):
                    entries.extend((hex_color, 0.9, "manifest") for hex_color in colors_in(value))
            extra = manifest.get("colors")
            if isinstance(extra, list):
                for item in extra:
                    value = item if isinstance(item, str) else item.get("color") if isinstance(item, dict) else None
                    if isinstance(value, str):
                        entries.extend((hex_color, 0.9, "manifest") for hex_color in colors_in(value))
        except Exception:
            log.warning("brand: manifest_failed")
            codes.append("manifest_failed")

    css_texts = list(page.styles)
    stylesheet_urls = [
        urllib.parse.urljoin(url, href)
        for rel, href in page.links
        if "stylesheet" in rel.replace(",", " ").split()
    ]
    host = urllib.parse.urlparse(url).netloc.lower()
    attempts = 0
    for stylesheet_url in stylesheet_urls:
        if attempts >= max_css:
            break
        if urllib.parse.urlparse(stylesheet_url).netloc.lower() != host:
            continue
        attempts += 1
        try:
            status, _, raw = fetch(stylesheet_url, timeout)
            if status >= 400:
                raise ValueError("css status")
            css_texts.append(raw.decode("utf-8", "replace"))
        except Exception:
            log.warning("brand: css_failed")
            codes.append("css_failed")
    css_colors = [hex_color for text in css_texts for hex_color in colors_in(text)]
    total = len(css_colors)
    if total:
        entries.extend((hex_color, 0.5 * count / total, "css") for hex_color, count in Counter(css_colors).items())

    candidates: list[tuple[str, str]] = []
    for raw in page.json_ld:
        try:
            data = json.loads(raw)
        except Exception:
            log.warning("brand: jsonld_failed")
            codes.append("jsonld_failed")
            continue
        found = _find_logo(data)
        if found:
            candidates.append(("json_ld", urllib.parse.urljoin(url, found)))
    og_image = page.meta.get("og:image")
    if og_image:
        candidates.append(("og_image", urllib.parse.urljoin(url, og_image)))
    apple_touch = _link_url(page, url, "apple-touch-icon")
    if apple_touch:
        candidates.append(("apple_touch", apple_touch))
    icon = _link_url(page, url, "icon")
    if icon:
        candidates.append(("icon", icon))
    if page.header_img:
        candidates.append(("header_img", urllib.parse.urljoin(url, page.header_img)))

    logo_color: Optional[str] = None
    logo_decoded = False
    for source, logo_url in candidates:
        try:
            status, content_type, raw = fetch(logo_url, timeout)
            if status >= 400 or not raw:
                raise ValueError("logo status")
        except Exception:
            log.warning("brand: logo_failed")
            continue
        ref, candidate_color, extra = _save_logo(raw, content_type, out_dir, source)
        codes.extend(extra)
        if "logo_unreadable" in extra or "svg_raster_failed" in extra:
            # The candidate did not DECODE (or its SVG could not be rasterized): fall through to
            # the next priority candidate and keep the best successfully-decoded logo instead of
            # stopping here (review #10 + re-review #5).
            continue
        brand.logo = ref
        logo_color = candidate_color
        logo_decoded = True
        break
    if candidates and not logo_decoded:
        log.warning("brand: logo_failed")
        codes.append("logo_failed")

    if logo_color:
        entries.append((logo_color, 0.4, "logo"))
    brand.colors = _rank(entries)
    if not brand.colors:
        codes.append("no_colors")
    return _finish(brand, codes)
