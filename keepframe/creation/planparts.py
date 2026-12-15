"""Creation-plan primitives shared by the planners and the narrative planner: text slots,
noise filtering, chronological waves and the brand subset the LLM planners see."""
from __future__ import annotations

from typing import Optional

from ..brand.schema import Brand
from ..ir.schema import Element, Scene
from ..ir.tracks import element_bbox


def _is_noise_text(text: str | None) -> bool:
    """True for obvious OCR gibberish: empty/punctuation-only, repeated single character
    (>= 3 chars like 'hhhh'), or lowercase consonant-only tokens >= 4 letters (e.g. 'obppg')."""
    s = " ".join((text or "").split()).strip()
    if not s:
        return True
    alnum = [ch for ch in s if ch.isalnum()]
    if not alnum:
        return True
    if len(alnum) >= 3 and len({ch.casefold() for ch in alnum}) == 1:
        return True
    letters = [ch for ch in s if ch.isascii() and ch.isalpha()]
    if len(letters) >= 4 and len(letters) == len(alnum) and not s.isupper():
        if not any(ch.lower() in "aeiouy" for ch in letters):
            return True
    return False

def _font_size(el: Element) -> float:
    font = el.canonical.font
    return float((font.size_px if font is not None else None) or 32.0)

def _slots(scene: Scene) -> list[tuple[Element, str | None]]:
    """Group-aware text slots: one slot per `text_fragments` group (complete, with a text member) — its
    representative is the group's first text member in member order, as in edit.targets' `group_items`, and
    its whole string is the pieces' texts joined by single spaces in x order at each piece's visible[0]
    (session.brief's `group_lines` spelling) — plus every standalone text element (not a member of any
    `text_fragments` group) as its own slot. Ordered by (-representative font size, visible[0], id), the
    planners' existing order. ponytail: an element in two text_fragments groups is only the first group's
    representative; overlapping groups are not resolved further."""
    present = {el.id: el for el in scene.elements}
    grouped = {m for g in scene.groups if g.reason == "text_fragments" for m in g.members}
    slots: list[tuple[Element, str | None]] = []
    seen_reps: set[str] = set()
    for g in scene.groups:
        if g.reason != "text_fragments":
            continue
        members = [present.get(m) for m in g.members]
        if None in members:
            continue
        rep = next((el for el in members if el is not None and el.kind == "text"), None)
        if rep is None or rep.id in seen_reps:
            continue
        seen_reps.add(rep.id)
        pieces = sorted((el for el in members if el is not None and el.canonical.text),
                        key=lambda el: element_bbox(el, el.visible[0])[0])
        whole = " ".join(" ".join(el.canonical.text.split()) for el in pieces if el.canonical.text)
        slots.append((rep, whole))
    for el in scene.elements:
        if el.kind == "text" and el.canonical.text and el.canonical.text.strip() and el.id not in grouped:
            slots.append((el, el.canonical.text))
    slots.sort(key=lambda slot: (-_font_size(slot[0]), slot[0].visible[0], slot[0].id))
    return slots

def _logo_element_id(scene: Scene) -> Optional[str]:
    # Labelled logo elements win; synthetic reference scenes name the logo sprite by id instead.
    for el in scene.elements:
        if el.label == "logo":
            return el.id
    for el in scene.elements:
        if el.id == "logo":
            return el.id
    return None

def _clip(text: str, limit: int) -> str:
    return text.strip()[:limit].strip()

def _chronological_waves(elements: list[Element], fps: float, *, target_waves: int = 0) -> list[list[Element]]:
    """Chronological beat windows (review #3): slots sorted by visible[0], clustered into waves where
    consecutive starts are <= 1.0s apart (polish/check.py's wave gap rule), each wave internally in
    size-descending order (planners' existing order). When `target_waves > 1` and a single dense wave
    spans > 1.5s, partition chronologically into up to `target_waves` balanced buckets so later
    narrative beats still execute. A non-positive fps puts every slot in one wave."""
    ordered = sorted(elements, key=lambda el: (el.visible[0], el.id))
    waves: list[list[Element]] = []
    prev_start: int | None = None
    for el in ordered:
        gap_s = (el.visible[0] - prev_start) / fps if (fps and fps > 0 and prev_start is not None) else 0.0
        if prev_start is None or gap_s > 1.0:
            waves.append([])
        waves[-1].append(el)
        prev_start = el.visible[0]
    if len(waves) == 1 and target_waves > 1 and fps and fps > 0 and len(ordered) >= target_waves:
        span_s = (ordered[-1].visible[0] - ordered[0].visible[0]) / fps
        if span_s > 1.5:
            n = len(ordered)
            k = min(target_waves, n)
            waves = [w for w in (ordered[(i * n) // k:((i + 1) * n) // k] for i in range(k)) if w]
    for wave in waves:
        wave.sort(key=lambda el: (-_font_size(el), el.visible[0], el.id))
    return waves

def _brand_subset(brand: Brand) -> dict:
    return {
        "name": brand.name,
        "tagline": brand.tagline,
        "description": brand.description,
        "colors": [entry.hex for entry in brand.colors],
    }

