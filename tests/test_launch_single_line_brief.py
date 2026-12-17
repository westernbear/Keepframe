"""One-line launch briefs preserve identity, copy, and its source."""
from __future__ import annotations

import json

import pytest

from keepframe.launch.brief import merge_brief, parse_brief
from keepframe.launch.ingest import ingest

_FIELDS = ("name", "headline", "description")


@pytest.mark.parametrize(("prompt", "brand", "headline", "description"), [
    (
        "Vellum. Export an invoice, then send the link to your client.",
        "Vellum", "Export an invoice", "Export an invoice, then send the link to your client.",
    ),
    (
        "Slate.io. Review the draft. Share it with your teammate.",
        "Slate.io", "Review the draft", "Review the draft. Share it with your teammate.",
    ),
    (
        "문서함. 계약서에 서명하기, 그다음 팀에 보내기.",
        "문서함", "계약서에 서명하기", "계약서에 서명하기, 그다음 팀에 보내기.",
    ),
    (
        "Aster. Ask Dr. Kim to review v1.2, then publish it.",
        "Aster", "Ask Dr. Kim to review v1.2", "Ask Dr. Kim to review v1.2, then publish it.",
    ),
    (
        "Tandem. Compare charts, tables, and notes.",
        "Tandem", "Compare charts, tables, and notes", "Compare charts, tables, and notes.",
    ),
])
def test_brand_sentence_is_separate_from_headline_and_full_copy(tmp_path, prompt, brand, headline, description):
    expected = (brand, headline, description)

    parsed = parse_brief(prompt)
    assert tuple(parsed[field] for field in _FIELDS) == expected

    product = ingest(None, prompt, tmp_path)
    persisted = json.loads((tmp_path / "product.json").read_text(encoding="utf-8"))
    merged = merge_brief(product, parse_brief(prompt, product))
    for result in (product, persisted, merged):
        assert tuple(result[field] for field in _FIELDS) == expected
        assert all(result["source"][field] == "prompt" for field in _FIELDS)


@pytest.mark.parametrize("prompt", [
    "Export an invoice, then send the link to your client.",
    "Dr. Kim reviews and approves invoices.",
    "Prof. Kim reviews and approves invoices.",
    "v1.2. Add a new export format.",
    "U.S. customers can now pay by card.",
    "https://example.test. Review the draft.",
    "www.example.test. Review the draft.",
    "example.test. Review the draft.",
    "Tandem! Create an invoice.",
    "Note. Export an invoice before sharing the link.",
])
def test_ambiguous_prose_and_urls_are_not_guessed_to_be_brands(tmp_path, prompt):
    product = ingest(None, prompt, tmp_path)
    merged = merge_brief(product, parse_brief(prompt, product))
    for result in (product, merged):
        assert result["name"] is None
        assert result["source"]["name"] is None
        assert result["headline"] == result["description"] == prompt


@pytest.mark.parametrize(("prompt", "brand", "headline"), [
    ("Title: A clean handoff", None, "A clean handoff"),
    ("제품명: 문서함", "문서함", None),
    ("URL: https://example.test/notes", None, "URL: https://example.test/notes"),
    ("Tandem — Compare charts", "Tandem", "Compare charts"),
])
def test_label_and_dash_formats_keep_their_meaning(tmp_path, prompt, brand, headline):
    product = ingest(None, prompt, tmp_path)
    merged = merge_brief(product, parse_brief(prompt, product))
    for result in (product, merged):
        assert result["name"] == brand
        assert result["headline"] == headline


@pytest.mark.parametrize(("scraped_name", "headline", "description"), [
    ("VELLUM", "Export an invoice", "Export an invoice, then send the link."),
    ("Different product", "Vellum. Export an invoice, then send the link.",
     "Vellum. Export an invoice, then send the link."),
])
def test_implicit_brand_never_overrides_scraped_identity(
    monkeypatch, tmp_path, scraped_name, headline, description,
):
    def crawl(_, product, *_args):
        product["name"] = scraped_name
        product["source"]["name"] = "meta"

    monkeypatch.setattr("keepframe.launch.ingest._crawl", crawl)
    prompt = "Vellum. Export an invoice, then send the link."
    product = ingest("https://example.test", prompt, tmp_path)
    merged = merge_brief(product, parse_brief(prompt, product))

    for result in (product, merged):
        assert tuple(result[field] for field in _FIELDS) == (scraped_name, headline, description)
        assert result["source"]["name"] == "meta"


@pytest.mark.parametrize("prompt", [
    (
        "Make a short product demo showing how to filter the parcel queue to priority only and build "
        "a dispatch plan. Finish on the native Vehicle loading plan with four parcels assigned and 8 kg free."
    ),
    "Please create a 20-second walkthrough that shows the import flow. End on the confirmation screen.",
    "Show the dashboard first. End on the confirmation screen.",
    "업로드 흐름을 보여주는 짧은 시연 영상을 만들어줘. 마지막 장면은 완료 화면으로 마무리해 줘.",
])
def test_production_directions_do_not_become_public_copy(tmp_path, prompt):
    from keepframe.launch.director import direct

    product = ingest(None, prompt, tmp_path)
    persisted = json.loads((tmp_path / "product.json").read_text(encoding="utf-8"))
    brief = parse_brief(prompt, product)
    merged = merge_brief(product, brief)
    assert brief["raw_lines"] == [prompt]
    for result in (brief, product, persisted, merged):
        assert all(not result.get(field) for field in (*_FIELDS, "subheadline", "demo_prompt", "stats"))
        assert result["production_directions"] == [prompt]

    board = direct(merged, {"duration": 8}, brief=brief)
    assert not any(word in json.dumps([shot["params"] for shot in board["shots"]], ensure_ascii=False)
                   for word in ("Make a short", "create a", "Show the dashboard", "업로드", "kg free"))


def test_multiline_directions_do_not_replace_explicit_launch_copy(tmp_path):
    directions = [
        "Make a short launch video from the supplied recording.",
        "End on the screen with 8 entries selected.",
    ]
    prompt = "\n".join([
        directions[0], "Product: Lantern", "Title: Every file in reach", "Tagline: All your work",
        "Description: Browse and share team files.", "Demo: Find the latest team file", directions[1],
    ])
    product = ingest(None, prompt, tmp_path)
    merged = merge_brief(product, parse_brief(prompt, product))

    assert tuple(product[field] for field in _FIELDS) == (
        "Lantern", "Every file in reach", "Browse and share team files.",
    )
    assert merged["subheadline"] == "All your work"
    assert merged["demo_prompt"] == "Find the latest team file"
    assert merged["production_directions"] == directions
    assert not merged.get("stats")


def test_production_directions_keep_scraped_copy_and_supervised_metadata(tmp_path, monkeypatch):
    clip = {"id": "uploaded", "witness": {"outcome": "Confirmed", "takeaway": "Review complete"}}
    monkeypatch.setattr("keepframe.launch.ingest._crawl", lambda _, product, *_args: product.update({
        "name": "Lantern", "headline": "Every file in reach", "description": "Share files across teams.",
        "source": {**product["source"], "name": "meta", "headline": "dom", "description": "meta"},
        "video_clips": [clip],
    }))
    prompt = "Make a short video showing the upload steps. End on the success screen."
    product = ingest("https://example.test", prompt, tmp_path)
    merged = merge_brief(product, parse_brief(prompt, product))

    assert tuple(merged[field] for field in _FIELDS) == (
        "Lantern", "Every file in reach", "Share files across teams.",
    )
    assert tuple(merged["source"][field] for field in _FIELDS) == ("meta", "dom", "meta")
    assert merged["video_clips"] == [clip]
    assert merged["production_directions"] == [prompt]


@pytest.mark.parametrize("copy", [
    "Make a product demo in minutes.",
    "Create a 10-second clip with one click.",
    "Build a dashboard, then share it.",
    "Plan your next launch video.",
])
def test_creative_tool_benefits_are_still_launch_copy(tmp_path, copy):
    product = ingest(None, copy, tmp_path)
    merged = merge_brief(product, parse_brief(copy, product))
    assert merged["headline"] == merged["description"] == copy
    assert not merged.get("production_directions")


def test_multiline_editing_followups_stay_out_of_the_opening_card(tmp_path):
    directions = [
        "Create a 20-second video from the supplied recording.",
        "Show the upload before the confirmation.",
        "Keep the title on screen for 3 seconds.",
    ]
    prompt = "\n".join(directions)
    product = ingest(None, prompt, tmp_path)
    merged = merge_brief(product, parse_brief(prompt, product))

    assert merged["production_directions"] == directions
    assert all(not merged.get(field) for field in (*_FIELDS, "subheadline", "demo_prompt", "stats"))
