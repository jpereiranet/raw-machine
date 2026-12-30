"""Explicit adapter between scientific image buffers and the CFA LCA engine.

This module does not insert the correction into the develop pipeline.
"""

from __future__ import annotations

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.backend import load_cupy
from scientific_raw.optics.lca_engine import Config, Frame, Profile, Result, process
from scientific_raw.reconstruction.demosaicing.patterns import resolve_bayer_pattern


def analyze_lca(
    buffer: ImageBuffer,
    visible_pattern: object,
    *,
    mode: str = "auto",
    roi: tuple[int, int, int, int] | None = None,
    config: Config | None = None,
    interpolation: str = "catmull_rom",
    profile: Profile | None = None,
    device: str = "cpu",
) -> tuple[ImageBuffer, Result]:
    """Analyze an explicitly prepared full-active-area CFA without clipping.

    The caller must ensure that the two green phases are radiometrically
    comparable and that the geometry has not been cropped or rotated.
    Invalid and saturated samples are excluded from interpolation and analysis.
    """
    if (
        buffer.descriptor.domain != Domain.NORMALIZED_LINEAR_CFA
        or buffer.descriptor.layout != Layout.BAYER
    ):
        raise ScientificRawError(ErrorCode.UNSUPPORTED_INPUT, "LCA requires normalized Bayer CFA")
    geometry = buffer.descriptor.geometry
    if (
        geometry is None
        or geometry.visible_size != (buffer.data.shape[1], buffer.data.shape[0])
        or buffer.descriptor.coordinate_system != CoordinateSystem.RAW_VISIBLE
    ):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            "LCA requires an unrotated full visible area with explicit geometry",
        )
    pattern = resolve_bayer_pattern(visible_pattern)
    cfa = "".join("G" if str(c).startswith("G") else str(c) for row in pattern for c in row)
    valid = np.isfinite(buffer.data)
    masks = buffer.masks
    if masks is not None:
        for mask in (masks.invalid, masks.saturated, masks.near_saturated):
            if mask is not None:
                valid &= ~mask
    frame = Frame(buffer.data, cfa, valid=valid)
    if device == "gpu":
        load_cupy()  # also prepares the CUDA runtime before the engine imports CuPy
    result = process(
        frame,
        mode=mode,
        roi=roi,
        config=config,
        interpolation=interpolation,
        profile=profile,
        backend="cuda" if device == "gpu" else "cpu",
    )
    output = result.correction.mosaic
    out_masks = MaskSet(
        invalid=~result.correction.valid,
        negative=output < 0,
        saturated=masks.saturated if masks else None,
        near_saturated=masks.near_saturated if masks else None,
    )
    return ImageBuffer(
        data=output,
        descriptor=buffer.descriptor,
        masks=out_masks,
        applied_operations=buffer.applied_operations,
        warnings=buffer.warnings,
    ), result
