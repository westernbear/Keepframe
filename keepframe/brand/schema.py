from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..ir.schema import validate_font_family

SCHEMA = "keepframe.brand/1"
HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")


def normalize_hex(value: object) -> str:
    """`#rgb`/`#rrggbb` lowercased and expanded to `#rrggbb`; anything else is rejected."""
    if not isinstance(value, str) or not HEX_RE.fullmatch(value):
        raise ValueError("colour must be #rgb or #rrggbb")
    value = value.lower()
    return "#" + "".join(c * 2 for c in value[1:]) if len(value) == 4 else value


class ColorEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hex: str
    weight: float = Field(ge=0.0)
    source: Literal["meta", "manifest", "css", "logo"]

    @field_validator("hex", mode="before")
    @classmethod
    def _hex(cls, value: object) -> str:
        return normalize_hex(value)


class LogoRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["json_ld", "og_image", "apple_touch", "icon", "header_img", "none"] = "none"
    file: Optional[str] = None
    format: Literal["png", "svg", "unknown"] = "unknown"
    width: Optional[int] = None
    height: Optional[int] = None


class Brand(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    schema_version: str = Field(SCHEMA, alias="schema")
    url: str
    name: str = ""
    tagline: str = ""
    description: str = ""
    logo: LogoRef = Field(default_factory=LogoRef)
    colors: list[ColorEntry] = Field(default_factory=list)
    fonts: list[str] = Field(default_factory=list)
    codes: list[str] = Field(default_factory=list)

    @field_validator("colors")
    @classmethod
    def _ranked(cls, colors: list[ColorEntry]) -> list[ColorEntry]:
        """Keep the invariant the extractor relies on: strongest first, at most eight."""
        return sorted(colors, key=lambda entry: entry.weight, reverse=True)[:8]

    @field_validator("fonts", mode="before")
    @classmethod
    def _clean_fonts(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
            raise ValueError("fonts must be a list of font family names")
        out: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str) or not item.strip():
                continue
            fam = validate_font_family(item)
            key = fam.casefold()
            if key not in seen:
                seen.add(key)
                out.append(fam)
            if len(out) >= 4:
                break
        return out


def save(brand: Brand, out_dir: Path) -> Path:
    """Write `brand.json` (schema alias, indent 2) into `out_dir` and return its path."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "brand.json"
    path.write_text(json.dumps(brand.model_dump(by_alias=True), indent=2), encoding="utf-8")
    return path
