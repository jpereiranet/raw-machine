"""ImageBuffer, MaskSet, RawFrame, and RawSequence containers."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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
        if np.issubdtype(self.data.dtype, np.floating) and not np.isfinite(self.data).all():
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                "ImageBuffer.data contains non-finite (NaN/Inf) values",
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


def find_memmap_root(arr: np.ndarray) -> np.memmap[Any, Any] | None:
    """Return the underlying np.memmap if ``arr`` (or any view base) is memory-mapped."""
    seen: set[int] = set()
    cur: Any = arr
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, np.memmap):
            return cur
        cur = getattr(cur, "base", None)
    return None


def close_array_memmap(arr: np.ndarray, *, target_path: Path | None = None) -> bool:
    """Explicitly close the OS mmap handle backing ``arr`` when present."""
    mm = find_memmap_root(arr)
    if mm is None:
        return False
    if target_path is not None and mm.filename is not None:
        try:
            if Path(mm.filename).resolve() != target_path.resolve():
                return False
        except OSError:
            if str(mm.filename) != str(target_path):
                return False
    mmap_obj = getattr(mm, "_mmap", None)
    if mmap_obj is not None:
        try:
            mmap_obj.close()
            return True
        except Exception:
            return False
    return False
