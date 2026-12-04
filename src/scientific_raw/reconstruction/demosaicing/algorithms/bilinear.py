"""Bilinear Bayer demosaicing with normalized boundary support (REC-011, H04)."""

from __future__ import annotations

import numpy as np
from scipy.ndimage import convolve

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.decoders.cfa import bayer_plane_masks

_K_RB = np.array(
    [
        [0.25, 0.5, 0.25],
        [0.50, 1.0, 0.50],
        [0.25, 0.5, 0.25],
    ],
    dtype=np.float64,
)

_K_G = np.array(
    [
        [0.00, 0.25, 0.00],
        [0.25, 1.00, 0.25],
        [0.00, 0.25, 0.00],
    ],
    dtype=np.float64,
)


def _normalized_interp(
    values: np.ndarray, mask: np.ndarray, kernel: np.ndarray
) -> np.ndarray:
    """Interpolate using zero-padded normalized convolution (exact on constant fields)."""
    m_float = mask.astype(np.float64)
    num = convolve(values * m_float, kernel, mode="constant", cval=0.0)
    den = convolve(m_float, kernel, mode="constant", cval=0.0)
    out = np.zeros_like(values, dtype=np.float64)
    valid = den > 0.0
    out[valid] = num[valid] / den[valid]
    out[mask] = values[mask]
    return out


def demosaic_bilinear(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    dtype: str = "float64",
) -> np.ndarray:
    """Per-channel bilinear interpolation preserving known CFA samples and borders."""
    arr = np.asarray(cfa, dtype=np.float64)
    if arr.ndim != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Bilinear expects 2D CFA array, got shape {arr.shape}",
        )

    masks = bayer_plane_masks(arr.shape, visible_pattern)
    mask_r = masks["R"]
    mask_g = masks["G1"] | masks["G2"]
    mask_b = masks["B"]

    r_ch = _normalized_interp(arr, mask_r, _K_RB)
    g_ch = _normalized_interp(arr, mask_g, _K_G)
    b_ch = _normalized_interp(arr, mask_b, _K_RB)

    rgb = np.stack((r_ch, g_ch, b_ch), axis=-1)
    if dtype == "float32":
        rgb = rgb.astype(np.float32)
    return rgb
