"""Measurements for rectangular regions aligned to superpixel cells.

Coordinates are integer, half-open, and relative to RAW_VISIBLE. This module
does not decode, normalize, transform colour, or perform demosaicing.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class Region:
    x0: int
    y0: int
    x1: int
    y1: int

    def __post_init__(self) -> None:
        if any(
            isinstance(v, bool) or not isinstance(v, int)
            for v in (self.x0, self.y0, self.x1, self.y1)
        ):
            raise ValueError("Region coordinates must be integers")
        if self.x0 < 0 or self.y0 < 0 or self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("Region must be nonempty and nonnegative")

    def check_shape(self, shape: tuple[int, ...]) -> None:
        if len(shape) < 2 or self.y1 > shape[0] or self.x1 > shape[1]:
            raise ValueError("Region extends outside image")

    def raw_support(self) -> Region:
        """Map a superpixel region to its exact 2x2 CFA cell support."""
        return Region(2 * self.x0, 2 * self.y0, 2 * self.x1, 2 * self.y1)


def measure_cfa(
    cfa: NDArray,
    pattern: tuple[tuple[str, str], tuple[str, str]],
    region: Region,
    invalid_mask: NDArray | None = None,
    selection_mask: NDArray | None = None,
) -> dict:
    """Measure each Bayer plane independently; invalid samples are excluded."""
    data = np.asarray(cfa)
    if len(pattern) != 2 or any(len(row) != 2 for row in pattern):
        raise ValueError("Expected a 2x2 Bayer pattern")
    if data.ndim != 2 or sorted(sum((list(row) for row in pattern), [])) != ["B", "G1", "G2", "R"]:
        raise ValueError("Expected a 2D CFA and a complete Bayer pattern")
    region.check_shape(data.shape)
    mask = None if invalid_mask is None else np.asarray(invalid_mask, dtype=bool)
    if mask is not None and mask.shape != data.shape:
        raise ValueError("Mask shape must match CFA")
    selection = None if selection_mask is None else np.asarray(selection_mask, dtype=bool)
    if selection is not None and selection.shape != (region.y1 - region.y0, region.x1 - region.x0):
        raise ValueError("Selection mask shape must match region")
    result = {}
    for row in range(2):
        for col in range(2):
            y = region.y0 + (row - region.y0) % 2
            x = region.x0 + (col - region.x0) % 2
            values = np.asarray(data[y : region.y1 : 2, x : region.x1 : 2], dtype=np.float64)
            invalid = ~np.isfinite(values)
            if mask is not None:
                invalid |= mask[y : region.y1 : 2, x : region.x1 : 2]
            selected = (
                np.ones(values.shape, dtype=bool)
                if selection is None
                else selection[y - region.y0 :: 2, x - region.x0 :: 2]
            )
            invalid |= ~selected
            valid = values[~invalid]
            result[pattern[row][col]] = {
                "count_total": int(selected.sum()),
                "count_valid": int(valid.size),
                "mean": float(valid.mean()) if valid.size else None,
                "std": float(valid.std()) if valid.size else None,
            }
    return result


def compare_superpixel_to_full(
    preview_rgb: NDArray,
    final_rgb: NDArray,
    region: Region,
    preview_invalid: NDArray | None = None,
    final_invalid: NDArray | None = None,
) -> dict:
    """Compare aligned RGB means in a caller-declared common linear domain.

    A cell contributes only when its preview and all four final pixels are valid.
    The caller must establish equal colour domain and processing state.
    """
    preview = np.asarray(preview_rgb, dtype=np.float64)
    final = np.asarray(final_rgb, dtype=np.float64)
    if preview.ndim != 3 or final.ndim != 3 or preview.shape[2] != 3 or final.shape[2] != 3:
        raise ValueError("Expected RGB arrays")
    if preview.shape[:2] != (final.shape[0] // 2, final.shape[1] // 2):
        raise ValueError("Images do not have superpixel/full geometry")
    region.check_shape(preview.shape)
    pm = (
        np.zeros(preview.shape[:2], dtype=bool)
        if preview_invalid is None
        else np.asarray(preview_invalid, dtype=bool)
    )
    fm = (
        np.zeros(final.shape[:2], dtype=bool)
        if final_invalid is None
        else np.asarray(final_invalid, dtype=bool)
    )
    if pm.shape != preview.shape[:2] or fm.shape != final.shape[:2]:
        raise ValueError("Mask shape mismatch")
    support = region.raw_support()
    p = preview[region.y0 : region.y1, region.x0 : region.x1]
    f = final[support.y0 : support.y1, support.x0 : support.x1]
    h, w = p.shape[:2]
    cells = f.reshape(h, 2, w, 2, 3)
    bad = fm[support.y0 : support.y1, support.x0 : support.x1].reshape(h, 2, w, 2).any(axis=(1, 3))
    bad |= pm[region.y0 : region.y1, region.x0 : region.x1] | ~np.isfinite(p).all(axis=2)
    bad |= ~np.isfinite(cells).all(axis=(1, 3, 4))
    valid = ~bad
    if not valid.any():
        return {"status": "no_valid_samples", "count_cells": 0, "raw_region": support}
    pmean = p[valid].mean(axis=0)
    fmean = cells.mean(axis=(1, 3))[valid].mean(axis=0)
    return {
        "status": "measured",
        "count_cells": int(valid.sum()),
        "raw_region": support,
        "preview_mean": pmean,
        "final_mean": fmean,
        "difference": fmean - pmean,
    }
