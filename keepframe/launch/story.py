"""Product + measured reference style → storyboard (`storyboard.json`) for the launch runtime.

Deterministic: shot lengths, tempo and transition mix follow the reference measurement; copy comes from the product
page or the prompt. An LLM may later rewrite copy or reorder shots, but never sets timing (CLAUDE.md §4).
"""
from __future__ import annotations

import colorsys
import re
from pathlib import Path

import cv2
import numpy as np

from .copy import phrase

FONTS = {"Inter", "Geist", "Manrope", "DMSans", "DM Sans", "Figtree", "PlusJakartaSans", "Plus Jakarta Sans",
         "SpaceGrotesk", "Space Grotesk", "Sora", "Outfit", "Poppins", "Montserrat",
         "BricolageGrotesque", "Bricolage Grotesque", "Pretendard", "Noto Sans KR", "Noto Serif KR"}
VERBS = {"plan", "build", "ship", "track", "write", "design", "create", "launch", "share", "automate", "search", "find",
         "edit", "review", "deploy", "test", "sync", "connect", "collaborate", "chat", "ask", "organize", "analyze",
         "measure", "learn", "manage", "sell", "grow", "code", "debug", "draw", "publish", "schedule", "record", "focus"}
ICON_WORDS = {"fast": "bolt", "speed": "bolt", "quick": "bolt", "ai": "spark", "smart": "spark", "auto": "spark",
              "secure": "lock", "security": "lock", "privacy": "lock", "team": "users", "collab": "users",
              "analytic": "chart", "insight": "chart", "report": "chart", "metric": "chart", "time": "clock",
              "schedul": "clock", "integrat": "link", "connect": "link", "global": "globe"}


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, round(v)))) for v in rgb)


def _rgb(h: str):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def _lum(h: str) -> float:
    r, g, b = (v / 255 for v in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _hls(h: str):
    return colorsys.rgb_to_hls(*(v / 255 for v in _rgb(h)))


def _from_hls(h, l, s) -> str:
    return _hex([v * 255 for v in colorsys.hls_to_rgb(h, l, s)])


def focus_region(img_path: Path, aspect: float = 1.8) -> list[float]:
    """Densest-detail window (edges), normalised [x, y, w, h]: where the camera zooms and the cursor clicks."""
    im = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
    if im is None:
        return [0.3, 0.25, 0.4, 0.3]
    H, W = im.shape
    e = cv2.Canny(im, 60, 160).astype(np.float32)
    ii = cv2.integral(e)
    best, out = -1.0, [0.3, 0.25, 0.4, 0.3]
    for fw in (0.3, 0.38, 0.46):
        w = int(W * fw); h = int(min(H * 0.6, w / aspect))
        for y in range(int(H * 0.08), max(int(H * 0.08) + 1, H - h - int(H * 0.05)), max(4, H // 40)):
            for x in range(int(W * 0.05), max(int(W * 0.05) + 1, W - w - int(W * 0.05)), max(4, W // 40)):
                s = ii[y + h, x + w] - ii[y, x + w] - ii[y + h, x] + ii[y, x]
                s = s / (w * h) * (1 - 0.15 * fw)   # a little preference for tighter boxes
                if s > best:
                    best, out = s, [x / W, y / H, w / W, h / H]
    return [round(v, 4) for v in out]


def crops(img_path: Path, n: int = 3) -> list[list[float]]:
    """Card-like sub-rectangles of a UI screenshot (contours of panels) used as floating layers."""
    im = cv2.imread(str(img_path))
    if im is None:
        return []
    H, W = im.shape[:2]
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    e = cv2.dilate(cv2.Canny(g, 40, 120), np.ones((5, 5), np.uint8))
    cnts, _ = cv2.findContours(e, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if 0.12 * W < w < 0.5 * W and 0.06 * H < h < 0.4 * H and 1.2 < w / h < 6:
            boxes.append((w * h, [x / W, y / H, w / W, h / H]))
    boxes.sort(key=lambda b: -b[0])
    out: list[list[float]] = []
    for _, b in boxes:
        if all(abs(b[0] - o[0]) + abs(b[1] - o[1]) > 0.15 for o in out):
            out.append([round(v, 4) for v in b])
        if len(out) == n:
            break
    return out


FAMILY = {"geometric_sans": "Outfit", "grotesk": "Inter", "mono": "Space Grotesk", "serif": "Fraunces", "display": "Bricolage Grotesque"}
WEIGHT = {"light": 300, "regular": 500, "medium": 600, "bold": 700, "black": 800}
TRANS_OF = {"cut": "cut", "whip": "whip", "zoom": "zoom", "fade": "fade", "slide": "slide", "iris": "iris", "panel": "panel",
            "morph": "zoom"}


def theme(product: dict, style: dict | None, read: dict | None = None) -> dict:
    colors = product.get("colors") or {}
    cands = [colors.get("primary"), colors.get("accent"), *(product.get("palette") or [])]
    cands = [c for c in cands if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)]
    # a monochrome brand (Linear, Notion) has a grey "primary": take the first saturated brand colour instead
    sat = [c for c in cands if _hls(c)[2] >= 0.35 and 0.2 <= _hls(c)[1] <= 0.8]
    primary = sat[0] if sat else "#5b6cff"
    ph, pl, ps = _hls(primary)
    read = read or {}
    dark = style["dark"] if style and "dark" in style else _lum(colors.get("background") or "#000000") < 0.5
    if read.get("theme") in ("dark", "light"):   # the read names the theme; measurement only when it does not
        dark = read["theme"] == "dark"
    bg = colors.get("background")
    if not bg or (_lum(bg) < 0.5) != dark:
        # near-neutral grounds: a brand-tinted dark bg reads as saturated across the whole frame (HSV S is high on
        # tinted darks); studio films sit at sat_mean 0.08 with colour only in accents
        bg = _from_hls(ph, 0.04, 0.06) if dark else _from_hls(ph, 0.975, 0.08)
        if (style or {}).get("sat_mean", 0.2) < 0.12:
            # exact greys: a 2-level tint on near-black is HSV saturation ~0.3 per pixel (measured), and the studio
            # films' dark grounds are neutral (e.g. Raycast 46,46,46)
            bg = "#0d0d0d" if dark else "#f7f7f7"
    fg = "#f5f6f7" if dark else "#0d0e12"
    accent = next((c for c in sat[1:] if abs(_hls(c)[0] - ph) > 0.05), None) or _from_hls((ph + 0.08) % 1, 0.62 if dark else 0.5, min(1, ps + 0.1))
    head = ((product.get("fonts") or {}).get("heading") or "").replace(" ", "")
    motion = style.get("motion_mean", 0.02) if style else 0.02
    sat = style.get("sat_mean", 0.2) if style else 0.2
    motifs = set(read.get("motifs") or [])
    calm = read.get("energy") == "calm" if read.get("energy") in ("calm", "energetic") else motion < 0.006
    shot_bgs = None
    if read.get("theme") == "colorful":   # Figma-like: each shot on its own saturated or tinted solid colour
        # one saturated brand shot, the rest tinted neutrals: colourful references still average sat ~0.23
        base = [primary, _from_hls(ph, 0.94, 0.12), "#111111", _from_hls(ph, 0.14, 0.08), accent]
        shot_bgs = [{"bg": c, "fg": "#0d0e12" if _lum(c) > 0.55 else "#f5f6f7",
                     "hl": next((h for h in (primary, accent, "#0d0e12", "#f5f6f7") if abs(_lum(h) - _lum(c)) > 0.35), None),
                     "muted": "rgba(13,14,18,.6)" if _lum(c) > 0.55 else "rgba(245,246,247,.7)"} for c in base]
    bgk = {"abstract_3d": "mesh", "photo": "mesh", "gradient": "mesh", "mesh": "mesh", "grid": "grid", "solid": "solid"}
    mg_bg = ((style or {}).get("motion_grammar") or {}).get("bg_style")
    bg_kind = bgk.get(read.get("background")) or bgk.get(mg_bg) or ("mesh" if sat > 0.12 else ("solid" if dark else "grid"))
    return {"bg": bg, "fg": fg, "primary": primary, "accent": accent,
            "font_heading": head if head in FONTS else FAMILY.get(read.get("type_family"), "Inter"), "font_body": "Inter",
            "heading_weight": WEIGHT.get(read.get("type_weight"), 650),
            "case": "upper" if read.get("type_case") == "upper" else "none",
            "background": bg_kind,
            "grain": (0.05 if "grain" in motifs else 0.0) if read else (0.06 if dark else 0.035),
            # camera glide strength from the reference's measured camera-motion share (k=1 at 0.20; /0.16 overshot Figma: 0.35 vs 0.22)
            "drift": round(min(1.6, max(0.5, (style or {}).get("global_motion_share") / 0.2)), 2)
                     if (style or {}).get("global_motion_share") is not None else (0.8 if calm else 1.0),
            "shot_bgs": shot_bgs,
            "blob_opacity": round(min(0.28, max(0.06, (style or {}).get("sat_mean", 0.15) * 1.1)), 3),
            # a near-monochrome reference (Raycast/Linear: frame saturation ~0) gets neutral light, not a brand-tinted
            # glow; tinted darks measured HSV saturation 0.35 against the reference's 0.0
            "blobs": (["#ffffff", "#8a8f98", "#ffffff"] if dark else ["#000000", "#6b7280", "#000000"])
                     if (style or {}).get("sat_mean", 0.2) < 0.12 else None, "radius": 16, "energy": round(float(motion), 4)}


def _words(text: str, n: int) -> str:
    return phrase(text, n)


def _short(s: str, n: int = 7) -> str:
    return phrase(s, n)


def _icon(text: str) -> str:
    t = text.lower()
    return next((v for k, v in ICON_WORDS.items() if k in t), "spark")


def _stat(product: dict):
    for s in [product.get("headline"), product.get("subheadline"), product.get("description"),
              *[f.get("body") for f in product.get("features") or []]]:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(x|%|×|k\+|m\+|배|만\+|천\+|\+)?\s*([A-Za-z가-힣][A-Za-z가-힣\s-]{2,32})", s or "")
        if m:
            lbl = re.sub(r"(?:\s+(?:와|과|및)|[와과])$", "", m.group(3).strip(" .,:;·-"))
            return {"value": float(m.group(1)) if "." in m.group(1) else int(m.group(1)),
                    "suffix": (m.group(2) or "").replace("×", "x"), "label": lbl}
    return None


def native_spec(shot: dict, root: Path, max_l1: float = 0.06) -> dict | None:
    """The shot's ui.json when it exists and rebuilt the capture closely enough; crops resolved to file URIs."""
    import json as _json
    rel = shot.get("spec")
    if not rel:
        cand = Path(root) / Path(shot["path"]).with_suffix(".json")
        rel = str(cand.relative_to(root)) if cand.exists() else None
    if not rel or not (Path(root) / rel).exists():
        return None
    try:
        u = _json.loads((Path(root) / rel).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    fid = (u.get("fidelity") or {}).get("l1")
    if u.get("src", {}).get("source") != "dom" and (fid is None or fid > max_l1):
        return None
    if u.get("src", {}).get("source") == "dom" and fid is not None and fid > 0.09:
        return None   # overlapping carousel cards (Notion ui_3, L1 0.108) rebuild as an empty panel with cut-off text
    if len([n for n in u.get("nodes", []) if n.get("type") == "text"]) < 3:
        return None
    sw, sh = u.get("src", {}).get("w") or 1, u.get("src", {}).get("h") or 1
    img_area = sum(n["box"][2] * n["box"][3] for n in u.get("nodes", []) if n.get("type") == "image" and n.get("box"))
    if img_area > 0.5 * sw * sh:
        return None   # mostly a pasted bitmap (Notion's hero image: L1 0.003 because it IS the image), not a rebuilt UI
    for n in u.get("nodes", []):
        if n.get("crop") and not str(n["crop"]).startswith("file:"):
            n["crop"] = (Path(root) / n["crop"]).resolve().as_uri()
    return u


def prompt_text(product: dict) -> str:
    return " ".join(str(product.get(k) or "") for k in ("prompt", "headline", "subheadline", "description"))


def board(product: dict, style: dict | None = None, *, size=(1920, 1080), fps: int = 30,
          duration: float | None = None, root: Path | None = None, read: dict | None = None,
          blueprint: dict | None = None, brief: dict | None = None, bpm: float | None = None,
          story: str = "beats") -> dict:
    if blueprint and blueprint.get("shots"):
        from .director import direct
        return direct(product, blueprint, size=size, fps=fps, duration=duration, root=root,
                      read=read, brief=brief, bpm=bpm, story=story)
    root = Path(root or ".")
    read = read or {}
    motifs = set(read.get("motifs") or [])

    def has(m: str, default: bool) -> bool:   # a read decides which motifs appear; without one, the heuristics do
        return (m in motifs) if motifs else default
    bpm = (style or {}).get("tempo", {}) or {}
    bpm = bpm.get("bpm") if bpm.get("conf", 0) > 0.2 else None
    bpm = float(bpm) if bpm and 80 <= bpm <= 160 else 120.0
    beat = 60 / bpm
    med = (style or {}).get("median_shot", 2.2)
    shot_len = max(3 * beat, min(8 * beat, round(med / beat) * beat))   # 3-8 beats; on the beat grid
    cut_rate = (style or {}).get("cuts_per_s", 0.4)
    tr_cycle = ["cut", "whip", "cut", "zoom", "panel"] if cut_rate > 0.45 else ["whip", "zoom", "slide", "panel", "fade"]

    name = product.get("name") or "Product"
    shots = product.get("screenshots") or []
    # product UI first (ingest's ui_score); the landing-page hero only when nothing else exists
    shots_img = sorted([s for s in shots if s.get("kind") in ("ui", "section")], key=lambda s: -float(s.get("ui_score") or 0))
    shots_img = shots_img or [s for s in shots if s.get("kind") == "hero"]
    mobile = next((s for s in product.get("screenshots") or [] if s.get("kind") == "mobile"), None)
    feats = [f for f in product.get("features") or [] if f.get("title")][:4]

    def shot_ref(s):
        p = (root / s["path"]).resolve()
        return {"path": p.as_uri(), "w": s["w"], "h": s["h"], "_file": str(p)}

    # pace from measurement: calm references (Linear, Vercel: motion_mean ≈ 0.001-0.002) get long glides, a typed
    # prompt and fades; energetic ones (Figma Config ≈ 0.017) get kinetic type, whips and panels
    calm = (style or {}).get("motion_mean", 0.01) < 0.006
    if read.get("energy") in ("calm", "energetic"):
        calm = read["energy"] == "calm"
    if calm:
        shot_len = max(shot_len, 6 * beat)
        tr_cycle = ["fade", "zoom", "fade", "slide"]
    if read.get("transitions"):
        tr_cycle = [TRANS_OF[t] for t in read["transitions"] if t in TRANS_OF] or tr_cycle
    plan: list[tuple[str, dict, float]] = []
    PRIO = {"title": 0, "ui_plane": 0, "logo": 0, "ui_hero": 1, "prompt": 1, "ui_zoom": 2, "features": 2, "stat": 3,
            "split": 3, "words": 4, "mobile": 4, "typewriter_hero": 0, "blur_title": 1, "cards_dof": 2, "flash": 3,
            "device3d": 1, "layers": 2, "spotlight": 2, "ui_native": 0.5, "ui_interactive": 1.2,
            "ux_exploded_3d": 1.25, "ux_tactile_3d": 1.5, "ux_carousel_3d": 1.8,
            "ux_workflow": 1.3, "ux_search_filter": 1.3, "ux_telemetry": 1.4, "ux_notify_sync": 1.5, "ux_toggle_sentence": 1.6,
            "kinetic_sentence": 0, "macro_ui": 1.5, "network": 2.5, "orbs": 3}   # rebuilt UI & interactive UX outrank static cards
    head = product.get("headline") or name
    hl = max(re.findall(r"[A-Za-z0-9가-힣]+", head) or [name], key=len)
    if motifs & {"narrative_text", "mixed_type"}:
        # studio hooks are a short story told in kinetic type (Researchly, Codex): problem lines, then the turn;
        # the LLM rewrites these lines, the heuristic splits the page's own description
        src = product.get("description") or product.get("subheadline") or head
        parts = [x.strip() for x in re.split(r"(?<=[.!?])\s+|,\s+|\s+(?:but|and|so)\s+", src) if len(x.strip().split()) >= 2][:2]
        lines = [_words(x, 6) for x in parts] + [_words(head, 6)]
        style_k = "color" if "photo" == read.get("background") or read.get("theme") == "colorful" else "serif"
        size_k = "huge" if "macro_ui" in motifs else "big"   # close-up language (Codex) carries into the type
        if size_k == "huge":
            lines = [_words(x, 2) for x in lines]
        plan.append(("kinetic_sentence", {"lines": lines[:3], "emphasis": [""] * len(lines[:3]), "style": style_k, "size": size_k},
                     max(shot_len, len(lines[:3]) * 4 * beat)))
    narrative = bool(motifs & {"narrative_text", "mixed_type"})
    if narrative:
        pass   # the kinetic hook ends on the headline; a separate title card would repeat it
    elif shots_img and (("tilted_plane" in (read.get("ui_treatment") or [])) if read.get("ui_treatment") else calm):
        plan.append(("ui_plane", {"shot": shot_ref(shots_img[0]), "focus": focus_region(Path(shot_ref(shots_img[0])["_file"])),
                                  "caption": _words(head, 7), "highlight": hl}, shot_len + 2 * beat))
    elif calm:   # no product UI: a typed statement carries the calm opening
        plan.append(("typewriter_hero", {"text": _words(head, 6), "highlight": hl}, shot_len + 2 * beat))
    else:
        plan.append(("title", {"kicker": "Introducing " + name if len(name) < 18 else "Introducing", "text": _words(head, 8),
                               "highlight": hl}, shot_len))
    verbs = [_words(f["title"], 1).strip(".:") + "." for f in feats[:3]]
    if has("kinetic_type", not calm) and len(verbs) == 3 and all(v.lower().strip(".") in VERBS for v in verbs):
        plan.append(("words", {"words": verbs}, max(shot_len, 6 * beat)))
    if feats and has("typing", calm or bool(re.search(r"\b(ai|agent|search|ask|assistant|chat|command)\b", " ".join(
            [prompt_text(product)] + [f["title"] + " " + (f.get("body") or "") for f in feats]), re.I))):
        plan.append(("prompt", {"placeholder": f"Ask {name}…", "text": _words(product.get("demo_prompt") or f"What can {name} do for my team?", 9),
                                "answer": _short(feats[0].get("body") or "", 10),
                                "results": [_words(f["title"], 6) for f in feats[1:]] or [_words(feats[0]["title"], 6)]},
                     shot_len + 2 * beat))
    if shots_img:
        uit = set(read.get("ui_treatment") or [])
        # product reveal: a browser frame when the reference uses one, else the laptop hero (shots_hero.js)
        reveal = "ui_hero" if ("browser_frame" in uit or not uit and calm) else "device3d"
        sub_head = _short(product.get("subheadline") or product.get("description") or "", 6)
        plan.append((reveal, {"headline": sub_head, "title": sub_head, "shot": shot_ref(shots_img[0])}, shot_len + 2 * beat))
        # detail shots: rebuild the UI natively (shots_ui.js) when a ui.json passed its fidelity check; screenshots
        # remain the fallback (user tip 2026-12-09: rebuild the UI in the video rather than show the capture)
        natives = [(s, native_spec(s, root)) for s in shots_img]
        natives = [(s, u) for s, u in natives if u]
        if "macro_ui" in motifs and natives:
            inp = next((u for _, u in natives if any(n.get("type") == "input" for n in u["nodes"])), natives[0][1])
            plan.append(("macro_ui", {"ui": inp, "target": "input", "text": _words(product.get("demo_prompt") or (feats[0]["title"] if feats else name), 6)},
                         max(shot_len, 6 * beat)))
        for i, (s, u) in enumerate(natives[:2]):
            label = feats[i]["title"] if i < len(feats) else None
            has_input = any(n.get("type") == "input" for n in u["nodes"])
            # crop to where the content is: a sparse spec (Notion card: a large empty white panel) reads as empty frame
            boxes = [n["box"] for n in u["nodes"] if n.get("type") in ("text", "input", "button", "icon", "image") and n.get("box")]
            crop = None
            if boxes:
                x0 = min(b[0] for b in boxes); y0 = min(b[1] for b in boxes)
                x1 = max(b[0] + b[2] for b in boxes); y1 = max(b[1] + b[3] for b in boxes)
                sw, sh = u["src"]["w"], u["src"]["h"]
                if (x1 - x0) * (y1 - y0) < 0.6 * sw * sh:
                    pad = 0.04 * max(sw, sh)
                    crop = [max(0, x0 - pad), max(0, y0 - pad), min(sw, x1 + pad) - max(0, x0 - pad), min(sh, y1 + pad) - max(0, y0 - pad)]
            plan.append(("ui_native", {"ui": u, "crop": crop, "label": _words(label or "", 4),
                                       "type": _words(product.get("demo_prompt") or (feats[i]["title"] if i < len(feats) else ""), 6)
                                       if has_input else None},
                         max(shot_len + 4 * beat, 3.5)))
        for i, s in enumerate(shots_img[:2] if not natives else []):
            ref = shot_ref(s)
            label = feats[i]["title"] if i < len(feats) else None
            focus = focus_region(Path(ref["_file"]))
            if i == 1 and "floating_cards" in uit and crops(Path(ref["_file"])):
                plan.append(("layers", {"shot": ref, "crops": crops(Path(ref["_file"]), 4)}, shot_len + 2 * beat))
            elif "cropped_detail" in uit or (i == 1 and not uit):
                body = feats[i].get("body") if i < len(feats) else None
                plan.append(("spotlight", {"shot": ref, "focus": focus, "label": _words(label or "", 4),
                                           "body": _short(body or "", 8)}, max(shot_len + 2 * beat, 2.8)))
            else:
                plan.append(("ui_zoom", {"shot": ref, "focus": focus, "label": _words(label or "", 4)},
                             max(shot_len + 2 * beat, 2.8)))
        if feats and len(shots_img) > 1:
            ref = shot_ref(shots_img[-1])
            plan.append(("split", {"title": _words(feats[0]["title"], 6), "body": _short(feats[0].get("body", ""), 12),
                                   "shot": ref, "crops": crops(Path(ref["_file"]))}, shot_len + 2 * beat))
    else:
        from .brief import detect_language, extract_stats
        from .uxsim import build_ux_params, classify_feature, synthesize_features
        lang_s = product.get("language") or detect_language(prompt_text(product))
        ux_feats = synthesize_features(product, lang=lang_s)
        ux_stats = list(product.get("stats") or []) or extract_stats(prompt_text(product))
        used_ux: list[str] = []
        for idx_u, uf in enumerate(ux_feats[:2]):
            uk = classify_feature(uf, product, lang=lang_s, used_kinds=used_ux)
            if uk == "ux_toggle_sentence":
                uk = "ux_workflow" if "ux_workflow" not in used_ux else "ux_telemetry"
            used_ux.append(uk)
            plan.append((uk, build_ux_params(uk, uf, ux_feats, product, ux_stats, lang=lang_s, feat_idx=idx_u), max(shot_len, 6 * beat)))
    if feats and has("depth_of_field", calm) and len(feats) >= 3:   # calm references: one focus moving along a row (Raycast-like)
        plan.append(("cards_dof", {"items": [{"title": _words(f["title"], 3), "icon": _icon(f["title"] + " " + (f.get("body") or ""))}
                                             for f in (product.get("features") or [])[:7]]}, shot_len + 2 * beat))
    elif feats:
        plan.append(("features", {"title": _short(product.get("cta_heading") or "Everything you need", 5),
                                  "items": [{"title": _words(f["title"], 3), "body": _short(f.get("body", ""), 6),
                                             "icon": _icon(f["title"] + " " + (f.get("body") or ""))} for f in feats]},
                     shot_len + 2 * beat))
    if "network" in motifs and len(feats) >= 3:
        plan.append(("network", {"center": name, "nodes": [_words(f["title"], 2) for f in (product.get("features") or [])[:6]],
                                 "caption": _short(product.get("subheadline") or "", 8)}, shot_len + 2 * beat))
    if "3d_objects" in motifs:
        plan.append(("orbs", {"text": _short(product.get("subheadline") or head, 7)}, shot_len))
    st = _stat(product)
    if st:
        plan.append(("stat", st, shot_len))
    if mobile:
        plan.append(("mobile", {"title": _short(product.get("description") or "", 5), "shot": shot_ref(mobile)}, shot_len + 2 * beat))
    allf = [f for f in product.get("features") or [] if f.get("title")]
    if has("rapid_text", not calm) and len(allf) >= 4:   # energetic references: a rapid "what's new" list before the sign-off
        plan.append(("flash", {"label": "NEW", "items": [_words(f["title"], 4) for f in allf[:6]]}, max(shot_len, 6 * beat)))
    logo = product.get("logo")
    if has("blur_in", calm):   # Linear-like sign-off: the name sharpens out of blur, the promise types on
        plan.append(("blur_title", {"text": name + ".", "sub": _short(product.get("subheadline") or product.get("description") or "", 6)},
                     shot_len + 2 * beat))
    wordmark = False
    if logo:
        im = cv2.imread(str(root / logo), cv2.IMREAD_UNCHANGED)
        wordmark = im is not None and im.shape[1] / max(1, im.shape[0]) > 2.2
    plan.append(("logo", {"name": name, "logo": (root / logo).resolve().as_uri() if logo else None, "wordmark": wordmark,
                          "tagline": _short(product.get("subheadline") or product.get("description") or "", 7),
                          "cta": (product.get("url") or "").replace("https://", "").replace("www.", "").rstrip("/") or None},
                 max(shot_len + 2 * beat, 3.0)))

    # text-only shots last as long as their copy needs (0.35 s/word + 1 s for the entrance), not a fixed shot length:
    # studio text dwell median 0.8 s per text region; ours was z +5.3 on the Raycast-style edit
    TEXT_ONLY = {"typewriter_hero", "title", "blur_title"}   # kinetic_sentence sizes itself per line

    def _need(tpl, params):
        words = len(" ".join(str(params.get(k, "")) for k in ("text", "kicker", "sub")).split())
        return max(4 * beat, -(-(0.35 * words + 1.0 + (0.04 * len(str(params.get("text", ""))) if tpl == "typewriter_hero" else 0)) // beat) * beat)
    plan = [(t, p, min(d, _need(t, p)) if t in TEXT_ONLY else d) for t, p, d in plan]
    if duration:
        # fit by dropping the least important shots (a second ui_zoom ranks below the first), never by squeezing
        # every shot below the reference's pace; then stretch/shrink on the beat grid to land on the length
        rank = sorted(range(len(plan)), key=lambda i: (PRIO.get(plan[i][0], 5) + (0.5 if plan[i][0] in [p[0] for p in plan[:i]] else 0), i))
        keep, total = [], 0.0
        for i in rank:
            if total + plan[i][2] <= duration * 1.15 or len(keep) < 3:
                keep.append(i); total += plan[i][2]
        plan = [plan[i] for i in sorted(keep)]
        # stretch at most 25%: a montage that runs out of content ends early rather than slowing below its pace
        k = min(1.25, duration / sum(d for _, _, d in plan))
        plan = [(t, p, max(3 * beat, round(d * k / beat) * beat)) for t, p, d in plan]
    shots, t = [], 0.0
    for i, (tpl, params, d) in enumerate(plan):
        params = {k: v for k, v in params.items() if v not in (None, "", [])}
        if "shot" in params:
            params["shot"] = {k: v for k, v in params["shot"].items() if not k.startswith("_")}
        tr = "cut" if i == 0 else ("whip" if tpl == "ui_hero" else ("slide" if tpl == "logo" else tr_cycle[i % len(tr_cycle)]))
        shots.append({"id": f"s{i + 1}", "template": tpl, "start": round(t, 4), "dur": round(d, 4), "in": tr,
                      "td": round(min(0.35, beat * 0.5), 4), "params": params})
        t += d
    from .director import plan_continuity
    plan_continuity(shots, size=size)
    return {"size": list(size), "fps": fps, "duration": round(t, 4), "bpm": bpm, "beat": round(beat, 4),
            "actor_enabled": True,
            "theme": theme(product, style, read), "read": read, "product": {"name": name, "url": product.get("url"), "logo": product.get("logo")},
            "shots": shots, "style_source": (style or {}).get("video")}
