"""Structured metadata, signal descriptors, and execution contexts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from scientific_raw.core.domains import (
    CoordinateSystem,
    Domain,
    Layout,
    WhiteBalanceState,
)


class StrictModel(BaseModel):
    """Base immutable Pydantic model rejecting unknown fields."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Geometry(StrictModel):
    """Explicit sensor/image geometry and CFA phase alignment."""

    visible_size: tuple[int, int]
    visible_origin: tuple[int, int] = (0, 0)
    full_size: tuple[int, int] | None = None
    orientation: int = 0  # LibRaw flip code; 0 is upright. See core.framing
    cfa_phase_offset_raw_full: tuple[int, int] | None = None


class SignalDescriptor(StrictModel):
    """Complete physical and mathematical description of an ImageBuffer."""

    domain: Domain
    layout: Layout
    channels: tuple[str, ...]
    unit: str
    encoding: str
    white_balance_state: WhiteBalanceState
    normalization_id: str | None = None
    coordinate_system: CoordinateSystem = CoordinateSystem.RAW_VISIBLE
    geometry: Geometry | None = None
    dtype: str


class SensorMetadata(StrictModel):
    """Sensor properties extracted from RAW/DNG without assuming defaults."""

    camera_make: str | None = None
    camera_model: str | None = None
    camera_model_exif: str | None = None  # as the camera wrote it; LibRaw may rename the model
    cfa_pattern: str | None = None
    cfa_planes: tuple[str, ...] | None = None
    black_level_per_plane: dict[str, float] | None = None
    white_level_per_plane: dict[str, float] | None = None
    bit_depth: int | None = None
    raw_compression: str | None = None
    sensor_readout_mode: str | None = None


class CaptureMetadata(StrictModel):
    """Acquisition metadata for a single frame."""

    iso: float | None = None
    exposure_time_s: float | None = None
    aperture_f_number: float | None = None
    focal_length_mm: float | None = None
    focal_length_35mm: float | None = None
    lens_model: str | None = None
    focus_distance_m: float | None = None
    # Camera wall clock without zone; the decimals are present only if the camera records them.
    timestamp_local: str | None = None
    utc_offset: str | None = None
    # Only set when the camera records its UTC offset.
    timestamp_utc: str | None = None
    session_id: str | None = None
    illuminant: str | None = None


ProfileSourceMode = Literal[
    "none",
    "manifest",
    "dcp_only",
    "manifest_verified_binary",
    "manifest_plus_binary",
    "catalog",
]


class CalibrationContext(StrictModel):
    """Calibration contract and authorization state for a processing run."""

    profile_source: ProfileSourceMode = "none"
    manifest_sha256: str | None = None
    profile_sha256: str | None = None
    raw_domain_id: str | None = None
    authorized_corrections: tuple[str, ...] = ()


class ProcessingContext(StrictModel):
    """Global execution context passed to operators."""

    mode: Literal["strict", "standard"] = "strict"
    reference_dtype: Literal["float64", "float32"] = "float64"
    calibration: CalibrationContext | None = None
    applied_corrections: tuple[str, ...] = ()
    metadata: dict[str, Any] = Field(default_factory=dict)
