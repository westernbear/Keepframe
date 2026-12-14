from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from keepframe.ir.colour import delta_e, hex_to_rgb8, srgb8_to_lab
from keepframe.launch import uirecreate as ur


# --------------------------------------------------------------------- helpers

def _font(size: int) -> ImageFont.ImageFont:
    for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _de(a: str, b: str) -> float:
    la = srgb8_to_lab(np.array(hex_to_rgb8(a), np.uint8).reshape(1, 1, 3))
    lb = srgb8_to_lab(np.array(hex_to_rgb8(b), np.uint8).reshape(1, 1, 3))
    return float(delta_e(la, lb)[0, 0])


def _synthetic() -> tuple[Image.Image, list[tuple[str, tuple[int, int, int, int], float]]]:
    """A small product UI: window, search input, a 5-row list with icons, a button."""
    W, H = 640, 420
    im = Image.new("RGB", (W, H), "#f2f3f7")
    d = ImageDraw.Draw(im)
    small, big = _font(13), _font(16)
    d.rectangle((16, 12, 623, 407), fill="#ffffff", outline="#d9dde6")
    d.rectangle((32, 28, 607, 71), fill="#e3e9f4", outline="#cfd6e4")
    d.text((48, 42), "Search entries...", font=small, fill="#5f6673")
    d.rectangle((32, 84, 607, 319), fill="#ffffff")
    for i in range(5):
        y = 96 + i * 44
        d.rectangle((46, y, 61, y + 15), fill="#7c5cff")
        d.text((76, y + 1), f"Entry {i + 1}", font=small, fill="#23262d")
        d.text((500, y + 1), "Command", font=small, fill="#8a8f99")
    d.rectangle((32, 336, 147, 371), fill="#3b6ef5")
    d.text((62, 346), "Open", font=big, fill="#ffffff")
    d.rectangle((160, 336, 279, 371), fill="#e8ebf2")
    d.text((190, 346), "Cancel", font=big, fill="#4a4f59")
    boxes = [("Search entries...", (48, 42, 160, 56), 0.98)]
    for i in range(5):
        y = 96 + i * 44
        boxes += [(f"Entry {i + 1}", (76, y + 1, 138, y + 15), 0.97),
                  ("Command", (500, y + 1, 558, y + 15), 0.96)]
    boxes += [("Open", (62, 346, 100, 362), 0.99), ("Cancel", (190, 346, 240, 362), 0.98)]
    return im, boxes


class FakeOcr:
    def __init__(self, boxes):
        self.boxes = boxes
        self.calls = 0

    def __call__(self, rgb):
        self.calls += 1
        return list(self.boxes)


@pytest.fixture
def synth(tmp_path):
    im, boxes = _synthetic()
    png = tmp_path / "ui.png"
    im.save(png)
    return png, boxes, tmp_path


def _by_type(ui, kind):
    return [n for n in ui["nodes"] if n["type"] == kind]


# ----------------------------------------------------------------- unit pieces

def test_merge_ocr_joins_one_line_and_keeps_columns():
    boxes = [("Hello", (10, 10, 60, 22), 0.9), ("world", (62, 10, 110, 22), 0.9),
             ("Right", (300, 10, 340, 22), 0.9), ("Next", (10, 40, 50, 52), 0.9)]
    lines = ur._merge_ocr(boxes)
    assert [ln["text"] for ln in lines] == ["Hello world", "Right", "Next"]
    assert lines[0]["box"] == (10, 10, 110, 22)


def test_merge_ocr_no_space_for_cjk():
    lines = ur._merge_ocr([("你好", (0, 0, 20, 14), 0.9), ("世界", (21, 0, 41, 14), 0.9)])
    assert lines[0]["text"] == "你好世界"


def test_size_from_ink_uses_the_glyphs_present():
    # the same ink height is a smaller em when the line has a descender
    with_desc = ur._size_from_ink(13, "Meeting")
    no_desc = ur._size_from_ink(13, "Command")
    assert with_desc < no_desc
    x_height = ur._size_from_ink(13, "soon")
    assert x_height > no_desc
    assert all(8 <= v <= 24 for v in (with_desc, no_desc, x_height))


def test_hex_and_box_helpers():
    assert ur._hex((255, 0, 128)) == "#ff0080"
    assert ur._box(10, 20, 30, 50) == [10, 20, 20, 30]
    assert ur._union([[0, 0, 10, 10], [5, 5, 10, 10]]) == [0, 0, 15, 15]


def test_clean_drops_private_and_keeps_text():
    node = {"id": "t1", "type": "text", "box": [0, 0, 10, 10], "text": "hi", "role": "title",
            "_color": np.zeros(3), "radius": 0, "border": None}
    out = ur._clean(node)
    assert out == {"id": "t1", "type": "text", "box": [0, 0, 10, 10], "text": "hi"}


def test_recreate_fails_soft_on_unreadable_capture(tmp_path):
    bad = tmp_path / "not-an-image.png"
    bad.write_bytes(b"nope")
    ui = ur.recreate(bad, tmp_path / "ui.json", tmp_path / "assets")
    assert ui["schema"] == "keepframe.ui/1"
    assert ui["nodes"] == []
    assert json.loads((tmp_path / "ui.json").read_text(encoding="utf-8"))["nodes"] == []


# ------------------------------------------------------------ structural test

def test_recreate_synthetic_ui(synth):
    png, boxes, tmp = synth
    ui = ur.recreate(png, tmp / "out" / "ui.json", tmp / "out" / "assets",
                     ocr=FakeOcr(boxes))
    assert ui["schema"] == "keepframe.ui/1"
    assert ui["src"]["w"] == 640 and ui["src"]["h"] == 420
    assert ui["font"]["family"] == "Inter"

    texts = _by_type(ui, "text")
    strings = {t["text"] for t in texts}
    assert {"Entry 1", "Entry 2", "Entry 3", "Entry 4", "Entry 5"} <= strings
    assert "Search entries..." not in strings

    inputs = _by_type(ui, "input")
    assert inputs and any(i.get("placeholder") == "Search entries..." for i in inputs)
    search = inputs[0]
    assert abs(search["box"][0] - 32) <= 4 and abs(search["box"][1] - 28) <= 4
    assert abs(search["box"][2] - 576) <= 4 and abs(search["box"][3] - 44) <= 4
    assert _de(search["fill"], "#e3e9f4") <= 10

    buttons = _by_type(ui, "button")
    assert any(b.get("text") == "Open" for b in buttons)
    assert _de(next(b for b in buttons if b["text"] == "Open")["fill"], "#3b6ef5") <= 10

    assert len(_by_type(ui, "icon")) >= 5
    assert _by_type(ui, "panel")
    for p in _by_type(ui, "panel"):
        assert 0 <= p["box"][0] and 0 <= p["box"][1]
        assert p["box"][0] + p["box"][2] <= 640 and p["box"][1] + p["box"][3] <= 420

    lists = [g for g in ui["groups"] if g["type"] == "list"]
    assert lists, "a regular stack of rows is a list"
    assert max(len(g["members"]) for g in lists) >= 5
    assert ui["focus"] in {r for g in lists for r in g["members"]}

    on_disk = json.loads((tmp / "out" / "ui.json").read_text(encoding="utf-8"))
    assert on_disk["schema"] == "keepframe.ui/1"
    assert not any(k.startswith("_") for k in on_disk)
    assert on_disk["nodes"] == ui["nodes"]


def test_recreate_preserves_ocr_strings(synth):
    png, boxes, tmp = synth
    ui = ur.recreate(png, tmp / "ui.json", tmp / "assets", ocr=FakeOcr(boxes))
    read = [n.get("text") or n.get("placeholder") or "" for n in ui["nodes"]]
    expected = [b[0] for b in boxes]
    covered = sum(any(e == r or e in r for r in read) for e in expected)
    assert covered / len(expected) >= 0.9


# ------------------------------------------------------------------ rendering

def test_render_static_writes_html(synth):
    png, boxes, tmp = synth
    ui = ur.recreate(png, tmp / "ui.json", tmp / "assets", ocr=FakeOcr(boxes))
    out = ur.render_static(ui, tmp / "ui.html")
    doc = out.read_text(encoding="utf-8")
    assert out.is_file()
    assert "@font-face" in doc and "Inter.woff2" in doc
    assert "Entry 1" in doc
    assert 'position: absolute' in doc
    assert any(n["type"] == "icon" for n in ui["nodes"]) and "<img" in doc


def test_render_static_escapes_text(tmp_path):
    ui = {"schema": "keepframe.ui/1", "src": {"path": "x.png", "w": 100, "h": 50, "source": "image"},
          "bg": "#000000", "font": {"family": "Inter", "scale": 1.0},
          "nodes": [{"id": "t1", "type": "text", "box": [1, 2, 30, 10], "text": "<b>&x</b>",
                     "size": 10, "weight": 400, "color": "#ffffff", "align": "left"}],
          "groups": [], "focus": None}
    doc = ur.render_static(ui, tmp_path / "a.html").read_text(encoding="utf-8")
    assert "&lt;b&gt;&amp;x&lt;/b&gt;" in doc


@pytest.mark.browser
def test_fidelity_renders_and_measures(synth):
    png, boxes, tmp = synth
    ui = ur.recreate(png, tmp / "ui.json", tmp / "assets", ocr=FakeOcr(boxes))
    result = ur.fidelity(ui, png)
    assert result["l1"] is not None and result["l1"] <= 0.12
    assert result["regions_bad"] is not None
    assert result["sheet"] and Path(result["sheet"]).is_file()


# ------------------------------------------------------------------- real OCR

@pytest.mark.ocr
def test_recreate_reads_real_text(tmp_path):
    im, _ = _synthetic()
    png = tmp_path / "ui.png"
    im.save(png)
    ui = ur.recreate(png, tmp_path / "ui.json", tmp_path / "assets")
    read = " ".join(n["text"] for n in ui["nodes"] if n["type"] == "text").lower()
    wanted = ["entry 1", "entry 5", "command", "open", "cancel"]
    hit = sum(w in read for w in wanted)
    assert hit / len(wanted) >= 0.6
    assert any(n["type"] == "input" for n in ui["nodes"])
