"""Synthetic 4-phase pixel-shift accumulator (PS-003, PS-004, PS-T01)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.decoders.cfa import CFA_PLANE_ORDER, bayer_plane_masks
from scientific_raw.reconstruction.pixel_shift.protocol import (
    GENERIC_BAYER_4PHASE_V1,
    CameraProtocol,
)


@dataclass(frozen=True)
class PixelShiftSyntheticResult:
    """Output of 4-phase synthetic pixel-shift accumulation."""

    rgb: np.ndarray
    valid_mask: np.ndarray
    coverage_counts: dict[str, np.ndarray]


def reconstruct_4phase_synthetic(
    frames: tuple[np.ndarray, ...],
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    protocol: CameraProtocol = GENERIC_BAYER_4PHASE_V1,
) -> PixelShiftSyntheticResult:
    """Accumulate 4-phase integer-shifted Bayer frames onto reference grid without interpolation.

    Follows PS-003: accumulates R, G1, G2, B separately, then computes G = 0.5 * (G1 + G2).
    """
    if len(frames) != len(protocol.shifts):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Protocol {protocol.protocol_id!r} expects {len(protocol.shifts)} frames, "
            f"got {len(frames)}",
        )

    base_shape = np.asarray(frames[0]).shape
    if len(base_shape) != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected 2D CFA frames, got shape {base_shape}",
        )
    for idx, frame in enumerate(frames):
        if np.asarray(frame).shape != base_shape:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"Frame {idx} shape {np.asarray(frame).shape} != {base_shape}",
            )

    h, w = base_shape
    sums = {p: np.zeros((h, w), dtype=np.float64) for p in CFA_PLANE_ORDER}
    counts = {p: np.zeros((h, w), dtype=np.int32) for p in CFA_PLANE_ORDER}

    plane_masks = bayer_plane_masks((h, w), visible_pattern)

    for frame, (dx, dy) in zip(frames, protocol.shifts, strict=True):
        arr = np.asarray(frame, dtype=np.float64)
        # sample_to_reference: sample at (y, x) in frame lands at (y + dy, x + dx) in reference.
        y_src_start = max(0, -dy)
        y_src_end = min(h, h - dy)
        x_src_start = max(0, -dx)
        x_src_end = min(w, w - dx)

        y_dst_start = max(0, dy)
        y_dst_end = min(h, h + dy)
        x_dst_start = max(0, dx)
        x_dst_end = min(w, w + dx)

        for plane in CFA_PLANE_ORDER:
            m_src = plane_masks[plane][y_src_start:y_src_end, x_src_start:x_src_end]
            vals = arr[y_src_start:y_src_end, x_src_start:x_src_end]
            sums[plane][y_dst_start:y_dst_end, x_dst_start:x_dst_end][m_src] += vals[m_src]
            counts[plane][y_dst_start:y_dst_end, x_dst_start:x_dst_end][m_src] += 1

    valid = np.ones((h, w), dtype=np.bool_)
    for plane in CFA_PLANE_ORDER:
        valid &= counts[plane] >= protocol.expected_phases_per_position[plane]

    rgb = np.zeros((h, w, 3), dtype=np.float64)
    r_mean = np.divide(sums["R"], counts["R"], out=np.zeros((h, w)), where=counts["R"] > 0)
    g1_mean = np.divide(sums["G1"], counts["G1"], out=np.zeros((h, w)), where=counts["G1"] > 0)
    g2_mean = np.divide(sums["G2"], counts["G2"], out=np.zeros((h, w)), where=counts["G2"] > 0)
    b_mean = np.divide(sums["B"], counts["B"], out=np.zeros((h, w)), where=counts["B"] > 0)

    rgb[..., 0] = r_mean
    rgb[..., 1] = 0.5 * (g1_mean + g2_mean)
    rgb[..., 2] = b_mean

    return PixelShiftSyntheticResult(rgb=rgb, valid_mask=valid, coverage_counts=counts)
