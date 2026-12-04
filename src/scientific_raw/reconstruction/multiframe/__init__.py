"""Multiframe sequence validation, photometric stability, registration, and motion detection."""

from scientific_raw.reconstruction.multiframe.motion_detection import (
    detect_motion_from_accumulators,
)
from scientific_raw.reconstruction.multiframe.photometric_alignment import (
    PhotometricStabilityReport,
    check_photometric_stability,
)
from scientific_raw.reconstruction.multiframe.registration import (
    RegistrationEstimate,
    estimate_subpixel_shift,
)
from scientific_raw.reconstruction.multiframe.sequence_validator import (
    validate_pixel_shift_sequence,
)

__all__ = [
    "PhotometricStabilityReport",
    "RegistrationEstimate",
    "check_photometric_stability",
    "detect_motion_from_accumulators",
    "estimate_subpixel_shift",
    "validate_pixel_shift_sequence",
]
