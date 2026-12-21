from __future__ import annotations

import contextvars
from collections.abc import Callable

from keepframe.log import get

STAGES = (
    "frames",
    "background",
    "text",
    "regions",
    "tracking",
    "plate",
    "solids",
    "sprites",
    "keyframes",
    "semantics",
    "constraints",
    "report",
)

LAUNCH_STAGES = (
    "ingest",
    "blueprint",
    "storyboard",
    "qc",
    "render",
    "sound",
    "verify",
)
VALID_STAGES = frozenset((*STAGES, *LAUNCH_STAGES))

StageFn = Callable[[str, str | None], None]
_on_stage: contextvars.ContextVar[StageFn | None] = contextvars.ContextVar("keepframe_stage", default=None)
log = get("keepframe.analyze")


def bind_stage(fn: StageFn | None):
    return _on_stage.set(fn)


def reset_stage(token) -> None:
    _on_stage.reset(token)


def remaining_eta(stage: str, total: int | None) -> int | None:
    if not total:
        return total
    seq = STAGES if stage in STAGES else (LAUNCH_STAGES if stage in LAUNCH_STAGES else None)
    if seq is None:
        return total
    left = len(seq) - seq.index(stage)
    return max(1, int(round(total * left / len(seq))))


def report_stage(name: str, detail: str | None = None) -> None:
    if name not in VALID_STAGES:
        raise ValueError(f"unknown stage {name!r}; stages are {', '.join((*STAGES, *LAUNCH_STAGES))}")
    extra = f" {detail}" if detail else ""
    log.info("stage=%s%s", name, extra)
    fn = _on_stage.get()
    if fn:
        fn(name, detail)
