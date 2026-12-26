"""Track screen-space motion. A moving control alone is not evidence of a camera move."""
from __future__ import annotations

import math

import cv2
import numpy as np


def measure_pair(a: np.ndarray, b: np.ndarray) -> dict:
    """Estimate a similarity about the frame centre, with translation in viewport units.

    Use forward/backward checks to drop disappearing features. Require consensus
    in both dimensions and across the field before moving the entire composition.
    """
    h, w = a.shape
    if cv2.norm(a, b, cv2.NORM_L1) / (h * w) < 0.25:
        return {"scope": "still"}
    unknown = {"scope": "unknown"}
    points = cv2.goodFeaturesToTrack(a, 180, 0.01, max(3, min(w, h) // 30), blockSize=5)
    if points is None or len(points) < 6:
        return unknown
    opts = dict(winSize=(19, 19), maxLevel=3)
    tracked, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, points, None, **opts)
    back, ok2, _ = cv2.calcOpticalFlowPyrLK(b, a, tracked, None, **opts)
    keep = ((ok & ok2).ravel() > 0) & (np.linalg.norm((back - points)[:, 0], axis=1) < 1.5)
    src, dst = points[keep, 0], tracked[keep, 0]
    if len(src) < max(6, len(points) * .25):
        return unknown
    center = np.array([w / 2, h / 2])
    x, y = src - center, dst - center
    matrix, mask = cv2.estimateAffinePartial2D(x, y, method=cv2.RANSAC, ransacReprojThreshold=1.5)
    if matrix is None:
        return unknown
    use = mask.ravel().astype(bool)
    inliers = int(use.sum())
    if inliers < 6:
        return unknown
    span = np.ptp(src[use], axis=0) / [w, h]
    hull = cv2.contourArea(cv2.convexHull(src[use])) / (w * h)
    wide = hull >= .15 and min(span) >= .35
    confidence = float(use.mean())
    scale = float(np.hypot(*matrix[:, 0]))
    theta = math.degrees(math.atan2(matrix[1, 0], matrix[0, 0]))
    delta = matrix[:, 2] / [w, h]
    if not 0.5 < scale < 2 or not np.isfinite(matrix).all():
        return unknown
    # Residuals must be spatially coherent to be a perspective cue. A planar
    # homography is still ambiguous with respect to a 3D orbit or a moving panel.
    residual = np.linalg.norm(x @ matrix[:, :2].T + matrix[:, 2] - y, axis=1)
    perspective = False
    if len(src) >= 12 and np.percentile(residual, 75) > 1:
        hom, valid = cv2.findHomography(x, y, cv2.RANSAC, 1.5)
        if hom is not None and valid.mean() >= .7:
            mapped = cv2.perspectiveTransform(x[:, None, :], hom)[:, 0]
            error = np.linalg.norm(mapped - y, axis=1)
            perspective = bool(np.linalg.norm(hom[2, :2] * [w, h]) > .01
                               and np.median(error) < .6 * np.median(residual))
    if confidence < .6 and not perspective:
        return {"scope": "mixed"}
    if max(abs(delta)) < .002 and abs(theta) < .15 and abs(scale - 1) < .003 and not perspective:
        return {"scope": "local" if np.percentile(residual, 90) > 1.5 else "still"}
    return {
        "scope": "global" if wide and confidence >= .6 else "local",
        "dx": round(float(delta[0]), 5), "dy": round(float(delta[1]), 5),
        "scale": round(scale, 5), "rotation": round(theta, 3),
        "coverage": round(hull, 3), "consensus": round(confidence, 3),
        "perspective_cue": perspective,
    }


def camera_path(grays: list[np.ndarray], fps: float) -> dict:
    """Compose frame-to-frame transforms and invert the aes camera convention.

    Frames are uint8. An uncertain correspondence is a hold, never a jump.
    """
    if len(grays) < 2:
        return {"share": 0.0, "moves": [], "keys": [], "observations": {}}
    h, w = grays[0].shape
    transform = np.eye(3)
    moves: set[str] = set()
    counts: dict[str, int] = {}
    keys = [[0.0, 0.0, 0.0, 1.0, 0.0]]
    peak = 0.0
    prev_angle = 0.0
    for i, (a, b) in enumerate(zip(grays, grays[1:]), 1):
        try:
            obs = measure_pair(a, b)
        except cv2.error:
            obs = {"scope": "unknown"}
        scope = obs["scope"]
        counts[scope] = counts.get(scope, 0) + 1
        if obs.get("perspective_cue"):
            moves.add("perspective_cue")
        if scope != "global":
            continue
        dx, dy, z, angle = (obs[k] for k in ("dx", "dy", "scale", "rotation"))
        if abs(z - 1) > .005:
            moves.add("push_in" if z > 1 else "pull_out")
        if abs(angle) > .25:
            moves.add("roll")
        if max(abs(dx), abs(dy)) > .005:
            moves.add(("right" if dx > 0 else "left") if abs(dx) >= abs(dy) else ("down" if dy > 0 else "up"))
        speed = math.hypot(dx, dy) * fps
        peak = max(peak, speed)
        if speed >= 1:
            moves.add("whip_candidate")
        rad = math.radians(angle)
        u, v = z * math.cos(rad), z * math.sin(rad)
        candidate = np.array([[u, -v, dx * w], [v, u, dy * h], [0, 0, 1]]) @ transform
        zoom = math.hypot(candidate[0, 0], candidate[1, 0])
        if not .1 <= zoom <= 10:
            continue
        transform = candidate
        offset = -np.linalg.solve(transform[:2, :2], transform[:2, 2]) / [w, h]
        prev_angle -= angle
        if (i - 1) / fps > keys[-1][0] + .5 / fps:
            keys.append([round((i - 1) / fps, 5), *keys[-1][1:]])
        keys.append([round(i / fps, 5), round(float(offset[0]), 5), round(float(offset[1]), 5),
                     round(zoom, 5), round(prev_angle, 3)])
    return {
        "share": round(counts.get("global", 0) / (len(grays) - 1), 4),
        "moves": sorted(moves), "peak_viewports_s": round(peak, 3), "observations": counts,
        "keys": keys if len(keys) > 1 else [],
    }
