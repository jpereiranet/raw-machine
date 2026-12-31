"""Compare acquisition evidence without granting processing authorization."""

from __future__ import annotations

import math
from typing import Any

from scientific_raw.calibration.compatibility import match_camera_model
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport


def audit_camera(source_capture: dict[str, str], inspection: RawInspectionReport) -> dict[str, Any]:
    """Comparison for a recipe without CAL: only the camera model can be checked."""
    checks = []
    for name, reference, actual in (
        ("camera_make", source_capture["manufacturer"], inspection.camera_make),
        ("camera_model", source_capture["model"], inspection.camera_model),
    ):
        equal = bool(actual) and reference.strip().casefold() == actual.strip().casefold()
        checks.append(
            {
                "field": name,
                "reference": reference,
                "actual": actual,
                "actual_source": inspection.capture_metadata_sources.get(name, "unknown"),
                "status": "match" if equal else "mismatch" if actual else "unverified",
            }
        )
    statuses = {check["status"] for check in checks}
    return {
        "status": "mismatch"
        if "mismatch" in statuses
        else "unverified"
        if "unverified" in statuses
        else "match",
        "checks": checks,
        "capture_sha256": inspection.file_sha256,
        "requires_confirmation": True,
        "confirmation_reason": "Without a CAL, the shooting conditions and the unit are not compared",
        "illumination_verified": False,
        "unit_identity_verified": False,
    }


def audit_capture(manifest: dict[str, Any], inspection: RawInspectionReport) -> dict[str, Any]:
    acquisition = manifest.get("acquisition")
    device = manifest.get("device")
    if not isinstance(acquisition, dict) or not isinstance(device, dict):
        raise ValueError("The manifest must contain device and acquisition")
    checks = []
    comparisons = [
        ("camera_make", device.get("manufacturer"), inspection.camera_make),
        ("camera_model", device.get("model"), inspection.camera_model),
        *[
            (name, acquisition.get(name), getattr(inspection.capture, name))
            for name in ("iso", "exposure_time_s", "aperture_f_number")
        ],
    ]
    for name, reference, actual in comparisons:
        source_key = name
        if name.startswith("camera_"):
            valid = isinstance(reference, str) and bool(reference.strip()) and bool(actual)
            equal = valid and reference.strip().casefold() == actual.strip().casefold()
            if name == "camera_model" and valid and not equal:
                exif = inspection.camera_model_exif
                if exif and reference.strip().casefold() == exif.strip().casefold():
                    equal, actual, source_key = True, exif, "camera_model_exif"
                else:
                    equal = (
                        match_camera_model(inspection.camera_make, actual, reference, exif)
                        is not None
                    )
        else:
            valid = (
                isinstance(reference, (int, float))
                and not isinstance(reference, bool)
                and math.isfinite(reference)
                and reference > 0
                and actual is not None
            )
            equal = valid and math.isclose(reference, actual, rel_tol=1e-6, abs_tol=0.0)
        checks.append(
            {
                "field": name,
                "reference": reference,
                "actual": actual,
                "actual_source": inspection.capture_metadata_sources.get(source_key, "unknown"),
                "status": "match" if equal else "mismatch" if valid else "unverified",
            }
        )
    statuses = {check["status"] for check in checks}
    return {
        "status": "mismatch"
        if "mismatch" in statuses
        else "unverified"
        if "unverified" in statuses
        else "match",
        "checks": checks,
        "capture_sha256": inspection.file_sha256,
        "requires_confirmation": True,
        "confirmation_reason": "The identity of the unit and the illumination are not verified",
        "illumination_verified": False,
        "unit_identity_verified": False,
    }
