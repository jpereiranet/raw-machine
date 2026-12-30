"""Typed boundaries for native CFA data; arrays remain owned by the caller."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from sensor_noise_core.domain import RawDomain


class NoiseStatus(StrEnum):
    UNAVAILABLE = "unavailable"
    INVALID = "invalid"
    INSUFFICIENT_DATA = "insufficient_data"
    ESTIMATED = "estimated"
    SPATIAL_USABLE = "spatial_usable"


@dataclass(frozen=True)
class AcquisitionMetadata:
    """Unknown acquisition information remains None, never a match by default."""

    camera_make: str | None = None
    camera_model: str | None = None
    unit_id: str | None = None
    iso: float | None = None
    readout_mode: str | None = None
    raw_bit_depth: int | None = None
    raw_compression: str | None = None
    exposure_time_s: float | None = None

    def __post_init__(self) -> None:
        for value in (
            self.camera_make,
            self.camera_model,
            self.unit_id,
            self.readout_mode,
            self.raw_compression,
        ):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError("acquisition text must be non-empty or None")
        for value in (self.iso, self.exposure_time_s):
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not np.isfinite(value)
                or value <= 0
            ):
                raise ValueError("acquisition numeric values must be finite and positive or None")
        if self.raw_bit_depth is not None and (
            type(self.raw_bit_depth) is not int or self.raw_bit_depth <= 0
        ):
            raise ValueError("raw_bit_depth must be a positive integer or None")


@dataclass(frozen=True)
class RawNoiseInput:
    """Read-only views into caller-owned normalized CFA and explicit masks.

    The caller must not mutate underlying arrays while this object is in use.
    No clipping, normalization, or copy of pixel data is performed.
    """

    mosaic: np.ndarray
    domain: RawDomain
    acquisition: AcquisitionMetadata
    valid_mask: np.ndarray
    saturation_mask: np.ndarray
    capture_sha256: str
    defect_mask: np.ndarray | None = None
    near_saturation_mask: np.ndarray | None = None
    black_clipped_mask: np.ndarray | None = None

    def __post_init__(self) -> None:
        import re

        if not isinstance(self.domain, RawDomain) or not isinstance(
            self.acquisition, AcquisitionMetadata
        ):
            raise ValueError("explicit RawDomain and AcquisitionMetadata are required")
        if (
            not isinstance(self.mosaic, np.ndarray)
            or self.mosaic.ndim != 2
            or not np.issubdtype(self.mosaic.dtype, np.floating)
            or not self.mosaic.size
            or not np.isfinite(self.mosaic).all()
        ):
            raise ValueError("mosaic must be nonempty finite 2D floating CFA")
        if (
            not isinstance(self.capture_sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", self.capture_sha256) is None
        ):
            raise ValueError("capture_sha256 must be a lowercase SHA-256")
        for name in (
            "valid_mask",
            "saturation_mask",
            "defect_mask",
            "near_saturation_mask",
            "black_clipped_mask",
        ):
            mask = getattr(self, name)
            if mask is None and name in (
                "defect_mask",
                "near_saturation_mask",
                "black_clipped_mask",
            ):
                continue
            if (
                not isinstance(mask, np.ndarray)
                or mask.dtype != np.bool_
                or mask.shape != self.mosaic.shape
            ):
                raise ValueError(f"{name} must be a boolean array with CFA shape")
        for name in (
            "mosaic",
            "valid_mask",
            "saturation_mask",
            "defect_mask",
            "near_saturation_mask",
            "black_clipped_mask",
        ):
            value = getattr(self, name)
            if value is not None:
                view = value.view()
                view.flags.writeable = False
                object.__setattr__(self, name, view)


@dataclass(frozen=True)
class PatchROI:
    """Polygon in RAW_VISIBLE coordinates; its rasterization belongs to adapters."""

    patch_id: str
    sampling_polygon: np.ndarray
    quality_status: str
    reference_id: str | None = None
    is_neutral: bool | None = None
    capture_sha256: str | None = None
    raster_mask: np.ndarray | None = None
    raster_origin: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        for name in ("patch_id", "quality_status"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise ValueError(f"{name} is required")
        if self.reference_id is not None and (
            not isinstance(self.reference_id, str) or not self.reference_id.strip()
        ):
            raise ValueError("reference_id must be non-empty or None")
        if self.is_neutral is not None and type(self.is_neutral) is not bool:
            raise ValueError("is_neutral must be boolean or None")
        if self.capture_sha256 is not None:
            import re

            if (
                not isinstance(self.capture_sha256, str)
                or re.fullmatch(r"[0-9a-f]{64}", self.capture_sha256) is None
            ):
                raise ValueError("capture_sha256 must be a lowercase SHA-256 or None")
        if (self.raster_mask is None) != (self.raster_origin is None):
            raise ValueError("raster mask and origin must be supplied together")
        if self.raster_mask is not None:
            mask = self.raster_mask
            origin = self.raster_origin
            if (
                not isinstance(mask, np.ndarray)
                or mask.ndim != 2
                or not mask.size
                or mask.dtype != np.bool_
                or not isinstance(origin, tuple)
                or len(origin) != 2
                or any(type(v) is not int or v < 0 for v in origin)
            ):
                raise ValueError("invalid ROI raster mask or RAW_VISIBLE origin")
            view = mask.view()
            view.flags.writeable = False
            object.__setattr__(self, "raster_mask", view)
        p = self.sampling_polygon
        if (
            not isinstance(p, np.ndarray)
            or p.ndim != 2
            or p.shape[1] != 2
            or p.shape[0] < 3
            or not np.issubdtype(p.dtype, np.number)
            or np.iscomplexobj(p)
            or not np.isfinite(p).all()
        ):
            raise ValueError("sampling_polygon must be finite Nx2 coordinates, N >= 3")
        view = p.view()
        view.flags.writeable = False
        object.__setattr__(self, "sampling_polygon", view)
