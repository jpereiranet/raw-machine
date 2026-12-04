"""Core data models, domains, errors, and buffers for Scientific RAW."""

from scientific_raw.core.buffers import ImageBuffer, MaskSet, RawFrame, RawSequence
from scientific_raw.core.domains import (
    DOMAIN_ALIASES_V1,
    CoordinateSystem,
    Domain,
    Layout,
    WhiteBalanceState,
    resolve_domain,
)
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import (
    CalibrationContext,
    CaptureMetadata,
    Geometry,
    ProcessingContext,
    SensorMetadata,
    SignalDescriptor,
)

__all__ = [
    "CalibrationContext",
    "CaptureMetadata",
    "CoordinateSystem",
    "DOMAIN_ALIASES_V1",
    "Domain",
    "ErrorCode",
    "Geometry",
    "ImageBuffer",
    "Layout",
    "MaskSet",
    "ProcessingContext",
    "RawFrame",
    "RawSequence",
    "ScientificRawError",
    "SensorMetadata",
    "SignalDescriptor",
    "WhiteBalanceState",
    "resolve_domain",
]
