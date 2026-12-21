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
from keepframe.launch.compose import compose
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


@pytest.mark.browser
@pytest.mark.parametrize("canvas_size", [(960, 540), (540, 540), (540, 960)])
def test_all_ux_and_restored_templates_render_qc_clean_with_continuous_cursor(tmp_path: Path, canvas_size: tuple[int, int]) -> None:
    from playwright.sync_api import sync_playwright
    from keepframe.launch.render import _open

    ui_path = tmp_path / "ui.png"
    ui = np.full((540, 960, 3), 26, dtype=np.uint8)
    cv2.rectangle(ui, (60, 70), (440, 260), (99, 102, 241), 3)
    cv2.rectangle(ui, (480, 280), (900, 490), (16, 185, 129), 3)
    cv2.imwrite(str(ui_path), ui)
    ui_uri = ui_path.resolve().as_uri()

    board = {
        "size": list(canvas_size),
        "fps": 30,
        "duration": 26.4,
        "bpm": 120,
        "beat": 0.5,
        "actor_enabled": True,
        "product": {"name": "클라우드펄스", "url": "https://cloudpulse.kr", "language": "ko"},
        "theme": {
            "bg": "#0d0d0f", "fg": "#f5f6f7", "primary": "#10b981", "accent": "#34d399",
            "muted": "rgba(245,246,247,0.66)", "surface": "rgba(255,255,255,0.07)", "line": "rgba(245,246,247,0.14)",
            "font_heading": "Pretendard", "font_body": "Pretendard", "heading_weight": 700,
            "background": "mesh", "grain": 0.0, "drift": 0.8, "lang": "ko",
        },
        "shots": [
            {
                "id": "s1", "template": "ux_toggle_sentence", "start": 0.0, "dur": 2.2, "in": "cut", "td": 0.0,
                "actor": {"active": True, "enter": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "open", "anchor": [0.5, 0.5], "cursor_handoff": False},
                "params": {"control": "toggle", "lead": "병목 없는", "tail": "실시간 관측", "sub": "장애 감지 후 즉시 복구"},
            },
            {
                "id": "s2", "template": "ui_clip", "start": 2.2, "dur": 2.2, "in": "zoom", "dir": "in", "td": 0.26,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "portal_zoom", "anchor": [0.52, 0.48], "cursor_handoff": True},
                "params": {"headline": "실시간 배포 파이프라인", "label": "자동 롤백", "clip": {"poster": ui_uri, "frames": [ui_uri], "w": 960, "h": 540}},
            },
            {
                "id": "s3", "template": "ui_interactive", "start": 4.4, "dur": 2.2, "in": "fade", "td": 0.26,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "shared_morph", "anchor": [0.62, 0.48], "cursor_handoff": True},
                "params": {"title": "프로덕션 대시보드", "label": "안전 복구", "shot": {"path": ui_uri, "w": 960, "h": 540}, "focus": [0.48, 0.48, 0.42, 0.36], "click": [0.69, 0.66]},
            },
            {
                "id": "s4", "template": "ux_workflow", "start": 6.6, "dur": 2.2, "in": "cut", "td": 0.0,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "portal_zoom", "anchor": [0.65, 0.62], "bridge_s": 0.24, "cursor_handoff": True},
                "params": {
                    "workspace": "클라우드펄스", "title": "자동 롤백", "body": "4초 내 이전 버전 복구",
                    "trigger": "롤백 실행", "status_before": "감지됨", "status_after": "완료",
                    "steps": [{"title": "지연 감지", "meta": "게이트웨이"}, {"title": "트래픽 전환", "meta": "무중단"}],
                    "toast": "안전 복구 완료", "metric": {"value": 4, "suffix": "초", "label": "복구"},
                },
            },
            {
                "id": "s5", "template": "ux_search_filter", "start": 8.8, "dur": 2.2, "in": "whip", "dir": "left", "td": 0.24,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "cursor_lead_pan", "anchor": [0.68, 0.66], "cursor_handoff": True},
                "params": {
                    "workspace": "클라우드펄스", "title": "분산 로그 탐색", "query": "지연 구간 검색",
                    "chips": ["전체", "분산 트레이스", "오류"],
                    "rows": [{"title": "분산 트레이스", "bar": 0.96}, {"title": "자동 롤백", "bar": 0.82}],
                },
            },
            {
                "id": "s6", "template": "ux_telemetry", "start": 11.0, "dur": 2.2, "in": "fade", "td": 0.26,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "shared_morph", "anchor": [0.52, 0.54], "cursor_handoff": True},
                "params": {
                    "title": "분산 트레이스", "body": "리전별 응답 지연 추적", "chart_mode": "waterfall",
                    "metric": {"value": 99.9, "suffix": "%", "label": "가동률"},
                    "spans": [{"label": "서울 리전", "fill": 0.82, "offset": 0.0}, {"label": "도쿄 리전", "fill": 0.60, "offset": 0.16}],
                },
            },
            {
                "id": "s7", "template": "ux_notify_sync", "start": 13.2, "dur": 2.2, "in": "slide", "dir": "up", "td": 0.25,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "cursor_lead_pan", "anchor": [0.68, 0.44], "cursor_handoff": True},
                "params": {
                    "workspace": "클라우드펄스", "title": "실시간 알림", "trigger": "경보 전송",
                    "channels": [{"channel": "Slack", "text": "즉시 경보 발송", "icon": "link"}, {"channel": "Telegram", "text": "상태 동기화", "icon": "globe"}],
                },
            },
            {
                "id": "s8", "template": "grid_reveal", "start": 15.4, "dur": 2.2, "in": "zoom", "dir": "in", "td": 0.26,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "portal_zoom", "anchor": [0.70, 0.45], "cursor_handoff": True},
                "params": {
                    "title": "핵심 워크플로우",
                    "items": [
                        {"title": "자동 롤백", "body": "4초 복구", "icon": "bolt"},
                        {"title": "분산 트레이스", "body": "지연 추적", "icon": "chart"},
                    ],
                },
            },
            {
                "id": "s9", "template": "ux_exploded_3d", "start": 17.6, "dur": 2.2, "in": "zoom", "dir": "in", "td": 0.26,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "portal_zoom", "anchor": [0.54, 0.50], "cursor_handoff": True},
                "params": {
                    "workspace": "클라우드펄스", "title": "3D 아키텍처 분해", "body": "레이어별 상태 실시간 검증",
                    "trigger": "스택 동기화", "shot": {"path": ui_uri, "w": 960, "h": 540},
                    "steps": [{"title": "자동 롤백"}, {"title": "분산 트레이스"}],
                    "metric": {"value": 3, "suffix": "배", "label": "배포 속도"},
                },
            },
            {
                "id": "s10", "template": "ux_tactile_3d", "start": 19.8, "dur": 2.2, "in": "fade", "td": 0.26,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "shared_morph", "anchor": [0.70, 0.44], "cursor_handoff": True},
                "params": {"lead": "수동 복구에서", "tail": "무중단 자동화", "sub": "원클릭 즉시 전환"},
            },
            {
                "id": "s11", "template": "ux_carousel_3d", "start": 22.0, "dur": 2.2, "in": "whip", "dir": "left", "td": 0.24,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": True, "retire": False},
                "continuity": {"mode": "cursor_lead_pan", "anchor": [0.54, 0.50], "cursor_handoff": True},
                "params": {
                    "kicker": "클라우드펄스", "title": "통합 관측 모듈",
                    "items": [
                        {"title": "자동 롤백", "body": "4초 안전 복구"},
                        {"title": "분산 트레이스", "body": "지연 구간 추적"},
                        {"title": "실시간 경보", "body": "슬랙 즉시 알림"},
                    ],
                },
            },
            {
                "id": "s12", "template": "device3d", "start": 24.2, "dur": 2.2, "in": "zoom", "dir": "in", "td": 0.26,
                "actor": {"active": True, "enter": False, "persist_in": True, "persist_out": False, "retire": True},
                "continuity": {"mode": "portal_zoom", "anchor": [0.50, 0.54], "cursor_handoff": True},
                "params": {"title": "프로덕션 준비 완료", "shot": {"path": ui_uri, "w": 960, "h": 540}},
            },
        ],
    }

    tag = f"{canvas_size[0]}x{canvas_size[1]}"
    html_path = compose(board, tmp_path / f"ux_{tag}.html")
    issues = qc.layout(html_path, canvas_size, 30, board["duration"])
    bad = [d for d in issues if d["code"] in ("unknown_template", "shot_failed", "unsafe", "overlap", "small", "cursor_jump")]
    assert not bad, f"QC defects on {tag}: {bad}"

    # Directly verify continuous cursor visibility & smooth trajectory across handoff cut s2->s3 (t=4.4s)
    with sync_playwright() as pw:
        browser, page = _open(pw, html_path, canvas_size, True)
        try:
            page.evaluate("f => window.__seek(f)", 4.4 * 30 - 1)
            a_before = page.evaluate("() => window.__actorState()")
            page.evaluate("f => window.__seek(f)", 4.4 * 30 + 1)
            a_after = page.evaluate("() => window.__actorState()")
            msgs = page.evaluate("() => window.__messages")
        finally:
            browser.close()

    assert not msgs, f"runtime messages on {tag}: {msgs}"
    assert a_before["visible"] is True and a_after["visible"] is True
    step_dist = float(np.hypot(a_after["x"] - a_before["x"], a_after["y"] - a_before["y"]))
    assert step_dist < canvas_size[0] * 0.16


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


@pytest.mark.browser
@pytest.mark.parametrize("canvas_size", [(960, 540), (540, 540), (540, 960)])
def test_ux_focus_controls_render_qc_clean(tmp_path: Path, canvas_size: tuple[int, int]) -> None:
    from playwright.sync_api import sync_playwright
    from keepframe.launch.render import _open

    shots = [{"id": f"s{i + 1}", "template": "ux_focus", "dur": 2.0, "in": "cut", "td": 0.0,
              "actor": {"active": True, "enter": i == 0, "persist_in": i > 0, "persist_out": i < 4, "retire": i == 4},
              "params": p} for i, p in enumerate(_FOCUS)]
    board = _focus_board(canvas_size, shots)
    tag = f"{canvas_size[0]}x{canvas_size[1]}"
    html_path = compose(board, tmp_path / f"focus_{tag}.html")
    issues = qc.layout(html_path, canvas_size, 30, board["duration"])
    bad = [d for d in issues if d["code"] in ("unknown_template", "shot_failed", "unsafe", "overlap", "small")]
    assert not bad, f"QC defects on {tag}: {bad}"

    with sync_playwright() as pw:
        browser, page = _open(pw, html_path, canvas_size, True)
        try:
            widths = []
            for s in shots:
                page.evaluate("f => window.__seek(f)", (s["start"] + s["dur"] * 0.7) * 30)
                widths.append(page.evaluate("""id => {
                    const st = document.getElementById('stage').getBoundingClientRect();
                    const n = document.querySelector('#' + id + ' .fx-control');
                    if (!n) return 0;
                    const r = n.getBoundingClientRect();
                    return r.width / Math.min(st.width, st.height);
                }""", s["id"]))
            msgs = page.evaluate("() => window.__messages")
        finally:
            browser.close()
    assert not msgs, f"runtime messages on {tag}: {msgs}"
    assert all(w >= 0.40 for w in widths), f"controls too small on {tag}: {widths}"


@pytest.mark.browser
@pytest.mark.parametrize("canvas_size", [(960, 540), (540, 540), (540, 960)])
def test_object_morph_bridges_exit_to_entry_with_label(tmp_path: Path, canvas_size: tuple[int, int]) -> None:
    from playwright.sync_api import sync_playwright
    from keepframe.launch.render import _open

    morph = lambda frm, to: {"mode": "object_morph", "anchor": [0.5, 0.5], "cursor_handoff": False, "bridge_s": 0.5,
                             "object": {"from_label": frm, "to_label": to}}
    shots = [
        {"id": "s1", "template": "kinetic_sentence", "dur": 2.0, "in": "cut", "td": 0.0,
         "params": {"lines": ["Search dense vectors"], "size": "huge", "chain": True}},
        {"id": "s2", "template": "ux_focus", "dur": 2.0, "in": "cut", "td": 0.0, "continuity": morph("", "롤백 실행"),
         "actor": {"active": True, "enter": True, "persist_out": True}, "params": dict(_FOCUS[0])},
        {"id": "s3", "template": "ux_focus", "dur": 2.0, "in": "cut", "td": 0.0, "continuity": morph("완료", "경보 전송"),
         "actor": {"active": True, "persist_in": True, "retire": True}, "params": dict(_FOCUS[4])},
    ]
    board = _focus_board(canvas_size, shots)
    tag = f"{canvas_size[0]}x{canvas_size[1]}"
    html_path = compose(board, tmp_path / f"morph_{tag}.html")
    issues = qc.layout(html_path, canvas_size, 30, board["duration"])
    bad = [d for d in issues if d["code"] in ("unknown_template", "shot_failed", "cursor_jump", "unsafe", "overlap", "small")]
    assert not bad, f"QC defects on {tag}: {bad}"

    js_box = """sel => { const st = document.getElementById('stage').getBoundingClientRect();
        const n = document.querySelector(sel); if (!n) return null; const r = n.getBoundingClientRect();
        const cs = getComputedStyle(n);
        return {cx: r.left - st.left + r.width / 2, cy: r.top - st.top + r.height / 2,
                vis: cs.visibility !== 'hidden' ? +cs.opacity : 0, text: n.textContent}; }"""
    with sync_playwright() as pw:
        browser, page = _open(pw, html_path, canvas_size, True)
        try:
            # huge type + accent icon stays on the canvas while it pans
            for fr in (0.2, 0.5, 0.74):
                page.evaluate("f => window.__seek(f)", shots[0]["dur"] * fr * 30)
                x0, x1 = page.evaluate("""() => { const st = document.getElementById('stage').getBoundingClientRect();
                    const r = document.querySelector('#s1 .k-sentence').getBoundingClientRect();
                    return [r.left - st.left, r.right - st.left]; }""")
                assert x0 >= -1 and x1 <= canvas_size[0] + 1, f"{tag}: huge line off canvas at {fr}: {x0:.0f}..{x1:.0f}"
            for prev, cur in ((shots[0], shots[1]), (shots[1], shots[2])):
                t0, lab = cur["start"] - 0.5, cur["continuity"]["object"]["to_label"]
                seek = lambda t: page.evaluate("f => window.__seek(f)", t * 30)
                seek(t0)
                src = page.evaluate(js_box, f"#{prev['id']} " + (".k-accent" if prev["template"] == "kinetic_sentence" else ".fx-chip, #" + prev["id"] + " .fx-control"))
                seek(t0 + 0.5)
                dst = page.evaluate(js_box, f"#{cur['id']} .fx-control")
                seek(t0 + 0.25)
                fits = page.evaluate("""() => [...document.querySelectorAll('.bridge-obj')].filter(c =>
                    getComputedStyle(c).visibility !== 'hidden').every(c => [...c.querySelectorAll('i')].every(i =>
                    i.getBoundingClientRect().width <= c.getBoundingClientRect().width + 1))""")
                assert fits, f"{tag} {cur['id']}: bridge label wider than the object"
                mid = page.evaluate("""() => { const st = document.getElementById('stage').getBoundingClientRect();
                    for (const n of document.querySelectorAll('.bridge-obj')) { const cs = getComputedStyle(n);
                      if (cs.visibility === 'hidden' || +cs.opacity < 0.05) continue; const r = n.getBoundingClientRect();
                      return {cx: r.left - st.left + r.width / 2, cy: r.top - st.top + r.height / 2, vis: +cs.opacity}; }
                    return null; }""")
                assert mid and mid["vis"] > 0.5, f"{tag} {cur['id']}: bridge object not visible mid-morph: {mid}"
                # distance of the mid-morph centre from the src→dst segment
                ax, ay, bx, by = src["cx"], src["cy"], dst["cx"], dst["cy"]
                L2 = max(1e-6, (bx - ax) ** 2 + (by - ay) ** 2)
                u = min(1.0, max(0.0, ((mid["cx"] - ax) * (bx - ax) + (mid["cy"] - ay) * (by - ay)) / L2))
                off = float(np.hypot(mid["cx"] - (ax + u * (bx - ax)), mid["cy"] - (ay + u * (by - ay))))
                assert off < canvas_size[0] * 0.12, f"{tag} {cur['id']}: morph off path by {off:.0f}px"
                seek(t0 + 0.45)
                labels = page.evaluate("""() => [...document.querySelectorAll('.bridge-obj')].map(c => {
                    const cs = getComputedStyle(c); if (cs.visibility === 'hidden' || +cs.opacity < 0.05) return null;
                    const f = c.querySelector('.bo-from'), t = c.querySelector('.bo-to');
                    return {from: +getComputedStyle(f).opacity, to: +getComputedStyle(t).opacity, text: t.textContent}; }).filter(Boolean)""")
                assert labels and labels[0]["to"] > labels[0]["from"] and labels[0]["text"] == lab, f"{tag} {cur['id']}: {labels}"
                seek(t0 + 0.6)
                assert page.evaluate("""() => [...document.querySelectorAll('.bridge-obj')].every(c => {
                    const cs = getComputedStyle(c); return cs.visibility === 'hidden' || +cs.opacity < 0.05; })""")
            msgs = page.evaluate("() => window.__messages")
        finally:
            browser.close()
    assert not msgs, f"runtime messages on {tag}: {msgs}"


@pytest.mark.browser
def test_masked_word_reveal_is_not_an_overlap(tmp_path: Path) -> None:
    """A wrapped caption whose words rise inside .wm masks never collides on screen; QC must not call it overlap."""
    from playwright.sync_api import sync_playwright
    from keepframe.launch.render import _open

    png = tmp_path / "ui.png"
    cv2.imwrite(str(png), np.full((720, 1280, 3), 40, np.uint8))
    shots = [{"id": "s1", "template": "ui_plane", "dur": 2.0, "in": "cut", "td": 0.0,
              "params": {"shot": {"path": png.as_uri(), "w": 1280, "h": 720},
                         "caption": "Sub-millisecond index updates at scale"}}]
    board = _focus_board((540, 960), shots)
    html_path = compose(board, tmp_path / "plane.html")
    with sync_playwright() as pw:
        browser, page = _open(pw, html_path, (540, 960), True)
        try:
            hits = []
            for f in range(0, 40, 2):
                page.evaluate("f => window.__seek(f)", f)
                hits += [d for d in page.evaluate("() => window.__qc()")["issues"] if d["code"] == "overlap"]
        finally:
            browser.close()
    assert not hits, hits
