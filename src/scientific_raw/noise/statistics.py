"""Patch and image noise statistics and diagnostic estimation (H09.2)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import StrictModel
from scientific_raw.noise.poisson_gaussian import PoissonGaussianModel


class NoisePatchStats(StrictModel):
    """Summary noise statistics computed in float64."""

    mean: float
    variance: float
    std: float
    snr: float | None
    sample_count: int


def compute_patch_noise_stats(
    data: np.ndarray,
    *,
    mask: np.ndarray | None = None,
) -> NoisePatchStats:
    """Compute float64 mean, sample variance, std, and SNR over valid samples."""
    arr = np.asarray(data, dtype=np.float64)
    vals = arr[mask] if mask is not None else arr.ravel()
    if vals.size < 2:
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "At least 2 samples are required to compute noise statistics",
        )
    mean_v = float(np.mean(vals))
    var_v = float(np.var(vals, ddof=1))
    std_v = float(np.sqrt(max(var_v, 0.0)))
    snr_v = float(mean_v / std_v) if std_v > 0.0 else None
    return NoisePatchStats(
        mean=mean_v,
        variance=var_v,
        std=std_v,
        snr=snr_v,
        sample_count=int(vals.size),
    )


def estimate_poisson_gaussian_from_samples(
    means: Sequence[float] | np.ndarray,
    variances: Sequence[float] | np.ndarray,
    *,
    signal_domain: str = "linear_cfa_normalized",
) -> PoissonGaussianModel:
    """Diagnostic fit of Var(s) = a * s + b from patch (mean, variance) pairs.

    Marked diagnostic_only and temporal_noise_isolated=False by default.
    """
    x = np.asarray(means, dtype=np.float64)
    y = np.asarray(variances, dtype=np.float64)
    if x.ndim != 1 or y.ndim != 1 or x.shape != y.shape or x.size < 2:
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "At least 2 matching (mean, variance) pairs are required",
        )
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "Means and variances must be finite",
        )

    design = np.column_stack((x, np.ones_like(x)))
    coef, _, _, _ = np.linalg.lstsq(design, y, rcond=None)
    a_fit = max(float(coef[0]), 0.0)
    b_fit = max(float(coef[1]), 0.0)
    return PoissonGaussianModel(
        a=a_fit,
        b=b_fit,
        signal_domain=signal_domain,
        model_id="single_capture_patch_variance_fit",
        temporal_noise_isolated=False,
        application_policy="diagnostic_only",
    )
