"""Which noise sources can serve the loaded capture. Never opens a connection."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scientific_raw.calibration.manifest import load_manifest_json
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.noise import profile_catalog
from sensor_noise_core import validate_noise_block

_B_NOT_IDENTIFIED = "NOISE_B_NOT_IDENTIFIED:"


def cal_noise_block(path: Path | None) -> dict[str, Any] | None:
    """The noise block of a ``.cal`` or recipe on disk; ``None`` if it cannot be read or has none."""
    if path is None:
        return None
    try:
        manifest, _ = load_manifest_json(Path(path))
    except (ScientificRawError, OSError, ValueError):
        return None
    block = manifest.get("noise_statistics")
    return block if isinstance(block, dict) else None


def _cal_status(path: Path | None, report: Any) -> dict[str, Any]:
    def no(reason: str) -> dict[str, Any]:
        return {"available": False, "reason": reason, "b_not_identified": False}

    if path is None:
        return no("NO_CAL")
    block = cal_noise_block(path)
    if block is None:
        return no("NO_NOISE_BLOCK")
    try:
        validate_noise_block(block)
    except (ValueError, TypeError, OverflowError):
        return no("INVALID_NOISE_CONTRACT")
    model = block.get("model")
    if model is None or block.get("status") not in ("estimated", "spatial_usable"):
        return no("NO_NOISE_MODEL")
    # The full domain check needs the normalized mosaic and is made when the noise is resolved.
    if report is not None and model["measurement"]["source_capture_sha256"] != report.file_sha256:
        return no("CAPTURE_SHA256_MISMATCH")
    return {"available": True, "reason": None,
            "b_not_identified": any(str(w).startswith(_B_NOT_IDENTIFIED)
                                    for w in model["validation"]["warnings"])}


def _database_status(report: Any, snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if report is None or not report.camera_make or not report.camera_model:
        return {"available": False, "reason": "CAPTURE_IDENTITY_OR_LEVELS_UNKNOWN"}
    profile, status = profile_catalog.catalog_noise_profile(
        profile_catalog.frame_of_report(report), "downloaded", snapshot=snapshot)
    if status is None:
        return {"available": False, "reason": "CATALOG_NOT_DOWNLOADED"}
    return {"available": profile is not None, "reason": status.get("reason")}


def noise_source_status(manifest_path: Path | None, report: Any,
                        snapshot: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """``{source: {"available", "reason"}}`` for the values of ``denoise_source``."""
    return {
        "AUTO": {"available": True, "reason": None},
        "MANIFEST": _cal_status(manifest_path, report),
        "EXTERNAL": _database_status(report, snapshot),
        "MANUAL": {"available": True, "reason": None},
    }
