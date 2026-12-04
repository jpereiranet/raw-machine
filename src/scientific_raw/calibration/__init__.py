"""Calibration manifest integration and compatibility validator (H06)."""

from scientific_raw.calibration.compatibility import (
    CalibrationResolution,
    CheckStatus,
    CompatibilityCheck,
    CorrectionDecision,
    CorrectionPolicyState,
    resolve_calibration,
)
from scientific_raw.calibration.manifest import (
    ManifestProfileAdapter,
    decode_embedded_dcp_bytes,
    load_manifest_json,
)

__all__ = [
    "CalibrationResolution",
    "CheckStatus",
    "CompatibilityCheck",
    "CorrectionDecision",
    "CorrectionPolicyState",
    "ManifestProfileAdapter",
    "decode_embedded_dcp_bytes",
    "load_manifest_json",
    "resolve_calibration",
]
