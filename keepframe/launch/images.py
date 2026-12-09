"""Photos from the web for backgrounds (Codex-style end cards), under licences that allow commercial use.

Openverse (api.openverse.org, no key) searched with license_type=commercial,modification; only CC0, public-domain
mark and CC BY are kept (BY-SA would bind the whole video to share-alike). Every photo used goes into the same
credits.txt / licenses.json as the sounds. Fail soft: no photo, a message, and the template falls back to a gradient.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from .sounds import Sound, cache_dir

API = "https://api.openverse.org/v1/images/"
OK = {"cc0": "CC0 1.0", "pdm": "Public Domain Mark 1.0", "by": "CC BY"}


def _get(url: str, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "keepframe/0.1 (launch video backgrounds)"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def find_photo(query: str, *, wide: bool = True, n: int = 1, min_width: int = 1600, messages: list | None = None) -> list[Sound]:
    msgs = messages if messages is not None else []
    q = urllib.parse.urlencode({"q": query, "license_type": "commercial,modification", "license": "cc0,pdm,by",
                                "aspect_ratio": "wide" if wide else "tall", "size": "large", "page_size": 20,
                                "mature": "false"})
    try:
        res = json.loads(_get(API + "?" + q))["results"]
    except Exception as e:  # noqa: BLE001
        msgs.append({"code": "photo_search_failed", "text": repr(e)[:200]})
        return []
    words = set(re.findall(r"[a-z]+", query.lower()))

    def score(r):
        tags = {t.get("name", "").lower() for t in r.get("tags") or []} | set(re.findall(r"[a-z]+", (r.get("title") or "").lower()))
        return len(words & tags) * 10 + min(r.get("width") or 0, 4000) / 1000

    out = []
    cache = cache_dir() / "photos"
    cache.mkdir(parents=True, exist_ok=True)
    for r in sorted(res, key=score, reverse=True):
        lic = OK.get(str(r.get("license", "")).lower())
        if not lic or (r.get("width") or 0) < min_width or not score(r) >= 10:
            continue
        if lic == "CC BY":
            lic = f"CC BY {r.get('license_version') or '4.0'}"
        dest = cache / f"{r['id']}.jpg"
        try:
            if not dest.exists():
                dest.write_bytes(_get(r["url"], 60))
        except Exception as e:  # noqa: BLE001
            msgs.append({"code": "photo_download_failed", "text": repr(e)[:200]})
            continue
        title, author = r.get("title") or "Untitled", r.get("creator") or "unknown"
        out.append(Sound(path=str(dest), kind="photo", provider="openverse:" + str(r.get("source")), id=str(r["id"]),
                         url=r.get("foreign_landing_url") or "", download_url=r["url"], title=title, author=author,
                         license=lic, license_url=r.get("license_url") or "",
                         attribution=f'"{title}" by {author}, {lic} ({r.get("license_url") or ""}), {r.get("foreign_landing_url") or ""}'))
        if len(out) >= n:
            break
    if not out:
        msgs.append({"code": "photo_not_found", "text": f"no commercial-use photo for {query!r}"})
    return out
