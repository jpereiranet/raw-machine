"""Lens corrections set by hand, independent of any lens or focal length.

Radii are normalised by the image semi-diagonal and the Adobe convention is followed:
``k1 < 0`` corrects barrel distortion, ``v1 < 0`` brightens darkened corners. ``cx, cy``
move the optical centre in the same units; ``scale > 1`` magnifies the corrected image.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

import numpy as np

from .providers import Image, _convention, _frame, _terms, distortion, vignetting

DEFAULTS = {
    "k1": 0.0,
    "k2": 0.0,
    "k3": 0.0,
    "p1": 0.0,
    "p2": 0.0,
    "cx": 0.0,
    "cy": 0.0,
    "scale": 1.0,
    "v1": 0.0,
    "v2": 0.0,
}
_GEOMETRY = ("k1", "k2", "k3", "p1", "p2", "scale")
_VIGNETTING = ("v1", "v2")


def manual_components(terms: Mapping, components: Sequence[str]) -> list[str]:
    """The requested components that would change something."""
    values = {**DEFAULTS, **terms}
    keys = {"distortion": _GEOMETRY, "vignetting": _VIGNETTING}
    return [c for c in components if any(values[k] != DEFAULTS[k] for k in keys.get(c, ()))]


def manual_plan(terms: Mapping, components: Sequence[str]) -> dict:
    """A plan document for :func:`optics_core.build`, holding every number."""
    values = {**DEFAULTS, **{k: float(v) for k, v in terms.items()}}
    if (
        set(values) != set(DEFAULTS)
        or not all(map(math.isfinite, values.values()))
        or values["scale"] <= 0
    ):
        raise ValueError("invalid manual lens terms")
    centre = {"cx": values["cx"], "cy": values["cy"]}
    profile = {"id": "manual", "source": "manual", "sensor_crop_factor": 1.0}
    parts = {}
    for name in manual_components(values, components):
        if name == "distortion":
            row = {
                "weight": 1.0,
                "entry": {
                    **centre,
                    "native_model": "manual",
                    "native_terms_json": {k: values[k] for k in _GEOMETRY},
                },
            }
        else:
            row = {
                "weight": 1.0,
                "reference": centre,
                "entry": {"native_model": "manual", "alpha1": values["v1"], "alpha2": values["v2"]},
            }
        parts[name] = {"profile": profile, "rows": [row], "notes": []}
    return {"crop_factor": 1.0, "components": parts, "unavailable": {}}


def manual_terms(plan: Mapping, width: int, height: int) -> tuple[dict, list[str]]:
    """``(terms, notes)`` reproducing a profile plan, for editing by hand.

    Adobe rectilinear profiles convert term by term. Any other radial model (Lensfun,
    fisheye) is fitted with ``scale, k1, k2, k3``; the note says how far off it gets.
    """
    image = Image(width, height, float(plan["crop_factor"]))
    half = math.hypot(width, height) / 2
    values, notes = dict(DEFAULTS), []
    centre = None
    part = plan["components"].get("distortion")
    if part is not None:
        profile = part["profile"]
        rows = [(float(r["weight"]), r["entry"]) for r in part["rows"]]
        if _convention(profile) == "adobe_lcp" and all(e["native_model"] == "acm" for _, e in rows):
            cx = cy = 0.0
            for weight, entry in rows:
                frame = _frame(profile, image, entry)
                ratio = half / math.sqrt(frame.fx * frame.fy)
                cx += weight * (frame.cx - width / 2) / half
                cy += weight * (frame.cy - height / 2) / half
                terms = _terms(entry)
                for key, power in (("k1", 2), ("k2", 4), ("k3", 6), ("p1", 1), ("p2", 1)):
                    values[key] += weight * float(terms.get(key, 0.0)) * ratio**power
            centre = cx, cy
        else:
            maps = [(weight, distortion(profile, image, entry)) for weight, entry in rows]
            centre = tuple(
                sum(w * (getattr(m.frame, axis) - size / 2) / half for w, m in maps)
                for axis, size in (("cx", width), ("cy", height))
            )
            values.update(_fit(maps, image, centre, half, notes))
    part = plan["components"].get("vignetting")
    if part is not None:
        cx = cy = 0.0
        for row in part["rows"]:
            weight = float(row["weight"])
            light = vignetting(part["profile"], image, row["entry"], row["reference"])
            ratio = half / math.sqrt(light.frame.fx * light.frame.fy)
            values["v1"] += weight * light.a1 * ratio**2
            values["v2"] += weight * light.a2 * ratio**4
            cx += weight * (light.frame.cx - width / 2) / half
            cy += weight * (light.frame.cy - height / 2) / half
            if light.a3 and "VIGNETTING_R6_TERM_DROPPED" not in notes:
                notes.append("VIGNETTING_R6_TERM_DROPPED")
        centre = centre or (cx, cy)
    if centre:
        values["cx"], values["cy"] = centre
    return values, notes


def _fit(maps: list, image: Image, centre: tuple, half: float, notes: list[str]) -> dict:
    """``scale, k1, k2, k3`` closest to radial maps along the line to the farthest corner."""
    cx, cy = image.width / 2 + centre[0] * half, image.height / 2 + centre[1] * half
    corner_x = 0.0 if cx > image.width / 2 else float(image.width)
    corner_y = 0.0 if cy > image.height / 2 else float(image.height)
    t = np.linspace(0.02, 1.0, 200)
    x, y = cx + t * (corner_x - cx), cy + t * (corner_y - cy)
    radius = np.hypot(x - cx, y - cy)
    source = 0.0
    for weight, mapping in maps:
        px, py = mapping(x, y)
        source = source + weight * np.hypot(px - cx, py - cy)
    r = radius / half
    basis = radius[:, None] * np.stack([np.ones_like(r), r**2, r**4, r**6], axis=1)
    c = np.linalg.lstsq(basis, source, rcond=None)[0]
    error = float(np.max(np.abs(basis @ c - source)))
    notes.append(f"APPROXIMATED_MAX_ERROR_{error:.1f}_PX")
    return {
        "scale": float(1 / c[0]),
        "k1": float(c[1] / c[0]),
        "k2": float(c[2] / c[0]),
        "k3": float(c[3] / c[0]),
    }
