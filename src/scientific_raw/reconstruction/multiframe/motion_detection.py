"""Motion / inconsistency detection across overlapping multiframe samples (H10.2, PS-007)."""

from __future__ import annotations

import numpy as np


def detect_motion_from_accumulators(
    sum_sq: np.ndarray,
    sum_val: np.ndarray,
    counts: np.ndarray,
    *,
    std_threshold: float = 0.02,
) -> np.ndarray:
    """Detect pixels where repeated observations of the same phase diverge beyond threshold."""
    motion = np.zeros(counts.shape, dtype=np.bool_)
    multi = counts >= 2
    if not np.any(multi):
        return motion

    mean = np.zeros_like(sum_val, dtype=np.float64)
    mean[multi] = sum_val[multi] / counts[multi]
    var = np.zeros_like(sum_val, dtype=np.float64)
    var[multi] = np.maximum(sum_sq[multi] / counts[multi] - mean[multi] * mean[multi], 0.0)
    motion[multi] = np.sqrt(var[multi]) > float(std_threshold)
    return motion
