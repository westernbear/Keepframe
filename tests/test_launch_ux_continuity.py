"""Tests for interactive UX micro-simulations (`uxsim`, `shots_ux.js`), protagonist cursor continuity,
multi-hotspot UI decomposition, restored `ui_clip`/`grid_reveal`, and `render.stitch` multi-scene continuity.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from keepframe.ir.synth import make_synthetic_scene
from keepframe.launch import qc
from keepframe.launch.assets import ingest_user_assets
from keepframe.launch.director import PURE_TEXT_TEMPLATES, direct
from keepframe.launch.uxsim import (
    build_ux_params,
    classify_feature,
    semantic_hotspots,
    synthesize_features,
)
from keepframe.render.stitch import stitch_scenes_continuity


def _multi_shot_blueprint(n_shots: int = 10) -> dict:
    shots = []
    dur_each = 2.2
    arches = [
        "kinetic_hook",
        "ui_showcase",
        "ui_detail",
        "hero_title",
        "split_showcase",
        "macro_control",
        "feature_grid",
        "network_diagram",
        "stat_callout",
        "logo_lockup",
    ]
    trans_cycle = [
        ("cut", None, 0.0),
        ("fade", None, 0.28),
        ("zoom", "in", 0.28),
        ("whip", "left", 0.24),
        ("fade", None, 0.28),
        ("slide", "up", 0.26),
        ("cut", None, 0.0),
        ("fade", None, 0.28),
        ("zoom", "in", 0.26),
        ("fade", None, 0.30),
    ]
    for i in range(n_shots):
        tr_t, tr_d, tr_td = trans_cycle[i % len(trans_cycle)]
        shots.append({
            "index": i,
            "start_s": round(i * dur_each, 3),
            "end_s": round((i + 1) * dur_each, 3),
            "dur_s": dur_each,
            "rel_dur": round(1.0 / n_shots, 4),
            "polarity": "light" if i in (2, 6) else ("accent" if i == 4 else "dark"),
            "transition_in": {"type": "cut" if i == 0 else tr_t, "dir": None if i == 0 else tr_d, "td": 0.0 if i == 0 else tr_td},
            "motion": {"energy_mean": 0.014, "camera_share": 0.22, "ease_profile": "snappy"},
            "composition": {"max_text_h_frac": 0.14},
            "archetype": arches[i % len(arches)],
        })
    shots[-1]["archetype"] = "logo_lockup"
    return {
        "schema": "keepframe.blueprint/1",
        "video": "ref_multi.mp4",
        "duration": round(n_shots * dur_each, 3),
        "theme_mode": "dark",
        "lum_mean": 0.18,
        "sat_mean": 0.22,
        "motion_mean": 0.015,
        "global_motion_share": 0.22,
        "dark": True,
        "motion_grammar": {
            "dominant_ease": "snappy",
            "ease_out": "M0,0 C0.12,1 0.22,1 1,1",
            "ease_inout": "M0,0 C0.78,0 0.16,1 1,1",
            "ease_in": "M0,0 C0.68,0 0.92,0.35 1,1",
            "drift_strength": 0.9,
            "grain_amount": 0.02,
            "bg_style": "mesh",
            "typography_weight": 700,
            "calm": False,
        },
        "shots": shots,
    }


def test_uxsim_classifies_multilingual_features_without_consecutive_duplicates() -> None:
    prod_ko = {
        "name": "클라우드펄스",
        "headline": "병목 없는 실시간 관측과 자동 롤백",
        "description": "4초 내 안전 복구 및 슬랙 경보",
    }
    feats_ko = [
        {"title": "자동 롤백", "body": "장애 감지 후 4초 내 안전 복구"},
        {"title": "분산 트레이스", "body": "마이크로서비스 지연 18ms 즉시 추적"},
        {"title": "실시간 알림", "body": "슬랙과 텔레그램 연동 즉시 경보"},
        {"title": "로그 검색", "body": "필터와 시맨틱 질의로 원인 탐색"},
    ]
    used: list[str] = []
    for idx, f in enumerate(feats_ko):
        k = classify_feature(f, prod_ko, lang="ko", used_kinds=used)
        if used:
            assert k != used[-1]
        used.append(k)
        params = build_ux_params(k, f, feats_ko, prod_ko, [{"value": 4, "suffix": "초", "label": "안전 복구"}], lang="ko", feat_idx=idx)
        assert params

    assert set(used) >= {"ux_workflow", "ux_telemetry", "ux_notify_sync", "ux_search_filter"}
    synth = synthesize_features({"name": "SoloApp", "headline": "Automate deploys. Track latency. Alert teams."}, lang="en")
    assert len(synth) >= 3


def test_semantic_hotspots_extracts_distinct_non_overlapping_regions(tmp_path: Path) -> None:
    ui = np.full((720, 1280, 3), 24, dtype=np.uint8)
    for (x0, y0, x1, y1) in ((60, 80, 420, 260), (500, 90, 1180, 250), (480, 340, 1200, 660), (60, 320, 380, 650)):
        cv2.rectangle(ui, (x0, y0), (x1, y1), (75, 85, 110), 2)
        for r in range(4):
            cv2.line(ui, (x0 + 24, y0 + 36 + r * 32), (x1 - 30, y0 + 36 + r * 32), (215, 220, 230), 2)
    img_path = tmp_path / "dashboard.png"
    cv2.imwrite(str(img_path), ui)

    hs = semantic_hotspots(img_path, max_regions=3)
    assert len(hs) == 3
    for i in range(len(hs)):
        for j in range(i + 1, len(hs)):
            ci = hs[i]["click"]
            cj = hs[j]["click"]
            assert abs(ci[0] - cj[0]) + abs(ci[1] - cj[1]) >= 0.18


def test_director_eliminates_static_screenshot_monotony_and_builds_continuity_graph(tmp_path: Path) -> None:
    prod_dir = tmp_path / "product"
    in_dir = tmp_path / "in"
    in_dir.mkdir(parents=True)

    ui_path = in_dir / "single_ui.png"
    ui = np.full((600, 1000, 3), 28, dtype=np.uint8)
    cv2.rectangle(ui, (50, 50), (450, 260), (90, 110, 220), 2)
    cv2.rectangle(ui, (500, 300), (940, 540), (90, 200, 140), 2)
    cv2.imwrite(str(ui_path), ui)

    product = {
        "name": "VectorForge",
        "url": "https://vectorforge.dev",
        "headline": "Run 10x faster hybrid vector search",
        "subheadline": "Sub-2ms retrieval and live cluster sharding",
        "description": "Combine dense semantic search with BM25 filters and rebalance shards automatically.",
        "language": "en",
        "colors": {"primary": "#6366f1", "accent": "#22c55e"},
        "features": [
            {"title": "Hybrid Retrieval", "body": "Combine dense semantic search with BM25 filters"},
            {"title": "Live Sharding", "body": "Rebalance embedding clusters without downtime"},
            {"title": "Edge Latency", "body": "Deliver 1.8ms P99 responses globally"},
            {"title": "Instant Alerts", "body": "Notify Slack and Webhook channels in real time"},
        ],
        "stats": [{"value": 10, "suffix": "x", "label": "faster vector search"}],
        "screenshots": [],
    }
    product = ingest_user_assets(product, prod_dir, assets=[ui_path])
    board = direct(product, _multi_shot_blueprint(10), size=(1920, 1080), fps=30, root=prod_dir, story="reference")

    shots = board["shots"]
    assert board["actor_enabled"] is True
    assert len(shots) == 10

    # Single static PNG must never be repeated more than twice across 10 shots
    static_uses = sum(1 for s in shots if s.get("asset_path") == "assets/user_asset_1.png")
    assert 1 <= static_uses <= 2

    # Middle shots must be predominantly interactive UI/UX visualizations (>= 75%) with zero consecutive pure-text shots
    mid = shots[1:-1]
    visual_mid = [s for s in mid if s["template"] not in PURE_TEXT_TEMPLATES]
    assert len(visual_mid) / len(mid) >= 0.75
    for a, b in zip(mid, mid[1:]):
        assert not (a["template"] in PURE_TEXT_TEMPLATES and b["template"] in PURE_TEXT_TEMPLATES)

    # Middle shots must blend true 3D studio templates with interactive UX simulations
    mid_tpls = {s["template"] for s in mid}
    assert mid_tpls & {"ux_exploded_3d", "ux_tactile_3d", "ux_carousel_3d", "device3d"}

    # Continuity & protagonist cursor handoff graph must connect adjacent interactive shots
    handoffs = [s for s in shots[1:] if (s.get("continuity") or {}).get("cursor_handoff")]
    assert len(handoffs) >= 4
    modes = {(s.get("continuity") or {}).get("mode") for s in shots[1:]}
    assert modes & {"portal_zoom", "shared_morph", "cursor_lead_pan"}


def test_stitch_scenes_continuity_produces_smooth_mp4(tmp_path: Path) -> None:
    s1 = make_synthetic_scene(tmp_path / "s1", seed=1, frames=24, with_text=False)
    s2 = make_synthetic_scene(tmp_path / "s2", seed=2, frames=24, with_text=False)
    s1.size = (320, 180)
    s2.size = (320, 180)

    d1 = tmp_path / "f1"
    d2 = tmp_path / "f2"
    d1.mkdir()
    d2.mkdir()
    for i in range(24):
        f1 = np.full((180, 320, 3), (28, 30, 42), dtype=np.uint8)
        cv2.circle(f1, (60 + i * 8, 90), 22, (32, 176, 255), -1)
        cv2.imwrite(str(d1 / f"f_{i:04d}.png"), f1)

        f2 = np.full((180, 320, 3), (36, 48, 34), dtype=np.uint8)
        cv2.rectangle(f2, (70, 45), (250, 135), (140, 220, 90), -1)
        cv2.imwrite(str(d2 / f"f_{i:04d}.png"), f2)

    out_mp4 = stitch_scenes_continuity(
        [s1, s2],
        [d1, d2],
        [{"mode": "portal_zoom", "anchor": [0.72, 0.50], "target_anchor": [0.50, 0.50], "cursor": True}, None],
        tmp_path / "stitched.mp4",
        transition_s=0.25,
    )
    assert out_mp4.is_file() and out_mp4.stat().st_size > 1000
    cap = cv2.VideoCapture(str(out_mp4))
    try:
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        ok, mid = cap.read()
    finally:
        cap.release()
    assert ok and n >= 36 and mid.std() > 4.0


_THEME = {
    "bg": "#0d0d0f", "fg": "#f5f6f7", "primary": "#10b981", "accent": "#34d399",
    "muted": "rgba(245,246,247,0.66)", "surface": "rgba(255,255,255,0.07)", "line": "rgba(245,246,247,0.14)",
    "font_heading": "Pretendard", "font_body": "Pretendard", "heading_weight": 700,
    "background": "mesh", "grain": 0.0, "drift": 0.8, "lang": "ko",
}

_FOCUS = [
    {"control": "button", "label": "롤백 실행", "after": "완료", "caption": "4초 안에 이전 버전으로 복구", "icon": "bolt"},
    {"control": "search", "label": "분산 로그 탐색", "query": "결제 지연 구간 검색", "after": "지연 구간", "caption": "원하는 로그를 바로 찾기", "icon": "search"},
    {"control": "toggle", "label": "자동 스케일링과 무중단 배포 활성화", "after": "켜짐", "caption": "트래픽에 맞춰 자동 확장", "icon": "check"},
    {"control": "metric", "label": "응답 지연", "after": "p99 지연", "metric": {"value": 1.8, "suffix": "ms"}, "caption": "리전별 지연을 실시간 추적", "icon": "chart"},
    {"control": "toast", "label": "경보 전송", "after": "슬랙에 즉시 알림", "caption": "장애를 팀에 바로 공유", "icon": "bell"},
]


def _focus_board(canvas_size: tuple[int, int], shots: list[dict]) -> dict:
    t = 0.0
    for s in shots:
        s["start"] = t
        t += s["dur"]
    return {"size": list(canvas_size), "fps": 30, "duration": round(t, 4), "bpm": 120, "beat": 0.5,
            "actor_enabled": True, "product": {"name": "클라우드펄스", "language": "ko"}, "theme": _THEME, "shots": shots}
