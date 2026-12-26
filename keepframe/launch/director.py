"""Blueprint-driven Creative Director: maps measured reference choreography (`keepframe.blueprint/1`)
and user product/brief/assets into a `storyboard.json` that preserves the reference's style while
telling an original, visually interactive SaaS story with gaze-guided cursor continuity.
"""
from __future__ import annotations

import colorsys
import re
from pathlib import Path
from typing import Any

import cv2

from .brief import detect_language, extract_stats
from .copy import phrase
from .story import _icon, _stat, crops, focus_region, native_spec, prompt_text
from .storyline import allot, merge_slots
from .uxsim import (
    UX_3D_KINDS,
    UX_KINDS,
    build_ux_params,
    classify_feature,
    semantic_hotspots,
    synthesize_features,
)

_FONT_ALIASES = {
    "geometric_sans": "Outfit",
    "grotesk": "Inter",
    "mono": "Space Grotesk",
    "serif": "Fraunces",
    "display": "Bricolage Grotesque",
}

_KO_STOP = {"및", "또는", "그리고", "위한", "대한", "통해", "하는", "있는", "없는", "이", "그", "저", "것", "수", "더", "가장"}
_EN_STOP = {"and", "for", "the", "your", "to", "of", "with", "a", "an", "in", "on", "or", "is", "are", "our", "its"}

PURE_TEXT_TEMPLATES = {
    "title",
    "typewriter_hero",
    "blur_title",
    "words",
    "flash",
    "kinetic_sentence",
}

INTERACTIVE_TEMPLATES = {
    *UX_KINDS,
    *UX_3D_KINDS,
    "ui_interactive",
    "ui_clip",
    "ui_native",
    "ui_hero",
    "ui_plane",
    "device3d",
    "ui_zoom",
    "spotlight",
    "split",
    "macro_ui",
    "prompt",
    "grid_reveal",
    "cards_dof",
    "features",
    "ux_focus",
}

STUDIO_3D_TEMPLATES = {
    *UX_3D_KINDS,
    "device3d",
    "orbs",
}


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

    while len(scaled) > 16:
        idx = min(range(1, len(scaled) - 1), key=lambda i: scaled[i]["dur_s"])
        neighbor = idx - 1 if idx > 1 else idx + 1
        scaled[neighbor]["dur_s"] += scaled[idx]["dur_s"]
        scaled.pop(idx)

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


def _first_phrase(text: str, max_words: int, max_chars: int) -> str:
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return ""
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


def _shot_geometry(shot: dict[str, Any], portrait: bool) -> dict[str, Any]:
    """Normalized stage geometry (`focal_in`, `focal_out`, `entry_box`, `exit_box`, `interactive`) for continuity."""
    tpl = shot.get("template") or "title"
    p = shot.get("params") or {}
    interactive = tpl in INTERACTIVE_TEMPLATES

    if tpl in ("ux_toggle_sentence", "ux_tactile_3d"):
        return {
            "interactive": True,
            "focal_in": [0.46, 0.48],
            "focal_out": [0.54, 0.50],
            "entry_box": [0.20, 0.34, 0.60, 0.32],
            "exit_box": [0.42, 0.42, 0.22, 0.16],
        }
    if tpl == "ux_exploded_3d":
        ebox = [0.08, 0.28, 0.84, 0.56] if portrait else [0.40, 0.18, 0.52, 0.64]
        return {
            "interactive": True,
            "focal_in": [0.50, 0.46] if portrait else [0.64, 0.46],
            "focal_out": [0.58, 0.56] if portrait else [0.72, 0.44],
            "entry_box": ebox,
            "exit_box": [0.54, 0.32, 0.28, 0.24] if not portrait else [0.36, 0.46, 0.34, 0.22],
        }
    if tpl == "ux_carousel_3d":
        return {
            "interactive": True,
            "focal_in": [0.46, 0.54],
            "focal_out": [0.50, 0.54],
            "entry_box": [0.16, 0.28, 0.68, 0.52],
            "exit_box": [0.34, 0.36, 0.32, 0.36],
        }
    if tpl == "ux_workflow":
        ebox = [0.08, 0.20, 0.84, 0.60] if portrait else [0.16, 0.16, 0.68, 0.68]
        return {
            "interactive": True,
            "focal_in": [0.70, 0.28] if portrait else [0.72, 0.27],
            "focal_out": [0.64, 0.66] if portrait else [0.68, 0.66],
            "entry_box": ebox,
            "exit_box": [0.46, 0.58, 0.34, 0.13],
        }
    if tpl == "ux_search_filter":
        ebox = [0.08, 0.18, 0.84, 0.64] if portrait else [0.16, 0.15, 0.68, 0.70]
        return {
            "interactive": True,
            "focal_in": [0.38, 0.26],
            "focal_out": [0.52, 0.54],
            "entry_box": ebox,
            "exit_box": [0.20, 0.46, 0.60, 0.13],
        }
    if tpl == "ux_telemetry":
        ebox = [0.08, 0.18, 0.84, 0.62] if portrait else [0.15, 0.16, 0.70, 0.68]
        return {
            "interactive": True,
            "focal_in": [0.32, 0.56],
            "focal_out": [0.68, 0.44],
            "entry_box": ebox,
            "exit_box": [0.52, 0.34, 0.26, 0.18],
        }
    if tpl == "ux_notify_sync":
        ebox = [0.08, 0.18, 0.84, 0.64] if portrait else [0.14, 0.18, 0.72, 0.64]
        return {
            "interactive": True,
            "focal_in": [0.50, 0.32] if portrait else [0.28, 0.48],
            "focal_out": [0.54, 0.66] if portrait else [0.70, 0.45],
            "entry_box": ebox,
            "exit_box": [0.52, 0.36, 0.30, 0.16],
        }
    if tpl in ("ui_interactive", "ui_zoom", "spotlight"):
        f = p.get("focus") if isinstance(p.get("focus"), list) and len(p["focus"]) == 4 else [0.3, 0.25, 0.4, 0.3]
        clk = p.get("click") if isinstance(p.get("click"), list) and len(p["click"]) == 2 else [f[0] + f[2] / 2.0, f[1] + f[3] / 2.0]
        win = [0.06, 0.20, 0.88, 0.56] if portrait else [0.14, 0.16, 0.72, 0.68]
        sx = round(max(0.12, min(0.88, win[0] + float(clk[0]) * win[2])), 4)
        sy = round(max(0.14, min(0.86, win[1] + float(clk[1]) * win[3])), 4)
        return {
            "interactive": True,
            "focal_in": [0.50, 0.48],
            "focal_out": [sx, sy],
            "entry_box": win,
            "exit_box": [round(max(0.06, sx - 0.13), 4), round(max(0.08, sy - 0.08), 4), 0.26, 0.16],
        }
    if tpl == "split":
        win = [0.08, 0.44, 0.84, 0.44] if portrait else [0.44, 0.20, 0.48, 0.60]
        return {
            "interactive": True,
            "focal_in": [0.32, 0.46] if not portrait else [0.50, 0.30],
            "focal_out": [0.68, 0.50] if not portrait else [0.52, 0.64],
            "entry_box": win,
            "exit_box": [round(win[0] + win[2] * 0.25, 4), round(win[1] + win[3] * 0.28, 4), round(win[2] * 0.5, 4), round(win[3] * 0.36, 4)],
        }
    if tpl in ("device3d", "ui_hero", "ui_clip", "ui_plane", "ui_native"):
        win = [0.08, 0.20, 0.84, 0.58] if portrait else [0.16, 0.18, 0.68, 0.64]
        return {
            "interactive": True,
            "focal_in": [0.50, 0.48],
            "focal_out": [0.62, 0.44],
            "entry_box": win,
            "exit_box": [0.48, 0.34, 0.26, 0.18],
        }
    if tpl in ("grid_reveal", "cards_dof", "features"):
        return {
            "interactive": True,
            "focal_in": [0.46, 0.50],
            "focal_out": [0.54, 0.50],
            "entry_box": [0.12, 0.22, 0.76, 0.56],
            "exit_box": [0.36, 0.28, 0.28, 0.44],
        }
    if tpl == "ux_focus":   # one centred control (shots_focus.js)
        return {
            "interactive": True,
            "focal_in": [0.50, 0.46],
            "focal_out": [0.50, 0.50],
            "entry_box": [0.22, 0.38, 0.56, 0.16],
            "exit_box": [0.30, 0.50, 0.40, 0.10],
        }
    if tpl in ("macro_ui", "prompt"):
        return {
            "interactive": True,
            "focal_in": [0.42, 0.48],
            "focal_out": [0.58, 0.50],
            "entry_box": [0.14, 0.34, 0.72, 0.32],
            "exit_box": [0.24, 0.38, 0.52, 0.22],
        }
    return {
        "interactive": interactive,
        "focal_in": [0.50, 0.50],
        "focal_out": [0.50, 0.50],
        "entry_box": [0.22, 0.28, 0.56, 0.44],
        "exit_box": [0.32, 0.36, 0.36, 0.28],
    }


def plan_continuity(shots: list[dict[str, Any]], *, size: tuple[int, int] = (1920, 1080),
                    beat_s: float | None = None) -> list[dict[str, Any]]:
    """Pass 2: Link shots with gaze-guided eye-trace anchors, protagonist cursor arcs, and portal/morph transitions."""
    if not shots:
        return shots
    portrait = size[1] > size[0]
    geoms = [_shot_geometry(s, portrait) for s in shots]
    morph_toggle = 0

    for i, s in enumerate(shots):
        g = geoms[i]
        prev_g = geoms[i - 1] if i > 0 else None
        next_g = geoms[i + 1] if i + 1 < len(shots) else None

        enter_actor = bool(g["interactive"] and (prev_g is None or not prev_g["interactive"]))
        persist_in = bool(g["interactive"] and prev_g is not None and prev_g["interactive"])
        persist_out = bool(g["interactive"] and next_g is not None and next_g["interactive"])
        retire_actor = bool(g["interactive"] and not persist_out)

        s["focal_in"] = g["focal_in"]
        s["focal_out"] = g["focal_out"]
        s["actor"] = {
            "active": bool(g["interactive"]),
            "enter": enter_actor,
            "persist_in": persist_in,
            "persist_out": persist_out,
            "retire": retire_actor,
        }

        if i == 0:
            s["continuity"] = {
                "mode": "open",
                "anchor": g["focal_in"],
                "cursor_handoff": False,
            }
            continue

        assert prev_g is not None
        anchor = prev_g["focal_out"]
        prev = shots[i - 1]
        if "chain" in prev and "chain" in s:
            # Story object chain (spec 2026-12-21 §2): one object morphs across the cut over one musical beat.
            s["in"], s["td"] = "cut", 0.0
            s.pop("dir", None)
            s["continuity"] = {
                "mode": "object_morph",
                "anchor": anchor,
                "cursor_handoff": bool(prev_g["interactive"] and g["interactive"]),
                # one beat, but never more than a third of either shot (rapid references: the morph must not eat them)
                "bridge_s": round(min(beat_s or 0.5, 0.35 * min(float(prev["dur"]), float(s["dur"]))), 3),
                "object": {"from_label": prev["chain"].get("out", ""), "to_label": s["chain"].get("in", "")},
                "from_box": prev_g["exit_box"],
                "to_box": g["entry_box"],
            }
            continue
        tr_in = s.get("in") or "cut"
        handoff = bool(prev_g["interactive"] and g["interactive"])

        if handoff:
            if tr_in in ("whip", "slide"):
                mode = "cursor_lead_pan"
            elif tr_in == "zoom":
                mode = "portal_zoom"
            else:
                # Alternate container-transform morph and click-anchored portal punch across UI cuts/fades
                mode = "shared_morph" if (morph_toggle % 2 == 0) else "portal_zoom"
                morph_toggle += 1
        else:
            mode = "portal_zoom" if (prev_g["interactive"] and tr_in == "zoom") else "gaze_match"

        cont: dict[str, Any] = {
            "mode": mode,
            "anchor": anchor,
            "cursor_handoff": handoff,
        }
        if mode == "shared_morph":
            cont["from_box"] = prev_g["exit_box"]
            cont["to_box"] = g["entry_box"]
        if mode in ("shared_morph", "portal_zoom"):
            cont["bridge_s"] = round(min(0.28, max(0.18, float(s.get("dur") or 1.5) * 0.16)), 3)
        s["continuity"] = cont

    return shots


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
    story: str = "beats",
) -> dict[str, Any]:
    """Build a storyboard: story beats choose content and `blueprint` shots give rhythm (story="beats");
    story="reference" keeps the older one-template-per-reference-shot planner."""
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
    ref_dur = float(blueprint.get("duration") or 20.0)
    target_dur = float(duration) if duration else max(8.0, min(45.0, ref_dur))

    if not bp_shots:
        bp_shots = [
            {"index": 0, "dur_s": target_dur * 0.28, "polarity": "dark" if blueprint.get("dark", True) else "light",
             "transition_in": {"type": "cut", "dir": None, "td": 0.0},
             "motion": {"energy_mean": 0.01, "camera_share": 0.2, "ease_profile": "smooth"},
             "composition": {"max_text_h_frac": 0.14}, "archetype": "kinetic_hook"},
            {"index": 1, "dur_s": target_dur * 0.48, "polarity": "dark" if blueprint.get("dark", True) else "light",
             "transition_in": {"type": "zoom", "dir": "in", "td": 0.26},
             "motion": {"energy_mean": 0.012, "camera_share": 0.2, "ease_profile": "smooth"},
             "composition": {"max_text_h_frac": 0.08}, "archetype": "ui_showcase"},
            {"index": 2, "dur_s": target_dur * 0.24, "polarity": "dark" if blueprint.get("dark", True) else "light",
             "transition_in": {"type": "slide", "dir": "up", "td": 0.25},
             "motion": {"energy_mean": 0.008, "camera_share": 0.15, "ease_profile": "smooth"},
             "composition": {"max_text_h_frac": 0.10}, "archetype": "logo_lockup"},
        ]

    bp_tempo = (blueprint.get("tempo") or {})
    eff_bpm = float(bpm) if bpm else (float(bp_tempo.get("bpm")) if bp_tempo.get("conf", 0) > 0.25 else 120.0)
    eff_bpm = eff_bpm if 60 <= eff_bpm <= 180 else 120.0
    scaled_shots = _scale_shots(bp_shots, target_dur, fps, bpm=bpm)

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

    raw_shots = list(product.get("screenshots") or [])
    non_clip_shots = [
        s for s in raw_shots
        if (s.get("kind") in ("ui", "section") or s.get("user_uploaded")) and not s.get("from_clip")
    ]
    base_pool = non_clip_shots if non_clip_shots else [
        s for s in raw_shots if s.get("kind") in ("ui", "section") or s.get("user_uploaded")
    ]
    shots_img = sorted(
        base_pool,
        key=lambda s: (0 if s.get("user_uploaded") else 1, -float(s.get("ui_score") or 0)),
    ) or [s for s in raw_shots if s.get("kind") == "hero"]

    has_user_clip = bool(clip_pool)
    has_user_img = any(s.get("user_uploaded") and not s.get("from_clip") for s in shots_img)
    ui_arches = {"ui_showcase", "ui_detail", "split_showcase"}
    if (has_user_clip or has_user_img) and len(scaled_shots) >= 3:
        mid_indices = [idx for idx in range(1, len(scaled_shots) - 1)]
        ui_count = sum(1 for idx in mid_indices if scaled_shots[idx].get("archetype") in ui_arches)
        need = (1 if has_user_clip else 0) + (1 if has_user_img else 0)
        if ui_count < need:
            avail = [idx for idx in mid_indices if scaled_shots[idx].get("archetype") not in ui_arches]
            for idx in sorted(avail, key=lambda j: -float(scaled_shots[j].get("dur_s") or 0.0))[:need - ui_count]:
                scaled_shots[idx]["archetype"] = "ui_showcase"

    def shot_ref(s: dict) -> dict:
        p = (root / s["path"]).resolve()
        return {"path": p.as_uri(), "w": s["w"], "h": s["h"], "_file": str(p)}

    native_pool: list[tuple[dict, dict]] = []
    native_by_path: dict[str, dict] = {}
    for s in shots_img:
        u = native_spec(s, root)
        if u:
            native_pool.append((s, u))
            native_by_path[str(s.get("path") or "")] = u

    feats = synthesize_features(product, lang=lang)
    stats_list = list(product.get("stats") or []) or extract_stats(prompt_text(product))
    if not stats_list:
        st0 = _stat(product)
        if st0:
            stats_list = [st0]

    # Precompute distinct semantic hotspots per screenshot so we never zoom into the same rectangle twice
    hotspots_by_path: dict[str, list[dict[str, Any]]] = {}
    hotspot_cursor: dict[str, int] = {}
    img_views_used: dict[str, int] = {}
    for s in shots_img:
        spath = str(s.get("path") or "")
        p_abs = (root / spath).resolve()
        hotspots_by_path[spath] = semantic_hotspots(p_abs, feats, ui_spec=native_by_path.get(spath), max_regions=4)
        hotspot_cursor[spath] = 0
        img_views_used[spath] = 0

    # Cap how many times each static screenshot is shown (max 2 distinct views: 1 overview + 1 hotspot interaction)
    max_views_per_img = 2

    raw_lines = [
        re.sub(r"^[A-Za-z가-힣_]{2,16}\s*[:：]\s*", "", ln).strip()
        for ln in re.split(r"(?<!\d)[.!?](?!\d)\s+|\n+|,\s+", desc)
        if len(ln.strip()) >= 4
    ]
    hook_lines: list[str] = []
    seen_hooks: set[str] = set()
    head_short = _first_phrase(head, 6, 44)
    for ln in raw_lines:
        if not ln:
            continue
        cand = _first_phrase(ln, 6, 44)
        key = cand.casefold()
        if cand and key != head_short.casefold() and key not in seen_hooks:
            hook_lines.append(cand)
            seen_hooks.add(key)
        if len(hook_lines) >= 2:
            break
    if head_short and head_short.casefold() not in seen_hooks:
        hook_lines.append(head_short)
        seen_hooks.add(head_short.casefold())
    if len(hook_lines) < 2:
        alt = _first_phrase(sub, 6, 44) if sub and sub.casefold() != head.casefold() else name
        if alt and alt.casefold() not in seen_hooks:
            hook_lines.insert(0, alt)
            seen_hooks.add(alt.casefold())
        elif not hook_lines:
            hook_lines.append(name)

    used_clips = 0
    used_natives = 0
    used_imgs_rr = 0
    used_feat_idx = 0
    used_stats = 0
    used_logo = False
    accent_counter = 0
    used_ux_kinds: list[str] = []
    middle_text_count = 0

    def take_available_img() -> tuple[dict, dict[str, Any]] | None:
        nonlocal used_imgs_rr
        if not shots_img:
            return None
        for _ in range(len(shots_img)):
            cand = shots_img[used_imgs_rr % len(shots_img)]
            used_imgs_rr += 1
            spath = str(cand.get("path") or "")
            if img_views_used.get(spath, 0) < max_views_per_img:
                img_views_used[spath] = img_views_used.get(spath, 0) + 1
                hlist = hotspots_by_path.get(spath) or [{"focus": [0.28, 0.22, 0.44, 0.34], "click": [0.50, 0.39], "role": "panel"}]
                hidx = hotspot_cursor.get(spath, 0)
                hotspot_cursor[spath] = hidx + 1
                return cand, hlist[hidx % len(hlist)]
        return None

    def next_feat() -> tuple[dict[str, str], int]:
        nonlocal used_feat_idx
        idx = used_feat_idx
        f = feats[idx % len(feats)]
        used_feat_idx += 1
        return f, idx

    def make_ux_shot(d_dur: float, *, allow_toggle: bool = True, prev_tpl: str | None = None) -> tuple[str, dict[str, Any]]:
        f, f_idx = next_feat()
        # Inject Cinema-4D style 3D exploded UI stack or macro 3D tactile switch when adjacent shot wasn't already 3D
        if n_shots >= 5 and d_dur >= 1.75 and "ux_exploded_3d" not in used_ux_kinds and prev_tpl not in STUDIO_3D_TEMPLATES:
            used_ux_kinds.append("ux_exploded_3d")
            return "ux_exploded_3d", build_ux_params("ux_exploded_3d", f, feats, product, stats_list, lang=lang, feat_idx=f_idx)
        if allow_toggle and n_shots >= 6 and d_dur >= 1.45 and "ux_tactile_3d" not in used_ux_kinds and prev_tpl not in STUDIO_3D_TEMPLATES:
            used_ux_kinds.append("ux_tactile_3d")
            return "ux_tactile_3d", build_ux_params("ux_tactile_3d", f, feats, product, stats_list, lang=lang, feat_idx=f_idx)

        kind = classify_feature(f, product, lang=lang, used_kinds=used_ux_kinds)
        if not allow_toggle and kind == "ux_toggle_sentence":
            kind = classify_feature(f, product, lang=lang, used_kinds=[*used_ux_kinds, "ux_toggle_sentence"])
        if d_dur < 1.35 and kind in ("ux_search_filter", "ux_workflow"):
            kind = "ux_toggle_sentence" if allow_toggle else "ux_telemetry"
        used_ux_kinds.append(kind)
        params_ux = build_ux_params(kind, f, feats, product, stats_list, lang=lang, feat_idx=f_idx)
        return kind, params_ux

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

    # Story beats (spec 2026-12-21 §1): reference shots are rhythm slots; beats decide what each slot shows.
    # ponytail: story="reference" keeps the old per-reference-shot loop for the A/B in docs/qa; delete after it.
    beat_rows: list[dict[str, Any]] = []
    if story == "beats":
        beat_rows = allot(len(scaled_shots), len(feats), bool(stats_list))
        if len(beat_rows) < len(scaled_shots):
            scaled_shots = merge_slots(scaled_shots, len(beat_rows))
        n_user = len(clip_pool) + sum(1 for s in shots_img if s.get("user_uploaded") and not s.get("from_clip"))
        for bs, row in zip(scaled_shots, beat_rows):
            if row["beat"] == "payoff":
                bs["archetype"] = "logo_lockup"
            elif row["beat"] == "turn" and (clip_pool or shots_img):
                bs["archetype"] = "ui_showcase"
                n_user -= 1
            elif row["stage"] == "action" and n_user > 0:
                bs["archetype"] = "ui_detail"
                n_user -= 1
            else:
                bs["archetype"] = "beat"

    out_shots: list[dict[str, Any]] = []
    t_cursor = 0.0
    n_shots = len(scaled_shots)
    mid_total = max(1, n_shots - 2)
    max_mid_text = max(1, int(mid_total * 0.20))  # >= 80% of middle shots must visualize UI/UX interactions
    last_tpl: str | None = None
    seen_shot_copy: set[str] = set()

    for i, bs in enumerate(scaled_shots):
        d = float(bs["dur_s"])
        pol = bs.get("polarity") or base_pol
        shot_sat = float((bs.get("palette") or {}).get("sat_mean", global_sat))
        stheme = _shot_theme(pol, primary, accent, shot_sat, accent_counter)
        if pol == "accent":
            accent_counter += 1

        if pol != "accent" and stheme["bg"] == base_theme["bg"] and theme_mode != "colorful":
            stheme = {**stheme, "transparent_bg": True}

        arch = bs.get("archetype") or "hero_title"
        is_middle = 0 < i < n_shots - 1
        if i == n_shots - 1:
            arch = "logo_lockup"

        comp = bs.get("composition") or {}
        mot = bs.get("motion") or {}
        trans = bs.get("transition_in") or {"type": "cut", "dir": None, "td": 0.0}

        tpl = "title"
        params: dict[str, Any] = {}
        shot_asset_path: str | None = None
        row = beat_rows[i] if beat_rows else {}
        chain: dict[str, str] | None = None
        if row.get("use") is not None:   # every shot of a use beat (asset branches included) is about that beat's feature
            used_feat_idx = row["use"]

        # Prevent pure-text slideshows in middle shots: convert excess/consecutive text shots into UX visualizations
        prev_was_pure_text = last_tpl in PURE_TEXT_TEMPLATES
        if is_middle and arch in ("hero_title", "kinetic_hook", "rapid_montage"):
            if prev_was_pure_text or middle_text_count >= max_mid_text:
                arch = "ux_simulation"

        if arch == "logo_lockup" and not used_logo:
            used_logo = True
            tpl = "logo"
            cta_val = product.get("cta") or ((product.get("url") or "").replace("https://", "").replace("www.", "").rstrip("/") or None)
            params = {
                "name": name,
                "logo": logo_uri,
                "wordmark": wordmark,
                "tagline": _first_phrase(sub, 7, 46),
                "cta": cta_val,
            }
        elif arch == "beat":
            style_k = "color" if pol == "accent" or theme_mode == "colorful" else "serif"
            lines_use: list[str] = []
            # huge lines stay short (<= 4 words / 32 chars after _first_phrase's slack); the runtime fits them to the width
            if row["beat"] == "hook":
                lines_use = [_first_phrase(x, 3, 22) for x in hook_lines[:3]][: 3 if d >= 1.8 else 2]
            elif row["beat"] == "turn":
                lines_use = [_first_phrase(name, 3, 22)]
            elif row["beat"] == "proof":   # one giant number from the product's own text, not a dashboard
                st = stats_list[0]
                tpl = "stat"
                params = {"value": st["value"], "suffix": st.get("suffix", ""), "label": _first_phrase(st["label"], 5, 28)}
            elif row["stage"] == "action":
                f = feats[row["use"] % len(feats)]
                tpl = "ux_focus"
                params = build_ux_params("ux_focus", f, feats, product, stats_list, lang=lang, feat_idx=row["use"])
                if i > 0 and beat_rows[i - 1].get("use") == row["use"]:
                    # closing action: the result lands as a notification instead of replaying the opening control
                    params = {k: v for k, v in params.items() if k not in ("query", "metric")}
                    params["control"] = "toast" if params.get("control") != "toast" else "button"
                    params["icon"] = "bell" if params["control"] == "toast" else params.get("icon")
                    params["after"] = _first_phrase(f.get("body") or f["title"], 3, 18)
                chain = {"in": params.get("label", ""), "out": params.get("after", "")}
            else:   # statement: the use case's outcome as giant type; its accent icon carries the object
                f = feats[row["use"] % len(feats)]
                lines_use = [_first_phrase(f.get("body") or f["title"], 3, 22)]
            if lines_use:
                tpl = "kinetic_sentence"
                params = {"lines": lines_use, "emphasis": _emphasis_for_lines(lines_use, lang), "style": style_k,
                          "size": "huge"}
                if row["beat"] != "hook":
                    params["chain"] = True
                    chain = {"in": "", "out": ""}
        elif arch == "kinetic_hook" and i == 0:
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
        elif arch == "kinetic_hook" and is_middle:
            if d >= 1.45 and "ux_tactile_3d" not in used_ux_kinds and last_tpl not in STUDIO_3D_TEMPLATES:
                f, f_idx = next_feat()
                used_ux_kinds.append("ux_tactile_3d")
                tpl = "ux_tactile_3d"
                params = build_ux_params("ux_tactile_3d", f, feats, product, stats_list, lang=lang, feat_idx=f_idx)
            else:
                tpl, params = make_ux_shot(d, allow_toggle=True, prev_tpl=last_tpl)
                if tpl not in ("ux_toggle_sentence", "ux_tactile_3d") and "ux_toggle_sentence" not in used_ux_kinds:
                    f, f_idx = next_feat()
                    used_ux_kinds.append("ux_toggle_sentence")
                    tpl = "ux_toggle_sentence"
                    params = build_ux_params("ux_toggle_sentence", f, feats, product, stats_list, lang=lang, feat_idx=f_idx)
        elif arch == "ui_showcase":
            if used_clips < len(clip_pool):
                cl = clip_pool[used_clips]
                used_clips += 1
                shot_asset_path = cl.get("poster")
                tpl = "ui_clip"
                f, _ = next_feat()
                lbl = _first_phrase(f["title"], 4, 26)
                params = {
                    "headline": _first_phrase(head, 6, 44) if d >= 2.2 else "",
                    "label": lbl,
                    "highlight": _highlight_word(lbl or head, lang),
                    "clip": {"poster": cl["poster_uri"], "frames": cl["frame_uris"], "w": cl["w"], "h": cl["h"], "fps": cl["fps"], "duration": cl["duration"]},
                }
            elif used_natives < len(native_pool):
                _s, u = native_pool[used_natives]
                used_natives += 1
                shot_asset_path = _s.get("path")
                img_views_used[str(shot_asset_path or "")] = img_views_used.get(str(shot_asset_path or ""), 0) + 1
                f, _ = next_feat()
                tpl = "ui_native"
                params = {
                    "ui": u,
                    "label": _first_phrase(f["title"], 4, 24),
                    "type": _first_phrase(product.get("demo_prompt") or f["title"], 6, 36),
                }
            else:
                picked = take_available_img()
                if picked is not None:
                    img, hs = picked
                    shot_asset_path = img.get("path")
                    sref = shot_ref(img)
                    views_so_far = img_views_used.get(str(shot_asset_path or ""), 1)
                    f, _ = next_feat()
                    if views_so_far == 1:
                        tpl = "ui_plane" if (float(mot.get("camera_share") or 0) >= 0.32 or calm) else "device3d"
                        if tpl == "ui_plane":
                            params = {
                                "shot": sref,
                                "focus": hs["focus"],
                                "caption": _first_phrase(head, 6, 44),
                                "highlight": _highlight_word(head, lang),
                            }
                        else:
                            h_txt = _first_phrase(f["title"], 5, 40)
                            params = {"title": h_txt, "headline": h_txt, "highlight": _highlight_word(h_txt, lang), "shot": sref}
                    else:
                        tpl = "ui_interactive"
                        params = {
                            "shot": sref,
                            "focus": hs["focus"],
                            "click": hs["click"],
                            "title": _first_phrase(f["title"], 5, 30),
                            "label": _first_phrase(f["title"], 3, 22),
                            "body": _first_phrase(f.get("body") or sub, 9, 58),
                            "highlight": _highlight_word(f["title"], lang),
                        }
                else:
                    tpl, params = make_ux_shot(d, allow_toggle=False, prev_tpl=last_tpl)
        elif arch in ("ui_detail", "split_showcase", "ux_simulation"):
            if used_clips < len(clip_pool):
                cl = clip_pool[used_clips]
                used_clips += 1
                shot_asset_path = cl.get("poster")
                f, _ = next_feat()
                tpl = "ui_clip"
                params = {
                    "label": _first_phrase(f["title"], 4, 24),
                    "clip": {"poster": cl["poster_uri"], "frames": cl["frame_uris"], "w": cl["w"], "h": cl["h"], "fps": cl["fps"], "duration": cl["duration"]},
                }
            elif used_natives < len(native_pool):
                _s, u = native_pool[used_natives]
                used_natives += 1
                shot_asset_path = _s.get("path")
                img_views_used[str(shot_asset_path or "")] = img_views_used.get(str(shot_asset_path or ""), 0) + 1
                f, _ = next_feat()
                tpl = "ui_native"
                params = {"ui": u, "label": _first_phrase(f["title"], 4, 24), "type": _first_phrase(product.get("demo_prompt") or "", 6, 36)}
            else:
                picked = take_available_img() if arch != "ux_simulation" else None
                if picked is not None:
                    img, hs = picked
                    shot_asset_path = img.get("path")
                    sref = shot_ref(img)
                    f, _ = next_feat()
                    if arch == "split_showcase" and last_tpl != "split":
                        tpl = "split"
                        params = {
                            "title": _first_phrase(f["title"], 5, 32),
                            "body": _first_phrase(f.get("body") or sub, 10, 72),
                            "highlight": _highlight_word(f["title"], lang),
                            "shot": sref,
                            "crops": crops(Path(sref["_file"])),
                        }
                    elif last_tpl != "ui_interactive":
                        tpl = "ui_interactive"
                        params = {
                            "shot": sref,
                            "focus": hs["focus"],
                            "click": hs["click"],
                            "title": _first_phrase(f["title"], 5, 30),
                            "label": _first_phrase(f["title"], 3, 22),
                            "body": _first_phrase(f.get("body") or sub, 9, 58),
                            "highlight": _highlight_word(f["title"], lang),
                        }
                    else:
                        tpl = "spotlight"
                        params = {
                            "shot": sref,
                            "focus": hs["focus"],
                            "click": hs["click"],
                            "label": _first_phrase(f["title"], 4, 24),
                            "body": _first_phrase(f.get("body") or sub, 8, 60),
                        }
                else:
                    tpl, params = make_ux_shot(d, allow_toggle=True, prev_tpl=last_tpl)
        elif arch == "macro_control":
            # Instead of typing into a dead pill with zero feedback, prefer interactive search/filter workbench
            if "ux_search_filter" not in used_ux_kinds and d >= 1.6:
                f, f_idx = next_feat()
                used_ux_kinds.append("ux_search_filter")
                tpl = "ux_search_filter"
                params = build_ux_params("ux_search_filter", f, feats, product, stats_list, lang=lang, feat_idx=f_idx)
            else:
                f, _ = next_feat()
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
            items = [
                {
                    "title": _first_phrase(x["title"], 3, 22),
                    "body": _first_phrase(x.get("body", ""), 6, 40),
                    "icon": _icon(x["title"] + " " + x.get("body", "")),
                }
                for x in (feats[:4] or [{"title": name, "body": sub}])
            ]
            if last_tpl in ("cards_dof", "grid_reveal", "features", "ux_carousel_3d"):
                tpl, params = make_ux_shot(d, allow_toggle=False, prev_tpl=last_tpl)
            elif d >= 1.75 and len(items) >= 2 and "ux_carousel_3d" not in used_ux_kinds and last_tpl not in STUDIO_3D_TEMPLATES:
                used_ux_kinds.append("ux_carousel_3d")
                tpl = "ux_carousel_3d"
                params = {"kicker": name, "title": _first_phrase(head, 4, 26), "items": items}
            elif calm and len(items) >= 3:
                tpl = "cards_dof"
                params = {"items": items}
            elif d < 2.4:
                tpl = "grid_reveal"
                params = {"title": _first_phrase(head, 4, 26), "items": items}
            else:
                tpl = "features"
                params = {"title": "핵심 기능" if lang == "ko" else "Core capabilities", "items": items}
        elif arch == "network_diagram":
            if "ux_notify_sync" not in used_ux_kinds and d >= 1.8:
                f, f_idx = next_feat()
                used_ux_kinds.append("ux_notify_sync")
                tpl = "ux_notify_sync"
                params = build_ux_params("ux_notify_sync", f, feats, product, stats_list, lang=lang, feat_idx=f_idx)
            else:
                nodes = [_first_phrase(x["title"], 2, 16) for x in feats[:6]]
                if len(nodes) < 3:
                    nodes = [name, _first_phrase(head, 2, 16), _first_phrase(sub, 2, 16)]
                tpl = "network"
                params = {"center": name, "nodes": nodes, "caption": _first_phrase(sub, 7, 48)}
        elif arch == "ambient_visual":
            f, _ = next_feat()
            tpl = "orbs"
            txt = _first_phrase(f["title"] if i > 0 else head, 5, 34)
            params = {"text": txt, "highlight": _highlight_word(txt, lang), "count": 5}
        elif arch == "stat_callout" and used_stats < len(stats_list):
            if "ux_telemetry" not in used_ux_kinds and n_shots >= 6 and d >= 1.9:
                f, f_idx = next_feat()
                used_ux_kinds.append("ux_telemetry")
                tpl = "ux_telemetry"
                params = build_ux_params("ux_telemetry", f, feats, product, [stats_list[used_stats]], lang=lang, feat_idx=f_idx)
                used_stats += 1
            else:
                st = stats_list[used_stats]
                used_stats += 1
                tpl = "stat"
                params = {"value": st["value"], "suffix": st.get("suffix", ""), "label": _first_phrase(st["label"], 5, 28)}
        elif arch == "rapid_montage":
            if d >= 1.45 and "ux_tactile_3d" not in used_ux_kinds and last_tpl not in STUDIO_3D_TEMPLATES:
                f, f_idx = next_feat()
                used_ux_kinds.append("ux_tactile_3d")
                tpl = "ux_tactile_3d"
                params = build_ux_params("ux_tactile_3d", f, feats, product, stats_list, lang=lang, feat_idx=f_idx)
            elif "ux_toggle_sentence" not in used_ux_kinds and d >= 1.4:
                f, f_idx = next_feat()
                used_ux_kinds.append("ux_toggle_sentence")
                tpl = "ux_toggle_sentence"
                params = build_ux_params("ux_toggle_sentence", f, feats, product, stats_list, lang=lang, feat_idx=f_idx)
            elif len(feats) >= 3:
                tpl = "flash"
                params = {"label": "NEW" if lang != "ko" else "핵심", "items": [_first_phrase(x["title"], 3, 20) for x in feats[:5]]}
            else:
                tpl = "words"
                ws = [w for w in re.findall(r"[A-Za-z가-힣]+", head) if len(w) >= 2][:3] or [name]
                params = {"words": ws}
        else:
            if i == 0:
                t_txt = _first_phrase(head, 6, 36)
                tpl = "title"
                params = {
                    "kicker": name,
                    "text": t_txt,
                    "highlight": _highlight_word(t_txt, lang),
                    "sub": _first_phrase(sub, 7, 42) if d >= 2.1 and sub != head else "",
                }
            elif i == n_shots - 2 and n_shots >= 4 and calm and not prev_was_pure_text and middle_text_count < max_mid_text:
                tpl = "blur_title"
                params = {"text": name, "sub": _first_phrase(sub, 6, 36)}
            else:
                tpl, params = make_ux_shot(d, allow_toggle=True)

        if is_middle and tpl in PURE_TEXT_TEMPLATES:
            middle_text_count += 1

        # Avoid repeating identical primary headline copy across distinct text/ambient shots in fallback mode
        if tpl in ("title", "blur_title", "orbs") and isinstance(params.get("text"), str):
            norm_t = params["text"].strip().casefold()
            if norm_t and norm_t in seen_shot_copy:
                for cand_f in feats:
                    alt_t = _first_phrase(cand_f.get("title") or cand_f.get("body") or "", 5, 34)
                    if alt_t and alt_t.strip().casefold() not in seen_shot_copy:
                        params["text"] = alt_t
                        if "highlight" in params:
                            params["highlight"] = _highlight_word(alt_t, lang)
                        norm_t = alt_t.strip().casefold()
                        break
            if norm_t:
                seen_shot_copy.add(norm_t)

        clean_params = {k: v for k, v in params.items() if v not in (None, "", [])}
        if "shot" in clean_params and isinstance(clean_params["shot"], dict):
            clean_params["shot"] = {k: v for k, v in clean_params["shot"].items() if not k.startswith("_")}

        tr_type = "cut" if i == 0 else trans.get("type", "cut")
        tr_dir = trans.get("dir")
        tr_td = 0.0 if tr_type == "cut" else round(float(trans.get("td") or 0.25), 3)

        out_shots.append({
            "id": f"s{i + 1}",
            "template": tpl,
            "archetype": arch,
            "polarity": pol,
            "ref_paced": True,
            **({k: row[k] for k in ("beat", "use", "stage") if row.get(k) is not None}),
            **({"chain": chain} if chain is not None else {}),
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

    # Pass 2: Build gaze-guided continuity graph & persistent protagonist cursor arc
    plan_continuity(out_shots, size=size, beat_s=60.0 / eff_bpm if story == "beats" else None)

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
        **({"story": "beats"} if story == "beats" else {}),
        "actor_enabled": True,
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
    }
