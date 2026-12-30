"""Before/after native CFA statistics with identical ROI and mask support."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import numpy as np

from sensor_noise_core.chart import _roi_bounds, _roi_raster
from sensor_noise_core.types import PatchROI, RawNoiseInput


def compare_noise(
    raw: RawNoiseInput,
    after: np.ndarray,
    rois: list[PatchROI],
    *,
    max_roi_pixels: int = 4_000_000,
    max_rois: int = 512,
    cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Compute untrimmed mean and detrended sample variance on identical samples."""
    if not isinstance(raw, RawNoiseInput) or not isinstance(after, np.ndarray):
        raise ValueError("native CFA input and output array are required")
    if (
        after.shape != raw.mosaic.shape
        or not np.issubdtype(after.dtype, np.floating)
        or not np.isfinite(after).all()
    ):
        raise ValueError("output must be finite floating CFA with the same shape")
    if type(max_roi_pixels) is not int or max_roi_pixels <= 0:
        raise ValueError("max_roi_pixels must be positive")
    if type(max_rois) is not int or max_rois <= 0 or len(rois) > max_rois:
        raise ValueError("ROI count exceeds configured diagnostic budget")
    if any(
        not isinstance(roi, PatchROI) or roi.capture_sha256 != raw.capture_sha256 for roi in rois
    ):
        raise ValueError("all ROIs must be bound to the current capture")
    if len({r.patch_id for r in rois}) != len(rois):
        raise ValueError("patch IDs must be unique")
    valid = raw.valid_mask & ~raw.saturation_mask
    for mask in (raw.defect_mask, raw.near_saturation_mask, raw.black_clipped_mask):
        if mask is not None:
            valid &= ~mask
    patches = []
    for roi in rois:
        if cancelled is not None and cancelled():
            raise InterruptedError("noise comparison cancelled")
        x0, y0, x1, y1 = _roi_bounds(roi)
        if x0 < 0 or y0 < 0 or x1 > after.shape[1] or y1 > after.shape[0] or x1 <= x0 or y1 <= y0:
            raise ValueError("ROI outside CFA")
        if (x1 - x0) * (y1 - y0) > max_roi_pixels:
            raise ValueError("ROI exceeds configured diagnostic budget")
        selection = _roi_raster(roi, (x0, y0, x1, y1)) & valid[y0:y1, x0:x1]
        patch = {"patch_id": roi.patch_id, "channels": {}}
        for r in range(2):
            for c in range(2):
                phase = raw.domain.layout.pattern[(y0 + r) % 2][(x0 + c) % 2]
                mask = selection[r::2, c::2]
                before = raw.mosaic[y0 + r : y1 : 2, x0 + c : x1 : 2]
                final = after[y0 + r : y1 : 2, x0 + c : x1 : 2]
                count = int(mask.sum())
                entry: dict[str, Any] = {"count": count, "status": "insufficient_data"}
                patch["channels"][phase] = entry
                if count <= 3:
                    continue
                yy, xx = np.indices(mask.shape)
                design = np.column_stack((np.ones(count), xx[mask], yy[mask]))
                vb = np.asarray(before[mask], dtype=np.float64)
                va = np.asarray(final[mask], dtype=np.float64)
                fit_b, _, rank, _ = np.linalg.lstsq(design, vb, rcond=None)
                fit_a, _, rank_a, _ = np.linalg.lstsq(design, va, rcond=None)
                if rank != 3 or rank_a != 3 or count <= rank:
                    continue
                rb, ra = vb - design @ fit_b, va - design @ fit_a
                # Do not report machine-roundoff residuals as measurable noise.
                tolerance_b = np.finfo(float).eps * max(design.shape) * np.linalg.norm(vb)
                tolerance_a = np.finfo(float).eps * max(design.shape) * np.linalg.norm(va)
                v_b = (
                    0.0
                    if np.linalg.norm(rb) <= tolerance_b
                    else float(np.dot(rb, rb) / (count - rank))
                )
                v_a = (
                    0.0
                    if np.linalg.norm(ra) <= tolerance_a
                    else float(np.dot(ra, ra) / (count - rank))
                )
                mean_b, mean_a = float(np.mean(vb)), float(np.mean(va))
                if not all(math.isfinite(v) for v in (v_b, v_a, mean_b, mean_a)):
                    raise ValueError("non-finite diagnostic statistics")
                snr_b = mean_b / math.sqrt(v_b) if mean_b > 0 and v_b > 0 else None
                snr_a = mean_a / math.sqrt(v_a) if mean_a > 0 and v_a > 0 else None
                entry.update(
                    {
                        "status": "measured",
                        "mean_before": mean_b,
                        "mean_after": mean_a,
                        "mean_shift": mean_a - mean_b,
                        "variance_before": v_b,
                        "variance_after": v_a,
                        "variance_reduction": 1 - v_a / v_b if v_b > 0 else None,
                        "snr_db_before": 20 * math.log10(snr_b) if snr_b is not None else None,
                        "snr_db_after": 20 * math.log10(snr_a) if snr_a is not None else None,
                        "delta_snr_db": 20 * math.log10(snr_a / snr_b)
                        if snr_a is not None and snr_b is not None
                        else None,
                    }
                )
        patches.append(patch)
    return {
        "method": "same_roi_ols_detrended_ddof_rank",
        "capture_sha256": raw.capture_sha256,
        "warnings": ["SPATIAL_DISPERSION_NOT_TEMPORAL_NOISE", "NOT_AN_INDEPENDENT_REFERENCE"],
        "patches": patches,
    }
