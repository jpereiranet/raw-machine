"""Photometric stability verification across multiframe captures (H10.2, PS-006)."""

from __future__ import annotations

import numpy as np

from scientific_raw.core.metadata import StrictModel
from scientific_raw.decoders.cfa import bayer_plane_masks


class PhotometricStabilityReport(StrictModel):
    """Per-frame relative intensity stability diagnostics (no silent renormalization)."""

    stable: bool
    max_relative_drift: float
    frame_mean_ratios: tuple[float, ...]


def check_photometric_stability(
    frames: tuple[np.ndarray, ...],
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    max_drift_fraction: float = 0.02,
    valid_masks: tuple[np.ndarray | None, ...] | None = None,
) -> PhotometricStabilityReport:
    """Measure global same-channel intensity stability across frames without modifying data."""
    if not frames:
        return PhotometricStabilityReport(
            stable=True, max_relative_drift=0.0, frame_mean_ratios=()
        )

    h, w = frames[0].shape
    masks = bayer_plane_masks((h, w), visible_pattern)
    g_mask = masks["G1"] | masks["G2"]

    ref_mask = g_mask if valid_masks is None or valid_masks[0] is None else (g_mask & valid_masks[0])
    ref_mean = float(np.mean(np.asarray(frames[0], dtype=np.float64)[ref_mask]))
    if abs(ref_mean) <= 1e-12:
        ref_mean = 1e-12

    ratios: list[float] = []
    max_drift = 0.0
    for idx, frame in enumerate(frames):
        m = (
            g_mask
            if valid_masks is None or valid_masks[idx] is None
            else (g_mask & valid_masks[idx])  # type: ignore[operator]
        )
        mean_val = float(np.mean(np.asarray(frame, dtype=np.float64)[m]))
        ratio = mean_val / ref_mean
        ratios.append(ratio)
        max_drift = max(max_drift, abs(ratio - 1.0))

    return PhotometricStabilityReport(
        stable=(max_drift <= max_drift_fraction),
        max_relative_drift=max_drift,
        frame_mean_ratios=tuple(ratios),
    )
