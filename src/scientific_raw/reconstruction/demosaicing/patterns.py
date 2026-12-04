"""Bayer pattern helpers and remosaicing utilities for demosaicing."""

from __future__ import annotations

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.decoders.cfa import bayer_plane_masks

BAYER_PATTERNS: dict[str, tuple[tuple[str, str], tuple[str, str]]] = {
    "RGGB": (("R", "G1"), ("G2", "B")),
    "BGGR": (("B", "G1"), ("G2", "R")),
    "GRBG": (("G1", "R"), ("B", "G2")),
    "GBRG": (("G1", "B"), ("R", "G2")),
}


def resolve_bayer_pattern(
    pattern: str | tuple[tuple[str, str], tuple[str, str]],
) -> tuple[tuple[str, str], tuple[str, str]]:
    """Resolve a Bayer pattern string or 2x2 tuple into canonical R/G1/G2/B layout."""
    if isinstance(pattern, str):
        if pattern not in BAYER_PATTERNS:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"Unsupported Bayer pattern string: {pattern!r}",
            )
        return BAYER_PATTERNS[pattern]
    if len(pattern) != 2 or len(pattern[0]) != 2 or len(pattern[1]) != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected 2x2 Bayer pattern, got {pattern!r}",
        )
    return (
        (str(pattern[0][0]), str(pattern[0][1])),
        (str(pattern[1][0]), str(pattern[1][1])),
    )


def remosaic_rgb_to_bayer(
    rgb: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    phase_offset: tuple[int, int] = (0, 0),
) -> np.ndarray:
    """Sample a 3-channel (H, W, 3) RGB image back onto a 2D Bayer CFA mosaic."""
    arr = np.asarray(rgb)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected (H, W, 3) RGB array for remosaicing, got {arr.shape}",
        )
    masks = bayer_plane_masks(arr.shape[:2], visible_pattern, phase_offset=phase_offset)
    cfa = np.empty(arr.shape[:2], dtype=arr.dtype)
    cfa[masks["R"]] = arr[..., 0][masks["R"]]
    cfa[masks["G1"]] = arr[..., 1][masks["G1"]]
    cfa[masks["G2"]] = arr[..., 1][masks["G2"]]
    cfa[masks["B"]] = arr[..., 2][masks["B"]]
    return cfa
