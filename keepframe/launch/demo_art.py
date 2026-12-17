"""Conservative art direction derived from the user's own marked product capture.

This module never interprets a reference's brand, paints a state, or changes
a recorded crop, timestamp or approval. If it cannot find a stable surface or
readable free space, the renderer retains its ordinary presentation.
"""
from __future__ import annotations

from unicodedata import east_asian_width

import cv2
import numpy as np


def _hex(rgb) -> str:
    return "#" + "".join(f"{round(float(channel)):02x}" for channel in rgb)


def _luminance(rgb) -> float:
    x = np.asarray(rgb) / 255.
    v = np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4)
    return float(v @ [.2126, .7152, .0722])


def _ratio(a, b) -> float:
    low, high = sorted((_luminance(a), _luminance(b)))
    return (high + .05) / (low + .05)


def _perimeter(image):
    if not isinstance(image, np.ndarray) or image.ndim != 3 or image.shape[2] != 3 or min(image.shape[:2]) < 40:
        return None
    # The interior may contain UI data, a photo or an unrelated document.
    # Sample only the chroma from the recorded application surround.
    reduced = cv2.resize(image, (160, 90), interpolation=cv2.INTER_AREA)
    border = np.concatenate((reduced[:6].reshape(-1,3), reduced[-6:].reshape(-1,3),
                             reduced[6:-6,:8].reshape(-1,3), reduced[6:-6,-8:].reshape(-1,3)))
    median = np.median(border, axis=0)
    agreement = (np.max(np.abs(border - median), axis=1) < 23).mean()
    return median[::-1] if agreement >= .55 else None


def frame_surface(*images) -> dict | None:
    """Sample two or more stable decoded UI perimeters; avoid isolated cuts or poster tint."""
    surfaces = [_perimeter(frame) for frame in images]
    if len(surfaces) < 2 or any(item is None for item in surfaces):
        return None
    sample = np.asarray(surfaces)
    if float(np.ptp(sample, axis=0).max()) > 21:
        return None
    color = np.median(sample, axis=0)
    light = _luminance(color) >= .29
    neutral = np.full(3, 255. if light else 0.)
    # Visually separate the editorial surface from captured pixels; keep the
    # hue family and polarity without treating a full screenshot as a brand kit.
    bg = .71 * color + .29 * neutral
    ink = .12 * color + .88 * (255. - neutral)
    if _ratio(bg, ink) < 7.05:
        for i in range(1,9):
            candidate = ((1. - .1*i) * bg) + .1*i * neutral
            if _ratio(candidate, ink) >= 7.05:
                bg = candidate
                break
    if _ratio(bg, ink) < 7.05:
        return None
    surface = .935 * bg + .065 * ink
    line = .82 * bg + .18 * ink
    # Guard the rounded color values sent to the renderer, not just float math.
    contrast = _ratio(np.rint(bg), np.rint(ink))
    return {"background":_hex(bg), "foreground":_hex(ink), "surface":_hex(surface), "line":_hex(line),
            "polarity":"light" if light else "dark", "contrast":round(contrast,2)}


def _advance(text: str) -> float:
    return sum(.34 if ch.isspace() else 1.05 if east_asian_width(ch) in {"W","F"}
               else .68 if ch.isupper() else .58 for ch in text)


def opening_placement(size, text: str, protected) -> dict | None:
    """Reserve one left-aligned short headline in genuine empty space above the evidence."""
    if not protected or not text or not text.strip():
        return None
    w,h = size
    x = max(.07, min(rect[0] for rect in protected))
    room = min(.93, max(rect[0]+rect[2] for rect in protected)) - x
    lower = min(rect[1] for rect in protected) - .035
    upper = max(.085, lower-.21)
    band_h = lower-upper
    if room < .42 or band_h <= 0:
        return None
    nominal = max(.049*w, min(w,h) * (.084 if h > w else .075))
    for scale in (1.,.93,.86,.79,.72):
        px = round(nominal*scale,2)
        if px/w*320. < 14.5:
            break
        max_width = room*w
        tokens = text.split()
        if any(px*_advance(word) > max_width for word in tokens):
            continue
        line, lines = "", 1
        for tok in tokens:
            nxt = (line+" "+tok).strip()
            if px*_advance(nxt) > max_width:
                lines += 1
                line = tok
            else:
                line = nxt
        if lines <= 2 and (lines*1.13*px + .012*h) <= band_h*h:
            return {"box":[round(i,6) for i in (x,upper,room,band_h)], "font_px":px, "max_lines":lines}
    return None


def stage_presentation(size, before, after, observed_navigation, opening=None, panes=None) -> dict | None:
    if not (old := frame_surface(*before)):
        return None
    new = frame_surface(*after) if observed_navigation else None
    presentation = {"before":old, "after":new or old, "source":"stable_original_capture_perimeter"}
    if new and new != old:
        presentation["switch_on"] = "observed_native_outcome"
    views = [pane["viewport"] for pane in (panes or [])]
    if opening and (lockup := opening_placement(size, opening["text"], views)):
        presentation["lockup"] = {**lockup, "text":opening["text"]}
    if len(views) == 2:
        x = max(.04,min(r[0] for r in views)-.025)
        y = max(.06,min(r[1] for r in views)-.025)
        right = min(.96,max(r[0]+r[2] for r in views)+.025)
        bottom = min(.89,max(r[1]+r[3] for r in views)+.025)
        if ((right-x)*(bottom-y) <= .59 and
                all(x<=a+1e-8 and y<=b+1e-8 and right>=a+w-1e-8 and bottom>=b+h-1e-8 for a,b,w,h in views)):
            presentation["group_viewport"] = [round(i,6) for i in (x,y,right-x,bottom-y)]
    return presentation


def final_theme(base: dict | None, presentation: dict) -> dict:
    """Carry the exact art direction from the last native result into the close."""
    palette = presentation["after"]
    theme = {**(base or {}),"bg":palette["background"],"fg":palette["foreground"],
             "surface":palette["surface"],"line":palette["line"],
             "primary":palette["foreground"],"hl":palette["foreground"]}
    theme.pop("transparent_bg", None)
    return theme
