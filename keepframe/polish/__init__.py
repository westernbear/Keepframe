"""Deterministic polish checks for Keepframe scenes (no VLM, no rendering)."""
from .check import Finding, autofix, check_scene

__all__ = ["Finding", "autofix", "check_scene"]
