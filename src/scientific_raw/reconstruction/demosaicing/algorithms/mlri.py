"""MLRI (Minimized-Laplacian Residual Interpolation) Bayer demosaicing (H08.1)."""

# The array module (NumPy or CuPy) is chosen at run time, so its results are untyped.
# mypy: disable-error-code="no-any-return"

from __future__ import annotations

import numpy as np

from scientific_raw.execution.backend import array_modules
from scientific_raw.reconstruction.demosaicing.algorithms._common import (
    box_sum,
    plane_masks,
    reconstruct_rb_via_residual,
    sparse_guided_filter,
    validate_2d_cfa,
)


def _directional_rb_guide_ha(arr: np.ndarray, mask_g: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Compute directional H and V R/B guide at G sites (Hamilton-Adams 2nd-order)."""
    xp, _ = array_modules(arr)
    p = xp.pad(arr, 2, mode="reflect")
    c = p[2:-2, 2:-2]
    rb_h = 0.5 * (p[2:-2, 1:-3] + p[2:-2, 3:-1]) + 0.25 * (2.0 * c - p[2:-2, 0:-4] - p[2:-2, 4:])
    rb_v = 0.5 * (p[1:-3, 2:-2] + p[3:-1, 2:-2]) + 0.25 * (2.0 * c - p[0:-4, 2:-2] - p[4:, 2:-2])
    return xp.where(mask_g, rb_h, arr), xp.where(mask_g, rb_v, arr)


def _interpolate_1d_sparse(values: np.ndarray, mask: np.ndarray, axis: int) -> np.ndarray:
    """Linear 1D interpolation along H (axis=1) or V (axis=0) for sparse CFA residuals."""
    xp, _ = array_modules(values)
    m = mask.astype(xp.float64)
    v = values * m
    pv = xp.pad(v, 1, mode="reflect")
    pm = xp.pad(m, 1, mode="reflect")
    if axis == 1:
        num = pv[1:-1, 1:-1] + 0.5 * (pv[1:-1, :-2] + pv[1:-1, 2:])
        den = pm[1:-1, 1:-1] + 0.5 * (pm[1:-1, :-2] + pm[1:-1, 2:])
    else:
        num = pv[1:-1, 1:-1] + 0.5 * (pv[:-2, 1:-1] + pv[2:, 1:-1])
        den = pm[1:-1, 1:-1] + 0.5 * (pm[:-2, 1:-1] + pm[2:, 1:-1])
    out = xp.zeros_like(values, dtype=xp.float64)
    valid = den > 0.0
    out[valid] = num[valid] / den[valid]
    out[mask] = values[mask]
    return out


def demosaic_mlri(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    radius: int = 2,
    regularization: float = 1e-10,
    dtype: str = "float64",
) -> np.ndarray:
    """Minimized-Laplacian Residual Interpolation (Kiku et al. 2014 / Jin et al. 2021).

    Operates in float64 reference precision, preserves original CFA samples,
    and avoids clipping (< 0 and > 1 preserved).
    """
    xp, _ = array_modules(cfa)
    arr = validate_2d_cfa(cfa, "MLRI")
    masks = plane_masks(xp, arr.shape, visible_pattern)
    mask_r = masks["R"]
    mask_b = masks["B"]
    mask_g = masks["G1"] | masks["G2"]

    # Step 1: Build directional H and V R/B guides at G sites (exact R/B at R/B sites)
    rb_guide_h, rb_guide_v = _directional_rb_guide_ha(arr, mask_g)

    # Guided Green prediction using 1D H and 1D V windows (R and B rows/cols stay separate)
    tent_g_h = sparse_guided_filter(
        rb_guide_h, arr, mask_g, radius_y=0, radius_x=radius, eps=regularization, use_laplacian=True
    )
    tent_g_v = sparse_guided_filter(
        rb_guide_v, arr, mask_g, radius_y=radius, radius_x=0, eps=regularization, use_laplacian=True
    )

    g_h = tent_g_h + _interpolate_1d_sparse(xp.where(mask_g, arr - tent_g_h, 0.0), mask_g, axis=1)
    g_v = tent_g_v + _interpolate_1d_sparse(xp.where(mask_g, arr - tent_g_v, 0.0), mask_g, axis=0)
    g_h[mask_g] = arr[mask_g]
    g_v[mask_g] = arr[mask_g]

    # Step 2: Directional color-difference gradient weights for fusing G_h and G_v
    cd_h = xp.where(mask_r | mask_b, arr - g_h, g_h - arr)
    cd_v = xp.where(mask_r | mask_b, arr - g_v, g_v - arr)

    pcd_h = xp.pad(cd_h, 1, mode="reflect")
    pcd_v = xp.pad(cd_v, 1, mode="reflect")
    grad_h = xp.abs(pcd_h[1:-1, 2:] - pcd_h[1:-1, :-2])
    grad_v = xp.abs(pcd_v[2:, 1:-1] - pcd_v[:-2, 1:-1])

    e_h = box_sum(grad_h * grad_h, 2, 2) + 1e-12
    e_v = box_sum(grad_v * grad_v, 2, 2) + 1e-12
    w_h = 1.0 / e_h
    w_v = 1.0 / e_v
    g_ch = (w_h * g_h + w_v * g_v) / (w_h + w_v)
    g_ch[mask_g] = arr[mask_g]

    # Step 3: Reconstruct R and B via MLRI guided residuals using full Green
    r_ch, b_ch = reconstruct_rb_via_residual(
        arr,
        g_ch,
        mask_r,
        mask_b,
        radius_y=radius + 1,
        radius_x=radius + 1,
        eps=regularization,
        use_laplacian=True,
    )

    rgb = xp.stack((r_ch, g_ch, b_ch), axis=-1)
    if dtype == "float32":
        return rgb.astype(xp.float32)
    return rgb
