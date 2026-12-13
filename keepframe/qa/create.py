"""Synthetic creation gate: reference scene + brand fixture → created scene → style metrics.

Creation inherits the reference by construction (elements, tracks, visibility and timing are
copied; only text copy, the logo texture and explicitly requested colours change), so identity
of structure, ease histogram, durations, stagger, typography and motion mix is a correctness
gate, not a fitted threshold: any drift means the copy step lost something. Repo CLAUDE.md
section 3 forbids thresholds fitted to eval clips, so only two numeric bounds are used, both
documented sanity bounds rather than tuned values:

- ``palette_distance < 8.0``: CIELAB ΔE weighted by matched palette weight. Text re-rendering
  moves each text box's area slightly and the logo becomes a different image, so a small mean
  shift is expected; 8.0 is a coarse upper bound for "same palette", far below the distance a
  genuinely different palette produces.
- ``originality_text_overlap < 0.2``: character 3-gram Jaccard between reference and created
  copy. New copy must not reuse the reference copy; 0.2 tolerates incidental short overlaps.

Every row writes ``metrics.json`` and ``summary.md`` under ``out``; nothing touches ``eval/``.
"""
from __future__ import annotations

import json
import platform
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from ..brand.schema import Brand, LogoRef, save as save_brand
from ..creation.apply import create_scene
from ..creation.plan import fallback_plan
from ..ir.store import save_scene
from ..ir.synth import make_reference_scene, render_frames
from ..polish.check import check_scene, finding_identity
from ..style.extract import extract_style
from ..style.metrics import compare

GATE_DEFINITIONS = {
    "structure": "all structure flags true (fps, frames, counts, entrances)",
    "timing": "ease_hist_l1 == duration_distance == stagger_distance == 0 and motion_mix_l1 < 1e-9",
    "typography": "typography_match == 1.0",
    "palette": "palette_distance < 8.0 (CIELAB ΔE; content swaps move small area weights)",
    "originality": "originality_text_overlap < 0.2 (new copy must not reuse reference copy)",
    "replacements": "report.replaced == len(plan.replacements)",
    "logo": "report.logo_replaced is True",
    "render": "every rendered frame has shape (H, W, 3)",
    "polish": "creation adds no critical deterministic findings the reference did not have (by finding identity; rest_overlap by sorted element pair)",
}


def _texts(scene) -> list[str]:
    return [el.canonical.text for el in scene.elements if el.kind == "text"]


def _brand_fixture(brand_dir: Path, seed: int) -> Brand:
    """A deterministic brand: a 64x64 BGRA disc with an inner ring plus its brand.json."""
    brand_dir.mkdir(parents=True, exist_ok=True)
    image = np.zeros((64, 64, 4), dtype=np.uint8)   # BGRA, transparent background
    fill = ((37 * seed) % 200 + 30, (91 * seed) % 200 + 30, (173 * seed) % 200 + 30, 255)
    ring = ((211 * seed) % 200 + 30, (29 * seed) % 200 + 30, (67 * seed) % 200 + 30, 255)
    cv2.circle(image, (32, 32), 30, fill, -1, cv2.LINE_AA)
    cv2.circle(image, (32, 32), 14, ring, 4, cv2.LINE_AA)
    if not cv2.imwrite(str(brand_dir / "logo.png"), image):
        raise RuntimeError("could not write the brand logo")
    brand = Brand(
        url="https://acme.test",
        name=f"Acme Cloud {seed}",
        tagline="Analytics for teams.",
        description="Acme Cloud launches analytics for teams. Try it today.",
        logo=LogoRef(source="json_ld", file="logo.png", format="png", width=64, height=64),
    )
    save_brand(brand, brand_dir)
    return brand


def _finding_counts(findings) -> dict[str, int]:
    counts = {"critical": 0, "high": 0, "medium": 0, "info": 0}
    for finding in findings:
        counts[finding.severity] = counts.get(finding.severity, 0) + 1
    return counts


def _critical_identities(findings) -> Counter:
    """Multiset of critical finding identities (review #18): code + element, and code + sorted
    element pair for rest_overlap — never code alone, so one defect cannot be swapped for a
    different defect of the same code within the cap."""
    return Counter(finding_identity(f) for f in findings if f.severity == "critical")


def _gates(metrics: dict, report: dict, planned: int, render_ok: bool,
           findings: dict[str, int], ref_critical: Counter,
           created_critical: Counter) -> dict[str, bool]:
    # polish is an inheritance-invariance gate, not an absolute one: creation copies the
    # reference layout, so it inherits the reference's own layout defects (a random fixture
    # legitimately has overlapping sprites). What creation must never do is ADD a critical
    # defect identity the reference did not have: created critical identities must be a
    # submultiset of the reference's (Counter subtraction keeps only positive differences).
    polish_ok = not (created_critical - ref_critical)
    return {
        "structure": all(metrics["structure"].values()),
        "timing": (metrics["ease_hist_l1"] == 0.0 and metrics["duration_distance"] == 0.0
                   and metrics["stagger_distance"] == 0.0 and metrics["motion_mix_l1"] < 1e-9),
        "typography": metrics["typography_match"] == 1.0,
        "palette": metrics["palette_distance"] < 8.0,
        "originality": metrics["originality_text_overlap"] < 0.2,
        "replacements": report["replaced"] == planned,
        "logo": report["logo_replaced"] is True,
        "render": render_ok,
        "polish": polish_ok,
    }


def _summary(result: dict) -> str:
    lines = [
        "# Synthetic creation gate",
        "",
        f"Platform: {result['platform']} · Python {result['python']} · "
        f"**{'pass' if result['passed'] else 'FAIL'}**",
        "",
        "| Seed | Gates | Palette ΔE | Text overlap | Replaced | Logo | Findings (c/h/m/i) |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in result["rows"]:
        gates, metrics, report = row["gates"], row["metrics"], row["report"]
        failed = [name for name, ok in gates.items() if not ok]
        counts = row["findings"]
        lines.append(
            f"| {row['seed']} | {'pass' if not failed else 'FAIL: ' + ', '.join(failed)} | "
            f"{metrics['palette_distance']:.3f} | {metrics['originality_text_overlap']:.3f} | "
            f"{report['replaced']} | {'yes' if report['logo_replaced'] else 'no'} | "
            f"{counts['critical']}/{counts['high']}/{counts['medium']}/{counts['info']} |"
        )
    lines += ["", "## Gates", ""]
    lines += [f"- **{name}**: {text}" for name, text in GATE_DEFINITIONS.items()]
    return "\n".join(lines) + "\n"


def eval_create(out: Path, seeds: int = 3) -> dict:
    """Run the creation gate for seeds 1..seeds; write metrics.json and summary.md under `out`."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for seed in range(1, seeds + 1):
        root = out / f"seed{seed}"
        ref_dir, created_dir, brand_dir = root / "ref", root / "created", root / "brand"

        ref = make_reference_scene(ref_dir, seed=seed, n_titles=2)
        brand = _brand_fixture(brand_dir, seed)

        plan = fallback_plan(ref, brand, prompt="Launch Acme Cloud")
        created, report = create_scene(ref, ref_dir, brand, plan, created_dir, brand_dir=brand_dir)
        save_scene(created, created_dir / "scene.json")

        ref_dna = extract_style(ref, ref_dir)
        new_dna = extract_style(created, created_dir)
        metrics = compare(ref_dna, new_dna, ref_texts=_texts(ref), new_texts=_texts(created))

        height, width = created.size[1], created.size[0]
        frames = render_frames(created, created_dir, [0, created.frames // 2, created.frames - 1])
        render_ok = all(frame.shape == (height, width, 3) for frame in frames)

        # The gate reads the UNCAPPED lists (cap=None); the display counts come from the same
        # uncapped created list, so reported counts may exceed the old display cap (review #18).
        created_findings = check_scene(created, cap=None)
        counts = _finding_counts(created_findings)
        ref_critical = _critical_identities(check_scene(ref, cap=None))
        created_critical = _critical_identities(created_findings)
        rows.append({"seed": seed,
                     "gates": _gates(metrics, report, len(plan.replacements), render_ok, counts,
                                     ref_critical, created_critical),
                     "metrics": metrics, "report": report, "findings": counts})

    result = {
        "passed": all(all(row["gates"].values()) for row in rows),
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "rows": rows,
    }
    (out / "metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (out / "summary.md").write_text(_summary(result), encoding="utf-8")
    return result


__all__ = ["GATE_DEFINITIONS", "eval_create"]
