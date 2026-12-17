"""Keep frame capture strict while recovering from one Chromium compositor error."""

from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from playwright.sync_api import Error

from keepframe.launch import render as launch_render


_CAPTURE_ERROR = "Page.screenshot: Protocol error (Page.captureScreenshot): Unable to capture screenshot"


class _Page:
    def __init__(self, captures):
        self.captures = iter(captures)
        self.events = []

    def evaluate(self, script, frame):
        assert script == "f => window.__seek(f)"
        self.events.append(("seek", frame))

    def screenshot(self, *, type, quality, clip, animations):
        assert (type, quality, animations) == ("jpeg", 95, "disabled")
        assert clip == {"x": 0, "y": 0, "width": 8, "height": 6}
        self.events.append("capture")
        result = next(self.captures)
        if isinstance(result, Exception):
            raise result
        return result


def test_retries_only_the_same_fractional_frame(monkeypatch):
    original = np.full((6, 8, 3), 127, dtype=np.uint8)
    ok, jpg = cv2.imencode(".jpg", original)
    assert ok
    page = _Page([Error(f"{_CAPTURE_ERROR}\nCall log:\n  - fonts loaded\n"), jpg.tobytes()])
    monkeypatch.setattr(launch_render, "time", SimpleNamespace(sleep=lambda secs: page.events.append(("wait", secs))))

    actual = launch_render._grab(page, 3.25, (8, 6))

    np.testing.assert_array_equal(actual, original)
    assert page.events == [("seek", 3.25), "capture", ("wait", .05), ("seek", 3.25), "capture"]


def test_persistent_capture_failure_is_bounded_and_raised(monkeypatch):
    attempts = [Error(_CAPTURE_ERROR) for _ in range(3)]
    page = _Page(attempts)
    waits = []
    monkeypatch.setattr(launch_render, "time", SimpleNamespace(sleep=waits.append))

    with pytest.raises(Error) as raised:
        launch_render._grab(page, 3.25, (8, 6))

    assert raised.value is attempts[-1]
    assert page.events == [("seek", 3.25), "capture"] * 3
    assert waits == [.05, .10]


@pytest.mark.parametrize("error", [
    Error("Page.screenshot: Protocol error (Page.captureScreenshot): Not supported"),
    Error(f"Page.screenshot: Target closed\nCall log:\n  - {_CAPTURE_ERROR}"),
    RuntimeError(_CAPTURE_ERROR),
])
def test_non_transient_capture_failure_is_raised_without_retry(error):
    page = _Page([error])

    with pytest.raises(type(error)) as raised:
        launch_render._grab(page, 3.25, (8, 6))

    assert raised.value is error
    assert page.events == [("seek", 3.25), "capture"]


def test_seek_failure_is_not_treated_as_a_capture_failure():
    class BrokenSeekPage(_Page):
        def evaluate(self, script, frame):
            super().evaluate(script, frame)
            raise error

    error = Error(_CAPTURE_ERROR)
    page = BrokenSeekPage([])

    with pytest.raises(Error) as raised:
        launch_render._grab(page, 3.25, (8, 6))

    assert raised.value is error
    assert page.events == [("seek", 3.25)]


@pytest.mark.parametrize(("explicit", "cap", "expected"), [
    (None, None, 8),
    (12, None, 12),
    (0, None, 8),
    (None, "2", 2),
    (None, "64", 8),
    (6, "2", 2),
    (1, "2", 1),
])
def test_render_worker_cap_bounds_default_and_explicit_counts(monkeypatch, tmp_path, explicit, cap, expected):
    chunks = []

    class InlinePool:
        def __init__(self, workers):
            assert workers == expected

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def map(self, worker, jobs):
            assert worker is launch_render._worker
            for job in jobs:
                chunks.append(job["frames"])
                yield {"frames": len(job["frames"]), "samples": len(job["frames"]), "blurred": 0}

    monkeypatch.setattr(launch_render, "ProcessPoolExecutor", InlinePool)
    monkeypatch.setattr(launch_render, "probe", lambda *args: {"events": [], "messages": [], "product_motion": []})
    monkeypatch.setattr(launch_render.os, "cpu_count", lambda: 32)
    if cap is None:
        monkeypatch.delenv("KEEPFRAME_RENDER_WORKERS", raising=False)
    else:
        monkeypatch.setenv("KEEPFRAME_RENDER_WORKERS", cap)

    result = launch_render.render(tmp_path / "index.html", (8, 6), 24, 1, tmp_path, workers=explicit, samples=1)

    assert result["stats"]["workers"] == expected
    assert result["stats"]["frames"] == 24
    assert sorted(frame for chunk in chunks for frame in chunk) == list(range(24))


@pytest.mark.parametrize("value", ["", "0", "-2", "auto", "1.5", "1_000"])
def test_invalid_worker_cap_leaves_existing_frames_untouched(monkeypatch, tmp_path, value):
    frames = tmp_path / "frames"
    frames.mkdir()
    existing_frame = frames / "f_00000.png"
    existing_frame.write_bytes(b"a previous render")

    def must_not_probe(*args):
        pytest.fail("a malformed cap must fail before attempting to start Chromium")

    monkeypatch.setattr(launch_render, "probe", must_not_probe)
    monkeypatch.setenv("KEEPFRAME_RENDER_WORKERS", value)

    with pytest.raises(ValueError, match="KEEPFRAME_RENDER_WORKERS must be a positive integer"):
        launch_render.render(tmp_path / "index.html", (8, 6), 24, 1, tmp_path)

    assert existing_frame.read_bytes() == b"a previous render"
