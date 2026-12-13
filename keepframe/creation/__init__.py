from __future__ import annotations

from .plan import build_plan, fallback_plan, llm_plan
from .schema import ContentPlan, Recolor, Replacement, save_plan

__all__ = [
    "ContentPlan",
    "Recolor",
    "Replacement",
    "apply_brand_accent",
    "build_plan",
    "create_scene",
    "fallback_plan",
    "fit_texts",
    "llm_plan",
    "save_plan",
]


def __getattr__(name: str):
    # Lazy: create_scene pulls in the edit raster stack (playwright via SVG rasterisation);
    # importing the schema/planner alone stays light.
    if name == "create_scene":
        from .apply import create_scene

        return create_scene
    if name == "fit_texts":
        from .fit import fit_texts

        return fit_texts
    if name == "apply_brand_accent":
        from .colour import apply_brand_accent

        return apply_brand_accent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
