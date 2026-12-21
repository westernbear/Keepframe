"""Semantic feature-to-UX interaction planner and multi-hotspot UI matcher.

Maps product features, metrics, and multilingual (Korean/English) copy into grounded,
interactive UX micro-simulations (`ux_workflow`, `ux_search_filter`, `ux_telemetry`,
`ux_notify_sync`, `ux_toggle_sentence`) and distinct screenshot hotspots so launch
videos show cause-and-effect UI state transitions instead of plain text cards.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .copy import phrase

UX_KINDS = (
    "ux_workflow",
    "ux_search_filter",
    "ux_telemetry",
    "ux_notify_sync",
    "ux_toggle_sentence",
)

UX_3D_KINDS = (
    "ux_exploded_3d",
    "ux_tactile_3d",
    "ux_carousel_3d",
)

_KEYWORDS: dict[str, tuple[str, ...]] = {
    "ux_search_filter": (
        "search", "retriev", "query", "filter", "bm25", "semantic", "vector", "find",
        "index", "command", "prompt", "ask", "rank", "lookup", "triage", "rag",
        "검색", "질의", "탐색", "필터", "벡터", "분류", "명령", "질문", "찾기", "인덱스",
    ),
    "ux_notify_sync": (
        "alert", "notif", "slack", "telegram", "discord", "webhook", "email", "inbox",
        "collab", "team", "share", "sync", "connect", "integrat", "comment", "message",
        "알림", "경보", "슬랙", "텔레그램", "웹훅", "연동", "협업", "공유", "동기화", "채널", "메시지",
    ),
    "ux_telemetry": (
        "trace", "latency", "metric", "analytic", "observ", "monitor", "shard", "speed",
        "fast", "uptime", "sla", "throughput", "p99", "p95", "chart", "insight", "bench",
        "트레이스", "관측", "지연", "속도", "가동률", "성능", "모니터", "분석", "샤딩", "처리량", "대시보드", "초",
    ),
    "ux_workflow": (
        "deploy", "rollback", "recover", "automate", "automation", "workflow", "pipeline",
        "guard", "secure", "security", "approve", "build", "ship", "release", "fix", "ci",
        "배포", "롤백", "복구", "자동", "파이프라인", "보안", "승인", "워크플로우", "빌드", "안전", "무중단",
    ),
    "ux_toggle_sentence": (
        "instant", "zero", "replace", "unified", "switch", "mode", "one click", "effortless",
        "병목", "하나로", "즉시", "전환", "클릭 한 번", "간편",
    ),
}

_CHANNEL_TOKENS: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("slack", "슬랙"), "Slack", "link"),
    (("telegram", "텔레그램"), "Telegram", "globe"),
    (("webhook", "웹훅", "api"), "Webhook", "bolt"),
    (("github", "깃허브", "git"), "Git", "check"),
    (("email", "이메일", "메일"), "Alert", "spark"),
)

_STOP_TOKENS = {
    "the", "and", "for", "with", "from", "into", "your", "that", "this", "across",
    "without", "under", "over", "within", "every", "all", "via", "using",
    "및", "또는", "그리고", "위한", "통해", "기반", "지원", "제공", "내", "후",
}


def _clean_phrase(text: str, max_words: int = 5, max_chars: int = 34) -> str:
    clean = " ".join((text or "").split()).strip(" ,·—–-.:;")
    if not clean:
        return ""
    first = re.split(r"(?<!\d)[.!?](?!\d)(?:\s+|$)|\n+", clean)[0].strip(" ,·—–-")
    p = first if len(first) <= max_chars and len(first.split()) <= max_words else phrase(first or clean, max_words)
    if len(p) > max_chars:
        words = p.split()
        acc: list[str] = []
        for w in words:
            cand = " ".join(acc + [w])
            if len(cand) > max_chars and acc:
                break
            acc.append(w)
        p = " ".join(acc) if acc else p[:max_chars]
    return p.strip(" ,·—–-")


def _extract_tokens(text: str, lang: str, limit: int = 4) -> list[str]:
    raw = re.findall(r"[A-Za-z][A-Za-z0-9.+-]{1,15}|[가-힣]{2,8}", text or "")
    out: list[str] = []
    seen: set[str] = set()
    for tok in raw:
        low = tok.casefold()
        if low in _STOP_TOKENS:
            continue
        if lang == "ko":
            tok = re.sub(r"(으로|에서|에게|부터|까지|와|과|을|를|은|는|이|가|의)$", "", tok)
            if len(tok) < 2:
                continue
            low = tok.casefold()
        if low not in seen:
            seen.add(low)
            out.append(tok)
        if len(out) >= limit:
            break
    return out


def classify_feature(
    feat: dict[str, Any],
    product: dict[str, Any],
    *,
    lang: str = "en",
    used_kinds: list[str] | None = None,
) -> str:
    """Pick the most fitting interactive UX widget template for `feat`, avoiding monotonous repeats."""
    blob = f"{feat.get('title') or ''} {feat.get('body') or ''}".casefold()
    prod_blob = f"{product.get('headline') or ''} {product.get('description') or ''}".casefold()
    scores: dict[str, float] = {k: 0.0 for k in UX_KINDS}

    for kind, kws in _KEYWORDS.items():
        for kw in kws:
            if kw in blob:
                scores[kind] += 3.0
            elif kw in prod_blob:
                scores[kind] += 0.45

    if re.search(r"\d+(?:\.\d+)?\s*(ms|s|초|%|배|x|×)", blob):
        scores["ux_telemetry"] += 2.2

    used = used_kinds or []
    for kind in scores:
        if used and used[-1] == kind:
            scores[kind] -= 4.0  # never place identical widget types back-to-back
        count = sum(1 for u in used if u == kind)
        scores[kind] -= count * 1.8

    best_kind = max(UX_KINDS, key=lambda k: (scores[k], -UX_KINDS.index(k)))
    if scores[best_kind] <= -1.0:
        # Deterministic rotation across the primary workspace simulations
        rot = ("ux_workflow", "ux_search_filter", "ux_telemetry", "ux_notify_sync")
        for cand in rot:
            if not used or used[-1] != cand:
                return cand
    return best_kind


def synthesize_features(product: dict[str, Any], lang: str = "en") -> list[dict[str, str]]:
    """Ensure every product has at least 3 distinct feature beats derived purely from its own text."""
    feats = [
        {"title": str(f.get("title") or "").strip(), "body": str(f.get("body") or "").strip()}
        for f in (product.get("features") or [])
        if str(f.get("title") or "").strip()
    ]
    if len(feats) >= 3:
        return feats[:6]

    seen = {f["title"].casefold() for f in feats}
    sources = [
        str(product.get("headline") or ""),
        str(product.get("subheadline") or ""),
        str(product.get("description") or ""),
    ]
    clauses: list[str] = []
    for src in sources:
        for part in re.split(r"(?<!\d)[.!?](?!\d)\s+|\n+|[,;·—–]\s+", src):
            c = " ".join(part.split()).strip()
            if len(c) >= 4:
                clauses.append(c)

    for cl in clauses:
        title = _clean_phrase(cl, 4, 26)
        if title and title.casefold() not in seen:
            seen.add(title.casefold())
            feats.append({"title": title, "body": _clean_phrase(cl, 9, 58)})
        if len(feats) >= 4:
            break

    if not feats:
        nm = str(product.get("name") or "Product").strip()
        head = _clean_phrase(str(product.get("headline") or nm), 5, 32)
        feats.append({"title": head or nm, "body": _clean_phrase(str(product.get("subheadline") or head), 8, 52)})
    return feats


def build_ux_params(
    kind: str,
    feat: dict[str, Any],
    all_feats: list[dict[str, Any]],
    product: dict[str, Any],
    stats: list[dict[str, Any]] | None = None,
    *,
    lang: str = "en",
    feat_idx: int = 0,
) -> dict[str, Any]:
    """Build grounded parameters for an interactive UX micro-simulation shot."""
    name = str(product.get("name") or "Product").strip()
    head = str(product.get("headline") or name).strip()
    sub = str(product.get("subheadline") or product.get("description") or head).strip()
    f_title = _clean_phrase(str(feat.get("title") or head), 5, 30)
    f_body = _clean_phrase(str(feat.get("body") or sub), 10, 64)
    stats_pool = list(stats or product.get("stats") or [])
    picked_stat = stats_pool[feat_idx % len(stats_pool)] if stats_pool else None

    # Match a stat mentioned directly inside this feature first
    f_blob = f"{feat.get('title') or ''} {feat.get('body') or ''}"
    for st in stats_pool:
        if str(st.get("value")) in f_blob:
            picked_stat = st
            break

    peer_titles = [_clean_phrase(str(x.get("title") or ""), 4, 24) for x in all_feats if x.get("title")]
    if not peer_titles:
        peer_titles = [f_title]

    if kind == "ux_workflow" or kind == "ux_exploded_3d":
        steps: list[dict[str, str]] = []
        ordered = [feat] + [x for x in all_feats if x is not feat]
        for item in ordered[:3]:
            st_title = _clean_phrase(str(item.get("title") or f_title), 4, 24)
            st_meta = _clean_phrase(str(item.get("body") or sub), 5, 30)
            steps.append({"title": st_title, "meta": st_meta})
        while len(steps) < 3:
            toks = _extract_tokens(f"{head} {sub}", lang, 4)
            fill = toks[len(steps) % max(1, len(toks))] if toks else name
            steps.append({"title": fill, "meta": f_title})

        return {
            "workspace": name,
            "title": f_title,
            "body": f_body,
            "trigger": f_title,
            "status_before": "감지됨" if lang == "ko" else "Ready",
            "status_after": "완료" if lang == "ko" else "Active",
            "steps": steps[:3],
            "toast": f_body or f_title,
            **({"metric": {
                "value": picked_stat["value"],
                "suffix": picked_stat.get("suffix", ""),
                "label": _clean_phrase(str(picked_stat.get("label") or ""), 4, 22),
            }} if picked_stat else {}),
        }

    if kind == "ux_search_filter":
        toks = _extract_tokens(f"{f_title} {f_body} {' '.join(peer_titles)}", lang, 5)
        chips = [_clean_phrase(f_title, 2, 14)]
        for t in toks:
            if len(chips) >= 3:
                break
            if t.casefold() not in {c.casefold() for c in chips}:
                chips.append(t[:14])
        while len(chips) < 2:
            chips.append(name[:14])

        query = _clean_phrase(str(product.get("demo_prompt") or f_title), 6, 36)
        rows: list[dict[str, Any]] = []
        for idx_r, item in enumerate(([feat] + [x for x in all_feats if x is not feat])[:4]):
            r_title = _clean_phrase(str(item.get("title") or f_title), 4, 26)
            r_sub = _clean_phrase(str(item.get("body") or sub), 6, 36)
            rows.append({
                "title": r_title,
                "meta": r_sub,
                "chip": chips[min(idx_r, len(chips) - 1)],
                "bar": round(max(0.54, 0.96 - idx_r * 0.11), 2),
            })
        return {
            "workspace": name,
            "title": f_title,
            "body": f_body,
            "placeholder": f"{name}..." if lang == "ko" else f"Search {name}...",
            "query": query,
            "chips": chips[:3],
            "rows": rows[:3],
        }

    if kind == "ux_telemetry":
        low_blob = f_blob.casefold()
        is_waterfall = any(w in low_blob for w in ("trace", "span", "shard", "트레이스", "분산", "샤딩", "리전", "구간"))
        spans: list[dict[str, Any]] = []
        candidates = ([feat] + [x for x in all_feats if x is not feat])[:4]
        weights = (0.86, 0.64, 0.48, 0.74)
        offsets = (0.0, 0.14, 0.30, 0.18)
        for idx_s, item in enumerate(candidates):
            s_lbl = _clean_phrase(str(item.get("title") or f_title), 3, 22)
            s_det = _clean_phrase(str(item.get("body") or ""), 5, 28)
            spans.append({
                "label": s_lbl,
                "detail": s_det,
                "fill": weights[idx_s % len(weights)],
                "offset": offsets[idx_s % len(offsets)],
            })
        while len(spans) < 3:
            spans.append({
                "label": _clean_phrase(head if len(spans) == 1 else name, 3, 22),
                "detail": f_title,
                "fill": weights[len(spans) % len(weights)],
                "offset": offsets[len(spans) % len(offsets)],
            })
        return {
            "workspace": name,
            "title": f_title,
            "body": f_body,
            "chart_mode": "waterfall" if is_waterfall else "area",
            "spans": spans[:3],
            **({"metric": {
                "value": picked_stat["value"],
                "suffix": picked_stat.get("suffix", ""),
                "label": _clean_phrase(str(picked_stat.get("label") or f_title), 4, 24),
            }} if picked_stat else {"live_badge": "실시간" if lang == "ko" else "LIVE"}),
        }

    if kind == "ux_notify_sync":
        channels: list[dict[str, str]] = []
        low_all = f"{f_blob} {sub}".casefold()
        for keys, label_name, ic in _CHANNEL_TOKENS:
            if any(k in low_all for k in keys):
                channels.append({"channel": label_name, "text": f_body or f_title, "icon": ic})
        for item in all_feats:
            if len(channels) >= 3:
                break
            t_str = _clean_phrase(str(item.get("title") or ""), 3, 20)
            b_str = _clean_phrase(str(item.get("body") or f_body), 6, 36)
            if t_str and t_str.casefold() not in {c["channel"].casefold() for c in channels}:
                channels.append({"channel": t_str, "text": b_str or f_title, "icon": "spark"})
        if not channels:
            channels.append({"channel": name, "text": f_body or f_title, "icon": "bolt"})
        return {
            "workspace": name,
            "title": f_title,
            "body": f_body,
            "trigger": f_title,
            "channels": channels[:3],
        }

    if kind == "ux_carousel_3d":
        items_c = [
            {
                "title": _clean_phrase(str(x.get("title") or f_title), 4, 24),
                "body": _clean_phrase(str(x.get("body") or sub), 7, 44),
            }
            for x in ([feat] + [it for it in all_feats if it is not feat])[:4]
        ]
        return {
            "kicker": name,
            "title": _clean_phrase(head if feat_idx == 0 else f_title, 5, 30),
            "items": items_c,
        }

    if kind == "ux_focus":
        # One large control per use case (spec §3); its kind follows the feature's widget kind.
        fk = classify_feature(feat, product, lang=lang)
        control = {"ux_search_filter": "search", "ux_telemetry": "metric", "ux_notify_sync": "toast",
                   "ux_toggle_sentence": "toggle", "ux_tactile_3d": "toggle"}.get(fk, "button")
        # only a number the feature itself states (the pool fallback pairs unrelated stats with features)
        own_stat = next((st for st in stats_pool if str(st.get("value")) in f_blob), None)
        if control == "metric" and not own_stat:
            control = "button"
        ko = lang == "ko"
        out: dict[str, Any] = {
            "control": control,
            "label": _clean_phrase(str(feat.get("title") or head), 4, 22),
            "caption": _clean_phrase(str(feat.get("body") or sub), 8, 44),
            "icon": {"search": "search", "metric": "chart", "toast": "bell", "toggle": "check"}.get(control, "bolt"),
        }
        if control == "search":
            out["query"] = _clean_phrase(str(product.get("demo_prompt") or f_title), 5, 32)
            out["after"] = _clean_phrase(f_title, 3, 18)
        elif control == "metric":
            assert own_stat is not None
            out["metric"] = {"value": own_stat["value"], "suffix": own_stat.get("suffix", "")}
            out["after"] = _clean_phrase(str(own_stat.get("label") or f_title), 3, 18)
        elif control == "toast":
            out["after"] = _clean_phrase(str(feat.get("body") or f_title), 3, 18)
        else:
            out["after"] = ("켜짐" if ko else "On") if control == "toggle" else ("완료" if ko else "Done")
        return out

    # ux_toggle_sentence / ux_tactile_3d (inline interactive UI or macro 3D tactile switch)
    tabs = [t for t in peer_titles[:3] if t]
    use_segmented = len(tabs) >= 3 and feat_idx > 0
    words_h = _clean_phrase(head if feat_idx == 0 else f_title, 6, 36).split()
    if len(words_h) >= 3:
        mid = max(1, len(words_h) // 2)
        lead = " ".join(words_h[:mid])
        tail = " ".join(words_h[mid:])
    else:
        lead = name
        tail = " ".join(words_h) if words_h else f_title
    return {
        "control": "segmented" if use_segmented else "toggle",
        "lead": lead,
        "tail": tail,
        "sub": f_body,
        "tabs": tabs[:3] if use_segmented else [lead[:14], tail[:14]],
    }


def semantic_hotspots(
    img_path: Path,
    features: list[dict[str, Any]] | None = None,
    *,
    ui_spec: dict[str, Any] | None = None,
    max_regions: int = 4,
) -> list[dict[str, Any]]:
    """Extract distinct, non-overlapping interactive UI regions `[x, y, w, h]` from a screenshot.

    Matches regions to `features` using `ui_spec` text nodes when available, falling back to
    multi-zone card/control contour analysis so consecutive UI shots inspect genuinely different areas.
    """
    feats = list(features or [])
    results: list[dict[str, Any]] = []

    # 1. If a parsed UI spec (DOM or uirecreate) is available, match text/button/input nodes to features
    if ui_spec and isinstance(ui_spec.get("nodes"), list):
        sw = float((ui_spec.get("src") or {}).get("w") or 1.0)
        sh = float((ui_spec.get("src") or {}).get("h") or 1.0)
        nodes = [n for n in ui_spec["nodes"] if isinstance(n.get("box"), list) and len(n["box"]) == 4]
        for feat in feats:
            ftoks = {t.casefold() for t in re.findall(r"[A-Za-z0-9가-힣]{2,}", f"{feat.get('title') or ''} {feat.get('body') or ''}")}
            best_node = None
            best_score = 0.0
            for n in nodes:
                ntxt = str(n.get("text") or n.get("placeholder") or "")
                if not ntxt:
                    continue
                ntoks = {t.casefold() for t in re.findall(r"[A-Za-z0-9가-힣]{2,}", ntxt)}
                overlap = len(ftoks & ntoks)
                if overlap > 0:
                    bonus = 1.5 if n.get("type") in ("button", "input") else 1.0
                    sc = overlap * bonus
                    if sc > best_score:
                        best_score = sc
                        best_node = n
            if best_node is not None:
                bx, by, bw, bh = (float(v) for v in best_node["box"])
                cx, cy = (bx + bw / 2.0) / sw, (by + bh / 2.0) / sh
                fw = min(0.52, max(0.28, (bw / sw) * 1.8))
                fh = min(0.46, max(0.24, (bh / sh) * 2.4))
                fx = max(0.03, min(0.97 - fw, cx - fw / 2.0))
                fy = max(0.04, min(0.96 - fh, cy - fh / 2.0))
                cand_box = [round(fx, 4), round(fy, 4), round(fw, 4), round(fh, 4)]
                if all(abs(cand_box[0] - r["focus"][0]) + abs(cand_box[1] - r["focus"][1]) > 0.16 for r in results):
                    results.append({
                        "focus": cand_box,
                        "click": [round(max(0.08, min(0.92, cx)), 4), round(max(0.08, min(0.92, cy)), 4)],
                        "role": best_node.get("type") or "panel",
                    })
            if len(results) >= max_regions:
                return results

    # 2. Pure CV multi-region card/table/KPI/CTA detection on the image pixels
    try:
        data = np.fromfile(str(img_path), dtype=np.uint8)
        bgr = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    except Exception:
        bgr = None

    if bgr is None or bgr.size == 0:
        defaults = [
            ([0.14, 0.16, 0.38, 0.30], [0.33, 0.31], "kpi"),
            ([0.46, 0.44, 0.44, 0.38], [0.68, 0.63], "table"),
            ([0.54, 0.12, 0.38, 0.28], [0.73, 0.26], "cta"),
        ]
        for fbox, clk, role in defaults:
            if len(results) >= max_regions:
                break
            results.append({"focus": fbox, "click": clk, "role": role})
        return results

    H, W = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    dil = cv2.dilate(edges, np.ones((5, 9), np.uint8), iterations=1)
    cnts, _ = cv2.findContours(dil, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    ii = cv2.integral(edges.astype(np.float32) / 255.0)
    cands: list[tuple[float, list[float], list[float], str]] = []

    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        nw, nh = w / W, h / H
        if not (0.14 <= nw <= 0.68 and 0.08 <= nh <= 0.56):
            continue
        nx, ny = x / W, y / H
        cx, cy = nx + nw / 2.0, ny + nh / 2.0
        if cx < 0.06 or cx > 0.94 or cy < 0.06 or cy > 0.94:
            continue
        density = float(ii[y + h, x + w] - ii[y, x + w] - ii[y + h, x] + ii[y, x]) / max(1.0, float(w * h))
        if density < 0.012:
            continue
        # Expand tight button/KPI contours into a comfortable camera framing window
        fw = min(0.54, max(0.30, nw * 1.25))
        fh = min(0.48, max(0.24, nh * 1.35))
        fx = max(0.03, min(0.97 - fw, cx - fw / 2.0))
        fy = max(0.04, min(0.96 - fh, cy - fh / 2.0))
        role = "cta" if (ny < 0.22 and cx > 0.65) else ("kpi" if ny < 0.42 else ("nav" if cx < 0.26 else "table"))
        score = density * (1.15 if role in ("kpi", "table") else 1.0)
        cands.append((score, [round(fx, 4), round(fy, 4), round(fw, 4), round(fh, 4)], [round(cx, 4), round(cy, 4)], role))

    cands.sort(key=lambda item: -item[0])
    for _, fbox, clk, role in cands:
        fcx, fcy = fbox[0] + fbox[2] / 2.0, fbox[1] + fbox[3] / 2.0
        if all(abs(fcx - (r["focus"][0] + r["focus"][2] / 2.0)) + abs(fcy - (r["focus"][1] + r["focus"][3] / 2.0)) >= 0.22 for r in results):
            results.append({"focus": fbox, "click": clk, "role": role})
        if len(results) >= max_regions:
            break

    # Deterministic distinct fallback zones if the screenshot had very few isolated contours
    zone_grid = [
        ([0.24, 0.14, 0.44, 0.32], [0.46, 0.30], "kpi"),
        ([0.36, 0.48, 0.50, 0.38], [0.61, 0.67], "table"),
        ([0.04, 0.18, 0.34, 0.46], [0.18, 0.38], "nav"),
        ([0.54, 0.10, 0.40, 0.28], [0.78, 0.22], "cta"),
    ]
    for fbox, clk, role in zone_grid:
        if len(results) >= max_regions:
            break
        fcx, fcy = fbox[0] + fbox[2] / 2.0, fbox[1] + fbox[3] / 2.0
        if all(abs(fcx - (r["focus"][0] + r["focus"][2] / 2.0)) + abs(fcy - (r["focus"][1] + r["focus"][3] / 2.0)) >= 0.20 for r in results):
            results.append({"focus": fbox, "click": clk, "role": role})

    return results
