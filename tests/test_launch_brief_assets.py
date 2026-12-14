"""Tests for multilingual brief parsing and user asset ingestion (`brief.py`, `assets.py`)."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from keepframe.launch.assets import ingest_user_assets
from keepframe.launch.brief import detect_language, extract_stats, merge_brief, parse_brief


def _make_dashboard_png(path: Path) -> None:
    img = np.full((540, 960, 3), (245, 246, 250), np.uint8)
    cv2.rectangle(img, (0, 0), (180, 540), (255, 255, 255), -1)
    cv2.rectangle(img, (180, 0), (960, 56), (255, 255, 255), -1)
    cv2.rectangle(img, (210, 84), (920, 260), (255, 255, 255), -1)
    cv2.rectangle(img, (210, 84), (920, 260), (210, 214, 224), 2)
    for i in range(4):
        cv2.rectangle(img, (235, 110 + i * 36), (620 - i * 40, 126 + i * 36), (60, 65, 80), -1)
    cv2.imwrite(str(path), img)


def _make_clip_mp4(path: Path, n_frames: int = 36) -> None:
    wr = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 24, (320, 180))
    for i in range(n_frames):
        fr = np.full((180, 320, 3), (24, 26, 34), np.uint8)
        x = 20 + i * 5
        cv2.rectangle(fr, (x, 50), (x + 80, 130), (129, 185, 16), -1)
        wr.write(fr)
    wr.release()


def test_brief_parses_korean_and_english_prompts() -> None:
    ko_prompt = (
        "제품: 클라우드펄스\n"
        "슬로건: 배포 병목 없는 실시간 관측\n"
        "부제: 3배 빠른 배포와 99.9% 가동률로 팀의 생산성을 높입니다.\n"
        "컬러: #10b981\n"
        "CTA: cloudpulse.kr\n"
        "- 자동 롤백: 장애 감지 후 5초 내 안전 복구\n"
        "- 실시간 트레이스: 마이크로서비스 지연 즉시 추적\n"
    )
    assert detect_language(ko_prompt) == "ko"
    br_ko = parse_brief(ko_prompt)
    assert br_ko["language"] == "ko"
    assert br_ko["name"] == "클라우드펄스"
    assert br_ko["headline"] == "배포 병목 없는 실시간 관측"
    assert br_ko["cta"] == "cloudpulse.kr"
    assert "#10b981" in br_ko["colors"]
    assert len(br_ko["features"]) == 2
    assert any(st["suffix"] in ("배", "%") for st in br_ko["stats"])
    # Stat label must stop before '와 99.9%' rather than swallowing '99'
    first_ko_stat = next(st for st in br_ko["stats"] if st["value"] == 3 and st["suffix"] == "배")
    assert first_ko_stat["label"] == "빠른 배포"
    # KV-only prompt synthesizes clean description without literal keys
    assert br_ko["description"] and "슬로건:" not in br_ko["description"]

    kv_en_only = (
        "Product: VectorForge\n"
        "Headline: Sub-millisecond index updates at scale\n"
        "- Edge Latency: Deliver 1.8ms P99 responses globally\n"
    )
    merged_kv = merge_brief({"name": "Old", "description": "Headline: Raw", "features": [], "colors": {}, "palette": [], "source": {}}, parse_brief(kv_en_only))
    assert "Headline:" not in (merged_kv.get("description") or "")
    assert "1.8ms" in (merged_kv.get("description") or "")

    en_prompt = (
        "VectorForge — Sub-millisecond index updates at scale\n"
        "Run 10x faster vector search across billions of embeddings.\n"
        "- Hybrid Retrieval: Combine dense semantic search with BM25 filters\n"
        "- Zero Downtime: Live schema migrations across regions"
    )
    assert detect_language(en_prompt) == "en"
    br_en = parse_brief(en_prompt)
    assert br_en["name"] == "VectorForge"
    assert "index updates" in (br_en["headline"] or "").lower()
    assert len(br_en["features"]) == 2
    stats_en = extract_stats(en_prompt)
    assert any(st["value"] == 10 and st["suffix"] == "x" for st in stats_en)

    base = {
        "name": "Old",
        "headline": "Old head",
        "features": [{"title": "Scraped", "body": "Kept as fallback"}],
        "screenshots": [{"path": "assets/hero.png", "kind": "hero", "w": 1280, "h": 720}],
        "colors": {},
        "palette": [],
        "source": {},
    }
    merged = merge_brief(base, br_ko, brand_color="#6366f1")
    assert merged["name"] == "클라우드펄스"
    assert merged["colors"]["primary"] == "#6366f1"
    assert merged["screenshots"] == base["screenshots"]
    assert merged["features"][0]["title"] == "자동 롤백"
    assert any(f["title"] == "Scraped" for f in merged["features"])


def test_ingest_user_assets_handles_svg_png_clip_and_bad_files(tmp_path: Path) -> None:
    in_dir = tmp_path / "inputs"
    in_dir.mkdir()
    out_prod = tmp_path / "product"

    svg_logo = in_dir / "logo.svg"
    svg_logo.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
        '<rect width="120" height="120" rx="24" fill="#6366f1"/>'
        '<circle cx="60" cy="60" r="28" fill="#ffffff"/>'
        '</svg>',
        encoding="utf-8",
    )
    png_logo = in_dir / "logo.png"
    lg = np.zeros((128, 128, 4), np.uint8)
    cv2.circle(lg, (64, 64), 48, (129, 185, 16, 255), -1)  # #10b981
    cv2.imwrite(str(png_logo), lg)

    ui_png = in_dir / "dashboard.png"
    _make_dashboard_png(ui_png)
    clip_mp4 = in_dir / "demo.mp4"
    _make_clip_mp4(clip_mp4)
    corrupt_png = in_dir / "broken.png"
    corrupt_png.write_bytes(b"corrupt")

    product = {
        "name": "Nexus",
        "colors": {"primary": None, "accent": None},
        "screenshots": [{"path": "assets/scraped.png", "kind": "section", "w": 800, "h": 600}],
        "source": {},
        "messages": [],
    }
    res = ingest_user_assets(
        product,
        out_prod,
        logo=svg_logo,
        assets=[ui_png, clip_mp4, corrupt_png, in_dir / "missing.png"],
        max_clip_frames=24,
    )
    assert res["logo"] == "assets/user_logo.png"
    assert (out_prod / "assets" / "user_logo.png").is_file()
    assert res["screenshots"][0]["user_uploaded"] is True
    assert len(res["video_clips"]) == 1
    clip = res["video_clips"][0]
    assert len(clip["frames"]) >= 2
    assert (out_prod / clip["poster"]).is_file()
    assert (out_prod / clip["frames"][0]).is_file()

    codes = {m["code"] for m in res["messages"]}
    assert "user_asset_unreadable" in codes
    assert "user_asset_missing" in codes

    # Also test auto primary color extraction from PNG logo
    prod2 = {"name": "Emerald", "colors": {}, "screenshots": [], "source": {}, "messages": []}
    res2 = ingest_user_assets(prod2, tmp_path / "p2", logo=png_logo)
    assert res2["colors"]["primary"] == "#10b981"


def test_parse_brief_strips_korean_subheadline_and_word_boundary_stats() -> None:
    prompt_ko = (
        "제품명: 클라우드펄스\n"
        "헤드라인: 배포 병목 없는 실시간 관측\n"
        "서브헤드라인: 3배 빠른 배포와 99.9% 가동률\n"
        "컬러: #10b981\n"
        "- 자동 롤백: 장애 감지 후 4초 내 안전 복구\n"
    )
    br_ko = parse_brief(prompt_ko)
    assert br_ko["subheadline"] == "3배 빠른 배포와 99.9% 가동률"
    assert not any("\n" in st["label"] for st in br_ko["stats"])

    prompt_en = "Subheadline: Run 10x faster hybrid vector search with zero downtime\nCTA: vectorforge.dev"
    br_en = parse_brief(prompt_en)
    st10 = next(st for st in br_en["stats"] if st["value"] == 10)
    assert not st10["label"].endswith("zer")
    assert not st10["label"].endswith("with")
    assert "\n" not in st10["label"]
