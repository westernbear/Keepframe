"""Tests for unified launch verification gate (`keepframe.launch.verify`)."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from keepframe.launch.verify import verify_launch


def _write_colored_mp4(path: Path, bgr: tuple[int, int, int], *, draw_content: bool = True) -> None:
    wr = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 24, (320, 180))
    for i in range(48):
        img = np.full((180, 320, 3), bgr, np.uint8)
        if draw_content:
            cv2.putText(img, f"NexusCloud {i}", (28 + (i % 10), 100), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (240, 240, 245), 2)
        wr.write(img)
    wr.release()


def test_verify_launch_detects_pass_and_failure_modes(tmp_path: Path) -> None:
    ref_v = tmp_path / "ref.mp4"
    out_v = tmp_path / "out.mp4"
    _write_colored_mp4(ref_v, (20, 20, 26), draw_content=True)
    _write_colored_mp4(out_v, (20, 20, 26), draw_content=True)

    product = {
        "name": "클라우드펄스",
        "language": "ko",
        "logo": "assets/user_logo.png",
        "screenshots": [{"path": "assets/user_asset_1.png", "user_uploaded": True, "kind": "ui", "w": 640, "h": 360}],
        "video_clips": [],
    }
    board = {
        "theme": {"lang": "ko"},
        "shots": [
            {"id": "s1", "template": "title", "params": {"text": "클라우드펄스 배포 자동화"}},
            {"id": "s2", "template": "ui_native", "asset_path": "assets/user_asset_1.png", "params": {"ui": {"nodes": []}, "label": "대시보드"}},
            {"id": "s3", "template": "logo", "params": {"name": "클라우드펄스", "logo": "file:///tmp/user_logo.png"}},
        ],
    }

    rep = verify_launch(
        out_v,
        ref_video=ref_v,
        board=board,
        blueprint={"schema": "keepframe.blueprint/1", "duration": 2.0, "ref_texts": ["OldReferencePhrase"], "shots": [
            {"index": 0, "start_s": 0.0, "end_s": 2.0, "dur_s": 2.0, "polarity": "dark", "palette": {"lum_mean": 0.1}},
        ]},
        product=product,
    )
    assert rep["passed"] is True
    assert rep["craft"]["decodable"] is True
    assert rep["craft"]["dead_air_ok"] is True
    assert rep["brand"]["ok"] is True
    assert rep["brand"]["user_assets_used"] == 1
    assert rep["originality"]["originality_score"] == 1.0
    assert rep["style_fidelity"]["checked"] is True

    # 1. Dead-air all-black output fails
    black_v = tmp_path / "black.mp4"
    _write_colored_mp4(black_v, (10, 10, 10), draw_content=False)
    rep_dead = verify_launch(black_v, board=board, product=product)
    assert rep_dead["passed"] is False
    assert rep_dead["craft"]["dead_air_ok"] is False

    # 2. Missing logo shot fails brand check
    board_no_logo = {"theme": {"lang": "ko"}, "shots": board["shots"][:2]}
    rep_logo = verify_launch(out_v, board=board_no_logo, product=product)
    assert rep_logo["passed"] is False
    assert rep_logo["brand"]["logo_used"] is False

    # 3. Verbatim copy from reference fails originality check
    board_copied = {"theme": {"lang": "en"}, "shots": [{"id": "s1", "template": "title", "params": {"text": "Ship Now Zero Friction"}}]}
    rep_orig = verify_launch(
        out_v,
        board=board_copied,
        blueprint={"shots": [], "ref_texts": ["Ship Now", "Zero Friction"]},
        product={"name": "Ship"},
    )
    assert rep_orig["passed"] is False
    assert rep_orig["originality"]["ok"] is False

    # 4. Korean product with English-only copy fails language_match
    board_en_for_ko = {"theme": {"lang": "ko"}, "shots": [{"id": "s1", "template": "logo", "params": {"name": "클라우드펄스" if False else "CloudPulse"}}]}
    rep_lang = verify_launch(out_v, board=board_en_for_ko, product={"name": "클라우드펄스", "language": "ko"})
    assert rep_lang["passed"] is False
    assert rep_lang["brand"]["language_match"] is False

    # 5. Layout-critical QC issues (unsafe/overlap) fail layout_ok & passed, while short_read alone does not
    rep_unsafe = verify_launch(out_v, board=board, product=product, qc_issues=[{"code": "unsafe", "shot": "s3", "txt": "clip"}])
    assert rep_unsafe["craft"]["layout_ok"] is False
    assert rep_unsafe["craft"]["qc_layout_critical"] == 1
    assert rep_unsafe["passed"] is False

    rep_short = verify_launch(out_v, board=board, product=product, qc_issues=[{"code": "short_read", "shot": "s1", "held": 0.5, "need": 0.55}])
    assert rep_short["craft"]["layout_ok"] is True
    assert rep_short["passed"] is True
