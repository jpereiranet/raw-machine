"""Neutral estimation from reference chromaticities in an explicit Lab domain."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import least_squares


@dataclass(frozen=True)
class NeutralDiagnostic:
    neutral: tuple[float, float, float]
    residual_ab: NDArray[np.float64]
    count: int
    application_policy: str = "diagnostic_only"
    weights: tuple[float, ...] | None = None


def fit_neutral(
    camera_rgb: ArrayLike,
    reference_ab: ArrayLike,
    weights: ArrayLike,
    initial_neutral: ArrayLike,
    evaluate_lab: Callable[[NDArray[np.float64], NDArray[np.float64]], NDArray[np.float64]],
    *,
    lower_ratios: tuple[float, float],
    upper_ratios: tuple[float, float],
    loss: str = "soft_l1",
    f_scale: float = 1.0,
) -> NeutralDiagnostic:
    """Estimate R/G and B/G with G anchored to the supplied neutral's scale.

    The caller supplies a trusted profile evaluator producing Lab in the same
    declared white and conditions as the reference. Bounds and weights are
    explicit. This function neither loads code nor applies a correction.
    """
    rgb = np.asarray(camera_rgb, dtype=np.float64)
    ref = np.asarray(reference_ab, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    neutral = np.asarray(initial_neutral, dtype=np.float64)
    lower, upper = (
        np.asarray(lower_ratios, dtype=np.float64),
        np.asarray(upper_ratios, dtype=np.float64),
    )
    if (
        rgb.ndim != 2
        or rgb.shape[1] != 3
        or rgb.shape[0] < 2
        or ref.shape != (rgb.shape[0], 2)
        or w.shape != (rgb.shape[0],)
    ):
        raise ValueError("Expected at least two matched RGB and ab patches")
    if neutral.shape != (3,) or lower.shape != (2,) or upper.shape != (2,):
        raise ValueError("Invalid neutral or ratio bounds")
    if not all(np.isfinite(v).all() for v in (rgb, ref, w, neutral, lower, upper)):
        raise ValueError("All inputs must be finite")
    if np.any(w <= 0) or np.any(neutral <= 0) or np.any(lower <= 0) or np.any(upper <= lower):
        raise ValueError("Invalid weights, neutral, or bounds")
    initial = neutral[[0, 2]] / neutral[1]
    if np.any(initial < lower) or np.any(initial > upper):
        raise ValueError("Initial neutral is outside bounds")

    def residual(log_ratios: NDArray[np.float64]) -> NDArray[np.float64]:
        ratios = np.exp(log_ratios)
        candidate = np.array([ratios[0] * neutral[1], neutral[1], ratios[1] * neutral[1]])
        lab = np.asarray(evaluate_lab(rgb, candidate), dtype=np.float64)
        if lab.shape != (rgb.shape[0], 3) or not np.isfinite(lab).all():
            raise ValueError("Evaluator returned invalid Lab values")
        return ((lab[:, 1:] - ref) * np.sqrt(w[:, None])).ravel()

    result = least_squares(
        residual,
        np.log(initial),
        bounds=(np.log(lower), np.log(upper)),
        loss=loss,
        f_scale=f_scale,
    )
    if not result.success or np.linalg.matrix_rank(result.jac) < 2:
        raise ValueError("Neutral is not identifiable from these measurements")
    if np.any(result.active_mask != 0):
        raise ValueError("The WB adjustment reached a search limit")
    ratios = np.exp(result.x)
    candidate = (float(ratios[0] * neutral[1]), float(neutral[1]), float(ratios[1] * neutral[1]))
    lab = np.asarray(evaluate_lab(rgb, np.asarray(candidate)), dtype=np.float64)
    if lab.shape != (rgb.shape[0], 3) or not np.isfinite(lab).all():
        raise ValueError("Evaluator returned invalid Lab values")
    return NeutralDiagnostic(
        candidate,
        lab[:, 1:] - ref,
        rgb.shape[0],
        weights=tuple(float(v) for v in w),
    )


def fit_profile_neutral(
    camera_rgb: ArrayLike,
    reference_ab: ArrayLike,
    weights: ArrayLike,
    initial_neutral: ArrayLike,
    profile: object,
    white_xyz: ArrayLike,
    *,
    lower_ratios: tuple[float, float],
    upper_ratios: tuple[float, float],
    loss: str = "soft_l1",
    f_scale: float = 1.0,
) -> NeutralDiagnostic:
    """Use the shared DCP evaluator to fit a diagnostic neutral in Lab.

    Inputs must already be radiometrically normalized, unbalanced camera RGB
    and paired against references in the stated D50 white. Does not apply WB.
    """
    from scientific_raw.color import (
        apply_profile_hue_sat_map,
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.measurement.reference_color import xyz_to_lab

    white = np.asarray(white_xyz, dtype=np.float64)
    if white.shape != (3,) or not np.isfinite(white).all() or np.any(white <= 0):
        raise ValueError("Invalid reference white")

    def evaluate(rgb: NDArray[np.float64], neutral: NDArray[np.float64]) -> NDArray[np.float64]:
        matrix = compute_camera_to_xyz_d50_matrix(
            profile, camera_neutral=neutral, mode="colorimetric"
        )
        xyz = evaluate_camera_rgb_to_xyz_d50(rgb, matrix, dtype="float64")
        xyz = apply_profile_hue_sat_map(xyz, profile, camera_neutral=neutral)
        return np.stack([xyz_to_lab(value, white) for value in xyz])

    return fit_neutral(
        camera_rgb,
        reference_ab,
        weights,
        initial_neutral,
        evaluate,
        lower_ratios=lower_ratios,
        upper_ratios=upper_ratios,
        loss=loss,
        f_scale=f_scale,
    )
