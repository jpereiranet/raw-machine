"""Lateral chromatic aberration (LCA) radial + shift models and resampling (H09.1)."""

from __future__ import annotations

import math

import numpy as np
from scipy.ndimage import map_coordinates

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import StrictModel


class ChannelCaModel(StrictModel):
    """Subpixel shift + radial polynomial warp model for one color channel relative to Green."""

    dx: float = 0.0
    dy: float = 0.0
    k1: float = 0.0
    k2: float = 0.0


class LateralCaParameters(StrictModel):
    """Explicit lateral chromatic aberration parameters for R and B channels."""

    r_model: ChannelCaModel = ChannelCaModel()
    b_model: ChannelCaModel = ChannelCaModel()
    center_xy: tuple[float, float] | None = None
    interpolation_order: int = 1


def _compute_source_coords(
    yy: np.ndarray,
    xx: np.ndarray,
    *,
    cx: float,
    cy: float,
    half_diag: float,
    model: ChannelCaModel,
) -> tuple[np.ndarray, np.ndarray]:
    """Map target pixel coordinates (yy, xx) to source coordinates under radial+shift model."""
    rx = (xx - cx) / half_diag
    ry = (yy - cy) / half_diag
    r2 = rx * rx + ry * ry
    radial_scale = 1.0 + model.k1 * r2 + model.k2 * (r2 * r2)
    src_x = cx + (xx - cx) * radial_scale + model.dx
    src_y = cy + (yy - cy) * radial_scale + model.dy
    return src_y, src_x


def correct_lca_cfa(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    params: LateralCaParameters,
    *,
    dtype: str = "float64",
) -> tuple[np.ndarray, np.ndarray]:
    """Correct lateral CA directly on a 2D Bayer CFA by warping R and B subgrids in-plane.

    G1 and G2 samples remain untouched. Returns (corrected_cfa, out_of_bounds_mask).
    """
    arr = np.asarray(cfa, dtype=np.float64)
    if arr.ndim != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"correct_lca_cfa expects 2D CFA array, got shape {arr.shape}",
        )
    if params.interpolation_order not in (1, 3):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"interpolation_order must be 1 or 3, got {params.interpolation_order}",
        )

    h, w = arr.shape
    cx, cy = params.center_xy if params.center_xy is not None else ((w - 1) * 0.5, (h - 1) * 0.5)
    half_diag = max(math.hypot(w * 0.5, h * 0.5), 1.0)

    out = arr.copy()
    oob_mask = np.zeros((h, w), dtype=np.bool_)

    model_map = {"R": params.r_model, "B": params.b_model}
    for r0 in range(2):
        for c0 in range(2):
            plane = visible_pattern[r0][c0]
            if plane not in model_map:
                continue
            model = model_map[plane]
            sub = arr[r0::2, c0::2]
            sh, sw = sub.shape
            yy, xx = np.meshgrid(
                np.arange(r0, h, 2, dtype=np.float64),
                np.arange(c0, w, 2, dtype=np.float64),
                indexing="ij",
            )
            src_y, src_x = _compute_source_coords(
                yy, xx, cx=cx, cy=cy, half_diag=half_diag, model=model
            )
            # Convert full-CFA source coordinates into subgrid coordinates
            sub_y = (src_y - r0) * 0.5
            sub_x = (src_x - c0) * 0.5
            oob_sub = (sub_y < 0.0) | (sub_y > sh - 1) | (sub_x < 0.0) | (sub_x > sw - 1)
            oob_mask[r0::2, c0::2] = oob_sub

            warped = map_coordinates(
                sub,
                [sub_y, sub_x],
                order=params.interpolation_order,
                mode="nearest",
                prefilter=(params.interpolation_order == 3),
            )
            out[r0::2, c0::2] = warped

    if dtype == "float32":
        return out.astype(np.float32), oob_mask
    return out, oob_mask


def correct_lca_rgb(
    rgb: np.ndarray,
    params: LateralCaParameters,
    *,
    dtype: str = "float64",
) -> tuple[np.ndarray, np.ndarray]:
    """Correct lateral CA on a reconstructed (H, W, 3) RGB image relative to Green."""
    arr = np.asarray(rgb, dtype=np.float64)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"correct_lca_rgb expects (H, W, 3) RGB array, got shape {arr.shape}",
        )
    if params.interpolation_order not in (1, 3):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"interpolation_order must be 1 or 3, got {params.interpolation_order}",
        )

    h, w, _ = arr.shape
    cx, cy = params.center_xy if params.center_xy is not None else ((w - 1) * 0.5, (h - 1) * 0.5)
    half_diag = max(math.hypot(w * 0.5, h * 0.5), 1.0)
    yy, xx = np.meshgrid(
        np.arange(h, dtype=np.float64), np.arange(w, dtype=np.float64), indexing="ij"
    )

    out = arr.copy()
    oob_mask = np.zeros((h, w), dtype=np.bool_)

    for ch_idx, model in ((0, params.r_model), (2, params.b_model)):
        src_y, src_x = _compute_source_coords(
            yy, xx, cx=cx, cy=cy, half_diag=half_diag, model=model
        )
        oob_mask |= (src_y < 0.0) | (src_y > h - 1) | (src_x < 0.0) | (src_x > w - 1)
        out[..., ch_idx] = map_coordinates(
            arr[..., ch_idx],
            [src_y, src_x],
            order=params.interpolation_order,
            mode="nearest",
            prefilter=(params.interpolation_order == 3),
        )

    if dtype == "float32":
        return out.astype(np.float32), oob_mask
    return out, oob_mask
