"""DLMMSE (Zhang & Wu 2005) directional LMMSE Bayer demosaicing (H08.2)."""

# The array module (NumPy or CuPy) is chosen at run time, so its results are untyped.
# mypy: disable-error-code="no-any-return"

from __future__ import annotations

import numpy as np

from scientific_raw.execution.backend import array_modules
from scientific_raw.reconstruction.demosaicing.algorithms._common import (
    box_sum,
    interpolate_bilinear_sparse,
    plane_masks,
    validate_2d_cfa,
)


def _directional_diff_1d(arr: np.ndarray, rb_mask: np.ndarray, axis: int) -> np.ndarray:
    """Compute directional color difference (G - R/B) along H (axis=1) or V (axis=0)."""
    xp, _ = array_modules(arr)
    p = xp.pad(arr, 2, mode="reflect")
    c = p[2:-2, 2:-2]
    if axis == 1:
        est = 0.5 * (p[2:-2, 1:-3] + p[2:-2, 3:-1]) + 0.25 * (2.0 * c - p[2:-2, 0:-4] - p[2:-2, 4:])
    else:
        est = 0.5 * (p[1:-3, 2:-2] + p[3:-1, 2:-2]) + 0.25 * (2.0 * c - p[0:-4, 2:-2] - p[4:, 2:-2])
    # At R/B sites: est is G -> est - arr = G - R/B. At G sites: est is R/B -> arr - est = G - R/B.
    return xp.where(rb_mask, est - arr, arr - est)


def _smooth_and_residual(
    diff: np.ndarray, axis: int, sigma: float
) -> tuple[np.ndarray, np.ndarray]:
    """Gaussian trend of ``diff`` along ``axis`` and what remains around it."""
    _, ndi = array_modules(diff)
    mu = ndi.gaussian_filter1d(diff, sigma=sigma, axis=axis, mode="mirror")
    return mu, diff - mu


def residual_magnitudes(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    sigma: float = 2.0,
) -> np.ndarray:
    """``|high-pass|`` of the H and V color differences, as an (H, W, 2) array.

    The automatic noise variance is taken from its median over the whole image, so a
    run by blocks measures it here first and passes the result to every block.
    """
    xp, _ = array_modules(cfa)
    arr = validate_2d_cfa(cfa, "DLMMSE2005")
    masks = plane_masks(xp, arr.shape, visible_pattern)
    rb_mask = masks["R"] | masks["B"]
    residuals = (
        _smooth_and_residual(_directional_diff_1d(arr, rb_mask, axis), axis, sigma)[1]
        for axis in (1, 0)
    )
    return xp.stack([xp.abs(hp) for hp in residuals], axis=-1)


def noise_variance_of(residual_magnitude: np.ndarray) -> float:
    """Robust MAD-based noise variance from a directional high-pass magnitude."""
    xp, _ = array_modules(residual_magnitude)
    mad = float(xp.median(residual_magnitude))
    return (mad * 1.4826) ** 2 + 1e-12


def _lmmse_1d(
    diff: np.ndarray,
    *,
    axis: int,
    sigma: float,
    noise_variance: float | None,
) -> tuple[np.ndarray, np.ndarray]:
    """Apply 1D LMMSE filtering along `axis` and return (filtered_diff, error_variance)."""
    xp, _ = array_modules(diff)
    mu, hp = _smooth_and_residual(diff, axis, sigma)

    rad_y, rad_x = (0, 4) if axis == 1 else (4, 0)
    win = 9.0
    var_total = box_sum(hp * hp, rad_y, rad_x) / win

    if noise_variance is None:
        var_n = noise_variance_of(xp.abs(hp))
    else:
        var_n = max(float(noise_variance), 1e-12)

    var_s = xp.maximum(var_total - var_n, 0.0)
    gain = var_s / (var_s + var_n + 1e-12)
    est = mu + gain * hp
    err_var = var_n * gain + 1e-12
    return est, err_var


def demosaic_dlmmse2005(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    sigma: float = 2.0,
    noise_variance: float | tuple[float, float] | None = None,
    dtype: str = "float64",
) -> np.ndarray:
    """Directional LMMSE Bayer demosaicing (Zhang & Wu 2005, IEEE TIP).

    ``noise_variance`` may be one value or ``(horizontal, vertical)``.

    Preserves original CFA samples, avoids clipping, and exposes explicit
    smoothing scale `sigma` and optional `noise_variance`.
    """
    xp, ndi = array_modules(cfa)
    arr = validate_2d_cfa(cfa, "DLMMSE2005")
    masks = plane_masks(xp, arr.shape, visible_pattern)
    mask_r = masks["R"]
    mask_b = masks["B"]
    mask_g = masks["G1"] | masks["G2"]
    rb_mask = mask_r | mask_b

    diff_h = _directional_diff_1d(arr, rb_mask, axis=1)
    diff_v = _directional_diff_1d(arr, rb_mask, axis=0)

    var_h, var_v = (
        noise_variance if isinstance(noise_variance, tuple) else (noise_variance, noise_variance)
    )
    est_h, err_h = _lmmse_1d(diff_h, axis=1, sigma=sigma, noise_variance=var_h)
    est_v, err_v = _lmmse_1d(diff_v, axis=0, sigma=sigma, noise_variance=var_v)

    w_h = 1.0 / err_h
    w_v = 1.0 / err_v
    diff_g = (w_h * est_h + w_v * est_v) / (w_h + w_v)

    g_ch = arr.copy()
    g_ch[rb_mask] = arr[rb_mask] + diff_g[rb_mask]
    g_ch[mask_g] = arr[mask_g]

    # Reconstruct R and B via color differences (R - G) and (B - G)
    diff_r = xp.where(mask_r, arr - g_ch, 0.0)
    diff_b = xp.where(mask_b, arr - g_ch, 0.0)

    k_diag = xp.array(
        [[0.25, 0.0, 0.25], [0.0, 0.0, 0.0], [0.25, 0.0, 0.25]],
        dtype=np.float64,
    )
    diff_r_at_b = ndi.convolve(diff_r, k_diag, mode="mirror")
    diff_b_at_r = ndi.convolve(diff_b, k_diag, mode="mirror")

    diff_r_rb = diff_r.copy()
    diff_r_rb[mask_b] = diff_r_at_b[mask_b]
    diff_b_rb = diff_b.copy()
    diff_b_rb[mask_r] = diff_b_at_r[mask_r]

    k_axial = xp.array(
        [[0.0, 0.25, 0.0], [0.25, 0.0, 0.25], [0.0, 0.25, 0.0]],
        dtype=np.float64,
    )
    diff_r_g = ndi.convolve(diff_r_rb, k_axial, mode="mirror")
    diff_b_g = ndi.convolve(diff_b_rb, k_axial, mode="mirror")

    diff_r_full = xp.where(mask_g, diff_r_g, diff_r_rb)
    diff_b_full = xp.where(mask_g, diff_b_g, diff_b_rb)

    # Fallback edge polish via sparse bilinear for any boundary parity
    r_ch = g_ch + xp.where(
        rb_mask | mask_g, diff_r_full, interpolate_bilinear_sparse(diff_r, mask_r)
    )
    b_ch = g_ch + xp.where(
        rb_mask | mask_g, diff_b_full, interpolate_bilinear_sparse(diff_b, mask_b)
    )
    r_ch[mask_r] = arr[mask_r]
    b_ch[mask_b] = arr[mask_b]

    rgb = xp.stack((r_ch, g_ch, b_ch), axis=-1)
    if dtype == "float32":
        return rgb.astype(np.float32)
    return rgb
