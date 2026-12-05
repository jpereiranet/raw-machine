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


def fit_exposure(measured_y: ArrayLike, reference_y: ArrayLike, weights: ArrayLike) -> ExposureDiagnostic:
    """Fit a positive scalar, using explicit weights and no implicit clipping.

    The caller must establish matched patches, compatible relative XYZ domains,
    masks, and a fixed balance before invoking this diagnostic.
    """
    measured = np.asarray(measured_y, dtype=np.float64)
    reference = np.asarray(reference_y, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    if measured.ndim != 1 or measured.shape != reference.shape or measured.shape != w.shape or measured.size < 2:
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
