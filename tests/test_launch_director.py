"""Tests for blueprint-driven Creative Director (`keepframe.launch.director`) and `story.board`."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from keepframe.launch import story
from keepframe.launch.assets import ingest_user_assets
from keepframe.launch.director import _contrast, direct


def _contrast_blueprint() -> dict:
    return {
        "schema": "keepframe.blueprint/1",
        "video": "ref_mixed.mp4",
        "duration": 10.0,
        "theme_mode": "colorful",
        "lum_mean": 0.55,
        "sat_mean": 0.42,
        "motion_mean": 0.018,
        "global_motion_share": 0.25,
        "dark": False,
        "motion_grammar": {
            "dominant_ease": "snappy",
            "ease_out": "M0,0 C0.12,1 0.22,1 1,1",
            "ease_inout": "M0,0 C0.78,0 0.16,1 1,1",
            "ease_in": "M0,0 C0.68,0 0.92,0.35 1,1",
            "drift_strength": 1.1,
            "grain_amount": 0.025,
            "bg_style": "solid",
            "typography_weight": 800,
            "calm": False,
        },
        "shots": [
            {
                "index": 0, "start_s": 0.0, "end_s": 2.5, "dur_s": 2.5, "rel_dur": 0.25,
                "polarity": "dark",
                "transition_in": {"type": "cut", "dir": None, "td": 0.0},
                "motion": {"energy_mean": 0.014, "camera_share": 0.18, "ease_profile": "snappy"},
                "composition": {"max_text_h_frac": 0.19},
                "archetype": "kinetic_hook",
            },
            {
                "index": 1, "start_s": 2.5, "end_s": 5.5, "dur_s": 3.0, "rel_dur": 0.30,
                "polarity": "light",
                "transition_in": {"type": "whip", "dir": "left", "td": 0.22},
                "motion": {"energy_mean": 0.020, "camera_share": 0.22, "ease_profile": "snappy"},
                "composition": {"max_text_h_frac": 0.08},
                "archetype": "hero_title",  # intentionally text-only so visual promotion runs when user uploads assets
            },
            {
                "index": 2, "start_s": 5.5, "end_s": 8.0, "dur_s": 2.5, "rel_dur": 0.25,
                "polarity": "accent",
                "transition_in": {"type": "slide", "dir": "up", "td": 0.25},
                "motion": {"energy_mean": 0.018, "camera_share": 0.35, "ease_profile": "bouncy"},
                "composition": {"max_text_h_frac": 0.09},
                "archetype": "hero_title",
            },
            {
                "index": 3, "start_s": 8.0, "end_s": 10.0, "dur_s": 2.0, "rel_dur": 0.20,
                "polarity": "dark",
                "transition_in": {"type": "zoom", "dir": "in", "td": 0.25},
                "motion": {"energy_mean": 0.010, "camera_share": 0.12, "ease_profile": "smooth"},
                "composition": {"max_text_h_frac": 0.10},
                "archetype": "logo_lockup",
            },
        ],
    }


def test_director_preserves_polarities_transitions_contrast_and_user_assets(tmp_path: Path) -> None:
    prod_dir = tmp_path / "product"
    in_dir = tmp_path / "inputs"
    in_dir.mkdir(parents=True)

    # Create user assets: PNG logo, UI image, demo clip
    logo_path = in_dir / "logo.png"
    lg = np.zeros((128, 128, 4), np.uint8)
    cv2.circle(lg, (64, 64), 48, (241, 102, 99, 255), -1)  # #6366f1
    cv2.imwrite(str(logo_path), lg)

    ui_path = in_dir / "ui.png"
    ui = np.full((360, 640, 3), (242, 244, 248), np.uint8)
    cv2.rectangle(ui, (20, 20), (620, 340), (30, 34, 42), 3)
    cv2.imwrite(str(ui_path), ui)

    clip_path = in_dir / "clip.mp4"
    wr = cv2.VideoWriter(str(clip_path), cv2.VideoWriter_fourcc(*"mp4v"), 24, (320, 180))
    for i in range(24):
        fr = np.full((180, 320, 3), (20, 22, 28), np.uint8)
        cv2.circle(fr, (40 + i * 8, 90), 20, (129, 185, 16), -1)
        wr.write(fr)
    wr.release()

    product = {
        "name": "클라우드펄스",
        "url": "https://cloudpulse.kr",
        "headline": "병목 없는 배포 자동화",
        "subheadline": "팀을 위한 실시간 관측과 안전한 롤백",
        "description": "5초 만에 배포 상태를 추적하고 즉시 복구하세요.",
        "cta": "cloudpulse.kr",
        "language": "ko",
        "colors": {"primary": "#f5e132", "accent": "#10b981"},  # bright yellow challenges light theme contrast
        "features": [
            {"title": "실시간 추적", "body": "지연 구간을 초 단위로 파악합니다"},
            {"title": "안전 롤백", "body": "클릭 한 번으로 이전 상태를 복구합니다"},
        ],
        "screenshots": [],
        "source": {},
        "messages": [],
    }
    product = ingest_user_assets(product, prod_dir, logo=logo_path, assets=[ui_path, clip_path])

    bp = _contrast_blueprint()
    board = story.board(product, None, size=(1280, 720), fps=30, root=prod_dir, blueprint=bp)

    assert board["blueprint_schema"] == "keepframe.blueprint/1"
    assert board["theme"]["font_heading"] == "Pretendard"
    assert board["theme"]["lang"] == "ko"
    assert len(board["shots"]) == 4

    # Polarity arc and transition directions match reference blueprint
    assert [s["polarity"] for s in board["shots"]] == ["dark", "light", "accent", "dark"]
    assert board["shots"][1]["in"] == "whip"
    assert board["shots"][1]["dir"] == "left"
    assert board["shots"][2]["in"] == "slide"
    assert board["shots"][2]["dir"] == "up"
    assert board["shots"][3]["in"] == "zoom"
    assert board["shots"][3]["dir"] == "in"

    # WCAG contrast check: primary/hl color on light yellow theme was darkened enough to stay legible
    for s in board["shots"]:
        th = s["theme"]
        assert _contrast(th["fg"], th["bg"]) >= 4.5
        if s["polarity"] in ("dark", "light"):
            assert _contrast(th["primary"], th["bg"]) >= 3.2

    # User clip + image got promoted into middle ui_showcase shots even though reference was text-only
    templates = [s["template"] for s in board["shots"]]
    assert "ui_clip" in templates
    assert any(s.get("asset_path") == "assets/user_asset_1.png" for s in board["shots"])
    assert board["shots"][-1]["template"] == "logo"
    assert board["shots"][-1]["params"]["logo"].endswith("user_logo.png")


def test_story_board_preserves_legacy_behavior_without_blueprint() -> None:
    product = {
        "name": "LegacyApp",
        "headline": "Simple automation",
        "subheadline": "Fast team workflows",
        "description": "Ship 3x faster every sprint.",
        "features": [{"title": "Speed", "body": "Built for fast deploys"}],
        "colors": {"primary": "#5b6cff"},
        "screenshots": [],
        "fonts": {},
    }
    legacy = story.board(product, {"dark": True, "lum_mean": 0.1, "sat_mean": 0.2, "motion_mean": 0.01})
    assert "shots" in legacy
    assert len(legacy["shots"]) >= 3
    assert "blueprint_schema" not in legacy
