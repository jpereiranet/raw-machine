"""Diagnostic exposure fitting in a caller-verified linear luminance domain."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike


@dataclass(frozen=True)
class ExposureDiagnostic:
    gain: float
    rmse_before: float
    rmse_after: float
    count: int
    # Diagnostics alone never authorize an image correction.
    application_policy: str = "diagnostic_only"


def fit_exposure(
    measured_y: ArrayLike, reference_y: ArrayLike, weights: ArrayLike
) -> ExposureDiagnostic:
    """Fit a positive scalar, using explicit weights and no implicit clipping.

    The caller must establish matched patches, compatible relative XYZ domains,
    masks, and a fixed balance before invoking this diagnostic.
    """
    measured = np.asarray(measured_y, dtype=np.float64)
    reference = np.asarray(reference_y, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    if (
        measured.ndim != 1
        or measured.shape != reference.shape
        or measured.shape != w.shape
        or measured.size < 2
    ):
        raise ValueError("At least two matched measurements and weights are required")
    if not (np.isfinite(measured).all() and np.isfinite(reference).all() and np.isfinite(w).all()):
        raise ValueError("Inputs must be finite")
    if np.any(w <= 0) or np.any(reference < 0):
        raise ValueError("Weights must be positive and references nonnegative")
    denominator = float(np.dot(w, measured * measured))
    if denominator <= 0:
        raise ValueError("Insufficient signal for exposure fitting")
    gain = float(np.dot(w, measured * reference) / denominator)
    if not np.isfinite(gain) or gain <= 0:
        raise ValueError("No positive gain can be estimated")
    norm = float(w.sum())
    before = float(np.sqrt(np.dot(w, (measured - reference) ** 2) / norm))
    after = float(np.sqrt(np.dot(w, (gain * measured - reference) ** 2) / norm))
    return ExposureDiagnostic(gain, before, after, int(measured.size))


def _cie_l_star(y: np.ndarray) -> np.ndarray:
    """Compute piecewise CIE 1976 L* lightness from relative luminance Y."""
    threshold = 216.0 / 24389.0
    kappa = 24389.0 / 27.0
    return np.where(y > threshold, 116.0 * np.cbrt(np.maximum(y, 0.0)) - 16.0, kappa * y)


def fit_perceptual_exposure(
    measured_y: ArrayLike,
    reference_y: ArrayLike,
    weights: ArrayLike | None = None,
    *,
    f_scale: float = 1.0,
) -> ExposureDiagnostic:
    """Estimate scalar exposure gain minimizing Cauchy loss in CIE L*.

    Linear Y least squares weights each patch ratio by Y^2, allowing the
    brightest neutral patch (e.g. D01) to dominate the global gain. Optimizing
    in perceptual CIE L* over log-gain with a redescending Cauchy loss balances
    shadows, midtones, and highlights while strongly downweighting single-patch
    highlight/flare outliers.
    """
    from scipy.optimize import least_squares

    measured = np.asarray(measured_y, dtype=np.float64)
    reference = np.asarray(reference_y, dtype=np.float64)
    w = (
        np.ones_like(measured, dtype=np.float64)
        if weights is None
        else np.asarray(weights, dtype=np.float64)
    )
    if (
        measured.ndim != 1
        or measured.size == 0
        or measured.shape != reference.shape
        or w.shape != measured.shape
    ):
        raise ValueError("Mismatched or empty exposure vectors")
    if not (
        np.all(np.isfinite(measured)) and np.all(np.isfinite(reference)) and np.all(np.isfinite(w))
    ):
        raise ValueError("Non-finite exposure inputs")
    if np.any(w < 0) or float(w.sum()) <= 0:
        raise ValueError("Exposure weights must be non-negative with positive sum")
    if not np.isfinite(f_scale) or f_scale <= 0:
        raise ValueError("f_scale must be finite and positive")

    active_pos = (w > 0) & (measured > 0) & (reference > 0)
    if not np.any(active_pos):
        raise ValueError("Insufficient signal for exposure fitting")

    sqrt_w = np.sqrt(w)
    target_l = _cie_l_star(reference)
    init_gain = float(np.clip(np.median(reference[active_pos] / measured[active_pos]), 1e-3, 1e3))

    def _residuals(log_gain: np.ndarray) -> np.ndarray:
        gain = float(np.exp(log_gain[0]))
        return sqrt_w * (_cie_l_star(gain * measured) - target_l)

    result = least_squares(
        _residuals,
        x0=np.array([np.log(init_gain)], dtype=np.float64),
        bounds=(np.array([-10.0]), np.array([10.0])),
        loss="cauchy",
        f_scale=float(f_scale),
        ftol=1e-12,
        xtol=1e-12,
        gtol=1e-12,
    )
    gain = float(np.exp(result.x[0]))
    if not np.isfinite(gain) or gain <= 0:
        raise ValueError("Exposure fit failed to produce a valid positive gain")

    norm = float(w.sum())
    before = float(np.sqrt(np.dot(w, (measured - reference) ** 2) / norm))
    after = float(np.sqrt(np.dot(w, (gain * measured - reference) ** 2) / norm))
    return ExposureDiagnostic(gain, before, after, int(measured.size))
