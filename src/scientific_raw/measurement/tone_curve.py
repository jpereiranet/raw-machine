"""Explicit candidate tone curves in relative XYZ, not registered for execution."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.interpolate import PchipInterpolator


@dataclass(frozen=True)
class ToneCurve:
    input_y: tuple[float, ...]
    output_y: tuple[float, ...]
    interpolation: str = "pchip"
    extrapolation: str = "forbidden"
    application_policy: str = "diagnostic_only"


def build_tone_candidate(measured_y: ArrayLike, reference_y: ArrayLike) -> ToneCurve:
    """Build a monotone interpolant without invented endpoints or corrections.

    Input and reference must already represent compatible relative XYZ domains.
    A conflicting order is rejected rather than silently altered.
    """
    measured = np.asarray(measured_y, dtype=np.float64)
    reference = np.asarray(reference_y, dtype=np.float64)
    if measured.ndim != 1 or reference.shape != measured.shape or measured.size < 3:
        raise ValueError("At least three tone pairs are needed")
    if not np.isfinite(measured).all() or not np.isfinite(reference).all():
        raise ValueError("The tone values must be finite")
    order = np.argsort(measured, kind="stable")
    measured, reference = measured[order], reference[order]
    if np.any(measured <= 0) or np.any(reference < 0) or np.any(np.diff(measured) <= 0):
        raise ValueError("The measured luminance must be positive and have distinct levels")
    if np.any(np.diff(reference) < 0):
        raise ValueError("The reference is not monotonic with respect to the measured signal")
    return ToneCurve(tuple(float(x) for x in measured), tuple(float(x) for x in reference))


def evaluate_tone_candidate(curve: ToneCurve, xyz: ArrayLike) -> NDArray[np.float64]:
    """Evaluate XYZ*T(Y)/Y inside observed range, refusing extrapolation.

    This pure diagnostic requires finite XYZ and fails atomically for any pixel
    outside the observed domain. It does not update a recipe or export an image.
    """
    values = np.asarray(xyz, dtype=np.float64)
    if values.ndim == 0 or values.shape[-1] != 3 or not np.isfinite(values).all():
        raise ValueError("XYZ must be finite and have three components")
    x = np.asarray(curve.input_y, dtype=np.float64)
    y = np.asarray(curve.output_y, dtype=np.float64)
    if curve.interpolation != "pchip" or curve.extrapolation != "forbidden":
        raise ValueError("Unsupported curve policy")
    checked = build_tone_candidate(x, y)
    if checked.input_y != curve.input_y or checked.output_y != curve.output_y:
        raise ValueError("Curve nodes are not sorted")
    luminance = values[..., 1]
    if np.any(luminance < x[0]) or np.any(luminance > x[-1]):
        raise ValueError("Luminance outside the observed interval; extrapolation is forbidden")
    target = PchipInterpolator(x, y, extrapolate=False)(luminance)
    return values * (target / luminance)[..., None]


def apply_proportional_tail_curve(curve: ToneCurve, xyz: ArrayLike) -> NDArray[np.float64]:
    """PCHIP within nodes, proportional endpoint gains outside, no clipping.

    The extrapolation is an explicit experimental rendering policy, not an
    observed sensor response. Negative/zero Y use the low endpoint gain.
    """
    values = np.asarray(xyz, dtype=np.float64)
    if values.ndim == 0 or values.shape[-1] != 3 or not np.isfinite(values).all():
        raise ValueError("XYZ must be finite and have three components")
    checked = build_tone_candidate(curve.input_y, curve.output_y)
    if checked.input_y != curve.input_y or checked.output_y != curve.output_y:
        raise ValueError("Curve nodes are not sorted")
    x, y = np.asarray(curve.input_y), np.asarray(curve.output_y)
    luminance = values[..., 1]
    gains = np.full(luminance.shape, y[0] / x[0], dtype=np.float64)
    above = luminance > x[-1]
    gains[above] = y[-1] / x[-1]
    middle = (luminance >= x[0]) & (luminance <= x[-1])
    if np.any(middle):
        gains[middle] = (
            PchipInterpolator(x, y, extrapolate=False)(luminance[middle]) / luminance[middle]
        )
    return values * gains[..., None]
