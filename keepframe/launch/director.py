"""Blueprint-driven Creative Director: maps measured reference choreography (`keepframe.blueprint/1`)
and user product/brief/assets into a `storyboard.json` that preserves the reference's style while
telling an original SaaS launch story in the user's brand and language.
"""
from __future__ import annotations

import colorsys
import math
import re
from pathlib import Path
from typing import Any

import cv2

from .brief import detect_language, extract_stats
from .copy import phrase
from .story import VERBS, _icon, _stat, crops, focus_region, native_spec, prompt_text

_FONT_ALIASES = {
    "geometric_sans": "Outfit",
    "grotesk": "Inter",
    "mono": "Space Grotesk",
    "serif": "Fraunces",
    "display": "Bricolage Grotesque",
}

_KO_STOP = {"및", "또는", "그리고", "위한", "대한", "통해", "하는", "있는", "없는", "이", "그", "저", "것", "수", "더", "가장"}
_EN_STOP = {"and", "for", "the", "your", "to", "of", "with", "a", "an", "in", "on", "or", "is", "are", "our", "its"}


def _rgb(h: str) -> tuple[int, int, int]:
    s = h.lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, round(v)))) for v in rgb)


def _lum(h: str) -> float:
    def lin(c: int) -> float:
        x = c / 255.0
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    r, g, b = _rgb(h)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _hls(h: str) -> tuple[float, float, float]:
    r, g, b = (v / 255.0 for v in _rgb(h))
    return colorsys.rgb_to_hls(r, g, b)


def _from_hls(h: float, l: float, s: float) -> str:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return _hex((r * 255.0, g * 255.0, b * 255.0))


def _ensure_contrast(color_hex: str, bg_hex: str, min_ratio: float = 3.4) -> str:
    """Adjust lightness of `color_hex` so it maintains readable contrast on `bg_hex`."""
    if _contrast(color_hex, bg_hex) >= min_ratio:
        return color_hex
    h, l, s = _hls(color_hex)
    bg_dark = _lum(bg_hex) < 0.45
    step = 0.05 if bg_dark else -0.05
    cur_l = l
    for _ in range(18):
        cur_l = max(0.04, min(0.96, cur_l + step))
        cand = _from_hls(h, cur_l, s)
        if _contrast(cand, bg_hex) >= min_ratio:
            return cand
    return "#f5f6f7" if bg_dark else "#0d0e12"


def _brand_colors(product: dict) -> tuple[str, str]:
    colors = product.get("colors") or {}
    cands = [colors.get("primary"), colors.get("accent"), *(product.get("palette") or [])]
    cands = [c for c in cands if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)]
    sat = [c for c in cands if _hls(c)[2] >= 0.30 and 0.16 <= _hls(c)[1] <= 0.84]
    primary = sat[0] if sat else (cands[0] if cands and _hls(cands[0])[2] >= 0.2 else "#5b6cff")
    ph, _pl, ps = _hls(primary)
    accent = next((c for c in sat[1:] if abs(_hls(c)[0] - ph) > 0.05), None)
    if not accent:
        accent = _from_hls((ph + 0.09) % 1.0, 0.60, min(1.0, max(0.55, ps)))
    return primary, accent


def _shot_theme(polarity: str, primary: str, accent: str, ref_sat: float, accent_idx: int) -> dict[str, Any]:
    ph, _pl, _ps = _hls(primary)
    if polarity == "accent":
        bg = primary if accent_idx % 2 == 0 else accent
        ink_dark = "#0d0e12"
        ink_light = "#f5f6f7"
        fg = ink_dark if _contrast(ink_dark, bg) >= _contrast(ink_light, bg) else ink_light
        is_fg_dark = _lum(fg) < 0.45
        hl = next((c for c in (accent if bg == primary else primary, fg) if _contrast(c, bg) >= 3.2), fg)
        return {
            "bg": bg,
            "fg": fg,
            "hl": hl,
            "primary": hl,
            "muted": "rgba(13,14,18,0.68)" if is_fg_dark else "rgba(245,246,247,0.76)",
            "surface": "rgba(255,255,255,0.88)" if is_fg_dark else "rgba(13,14,18,0.28)",
            "line": "rgba(13,14,18,0.16)" if is_fg_dark else "rgba(245,246,247,0.22)",
        }
    if polarity == "light":
        bg = "#f7f8fa" if ref_sat < 0.12 else _from_hls(ph, 0.965, 0.09)
        fg = "#0d0e12"
        p_adj = _ensure_contrast(primary, bg, 3.4)
        return {
            "bg": bg,
            "fg": fg,
            "hl": p_adj,
            "primary": p_adj,
            "muted": "rgba(13,14,18,0.64)",
            "surface": "#ffffff",
            "line": "rgba(13,14,18,0.12)",
        }
    # dark
    bg = "#0d0d0f" if ref_sat < 0.12 else _from_hls(ph, 0.045, 0.10)
    fg = "#f5f6f7"
    p_adj = _ensure_contrast(primary, bg, 3.4)
    return {
        "bg": bg,
        "fg": fg,
        "hl": p_adj,
        "primary": p_adj,
        "muted": "rgba(245,246,247,0.66)",
        "surface": "rgba(255,255,255,0.06)",
        "line": "rgba(245,246,247,0.13)",
    }


def _highlight_word(text: str, lang: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9가-힣]+", text or "")
    stop = _KO_STOP if lang == "ko" else _EN_STOP
    cands = [t for t in tokens if t.casefold() not in stop and len(t) >= (2 if lang == "ko" else 3)]
    if not cands:
        cands = tokens
    return max(cands, key=len) if cands else ""


def _emphasis_for_lines(lines: list[str], lang: str) -> list[str]:
    return [_highlight_word(ln, lang) for ln in lines]


def _scale_shots(bp_shots: list[dict[str, Any]], target_dur: float, fps: int, bpm: float | None = None) -> list[dict[str, Any]]:
    if not bp_shots:
        return []
    raw_total = sum(max(0.4, float(s.get("dur_s") or 1.5)) for s in bp_shots) or target_dur
    k = target_dur / raw_total
    scaled: list[dict[str, Any]] = []
    for s in bp_shots:
        sc = dict(s)
        sc["dur_s"] = max(0.55, float(s.get("dur_s") or 1.5) * k)
        scaled.append(sc)

    # Cap at 16 shots by merging shortest adjacent middle shots
    while len(scaled) > 16:
        idx = min(range(1, len(scaled) - 1), key=lambda i: scaled[i]["dur_s"])
        neighbor = idx - 1 if idx > 1 else idx + 1
        scaled[neighbor]["dur_s"] += scaled[idx]["dur_s"]
        scaled.pop(idx)

    # Merge any micro-shots (< 0.65s) when many shots exist
    while len(scaled) > 3:
        too_short = [i for i, s in enumerate(scaled) if s["dur_s"] < 0.65]
        if not too_short:
            break
        idx = too_short[0]
        if idx == 0:
            scaled[1]["dur_s"] += scaled[0]["dur_s"]
            scaled.pop(0)
        elif idx == len(scaled) - 1:
            scaled[-2]["dur_s"] += scaled[-1]["dur_s"]
            scaled.pop(-1)
        else:
            scaled[idx - 1]["dur_s"] += scaled[idx]["dur_s"]
            scaled.pop(idx)

    # Snap durations to exact frames (or gentle half-beats when explicit music BPM is supplied)
    if bpm and 60 <= bpm <= 180:
        half_beat = 30.0 / bpm
        for s in scaled:
            s["dur_s"] = max(2 * half_beat, round(s["dur_s"] / half_beat) * half_beat)
    else:
        for s in scaled:
            frames = max(int(round(0.60 * fps)), int(round(s["dur_s"] * fps)))
            s["dur_s"] = round(frames / fps, 4)

    return scaled


_DANGLING_TAIL = {
    "the", "a", "an", "at", "in", "on", "for", "of", "to", "with", "by", "and", "or", "via",
    "의", "로", "으로", "와", "과", "을", "를", "은", "는", "이", "가", "에", "및",
}


def _reference_evidence(shot: dict) -> dict | None:
    """Copy bounded measurements, not source text, assets, or the editor's reinterpreted archetype."""
    start, end = shot.get("start_s"), shot.get("end_s")
    if not (isinstance(start, (int, float)) and isinstance(end, (int, float))
            and math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
        return None
    motion, comp = shot.get("motion") or {}, shot.get("composition") or {}
    measurements = {
        key: value for key, value in {
            "camera_share": motion.get("camera_share"),
            "motion_energy": motion.get("energy_mean"),
            "text_height_fraction": comp.get("max_text_h_frac"),
        }.items() if isinstance(value, (int, float)) and math.isfinite(value) and 0 <= value <= 1
    }
    return {
        "source": "measured_blueprint",
        "shot_index": shot.get("index"),
        "interval_s": [start, end],
        "measurements": measurements,
        "interpretation": {"method": "heuristic", "archetype": shot.get("archetype"),
                           "polarity": shot.get("polarity"), "transition": (shot.get("transition_in") or {}).get("type")},
    }


def _first_phrase(text: str, max_words: int, max_chars: int) -> str:
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return ""
    # Prefer a complete first sentence/clause (without splitting decimal numbers like 1.8ms or 99.9%)
    first_clause = re.split(r"(?<!\d)[.!?](?!\d)(?:\s+|$)|\n+", clean)[0].strip(" ,·—–-")
    if first_clause and len(first_clause) <= max_chars + 10 and len(first_clause.split()) <= max_words + 1:
        words = first_clause.split()
    else:
        p = phrase(clean, max_words)
        words = p.split()
        if len(p) > max_chars:
            out: list[str] = []
            for w in words:
                cand = " ".join(out + [w])
                if len(cand) > max_chars and out:
                    break
                out.append(w)
            words = out or words[:1]
    while len(words) > 1 and words[-1].rstrip(".,:;!?").casefold() in _DANGLING_TAIL:
        words.pop()
    return (" ".join(words) or clean[:max_chars]).strip()


def direct(
    product: dict,
    blueprint: dict,
    *,
    size: tuple[int, int] = (1920, 1080),
    fps: int = 30,
    duration: float | None = None,
    root: Path | None = None,
    read: dict | None = None,
    brief: dict | None = None,
    bpm: float | None = None,
    demo_layout: str = "reference",
) -> dict[str, Any]:
    """Build a storyboard directly driven by `blueprint` (cadence, transitions, polarity, archetypes)."""
    root = Path(root or ".")
    read = read or (blueprint.get("read") or {})
    brief = brief or {}
    lang = product.get("language") or brief.get("language") or detect_language(
        " ".join(str(product.get(k) or "") for k in ("name", "headline", "description"))
    )

    name = product.get("name") or "Product"
    head = product.get("headline") or name
    sub = product.get("subheadline") or product.get("description") or head
    desc = product.get("description") or sub or head
    primary, accent = _brand_colors(product)

    mg = blueprint.get("motion_grammar") or {}
    bp_shots = blueprint.get("shots") or []
    reference_by_index = {shot.get("index"): shot for shot in bp_shots}
    ref_dur = float(blueprint.get("duration") or 20.0)
    target_dur = float(duration) if duration else max(8.0, min(45.0, ref_dur))

    # Fallback if blueprint had empty shots
    if not bp_shots:
        bp_shots = [
            {"index": 0, "dur_s": target_dur * 0.30, "polarity": "dark" if blueprint.get("dark", True) else "light",
             "transition_in": {"type": "cut", "dir": None, "td": 0.0},
             "motion": {"energy_mean": 0.01, "camera_share": 0.2, "ease_profile": "smooth"},
             "composition": {"max_text_h_frac": 0.14}, "archetype": "kinetic_hook"},
            {"index": 1, "dur_s": target_dur * 0.45, "polarity": "dark" if blueprint.get("dark", True) else "light",
             "transition_in": {"type": "whip", "dir": "left", "td": 0.25},
             "motion": {"energy_mean": 0.012, "camera_share": 0.2, "ease_profile": "smooth"},
             "composition": {"max_text_h_frac": 0.08}, "archetype": "ui_showcase"},
            {"index": 2, "dur_s": target_dur * 0.25, "polarity": "dark" if blueprint.get("dark", True) else "light",
             "transition_in": {"type": "slide", "dir": "up", "td": 0.25},
             "motion": {"energy_mean": 0.008, "camera_share": 0.15, "ease_profile": "smooth"},
             "composition": {"max_text_h_frac": 0.10}, "archetype": "logo_lockup"},
        ]

    # When explicit music track BPM is absent, keep exact reference cadence (no artificial BPM snapping)
    bp_tempo = (blueprint.get("tempo") or {})
    eff_bpm = float(bpm) if bpm else (float(bp_tempo.get("bpm")) if bp_tempo.get("conf", 0) > 0.25 else 120.0)
    eff_bpm = eff_bpm if 60 <= eff_bpm <= 180 else 120.0
    scaled_shots = _scale_shots(bp_shots, target_dur, fps, bpm=bpm)

    # Asset & content pools (user-uploaded assets prioritized first)
    all_clips = list(product.get("video_clips") or [])
    clip_pool = [
        {
            **cl,
            "poster_uri": (root / cl["poster"]).resolve().as_uri(),
            "frame_uris": [(root / f).resolve().as_uri() for f in cl.get("frames", [])],
        }
        for cl in all_clips
        if cl.get("frames") and (root / cl["frames"][0]).exists()
    ]

    def clip_spec(cl: dict) -> dict:
        return {"poster": cl["poster_uri"], "frames": cl["frame_uris"], "w": cl["w"], "h": cl["h"],
                "fps": cl["fps"], "duration": cl["duration"],
                **({"frame_times_s": cl["frame_times_s"]} if cl.get("frame_times_s") else {})}

    raw_shots = list(product.get("screenshots") or [])
    non_clip_shots = [
        s for s in raw_shots
        if (s.get("kind") in ("ui", "section") or s.get("user_uploaded")) and not s.get("from_clip")
    ]
    # A decoded clip already tells its own before → after story. Its preview
    # poster is not a second product state; using it later can undo the payoff.
    base_pool = non_clip_shots if (non_clip_shots or clip_pool) else [
        s for s in raw_shots if s.get("kind") in ("ui", "section") or s.get("user_uploaded")
    ]
    shots_img = sorted(
        base_pool,
        key=lambda s: (0 if s.get("user_uploaded") else 1, -float(s.get("ui_score") or 0)),
    ) or [s for s in raw_shots if s.get("kind") == "hero"]

    has_user_clip = bool(clip_pool)
    has_user_img = any(s.get("user_uploaded") and not s.get("from_clip") for s in shots_img)
    ui_arches = {"ui_showcase", "ui_detail", "split_showcase"}
    workflow = None
    if has_user_clip and (demo_layout in {"proof", "context"} or (demo_layout == "auto" and not has_user_img)):
        from .shot_grammar import measure_reference_ui_shots
        from .workflow import plan_workflow
        automatic_layout = demo_layout == "auto"
        if automatic_layout:
            headline = str(product.get("headline") or "").strip().casefold()
            demo_layout = "context" if headline and headline != name.casefold() and target_dur >= 9 else "proof"
        scaled_shots, workflow = plan_workflow(bp_shots, clip_pool, target_dur, fps, demo_layout)
        if automatic_layout:
            workflow["automatic_layout"] = True
        if profiles := measure_reference_ui_shots(list(reference_by_index.values())):
            workflow["reference_ui_shots"] = profiles
    elif (has_user_clip or has_user_img) and len(scaled_shots) >= 3:
        mid_indices = [idx for idx in range(1, len(scaled_shots) - 1)]
        if not any(scaled_shots[idx].get("archetype") in ui_arches for idx in mid_indices):
            need = 2 if (has_user_clip and has_user_img and len(mid_indices) >= 2 and len(scaled_shots) >= 4) else 1
            for idx in sorted(mid_indices, key=lambda j: -float(scaled_shots[j].get("dur_s") or 0.0))[:need]:
                scaled_shots[idx]["archetype"] = "ui_showcase"

    def shot_ref(s: dict) -> dict:
        p = (root / s["path"]).resolve()
        return {"path": p.as_uri(), "w": s["w"], "h": s["h"], "_file": str(p)}

    native_pool: list[tuple[dict, dict]] = []
    for s in shots_img:
        u = native_spec(s, root)
        if u:
            native_pool.append((s, u))

    mobile_shot = next((s for s in raw_shots if s.get("kind") == "mobile"), None)
    feats = [f for f in (product.get("features") or []) if f.get("title")]
    stats_list = list(product.get("stats") or []) or extract_stats(prompt_text(product))
    if not stats_list:
        st0 = _stat(product)
        if st0:
            stats_list = [st0]

    # Hook lines (problem / insight -> product headline)
    raw_lines = [
        re.sub(r"^[A-Za-z가-힣_]{2,16}\s*[:：]\s*", "", ln).strip()
        for ln in re.split(r"(?<!\d)[.!?](?!\d)\s+|\n+|,\s+", desc)
        if len(ln.strip()) >= 4
    ]
    hook_lines: list[str] = []
    for ln in raw_lines:
        if not ln:
            continue
        cand = _first_phrase(ln, 6, 44)
        if cand and cand.casefold() != _first_phrase(head, 6, 44).casefold():
            hook_lines.append(cand)
        if len(hook_lines) >= 2:
            break
    hook_lines.append(_first_phrase(head, 6, 44))
    if len(hook_lines) < 2:
        hook_lines.insert(0, _first_phrase(sub, 6, 44) if sub != head else name)

    # Track consumed assets/content so shots stay diverse
    used_clips = 0
    used_natives = 0
    used_imgs = 0
    used_feat_idx = 0
    used_stats = 0
    used_logo = False
    accent_counter = 0

    def next_shot_img() -> dict | None:
        nonlocal used_imgs
        if not shots_img:
            return None
        s = shots_img[used_imgs % len(shots_img)]
        used_imgs += 1
        return s

    def next_feat() -> dict:
        nonlocal used_feat_idx
        if not feats:
            return {"title": _first_phrase(head, 4, 24), "body": _first_phrase(sub, 8, 52)}
        f = feats[used_feat_idx % len(feats)]
        used_feat_idx += 1
        return f

    # Compute global theme
    theme_mode = blueprint.get("theme_mode") or ("dark" if blueprint.get("dark", True) else "light")
    global_sat = float(blueprint.get("sat_mean", 0.15))
    calm = bool(mg.get("calm", False))
    base_pol = "dark" if theme_mode == "dark" else ("light" if theme_mode == "light" else scaled_shots[0].get("polarity", "dark"))
    base_theme = _shot_theme(base_pol if base_pol in ("dark", "light") else "dark", primary, accent, global_sat, 0)

    head_font_raw = ((product.get("fonts") or {}).get("heading") or "").strip()
    if lang == "ko":
        font_heading = "Pretendard"
        font_body = "Pretendard"
    elif head_font_raw:
        font_heading = head_font_raw
        font_body = "Inter"
    else:
        tf = (read or {}).get("type_family")
        font_heading = _FONT_ALIASES.get(tf, "Inter")
        font_body = "Inter"

    logo_rel = product.get("logo")
    logo_uri = None
    wordmark = False
    if logo_rel and (root / logo_rel).is_file():
        logo_uri = (root / logo_rel).resolve().as_uri()
        im = cv2.imread(str(root / logo_rel), cv2.IMREAD_UNCHANGED)
        wordmark = im is not None and im.shape[1] / max(1, im.shape[0]) > 2.2

    out_shots: list[dict[str, Any]] = []
    t_cursor = 0.0
    n_shots = len(scaled_shots)
    last_tpl: str | None = None
    closeup_budget = max(1, min(3, len(shots_img) * 2)) if shots_img else 0
    closeup_used = 0
    fallback_rot = 0

    for i, bs in enumerate(scaled_shots):
        d = float(bs["dur_s"])
        pol = bs.get("polarity") or base_pol
        shot_sat = float((bs.get("palette") or {}).get("sat_mean", global_sat))
        stheme = _shot_theme(pol, primary, accent, shot_sat, accent_counter)
        if pol == "accent":
            accent_counter += 1

        # Keep #bg mesh/grid visible when shot shares base canvas polarity & background
        if pol != "accent" and stheme["bg"] == base_theme["bg"] and theme_mode != "colorful":
            stheme = {**stheme, "transparent_bg": True}

        arch = bs.get("archetype") or "hero_title"
        if i == n_shots - 1:
            arch = "logo_lockup"
        elif arch == "ui_detail" and used_clips >= len(clip_pool) and (
            closeup_used >= closeup_budget or last_tpl in ("ui_zoom", "spotlight")
        ):
            # Rotate repeated detail shots across rich SaaS motion templates instead of zooming the same static screenshot
            cycle = ["feature_grid", "split_showcase", "macro_control", "stat_callout"]
            arch = cycle[fallback_rot % len(cycle)]
            fallback_rot += 1
            if arch == "split_showcase" and not shots_img:
                arch = "feature_grid"
            if arch == "stat_callout" and used_stats >= len(stats_list):
                arch = "hero_title"

        comp = bs.get("composition") or {}
        mot = bs.get("motion") or {}
        trans = bs.get("transition_in") or {"type": "cut", "dir": None, "td": 0.0}

        tpl = "title"
        params: dict[str, Any] = {}
        shot_asset_path: str | None = None

        if arch == "logo_lockup" and not used_logo:
            used_logo = True
            tpl = "logo"
            cta_val = product.get("cta") or ((product.get("url") or "").replace("https://", "").replace("www.", "").rstrip("/") or None)
            params = {
                "name": (product.get("name") or "") if workflow else name,
                "logo": logo_uri,
                "wordmark": wordmark,
                "tagline": "" if workflow else _first_phrase(sub, 7, 46),
                "cta": cta_val,
                **({"compact": True} if workflow else {}),
            }
        elif arch == "kinetic_hook":
            size_k = "huge" if float(comp.get("max_text_h_frac") or 0) >= 0.16 else "big"
            lines_use = [_first_phrase(x, 3 if size_k == "huge" else 6, 22 if size_k == "huge" else 44) for x in hook_lines[:3]]
            if d < 1.8:
                lines_use = lines_use[:2]
            style_k = "color" if pol == "accent" or theme_mode == "colorful" else "serif"
            tpl = "kinetic_sentence"
            params = {
                "lines": lines_use,
                "emphasis": _emphasis_for_lines(lines_use, lang),
                "style": style_k,
                "size": size_k,
            }
        elif arch == "ui_showcase":
            if used_clips < len(clip_pool):
                cl = clip_pool[used_clips]
                used_clips += 1
                shot_asset_path = cl.get("poster")
                tpl = "ui_clip"
                f = next_feat()
                lbl = _first_phrase(f["title"], 4, 26)
                params = {
                    "headline": _first_phrase(head, 6, 44) if d >= 2.2 and not workflow else "",
                    "label": lbl,
                    "highlight": _highlight_word(lbl or head, lang),
                    "clip": clip_spec(cl),
                }
            elif used_natives < len(native_pool):
                _s, u = native_pool[used_natives]
                used_natives += 1
                shot_asset_path = _s.get("path")
                f = next_feat()
                tpl = "ui_native"
                params = {
                    "ui": u,
                    "label": _first_phrase(f["title"], 4, 24),
                    "type": _first_phrase(product.get("demo_prompt") or f["title"], 6, 36),
                }
            else:
                img = next_shot_img()
                if img is not None:
                    shot_asset_path = img.get("path")
                    sref = shot_ref(img)
                    tpl = "ui_plane" if (float(mot.get("camera_share") or 0) >= 0.30 or calm) else "device3d"
                    if tpl == "ui_plane":
                        params = {
                            "shot": sref,
                            "focus": focus_region(Path(sref["_file"])),
                            "caption": _first_phrase(head, 6, 44),
                            "highlight": _highlight_word(head, lang),
                        }
                    else:
                        f = next_feat()
                        h_txt = _first_phrase(f["title"], 5, 40)
                        params = {"title": h_txt, "headline": h_txt, "highlight": _highlight_word(h_txt, lang), "shot": sref}
                else:
                    f = next_feat()
                    tpl = "prompt"
                    params = {
                        "placeholder": f"{name}..." if lang == "ko" else f"Ask {name}...",
                        "text": _first_phrase(product.get("demo_prompt") or f["title"], 8, 46),
                        "answer": _first_phrase(f.get("body") or sub, 10, 60),
                        "results": [_first_phrase(x["title"], 5, 36) for x in feats[:3]] or [_first_phrase(head, 5, 36)],
                    }
        elif arch == "ui_detail":
            if used_clips < len(clip_pool):
                cl = clip_pool[used_clips]
                used_clips += 1
                shot_asset_path = cl.get("poster")
                f = next_feat()
                tpl = "ui_clip"
                params = {
                    "label": _first_phrase(f["title"], 4, 24),
                    "clip": clip_spec(cl),
                }
            elif used_natives < len(native_pool):
                _s, u = native_pool[used_natives]
                used_natives += 1
                shot_asset_path = _s.get("path")
                f = next_feat()
                tpl = "ui_native"
                params = {"ui": u, "label": _first_phrase(f["title"], 4, 24), "type": _first_phrase(product.get("demo_prompt") or "", 6, 36)}
            else:
                img = next_shot_img()
                if img is not None:
                    closeup_used += 1
                    shot_asset_path = img.get("path")
                    sref = shot_ref(img)
                    f = next_feat()
                    focus = focus_region(Path(sref["_file"]))
                    if d >= 2.3 and f.get("body"):
                        tpl = "spotlight"
                        params = {"shot": sref, "focus": focus, "label": _first_phrase(f["title"], 4, 24), "body": _first_phrase(f["body"], 8, 60)}
                    else:
                        tpl = "ui_zoom"
                        params = {"shot": sref, "focus": focus, "label": _first_phrase(f["title"], 4, 24) if d >= 1.5 else ""}
                else:
                    f = next_feat()
                    tpl = "features"
                    params = {
                        "title": _first_phrase(f["title"], 4, 26),
                        "items": [{"title": _first_phrase(x["title"], 3, 22), "body": _first_phrase(x.get("body", ""), 6, 40), "icon": _icon(x["title"])} for x in feats[:4]] or [{"title": _first_phrase(head, 3, 22), "body": _first_phrase(sub, 6, 40), "icon": "spark"}],
                    }
        elif arch == "split_showcase":
            img = next_shot_img()
            f = next_feat()
            if img is not None:
                shot_asset_path = img.get("path")
                sref = shot_ref(img)
                tpl = "split"
                params = {
                    "title": _first_phrase(f["title"], 5, 32),
                    "body": _first_phrase(f.get("body") or sub, 10, 72),
                    "highlight": _highlight_word(f["title"], lang),
                    "shot": sref,
                    "crops": crops(Path(sref["_file"])),
                }
            elif clip_pool:
                cl = clip_pool[0]
                shot_asset_path = cl.get("poster")
                tpl = "ui_clip"
                params = {"headline": _first_phrase(f["title"], 5, 32), "clip": clip_spec(cl)}
            else:
                tpl = "features"
                params = {
                    "title": _first_phrase(f["title"], 4, 26),
                    "items": [{"title": _first_phrase(x["title"], 3, 22), "body": _first_phrase(x.get("body", ""), 6, 40), "icon": _icon(x["title"])} for x in feats[:4]] or [{"title": _first_phrase(head, 3, 22), "body": _first_phrase(sub, 6, 40), "icon": "spark"}],
                }
        elif arch == "macro_control":
            f = next_feat()
            u = native_pool[0][1] if native_pool else None
            if u:
                shot_asset_path = native_pool[0][0].get("path")
            tpl = "macro_ui"
            params = {
                "ui": u,
                "target": "input",
                "text": _first_phrase(product.get("demo_prompt") or f["title"], 6, 36),
                "placeholder": f"{name}..." if lang == "ko" else f"Ask {name}...",
                "icon": _icon(f["title"]),
            }
        elif arch == "feature_grid":
            items = [{"title": _first_phrase(x["title"], 3, 22), "body": _first_phrase(x.get("body", ""), 6, 40), "icon": _icon(x["title"] + " " + x.get("body", ""))} for x in (feats[:4] or [{"title": name, "body": sub}])]
            if calm and len(items) >= 3:
                tpl = "cards_dof"
                params = {"items": items}
            elif d < 2.2:
                tpl = "grid_reveal"
                params = {"title": _first_phrase(head, 4, 26), "items": items}
            else:
                tpl = "features"
                params = {"title": "핵심 기능" if lang == "ko" else "Core capabilities", "items": items}
        elif arch == "network_diagram":
            nodes = [_first_phrase(x["title"], 2, 16) for x in feats[:6]]
            if len(nodes) < 3:
                nodes = [name, _first_phrase(head, 2, 16), _first_phrase(sub, 2, 16)]
            tpl = "network"
            params = {"center": name, "nodes": nodes, "caption": _first_phrase(sub, 7, 48)}
        elif arch == "ambient_visual":
            f = next_feat()
            tpl = "orbs"
            txt = _first_phrase(f["title"] if i > 0 else head, 5, 34)
            params = {"text": txt, "highlight": _highlight_word(txt, lang), "count": 5}
        elif arch == "stat_callout" and used_stats < len(stats_list):
            st = stats_list[used_stats]
            used_stats += 1
            tpl = "stat"
            params = {"value": st["value"], "suffix": st.get("suffix", ""), "label": _first_phrase(st["label"], 5, 28)}
        elif arch == "rapid_montage":
            if len(feats) >= 3:
                tpl = "flash"
                params = {"label": "NEW" if lang != "ko" else "핵심", "items": [_first_phrase(x["title"], 3, 20) for x in feats[:5]]}
            else:
                tpl = "words"
                ws = [w for w in re.findall(r"[A-Za-z가-힣]+", head) if len(w) >= 2][:3] or [name]
                params = {"words": ws}
        else:
            # hero_title (or fallback)
            if i == n_shots - 2 and n_shots >= 3 and calm:
                tpl = "blur_title"
                params = {"text": name, "sub": _first_phrase(sub, 6, 36)}
            elif calm and d >= 2.2:
                f = next_feat()
                t_txt = _first_phrase(f["title"] if i > 0 else head, 5, 34)
                tpl = "typewriter_hero"
                params = {"text": t_txt, "highlight": _highlight_word(t_txt, lang)}
            else:
                f = next_feat()
                t_txt = _first_phrase(head if i == 0 else f["title"], 6, 36)
                tpl = "title"
                params = {
                    "kicker": name if i == 0 and not workflow else "",
                    "text": _first_phrase(t_txt, 4, 28) if workflow else t_txt,
                    "highlight": _highlight_word(t_txt, lang),
                    "sub": _first_phrase(f.get("body") or sub, 7, 42) if d >= 2.0 and i > 0 else "",
                }

        # Clean empty params & private _file fields
        clean_params = {k: v for k, v in params.items() if v not in (None, "", [])}
        if "shot" in clean_params and isinstance(clean_params["shot"], dict):
            clean_params["shot"] = {k: v for k, v in clean_params["shot"].items() if not k.startswith("_")}

        tr_type = "cut" if i == 0 else trans.get("type", "cut")
        tr_dir = trans.get("dir")
        tr_td = 0.0 if tr_type == "cut" else round(float(trans.get("td") or 0.25), 3)

        evidence = {}
        ref = _reference_evidence(reference_by_index.get(bs.get("index"), {}))
        if ref:
            evidence["reference"] = ref
        if tpl == "ui_clip":
            evidence["product"] = {"source": "user_asset", "clip_id": cl["id"],
                                   "duration_s": cl["duration"], "frame_count": len(cl["frame_uris"])}
            # These are edit choices, not observations of the reference or claims
            # about which action the recording shows. The web editor can change them.
            clean_params["demo"] = {"in_s": 0.0, "out_s": cl["duration"], "end_hold_s": 0.25}
            clean_params["label"] = "제품 사용 화면" if lang == "ko" else "Product walkthrough"
            clean_params.pop("highlight", None)

        out_shots.append({
            "id": f"s{i + 1}",
            **({"role": bs["role"]} if workflow else {}),
            **({"evidence": evidence} if evidence else {}),
            "template": tpl,
            "archetype": arch,
            "polarity": pol,
            "ref_paced": True,
            **({"asset_path": shot_asset_path} if shot_asset_path else {}),
            "start": round(t_cursor, 4),
            "dur": round(d, 4),
            "in": tr_type,
            **({"dir": tr_dir} if tr_dir else {}),
            "td": tr_td,
            "theme": stheme,
            "motion": {
                "camera_share": mot.get("camera_share", 0.2),
                "energy": mot.get("energy_mean", 0.01),
                "ease_profile": mot.get("ease_profile", "smooth"),
            },
            "params": clean_params,
        })
        last_tpl = tpl
        t_cursor += d

    # Mobile fallback check if user provided mobile shot and none used
    if mobile_shot and len(out_shots) >= 4 and not any(s["template"] in ("ui_clip", "mobile") for s in out_shots):
        # Leave out unless space allows; avoid overwriting logo
        pass

    board_theme = {
        "bg": base_theme["bg"],
        "fg": base_theme["fg"],
        "primary": primary,
        "accent": accent,
        "muted": base_theme["muted"],
        "surface": base_theme["surface"],
        "line": base_theme["line"],
        "font_heading": font_heading,
        "font_body": font_body,
        "heading_weight": int(mg.get("typography_weight") or 700),
        "case": "upper" if (read or {}).get("type_case") == "upper" else "none",
        "background": mg.get("bg_style") or ("grid" if calm else "mesh"),
        "grain": float(mg.get("grain_amount") or 0.0),
        "drift": float(mg.get("drift_strength") or (0.7 if calm else 1.0)),
        "blob_opacity": round(min(0.24, max(0.05, global_sat * 1.05)), 3),
        "blobs": (["#ffffff", "#8a8f98", "#ffffff"] if base_pol == "dark" else ["#000000", "#6b7280", "#000000"])
                 if global_sat < 0.12 else None,
        "radius": 16,
        "energy": round(float(blueprint.get("motion_mean") or 0.015), 4),
        "lang": lang,
        "motion": {
            "ease_out": mg.get("ease_out"),
            "ease_inout": mg.get("ease_inout"),
            "ease_in": mg.get("ease_in"),
            "dominant_ease": mg.get("dominant_ease", "smooth"),
        },
    }

    return {
        "size": list(size),
        "fps": fps,
        "duration": round(t_cursor, 4),
        "bpm": eff_bpm,
        "beat": round(60.0 / eff_bpm, 4),
        "theme": board_theme,
        "read": read,
        "blueprint_schema": blueprint.get("schema"),
        "product": {
            "name": name,
            "url": product.get("url"),
            "logo": product.get("logo"),
            "language": lang,
        },
        "shots": out_shots,
        "style_source": blueprint.get("video"),
        **({"workflow": workflow} if workflow else {}),
    }
