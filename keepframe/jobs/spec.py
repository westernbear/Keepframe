from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

RETRY_CAP = 4  # render/edit retry allowance (stated to the agent, displayed by admin policy)

JOB_ARG_KEYS: dict[str, frozenset[str]] = {
    "launch": frozenset({"project_id", "workspace", "out_dir", "ref", "url", "prompt", "brand_color",
                         "size", "fps", "duration", "samples", "sound", "ocr_ref", "gpu", "logo",
                         "assets", "music", "board_path", "reuse", "demo_layout", "demo_witnesses"}),
    "analyze": frozenset({"video", "out_root", "start", "end", "workspace", "project_id", "options",
                          "scenes", "transitions", "mode"}),
    "render": frozenset({"project_root", "plan_id", "plan_digest", "scene_relative", "snapshot", "stage_manifest",
                         "stage_manifest_sha256", "scene", "html", "out", "mp4", "frames"}),
    "export": frozenset({"project_root", "plan_id", "plan_digest", "scene_relative", "snapshot", "stage_manifest",
                         "stage_manifest_sha256", "scene", "html", "out", "mp4", "frames", "package_root",
                         "lottie_plan_id", "execution_id"}),
}


def validate_job_args(kind: str, args: dict[str, Any]) -> None:
    """Fail a job loudly on args its runner would silently ignore (a typo'd key is a lost job)."""
    allowed = JOB_ARG_KEYS.get(kind)
    if allowed is None:
        raise ValueError(f"unknown job kind {kind!r}")
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise ValueError(f"unknown {kind} job args: {', '.join(unknown)}")
    if kind == "analyze":
        required = {"video", "out_root", "start", "end"}
    elif kind == "render":
        required = {"scene", "html", "out"}
    elif kind == "launch":
        required = {"out_dir"}
    elif args.get("lottie_plan_id"):
        required = {"project_root", "execution_id"}
    else:
        required = {"scene", "out"}
    missing = sorted(required - set(args))
    if missing:
        raise ValueError(f"{kind} job missing args: {', '.join(missing)}")


@dataclass
class Job:
    id: str
    kind: str
    status: str
    project_id: str
    scene_id: str | None = None
    stage: str | None = None
    detail: str | None = None
    error: str | None = None
    eta_s: int | None = None
    result: dict | None = None
    cancel_requested: bool = False

    def to_json(self) -> dict:
        return asdict(self)


@dataclass
class JobSpec:
    """JSON-serializable work unit. Cloud queues this; workers call run_job(spec)."""

    kind: str
    args: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "args": dict(self.args)}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> JobSpec:
        return cls(kind=str(data["kind"]), args=dict(data.get("args") or {}))
