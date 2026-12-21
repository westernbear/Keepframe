"""Storyboard (`storyboard.json`) → one self-contained HTML page driven by `runtime/runtime.js`."""
from __future__ import annotations

import json
from pathlib import Path

RUNTIME = Path(__file__).parent / "runtime"
VENDOR = Path(__file__).parents[1] / "compose" / "vendor"
FONT_FILES = Path(__file__).parents[1] / "fonts" / "files"


def _norm_font(name: str) -> str:
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


def _font_faces(families: list[str]) -> str:
    manifest = json.loads((Path(__file__).parents[1] / "fonts" / "manifest.json").read_text(encoding="utf-8"))
    wanted = {_norm_font(f) for f in families if f}
    out = []
    for fam in manifest["families"]:
        if _norm_font(fam["family"]) not in wanted:
            continue
        for f in fam["files"]:
            lo, hi = f.get("axes", {}).get("wght", [400, 400])
            style = "italic" if f.get("italic") else "normal"
            out.append(f"@font-face{{font-family:'{fam['family']}';src:url('{(FONT_FILES / f['file']).resolve().as_uri()}')"
                       f" format('woff2');font-weight:{lo} {hi};font-style:{style};font-display:block}}")
    return "\n".join(out)


def _resolve_family(name: str) -> str:
    manifest = json.loads((Path(__file__).parents[1] / "fonts" / "manifest.json").read_text(encoding="utf-8"))
    norm = _norm_font(name)
    for fam in manifest["families"]:
        if _norm_font(fam["family"]) == norm:
            return fam["family"]
    return name


def _rgba(hex_: str, a: float) -> str:
    h = hex_.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{a})"


def _lum(hex_: str) -> float:
    h = hex_.lstrip("#")
    return sum(w * int(h[i:i + 2], 16) / 255 for w, i in zip((0.2126, 0.7152, 0.0722), (0, 2, 4)))


def compose(board: dict, out_html: Path) -> Path:
    t = board["theme"]
    W, H = board["size"]
    dark = _lum(t["bg"]) < 0.5
    fams = [_resolve_family(t["font_heading"]), _resolve_family(t["font_body"])]
    board_json = json.dumps(board, ensure_ascii=False).replace("</", "<\\/")
    has_hangul = any("\uac00" <= ch <= "\ud7a3" for ch in board_json) or t.get("lang") == "ko"
    extra_fams = ["Inter", "Pretendard", "Fraunces", "Cormorant"]
    if has_hangul:
        extra_fams.extend(["Noto Sans KR", "Noto Serif KR"])
    stack = lambda f: f"'{_resolve_family(f)}', 'Pretendard', 'Inter', 'Noto Sans KR', system-ui, sans-serif"  # noqa: E731
    vals = {
        "TITLE": board.get("product", {}).get("name") or "keepframe launch",
        "ORIENT": "portrait" if H > W else "landscape", "W": W, "H": H, "U": round(min(W, H) / 1080 * (1.3 if H > W else 1), 4),
        "BG": t["bg"], "FG": t["fg"], "MUTED": t.get("muted") or _rgba(t["fg"], 0.62),
        "PRIMARY": t["primary"], "ACCENT": t.get("accent") or t["primary"],
        "SURFACE": t.get("surface") or (_rgba("#ffffff", 0.06) if dark else "#ffffff"),
        "LINE": t.get("line") or _rgba(t["fg"], 0.12),
        "RADIUS": t.get("radius", 18), "FONT_HEADING": stack(t["font_heading"]), "FONT_BODY": stack(t["font_body"]),
        "HEADING_WEIGHT": t.get("heading_weight", 700), "VIGNETTE": t.get("vignette", 0.35 if dark else 0.08),
        # studio films are near-monochrome (sat_mean median 0.08, max 0.23 over 8 refs; ours 0.32-0.45): the brand
        # glow follows the reference's measured saturation instead of a fixed 0.28
        "BLOB_OPACITY": t.get("blob_opacity", 0.28),
        "GRAIN_W": W // 2, "GRAIN_H": H // 2,
        "FONTS": _font_faces(fams + extra_fams),   # serif + Hangul emphasis
        "GSAP_JS": (VENDOR / "gsap.min.js").read_text(encoding="utf-8"),
        "CUSTOMEASE_JS": (VENDOR / "CustomEase.min.js").read_text(encoding="utf-8"),
        "THREE_JS": (VENDOR / "three-0.128.0.min.js").read_text(encoding="utf-8"),
        "RUNTIME_JS": (RUNTIME / "runtime.js").read_text(encoding="utf-8"),
        "EXTRA_JS": "\n".join(f.read_text(encoding="utf-8") for f in sorted(RUNTIME.glob("shots_*.js"))),
        # observed site text is data: the JSON is closed against </script> and rendered through esc() in the runtime
        "BOARD_JSON": board_json,
    }
    html = (RUNTIME / "page.html").read_text(encoding="utf-8")
    for k, v in vals.items():
        html = html.replace("{{" + k + "}}", str(v))
    out_html = Path(out_html)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html, encoding="utf-8")
    return out_html
