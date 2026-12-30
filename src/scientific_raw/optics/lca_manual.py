"""Manual lateral chromatic aberration, set as radial displacements in pixels.

Each of red and blue has three terms (in r, r^3 and r^5) giving the displacement at the corner
farthest from the centre, so the numbers mean the same whatever the engine normalisation.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.backend import load_cupy
from scientific_raw.optics.lca_engine import Frame, Geometry, Profile, apply_lca
from scientific_raw.reconstruction.demosaicing.patterns import resolve_bayer_pattern

MANUAL_LIMIT_PX = 20.0


def cfa_string(visible_pattern: object) -> str:
    return "".join(
        "G" if str(c).startswith("G") else str(c)
        for row in resolve_bayer_pattern(visible_pattern)
        for c in row
    )


def corner_profile(geometry: Geometry, red_px: Any, blue_px: Any) -> Profile:
    radius = Profile(geometry).radius
    return Profile(
        geometry,
        tuple(float(v) / radius for v in red_px),
        tuple(float(v) / radius for v in blue_px),
        source="manual",
    )


def corner_pixels(profile: Profile) -> tuple[tuple[float, ...], tuple[float, ...]]:
    def pad(values: tuple[float, ...]) -> tuple[float, ...]:
        return tuple(v * profile.radius for v in values) + (0.0,) * (3 - len(values))

    return pad(profile.red), pad(profile.blue)


def terms_of_profile(profile: dict[str, Any]) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Red and blue terms, in corner pixels, of a serialized engine profile."""
    return corner_pixels(Profile.from_dict(profile))  # type: ignore[no-untyped-call]


def resolve_lca_options(
    options: dict[str, Any], size: tuple[int, int], visible_pattern: object
) -> dict[str, Any]:
    """Engine options for one capture of ``size`` (width, height): pixels become a profile."""
    if "corner_px" not in options:
        return options
    resolved = dict(options)
    pixels = resolved.pop("corner_px")
    try:
        profile = corner_profile(
            Geometry(size[1], size[0], cfa_string(visible_pattern)), pixels["red"], pixels["blue"]
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Invalid manual LCA: {exc}") from exc
    return {**resolved, "mode": "manual", "profile": profile.to_dict()}


def corrected_mosaic(
    data: np.ndarray,
    visible_pattern: object,
    valid: np.ndarray | None,
    options: dict[str, Any],
    device: str = "cpu",
) -> tuple[np.ndarray, np.ndarray | None, dict[str, Any]]:
    """``(mosaic, valid, diagnostics)`` for preview: the correction without edge measurements."""
    resolved = resolve_lca_options(options, (data.shape[1], data.shape[0]), visible_pattern)
    profile = Profile.from_dict(resolved["profile"])
    if profile.identity:
        return data, valid, {"status": "IDENTITY", "applied": False}
    if device == "gpu":
        load_cupy()
    result = apply_lca(
        Frame(data, cfa_string(visible_pattern), valid=valid),
        profile,
        backend="cuda" if device == "gpu" else "cpu",
    )
    return result.mosaic, result.valid, {"status": "CORRECTION_APPLIED_UNVERIFIED", "applied": True}


def coefficients_from_maps(red: Any, blue: Any, geometry: Geometry) -> dict[str, float]:
    """Manual parameters that best follow the TCA maps of a lens profile (an approximation).

    ``red`` and ``blue`` take continuous pixel coordinates (centres at ``i + 0.5``) from the
    corrected to the captured position; they are sampled from the centre to a corner.
    """
    radius = Profile(geometry).radius
    cx, cy = geometry.center
    t = np.linspace(0.0, 1.0, 101)[1:]
    ux, uy = cx / radius, cy / radius
    x, y = cx + 0.5 + t * radius * ux, cy + 0.5 + t * radius * uy
    basis = np.stack([t, t**3, t**5], axis=1)
    values = {}
    for name, mapping in (("red", red), ("blue", blue)):
        sx, sy = mapping(x, y)
        shift = (np.asarray(sx) - x) * ux + (np.asarray(sy) - y) * uy
        terms = np.linalg.lstsq(basis, shift, rcond=None)[0]
        values.update(
            {
                f"lca_{name}_{term}": round(float(v), 4)
                for term, v in zip((1, 3, 5), terms, strict=True)
            }
        )
    if any(abs(v) > MANUAL_LIMIT_PX for v in values.values()):
        raise ValueError("The profile needs more than the manual controls allow")
    return values
