"""Reference-style multi-scene SaaS Launch Video synthesizer (Keepframe Instrument).

Produces a canonical multi-scene `keepframe.project/1` (`scenes/s1..s5/scene.v1.json`) driven by a
measured reference `StyleDNA` and `Brand`. Vector UI panels, safe-area reticles, keyframe tracks,
and the framed logo tile are rasterised at 2x resolution in headless Chromium using Keepframe's own
bundled fonts (`Inter`, `JetBrains Mono`), while all headlines, subheads, badges, and CTAs remain
first-class editable `Element(kind="text")` layers with `natural_box` sizing, `out_cubic` / `out_quad`
preset easing, and locked `content_only` keep predicates.
"""
from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import Any, Sequence

from playwright.sync_api import sync_playwright

from keepframe.analyze.constraints import apply_keep_preset, extract_constraints
from keepframe.brand.schema import Brand
from keepframe.edit.apply import write_text_texture
from keepframe.fonts.raster import natural_box, resolve_fonts
from keepframe.fonts.registry import FontRegistry
from keepframe.ir.schema import (
    Background,
    Canonical,
    Element,
    FontGuess,
    Gradient,
    GradientStop,
    Keyframe,
    Project,
    Scene,
    TextStyle,
    Track,
)
from keepframe.ir.store import init_project_scenes
from keepframe.ir.tracks import PRESET_EASES
from keepframe.style.schema import StyleDNA

CANVAS = "#0b0b0c"
SURFACE_1 = "#121214"
SURFACE_2 = "#19191c"
SURFACE_3 = "#222226"
HAIRLINE = "#2c2c31"
HAIRLINE_SOFT = "#1d1d21"
INK = "#eeeef0"
INK_MUTED = "#9c9ca5"
SIGNAL = "#ffb020"
SIGNAL_SOFT = "#ffc761"
SUCCESS = "#3dd68c"
SAMPLE_VIOLET = "#6a4cf5"
SAMPLE_MAGENTA = "#c94be4"
SAMPLE_ORANGE = "#f2662f"

WIDTH = 1920
HEIGHT = 1080


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _brand_accent(brand: Brand) -> str:
    for c in brand.colors or []:
        if c.hex.lower() not in (CANVAS, SURFACE_1, SURFACE_2, INK, "#ffffff", "#000000"):
            return c.hex
    return SIGNAL


def _brand_fonts(brand: Brand, registry: FontRegistry) -> tuple[str, str]:
    sans = "Inter"
    mono = "JetBrains Mono"
    for fam in brand.fonts or []:
        face = registry.face(fam)
        if face is None:
            continue
        if face.category == "mono":
            mono = face.family
        elif sans == "Inter" or fam.casefold() != "inter":
            sans = face.family
    return sans, mono


def _font_data_css(registry: FontRegistry, family: str, alias: str) -> str:
    face = registry.face(family)
    if face is None or not face.path.is_file():
        return ""
    data = base64.b64encode(face.path.read_bytes()).decode("ascii")
    mime = "font/woff2" if face.path.suffix.lower() == ".woff2" else "font/ttf"
    lo, hi = face.weight_range
    return (
        f"@font-face {{ font-family: '{alias}'; src: url(data:{mime};base64,{data}); "
        f"font-weight: {lo} {hi}; font-style: normal; }}"
    )


def _render_html_sprites(specs: list[tuple[Path, int, int, str]], css_fonts: str) -> None:
    """Render all vector UI / chrome sprites at 2x scale in one Chromium session."""
    if not specs:
        return
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-gpu", "--hide-scrollbars", "--force-color-profile=srgb"])
        try:
            page = browser.new_page(
                viewport={"width": WIDTH, "height": HEIGHT},
                device_scale_factor=2,
                java_script_enabled=False,
                service_workers="block",
            )
            for out_path, w, h, body_html in specs:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                page.set_viewport_size({"width": max(1, w), "height": max(1, h)})
                doc = (
                    "<!doctype html><html><head><meta charset='utf-8'><style>"
                    f"{css_fonts}\n"
                    "*{box-sizing:border-box;margin:0;padding:0;}"
                    f"html,body{{width:{w}px;height:{h}px;overflow:hidden;background:transparent;"
                    "font-family:'KF-Sans',sans-serif;-webkit-font-smoothing:antialiased;}"
                    ".mono{font-family:'KF-Mono',monospace;}"
                    "</style></head><body>"
                    f"{body_html}"
                    "</body></html>"
                )
                page.set_content(doc, wait_until="load")
                page.screenshot(path=str(out_path), type="png", omit_background=True, animations="disabled")
        finally:
            browser.close()


def _text_el(
    eid: str,
    text: str,
    scene_dir: Path,
    fonts: FontRegistry,
    *,
    family: str,
    weight: int,
    size_px: float,
    color: str,
    x: float,
    y: float,
    visible: tuple[int, int],
    tracking_em: float = 0.0,
    z: int = 10,
    enter_y_offset: float = 24.0,
    enter_frames: int = 12,
    exit_frames: int = 8,
    fade_in: bool = True,
    fade_out: bool = True,
    fade_end_pad: int = 3,
    role: str = "text",
) -> Element:
    face = fonts.face(family, weight)
    source = face.source if face is not None and face.source in ("bundled", "uploaded") else "generic"
    guess = FontGuess(family_guess=family, weight=weight, size_px=float(size_px), source=source)
    style = TextStyle(tracking_em=tracking_em) if tracking_em else None
    resolved = resolve_fonts(guess, text, fonts, scene_dir)
    if resolved is not None:
        w, h = natural_box([text], float(size_px), resolved, tracking_em=tracking_em)
    else:
        w, h = max(32, int(round(len(text) * size_px * 0.6))), max(16, int(round(size_px * 1.25)))
    el = Element(
        id=eid,
        kind="text",
        role=role,  # type: ignore[arg-type]
        visible=visible,
        canonical=Canonical(
            width=float(w),
            height=float(h),
            anchor=(0.5, 0.5),
            text=text,
            font=guess,
            color=color,
            style=style,
        ),
        tracks={},
        z=Track(keys=[Keyframe(t=0, v=float(z))]),
        provenance="manual",
    )
    t0, t1 = visible
    dest = scene_dir / "assets" / f"{eid}.png"
    tw, th = write_text_texture(
        dest, text, float(size_px), _rgb(color), family=family, font=guess, style=style,
        fonts=fonts, scene_dir=scene_dir, box=(float(w), float(h)),
    )
    el.canonical.texture = f"assets/{eid}.png"
    el.canonical.width = float(tw or w)
    el.canonical.height = float(th or h)

    el.tracks["x"] = Track(keys=[Keyframe(t=t0, v=round(x, 2))])
    if abs(enter_y_offset) > 1e-3 and t1 - t0 >= enter_frames:
        el.tracks["y"] = Track(keys=[
            Keyframe(t=t0, v=round(y + enter_y_offset, 2), ease=PRESET_EASES["out_cubic"]),
            Keyframe(t=t0 + enter_frames, v=round(y, 2)),
        ])
    else:
        el.tracks["y"] = Track(keys=[Keyframe(t=t0, v=round(y, 2))])

    op_keys: list[Keyframe] = []
    if fade_in and t1 - t0 > enter_frames:
        op_keys.append(Keyframe(t=t0, v=0.0, ease=PRESET_EASES["out_quad"]))
        op_keys.append(Keyframe(t=t0 + min(enter_frames, max(4, enter_frames - 2)), v=1.0))
    else:
        op_keys.append(Keyframe(t=t0, v=1.0))
    end_fade_t = max(t0 + 1, t1 - fade_end_pad) if fade_end_pad > 0 else t1
    if fade_out and exit_frames > 0 and end_fade_t - op_keys[-1].t > exit_frames + 4:
        if op_keys[-1].t < end_fade_t - exit_frames:
            op_keys.append(Keyframe(t=end_fade_t - exit_frames, v=1.0, ease=PRESET_EASES["in_quad"]))
        else:
            op_keys[-1] = op_keys[-1].model_copy(update={"ease": PRESET_EASES["in_quad"]})
        op_keys.append(Keyframe(t=end_fade_t, v=0.0))
    el.tracks["opacity"] = Track(keys=op_keys)
    return el


def _sprite_el(
    eid: str,
    rel_texture: str,
    width: float,
    height: float,
    x: float,
    y: float,
    visible: tuple[int, int],
    *,
    role: str = "secondary",
    label: str | None = None,
    z: int = 4,
    rot: float = 0.0,
    enter_dx: float = 0.0,
    enter_dy: float = 0.0,
    enter_scale: float | None = None,
    enter_frames: int = 12,
    exit_frames: int = 8,
    fade_in: bool = True,
    fade_out: bool = True,
    fade_end_pad: int = 3,
) -> Element:
    t0, t1 = visible
    tracks: dict[str, Track] = {}
    if abs(enter_dx) > 1e-3 and t1 - t0 >= enter_frames:
        tracks["x"] = Track(keys=[
            Keyframe(t=t0, v=round(x + enter_dx, 2), ease=PRESET_EASES["out_cubic"]),
            Keyframe(t=t0 + enter_frames, v=round(x, 2)),
        ])
    else:
        tracks["x"] = Track(keys=[Keyframe(t=t0, v=round(x, 2))])
    if abs(enter_dy) > 1e-3 and t1 - t0 >= enter_frames:
        tracks["y"] = Track(keys=[
            Keyframe(t=t0, v=round(y + enter_dy, 2), ease=PRESET_EASES["out_cubic"]),
            Keyframe(t=t0 + enter_frames, v=round(y, 2)),
        ])
    else:
        tracks["y"] = Track(keys=[Keyframe(t=t0, v=round(y, 2))])
    if enter_scale is not None and abs(enter_scale - 1.0) > 1e-3 and t1 - t0 >= enter_frames:
        s_keys = [
            Keyframe(t=t0, v=float(enter_scale), ease=PRESET_EASES["out_cubic"]),
            Keyframe(t=t0 + enter_frames, v=1.0),
        ]
        tracks["sx"] = Track(keys=s_keys)
        tracks["sy"] = Track(keys=[k.model_copy(deep=True) for k in s_keys])
    if abs(rot) > 1e-3:
        tracks["rot"] = Track(keys=[Keyframe(t=t0, v=float(rot))])
    if role == "background" and not fade_in and not fade_out:
        tracks["opacity"] = Track(keys=[Keyframe(t=t0, v=1.0)])
    else:
        op_keys: list[Keyframe] = []
        if fade_in and t1 - t0 > enter_frames:
            op_keys.append(Keyframe(t=t0, v=0.0, ease=PRESET_EASES["out_quad"]))
            op_keys.append(Keyframe(t=t0 + min(enter_frames, max(4, enter_frames - 2)), v=1.0))
        else:
            op_keys.append(Keyframe(t=t0, v=1.0))
        end_fade_t = max(t0 + 1, t1 - fade_end_pad) if fade_end_pad > 0 else t1
        if fade_out and exit_frames > 0 and end_fade_t - op_keys[-1].t > exit_frames + 4:
            op_keys.append(Keyframe(t=end_fade_t - exit_frames, v=1.0, ease=PRESET_EASES["in_quad"]))
            op_keys.append(Keyframe(t=end_fade_t, v=0.0))
        tracks["opacity"] = Track(keys=op_keys)

    return Element(
        id=eid,
        kind="sprite",
        role=role,  # type: ignore[arg-type]
        label=label,
        visible=visible,
        canonical=Canonical(width=float(width), height=float(height), anchor=(0.5, 0.5), texture=rel_texture),
        tracks=tracks,
        z=Track(keys=[Keyframe(t=0, v=float(z))]),
        provenance="manual",
    )


def _finalize_scene(scene: Scene) -> Scene:
    constraints = extract_constraints(scene)
    scene.constraints = apply_keep_preset(constraints, "content_only")
    return scene


# --------------------------------------------------------------------------- HTML/SVG Asset Markup

def _s1_chrome_html(accent: str) -> str:
    ticks = "".join(
        f"<div style='position:absolute;left:{x}px;top:912px;width:1px;height:{14 if i % 4 == 0 else 7}px;"
        f"background:{HAIRLINE};'></div>"
        for i, x in enumerate(range(320, 1601, 40))
    )
    return f"""
    <div style="position:relative;width:1920px;height:1080px;">
      <div style="position:absolute;left:64px;top:48px;right:64px;bottom:48px;border:1px solid {HAIRLINE_SOFT};border-radius:6px;"></div>
      <div style="position:absolute;left:64px;top:48px;width:28px;height:28px;border-top:2px solid {HAIRLINE};border-left:2px solid {HAIRLINE};border-top-left-radius:6px;"></div>
      <div style="position:absolute;right:64px;top:48px;width:28px;height:28px;border-top:2px solid {HAIRLINE};border-right:2px solid {HAIRLINE};border-top-right-radius:6px;"></div>
      <div style="position:absolute;left:64px;bottom:48px;width:28px;height:28px;border-bottom:2px solid {HAIRLINE};border-left:2px solid {HAIRLINE};border-bottom-left-radius:6px;"></div>
      <div style="position:absolute;right:64px;bottom:48px;width:28px;height:28px;border-bottom:2px solid {HAIRLINE};border-right:2px solid {HAIRLINE};border-bottom-right-radius:6px;"></div>
      <div class="mono" style="position:absolute;left:96px;top:76px;font-size:15px;font-weight:500;color:{INK_MUTED};letter-spacing:0.06em;">
        <span style="display:inline-block;width:8px;height:8px;border-radius:9999px;background:{accent};margin-right:10px;vertical-align:1px;"></span>KEEPFRAME INSTRUMENT · COMP 01
      </div>
      <div class="mono" style="position:absolute;right:96px;top:76px;font-size:15px;color:{INK_MUTED};letter-spacing:0.04em;">
        1920 × 1080 · 30.00 FPS
      </div>
      <div style="position:absolute;left:320px;top:920px;width:1280px;height:1px;background:{HAIRLINE};"></div>
      {ticks}
    </div>"""


def _s1_playhead_html(accent: str) -> str:
    return f"""
    <div style="position:relative;width:36px;height:44px;">
      <div style="position:absolute;left:17px;top:0;width:2px;height:44px;background:{accent};"></div>
      <div style="position:absolute;left:10px;top:14px;width:16px;height:16px;background:{accent};transform:rotate(45deg);border:2px solid {CANVAS};border-radius:2px;"></div>
    </div>"""


def _s2_frame_html() -> str:
    return f"""
    <div style="position:relative;width:1920px;height:1080px;">
      <div style="position:absolute;left:48px;top:40px;right:48px;bottom:40px;border:1px solid {HAIRLINE_SOFT};border-radius:6px;"></div>
      <div style="position:absolute;left:476px;top:300px;right:476px;bottom:300px;border:1px dashed {HAIRLINE};border-radius:6px;"></div>
      <div style="position:absolute;left:950px;top:290px;width:20px;height:1px;background:{HAIRLINE};"></div>
      <div style="position:absolute;left:960px;top:280px;width:1px;height:20px;background:{HAIRLINE};"></div>
      <div style="position:absolute;left:950px;bottom:290px;width:20px;height:1px;background:{HAIRLINE};"></div>
      <div style="position:absolute;left:960px;bottom:280px;width:1px;height:20px;background:{HAIRLINE};"></div>
    </div>"""


def _card_html(tag: str, title: str, subtitle: str, body_svg: str, *, accent: str, dot_color: str) -> str:
    return f"""
    <div style="width:348px;height:164px;background:{SURFACE_1};border:1px solid {HAIRLINE};border-radius:6px;padding:16px 18px;display:flex;flex-direction:column;justify-content:space-between;">
      <div style="display:flex;align-items:center;justify-content:space-between;">
        <span class="mono" style="font-size:12px;font-weight:500;color:{accent};letter-spacing:0.06em;">{html.escape(tag)}</span>
        <span style="width:7px;height:7px;border-radius:9999px;background:{dot_color};display:inline-block;"></span>
      </div>
      <div>
        <div style="font-size:19px;font-weight:600;color:{INK};letter-spacing:-0.015em;line-height:1.2;">{html.escape(title)}</div>
        <div class="mono" style="font-size:13px;color:{INK_MUTED};margin-top:4px;">{html.escape(subtitle)}</div>
      </div>
      <div style="height:40px;display:flex;align-items:center;">{body_svg}</div>
    </div>"""


def _s2_cards_html(accent: str) -> list[tuple[str, int, int, str]]:
    c1 = _card_html(
        "TRACK · MOTION",
        "Bezier Curve Fit",
        "out_cubic · 0.42s · dx +28px",
        f'<svg width="310" height="36" viewBox="0 0 310 36"><path d="M4 30 C 90 6, 180 6, 304 6" fill="none" stroke="{HAIRLINE}" stroke-width="1.5"/>'
        f'<path d="M4 30 C 90 6, 180 6, 304 6" fill="none" stroke="{accent}" stroke-width="2"/><circle cx="4" cy="30" r="3.5" fill="{INK}"/><circle cx="304" cy="6" r="3.5" fill="{accent}"/></svg>',
        accent=accent, dot_color=accent,
    )
    c2 = _card_html(
        "OCR · TYPOGRAPHY",
        "Inter 600 · 72 px",
        "tracking -0.03em · glyph box",
        f'<svg width="310" height="36" viewBox="0 0 310 36"><rect x="2" y="4" width="136" height="28" rx="3" fill="none" stroke="{accent}" stroke-width="1.5"/>'
        f'<text x="12" y="24" fill="{INK}" font-family="KF-Sans" font-size="16" font-weight="600">Aa Bb Cc</text>'
        f'<text x="156" y="23" fill="{INK_MUTED}" font-family="KF-Mono" font-size="12">conf 0.98</text></svg>',
        accent=accent, dot_color=accent,
    )
    c3 = _card_html(
        "KEEP · PREDICATES",
        "content_only Locked",
        "type · dir · mag · dur · order",
        f'<div style="display:flex;gap:8px;align-items:center;">'
        f'<span class="mono" style="padding:4px 8px;border-radius:3px;background:rgba(61,214,140,0.14);color:{SUCCESS};font-size:12px;">PASS 100%</span>'
        f'<span class="mono" style="padding:4px 8px;border-radius:3px;background:{SURFACE_2};border:1px solid {HAIRLINE};color:{INK_MUTED};font-size:12px;">KEEP LOCKED</span></div>',
        accent=SUCCESS, dot_color=SUCCESS,
    )
    c4 = _card_html(
        "IR · CANONICAL",
        "keepframe.scene/1",
        "tracks + groups + constraints",
        f'<div class="mono" style="width:100%;padding:6px 10px;background:{SURFACE_2};border:1px solid {HAIRLINE};border-radius:4px;font-size:12px;color:{INK_MUTED};">"ease": [0.33, 1.0, 0.68, 1.0]</div>',
        accent=accent, dot_color=INK_MUTED,
    )
    c5 = _card_html(
        "VERIFY · LAYER PROBE",
        "Chromium BBox Check",
        "layer_max_err_px <= 2.0 px",
        f'<div style="width:100%;display:flex;align-items:center;gap:10px;">'
        f'<div style="flex:1;height:4px;background:{SURFACE_3};border-radius:2px;overflow:hidden;"><div style="width:94%;height:100%;background:{accent};"></div></div>'
        f'<span class="mono" style="font-size:12px;color:{INK};">0.4 px</span></div>',
        accent=accent, dot_color=SUCCESS,
    )
    c6 = _card_html(
        "EXPORT · TARGETS",
        "Editable Delivery",
        "MP4 · Lottie · After Effects",
        f'<div style="display:flex;gap:8px;">'
        f'<span class="mono" style="padding:4px 9px;border-radius:3px;background:{SURFACE_2};border:1px solid {HAIRLINE};color:{INK};font-size:12px;">MP4</span>'
        f'<span class="mono" style="padding:4px 9px;border-radius:3px;background:{SURFACE_2};border:1px solid {HAIRLINE};color:{INK};font-size:12px;">Lottie</span>'
        f'<span class="mono" style="padding:4px 9px;border-radius:3px;background:rgba(255,176,32,0.14);border:1px solid {accent};color:{accent};font-size:12px;">AE ZXP</span></div>',
        accent=accent, dot_color=accent,
    )
    return [
        ("s2_c1", 348, 164, c1),
        ("s2_c2", 348, 164, c2),
        ("s2_c3", 348, 164, c3),
        ("s2_c4", 348, 164, c4),
        ("s2_c5", 348, 164, c5),
        ("s2_c6", 348, 164, c6),
    ]


def _s3_grid_html(accent: str) -> str:
    vlines = "".join(f"<div style='position:absolute;left:{x}px;top:0;width:1px;height:1080px;background:#141417;'></div>" for x in range(80, 1920, 80))
    hlines = "".join(f"<div style='position:absolute;left:0;top:{y}px;width:1920px;height:1px;background:#141417;'></div>" for y in range(60, 1080, 60))
    stage_ticks = "".join(
        f"<div style='position:absolute;left:{sx - 1}px;top:418px;width:2px;height:14px;background:{INK_MUTED};'></div>"
        for sx in (345, 755, 1165, 1575)
    )
    return f"""
    <div style="position:relative;width:1920px;height:1080px;">
      {vlines}{hlines}
      <div style="position:absolute;left:220px;top:425px;width:1480px;height:1px;background:{HAIRLINE};"></div>
      <div style="position:absolute;left:220px;top:419px;width:1px;height:13px;background:{INK_MUTED};"></div>
      <div style="position:absolute;left:1700px;top:419px;width:1px;height:13px;background:{INK_MUTED};"></div>
      {stage_ticks}
      <div class="mono" style="position:absolute;left:220px;top:394px;font-size:13px;color:{INK_MUTED};">00:00 · TRACK</div>
      <div class="mono" style="position:absolute;right:220px;top:394px;font-size:13px;color:{accent};">PIPELINE · 4 STAGES</div>
    </div>"""


def _s3_node_html(index: str, title: str, desc: str, spec: str, *, active: bool, accent: str) -> str:
    diamond_bg = accent if active else SURFACE_2
    diamond_border = accent if active else INK_MUTED
    return f"""
    <div style="width:356px;height:268px;background:{SURFACE_1};border:1px solid {HAIRLINE};border-radius:6px;padding:24px 24px;display:flex;flex-direction:column;justify-content:space-between;">
      <div>
        <div style="display:flex;align-items:center;justify-content:space-between;">
          <div class="mono" style="font-size:13px;font-weight:500;color:{accent};letter-spacing:0.06em;">{html.escape(index)}</div>
          <div style="width:11px;height:11px;background:{diamond_bg};border:1.5px solid {diamond_border};transform:rotate(45deg);border-radius:1px;"></div>
        </div>
        <div style="font-size:28px;font-weight:600;color:{INK};letter-spacing:-0.02em;margin-top:14px;">{html.escape(title)}</div>
        <div style="font-size:16px;color:{INK_MUTED};line-height:1.45;margin-top:10px;">{html.escape(desc)}</div>
      </div>
      <div class="mono" style="padding-top:14px;border-top:1px solid {HAIRLINE_SOFT};font-size:13px;color:{INK_MUTED};">{html.escape(spec)}</div>
    </div>"""


def _s3_cursor_html(accent: str) -> str:
    return f"""
    <div style="position:relative;width:28px;height:28px;">
      <div style="position:absolute;left:5px;top:5px;width:18px;height:18px;background:{accent};border:2px solid {INK};transform:rotate(45deg);border-radius:2px;"></div>
    </div>"""


def _s4_viewer_html(accent: str) -> str:
    return f"""
    <div style="width:1040px;height:520px;background:{SURFACE_1};border:1px solid {HAIRLINE};border-radius:6px;display:flex;flex-direction:column;overflow:hidden;">
      <div style="height:46px;background:{SURFACE_2};border-bottom:1px solid {HAIRLINE};padding:0 18px;display:flex;align-items:center;justify-content:space-between;">
        <div style="display:flex;align-items:center;gap:12px;">
          <span style="width:12px;height:12px;background:{accent};transform:rotate(45deg);display:inline-block;border-radius:1px;"></span>
          <span style="font-size:14px;font-weight:600;color:{INK};">Keepframe</span>
          <span class="mono" style="font-size:12px;color:{INK_MUTED};">Review · s1 · 60f</span>
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          <span class="mono" style="padding:3px 8px;border-radius:3px;background:rgba(255,176,32,0.14);color:{accent};font-size:11px;">3 · Review</span>
          <span style="padding:5px 12px;border-radius:4px;background:{INK};color:{CANVAS};font-size:12px;font-weight:600;">Approve analysis</span>
        </div>
      </div>
      <div style="flex:1;position:relative;background:{CANVAS};margin:14px;border:1px solid {HAIRLINE};border-radius:4px;overflow:hidden;">
        <div style="position:absolute;left:36px;top:24px;right:36px;bottom:24px;border:1px dashed {HAIRLINE};"></div>
        <div style="position:absolute;left:72px;top:48px;right:72px;bottom:48px;border:1px dashed {HAIRLINE_SOFT};"></div>
        <div class="mono" style="position:absolute;left:46px;top:30px;font-size:11px;color:{INK_MUTED};">ACTION SAFE · 90%</div>
        <!-- Colour belongs solely to the reconstructed sample clip inside the comp viewer (DESIGN.md) -->
        <div style="position:absolute;left:150px;top:110px;width:110px;height:110px;border-radius:9999px;background:{SAMPLE_VIOLET};opacity:0.92;"></div>
        <div style="position:absolute;right:155px;top:115px;width:130px;height:44px;border-radius:22px;background:{SAMPLE_MAGENTA};opacity:0.9;"></div>
        <div style="position:absolute;right:190px;bottom:78px;width:82px;height:82px;border-radius:9999px;border:14px solid {SAMPLE_ORANGE};"></div>
        <div style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);padding:12px 24px;border:2px solid {accent};background:rgba(255,176,32,0.06);">
          <div style="font-size:46px;font-weight:600;color:{INK};letter-spacing:-0.03em;white-space:nowrap;">Launch Day</div>
          <div class="mono" style="position:absolute;left:-2px;top:-22px;padding:1px 6px;background:{accent};color:#1a1200;font-size:11px;font-weight:700;border-radius:2px;">e1 · text · 48px</div>
          <div style="position:absolute;left:-4px;top:-4px;width:7px;height:7px;background:{accent};"></div>
          <div style="position:absolute;right:-4px;top:-4px;width:7px;height:7px;background:{accent};"></div>
          <div style="position:absolute;left:-4px;bottom:-4px;width:7px;height:7px;background:{accent};"></div>
          <div style="position:absolute;right:-4px;bottom:-4px;width:7px;height:7px;background:{accent};"></div>
        </div>
      </div>
    </div>"""


def _s4_inspector_html(accent: str) -> str:
    rows = [
        ("ELEMENT", "e1 · Headline", INK),
        ("FONT", "Inter 600 · 48 px", INK),
        ("ANCHOR POS", "960.0, 540.0 px", accent),
        ("EASE", "out_cubic [0.33,1,0.68,1]", accent),
        ("KEEP PRESET", "content_only (locked)", SUCCESS),
        ("LAYER ERR", "0.4 px  (<= 2.0 px)", SUCCESS),
    ]
    row_html = "".join(
        f"<div style='display:flex;justify-content:space-between;align-items:center;padding:11px 0;border-bottom:1px solid {HAIRLINE_SOFT};'>"
        f"<span class='mono' style='font-size:11px;color:{INK_MUTED};'>{k}</span>"
        f"<span class='mono' style='font-size:12px;font-weight:500;color:{col};'>{v}</span></div>"
        for k, v, col in rows
    )
    return f"""
    <div style="width:440px;height:520px;background:{SURFACE_1};border:1px solid {HAIRLINE};border-radius:6px;padding:18px 20px;display:flex;flex-direction:column;justify-content:space-between;">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;padding-bottom:12px;border-bottom:1px solid {HAIRLINE};">
          <span style="font-size:15px;font-weight:600;color:{INK};">Object inspector</span>
          <span class="mono" style="padding:3px 8px;border-radius:3px;background:rgba(255,176,32,0.14);color:{accent};font-size:11px;">MEASURED</span>
        </div>
        <div style="margin-top:6px;">{row_html}</div>
      </div>
      <div style="padding:12px 14px;background:{SURFACE_2};border:1px solid {HAIRLINE};border-radius:4px;">
        <div class="mono" style="font-size:11px;color:{INK_MUTED};margin-bottom:4px;">AGENT PREVIEW EDIT</div>
        <div style="font-size:13px;color:{INK};">"Update headline &amp; apply brand accent"</div>
      </div>
    </div>"""


def _s4_timeline_html(accent: str) -> str:
    tracks = [
        ("e1 · Text", [80, 320, 960], True),
        ("s1 · Disc", [80, 460, 1180], False),
        ("s2 · Pill", [200, 620, 1280], False),
    ]
    rows = ""
    for label, xs, act in tracks:
        col = accent if act else INK_MUTED
        diamonds = "".join(
            f"<div style='position:absolute;left:{x}px;top:11px;width:10px;height:10px;background:{accent if (act and i == 0) else SURFACE_1};border:2px solid {col};transform:rotate(45deg);border-radius:1px;'></div>"
            for i, x in enumerate(xs)
        )
        rows += (
            f"<div style='position:relative;height:34px;display:flex;align-items:center;border-bottom:1px solid {HAIRLINE_SOFT};'>"
            f"<div class='mono' style='width:140px;font-size:12px;color:{INK if act else INK_MUTED};'>{label}</div>"
            f"<div style='flex:1;position:relative;height:34px;'>"
            f"<div style='position:absolute;left:0;right:0;top:16px;height:1px;background:{HAIRLINE};'></div>"
            f"{diamonds}</div></div>"
        )
    return f"""
    <div style="position:relative;width:1500px;height:176px;background:{SURFACE_1};border:1px solid {HAIRLINE};border-radius:6px;padding:12px 20px;">
      <div style="display:flex;justify-content:space-between;align-items:center;padding-bottom:8px;border-bottom:1px solid {HAIRLINE};">
        <span class="mono" style="font-size:12px;color:{INK_MUTED};">TIMELINE · TRACKS &amp; KEYFRAMES</span>
        <span class="mono" style="font-size:12px;color:{accent};">00:00:18 · f18 / 60</span>
      </div>
      <div style="margin-top:4px;">{rows}</div>
      <div style="position:absolute;left:484px;top:40px;width:2px;height:122px;background:{accent};"></div>
    </div>"""


def _s4_badge_html() -> str:
    return f"""
    <div style="width:416px;height:48px;background:{SURFACE_1};border:1px solid {HAIRLINE};border-radius:6px;padding:0 18px;display:flex;align-items:center;justify-content:center;gap:10px;">
      <span style="width:8px;height:8px;border-radius:9999px;background:{SUCCESS};display:inline-block;"></span>
      <span class="mono" style="font-size:13px;font-weight:500;color:{INK};">VERIFIED · keep 100% · AE &amp; MP4 ready</span>
    </div>"""


def _s5_rails_html(accent: str) -> str:
    paths = "".join(
        f'<path d="M 0 {y0} C 380 {y0}, 580 390, 860 390" fill="none" stroke="{HAIRLINE}" stroke-width="1.2"/>'
        f'<path d="M 1920 {y0} C 1540 {y0}, 1340 390, 1060 390" fill="none" stroke="{HAIRLINE}" stroke-width="1.2"/>'
        for y0 in (160, 270, 390, 510, 620)
    )
    return f"""
    <div style="position:relative;width:1920px;height:1080px;">
      <svg width="1920" height="1080" viewBox="0 0 1920 1080">
        {paths}
        <line x1="0" y1="390" x2="1920" y2="390" stroke="{HAIRLINE_SOFT}" stroke-width="1"/>
        <circle cx="860" cy="390" r="4" fill="{accent}"/>
        <circle cx="1060" cy="390" r="4" fill="{accent}"/>
      </svg>
    </div>"""


def _s5_logo_html(accent: str) -> str:
    # Faithfully mirrors Keepframe's double-frame + ruled track + amber keyframe diamond (icon.png & DESIGN.md)
    return f"""
    <div style="width:164px;height:164px;background:{SURFACE_1};border:1.5px solid {HAIRLINE};border-radius:10px;display:flex;align-items:center;justify-content:center;">
      <svg width="124" height="124" viewBox="0 0 124 124">
        <rect x="10" y="10" width="104" height="104" rx="14" fill="none" stroke="{INK}" stroke-width="2.5"/>
        <rect x="34" y="34" width="60" height="50" rx="5" fill="{SURFACE_2}" stroke="{HAIRLINE}" stroke-width="2"/>
        <rect x="26" y="26" width="60" height="50" rx="5" fill="none" stroke="{INK}" stroke-width="2.5"/>
        <line x1="26" y1="51" x2="86" y2="51" stroke="{INK}" stroke-width="2.5"/>
        <polygon points="39,43 47,51 39,59 31,51" fill="{accent}" stroke="{INK}" stroke-width="1.5"/>
      </svg>
    </div>"""


# --------------------------------------------------------------------------- Scene Builders

def _build_s1(out_dir: Path, fonts: FontRegistry, sans: str, mono: str, accent: str, specs: list) -> Scene:
    sdir = out_dir / "scenes" / "s1"
    assets = sdir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    specs.extend([
        (assets / "s1_chrome.png", WIDTH, HEIGHT, _s1_chrome_html(accent)),
        (assets / "s1_playhead.png", 36, 44, _s1_playhead_html(accent)),
    ])
    bg = Background(
        kind="gradient", value=CANVAS, confidence=1.0,
        gradient=Gradient(kind="linear", angle=180.0, stops=[
            GradientStop(offset=0.0, color=CANVAS),
            GradientStop(offset=1.0, color=SURFACE_1),
        ]),
    )
    els = [
        _sprite_el("s1_chrome", "assets/s1_chrome.png", WIDTH, HEIGHT, WIDTH / 2, HEIGHT / 2, (0, 89),
                   role="background", z=1, fade_in=False, fade_out=False),
        _text_el("s1_h1", "Every motion clip", sdir, fonts, family=sans, weight=600, size_px=82,
                 color=INK, x=960, y=455, visible=(0, 89), tracking_em=-0.03, z=10,
                 enter_y_offset=28.0, enter_frames=12, exit_frames=8),
        _text_el("s1_h2", "is a black box.", sdir, fonts, family=sans, weight=600, size_px=82,
                 color=INK_MUTED, x=960, y=560, visible=(6, 89), tracking_em=-0.03, z=10,
                 enter_y_offset=28.0, enter_frames=12, exit_frames=8),
        _sprite_el("s1_playhead", "assets/s1_playhead.png", 36, 44, 360, 920, (8, 89),
                   role="primary", z=12, enter_frames=10, exit_frames=8),
        _text_el("s1_mono", "MEASURING REFERENCE FRAMES · 00:00", sdir, fonts, family=mono, weight=500, size_px=18,
                 color=accent, x=960, y=976, visible=(10, 89), tracking_em=0.04, z=10,
                 enter_y_offset=12.0, enter_frames=10, exit_frames=8),
    ]
    # Sweep the playhead cleanly across the bottom rule with in_out_cubic (0.80s inside [0.07s, 1.0s])
    els[3].tracks["x"] = Track(keys=[
        Keyframe(t=8, v=360.0),
        Keyframe(t=16, v=360.0, ease=PRESET_EASES["in_out_cubic"]),
        Keyframe(t=40, v=1560.0),
    ])
    return _finalize_scene(Scene(id="s1", size=(WIDTH, HEIGHT), fps=30.0, frames=90, background=bg, elements=els))


def _build_s2(out_dir: Path, fonts: FontRegistry, sans: str, mono: str, accent: str, specs: list) -> Scene:
    sdir = out_dir / "scenes" / "s2"
    assets = sdir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    specs.append((assets / "s2_frame.png", WIDTH, HEIGHT, _s2_frame_html()))
    for name, w, h, html_str in _s2_cards_html(accent):
        specs.append((assets / f"{name}.png", w, h, html_str))

    bg = Background(
        kind="gradient", value=CANVAS, confidence=1.0,
        gradient=Gradient(kind="linear", angle=180.0, stops=[
            GradientStop(offset=0.0, color=CANVAS),
            GradientStop(offset=1.0, color="#101014"),
        ]),
    )
    els = [
        _sprite_el("s2_frame", "assets/s2_frame.png", WIDTH, HEIGHT, WIDTH / 2, HEIGHT / 2, (0, 131),
                   role="background", z=1, fade_in=False, fade_out=False),
        # Wave 1 hero (f0..f62)
        _text_el("s2_h1", "Measure every frame.", sdir, fonts, family=sans, weight=600, size_px=70,
                 color=INK, x=960, y=490, visible=(0, 62), tracking_em=-0.03, z=10,
                 enter_y_offset=26.0, enter_frames=10, exit_frames=6),
        _text_el("s2_h2", "Keep every motion.", sdir, fonts, family=sans, weight=600, size_px=70,
                 color=accent, x=960, y=585, visible=(4, 62), tracking_em=-0.03, z=10,
                 enter_y_offset=26.0, enter_frames=10, exit_frames=6),
        # Wave 2 hero (f64..f131 -> gap 64 - 11 = 53f = 1.77s > 1.0s)
        _text_el("s2_h3", "Reference in.", sdir, fonts, family=sans, weight=600, size_px=72,
                 color=INK, x=960, y=490, visible=(64, 131), tracking_em=-0.03, z=10,
                 enter_y_offset=26.0, enter_frames=10, exit_frames=6),
        _text_el("s2_h4", "Editable scene out.", sdir, fonts, family=sans, weight=600, size_px=72,
                 color=accent, x=960, y=585, visible=(68, 131), tracking_em=-0.03, z=10,
                 enter_y_offset=26.0, enter_frames=10, exit_frames=6),
        # Perimeter Instrument cards: staggered across Wave 1 (f6..f11) & Wave 2 (f66..f74), <= 1/3 movers
        _sprite_el("s2_c1", "assets/s2_c1.png", 348, 164, 254, 174, (6, 131),
                   role="secondary", z=5, rot=-2.2, enter_dx=0.0, enter_frames=10, exit_frames=6),
        _sprite_el("s2_c4", "assets/s2_c4.png", 348, 164, 1666, 174, (8, 131),
                   role="secondary", z=5, rot=2.2, enter_dx=0.0, enter_frames=10, exit_frames=6),
        _sprite_el("s2_c2", "assets/s2_c2.png", 348, 164, 254, 540, (11, 131),
                   role="secondary", z=5, rot=1.6, enter_dx=-22.0, enter_frames=10, exit_frames=6),
        _sprite_el("s2_c5", "assets/s2_c5.png", 348, 164, 1666, 540, (66, 131),
                   role="secondary", z=5, rot=-1.6, enter_dx=0.0, enter_frames=10, exit_frames=6),
        _sprite_el("s2_c3", "assets/s2_c3.png", 348, 164, 254, 906, (70, 131),
                   role="secondary", z=5, rot=-1.8, enter_dx=0.0, enter_frames=10, exit_frames=6),
        _sprite_el("s2_c6", "assets/s2_c6.png", 348, 164, 1666, 906, (74, 131),
                   role="secondary", z=5, rot=1.8, enter_dx=0.0, enter_frames=10, exit_frames=6),
    ]
    return _finalize_scene(Scene(id="s2", size=(WIDTH, HEIGHT), fps=30.0, frames=132, background=bg, elements=els))


def _build_s3(out_dir: Path, fonts: FontRegistry, sans: str, mono: str, accent: str, specs: list) -> Scene:
    sdir = out_dir / "scenes" / "s3"
    assets = sdir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    specs.extend([
        (assets / "s3_grid.png", WIDTH, HEIGHT, _s3_grid_html(accent)),
        (assets / "s3_n1.png", 356, 268, _s3_node_html("01 · ANALYZE", "Measure", "Detect elements, OCR text, optical tracks, and plate background.", "Flat 2D & UI clips", active=True, accent=accent)),
        (assets / "s3_n2.png", 356, 268, _s3_node_html("02 · REVIEW", "Inspect & Lock", "Overlay masks on every frame and choose a keep preset.", "content_only preset", active=False, accent=accent)),
        (assets / "s3_n3.png", 356, 268, _s3_node_html("03 · EDIT", "Preview Changes", "Swap copy, colours, fonts, timing, or logos with confirmation.", "No blind edits", active=False, accent=accent)),
        (assets / "s3_n4.png", 356, 268, _s3_node_html("04 · EXPORT", "Ship Anywhere", "Chromium pixel-verified MP4, Lottie JSON, or After Effects ZXP.", "max err <= 2.0 px", active=True, accent=accent)),
        (assets / "s3_cursor.png", 28, 28, _s3_cursor_html(accent)),
    ])
    bg = Background(kind="color", value=CANVAS, confidence=1.0)
    els = [
        _sprite_el("s3_grid", "assets/s3_grid.png", WIDTH, HEIGHT, WIDTH / 2, HEIGHT / 2, (0, 119),
                   role="background", z=1, fade_in=False, fade_out=False),
        _text_el("s3_h1", "One measured pipeline.", sdir, fonts, family=sans, weight=600, size_px=64,
                 color=INK, x=960, y=190, visible=(0, 119), tracking_em=-0.03, z=10,
                 enter_y_offset=24.0, enter_frames=12, exit_frames=8),
        _text_el("s3_sub", "Geometry and timing come from measurement — never guessed.", sdir, fonts, family=sans, weight=400, size_px=26,
                 color=INK_MUTED, x=960, y=268, visible=(4, 119), tracking_em=0.0, z=10,
                 enter_y_offset=16.0, enter_frames=10, exit_frames=8),
        # Wave 1 nodes (f6, f12) + Wave 2 nodes (f46, f52 -> gap 34f = 1.13s > 1.0s)
        _sprite_el("s3_n1", "assets/s3_n1.png", 356, 268, 345, 605, (6, 119),
                   role="primary", z=6, enter_dy=24.0, enter_frames=12, exit_frames=8),
        _sprite_el("s3_n2", "assets/s3_n2.png", 356, 268, 755, 605, (12, 119),
                   role="secondary", z=6, enter_dy=24.0, enter_frames=12, exit_frames=8),
        _sprite_el("s3_n3", "assets/s3_n3.png", 356, 268, 1165, 605, (46, 119),
                   role="secondary", z=6, enter_dy=24.0, enter_frames=12, exit_frames=8),
        _sprite_el("s3_n4", "assets/s3_n4.png", 356, 268, 1575, 605, (52, 119),
                   role="primary", z=6, enter_dy=24.0, enter_frames=12, exit_frames=8),
        # Active keyframe cursor sweeping along the y=425 track (26px clear above the stage cards)
        _sprite_el("s3_cursor", "assets/s3_cursor.png", 28, 28, 345, 425, (56, 119),
                   role="secondary", z=14, enter_frames=10, exit_frames=6),
    ]
    els[-1].tracks["x"] = Track(keys=[
        Keyframe(t=56, v=345.0),
        Keyframe(t=64, v=345.0, ease=PRESET_EASES["in_out_cubic"]),
        Keyframe(t=88, v=1575.0),
    ])
    return _finalize_scene(Scene(id="s3", size=(WIDTH, HEIGHT), fps=30.0, frames=120, background=bg, elements=els))


def _build_s4(out_dir: Path, fonts: FontRegistry, sans: str, mono: str, accent: str, specs: list) -> Scene:
    sdir = out_dir / "scenes" / "s4"
    assets = sdir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    specs.extend([
        (assets / "s4_viewer.png", 1040, 520, _s4_viewer_html(accent)),
        (assets / "s4_inspector.png", 440, 520, _s4_inspector_html(accent)),
        (assets / "s4_timeline.png", 1500, 176, _s4_timeline_html(accent)),
        (assets / "s4_badge.png", 416, 48, _s4_badge_html()),
    ])
    bg = Background(kind="color", value=CANVAS, confidence=1.0)
    els = [
        _text_el("s4_tag", "REVIEW  ·  AGENT PREVIEW  ·  VERIFY", sdir, fonts, family=mono, weight=500, size_px=16,
                 color=accent, x=960, y=72, visible=(2, 131), tracking_em=0.06, z=10,
                 enter_y_offset=0.0, enter_frames=10, exit_frames=8),
        _text_el("s4_h1", "Edit the content. Keep the craft.", sdir, fonts, family=sans, weight=600, size_px=48,
                 color=INK, x=960, y=126, visible=(2, 131), tracking_em=-0.025, z=10,
                 enter_y_offset=20.0, enter_frames=12, exit_frames=8),
        # Three distinct, 20px-guttered Instrument panels symmetrically centered on 1920px [210..1710]
        _sprite_el("s4_viewer", "assets/s4_viewer.png", 1040, 520, 730, 445, (4, 131),
                   role="primary", z=6, enter_dy=24.0, enter_frames=12, exit_frames=8),
        _sprite_el("s4_inspector", "assets/s4_inspector.png", 440, 520, 1490, 445, (10, 131),
                   role="secondary", z=6, enter_dx=24.0, enter_frames=12, exit_frames=8),
        _sprite_el("s4_timeline", "assets/s4_timeline.png", 1500, 176, 960, 813, (44, 131),
                   role="secondary", z=6, enter_dy=22.0, enter_frames=12, exit_frames=8),
        # Footer telemetry & verification badge (Wave 2: f44..f54 -> gap 34f = 1.13s > 1.0s)
        status_el := _text_el("s4_status", "CHROMIUM LAYER PROBE · KEEP CHECKS ACTIVE", sdir, fonts, family=mono, weight=500, size_px=15,
                              color=INK_MUTED, x=430, y=956, visible=(48, 131), tracking_em=0.04, z=10,
                              enter_y_offset=0.0, enter_frames=10, exit_frames=8),
        _sprite_el("s4_badge", "assets/s4_badge.png", 416, 48, 1502, 956, (54, 131),
                   role="secondary", z=10, enter_dy=14.0, enter_frames=10, exit_frames=8),
    ]
    status_el.tracks["x"] = Track(keys=[Keyframe(t=48, v=round(210.0 + status_el.canonical.width / 2, 2))])
    return _finalize_scene(Scene(id="s4", size=(WIDTH, HEIGHT), fps=30.0, frames=132, background=bg, elements=els))


def _build_s5(out_dir: Path, fonts: FontRegistry, sans: str, mono: str, accent: str, specs: list, brand: Brand) -> Scene:
    sdir = out_dir / "scenes" / "s5"
    assets = sdir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    specs.extend([
        (assets / "s5_rails.png", WIDTH, HEIGHT, _s5_rails_html(accent)),
        (assets / "s5_logo.png", 164, 164, _s5_logo_html(accent)),
    ])
    bg = Background(
        kind="gradient", value=CANVAS, confidence=1.0,
        gradient=Gradient(kind="linear", angle=180.0, stops=[
            GradientStop(offset=0.0, color=CANVAS),
            GradientStop(offset=1.0, color=SURFACE_1),
        ]),
    )
    els = [
        _sprite_el("s5_rails", "assets/s5_rails.png", WIDTH, HEIGHT, WIDTH / 2, HEIGHT / 2, (0, 131),
                   role="background", z=1, fade_in=False, fade_out=False),
        _sprite_el("s5_logo", "assets/s5_logo.png", 164, 164, 960, 390, (0, 131),
                   role="primary", label="logo", z=10, enter_scale=0.86, enter_frames=14, exit_frames=8),
        _text_el("s5_title", brand.name or "Keepframe", sdir, fonts, family=sans, weight=600, size_px=80,
                 color=INK, x=960, y=550, visible=(6, 131), tracking_em=-0.03, z=10,
                 enter_y_offset=24.0, enter_frames=12, exit_frames=8),
        _text_el("s5_tag", brand.tagline or "Reference in. Editable scene out.", sdir, fonts, family=sans, weight=400, size_px=30,
                 color=INK_MUTED, x=960, y=628, visible=(10, 131), tracking_em=0.0, z=10,
                 enter_y_offset=18.0, enter_frames=12, exit_frames=8),
        # Wave 2 closing bar (f44 -> 44 - 10 = 34f = 1.13s > 1.0s; 77f hold >= 2.5s)
        _text_el("s5_cta", "FLAT 2D & UI   ·   MEASURED IR   ·   MP4 · LOTTIE · AE", sdir, fonts,
                 family=mono, weight=500, size_px=19, color=accent, x=960, y=755, visible=(44, 131),
                 tracking_em=0.04, z=10, enter_y_offset=16.0, enter_frames=12, exit_frames=8),
    ]
    return _finalize_scene(Scene(id="s5", size=(WIDTH, HEIGHT), fps=30.0, frames=132, background=bg, elements=els))


def build_launch_project(
    out_root: Path,
    brand: Brand,
    *,
    ref_dna: StyleDNA | None = None,
    source_meta: dict[str, Any] | None = None,
) -> Project:
    """Build a 5-scene Keepframe Instrument SaaS launch video project under `out_root`."""
    out_root = Path(out_root)
    if (out_root / "project.json").exists():
        raise FileExistsError(out_root / "project.json")
    out_root.mkdir(parents=True, exist_ok=True)
    fonts = FontRegistry()
    sans, mono = _brand_fonts(brand, fonts)
    accent = _brand_accent(brand)

    css_fonts = "\n".join(filter(None, [
        _font_data_css(fonts, sans, "KF-Sans"),
        _font_data_css(fonts, mono, "KF-Mono"),
    ]))

    specs: list[tuple[Path, int, int, str]] = []
    s1 = _build_s1(out_root, fonts, sans, mono, accent, specs)
    s2 = _build_s2(out_root, fonts, sans, mono, accent, specs)
    s3 = _build_s3(out_root, fonts, sans, mono, accent, specs)
    s4 = _build_s4(out_root, fonts, sans, mono, accent, specs)
    s5 = _build_s5(out_root, fonts, sans, mono, accent, specs, brand)

    _render_html_sprites(specs, css_fonts)

    handoff_specs = [
        {"mode": "portal_zoom", "anchor": [0.8125, 0.8519], "target_anchor": [0.50, 0.48], "cursor": True},
        {"mode": "spatial_pan", "dir": "right", "anchor": [0.8677, 0.8389], "target_anchor": [0.1797, 0.5602], "cursor": True},
        {"mode": "portal_zoom", "anchor": [0.8203, 0.3935], "target_anchor": [0.3802, 0.4120], "cursor": True},
        {"mode": "portal_zoom", "anchor": [0.7823, 0.8852], "target_anchor": [0.50, 0.3611], "cursor": True},
    ]
    scenes: list[tuple[Scene, tuple[int, int], dict | None]] = []
    cursor = 0
    ordered = [s1, s2, s3, s4, s5]
    for i, sc in enumerate(ordered):
        start = cursor
        end = start + sc.frames - 1
        next_sc = ordered[i + 1] if i + 1 < len(ordered) else None
        tout = None
        if next_sc is not None:
            hspec = handoff_specs[i] if i < len(handoff_specs) else {}
            tout = {
                "from": sc.id,
                "to": next_sc.id,
                "frame": end + 1,
                "span": [end, end + 1],
                "transition": "transition",
                "score": 1.0,
                "flow_consistency": 1.0,
                **hspec,
            }
        scenes.append((sc, (start, end), tout))
        cursor = end + 1

    meta = {
        "brand_name": brand.name,
        "brand_url": brand.url,
        "generator": "scripts/build_studio_launch.py",
        "reference_scene_id": ref_dna.scene_id if ref_dna else None,
        **(source_meta or {}),
    }
    return init_project_scenes(out_root, meta, scenes, note="studio launch project")


__all__ = ["build_launch_project"]
