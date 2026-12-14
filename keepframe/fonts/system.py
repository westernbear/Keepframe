"""System fonts via fontconfig (`fc-match`): face lookup and family-name resolution.
The bundled/uploaded registry lives in `keepframe.fonts.registry`; this is the host fallback."""
from __future__ import annotations

import functools
import shutil
import subprocess
from pathlib import Path


def _fc(fmt: str, family: str, hangul: bool = False) -> str | None:
    if shutil.which("fc-match") is None:
        return None
    pattern = f"{family}:lang=ko" + (":charset=ac00" if hangul else "")
    try:
        out = subprocess.run(["fc-match", "-f", fmt, pattern], capture_output=True, text=True, timeout=5)
    except (subprocess.SubprocessError, OSError):
        return None
    value = out.stdout.strip()
    return value if out.returncode == 0 and value else None

@functools.lru_cache(maxsize=64)
def font_match(family: str, hangul: bool) -> tuple[str, int]:
    value = _fc("%{file}\n%{index}", family, hangul)
    if value:
        parts = value.rsplit("\n", 1)
        if len(parts) == 2 and Path(parts[0]).is_file():
            try:
                return parts[0], int(parts[1])
            except ValueError:
                pass
    # Exceptions are not cached, so a transient lookup failure can recover.
    raise LookupError("fontconfig did not return a font file and face index")

def font_path(family: str = "sans-serif", hangul: bool = False) -> str | None:
    try:
        return font_match(family, hangul)[0]
    except LookupError:
        return None


font_path.cache_clear = font_match.cache_clear


@functools.lru_cache(maxsize=64)
def _families(family: str) -> tuple[str, ...]:
    value = _fc("%{family}", family)
    names = tuple(name.strip() for name in (value or "").split(",") if name.strip())
    if not names:
        raise LookupError("fontconfig did not return family names")
    return names

def resolve_families(family: str) -> tuple[str, ...]:
    try:
        return _families(family)
    except LookupError:
        return ()

def resolve_family(family: str) -> str | None:
    names = resolve_families(family)
    return names[0] if names else None

resolve_families.cache_clear = _families.cache_clear
resolve_family.cache_clear = _families.cache_clear


