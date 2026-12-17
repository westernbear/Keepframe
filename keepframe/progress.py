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

LAUNCH_STAGES = ("ingest", "blueprint", "storyboard", "qc", "render", "sound", "verify")

StageFn = Callable[[str, str | None], None]
_on_stage: contextvars.ContextVar[StageFn | None] = contextvars.ContextVar("keepframe_stage", default=None)
log = get("keepframe.analyze")


def bind_stage(fn: StageFn | None):
    return _on_stage.set(fn)


def reset_stage(token) -> None:
    _on_stage.reset(token)


def remaining_eta(stage: str, total: int | None, stages: tuple[str, ...] = STAGES) -> int | None:
    if not total:
        return total
    if stage not in stages:
        return total
    left = len(stages) - stages.index(stage)
    return max(1, int(round(total * left / len(stages))))


def report_stage(name: str, detail: str | None = None) -> None:
    _report(name, detail, STAGES, log)


def report_launch_stage(name: str, detail: str | None = None) -> None:
    _report(name, detail, LAUNCH_STAGES, get("keepframe.launch"))


def _report(name: str, detail: str | None, stages: tuple[str, ...], logger) -> None:
    if name not in stages:
        raise ValueError(f"unknown stage {name!r}; stages are {', '.join(stages)}")
    extra = f" {detail}" if detail else ""
    logger.info("stage=%s%s", name, extra)
    fn = _on_stage.get()
    if fn:
        fn(name, detail)
