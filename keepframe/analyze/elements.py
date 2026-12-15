"""Scene elements built from analysis props: pinning uploaded fonts into the scene assets and
writing each element's texture/raw track artifacts beside it."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import cv2
import numpy as np

from ..ir.schema import (PROPS, Canonical, Element, GlyphReveal, Keyframe, TextStyle, TextureMeta, Track)
from ..log import describe, get, scrub_paths
from .keyframes import fill_gaps, tracks_from_raw
from ..ir.propkeys import element_keys

log = get("keepframe.analyze")


def _font_registry(sd: Path):
    """The project's fonts (uploads + bundled) for a scene directory `<root>/scenes/<id>`; bundled only elsewhere."""
    from ..fonts.registry import FontRegistry
    sd = Path(sd)
    try:
        return FontRegistry.for_project(sd.parent.parent if sd.parent.name == "scenes" else None)
    except Exception as e:   # an unreadable font index: bundled fonts only
        log.warning("project fonts unusable (%s); bundled fonts only", describe(e))
        return FontRegistry()

def _pin_font(font, sd: Path, registry):
    """An uploaded face the analysis chose, copied into the scene's flat assets (`assets/font-<sha16>.<ext>`, which
    render plans pin) and named by `FontGuess.file`; the guess unchanged otherwise or on any error."""
    if font is None or font.source != "uploaded":
        return font
    from ..fonts.upload import pin_face
    try:
        face = registry.face(font.family_guess, font.weight)
        asset = pin_face(sd, face)
    except Exception as e:   # fail soft: the composer still finds the family in the project's registry
        log.warning("uploaded font %s not copied into the scene: %s", font.family_guess, scrub_paths(e))
        return font
    if asset is None:
        return font
    static = face.weight_range[0] == face.weight_range[1]
    return font.model_copy(update={"file": asset, "source": "uploaded",
                                   "postscript": face.postscript if static else font.postscript})

def _write_replacing(path: Path, write) -> None:
    """`write(tmp)` into a temporary beside `path` (made by the writer: the usual file mode), then os.replace: a name
    that is a hard link (an edit candidate's view of the scene's assets) is replaced, never written through."""
    import threading
    tmp = path.with_name(f".{path.stem}.{os.getpid()}.{threading.get_ident()}.tmp{path.suffix}")
    try:
        write(tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

def _elements_from_props(props: dict, sd: Path, ids: dict) -> tuple[list[Element], dict[str, np.ndarray]]:
    keys = element_keys(props)
    keys.sort(key=lambda k: (props[k]["first"], float(np.nanmean(props[k]["raw"][:, 0]))))
    elements, raws = [], {}
    from ..fonts.upload import sweep_scene_assets
    sweep_scene_assets(sd)   # an interrupted font copy left behind
    registry = _font_registry(sd) if any(getattr(props[k].get("font"), "source", None) == "uploaded" for k in keys) else None
    for k in keys:
        eid = ids.get(k) or f"e{len(ids) + 1}"
        ids[k] = eid
        p = props[k]
        raw_full = fill_gaps(p["raw"])
        valid = np.flatnonzero(~np.isnan(raw_full[:, 0]))
        first, last = int(valid[0]), int(valid[-1])
        tracks, fe = tracks_from_raw(raw_full[first:last + 1], first, p["canon"].shape[:2])
        (sd / "assets").mkdir(parents=True, exist_ok=True)
        _write_replacing(sd / "assets" / f"{eid}.png",
                         lambda t: cv2.imwrite(str(t), cv2.cvtColor(p["canon"], cv2.COLOR_RGBA2BGRA)))
        _write_replacing(sd / "assets" / f"{eid}_raw.npz", lambda t: np.savez_compressed(
            t, raw=raw_full, first=first, cols=np.array(PROPS[:raw_full.shape[1]])))
        h, w = p["canon"].shape[:2]   # textures v2 pad the canonical by 2p; centre and anchor stay
        meta = p.get("texture_meta")
        video = None
        if p.get("video") and (sd / p["video"]).is_file():   # a video sprite: its WebM beside the poster
            video = f"assets/{eid}.video.webm"
            try:
                _write_replacing(sd / video, lambda t: shutil.copyfile(sd / p["video"], t))
            except OSError as e:   # fail soft: the still sprite, its code, lower confidence (props.pkl keeps the try)
                log.warning("video sprite %s not copied: %s", eid, describe(e))
                (sd / video).unlink(missing_ok=True)
                video = None
                p.pop("video")
                p["video_error"] = "video_failed"
        canonical = Canonical(width=w, height=h, texture=f"assets/{eid}.png", video=video,
                              text=p.get("text"), font=_pin_font(p.get("font"), sd, registry), color=p.get("color"),
                              style=TextStyle(**p["style"]) if p.get("style") else None,
                              texture_meta=TextureMeta(**meta) if meta else None,
                              glyphs=GlyphReveal(**p["glyphs"]) if p.get("glyphs") else None)
        elements.append(Element(id=eid, kind=p["kind"], canonical=canonical, visible=(first, last), tracks=tracks,
                                z=Track(keys=[Keyframe(t=0, v=p.get("z", 0))]), raw=f"assets/{eid}_raw.npz", fit_error=fe,
                                pending_asset=p.get("pending_asset")))
        raws[eid] = raw_full
    return elements, raws

