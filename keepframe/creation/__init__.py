from __future__ import annotations

__all__ = ["create_scene"]


def __getattr__(name: str):
    # Lazy: create_scene pulls in the edit raster stack (playwright via SVG rasterisation);
    # importing the schema/planner alone stays light.
    if name == "create_scene":
        from .apply import create_scene

        return create_scene
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
