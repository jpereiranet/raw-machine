"""Compare reconstruction results over exactly the same selected CFA cells."""

from __future__ import annotations

import numpy as np

from scientific_raw.measurement.chart_geometry import PatchRegion
from scientific_raw.measurement.regions import Region
from scientific_raw.radiometry.normalization import compute_effective_denominators
from scientific_raw.reconstruction.demosaicing.algorithms.bilinear import demosaic_bilinear
from scientific_raw.reconstruction.demosaicing.algorithms.malvar2004 import demosaic_malvar2004
from scientific_raw.reconstruction.demosaicing.algorithms.menon2007 import demosaic_menon2007
from scientific_raw.reconstruction.demosaicing.algorithms.superpixel import demosaic_superpixel


def compare_patch_reconstructions(
    preview: np.ndarray,
    final: np.ndarray,
    patch: PatchRegion,
    *,
    invalid_raw: np.ndarray | None = None,
) -> dict:
    """Compare linear camera RGB, with strict all-four-CFA-cell validity.

    Caller must supply the actual full-frame final reconstruction and a
    superpixel in the same radiometric/color domain and processing state.
    This function does not infer a tolerance or declare scientific equivalence.
    """
    p = np.asarray(preview)
    f = np.asarray(final)
    if p.ndim != 3 or f.ndim != 3 or p.shape[2] != 3 or f.shape[2] != 3:
        raise ValueError("Both images must be RGB")
    if p.shape[:2] != (f.shape[0] // 2, f.shape[1] // 2):
        raise ValueError("Incompatible reconstruction geometry")
    patch.preview.check_shape(p.shape)
    patch.raw.check_shape(f.shape)
    if patch.raw != patch.preview.raw_support() or patch.raw_selection is None:
        raise ValueError("Invalid patch CFA support")
    r = patch.preview
    raw = patch.raw
    values = np.asarray(p[r.y0 : r.y1, r.x0 : r.x1], dtype=np.float64)
    h, w = values.shape[:2]
    selection = np.asarray(patch.raw_selection, dtype=bool)
    if selection.shape != (2 * h, 2 * w):
        raise ValueError("Incompatible patch mask")
    cells = selection.reshape(h, 2, w, 2)
    if np.any(cells.any(axis=(1, 3)) != cells.all(axis=(1, 3))):
        raise ValueError("The mask must select complete CFA cells")
    valid = cells.all(axis=(1, 3)) & np.isfinite(values).all(axis=2)
    final_cells = np.asarray(f[raw.y0 : raw.y1, raw.x0 : raw.x1], dtype=np.float64).reshape(
        h, 2, w, 2, 3
    )
    valid &= np.isfinite(final_cells).all(axis=(1, 3, 4))
    if invalid_raw is not None:
        mask = np.asarray(invalid_raw, dtype=bool)
        if mask.shape != f.shape[:2]:
            raise ValueError("Incompatible RAW mask")
        valid &= ~mask[raw.y0 : raw.y1, raw.x0 : raw.x1].reshape(h, 2, w, 2).any(axis=(1, 3))
    if not valid.any():
        raise ValueError("There are no valid cells to compare")
    superpixel_mean = values[valid].mean(axis=0)
    final_mean = final_cells.mean(axis=(1, 3))[valid].mean(axis=0)
    return {
        "patch_id": patch.patch_id,
        "count_cells": int(valid.sum()),
        "superpixel_rgb": superpixel_mean,
        "final_rgb": final_mean,
        "difference": final_mean - superpixel_mean,
        "status": "measured_not_validated",
    }


def compare_patch_from_cfa(
    cfa: np.ndarray,
    pattern: tuple,
    patch: PatchRegion,
    black: dict,
    white: dict,
    algorithm: str,
    *,
    already_linear: bool,
    invalid_raw: np.ndarray | None = None,
    refining: bool = True,
) -> dict:
    """Compare a CFA tile with context for bilinear, Malvar or Menon.

    The even tile origin preserves CFA phase. Physical image edges use the
    algorithm's own boundary handling. Any invalid CFA sample in the context
    rejects the comparison; support propagation is not guessed.
    """
    if already_linear is not True:
        raise ValueError("RAW linearization is not established")
    algorithms = {
        "superpixel": None,
        "bilinear": demosaic_bilinear,
        "malvar2004": demosaic_malvar2004,
        "menon2007": demosaic_menon2007,
    }
    name = algorithm.removeprefix("reconstruction.")
    if name not in algorithms:
        raise ValueError(
            "Localized comparison is available for superpixel, bilinear, Malvar and Menon"
        )
    data = np.asarray(cfa)
    if data.ndim != 2 or len(pattern) != 2 or any(len(row) != 2 for row in pattern):
        raise ValueError("Invalid CFA or pattern")
    patch.raw.check_shape(data.shape)
    den, _, _ = compute_effective_denominators(white, black)
    # Even origin preserves CFA phase; Menon needs the accumulated directional,
    # interpolation and refinement support, not merely its first filter radius.
    halo = 12 if name == "menon2007" else 2
    x0 = max(0, patch.raw.x0 - halo) // 2 * 2
    y0 = max(0, patch.raw.y0 - halo) // 2 * 2
    x1, y1 = min(data.shape[1], patch.raw.x1 + halo), min(data.shape[0], patch.raw.y1 + halo)
    if invalid_raw is not None:
        invalid = np.asarray(invalid_raw, dtype=bool)
        if invalid.shape != data.shape:
            raise ValueError("Incompatible RAW mask")
        if invalid[y0:y1, x0:x1].any():
            raise ValueError("Invalid or saturated pixels in the demosaicing context")
    tile = np.asarray(data[y0:y1, x0:x1], dtype=np.float64).copy()
    if not np.isfinite(tile).all():
        raise ValueError("The CFA contains non-finite data")
    for y in range(2):
        for x in range(2):
            channel = pattern[y][x]
            if channel not in den or not np.isfinite(black[channel]):
                raise ValueError("Invalid per-plane levels")
            if np.any(tile[y::2, x::2] >= white[channel]):
                raise ValueError("Saturation in the demosaicing context")
            tile[y::2, x::2] = (tile[y::2, x::2] - black[channel]) / den[channel]
    preview, _ = demosaic_superpixel(tile, pattern)
    if name == "superpixel":
        # Expand the final superpixel values to each cell solely for common-support aggregation.
        final = np.repeat(np.repeat(preview, 2, axis=0), 2, axis=1)
        tile_h, tile_w = tile.shape
        if final.shape[:2] != (tile_h, tile_w):
            final = np.pad(
                final, ((0, tile_h - final.shape[0]), (0, tile_w - final.shape[1]), (0, 0))
            )
    elif name == "menon2007":
        final = algorithms[name](tile, pattern, refining=refining)
    else:
        final = algorithms[name](tile, pattern)
    pr = patch.preview
    local = Region(pr.x0 - x0 // 2, pr.y0 - y0 // 2, pr.x1 - x0 // 2, pr.y1 - y0 // 2)
    local_patch = PatchRegion(
        patch.patch_id, local, local.raw_support(), raw_selection=patch.raw_selection
    )
    result = compare_patch_reconstructions(preview, final, local_patch)
    result.update(
        {
            "algorithm": name,
            "domain": "linear_camera_rgb_unbalanced",
            "linearization": "assumed",
            "refining": refining if name == "menon2007" else None,
        }
    )
    return result
