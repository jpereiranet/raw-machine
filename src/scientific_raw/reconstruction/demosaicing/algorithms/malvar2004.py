"""Malvar-He-Cutler (2004) 5x5 linear multichannel Bayer demosaicing (REC-012, H04)."""

from __future__ import annotations

import numpy as np
from scipy.ndimage import convolve

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.decoders.cfa import bayer_plane_masks

# Exact 5x5 Malvar-He-Cutler (2004) kernels scaled by 1/8.
_K_G_AT_RB = (
    np.array(
        [
            [0.0, 0.0, -1.0, 0.0, 0.0],
            [0.0, 0.0, 2.0, 0.0, 0.0],
            [-1.0, 2.0, 4.0, 2.0, -1.0],
            [0.0, 0.0, 2.0, 0.0, 0.0],
            [0.0, 0.0, -1.0, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    / 8.0
)

_K_RB_AT_G_SAME_ROW = (
    np.array(
        [
            [0.0, 0.0, 0.5, 0.0, 0.0],
            [0.0, -1.0, 0.0, -1.0, 0.0],
            [-1.0, 4.0, 5.0, 4.0, -1.0],
            [0.0, -1.0, 0.0, -1.0, 0.0],
            [0.0, 0.0, 0.5, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    / 8.0
)

_K_RB_AT_G_SAME_COL = _K_RB_AT_G_SAME_ROW.T.copy()

_K_RB_AT_OPPOSITE = (
    np.array(
        [
            [0.0, 0.0, -1.5, 0.0, 0.0],
            [0.0, 2.0, 0.0, 2.0, 0.0],
            [-1.5, 0.0, 6.0, 0.0, -1.5],
            [0.0, 2.0, 0.0, 2.0, 0.0],
            [0.0, 0.0, -1.5, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    / 8.0
)


def demosaic_malvar2004(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    dtype: str = "float64",
) -> np.ndarray:
    """Apply Malvar-He-Cutler (2004) 5x5 linear demosaicing without clipping.

    Uses phase-preserving 'reflect' padding (mirroring around border pixels) and
    restores original CFA samples identically.
    """
    arr = np.asarray(cfa, dtype=np.float64)
    if arr.ndim != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Malvar2004 expects 2D CFA array, got shape {arr.shape}",
        )

    masks = bayer_plane_masks(arr.shape, visible_pattern)
    mask_r = masks["R"]
    mask_b = masks["B"]
    mask_g = masks["G1"] | masks["G2"]

    # Determine which G positions lie in an R-row vs a B-row.
    r_rows = np.any(mask_r, axis=1)
    mask_g_in_r_row = mask_g & r_rows[:, None]
    mask_g_in_b_row = mask_g & (~r_rows[:, None])

    g_at_rb = convolve(arr, _K_G_AT_RB, mode="mirror")
    rb_h = convolve(arr, _K_RB_AT_G_SAME_ROW, mode="mirror")
    rb_v = convolve(arr, _K_RB_AT_G_SAME_COL, mode="mirror")
    rb_opp = convolve(arr, _K_RB_AT_OPPOSITE, mode="mirror")

    r_ch = arr.copy()
    r_ch[mask_g_in_r_row] = rb_h[mask_g_in_r_row]
    r_ch[mask_g_in_b_row] = rb_v[mask_g_in_b_row]
    r_ch[mask_b] = rb_opp[mask_b]
    r_ch[mask_r] = arr[mask_r]

    g_ch = arr.copy()
    g_ch[mask_r | mask_b] = g_at_rb[mask_r | mask_b]
    g_ch[mask_g] = arr[mask_g]

    b_ch = arr.copy()
    b_ch[mask_g_in_b_row] = rb_h[mask_g_in_b_row]
    b_ch[mask_g_in_r_row] = rb_v[mask_g_in_r_row]
    b_ch[mask_r] = rb_opp[mask_r]
    b_ch[mask_b] = arr[mask_b]

    rgb = np.stack((r_ch, g_ch, b_ch), axis=-1)
    if dtype == "float32":
        rgb = rgb.astype(np.float32)
    return rgb
