"""Edit targets: what an edit may ask for (the Target model and its value rules) and how targets
on members of a text-fragments group expand to the group."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..ir.schema import Scene, validate_font_family
from ..ir.tracks import element_bbox

Prop = Literal["text", "color", "texture", "model", "background", "font", "timing"]

_HEX_FULL = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})")

_ATTACHMENT = re.compile(r"attachment(?::([1-9]))?")

def attachment_index(value: str | None) -> int | None:
    """0-based index of an 'attachment' / 'attachment:N' value (N is 1-based), else None."""
    m = _ATTACHMENT.fullmatch(value or "")
    return int(m[1] or 1) - 1 if m else None

def _norm_hex(h: str) -> str:
    h = h.lower()
    if len(h) == 4:
        return "#" + "".join(c * 2 for c in h[1:])
    return h

class Target(BaseModel):
    element: str | None = Field(default=None, description="장면 브리프의 요소 id(예: e12). background와 장면 전체 timing에는 비워 둔다(장면 id 's1'을 넣지 않는다)")
    property: Prop = Field(description="허용된 편집: text(문구), color(요소 색), texture(이미지), model(3D 모델), background(배경색), font(폰트), timing(속도·지연).")
    value: str | None = Field(default=None, max_length=500, description="text: 새 문구, color: #rrggbb, background: #rrggbb 또는 첨부한 PNG를 새 배경 이미지로 쓰려면 'attachment', font: 폰트 패밀리, texture: 생성 설명 또는 'attachment', model: 참조 크롭으로 생성하려면 'reference', 새 생성 설명 또는 'attachment'. 첨부가 여러 개면 'attachment:2'처럼 N번째 첨부를 고른다('attachment'는 첫 번째).")
    mode: Literal["replace", "tint"] | None = Field(default=None, exclude_if=lambda v: v is None, description="background 색 편집 전용: replace(기본, 배경 전체를 단색으로 교체) 또는 tint(그림·그라데이션 배경의 밝고 어두운 결을 유지한 채 그 색을 입힌 새 이미지로 교체).")
    weight: int | None = Field(default=None, ge=100, le=900, description="폰트 굵기(100~900, 400=보통, 700=굵게).")
    speed: float | None = Field(default=None, gt=0.1, le=10, description="timing 속도 배율(1=원래 속도, 2=2배 빠르게).")
    delay: float | None = Field(default=None, ge=-30, le=30, description="timing 지연 시간(초). 요소별 timing에만 사용하며 음수는 앞당긴다.")

    @model_validator(mode="after")
    def _shape(self):
        if self.element is not None and not self.element.strip():
            self.element = None
        if self.property == "text" and (not self.value or not self.value.strip()):
            raise ValueError("text value is required")
        if self.property == "background" and self.element is not None:
            raise ValueError("background targets have no element")
        if self.property == "timing":
            if self.speed is None and self.delay is None:
                raise ValueError("timing needs speed or delay")
            if self.element is None and self.delay is not None:
                raise ValueError("delay needs an element")
        if self.mode is not None and (self.property != "background" or attachment_index(self.value) is not None):
            raise ValueError("mode applies to a background colour only")
        if self.property == "background" and attachment_index(self.value) is not None:
            pass
        elif self.property in ("color", "background"):
            if not self.value or not _HEX_FULL.fullmatch(self.value):
                raise ValueError("color value must be #rrggbb")
            self.value = _norm_hex(self.value)
        if self.property == "font":
            if self.value is not None:
                self.value = self.value.strip() or None
            if not (self.value or self.weight):
                raise ValueError("font needs a family or weight")
            if self.value:
                self.value = validate_font_family(self.value)
        return self

def group_items(scene: Scene, items: list) -> tuple[list, set[str]]:
    """D16: an item on a member of a `text_fragments` group acts on the group (once per group and property): text goes
    to its first text member (the text items on the group, joined by a space in their members' x order) and the other
    members are dropped; colour goes to every member, font to every text member, timing to every member about the
    group's first frame (each member's delay takes its start's offset). Other items, and items on a group with a
    member gone or no text member left, stay as they are. Returns the items and the ids a group retext drops."""
    present = {e.id: e for e in scene.elements}
    group_of = {m: g for g in scene.groups if g.reason == "text_fragments" for m in g.members}
    out, dropped, seen = [], set(), set()
    for t in items:
        g = group_of.get(t.element)
        els = [present.get(m) for m in g.members] if g is not None else []
        texts = [e.id for e in els if e is not None and e.kind == "text"]
        if g is None or t.property not in ("text", "color", "font", "timing") or None in els or not texts:
            out.append(t)
            continue
        if (g.id, t.property) in seen:
            continue
        seen.add((g.id, t.property))
        if t.property == "text":
            words = sorted((u for u in items if u.property == "text" and group_of.get(u.element) is g),
                           key=lambda u: element_bbox(present[u.element], present[u.element].visible[0])[0])
            out.append(t.model_copy(update={"element": texts[0], "value": " ".join(u.value.strip() for u in words)}))
            dropped |= set(g.members) - {texts[0]}
        elif t.property == "timing":
            start, speed = min(e.visible[0] for e in els), t.speed or 1.0
            out += [t.model_copy(update={"element": e.id, "delay": (t.delay or 0) + (e.visible[0] - start) * (1 / speed - 1) / scene.fps})
                    for e in els]
        else:
            out += [t.model_copy(update={"element": m}) for m in (texts if t.property == "font" else g.members)]
    return out, dropped

