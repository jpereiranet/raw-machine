"""Read-only comparison of recipe calibration against session evidence."""

from __future__ import annotations

from typing import Any

from scientific_raw.calibration.capture_audit import audit_camera, audit_capture
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport

_FIELDS = (
    ("device.manufacturer", ("device", "manufacturer")),
    ("device.model", ("device", "model")),
    ("profile.unique_camera_model", ("profile", "unique_camera_model")),
    ("profile.calibration_illuminants", ("profile", "calibration_illuminants")),
    ("profile.matrices.color_matrix_1", ("profile", "matrices", "color_matrix_1")),
    ("profile.matrices.color_matrix_2", ("profile", "matrices", "color_matrix_2")),
    ("profile.matrices.forward_matrix_1", ("profile", "matrices", "forward_matrix_1")),
    ("profile.matrices.forward_matrix_2", ("profile", "matrices", "forward_matrix_2")),
    (
        "profile.evaluator_context.analog_balance",
        ("profile", "evaluator_context", "analog_balance"),
    ),
    (
        "profile.evaluator_context.camera_calibration",
        ("profile", "evaluator_context", "camera_calibration"),
    ),
)


def _at(document: dict[str, Any], path: tuple[str, ...]) -> Any:
    value: Any = document
    for key in path:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def compare_recipe_calibration(
    recipe_manifest: dict[str, Any], current_manifest: dict[str, Any] | None
) -> dict[str, Any]:
    """Compare explicit fields only; missing information is never a match."""
    if current_manifest is None:
        return {"status": "unverified", "reason": "no_current_manifest", "checks": []}
    checks = []
    for label, path in _FIELDS:
        recipe_value = _at(recipe_manifest, path)
        current_value = _at(current_manifest, path)
        status = (
            "unverified"
            if recipe_value is None or current_value is None
            else "match"
            if recipe_value == current_value
            else "mismatch"
        )
        checks.append(
            {"field": label, "recipe": recipe_value, "current": current_value, "status": status}
        )
    states = {check["status"] for check in checks}
    return {
        "status": "mismatch"
        if "mismatch" in states
        else "unverified"
        if "unverified" in states
        else "match",
        "checks": checks,
    }


def audit_recipe_without_cal(
    source_capture: dict[str, str], inspection: RawInspectionReport
) -> dict[str, Any]:
    """Evidence for a recipe made without CAL: the camera model, and nothing to compare colorimetry with."""
    return {
        "capture": audit_camera(source_capture, inspection),
        "calibration": {"status": "unverified", "reason": "recipe_without_cal", "checks": []},
        "authorizes_application": False,
    }


def audit_recipe(
    recipe_manifest: dict[str, Any],
    inspection: RawInspectionReport,
    current_manifest: dict[str, Any] | None,
) -> dict[str, Any]:
    """Return evidence, not permission to load or apply a recipe."""
    return {
        "capture": audit_capture(recipe_manifest, inspection),
        "calibration": compare_recipe_calibration(recipe_manifest, current_manifest),
        "authorizes_application": False,
    }
