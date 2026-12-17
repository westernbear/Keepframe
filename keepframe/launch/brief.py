"""Multilingual (Korean / English) free-form prompt brief parser and product merger."""
from __future__ import annotations

import copy
import re
from typing import Any

_HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")
_ALPHA_RE = re.compile(r"[A-Za-z\uac00-\ud7a3]")
_HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")

_KV_MAP = {
    "name": "name", "product": "name", "brand": "name", "제품": "name", "제품명": "name", "서비스": "name", "서비스명": "name", "브랜드": "name", "브랜드명": "name",
    "headline": "headline", "title": "headline", "슬로건": "headline", "한줄소개": "headline", "헤드라인": "headline", "제목": "headline",
    "subheadline": "subheadline", "tagline": "subheadline", "subtitle": "subheadline", "부제": "subheadline", "부제목": "subheadline", "서브": "subheadline", "서브헤드라인": "subheadline", "서브타이틀": "subheadline", "태그라인": "subheadline", "카피": "subheadline",
    "description": "description", "summary": "description", "about": "description", "설명": "description", "소개": "description", "요약": "description",
    "cta": "cta", "행동유도": "cta", "버튼": "cta",
    "color": "color", "brand_color": "color", "accent": "color", "색상": "color", "컬러": "color", "색": "color", "브랜드컬러": "color", "포인트컬러": "color",
    "demo": "demo_prompt", "demo_prompt": "demo_prompt", "데모": "demo_prompt", "예시": "demo_prompt",
    "features": "features_header", "기능": "features_header", "주요기능": "features_header", "특징": "features_header",
}

_KO_STAT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(배|%|만\+?|천\+?|억\+?|초|분|시간|x|×|\+)[ \t]*([가-힣A-Za-z \t-]{2,28})")
_EN_STAT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(x|%|×|k\+|m\+|ms|s|min|\+)?[ \t]+([A-Za-z][A-Za-z0-9 \t-]{3,42})", re.I)
_EN_DANGLING = {"with", "and", "or", "for", "the", "a", "an", "of", "in", "on", "to", "by", "at", "from", "as", "into"}


_PERIOD_BRAND_RE = re.compile(r"([A-Z][A-Za-z0-9-]{2,27}(?:\.[a-z]{2,8})?|[가-힣]{2,28})[.。]\s+(\S.*)")
_PERIOD_ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "rev", "hon", "st", "sr", "jr", "vs", "etc", "inc", "ltd",
    "co", "no", "approx", "dept", "est", "e.g", "i.e", "a.m", "p.m",
}
_STANDALONE_PROSE = {
    "yes", "no", "ok", "okay", "hello", "welcome", "note", "thanks", "first", "next", "finally",
    "www", "안녕", "안녕하세요", "아니요", "먼저", "다음", "참고",
}
_HEADLINE_BOUNDARY_RE = re.compile(
    r"[.。;；!?]\s+|[,，]\s+(?=(?:then|and\s+then|그\s*다음(?:에)?|그리고|이어서)\b)", re.I,
)


def _trim_stat_label(label: str, max_chars: int = 34) -> str:
    s = re.sub(r"[ \t]+", " ", label.splitlines()[0]).strip(" .,:;·-")
    if len(s) > max_chars:
        cut = s[:max_chars]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        s = cut.strip(" .,:;·-")
    words = s.split(" ")
    while len(words) > 2 and words[-1].lower().strip(".,;:-") in _EN_DANGLING:
        words.pop()
    s = " ".join(words)
    s = re.sub(r"(?:\s+(?:와|과|및)|[와과])$", "", s).strip(" .,:;·-")
    return s


def normalize_hex(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    m = _HEX_RE.search(value.strip())
    if not m:
        return None
    h = m.group(1).lower()
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "#" + h


def detect_language(text: str) -> str:
    """Detect Korean vs English from character proportions."""
    if not text:
        return "en"
    hangul = len(_HANGUL_RE.findall(text))
    alpha = len(_ALPHA_RE.findall(text))
    if hangul >= 2 and (alpha == 0 or hangul / alpha >= 0.15):
        return "ko"
    return "en"


def extract_stats(text: str) -> list[dict[str, Any]]:
    """Extract numeric metrics/stats from English or Korean copy."""
    if not text:
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for m in _KO_STAT_RE.finditer(text):
        val_raw, suf, raw_label = m.group(1), m.group(2), m.group(3)
        label = _trim_stat_label(raw_label, 28)
        if not label or not _HANGUL_RE.search(label):
            continue
        val: float | int = float(val_raw) if "." in val_raw else int(val_raw)
        key = f"{val}{suf}:{label.casefold()}"
        if key not in seen:
            seen.add(key)
            out.append({"value": val, "suffix": suf.replace("×", "x"), "label": label})
    for m in _EN_STAT_RE.finditer(text):
        val_raw, suf, raw_label = m.group(1), (m.group(2) or ""), m.group(3)
        label = _trim_stat_label(raw_label, 34)
        if len(label.split()) < 1 or len(label) < 4:
            continue
        val = float(val_raw) if "." in val_raw else int(val_raw)
        key = f"{val}{suf}:{label.casefold()}"
        if key not in seen:
            seen.add(key)
            out.append({"value": val, "suffix": suf.replace("×", "x"), "label": label})
    return out[:6]


def _split_feature_line(line: str) -> dict[str, str]:
    for sep in (": ", " — ", " – ", " - "):
        if sep in line:
            left, right = line.split(sep, 1)
            if left.strip() and right.strip():
                return {"title": left.strip()[:60], "body": right.strip()[:160]}
    return {"title": line.strip()[:60], "body": ""}


def _single_line_brand(line: str, existing_name: str) -> tuple[str, str] | None:
    # ponytail: infer only a short name-like token followed by copy; use Product: for ambiguous names.
    match = _PERIOD_BRAND_RE.fullmatch(line)
    if not match:
        return None
    name, body = match.groups()
    if len(name) > 28 or len(body.split()) < 2:
        return None
    folded = name.casefold()
    if existing_name:
        if folded != existing_name.casefold():
            return None
    elif folded in _PERIOD_ABBREVIATIONS or folded in _STANDALONE_PROSE:
        return None
    return name, body


def _single_line_headline(body: str) -> str:
    # Keep lists and subordinate phrases intact; only split at a clear sentence or next step.
    for match in _HEADLINE_BOUNDARY_RE.finditer(body):
        lead = body[:match.start()].rstrip()
        words = lead.split()
        if not words:
            continue
        last = words[-1].casefold()
        if match.group().startswith(".") and (
            last in _PERIOD_ABBREVIATIONS or re.fullmatch(r"(?:[a-z]\.)*[a-z]", last)
        ):
            continue
        if len(words) >= 2 and len(lead) <= 120 and last not in _EN_DANGLING:
            return lead + (match.group()[0] if match.group()[0] in "?!" else "")
        break
    return body.removesuffix(".").removesuffix("。")[:120]


_EN_PRODUCTION_REQUEST = re.compile(
    r"^(?:(?:please|can you|could you)\s+)?(?:make|create|produce|generate|edit|render|record|cut)\s+"
    r"(?P<setup>(?:[\w-]+\s+){0,6}?)(?:demo|video|walkthrough|film|trailer|teaser|reel|storyboard|clip)\b",
    re.I,
)
_EN_PRODUCTION_CONTEXT = re.compile(
    r"\b(?:showing|demonstrating|explaining|showcasing|walking\s+through|that\s+(?:shows|explains|demonstrates)|"
    r"(?:from|using)\s+(?:[\w-]+\s+){0,3}(?:footage|recording|screen capture|reference))\b",
    re.I,
)
_EN_STAGE_CUE = re.compile(
    r"(?:^|[.!?;]\s+)(?:then\s+)?(?:start|open|begin|end|finish|close)\s+(?:on|with|by)\b",
    re.I,
)
_EN_STAGE_OBJECT = re.compile(r"\b(?:screen|frame|shot|scene|card|close-up|wide shot)\b", re.I)
_EN_PRODUCTION_FOLLOWUP = re.compile(
    r"^(?:please\s+)?(?:(?:then|finally)[,\s]+)?"
    r"(?:show|highlight|include|display|focus|hold|keep|zoom|pan|fade|cut|pause)\b",
    re.I,
)
_KO_PRODUCTION_REQUEST = re.compile(
    r"(?:시연\s*영상|영상|동영상|데모|티저|쇼츠|릴스|스토리보드)[^.!?。]{0,32}(?:만들어|제작해|편집해|구성해)",
)
_KO_STAGE_CUE = re.compile(r"(?:첫|마지막)\s*(?:장면|화면|컷)[^.!?。]{0,48}(?:시작|마무리|끝내)")


def _production_direction(line: str, *, context: bool = False) -> bool:
    """Recognise explicit editing intent, not ordinary imperative product copy."""
    if _KO_PRODUCTION_REQUEST.search(line) or _KO_STAGE_CUE.search(line):
        return True
    if context and _EN_PRODUCTION_FOLLOWUP.match(line):
        return True
    if _EN_STAGE_CUE.search(line) and (context or _EN_STAGE_OBJECT.search(line)):
        return True
    request = _EN_PRODUCTION_REQUEST.match(line)
    if not request:
        return False
    tail = line[request.end():]
    return bool(
        _EN_PRODUCTION_CONTEXT.search(tail)
        or (not tail.strip(" .!?") and re.search(r"\b(?:short|quick|brief|vertical|portrait)\b",
                                                 request["setup"], re.I))
    )


def parse_brief(prompt: str, product: dict | None = None) -> dict[str, Any]:
    """Parse free-form Korean/English prompt text into structured launch-video brief fields."""
    raw = (prompt or "").strip()
    existing_text = " ".join(
        str((product or {}).get(k) or "") for k in ("name", "headline", "subheadline", "description")
    )
    lang = detect_language(raw or existing_text)

    fields: dict[str, Any] = {
        "language": lang,
        "name": None,
        "headline": None,
        "subheadline": None,
        "description": None,
        "cta": None,
        "demo_prompt": None,
        "features": [],
        "colors": [],
        "stats": [],
        "raw_lines": [],
        "production_directions": [],
    }
    if not raw:
        fields["stats"] = extract_stats(existing_text)
        return fields

    for m in _HEX_RE.finditer(raw):
        hx = normalize_hex(m.group(0))
        if hx and hx not in fields["colors"]:
            fields["colors"].append(hx)

    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    free_lines: list[str] = []
    in_features_block = False

    for ln in lines:
        bullet = re.match(r"^(?:[-*•✓✔]|(?:\d+[.)]))\s+(.+)$", ln)
        if bullet:
            item = _split_feature_line(bullet.group(1))
            if item["title"]:
                fields["features"].append(item)
            continue

        kv = re.match(r"^([A-Za-z가-힣_\s]{1,24})\s*[:：]\s*(.*)$", ln)
        if kv:
            key_norm = kv.group(1).strip().lower().replace(" ", "_")
            mapped = _KV_MAP.get(key_norm)
            val = kv.group(2).strip()
            if mapped == "features_header":
                in_features_block = True
                if val:
                    for part in re.split(r"[,;/|]", val):
                        if part.strip():
                            fields["features"].append(_split_feature_line(part.strip()))
                continue
            if mapped == "color":
                hx = normalize_hex(val)
                if hx and hx not in fields["colors"]:
                    fields["colors"].insert(0, hx)
                continue
            if mapped and val:
                fields[mapped] = val
                in_features_block = False
                continue

        if in_features_block and len(ln) <= 90:
            fields["features"].append(_split_feature_line(ln))
        else:
            free_lines.append(ln)

    fields["raw_lines"] = free_lines
    explicit_direction = any(_production_direction(line) for line in free_lines)
    directions = {line for line in free_lines if _production_direction(line, context=explicit_direction)}
    if directions:
        fields["production_directions"] = [line for line in free_lines if line in directions]
        free_lines = [line for line in free_lines if line not in directions]

    existing_name = str((product or {}).get("name") or "").strip()
    single_line = _single_line_brand(free_lines[0], existing_name) if len(lines) == len(free_lines) == 1 else None
    if single_line:
        candidate, body = single_line
        if not existing_name:
            fields["name"] = candidate
        fields["headline"] = _single_line_headline(body)
        fields["description"] = body[:400]
    elif not fields["name"] and free_lines:
        first = free_lines[0]
        # Pattern: "BrandName — Headline text" or "BrandName - Headline text"
        split_m = re.match(r"^([^\s,—–-]{2,28}(?:\s+[^\s,—–-]{1,20})?)\s*[—–-]\s+(.+)$", first)
        if split_m:
            cand_name = split_m.group(1).strip()
            cand_head = split_m.group(2).strip()
            if len(cand_name) <= 32:
                fields["name"] = cand_name
                if not fields["headline"]:
                    fields["headline"] = cand_head
        elif len(first) <= 28 and len(free_lines) > 1 and not (product or {}).get("name"):
            fields["name"] = first
            if not fields["headline"]:
                fields["headline"] = free_lines[1]

    if not fields["headline"] and free_lines:
        # Take the first free line that wasn't purely the brand name
        for ln in free_lines:
            if fields["name"] and ln.casefold() == fields["name"].casefold():
                continue
            fields["headline"] = ln[:120]
            break

    if not fields["subheadline"] and len(free_lines) >= 2:
        for ln in free_lines:
            if ln != fields["name"] and ln[:120] != fields["headline"]:
                fields["subheadline"] = ln[:160]
                break

    if not fields["description"]:
        if free_lines:
            fields["description"] = " ".join(free_lines)[:400]
        else:
            synth = [x for x in (fields["subheadline"], *(f.get("body") for f in fields["features"][:2])) if x]
            if synth:
                fields["description"] = ". ".join(synth)[:400]
            elif fields["headline"]:
                fields["description"] = fields["headline"][:400]

    # Camera/editing instructions are not product copy or evidence for a claimed metric.
    copy_text = "\n".join(line for line in lines if line not in directions) if directions else raw
    fields["stats"] = extract_stats(copy_text + "\n" + existing_text)

    feat_hint = fields["features"][0]["title"] if fields["features"] else (fields["headline"] or "")
    nm = fields["name"] or (product or {}).get("name") or ""
    if not fields["demo_prompt"] and (not directions or feat_hint or nm):
        if lang == "ko":
            raw_dp = f"{nm}로 {feat_hint} 시작" if nm and feat_hint else (feat_hint or f"{nm} 워크플로우")
        else:
            raw_dp = f"Run {feat_hint} · {nm}" if nm and feat_hint else (feat_hint or f"Launch {nm}")
        if len(raw_dp) > 48:
            raw_dp = (feat_hint or raw_dp)[:48]
        fields["demo_prompt"] = raw_dp.strip(" ·")

    return fields


def merge_brief(product: dict, brief: dict, *, brand_color: str | None = None) -> dict:
    """Merge parsed brief fields into `product` without discarding scraped assets/screenshots."""
    out = copy.deepcopy(product)
    out["language"] = brief.get("language") or detect_language(
        " ".join(str(out.get(k) or "") for k in ("name", "headline", "description"))
    )
    src = dict(out.get("source") or {})

    for key in ("name", "headline", "subheadline", "description", "cta"):
        val = brief.get(key)
        if val:
            out[key] = val
            src[key] = "prompt"

    if brief.get("demo_prompt"):
        out["demo_prompt"] = brief["demo_prompt"]
    if brief.get("production_directions"):
        out["production_directions"] = list(brief["production_directions"])

    if brief.get("features"):
        existing_feats = list(out.get("features") or [])
        merged: list[dict] = list(brief["features"])
        seen = {f["title"].casefold() for f in merged if f.get("title")}
        for ef in existing_feats:
            t = (ef.get("title") or "").strip()
            if t and t.casefold() not in seen:
                merged.append(ef)
                seen.add(t.casefold())
        out["features"] = merged[:8]
        src["features"] = "prompt"

    if brief.get("stats"):
        out["stats"] = brief["stats"]

    chosen_color = normalize_hex(brand_color) or (brief.get("colors") or [None])[0]
    if chosen_color:
        colors = dict(out.get("colors") or {})
        colors["primary"] = chosen_color
        if len(brief.get("colors") or []) > 1 and not colors.get("accent"):
            colors["accent"] = brief["colors"][1]
        out["colors"] = colors
        palette = list(out.get("palette") or [])
        if chosen_color not in palette:
            palette.insert(0, chosen_color)
        out["palette"] = palette[:8]
        src["colors"] = "prompt"

    out["source"] = src
    return out
