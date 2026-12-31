"""Shared directional estimation and guided-filter helpers for H08 demosaicing."""

# The array module (NumPy or CuPy) is chosen at run time, so its results are untyped.
# mypy: disable-error-code="no-any-return"

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.decoders.cfa import bayer_plane_masks
from scientific_raw.execution.backend import array_modules


def plane_masks(xp: Any, shape: tuple[int, ...], pattern: Any) -> dict[str, Any]:
    """``bayer_plane_masks`` as arrays of the module ``xp``."""
    return {
        name: xp.asarray(mask)
        for name, mask in bayer_plane_masks((shape[0], shape[1]), pattern).items()
    }


def validate_2d_cfa(cfa: np.ndarray, name: str) -> np.ndarray:
    """Convert input to float64 and validate 2D CFA shape."""
    xp, _ = array_modules(cfa)
    arr = xp.asarray(cfa, dtype=xp.float64)
    if arr.ndim != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"{name} expects 2D CFA array, got shape {arr.shape}",
        )
    if arr.shape[0] < 2 or arr.shape[1] < 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"{name} expects CFA dimensions >= 2x2, got shape {arr.shape}",
        )
    return arr


def directional_green_ha(arr: np.ndarray, rb_mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Compute Hamilton-Adams 2nd-order directional H and V green estimates at R/B sites."""
    xp, _ = array_modules(arr)
    p = xp.pad(arr, 2, mode="reflect")
    c = p[2:-2, 2:-2]
    g_h = 0.5 * (p[2:-2, 1:-3] + p[2:-2, 3:-1]) + 0.25 * (2.0 * c - p[2:-2, 0:-4] - p[2:-2, 4:])
    g_v = 0.5 * (p[1:-3, 2:-2] + p[3:-1, 2:-2]) + 0.25 * (2.0 * c - p[0:-4, 2:-2] - p[4:, 2:-2])
    return xp.where(rb_mask, g_h, arr), xp.where(rb_mask, g_v, arr)


def box_sum(arr: np.ndarray, radius_y: int, radius_x: int) -> np.ndarray:
    """Compute local box sum with phase-preserving mirror boundary handling."""
    xp, ndi = array_modules(arr)
    size_y = 2 * radius_y + 1
    size_x = 2 * radius_x + 1
    return ndi.uniform_filter(arr, size=(size_y, size_x), mode="mirror") * (size_y * size_x)


def sparse_guided_filter(
    guide: np.ndarray,
    target: np.ndarray,
    mask: np.ndarray,
    *,
    radius_y: int,
    radius_x: int,
    eps: float,
    use_laplacian: bool = False,
) -> np.ndarray:
    """Sparse guided filter (RI when use_laplacian=False, MLRI when use_laplacian=True).

    When use_laplacian=True, estimates linear coefficient `a` by minimizing the
    step-2 Laplacian energy of the residual on `mask` (Kiku et al. 2014).
    """
    xp, _ = array_modules(target)
    m = mask.astype(xp.float64)
    n_mask = xp.maximum(box_sum(m, radius_y, radius_x), 1e-12)

    # Center guide by global masked mean to eliminate float cancellation on constant fields.
    if xp.any(mask):
        guide_c = guide - float(xp.mean(guide[mask]))
    else:
        guide_c = guide

    mean_i = box_sum(guide_c * m, radius_y, radius_x) / n_mask
    mean_p = box_sum(target * m, radius_y, radius_x) / n_mask

    if use_laplacian:
        # Step-2 discrete Laplacian operates within the same Bayer phase subgrid.
        pg = xp.pad(guide_c, 2, mode="reflect")
        pt = xp.pad(target, 2, mode="reflect")
        lap_i = 4.0 * pg[2:-2, 2:-2] - pg[2:-2, 0:-4] - pg[2:-2, 4:] - pg[0:-4, 2:-2] - pg[4:, 2:-2]
        lap_p = 4.0 * pt[2:-2, 2:-2] - pt[2:-2, 0:-4] - pt[2:-2, 4:] - pt[0:-4, 2:-2] - pt[4:, 2:-2]
        cov_ip = box_sum(m * lap_i * lap_p, radius_y, radius_x) / n_mask
        var_i = box_sum(m * lap_i * lap_i, radius_y, radius_x) / n_mask
    else:
        mean_ii = box_sum(m * guide_c * guide_c, radius_y, radius_x) / n_mask
        mean_ip = box_sum(m * guide_c * target, radius_y, radius_x) / n_mask
        cov_ip = mean_ip - mean_i * mean_p
        var_i = xp.maximum(mean_ii - mean_i * mean_i, 0.0)

    a = xp.where(var_i <= 1e-15, 0.0, cov_ip / (var_i + eps))
    b = mean_p - a * mean_i

    mean_a = box_sum(a, radius_y, radius_x) / ((2 * radius_y + 1) * (2 * radius_x + 1))
    mean_b = box_sum(b, radius_y, radius_x) / ((2 * radius_y + 1) * (2 * radius_x + 1))
    return mean_a * guide_c + mean_b


def interpolate_bilinear_sparse(values: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Bilinearly interpolate sparse Bayer R or B residual plane to full resolution."""
    xp, ndi = array_modules(values)
    k_rb = xp.array(
        [[0.25, 0.5, 0.25], [0.5, 1.0, 0.5], [0.25, 0.5, 0.25]],
        dtype=xp.float64,
    )
    m_f = mask.astype(xp.float64)
    num = ndi.convolve(values * m_f, k_rb, mode="constant", cval=0.0)
    den = ndi.convolve(m_f, k_rb, mode="constant", cval=0.0)
    out = xp.zeros_like(values, dtype=xp.float64)
    valid = den > 0.0
    out[valid] = num[valid] / den[valid]
    out[mask] = values[mask]
    return out


def reconstruct_rb_via_residual(
    cfa: np.ndarray,
    green: np.ndarray,
    mask_r: np.ndarray,
    mask_b: np.ndarray,
    *,
    radius_y: int = 3,
    radius_x: int = 3,
    eps: float = 1e-10,
    use_laplacian: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """Reconstruct R and B channels given full Green via guided residual interpolation."""
    xp, _ = array_modules(cfa)
    tent_r = sparse_guided_filter(
        green,
        cfa,
        mask_r,
        radius_y=radius_y,
        radius_x=radius_x,
        eps=eps,
        use_laplacian=use_laplacian,
    )
    res_r = xp.where(mask_r, cfa - tent_r, 0.0)
    r_ch = tent_r + interpolate_bilinear_sparse(res_r, mask_r)
    r_ch[mask_r] = cfa[mask_r]

    tent_b = sparse_guided_filter(
        green,
        cfa,
        mask_b,
        radius_y=radius_y,
        radius_x=radius_x,
        eps=eps,
        use_laplacian=use_laplacian,
    )
    res_b = xp.where(mask_b, cfa - tent_b, 0.0)
    b_ch = tent_b + interpolate_bilinear_sparse(res_b, mask_b)
    b_ch[mask_b] = cfa[mask_b]
    return r_ch, b_ch
