from __future__ import annotations
import base64
import html
import json
import math
import re
from pathlib import Path

from ..assets import validate_glb
from ..fonts.css import FontEmbedError, font_face_css, text_html, uploaded_font_issues
from ..fonts.registry import FontRegistry
from ..log import get, scrub_paths
from ..ir.gradient import gradient_at, gradient_css
from ..ir.schema import Element, Scene, UIComponent, UIModel
from ..ir.paths import scene_asset_path
from ..ir.tracks import eval_z, glyph_edges, perspective_px

log = get("keepframe.compose")
VENDOR = Path(__file__).parent / "vendor"
TEMPLATE = Path(__file__).parent / "template.html"


def _script_json(value: object) -> str:
    return (
        json.dumps(value, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _data_uri(path: Path, mime: str = "image/png") -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _ui_number(value: object, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _ui_color(value: object) -> str | None:
    text = str(value)
    return text if re.fullmatch(r"#[0-9a-fA-F]{3,8}", text) else None


def _ui_component(component: UIComponent, parent_bbox: tuple[float, float, float, float] | None = None) -> str:
    tag = {"nav": "nav", "card": "section", "button": "button", "list": "ul"}.get(component.kind, "div")
    x0, y0, x1, y1 = component.bbox
    if parent_bbox is None:
        left = top = 0.0
        position = "relative"
    else:
        left, top = x0 - parent_bbox[0], y0 - parent_bbox[1]
        position = "absolute"
    props = component.props
    styles = [
        f"position:{position}", f"left:{left:.4f}px", f"top:{top:.4f}px",
        f"width:{max(0.0, x1 - x0):.4f}px", f"height:{max(0.0, y1 - y0):.4f}px",
        f"border-radius:{max(0.0, _ui_number(props.get('radius'))):.4f}px",
    ]
    if color := _ui_color(props.get("background")):
        styles.append(f"background:{color}")
    if color := _ui_color(props.get("color")):
        styles.append(f"color:{color}")
    if font_size := _ui_number(props.get("font_size")):
        styles.append(f"font-size:{max(1.0, font_size):.4f}px")
    states = html.escape(json.dumps([state.model_dump(mode="json") for state in component.states], separators=(",", ":")), quote=True)
    attrs = (
        f'class="ui-component ui-{component.kind}" data-ui-id="{html.escape(component.id)}" '
        f'data-ui-states="{states}" style="{html.escape(";".join(styles), quote=True)}"'
    )
    text = f'<span class="ui-component__text">{html.escape(component.text or "")}</span>'
    children = "".join(_ui_component(child, component.bbox) for child in component.children)
    if tag == "button":
        return f'<button type="button" {attrs}>{text}{children}</button>'
    return f'<{tag} {attrs}>{text}{children}</{tag}>'


def _ui_html(model: UIModel | None, element_id: str) -> str:
    if model is None:
        return ""
    component = next((item for item in model.components if item.id == element_id), None)
    return _ui_component(component) if component is not None else ""


def _element_html(el: Element, scene_dir: Path, fps: float, ui: UIModel | None, fonts: FontRegistry | None = None,
                  attrs: str = "") -> str:
    c = el.canonical
    ax, ay = c.anchor
    style = (
        f"left:{-ax * c.width:.4f}px;top:{-ay * c.height:.4f}px;width:{c.width:.4f}px;height:{c.height:.4f}px;"
        f"transform-origin:{ax * 100:.4f}% {ay * 100:.4f}%;"
    )
    start = el.visible[0] / fps
    dur = (el.visible[1] - el.visible[0] + 1) / fps
    if el.kind == "3d" and c.model:
        model_path = scene_asset_path(scene_dir, c.model)
        validate_glb(model_path.read_bytes())
        inner = f'<canvas class="model-canvas" width="{max(1, round(c.width))}" height="{max(1, round(c.height))}" data-model="{_data_uri(model_path, "model/gltf-binary")}"></canvas>'
    elif el.kind == "ui":
        inner = _ui_html(ui, el.id)
    elif el.kind == "text" and c.text is not None and c.font is not None:
        f = c.font
        inner = _styled_text(c, scene_dir, fonts) or (
            f'<span style="font-family:{html.escape(f.family_guess)};font-weight:{f.weight};'
            f'font-size:{f.size_px}px;line-height:{c.height}px;color:{c.color or "#000"}">{html.escape(c.text)}</span>'
        )
    elif c.texture:
        inner = f'<img src="{_data_uri(scene_dir / c.texture)}" alt="{html.escape(el.id)}">'
        clip = _video_uri(scene_dir, c.video) if c.video else None
        if clip:   # a video sprite: frame f − start of its WebM (at its rate); the texture is its poster
            inner = (f'<video class="vid" muted playsinline preload="auto" data-start="{el.visible[0]}"{_rate(c.video_rate)} '
                     f'poster="{_data_uri(scene_dir / c.texture)}" src="{clip}"></video>')
    else:
        inner = ""
    # a per-glyph reveal: the template's mask stops sit at these integer px edges (numpy cuts its columns alike)
    glyphs = f' data-glyph-edges="{",".join(map(str, glyph_edges(c.glyphs, c.width)))}"' if c.glyphs else ""
    return (
        f'<div class="el" id="el-{html.escape(el.id)}" data-start="{start:.4f}" data-duration="{dur:.4f}" '
        f'data-track-index="{eval_z(el, 0)}"{glyphs}{attrs} style="{style}">{inner}</div>'
    )


def _rate(rate: float) -> str:
    """The data-rate attribute of a video layer that plays at `rate` (none at 1: today's markup)."""
    return "" if rate == 1.0 else f' data-rate="{float(rate)!r}"'


def _video_uri(scene_dir: Path, rel: str) -> str | None:
    """A scene's WebM as a data URI, None when the file is gone (the poster is drawn instead)."""
    try:
        return _data_uri(scene_asset_path(scene_dir, rel), "video/webm")
    except (OSError, ValueError) as e:   # fail soft: the poster
        log.warning("video asset %s not embedded (%s)", Path(rel).name, type(e).__name__)
        return None


def _styled_text(c, scene_dir: Path, fonts: FontRegistry | None) -> str | None:
    try:
        return text_html(c, registry=fonts, scene_dir=scene_dir)
    except Exception as e:   # fail soft: the legacy span still shows the text
        log.warning("styled text markup failed (%s); plain span", e)
        return None


def _fonts_block(scene: Scene, scene_dir: Path, fonts: FontRegistry, font_wait: float | None = None) -> str:
    try:
        css = font_face_css(scene, scene_dir, fonts, wait=font_wait, strict=font_wait is not None)
    except FontEmbedError:   # a final render never bakes a fallback font (R39)
        raise
    except Exception as e:   # fail soft: system fonts instead of the embedded faces
        log.warning("font embedding failed (%s)", scrub_paths(e))
        css = ""
    # Start every embedded face loading before the template awaits document.fonts.ready.
    return f"<style>\n{css}\n</style><script>for(const f of document.fonts)f.load();</script>" if css else ""


def _font_issues(scene: Scene, scene_dir: Path, fonts: FontRegistry, font_wait: float | None, warnings) -> None:
    """A final render stops on an uploaded family it would draw with a stand-in (R47); otherwise each issue is
    logged and reported through `warnings`."""
    try:
        issues = uploaded_font_issues(scene, scene_dir, fonts)
    except Exception as e:   # the check itself failing never blocks a preview; a final render stops
        log.warning("uploaded font check failed (%s)", scrub_paths(f"{type(e).__name__}: {e}"))
        if font_wait is not None:
            raise FontEmbedError("uploaded fonts could not be checked; nothing was rendered") from e
        return
    for issue in issues:
        if issue["kind"] == "font_substituted" and font_wait is not None:
            raise FontEmbedError(f"uploaded font {issue['family']} is not in this project any more (it would be drawn "
                                 f"with {issue['used']}); upload it again or choose another font. Nothing was rendered")
        log.warning("font issue %s", issue)
    if warnings is not None:
        warnings.extend(issues)


def compose(scene: Scene, scene_dir: Path, out_html: Path, *, fonts: FontRegistry | None = None,
            font_wait: float | None = None, warnings: list | None = None, timeline: str | None = None,
            header: str = "", attrs=None) -> Path:
    """`fonts`: the project's registry (uploads); bundled fonts only when None. `font_wait`: final renders wait this
    long (css.FINAL_WAIT_S) for every embedded face and raise css.FontEmbedError instead of falling back (also for an
    uploaded family that is gone); previews (None) wait css.SUBSET_WAIT_S and embed what is ready. `warnings`
    collects the uploaded-font issues (css.uploaded_font_issues) the composition was made with. A kf-script page
    (keepframe.kfscript) passes `timeline` (JS run on the state objects `S` instead of the per-track loop), `header`
    (an HTML comment) and `attrs(el) -> str` (extra .el attributes)."""
    scene_dir, out_html = Path(scene_dir), Path(out_html)
    fonts = fonts or FontRegistry()
    _font_issues(scene, scene_dir, fonts, font_wait, warnings)
    elements = "\n".join(_element_html(e, scene_dir, scene.fps, scene.ui, fonts, attrs(e) if attrs else "")
                         for e in scene.elements)
    clip = _video_uri(scene_dir, scene.background.value) if scene.background.kind == "video" else None
    if clip:   # under every layer; the stage keeps the poster behind it
        elements = (f'<video class="bg-video" muted playsinline preload="auto" data-start="0"{_rate(scene.background.video_rate)} '
                    f'src="{clip}"></video>\n') + elements
    scene_json = _script_json(scene.model_dump(by_alias=True))
    page = TEMPLATE.read_text(encoding="utf-8")   # template.html is UTF-8; cp949 machines otherwise fail
    bgd = scene.background
    if bgd.kind == "gradient":
        bg = gradient_css(gradient_at(bgd, 0), *scene.size)
    elif bgd.kind == "image" or (bgd.kind == "video" and bgd.poster):
        bg = f'#000 url("{_data_uri(scene_asset_path(scene_dir, bgd.value if bgd.kind == "image" else bgd.poster))}") 0 0/100% 100% no-repeat'
    else:
        bg = bgd.value if bgd.kind == "color" else "#000"
    # a tilted 2D element (the template's `tilt`) needs the stage perspective; without one the stage CSS is unchanged
    tilted = any((e.pending_asset or e.kind) != "3d" and ("rx" in e.tracks or "ry" in e.tracks) for e in scene.elements)
    for k, v in {
        # first: HEADER and TIMELINE are ours; later values (elements, scene JSON) carry observed text
        "{{HEADER}}": header,
        "{{EXPLICIT}}": "true" if timeline is not None else "false",
        "{{TIMELINE}}": timeline or "",
        "{{ID}}": html.escape(scene.id),
        "{{WIDTH}}": str(scene.size[0]),
        "{{HEIGHT}}": str(scene.size[1]),
        "{{BG}}": bg,
        "{{PERSPECTIVE}}": f"perspective:{perspective_px(scene.size):.4f}px;" if tilted else "",
        "{{PAGEBG}}": bgd.value if bgd.kind == "color" else "#000",
        "{{GSAP_JS}}": (VENDOR / "gsap.min.js").read_text(encoding="utf-8"),
        "{{CUSTOMEASE_JS}}": (VENDOR / "CustomEase.min.js").read_text(encoding="utf-8"),
        "{{THREE_JS}}": (VENDOR / "three-0.128.0.min.js").read_text(encoding="utf-8"),
        "{{GLTFLOADER_JS}}": (VENDOR / "GLTFLoader-0.128.0.js").read_text(encoding="utf-8"),
        "{{FONTS}}": _fonts_block(scene, scene_dir, fonts, font_wait),
        "{{ELEMENTS}}": elements,
        "{{SCENE_JSON}}": scene_json,
    }.items():
        page = page.replace(k, v)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(page, encoding="utf-8")
    return out_html
