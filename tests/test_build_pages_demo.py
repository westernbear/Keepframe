import json

from keepframe.web.demo import DEMO_FRAMES, DEMO_SCENE
from scripts.build_pages_demo import build_demo_site


def test_build_pages_demo_exports_review_assets(tmp_path):
    out = build_demo_site(tmp_path / "site")
    data = out / "demo-data"

    state = json.loads((data / "state.json").read_text(encoding="utf-8"))
    assert state["scene"]["id"] == DEMO_SCENE
    assert state["scene"]["frames"] == DEMO_FRAMES
    assert state["analysis"] is not None
    assert state["scene"]["constraints"]

    for f in range(DEMO_FRAMES):
        overlay = json.loads((data / f"overlay-{f}.json").read_text(encoding="utf-8"))
        assert overlay["frame"] == f
        assert overlay["scene"] == DEMO_SCENE
        png = (data / f"frame-{f}.png").read_bytes()
        assert png.startswith(b"\x89PNG\r\n\x1a\n")

    for asset in ("logo.png", "icon.png", "social-preview.png"):
        assert (out / asset).is_file() and (out / asset).stat().st_size > 100

    demos_html = (out / "demos" / "index.html").read_text(encoding="utf-8")
    for fname in (
        "demo-cloudpulse-ko.mp4",
        "demo-vectorforge-en.mp4",
        "demo-cloudpulse-dark-ko.mp4",
        "demo-vectorforge-loom-en.mp4",
        "demo-cloudpulse-1x1-ko.mp4",
        "demo-vectorforge-9x16-en.mp4",
        "keepframe-launch.mp4",
        "keepframe-launch-studio.mp4",
    ):
        assert (out / "demos" / fname).is_file() and (out / "demos" / fname).stat().st_size > 1000
        assert fname in demos_html
    assert "<video controls" in demos_html
