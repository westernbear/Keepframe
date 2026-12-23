from __future__ import annotations
import os
from pathlib import Path
from typing import Literal
import numpy as np
from pydantic import BaseModel, Field
from ..ir.schema import Scene
from ..ir.tracks import element_bbox
from ..render.aes import inspect_bboxes
from ..render.renderer import RenderError, RenderResult
from ..analyze.composite import load_texture
from .predicates import build_context, eval_pred
from .similarity import appearance_similarity, centroid_tracks, temporal_by_id_detail

LAYER_TOLERANCE_PX = 2.0


class LayerError(BaseModel):
    element: str
    frame: int
    expected: list[float]
    actual: list[float]
    err_px: float


class VerifyReport(BaseModel):
    schema_ok: bool
    keep_results: list[dict] = Field(default_factory=list)
    keep_total: int = 0
    keep_failed: int = 0
    keep_pass_rate: float = 1.0
    layer_errors: list[LayerError] = Field(default_factory=list)
    layer_max_err_px: float = 0.0
    temporal: float | None = None
    temporal_worst: float | None = None
    temporal_worst_element: str | None = None
    appearance: float | None = None
    layer_probe_complete: bool = False
    passed: bool = False
    messages: list[str] = Field(default_factory=list)


def verify(scene: Scene, scene_dir: Path, render_result: RenderResult | None = None,
           reference: Scene | None = None, reference_dir: Path | None = None, tol_px: float = LAYER_TOLERANCE_PX, *,
           probe_backend: Literal["none", "aes"] | None = None,
           aes_bin: Path | str | None = None) -> VerifyReport:
    scene_dir = Path(scene_dir)
    rep = VerifyReport(schema_ok=True, layer_probe_complete=not scene.elements)
    probe = probe_backend if probe_backend is not None else (os.environ.get("KEEPFRAME_VERIFY_PROBE") or "aes")
    if render_result is None and scene.elements and probe == "aes":
        try:   # the default layer probe: every frame's bbox from the aes binary, then the same check below
            render_result = RenderResult(frames_dir=scene_dir, frames=list(range(scene.frames)), hashes=[],
                                         bboxes=inspect_bboxes(scene, scene_dir, aes_bin=aes_bin))
        except RenderError as e:
            rep.messages.append(f"layer probe failed: {e.code}")
    try:
        Scene.model_validate(scene.model_dump(by_alias=True))
    except Exception as e:  # pydantic ValidationError; ponytail: the text echoes the agent's own input, no paths: code it if scenes ever carry host data
        rep.schema_ok = False; rep.messages.append(f"schema: {e}")
    for el in scene.elements:
        if el.canonical.texture and not (scene_dir / el.canonical.texture).exists():
            rep.schema_ok = False; rep.messages.append(f"missing texture {el.canonical.texture} for {el.id}")
    ctx = build_context(scene)
    keep = [c for c in scene.constraints if c.keep]
    if not keep:
        rep.messages.append("no keep predicates: motion was not verified")
    for c in keep:
        ok = eval_pred(c.pred, ctx)
        rep.keep_results.append({"pred": c.pred, "passed": ok})
    rep.keep_total = len(keep)
    rep.keep_failed = sum(not r["passed"] for r in rep.keep_results)
    rep.keep_pass_rate = (rep.keep_total - rep.keep_failed) / rep.keep_total if keep else 1.0
    if render_result is not None:
        rep.layer_probe_complete = True
        for el in scene.elements:
            probes = render_result.bboxes.get(el.id)
            visible_indices = [i for i, f in enumerate(render_result.frames) if el.visible[0] <= f <= el.visible[1]]
            if not visible_indices or probes is None or len(probes) != len(render_result.frames):
                rep.layer_probe_complete = False
                continue
            if any(len(probes[i]) != 4 or not np.isfinite(probes[i]).all() for i in visible_indices):
                rep.layer_probe_complete = False
                continue
            for i, f in enumerate(render_result.frames):
                if not (el.visible[0] <= f <= el.visible[1]):
                    continue
                if len(probes[i]) != 4 or not np.isfinite(probes[i]).all():
                    rep.layer_probe_complete = False
                    continue
                exp = np.array(element_bbox(el, f, scene.size)); act = np.array(probes[i])
                err = float(np.abs(exp - act).max())
                rep.layer_max_err_px = max(rep.layer_max_err_px, err)
                if err > tol_px:
                    rep.layer_errors.append(LayerError(element=el.id, frame=f, expected=exp.tolist(), actual=act.tolist(), err_px=err))
    elif scene.elements:
        rep.messages.append("layer geometry not verified: render probes required")
    if reference is not None:
        rep.temporal, worst = temporal_by_id_detail(centroid_tracks(reference), centroid_tracks(scene))
        if worst is not None:
            rep.temporal_worst_element, rep.temporal_worst = worst
        if reference_dir is not None:
            scores = []
            for el in scene.elements:
                try:
                    ref_el = reference.element(el.id)
                except KeyError:
                    continue
                if el.canonical.texture and ref_el.canonical.texture:
                    scores.append(appearance_similarity(load_texture(Path(reference_dir) / ref_el.canonical.texture),
                                                        load_texture(scene_dir / el.canonical.texture)))
            rep.appearance = float(np.mean(scores)) if scores else None
    rep.passed = rep.schema_ok and rep.keep_pass_rate == 1.0 and rep.layer_probe_complete and rep.layer_max_err_px <= tol_px
    return rep
