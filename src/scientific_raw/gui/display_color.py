"""Convert encoded working RGB to an explicitly sRGB-assumed display."""

from __future__ import annotations

import numpy as np

from scientific_raw.color.evaluator import D50_WHITE_XYZ, _bradford_adaptation_matrix
from scientific_raw.color.transforms import (
    _XYZ_D50_TO_PROPHOTO,
    _XYZ_D65_TO_ADOBE_RGB,
    _XYZ_D65_TO_SRGB,
    D65_WHITE_XYZ,
    apply_working_trc,
)


def working_rgb_to_display_srgb(rgb: np.ndarray, color_space: str) -> np.ndarray:
    """Convert encoded RGB to display sRGB; clip only the display result.

    This assumes an sRGB display. It does not apply a monitor ICC profile.
    """
    arr = np.asarray(rgb, dtype=np.float64)
    if arr.ndim < 1 or arr.shape[-1] != 3 or not np.isfinite(arr).all():
        raise ValueError("The image must contain finite RGB with three channels")
    if color_space not in ("srgb", "adobe_rgb", "prophoto"):
        raise ValueError("The preview requires sRGB, Adobe RGB or ProPhoto RGB")
    if color_space == "srgb":
        return np.clip(arr, 0.0, 1.0)
    values = np.maximum(arr, 0.0)
    if color_space == "adobe_rgb":
        linear = np.power(values, 563.0 / 256.0)
        matrix = _XYZ_D65_TO_SRGB @ np.linalg.inv(_XYZ_D65_TO_ADOBE_RGB)
    else:
        linear = np.where(values < 1.0 / 32.0, values / 16.0, values ** 1.8)
        matrix = (
            _XYZ_D65_TO_SRGB
            @ _bradford_adaptation_matrix(D50_WHITE_XYZ, D65_WHITE_XYZ)
            @ np.linalg.inv(_XYZ_D50_TO_PROPHOTO)
        )
    srgb_linear = linear @ matrix.T
    return apply_working_trc(np.clip(srgb_linear, 0.0, 1.0), "srgb")
