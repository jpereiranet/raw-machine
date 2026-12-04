"""Reference radiometric linearization, black subtraction, and DNG per-plane normalization."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from scientific_raw.core.buffers import MaskSet
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.decoders.cfa import CFA_PLANE_ORDER, bayer_plane_masks


def apply_linearization_lut(data: np.ndarray, lut: np.ndarray) -> np.ndarray:
    """Apply a 1D DNG LinearizationTable: L(d) = LUT[min(d, len(LUT) - 1)].

    Rejects negative inputs or invalid LUTs (no Python negative indexing, RAW-RAD-004).
    """
    lut_arr = np.asarray(lut, dtype=np.float64)
    if lut_arr.ndim != 1 or lut_arr.size == 0:
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "Linearization LUT must be a non-empty 1D array",
        )
    if not np.all(np.isfinite(lut_arr)):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "Linearization LUT contains non-finite values",
        )

    arr = np.asarray(data)
    if not np.issubdtype(arr.dtype, np.integer):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Linearization LUT requires integer DN input, got {arr.dtype}",
        )
    if np.any(arr < 0):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "Linearization LUT input contains negative values",
        )

    indices = np.minimum(arr.astype(np.int64), lut_arr.size - 1)
    return lut_arr[indices]


def build_black_level_map(
    shape: tuple[int, int],
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    black_per_plane: dict[str, float],
    *,
    delta_h: np.ndarray | None = None,
    delta_v: np.ndarray | None = None,
    phase_offset: tuple[int, int] = (0, 0),
) -> tuple[np.ndarray, dict[str, float]]:
    """Build per-pixel b(y, x) and global per-plane b_max(c) in float64."""
    height, width = shape
    plane_masks = bayer_plane_masks(shape, visible_pattern, phase_offset=phase_offset)

    black_map = np.zeros((height, width), dtype=np.float64)
    for plane in CFA_PLANE_ORDER:
        if plane not in black_per_plane:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                f"Missing black level for plane {plane!r}",
            )
        black_map[plane_masks[plane]] = float(black_per_plane[plane])

    if delta_h is not None:
        dh = np.asarray(delta_h, dtype=np.float64)
        if dh.shape != (width,):
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                f"delta_h shape {dh.shape} does not match width {width}",
            )
        black_map += dh[None, :]

    if delta_v is not None:
        dv = np.asarray(delta_v, dtype=np.float64)
        if dv.shape != (height,):
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                f"delta_v shape {dv.shape} does not match height {height}",
            )
        black_map += dv[:, None]

    b_max: dict[str, float] = {}
    for plane in CFA_PLANE_ORDER:
        mask = plane_masks[plane]
        if not np.any(mask):
            b_max[plane] = float(black_per_plane[plane])
        else:
            b_max[plane] = float(np.max(black_map[mask]))

    return black_map, b_max


def compute_effective_denominators(
    white_per_plane: dict[str, float],
    b_max_per_plane: dict[str, float],
) -> tuple[dict[str, float], str, float | None]:
    """Compute D_c = W_c - b_max(c) > 0 and normalization type."""
    denominators: dict[str, float] = {}
    for plane in CFA_PLANE_ORDER:
        if plane not in white_per_plane or plane not in b_max_per_plane:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                f"Missing white or black level for plane {plane!r}",
            )
        denom = float(white_per_plane[plane]) - float(b_max_per_plane[plane])
        if not np.isfinite(denom) or denom <= 0.0:
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                f"Invalid denominator D_{plane}={denom} (must be > 0)",
                details={"plane": plane, "denominator": denom},
            )
        denominators[plane] = denom

    vals = list(denominators.values())
    if max(vals) - min(vals) <= 1e-9:
        return denominators, "common_denominator", float(vals[0])
    return denominators, "per_plane_denominator", None


def normalize_cfa_dng_per_plane(
    data: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    black_per_plane: dict[str, float],
    white_per_plane: dict[str, float],
    *,
    lut: np.ndarray | None = None,
    delta_h: np.ndarray | None = None,
    delta_v: np.ndarray | None = None,
    phase_offset: tuple[int, int] = (0, 0),
    target_dtype: str = "float64",
) -> tuple[np.ndarray, MaskSet, dict[str, Any]]:
    """Apply Adobe DNG 1.7.1.0 p.99 per-plane normalization without clipping."""
    if target_dtype not in ("float64", "float32"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported target_dtype {target_dtype!r}; expected 'float64' or 'float32'",
        )

    arr = np.asarray(data)
    if arr.ndim != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected 2D CFA array, got shape {arr.shape}",
        )

    linear_dn = apply_linearization_lut(arr, lut) if lut is not None else arr.astype(np.float64)
    plane_masks = bayer_plane_masks(arr.shape, visible_pattern, phase_offset=phase_offset)

    # Saturation mask in DN domain BEFORE rescaling (RAW-RAD-003, RAW-RAD-004).
    saturated = np.zeros(arr.shape, dtype=np.bool_)
    for plane in CFA_PLANE_ORDER:
        saturated |= plane_masks[plane] & (linear_dn >= float(white_per_plane[plane]))

    black_map, b_max = build_black_level_map(
        arr.shape,
        visible_pattern,
        black_per_plane,
        delta_h=delta_h,
        delta_v=delta_v,
        phase_offset=phase_offset,
    )
    denominators, norm_type, common_denom = compute_effective_denominators(
        white_per_plane, b_max
    )

    denom_map = np.empty(arr.shape, dtype=np.float64)
    for plane in CFA_PLANE_ORDER:
        denom_map[plane_masks[plane]] = denominators[plane]

    normalized = (linear_dn - black_map) / denom_map
    if target_dtype == "float32":
        normalized = normalized.astype(np.float32)

    masks = MaskSet(
        saturated=saturated,
        negative=(normalized < 0.0),
    )
    info = {
        "b_max_per_plane": b_max,
        "effective_denominator_per_plane_dn": denominators,
        "normalization_type": norm_type,
        "common_denominator_dn": common_denom,
    }
    return normalized, masks, info


def normalize_raw_vector_4plane(
    dn_4: Sequence[float] | np.ndarray,
    black_4: Sequence[float] | np.ndarray,
    white_4: Sequence[float] | np.ndarray,
    *,
    dtype: str = "float64",
) -> tuple[np.ndarray, np.ndarray]:
    """Normalize a 4-element [R, G1, G2, B] vector using dng_per_plane_max_black."""
    dn = np.asarray(dn_4, dtype=np.float64)
    black = np.asarray(black_4, dtype=np.float64)
    white = np.asarray(white_4, dtype=np.float64)
    if dn.shape != (4,) or black.shape != (4,) or white.shape != (4,):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "4-plane vector normalization expects shape (4,) for dn, black, and white",
        )
    denom = white - black
    if np.any(denom <= 0.0):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "All 4-plane denominators W_c - b_c must be > 0",
        )
    saturated = dn >= white
    out = (dn - black) / denom
    if dtype == "float32":
        out = out.astype(np.float32)
    return out, saturated
