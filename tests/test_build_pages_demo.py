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
