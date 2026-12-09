from __future__ import annotations

import functools
import http.server
import json
import threading
from pathlib import Path

import pytest

from keepframe.launch.ingest import FIELDS, SOURCE_FIELDS, _ui_metrics, ingest

DATA = Path(__file__).parent / "data" / "launch_site"
HEX = r"^#[0-9a-f]{6}$"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # Chromium's socket pool resets 1.0 connections between contexts

    def log_message(self, *args):  # keep pytest output clean
        pass


def _serve(directory: Path):
    handler = functools.partial(_Quiet, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _shot(directory: Path) -> None:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (1000, 600), "#eef1f7")
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, 0, 1000, 56), fill="#ffffff")
    draw.rectangle((24, 18, 120, 38), fill="#ff5a1f")
    for x in (400, 470, 540):
        draw.rectangle((x, 22, x + 46, 34), fill="#c7cdd9")
    draw.rectangle((24, 76, 240, 560), fill="#ffffff")
    for row in range(9):  # sidebar items, each with an icon and a label
        y = 96 + row * 40
        draw.rectangle((40, y, 56, y + 16), fill="#aab2c0")
        draw.rectangle((66, y + 4, 66 + 90 - row * 4, y + 12), fill="#c7cdd9")
    draw.rectangle((260, 76, 700, 340), fill="#ffffff")
    for gx in range(4):  # chart gridlines + bars
        x = 280 + gx * 100
        draw.line((x, 100, x, 320), fill="#e2e6ee")
        draw.rectangle((x + 20, 300 - gx * 45, x + 60, 320), fill="#ff5a1f")
    draw.line((280, 320, 680, 320), fill="#c7cdd9")
    draw.rectangle((260, 360, 700, 560), fill="#ffffff")
    for row in range(5):  # table rows
        y = 380 + row * 34
        for col, x in enumerate((280, 400, 520, 620)):
            draw.rectangle((x, y, x + (60 if col else 90), y + 10), fill="#c7cdd9")
    draw.rectangle((720, 76, 976, 260), fill="#ffffff")
    draw.rectangle((736, 96, 900, 108), fill="#c7cdd9")
    draw.rectangle((736, 120, 960, 240), fill="#f5f7fb")
    for k in range(4):
        draw.rectangle((736, 132 + k * 26, 736 + 120 + k * 20, 142 + k * 26), fill="#d9dee8")
    draw.rectangle((720, 280, 976, 560), fill="#ffffff")
    draw.rectangle((736, 300, 860, 312), fill="#c7cdd9")
    for k in range(5):
        draw.rectangle((736, 330 + k * 40, 960 - k * 22, 360 + k * 40), fill="#f0f2f7")
        draw.rectangle((746, 340 + k * 40, 820 - k * 8, 350 + k * 40), fill="#c7cdd9")
    im.save(directory / "shot.png")


def _photo(directory: Path) -> None:
    import random

    from PIL import Image, ImageDraw, ImageFilter

    rng = random.Random(7)
    im = Image.new("RGB", (880, 520))
    draw = ImageDraw.Draw(im)
    for y in range(520):  # sky-to-ground gradient
        t = y / 519
        draw.line((0, y, 879, y),
                  fill=(int(70 + 170 * t), int(140 + 90 * t), int(210 - 120 * t)))
    draw.ellipse((620, 60, 740, 180), fill=(250, 220, 130))
    draw.polygon([(0, 360), (220, 280), (440, 350), (660, 300), (879, 380), (879, 519), (0, 519)],
                 fill=(90, 140, 90))
    draw.polygon([(0, 430), (300, 380), (560, 440), (879, 400), (879, 519), (0, 519)],
                 fill=(60, 110, 70))
    for _ in range(2500):  # foliage/sky speckle, softened by the blur below
        x, y = rng.randrange(880), rng.randrange(520)
        fill = (rng.randrange(40, 200), rng.randrange(80, 220), rng.randrange(40, 180))
        draw.ellipse((x, y, x + rng.randrange(2, 7), y + rng.randrange(2, 7)), fill=fill)
    im.filter(ImageFilter.GaussianBlur(2)).save(directory / "photo.png")


def _rgba(hexcol, default=(0, 0, 0, 255)):
    if not hexcol or not str(hexcol).startswith("#"):
        return default
    h = str(hexcol)[1:]
    if len(h) == 6:
        h += "ff"
    if len(h) != 8:
        return default
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4, 6))


def _font(size: int, bold: bool = False):
    from PIL import ImageFont

    for name in (("arialbd.ttf", "arial.ttf") if bold else ("arial.ttf",)):
        try:
            return ImageFont.truetype(name, max(1, int(size)))
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=max(1, int(size)))
    except TypeError:
        return ImageFont.load_default()


def _render_static(spec: dict, base: Path):
    """Static renderer for a ui.json spec: absolute boxes in node order, PIL only."""
    from PIL import Image, ImageDraw

    w, h = spec["src"]["w"], spec["src"]["h"]
    im = Image.new("RGBA", (w, h), _rgba(spec.get("bg"), (255, 255, 255, 255)))
    if im.getpixel((0, 0))[3] < 255:  # translucent bg composites over white
        flat = Image.new("RGBA", (w, h), (255, 255, 255, 255))
        flat.alpha_composite(im)
        im = flat
    draw = ImageDraw.Draw(im)  # measuring only; painting goes through overlays

    def paint(fn):
        # Pillow's ImageDraw replaces pixels; composite a per-node overlay so
        # translucent fills (e.g. #ffffff1a) blend over what is already drawn.
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        fn(ImageDraw.Draw(overlay))
        im.alpha_composite(overlay)

    for node in spec["nodes"]:
        x, y, bw, bh = node["box"]
        x1, y1 = x + bw, y + bh
        rad = min(int(node.get("radius") or 0), bw // 2, bh // 2)
        fill = _rgba(node.get("fill")) if node.get("fill") else None
        if fill is not None and fill[3] == 0:
            fill = None
        if node["type"] == "panel" and node.get("shadow"):
            paint(lambda d: d.rounded_rectangle([x + 3, y + 5, x1 + 3, y1 + 5], radius=rad,
                                                fill=(0, 0, 0, 60)))
        if node["type"] in ("panel", "input", "button") and (fill is not None or node.get("border")):
            outline = _rgba(node.get("border")) if node.get("border") else None
            paint(lambda d: d.rounded_rectangle([x, y, x1 - 1, y1 - 1], radius=rad, fill=fill,
                                                outline=outline, width=2 if outline else 1))
        if node["type"] in ("image", "icon") and node.get("crop"):
            crop_path = base / node["crop"]
            if crop_path.exists():
                crop = Image.open(crop_path).convert("RGBA").resize((max(1, bw), max(1, bh)))
                if rad >= min(bw, bh) // 2 and rad > 0:
                    mask = Image.new("L", (bw, bh), 0)
                    ImageDraw.Draw(mask).ellipse([0, 0, bw - 1, bh - 1], fill=255)
                    im.paste(crop, (x, y), mask)
                else:
                    im.paste(crop, (x, y))
                continue
        if node["type"] == "text" or (node["type"] in ("input", "button") and node.get("text") or node.get("placeholder")):
            label = node.get("text") or node.get("placeholder") or ""
            if node["type"] == "input" and not node.get("text"):
                label = node.get("placeholder") or ""
            if not label:
                continue
            size = int(node.get("size") or 13)
            font = _font(size, int(node.get("weight") or 400) >= 600)
            color = _rgba(node.get("color"), (120, 120, 120, 255) if node["type"] == "input" else (0, 0, 0, 255))
            while label and draw.textlength(label, font=font) > bw * 1.2 and len(label) > 1:
                label = label[:-2].rstrip() + "…"
            tw = draw.textlength(label, font=font)
            align = node.get("align") or ("center" if node["type"] == "button" else "left")
            if node["type"] == "button":
                tx = x + max(0, (bw - tw) / 2)
                ty = y + max(0, (bh - size) / 2)
            elif align == "right":
                tx, ty = x + max(0, bw - tw), y
            elif align == "center":
                tx, ty = x + max(0, (bw - tw) / 2), y
            else:
                tx, ty = x + (8 if node["type"] == "input" else 0), y
            paint(lambda d: d.text((tx, ty), label, font=font, fill=color, anchor="la"))
    return im.convert("RGB")


def _mean_l1(rendered, reference: Path) -> float:
    import numpy as np
    from PIL import Image

    ref = Image.open(reference).convert("RGB")
    if ref.size != rendered.size:
        ref = ref.resize(rendered.size)
    a = np.asarray(rendered, dtype=np.float32)
    b = np.asarray(ref, dtype=np.float32)
    return float(abs(a - b).mean() / 255.0)


@pytest.mark.browser
def test_ingest_local_site(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text((DATA / "index.html").read_text(encoding="utf-8"), encoding="utf-8")
    _shot(site)
    server, base = _serve(site)
    try:
        out = tmp_path / "out"
        product = ingest(base + "/index.html", "", out, timeout_s=20)
    finally:
        server.shutdown()
        server.server_close()

    assert set(product) == set(FIELDS)
    assert (out / "product.json").exists()
    assert json.loads((out / "product.json").read_text(encoding="utf-8")) == product
    assert set(product["source"]) == set(SOURCE_FIELDS)

    # text
    assert product["name"] == "Acme"
    assert product["headline"] == "Ship your product video in minutes"
    assert product["subheadline"].startswith("Acme turns your product page")
    assert product["description"].startswith("Acme turns your product page")
    assert product["cta"] == "Start free"
    assert [f["title"] for f in product["features"]] == ["Instant storyboard", "Real product UI",
                                                         "Sound design included"]
    assert product["source"]["headline"] == "dom"
    assert product["source"]["description"] == "meta"

    # colours: the CTA is painted with var(--brand-primary)
    assert product["colors"]["primary"] == "#ff5a1f"
    assert product["colors"]["background"] == "#fbfbfd"
    assert product["colors"]["text"] == "#111318"
    assert product["source"]["colors"] == "css"
    assert len(product["palette"]) == 6 and all(p.startswith("#") and len(p) == 7 for p in product["palette"])
    orange = [p for p in product["palette"] if int(p[1:3], 16) > 200 and int(p[3:5], 16) < 140]
    assert orange, product["palette"]  # k-means averages the CTA: near #ff5a1f, not exact

    # fonts
    assert product["fonts"]["heading"] == "Inter Display"
    assert product["fonts"]["body"] == "Inter"

    # logo: the inline svg in the header
    assert product["logo"] == "assets/logo.png"
    assert (out / product["logo"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert (out / product["logo"]).stat().st_size > 100

    # screenshots
    kinds = [s["kind"] for s in product["screenshots"]]
    assert kinds[0] == "hero" and "full" in kinds and "mobile" in kinds
    assert kinds.count("ui") >= 1
    for shot in product["screenshots"]:
        path = out / shot["path"]
        assert path.exists() and shot["w"] > 0 and shot["h"] > 0
    hero = next(s for s in product["screenshots"] if s["kind"] == "hero")
    assert (hero["w"], hero["h"]) == (1920, 1080)
    mobile = next(s for s in product["screenshots"] if s["kind"] == "mobile")
    assert (mobile["w"], mobile["h"]) == (780, 1688)
    ui = [s for s in product["screenshots"] if s["kind"] == "ui"]
    assert all(0.0 <= s["ui_score"] <= 1.0 for s in ui)
    # the fixture's only product UI is the 1000x600 dashboard <img>
    assert 900 <= ui[0]["w"] <= 1100 and 500 <= ui[0]["h"] <= 700
    assert 1.4 < ui[0]["w"] / ui[0]["h"] < 2.0
    assert ui[0]["ui_score"] > 0.2

    codes = [m["code"] for m in product["messages"]]
    assert "goto_failed" not in codes and "hero_failed" not in codes
    assert "cookie_dismiss_failed" not in codes


@pytest.mark.browser
def test_ui_screenshot_beats_photo(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "ui_photo.html").write_text((DATA / "ui_photo.html").read_text(encoding="utf-8"),
                                        encoding="utf-8")
    _shot(site)    # synthetic product UI: panels + text rows, 1000x600
    _photo(site)   # photo-like gradient landscape with speckle, 880x520

    ui_info = _ui_metrics((site / "shot.png").read_bytes())
    photo_info = _ui_metrics((site / "photo.png").read_bytes())
    assert ui_info["drop"] is None and ui_info["score"] > 0.5
    assert photo_info["score"] < ui_info["score"]

    server, base = _serve(site)
    try:
        out = tmp_path / "out"
        product = ingest(base + "/ui_photo.html", "", out, timeout_s=20)
    finally:
        server.shutdown()
        server.server_close()

    ui = [s for s in product["screenshots"] if s["kind"] == "ui"]
    assert len(ui) == 1, product["screenshots"]
    # the kept shot is the dashboard, not the 880x520 photo
    assert 900 <= ui[0]["w"] <= 1100 and 500 <= ui[0]["h"] <= 700
    assert not any(abs(s["w"] - 880) <= 20 and abs(s["h"] - 520) <= 20 for s in ui)
    assert 0.0 <= ui[0]["ui_score"] <= 1.0
    assert ui[0]["ui_score"] > photo_info["score"]
    assert abs(ui[0]["ui_score"] - ui_info["score"]) < 0.05
    assert "ui_dropped" in [m["code"] for m in product["messages"]]


@pytest.mark.browser
def test_dom_built_mockup_beats_marketing_text(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "dom_mockup.html").write_text((DATA / "dom_mockup.html").read_text(encoding="utf-8"),
                                          encoding="utf-8")
    server, base = _serve(site)
    try:
        out = tmp_path / "out"
        product = ingest(base + "/dom_mockup.html", "", out, timeout_s=20)
    finally:
        server.shutdown()
        server.server_close()

    ui = [s for s in product["screenshots"] if s["kind"] == "ui"]
    # the div-built app mockup is the only product UI; the bordered marketing text
    # column next to it (30+ descendants, 12px captions) is a text-only column.
    assert len(ui) == 1, product["screenshots"]
    shot = ui[0]
    assert shot["source"] == "dom"
    assert 860 <= shot["w"] <= 900 and 520 <= shot["h"] <= 560
    assert shot["ui_score"] > 0.2

    # the DOM shot also emits a ui.json spec (keepframe.ui/1, source dom)
    assert shot.get("spec") == "assets/ui_1.json", shot
    spec = json.loads((out / shot["spec"]).read_text(encoding="utf-8"))
    assert spec["schema"] == "keepframe.ui/1"
    assert spec["src"]["source"] == "dom" and spec["src"]["path"] == shot["path"]
    assert (spec["src"]["w"], spec["src"]["h"]) == (shot["w"], shot["h"])
    assert 0 < len(spec["nodes"]) <= 600
    ids = [n["id"] for n in spec["nodes"]]
    assert len(ids) == len(set(ids))
    for n in spec["nodes"]:
        assert n["parent"] is None or n["parent"] in ids
    texts = {n["text"] for n in spec["nodes"] if n["type"] == "text"}
    # the mockup's table cells are real text nodes in the spec
    assert {"Issue", "Owner", "Status", "Sidebar collapses on narrow screens",
            "Keyboard shortcuts for the board", "Dark mode audit", "ana", "rui"} <= texts, texts
    # and the sidebar is a panel with its own fill
    assert any(n["type"] == "panel" and n["box"][0] <= 2 and 225 <= n["box"][2] <= 240
               and n["box"][3] > 400 and n.get("fill") == "#f7f8fb" for n in spec["nodes"]), spec["nodes"][:5]
    assert any(g["type"] == "row" for g in spec["groups"])
    assert any(g["type"] == "list" for g in spec["groups"])
    focus = next((g for g in spec["groups"] if g["id"] == spec.get("focus")), None)
    assert focus is not None and focus["type"] == "row"

    # fidelity: the static render of the spec reproduces the element screenshot
    rendered = _render_static(spec, out)
    l1 = _mean_l1(rendered, out / shot["path"])
    assert l1 < 0.12, f"static render L1={l1:.4f}"


@pytest.mark.browser
def test_logo_wall_below_header_never_wins(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "wall.html").write_text((DATA / "wall.html").read_text(encoding="utf-8"), encoding="utf-8")
    from PIL import Image

    Image.new("RGB", (180, 180), "#22aa55").save(site / "touch.png")
    server, base = _serve(site)
    try:
        out = tmp_path / "out"
        product = ingest(base + "/wall.html", "", out, timeout_s=20)
    finally:
        server.shutdown()
        server.server_close()

    # header has no logo element, so the apple-touch-icon wins - never the customer logo wall
    assert product["logo"] == "assets/logo.png"
    with Image.open(out / product["logo"]) as im:
        assert im.size == (180, 180)
    assert "logo_missing" not in [m["code"] for m in product["messages"]]


def test_prompt_only(tmp_path):
    out = tmp_path / "out"
    product = ingest(None, "Linear\nPlan and build products\nA fast, focused tool for product teams.",
                     out)

    assert set(product) == set(FIELDS)
    assert product["name"] == "Linear"
    assert product["headline"] == "Plan and build products"
    assert product["description"] == "Plan and build products A fast, focused tool for product teams."
    for field in ("name", "headline", "description"):
        assert product["source"][field] == "prompt"
    assert product["features"] == [] and product["screenshots"] == []
    assert product["logo"] is None and product["palette"] == []
    assert product["url"] is None
    assert (out / "product.json").exists()
    assert "prompt_only" in [m["code"] for m in product["messages"]]


@pytest.mark.browser
def test_unreachable_url_falls_back_to_prompt(tmp_path):
    product = ingest("http://127.0.0.1:9/", "Fallback Co\nWe still ship a video.", tmp_path / "out",
                     timeout_s=8)

    assert product["name"] == "Fallback Co"
    assert product["source"]["name"] == "prompt"
    assert "goto_failed" in [m["code"] for m in product["messages"]]
    assert (tmp_path / "out" / "product.json").exists()
