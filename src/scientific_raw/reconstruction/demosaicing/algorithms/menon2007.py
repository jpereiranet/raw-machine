"""Menon et al. (2007) DDFAPD directional Bayer demosaicing (REC-013, H04)."""

# The array module (NumPy or CuPy) is chosen at run time, so its results are untyped.
# mypy: disable-error-code="no-any-return"

from __future__ import annotations

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.backend import array_modules
from scientific_raw.reconstruction.demosaicing.algorithms._common import (
    plane_masks,
)


def _pad_reflect(arr: np.ndarray, pad: int) -> np.ndarray:
    """Phase-preserving reflect padding around border pixels."""
    xp, _ = array_modules(arr)
    return xp.pad(arr, pad, mode="reflect")


def demosaic_menon2007(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    refining: bool = True,
    dtype: str = "float64",
) -> np.ndarray:
    """Directional Filtering and A Posteriori Decision (Menon 2007) in float64.

    Preserves original CFA samples, avoids clipping (< 0 and > 1 preserved),
    and uses phase-preserving reflect padding at boundaries.
    """
    xp, ndi = array_modules(cfa)
    arr = xp.asarray(cfa, dtype=xp.float64)
    if arr.ndim != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Menon2007 expects 2D CFA array, got shape {arr.shape}",
        )

    masks = plane_masks(xp, arr.shape, visible_pattern)
    mask_r = masks["R"]
    mask_b = masks["B"]
    mask_g = masks["G1"] | masks["G2"]
    rb_mask = mask_r | mask_b

    # Step 1: Directional H and V green estimates (2nd-order Laplacian correction)
    p = _pad_reflect(arr, 2)
    c = p[2:-2, 2:-2]
    g_h = 0.5 * (p[2:-2, 1:-3] + p[2:-2, 3:-1]) + 0.25 * (2.0 * c - p[2:-2, 0:-4] - p[2:-2, 4:])
    g_v = 0.5 * (p[1:-3, 2:-2] + p[3:-1, 2:-2]) + 0.25 * (2.0 * c - p[0:-4, 2:-2] - p[4:, 2:-2])

    g_h_full = xp.where(rb_mask, g_h, arr)
    g_v_full = xp.where(rb_mask, g_v, arr)

    # Step 2: Color difference planes C_H, C_V and directional gradients
    c_h = xp.where(rb_mask, arr - g_h_full, g_h_full - arr)
    c_v = xp.where(rb_mask, arr - g_v_full, g_v_full - arr)

    pc_h = _pad_reflect(c_h, 2)
    pc_v = _pad_reflect(c_v, 2)
    grad_h = xp.abs(pc_h[2:-2, 2:-2] - pc_h[2:-2, 0:-4]) + xp.abs(pc_h[2:-2, 2:-2] - pc_h[2:-2, 4:])
    grad_v = xp.abs(pc_v[2:-2, 2:-2] - pc_v[0:-4, 2:-2]) + xp.abs(pc_v[2:-2, 2:-2] - pc_v[4:, 2:-2])

    k_local = xp.ones((5, 5), dtype=xp.float64)
    delta_h = ndi.convolve(grad_h, k_local, mode="mirror")
    delta_v = ndi.convolve(grad_v, k_local, mode="mirror")

    # A posteriori decision: pick direction with smaller local color-difference variation
    g_ch = xp.where(delta_h <= delta_v, g_h_full, g_v_full)
    g_ch[mask_g] = arr[mask_g]

    # Step 3: Interpolate R - G and B - G on color-difference planes
    diff_r = xp.zeros_like(arr)
    diff_b = xp.zeros_like(arr)
    diff_r[mask_r] = arr[mask_r] - g_ch[mask_r]
    diff_b[mask_b] = arr[mask_b] - g_ch[mask_b]

    k_diag = xp.array(
        [[0.25, 0.0, 0.25], [0.0, 0.0, 0.0], [0.25, 0.0, 0.25]],
        dtype=xp.float64,
    )
    k_axial = xp.array(
        [[0.0, 0.25, 0.0], [0.25, 0.0, 0.25], [0.0, 0.25, 0.0]],
        dtype=xp.float64,
    )

    # At opposite R/B sites: 4-diagonal average of color difference
    diff_r_at_b = ndi.convolve(diff_r, k_diag, mode="mirror")
    diff_b_at_r = ndi.convolve(diff_b, k_diag, mode="mirror")

    diff_r_full = diff_r.copy()
    diff_r_full[mask_b] = diff_r_at_b[mask_b]
    diff_b_full = diff_b.copy()
    diff_b_full[mask_r] = diff_b_at_r[mask_r]

    # At G sites: 4-axial average of color difference (now populated at both R and B)
    diff_r_at_g = ndi.convolve(diff_r_full, k_axial, mode="mirror")
    diff_b_at_g = ndi.convolve(diff_b_full, k_axial, mode="mirror")
    diff_r_full[mask_g] = diff_r_at_g[mask_g]
    diff_b_full[mask_g] = diff_b_at_g[mask_g]

    r_ch = g_ch + diff_r_full
    b_ch = g_ch + diff_b_full

    if refining:
        # Optional Menon (2007) refinement step on G using updated R/B color differences
        k_g_ref = xp.array(
            [[0.0, 0.25, 0.0], [0.25, 0.0, 0.25], [0.0, 0.25, 0.0]],
            dtype=xp.float64,
        )
        g_ref_r = arr - ndi.convolve(diff_r_full, k_g_ref, mode="mirror")
        g_ref_b = arr - ndi.convolve(diff_b_full, k_g_ref, mode="mirror")
        g_ch = xp.where(mask_r, g_ref_r, xp.where(mask_b, g_ref_b, g_ch))
        r_ch = g_ch + diff_r_full
        b_ch = g_ch + diff_b_full

    # Guarantee exact preservation of original CFA samples
    r_ch[mask_r] = arr[mask_r]
    g_ch[mask_g] = arr[mask_g]
    b_ch[mask_b] = arr[mask_b]

    rgb = xp.stack((r_ch, g_ch, b_ch), axis=-1)
    if dtype == "float32":
        rgb = rgb.astype(xp.float32)
    return rgb
