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
