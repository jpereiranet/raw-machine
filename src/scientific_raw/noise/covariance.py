"""Noise covariance propagation and uncertainty maps (H09.2, REC-012)."""

from __future__ import annotations

import numpy as np

from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.noise.poisson_gaussian import PoissonGaussianModel


def propagate_linear_transform_covariance(
    cov_in: np.ndarray,
    matrix: np.ndarray,
) -> np.ndarray:
    """Propagate covariance Sigma_out = M @ Sigma_in @ M^T for 3x3 linear color transforms.

    Supports single (3, 3) covariance matrices or per-pixel (H, W, 3, 3) fields.
    """
    m = np.asarray(matrix, dtype=np.float64)
    if m.shape != (3, 3):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Expected 3x3 transform matrix, got {m.shape}",
        )
    cov = np.asarray(cov_in, dtype=np.float64)
    if cov.shape[-2:] != (3, 3):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Expected covariance trailing shape (3, 3), got {cov.shape}",
        )
    return np.einsum("ij,...jk,lk->...il", m, cov, m)


def propagate_diagonal_rgb_variance(
    rgb_var: np.ndarray,
    matrix: np.ndarray,
) -> np.ndarray:
    """Propagate independent per-channel variance diag(var_r, var_g, var_b) through M."""
    m = np.asarray(matrix, dtype=np.float64)
    var = np.asarray(rgb_var, dtype=np.float64)
    if m.shape != (3, 3) or var.shape[-1] != 3:
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "Expected (3, 3) matrix and trailing dim 3 for variance",
        )
    # Full output covariance Sigma_out[..., i, l] = sum_j M[i, j] * var[..., j] * M[l, j]
    return np.einsum("ij,...j,lj->...il", m, var, m)


def compute_uncertainty_map(
    buffer: ImageBuffer,
    model: PoissonGaussianModel,
) -> np.ndarray:
    """Compute per-sample 1-sigma uncertainty map in float64 without modifying buffer."""
    return model.std(buffer.data)
