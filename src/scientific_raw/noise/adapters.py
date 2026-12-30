"""Explicit adapters for normalized CFA and current-image chart regions."""

from __future__ import annotations

import numpy as np
from sensor_noise_core import AcquisitionMetadata, CfaLayout, PatchROI, RawDomain, RawNoiseInput

from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.measurement.chart_geometry import PatchRegion


def adapt_noise_input(
    buffer: ImageBuffer,
    frame: RawFrame,
    visible_pattern: tuple,
    *,
    denominators_dn: dict[str, float],
) -> RawNoiseInput:
    """Adapt a proven unbalanced, normalized native CFA with capture-local levels."""
    descriptor = buffer.descriptor
    if (
        descriptor.domain is not Domain.NORMALIZED_LINEAR_CFA
        or descriptor.layout is not Layout.BAYER
        or descriptor.coordinate_system is not CoordinateSystem.RAW_VISIBLE
        or descriptor.white_balance_state is not WhiteBalanceState.UNBALANCED
        or descriptor.encoding != "linear"
        or not descriptor.normalization_id
        or descriptor.geometry is None
    ):
        raise ValueError("unsupported or unverified noise signal domain")
    expected = ("raw.linearize_table", "raw.subtract_black", "raw.normalize_per_plane")
    operations = tuple(operation.split("@", 1)[0] for operation in buffer.applied_operations)
    if operations not in (expected, ("raw.decode", *expected)):
        raise ValueError(
            "noise analysis requires documented normalization prior to other corrections"
        )
    if buffer.masks is None or buffer.masks.saturated is None:
        raise ValueError("saturation mask is required")
    black = frame.sensor.black_level_per_plane
    white = frame.sensor.white_level_per_plane
    phases = ("R", "G1", "G2", "B")
    if (
        black is None
        or white is None
        or any(p not in black or p not in white or p not in denominators_dn for p in phases)
    ):
        raise ValueError("capture black/white levels and effective denominators are required")
    if any(float(denominators_dn[p]) != float(white[p]) - float(black[p]) for p in phases):
        raise ValueError("unsupported or inconsistent spatial black-level normalization")
    if frame.source_sha256 is None:
        raise ValueError("capture SHA-256 is required")
    geometry = descriptor.geometry
    if frame.buffer.descriptor.geometry != geometry:
        raise ValueError("noise input geometry does not match the capture")
    if tuple(geometry.visible_size) != (buffer.data.shape[1], buffer.data.shape[0]):
        raise ValueError("CFA buffer geometry does not match visible dimensions")
    domain = RawDomain(
        descriptor.normalization_id,
        CfaLayout(visible_pattern),
        tuple(denominators_dn[p] for p in phases),
        tuple(black[p] for p in phases),
        geometry.visible_origin,
    )
    acquisition = AcquisitionMetadata(
        camera_make=frame.sensor.camera_make,
        camera_model=frame.sensor.camera_model,
        iso=frame.capture.iso,
        readout_mode=frame.sensor.sensor_readout_mode,
        raw_bit_depth=frame.sensor.bit_depth,
        raw_compression=frame.sensor.raw_compression,
        exposure_time_s=frame.capture.exposure_time_s,
    )
    invalid = buffer.masks.invalid
    valid = np.ones(buffer.data.shape, dtype=bool) if invalid is None else ~invalid
    return RawNoiseInput(
        buffer.data,
        domain,
        acquisition,
        valid,
        buffer.masks.saturated,
        frame.source_sha256,
        near_saturation_mask=buffer.masks.near_saturated,
    )


def adapt_current_chart_regions(
    regions: tuple[PatchRegion, ...],
    raw: RawNoiseInput,
    *,
    detection_capture_sha256: str,
    max_region_pixels: int = 4_000_000,
) -> list[PatchROI]:
    """Reuse exact current-chart RAW masks; never consume geometry from a manifest."""
    if detection_capture_sha256 != raw.capture_sha256:
        raise ValueError("chart detection is not bound to the current capture")
    if type(max_region_pixels) is not int or max_region_pixels <= 0:
        raise ValueError("max_region_pixels must be a positive integer")
    result = []
    for patch in regions:
        region = patch.raw
        region.check_shape(raw.mosaic.shape)
        shape = (region.y1 - region.y0, region.x1 - region.x0)
        if shape[0] * shape[1] > max_region_pixels:
            raise ValueError("chart region exceeds configured pixel budget")
        mask = np.ones(shape, dtype=bool) if patch.raw_selection is None else patch.raw_selection
        if not isinstance(mask, np.ndarray) or mask.dtype != np.bool_ or mask.shape != shape:
            raise ValueError("chart selection mask does not match RAW region")
        polygon = np.asarray(
            [
                [region.x0, region.y0],
                [region.x1, region.y0],
                [region.x1, region.y1],
                [region.x0, region.y1],
            ],
            dtype=np.float64,
        )
        result.append(
            PatchROI(
                patch.patch_id,
                polygon,
                "current_detection",
                capture_sha256=raw.capture_sha256,
                raster_mask=mask,
                raster_origin=(region.x0, region.y0),
            )
        )
    return result
