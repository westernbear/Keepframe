
import os
import time

import pytest


@pytest.fixture
def tmp_scene_dir(tmp_path_factory):
    """A fresh dir under pytest's basetemp, which pytest prunes (mkdtemp in /tmp leaked ~255 MB a session)."""
    return tmp_path_factory.mktemp("scene")


def _reset_tolerant_urlopen(request, *args, **kwargs):
    """Windows flake mitigation (see docs/qa/create/README.md): localhost requests to the
    in-process test servers intermittently die with ConnectionResetError under load (burst
    traffic, ephemeral-port churn under xdist, AV interference). The server logs no error —
    the reset happens before/without a handler response. ONLY idempotent reads (GET/HEAD) are
    retried, so a reset can never replay a state-changing request (review #22); tests that
    monkeypatch urlopen themselves run after this and are unaffected."""
    import urllib.request

    has_data = (bool(args) and args[0] is not None) or (kwargs.get("data") is not None)
    method = "GET" if isinstance(request, str) else request.get_method()
    if has_data or method not in ("GET", "HEAD"):
        return urllib.request._original_urlopen(request, *args, **kwargs)
    for attempt in range(3):
        try:
            return urllib.request._original_urlopen(request, *args, **kwargs)
        except ConnectionResetError:
            if attempt == 2:
                raise
            time.sleep(0.05 * (attempt + 1))


if not hasattr(__import__("urllib.request", fromlist=["_original_urlopen"]), "_original_urlopen"):
    import urllib.request
    urllib.request._original_urlopen = urllib.request.urlopen
    urllib.request.urlopen = _reset_tolerant_urlopen


@pytest.fixture(autouse=True, scope="session")
def _font_subset_cache(tmp_path_factory):
    """Font subsets go to a session tmp dir, never ~/.cache."""
    import os
    old = os.environ.get("KEEPFRAME_FONT_CACHE")
    os.environ["KEEPFRAME_FONT_CACHE"] = str(tmp_path_factory.mktemp("font-subsets"))
    yield
    if old is None:
        os.environ.pop("KEEPFRAME_FONT_CACHE", None)
    else:
        os.environ["KEEPFRAME_FONT_CACHE"] = old


def pytest_collection_modifyitems(items):
    """Perf budgets measure wall clock; under xdist the machine load, not the code, decides.
    They still run (and must pass) in serial runs and in CI's serial subset."""
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return
    skip = pytest.mark.skip(reason="perf budget is load-sensitive under xdist; run serially")
    for item in items:
        if "perf" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def ocr_shape_project(tmp_path, monkeypatch):
    """A tiny OCR-shaped project (text/shape/object tracks) built by the shared helper."""
    from tests.support import make_ocr_shape_project

    return make_ocr_shape_project(tmp_path, monkeypatch)
