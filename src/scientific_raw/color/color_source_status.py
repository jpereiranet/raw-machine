"""Which color sources can serve the loaded capture, and why not. Never connects."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scientific_raw.catalog.snapshot import catalog_color_status
from scientific_raw.provenance.develop_recipe import has_cal


def color_source_status(
    manifest_path: Path | None, profile_path: Path | None, inspection: Any
) -> dict[str, dict[str, Any]]:
    """``{source: {"available", "reason"}}`` for the values of ``color_source``."""

    def entry(available: bool, reason: str) -> dict[str, Any]:
        return {"available": available, "reason": None if available else reason}

    catalog = {"available": False, "reason": "CATALOG_COLOR_CAMERA_UNKNOWN"}
    if inspection is not None:
        catalog = catalog_color_status(inspection.camera_make, inspection.camera_model)
    return {
        "auto": {"available": True, "reason": None},
        "cal": entry(has_cal(manifest_path), "NO_CAL"),
        "dcp": entry(profile_path is not None, "NO_DCP"),
        "catalog": {"available": catalog["available"], "reason": catalog.get("reason")},
    }
