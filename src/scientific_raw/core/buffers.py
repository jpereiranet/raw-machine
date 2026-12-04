"""ImageBuffer, MaskSet, RawFrame, and RawSequence containers."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import (
    CaptureMetadata,
    SensorMetadata,
    SignalDescriptor,
)


@dataclass(frozen=True)
class MaskSet:
    """Explicit boolean masks associated with an ImageBuffer (never silent clipping)."""

    saturated: np.ndarray | None = None
    negative: np.ndarray | None = None
    invalid: np.ndarray | None = None
    near_saturated: np.ndarray | None = None

    def validate_shape(self, expected_spatial_shape: tuple[int, ...]) -> None:
        """Verify that every present mask is boolean and matches the spatial shape."""
        for name in ("saturated", "negative", "invalid", "near_saturated"):
            mask = getattr(self, name)
            if mask is None:
                continue
            if mask.dtype != np.bool_:
                raise ScientificRawError(
                    ErrorCode.INVALID_NUMERICAL_DOMAIN,
                    f"Mask {name!r} must have bool dtype, got {mask.dtype}",
                )
            if mask.shape[:2] != expected_spatial_shape[:2]:
                raise ScientificRawError(
                    ErrorCode.INVALID_NUMERICAL_DOMAIN,
                    f"Mask {name!r} shape {mask.shape} does not match {expected_spatial_shape}",
                )

    def invalid_fraction(self) -> float:
        """Return fraction of pixels marked invalid, or 0.0 if no invalid mask exists."""
        if self.invalid is None or self.invalid.size == 0:
            return 0.0
        return float(np.count_nonzero(self.invalid) / self.invalid.size)


@dataclass(frozen=True)
class ImageBuffer:
    """Typed image array with explicit physical/mathematical descriptor and masks."""

    data: np.ndarray
    descriptor: SignalDescriptor
    masks: MaskSet | None = None
    applied_operations: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.data, np.ndarray):
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                "ImageBuffer.data must be a numpy.ndarray",
            )
        if self.data.dtype.name != self.descriptor.dtype:
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                (
                    f"Array dtype {self.data.dtype.name!r} != "
                    f"descriptor dtype {self.descriptor.dtype!r}"
                ),
            )
        if np.issubdtype(self.data.dtype, np.floating) and np.isnan(self.data).any():
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                "ImageBuffer.data contains NaN values, which cannot be silently accepted",
            )
        if self.masks is not None:
            self.masks.validate_shape(self.data.shape)


@dataclass(frozen=True)
class RawFrame:
    """Single decoded RAW frame with sensor and capture metadata."""

    buffer: ImageBuffer
    sensor: SensorMetadata
    capture: CaptureMetadata = field(default_factory=CaptureMetadata)
    source_sha256: str | None = None


@dataclass(frozen=True)
class RawSequence:
    """Ordered sequence of related RawFrames (e.g. pixel-shift or burst)."""

    frames: tuple[RawFrame, ...]
    sequence_type: str
    protocol_id: str | None = None

    def __post_init__(self) -> None:
        if not self.frames:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                "RawSequence must contain at least one RawFrame",
            )
