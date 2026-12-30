"""Unified 4-phase and 16-shot pixel-shift sample accumulator (H10.3-H10.5)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.decoders.cfa import CFA_PLANE_ORDER, bayer_plane_masks
from scientific_raw.reconstruction.multiframe.motion_detection import (
    detect_motion_from_accumulators,
)
from scientific_raw.reconstruction.multiframe.photometric_alignment import (
    PhotometricStabilityReport,
    check_photometric_stability,
)
from scientific_raw.reconstruction.pixel_shift.protocol import (
    GENERIC_BAYER_4PHASE_V1,
    CameraProtocol,
)

PixelShiftMode = Literal[
    "full_color",
    "high_resolution",
    "strict_scientific",
    "masked_scientific",
    "hybrid",
]


@dataclass(frozen=True)
class PixelShiftResult:
    """Output of 4-phase or 16-shot pixel-shift reconstruction."""

    rgb: np.ndarray
    valid_mask: np.ndarray
    motion_mask: np.ndarray
    interpolated_mask: np.ndarray
    coverage_counts: dict[str, np.ndarray]
    photometric_report: PhotometricStabilityReport
    measured_fraction: float


def reconstruct_pixel_shift(
    frames: tuple[np.ndarray, ...],
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    protocol: CameraProtocol = GENERIC_BAYER_4PHASE_V1,
    mode: PixelShiftMode = "masked_scientific",
    valid_masks: tuple[np.ndarray | None, ...] | None = None,
    weights: tuple[float, ...] | None = None,
    motion_std_threshold: float = 0.02,
    max_photometric_drift: float = 0.02,
    fallback_demosaic_fn: Callable[[np.ndarray], np.ndarray] | None = None,
    dtype: str = "float64",
) -> PixelShiftResult:
    """Accumulate Bayer frames onto native (scale=1) or 2x fine grid (scale=2) without bias.

    - Merges R, G1, G2, B separately; G = 0.5 * (G1 + G2) when both valid (PS-003).
    - Preserves < 0 and > 1 without clipping.
    - Enforces strict_scientific, masked_scientific, full_color, high_resolution, and hybrid modes.
    """
    if len(frames) != len(protocol.shifts):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Protocol {protocol.protocol_id!r} expects {len(protocol.shifts)} frames, "
            f"got {len(frames)}",
        )
    if mode == "full_color" and protocol.output_scale != 1:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "mode='full_color' requires protocol with output_scale=1",
        )
    if mode == "high_resolution" and protocol.output_scale < 2:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "mode='high_resolution' requires protocol with output_scale >= 2",
        )
    if mode == "hybrid" and fallback_demosaic_fn is None:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "mode='hybrid' requires an explicit fallback_demosaic_fn",
        )

    base_shape = np.asarray(frames[0]).shape
    if len(base_shape) != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected 2D CFA frames, got {base_shape}",
        )
    for idx, frame in enumerate(frames):
        if np.asarray(frame).shape != base_shape:
            raise ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                f"Frame {idx} shape {np.asarray(frame).shape} != {base_shape}",
            )

    photometric = check_photometric_stability(
        frames,
        visible_pattern,
        max_drift_fraction=max_photometric_drift,
        valid_masks=valid_masks,
    )
    if mode == "strict_scientific" and not photometric.stable:
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Photometric drift {photometric.max_relative_drift:.4f} exceeds {max_photometric_drift}",
        )

    h, w = base_shape
    scale = int(protocol.output_scale)
    out_h, out_w = h * scale, w * scale

    sums = {p: np.zeros((out_h, out_w), dtype=np.float64) for p in CFA_PLANE_ORDER}
    sum_sq = {p: np.zeros((out_h, out_w), dtype=np.float64) for p in CFA_PLANE_ORDER}
    w_sums = {p: np.zeros((out_h, out_w), dtype=np.float64) for p in CFA_PLANE_ORDER}
    counts = {p: np.zeros((out_h, out_w), dtype=np.int32) for p in CFA_PLANE_ORDER}

    plane_masks = bayer_plane_masks((h, w), visible_pattern)
    frame_weights = weights if weights is not None else tuple(1.0 for _ in frames)

    for idx, (frame, (dx_raw, dy_raw), wk) in enumerate(
        zip(frames, protocol.shifts, frame_weights, strict=True)
    ):
        arr = np.asarray(frame, dtype=np.float64)
        vmask = (
            np.ones((h, w), dtype=np.bool_)
            if valid_masks is None or valid_masks[idx] is None
            else np.asarray(valid_masks[idx], dtype=np.bool_)
        )
        # Map native (y, x) -> fine grid (scale*y + dy, scale*x + dx)
        dx = int(dx_raw)
        dy = int(dy_raw)
        for plane in CFA_PLANE_ORDER:
            pm = plane_masks[plane] & vmask
            ys, xs = np.nonzero(pm)
            fy = scale * ys + dy
            fx = scale * xs + dx
            in_bounds = (fy >= 0) & (fy < out_h) & (fx >= 0) & (fx < out_w)
            fy = fy[in_bounds]
            fx = fx[in_bounds]
            vals = arr[ys[in_bounds], xs[in_bounds]]

            np.add.at(sums[plane], (fy, fx), wk * vals)
            np.add.at(sum_sq[plane], (fy, fx), vals * vals)
            np.add.at(w_sums[plane], (fy, fx), wk)
            np.add.at(counts[plane], (fy, fx), 1)

    # Check coverage and motion
    covered = np.ones((out_h, out_w), dtype=np.bool_)
    motion_mask = np.zeros((out_h, out_w), dtype=np.bool_)
    for plane in CFA_PLANE_ORDER:
        covered &= counts[plane] >= protocol.expected_phases_per_position[plane]
        motion_mask |= detect_motion_from_accumulators(
            sum_sq[plane], sums[plane], counts[plane], std_threshold=motion_std_threshold
        )

    valid_mask = covered & (~motion_mask)
    if mode == "strict_scientific" and np.any(motion_mask):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "Motion detected in strict_scientific pixel-shift mode",
        )

    r_mean = np.divide(sums["R"], w_sums["R"], out=np.zeros((out_h, out_w)), where=w_sums["R"] > 0)
    g1_mean = np.divide(
        sums["G1"], w_sums["G1"], out=np.zeros((out_h, out_w)), where=w_sums["G1"] > 0
    )
    g2_mean = np.divide(
        sums["G2"], w_sums["G2"], out=np.zeros((out_h, out_w)), where=w_sums["G2"] > 0
    )
    b_mean = np.divide(sums["B"], w_sums["B"], out=np.zeros((out_h, out_w)), where=w_sums["B"] > 0)

    rgb = np.zeros((out_h, out_w, 3), dtype=np.float64)
    rgb[..., 0] = r_mean
    rgb[..., 1] = 0.5 * (g1_mean + g2_mean)
    rgb[..., 2] = b_mean

    interpolated_mask = np.zeros((out_h, out_w), dtype=np.bool_)
    if mode == "hybrid" and fallback_demosaic_fn is not None and not np.all(valid_mask):
        fb_rgb = np.asarray(
            fallback_demosaic_fn(np.asarray(frames[0], dtype=np.float64)), dtype=np.float64
        )
        if scale > 1:
            fb_rgb = np.repeat(np.repeat(fb_rgb, scale, axis=0), scale, axis=1)
        need_fill = ~valid_mask
        rgb[need_fill] = fb_rgb[need_fill]
        interpolated_mask = need_fill

    if dtype == "float32":
        rgb = rgb.astype(np.float32)

    measured_frac = (
        float(np.count_nonzero(valid_mask) / valid_mask.size) if valid_mask.size else 0.0
    )
    return PixelShiftResult(
        rgb=rgb,
        valid_mask=valid_mask,
        motion_mask=motion_mask,
        interpolated_mask=interpolated_mask,
        coverage_counts=counts,
        photometric_report=photometric,
        measured_fraction=measured_frac,
    )
