"""Provisional per-patch color statistics from the linear superpixel preview."""

from __future__ import annotations

import numpy as np

from scientific_raw.color import D50_WHITE_XYZ, xyz_d50_to_working_rgb
from scientific_raw.measurement.chart_geometry import PatchRegion


def preview_patch_color(
    linear_rgb: np.ndarray,
    patch: PatchRegion,
    *,
    calibrated_rgb: bool,
    color_space: str,
    invalid_mask: np.ndarray | None = None,
) -> dict:
    """Mean linear RGB and Lab of mean XYZ, preserving the selected CFA cells.

    If calibrated, input is preview linear sRGB and Lab is D50. If not, input
    is preview camera RGB and no XYZ or Lab is claimed. No values are clipped.
    """
    rgb = np.asarray(linear_rgb)
    if rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError("The preview must contain RGB")
    if color_space not in {"srgb", "adobe_rgb", "prophoto"}:
        raise ValueError("Unsupported RGB space")
    patch.preview.check_shape(rgb.shape)
    region = patch.preview
    values = np.asarray(rgb[region.y0 : region.y1, region.x0 : region.x1], dtype=np.float64)
    h, w = values.shape[:2]
    if patch.raw_selection is None or patch.raw_selection.shape != (h * 2, w * 2):
        raise ValueError("CFA reading mask missing or incompatible")
    cells = patch.raw_selection.reshape(h, 2, w, 2)
    if np.any(cells.any(axis=(1, 3)) != cells.all(axis=(1, 3))):
        raise ValueError("The selection contains no complete CFA cells")
    selected = cells.all(axis=(1, 3)) & np.isfinite(values).all(axis=2)
    if invalid_mask is not None:
        mask = np.asarray(invalid_mask, dtype=bool)
        patch.raw.check_shape(mask.shape)
        raw_mask = mask[patch.raw.y0 : patch.raw.y1, patch.raw.x0 : patch.raw.x1]
        selected &= ~raw_mask.reshape(h, 2, w, 2).any(axis=(1, 3))
    if not selected.any():
        return {"count": 0, "rgb": None, "lab": None, "domain": "no_valid_samples"}
    mean_rgb = values[selected].mean(axis=0)
    if not calibrated_rgb:
        return {
            "count": int(selected.sum()),
            "rgb": mean_rgb,
            "lab": None,
            "domain": "camera_rgb_preview",
        }
    # Evaluate the exact linear transform used by the preview, then invert it.
    matrix = xyz_d50_to_working_rgb(np.eye(3), color_space="srgb", dtype="float64")
    xyz = np.linalg.solve(matrix.T, mean_rgb)
    working = xyz_d50_to_working_rgb(xyz, color_space=color_space, dtype="float64")
    t = xyz / D50_WHITE_XYZ
    delta = 6 / 29
    f = np.where(t > delta**3, np.cbrt(t), t / (3 * delta**2) + 4 / 29)
    lab = np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])
    return {
        "count": int(selected.sum()),
        "rgb": working,
        "lab": lab,
        "xyz_d50": xyz,
        "domain": "xyz_d50_preview",
    }
