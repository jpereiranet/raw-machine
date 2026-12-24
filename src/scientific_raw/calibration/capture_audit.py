"""Compare acquisition evidence without granting processing authorization."""

from __future__ import annotations

import math
from typing import Any

from scientific_raw.decoders.rawpy_adapter import RawInspectionReport


def audit_camera(source_capture: dict[str, str], inspection: RawInspectionReport) -> dict[str, Any]:
    """Comparison for a recipe without CAL: only the camera model can be checked."""
    checks = []
    for name, reference, actual in (
            ("camera_make", source_capture["manufacturer"], inspection.camera_make),
            ("camera_model", source_capture["model"], inspection.camera_model)):
        equal = bool(actual) and reference.strip().casefold() == actual.strip().casefold()
        checks.append({"field": name, "reference": reference, "actual": actual,
                       "actual_source": inspection.capture_metadata_sources.get(name, "unknown"),
                       "status": "match" if equal else "mismatch" if actual else "unverified"})
    statuses = {check["status"] for check in checks}
    return {"status": "mismatch" if "mismatch" in statuses else
            "unverified" if "unverified" in statuses else "match",
            "checks": checks, "capture_sha256": inspection.file_sha256,
            "requires_confirmation": True,
            "confirmation_reason": "Sin CAL no se comparan las condiciones de toma ni la unidad",
            "illumination_verified": False,
            "unit_identity_verified": False}


def audit_capture(manifest: dict[str, Any], inspection: RawInspectionReport) -> dict[str, Any]:
    acquisition = manifest.get("acquisition")
    device = manifest.get("device")
    if not isinstance(acquisition, dict) or not isinstance(device, dict):
        raise ValueError("El manifiesto debe contener device y acquisition")
    checks = []
    comparisons = [
        ("camera_make", device.get("manufacturer"), inspection.camera_make),
        ("camera_model", device.get("model"), inspection.camera_model),
        *[(name, acquisition.get(name), getattr(inspection.capture, name))
          for name in ("iso", "exposure_time_s", "aperture_f_number")],
    ]
    for name, reference, actual in comparisons:
        if name.startswith("camera_"):
            valid = isinstance(reference, str) and bool(reference.strip()) and bool(actual)
            equal = valid and reference.strip().casefold() == actual.strip().casefold()
        else:
            valid = (isinstance(reference, (int, float)) and not isinstance(reference, bool)
                     and math.isfinite(reference) and reference > 0 and actual is not None)
            equal = valid and math.isclose(reference, actual, rel_tol=1e-6, abs_tol=0.0)
        checks.append({"field": name, "reference": reference, "actual": actual,
                       "actual_source": inspection.capture_metadata_sources.get(name, "unknown"),
                       "status": "match" if equal else "mismatch" if valid else "unverified"})
    statuses = {check["status"] for check in checks}
    return {"status": "mismatch" if "mismatch" in statuses else
            "unverified" if "unverified" in statuses else "match",
            "checks": checks, "capture_sha256": inspection.file_sha256,
            "requires_confirmation": True,
            "confirmation_reason": "La identidad de la unidad y la iluminación no están verificadas",
            "illumination_verified": False,
            "unit_identity_verified": False}
