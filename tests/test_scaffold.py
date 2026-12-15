import importlib, importlib.metadata, pathlib

def test_package_imports():
    assert importlib.import_module("keepframe").__version__ == importlib.metadata.version("keepframe")

def test_vendor_js_present():
    v = pathlib.Path("keepframe/compose/vendor")
    assert (v / "gsap.min.js").stat().st_size > 50_000
    assert (v / "CustomEase.min.js").stat().st_size > 5_000

