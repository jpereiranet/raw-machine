"""Per-patch CFA normalization for an explicitly linear, scalar-black RAW."""

from __future__ import annotations

import numpy as np

from scientific_raw.measurement.regions import Region, measure_cfa
from scientific_raw.radiometry.normalization import compute_effective_denominators


def normalized_patch(
    cfa: np.ndarray,
    pattern: tuple,
    region: Region,
    selection_mask: np.ndarray,
    black: dict[str, float],
    white: dict[str, float],
    *,
    already_linear: bool,
    invalid_mask: np.ndarray | None = None,
) -> dict:
    """Normalize selected CFA samples; reject saturation instead of hiding it.

    Only scalar per-plane blacks without spatial deltas are supported. The
    caller must document the evidence or assumption that decoded data are linear
    and no LUT is pending. This helper cannot verify that assumption.
    """
    if already_linear is not True:
        raise ValueError("The RAW linearization state is not verified")
    data = np.asarray(cfa)
    if data.ndim != 2:
        raise ValueError("CFA must be two-dimensional")
    region.check_shape(data.shape)
    planes = ("R", "G1", "G2", "B")
    if any(p not in black or p not in white for p in planes):
        raise ValueError("The capture black or white levels are missing")
    if not all(np.isfinite(float(black[p])) and np.isfinite(float(white[p])) for p in planes):
        raise ValueError("Non-finite RAW levels")
    denominators, _, _ = compute_effective_denominators(white, black)
    stats = measure_cfa(data, pattern, region, invalid_mask, selection_mask)
    selection = np.asarray(selection_mask, dtype=bool)
    for r in range(2):
        for c in range(2):
            name = pattern[r][c]
            y = region.y0 + (r - region.y0) % 2
            x = region.x0 + (c - region.x0) % 2
            values = np.asarray(data[y : region.y1 : 2, x : region.x1 : 2], dtype=np.float64)
            chosen = selection[y - region.y0 :: 2, x - region.x0 :: 2]
            stats[name]["saturated"] = int(np.count_nonzero(chosen & (values >= white[name])))
            if stats[name]["mean"] is not None:
                stats[name]["normalized_mean"] = (stats[name]["mean"] - black[name]) / denominators[
                    name
                ]
            else:
                stats[name]["normalized_mean"] = None
    if any(stats[p]["saturated"] or stats[p]["count_valid"] == 0 for p in planes):
        raise ValueError("Patch saturated or without valid samples")
    rgb = np.array(
        [
            stats["R"]["normalized_mean"],
            (stats["G1"]["normalized_mean"] + stats["G2"]["normalized_mean"]) / 2,
            stats["B"]["normalized_mean"],
        ],
        dtype=np.float64,
    )
    return {"camera_rgb": rgb, "planes": stats, "domain": "linear_camera_rgb_unbalanced"}
