from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe import cli as cli_module
from keepframe.brand.schema import Brand, ColorEntry, LogoRef, save as save_brand
from keepframe.ir.schema import Background, Canonical, Element, Keyframe, Scene, Track
from keepframe.ir.store import load_scene, save_scene
from keepframe.ir.synth import make_reference_scene
from keepframe.polish.check import check_scene
from keepframe.polish.review import rubric_review
from keepframe.session.llm import AssistantReply

VALID = json.dumps({"readable": True, "composition": True, "style_match": False,
                    "motion_readable": True, "issues": ["style drifts"]})


class FakeLLM:
    """Queued contents in order (the last one repeats); records calls and messages."""

    def __init__(self, outputs: list[str], *, supports_vision: bool = True, raises: bool = False):
        self.outputs = outputs
        self.supports_vision = supports_vision
        self.raises = raises
        self.calls = 0
        self.messages_seen: list[list[dict]] = []

    def complete(self, messages, tools):
        self.calls += 1
        self.messages_seen.append(messages)
        if self.raises:
            raise RuntimeError("boom")
        return AssistantReply(content=self.outputs[min(self.calls - 1, len(self.outputs) - 1)])


def _reference(tmp_path: Path) -> tuple[Scene, Path]:
    root = tmp_path / "ref"
    scene = make_reference_scene(root, seed=7, n_titles=2)
    save_scene(scene, root / "scene.json")
    return scene, root


def test_rubric_review_success(tmp_path):
    scene, root = _reference(tmp_path)
    fake = FakeLLM([VALID])

    result = rubric_review(scene, root, fake)

    assert result is not None
    assert [result[k] for k in ("readable", "composition", "style_match", "motion_readable")] == \
        [True, True, False, True]
    assert result["issues"] == ["style drifts"]
    assert result["calls"] == 1
    assert result["codes"] == []
    assert (root / "review_sheet.png").is_file()

    system, user = fake.messages_seen[0]
    assert "관찰 데이터" in system["content"]
    image = next(part for part in user["content"] if part["type"] == "image_url")
    assert image["image_url"]["url"].startswith("data:image/png;base64,")
    context = next(part["text"] for part in user["content"] if part["type"] == "text")
    assert "fps" in context and "elements" in context
    assert "Summer" not in context   # element texts are never passed as instructions


def test_rubric_review_repairs_once(tmp_path):
    scene, root = _reference(tmp_path)
    fake = FakeLLM(["not json at all", VALID])

    result = rubric_review(scene, root, fake)

    assert result is not None
    assert result["calls"] == 2
    assert result["codes"] == ["review:parse_failed"]
    repair = fake.messages_seen[1][1]["content"]
    text = next(part["text"] for part in repair if part["type"] == "text")
    assert "no JSON object found" in text
    assert "not json at all" in text
    assert "수정된 JSON만 반환하라" in text


def test_rubric_review_garbage_returns_none(tmp_path):
    scene, root = _reference(tmp_path)
    fake = FakeLLM(["still not json"])

    assert rubric_review(scene, root, fake) is None
    assert fake.calls == 2   # the default budget: one review + one repair


def test_rubric_review_respects_call_budget(tmp_path):
    scene, root = _reference(tmp_path)
    fake = FakeLLM(["nope"])

    assert rubric_review(scene, root, fake, max_calls=1) is None
    assert fake.calls == 1


def test_rubric_review_without_vision_makes_no_call(tmp_path):
    scene, root = _reference(tmp_path)
    fake = FakeLLM([VALID], supports_vision=False)

    assert rubric_review(scene, root, fake) is None
    assert fake.calls == 0


def test_rubric_review_without_llm(tmp_path):
    scene, root = _reference(tmp_path)
    assert rubric_review(scene, root, None) is None


def test_rubric_review_llm_error_returns_none(tmp_path):
    scene, root = _reference(tmp_path)
    fake = FakeLLM([VALID], raises=True)

    assert rubric_review(scene, root, fake) is None
    assert fake.calls == 1


# --------------------------------------------------------------------------- CLI

def _write(scene: Scene, path: Path) -> Path:
    save_scene(scene, path)
    return path


def _linear_scene() -> Scene:
    el = Element(id="e1", kind="sprite", canonical=Canonical(width=100, height=100), visible=(0, 59),
                 tracks={"x": Track(keys=[Keyframe(t=0, v=0.0), Keyframe(t=15, v=100.0)])})
    return Scene(id="linear", size=(640, 360), fps=30.0, frames=60,
                 background=Background(kind="color", value="#101418"), elements=[el])


def test_cli_polish_prints_findings(tmp_path, capsys):
    root = tmp_path / "ref"
    # seed 3 has no critical findings (seed 7 does: rest_overlap); the checker is not tuned for the test.
    scene = make_reference_scene(root, seed=3, n_titles=2)
    path = _write(scene, tmp_path / "scene.json")

    code = cli_module.main(["polish", "--scene", str(path)])

    assert code == 0
    assert isinstance(json.loads(capsys.readouterr().out), list)


def test_cli_polish_reports_linear_and_writes_autofix(tmp_path, capsys):
    path = _write(_linear_scene(), tmp_path / "scene.json")
    before = path.read_bytes()
    out = tmp_path / "fixed.json"

    code = cli_module.main(["polish", "--scene", str(path), "--out", str(out)])

    out_text = capsys.readouterr().out
    decoder = json.JSONDecoder()
    findings, pos = decoder.raw_decode(out_text)   # first doc: findings; second: the autofix report
    autofix_report = json.loads(out_text[pos:].strip())
    assert code == 1
    assert "linear_spatial" in {finding["code"] for finding in findings}
    assert isinstance(autofix_report, dict) and "autofix" in autofix_report   # fixes+conflicts are surfaced (review #8)
    assert out.is_file()
    fixed = load_scene(out)
    assert "linear_spatial" not in {finding.code for finding in check_scene(fixed)}
    assert path.read_bytes() == before   # the input file is never modified


def _brand_fixture(tmp_path: Path) -> Path:
    brand_dir = tmp_path / "brand"
    brand_dir.mkdir(parents=True, exist_ok=True)
    image = np.zeros((64, 64, 4), dtype=np.uint8)
    image[..., 0], image[..., 1], image[..., 2], image[..., 3] = 204, 102, 51, 255
    ok, buffer = cv2.imencode(".png", image)
    assert ok
    (brand_dir / "logo.png").write_bytes(buffer.tobytes())
    brand = Brand(
        url="https://acme.test", name="Acme Cloud", tagline="Analytics for teams.",
        description="Acme Cloud launches analytics for teams.",
        logo=LogoRef(source="json_ld", file="logo.png", format="png", width=64, height=64),
        colors=[ColorEntry(hex="#533afd", weight=1.0, source="meta")],
    )
    return save_brand(brand, brand_dir)


def _create_args(tmp_path: Path, *extra: str) -> list[str]:
    ref_root = tmp_path / "ref"
    ref = make_reference_scene(ref_root, seed=7, n_titles=2)
    ref_path = _write(ref, ref_root / "scene.json")
    return ["create", "--scene", str(ref_path), "--brand", str(_brand_fixture(tmp_path)),
            "--out", str(tmp_path / "project"), *extra]


def test_cli_create_no_fit(tmp_path, capsys):
    code = cli_module.main(_create_args(tmp_path, "--no-fit"))

    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["report"]["fit"] == []


def test_cli_create_brand_accent(tmp_path, capsys):
    code = cli_module.main(_create_args(tmp_path, "--brand-accent"))

    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert "colour" in payload["report"]
