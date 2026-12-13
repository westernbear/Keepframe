from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from ..ir.colour import hex_to_rgb8, rgb8_to_hex
from ..ir.schema import HEX_RE

_COUNT_KEYS = ("elements", "text", "sprite", "ui", "logo")


def _normalise_colour(value: object) -> str:
    if not isinstance(value, str) or not HEX_RE.fullmatch(value.strip()):
        raise ValueError("colour must be #rgb or #rrggbb")
    return rgb8_to_hex(hex_to_rgb8(value.strip()))


class PaletteEntry(BaseModel):
    color: str
    weight: float = Field(ge=0.0, allow_inf_nan=False)
    role: Literal["background", "content"]

    @field_validator("color", mode="before")
    @classmethod
    def _colour(cls, value: object) -> str:
        return _normalise_colour(value)


class TypeFace(BaseModel):
    family: str
    weight: int
    sizes: list[float] = Field(default_factory=list)
    tracking_em: list[float] = Field(default_factory=list)
    count: int = 0


class StyleDNA(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    schema_version: str = Field("keepframe.style/1", alias="schema")
    scene_id: str
    size: tuple[int, int]
    fps: float
    frames: int
    # Caps (palette 12, typography 8, durations 512) are extraction invariants, not
    # validation errors: a hand-built DNA stays round-trippable instead of failing load.
    palette: list[PaletteEntry] = Field(default_factory=list)
    typography: list[TypeFace] = Field(default_factory=list)
    ease_hist: dict[str, float] = Field(default_factory=dict)
    durations_s: list[float] = Field(default_factory=list)
    stagger_gaps_s: list[float] = Field(default_factory=list)
    entrance_starts_s: list[float] = Field(default_factory=list)
    motion_mix: dict[str, float] = Field(default_factory=dict)
    counts: dict[str, int] = Field(default_factory=dict)

    @field_validator("counts", mode="before")
    @classmethod
    def _count_keys(cls, value: object) -> dict[str, int]:
        counts = {key: 0 for key in _COUNT_KEYS}
        if isinstance(value, dict):
            counts.update(value)
        return counts


__all__ = ["PaletteEntry", "StyleDNA", "TypeFace"]
