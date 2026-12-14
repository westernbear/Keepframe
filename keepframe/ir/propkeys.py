"""Analysis props keys: element props are keyed by kind prefix + track id — `m<id>` mover, `t<id>` text,
`s<id>` shape, `o<id>` object, `solid<n>` 3D candidate, `title_<text key>` merged title. Keys starting
with `_` carry stage messages/metadata, not elements. The format is persisted in stages/props.pkl;
parse it here instead of re-deriving it at each call site."""
from __future__ import annotations


def element_keys(props: dict) -> list[str]:
    return [k for k in props if not k.startswith("_")]


def is_title_key(key: str) -> bool:
    return key.startswith("title_")


def key_kind(key: str) -> str:
    if is_title_key(key):
        return "title"
    if key.startswith("solid"):
        return "solid"
    return {"m": "mover", "t": "text", "s": "shape", "o": "object"}.get(key[:1], "other")


def key_num(key: str) -> int:
    """The numeric id in a kind-prefixed key (`o12` -> 12, `solid3` -> 3, titles recurse)."""
    if key.startswith("solid"):
        return int(key[5:])
    if is_title_key(key):
        return key_num(key.removeprefix("title_"))
    return int(key[1:])
