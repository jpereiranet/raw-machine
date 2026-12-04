"""Superpixel Bayer demosaicing (REC-010, H04)."""

from __future__ import annotations

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError


def demosaic_superpixel(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    invalid_mask: np.ndarray | None = None,
    strict: bool = True,
    dtype: str = "float64",
) -> tuple[np.ndarray, np.ndarray | None]:
    """Reconstruct half-resolution RGB (H//2, W//2, 3) with G = (G1 + G2) / 2.

    Follows EQUAL_CHANNEL_MEAN: never weights G1/G2 by global sample counts.
    Incomplete trailing row/column (odd dimensions) are explicitly cropped.
    """
    arr = np.asarray(cfa, dtype=np.float64)
    if arr.ndim != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Superpixel expects 2D CFA array, got shape {arr.shape}",
        )
    h, w = arr.shape
    h2, w2 = (h // 2) * 2, (w // 2) * 2
    if h2 == 0 or w2 == 0:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"CFA shape {arr.shape} is too small for 2x2 superpixel",
        )

    cropped = arr[:h2, :w2]
    planes: dict[str, np.ndarray] = {}
    for r in range(2):
        for c in range(2):
            planes[visible_pattern[r][c]] = cropped[r::2, c::2]

    rgb = np.empty((h2 // 2, w2 // 2, 3), dtype=np.float64)
    rgb[..., 0] = planes["R"]
    rgb[..., 1] = 0.5 * (planes["G1"] + planes["G2"])
    rgb[..., 2] = planes["B"]

    out_invalid: np.ndarray | None = None
    if invalid_mask is not None:
        inv = np.asarray(invalid_mask, dtype=np.bool_)[:h2, :w2]
        c00 = inv[0::2, 0::2]
        c01 = inv[0::2, 1::2]
        c10 = inv[1::2, 0::2]
        c11 = inv[1::2, 1::2]
        if strict:
            out_invalid = c00 | c01 | c10 | c11
        else:
            out_invalid = c00 & c01 & c10 & c11

    if dtype == "float32":
        rgb = rgb.astype(np.float32)
    return rgb, out_invalid
