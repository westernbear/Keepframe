from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..ir.schema import HEX_RE

SCHEMA = "keepframe.plan/1"


def _normalise_hex(value: object) -> str:
    """`#rgb`/`#rrggbb` lowercased and expanded to `#rrggbb`; anything else is rejected."""
    if not isinstance(value, str) or not HEX_RE.fullmatch(value.strip()):
        raise ValueError("colour must be #rgb or #rrggbb")
    value = value.strip().lower()
    return "#" + "".join(c * 2 for c in value[1:]) if len(value) == 4 else value


def _element_id(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("element_id must be a string")
    value = value.strip()
    if not 1 <= len(value) <= 128:
        raise ValueError("element_id must be 1..128 characters")
    return value


class Replacement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    element_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=200)

    @field_validator("element_id", mode="before")
    @classmethod
    def _id(cls, value: object) -> str:
        return _element_id(value)

    @field_validator("text", mode="before")
    @classmethod
    def _text(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("text must be a string")
        value = value.strip()
        if not 1 <= len(value) <= 200:
            raise ValueError("text must be 1..200 characters after strip")
        return value


class Recolor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    element_id: str = Field(min_length=1, max_length=128)
    hex: str

    @field_validator("element_id", mode="before")
    @classmethod
    def _id(cls, value: object) -> str:
        return _element_id(value)

    @field_validator("hex", mode="before")
    @classmethod
    def _hex(cls, value: object) -> str:
        return _normalise_hex(value)


class ContentPlan(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    schema_version: str = Field(SCHEMA, alias="schema")
    replacements: list[Replacement] = Field(default_factory=list)
    logo_element: Optional[str] = None
    recolor: list[Recolor] = Field(default_factory=list)
    source: Literal["llm", "fallback"] = "fallback"
    notes: str = ""

    @field_validator("replacements")
    @classmethod
    def _unique_replacements(cls, replacements: list[Replacement]) -> list[Replacement]:
        ids = [r.element_id for r in replacements]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate element_id in replacements")
        return replacements


def save_plan(plan: ContentPlan, path: Path) -> Path:
    """Write `plan` as JSON (schema alias, indent 2) to `path` and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan.model_dump(by_alias=True), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


__all__ = ["SCHEMA", "ContentPlan", "Recolor", "Replacement", "save_plan"]
