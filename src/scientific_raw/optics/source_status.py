"""Which lens sources can serve the loaded capture, and what each corrects. Never connects."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scientific_raw.catalog import client
from scientific_raw.catalog.snapshot import lens_section
from scientific_raw.noise.profile_catalog import frame_of_report
from scientific_raw.optics import cal_lens, lens_catalog


def _status(reason: str | None, components: list[str] | None) -> dict[str, Any]:
    return {
        "available": reason is None,
        "reason": reason,
        "components": components if reason is None else [],
    }


def _cal_status(path: Path | None, report: Any) -> dict[str, Any]:
    if path is None:
        return _status("NO_CAL", [])
    block = cal_lens.lens_block_of_file(path)
    if block is None:
        return _status("CAL_HAS_NO_LENS", [])
    if report is None:
        return _status("NO_RAW", [])
    reason = cal_lens.rejection(block, frame_of_report(report))
    if reason:
        return _status(reason, [])
    found = [
        name
        for name in lens_catalog.COMPONENTS
        if any(profile.get(name) for profile in block["optical_profiles"])
    ]
    return {**_status(None, found), "lens": cal_lens.lens_name(block)}


def _database_status(
    report: Any, lens_id: str, snapshot: dict[str, Any] | None, lenses: list | None
) -> dict[str, Any]:
    if report is None or not report.camera_make or not report.camera_model:
        return _status("NO_RAW", [])
    make, model = report.camera_make, report.camera_model
    kept = lens_section(snapshot, make, model, lens_id)
    cached = client.camera_status(make, model)["cached"]
    if kept is None and not cached:
        return _status("CATALOG_NOT_DOWNLOADED", [])
    if lens_id in ("", cal_lens.CAL_LENS_ID):
        return _status(None, [])
    if kept is not None:
        return _status(
            None,
            [
                name
                for name in lens_catalog.COMPONENTS
                if any(profile.get(name) for profile in kept["optical_profiles"])
            ],
        )
    if lenses is None:
        try:
            lenses = lens_catalog.list_lenses(make, model)  # downloaded: no connection
        except (lens_catalog.LensCatalogUnavailable, KeyError, TypeError, ValueError):
            lenses = []
    # ``None``: what this lens corrects is not known.
    return _status(
        None, next((item.get("components") for item in lenses if item["id"] == lens_id), None)
    )


def lens_source_status(
    manifest_path: Path | None,
    report: Any,
    lens_id: str = "",
    snapshot: dict[str, Any] | None = None,
    lenses: list | None = None,
) -> dict[str, dict[str, Any]]:
    """``{source: {"available", "reason", "components"}}`` for the values of ``lens_source``."""
    cal = _cal_status(manifest_path, report)
    database = _database_status(report, lens_id, snapshot, lenses)
    if database["components"] is None:
        both = None
    else:
        both = [
            name
            for name in lens_catalog.COMPONENTS
            if name in cal["components"] or name in database["components"]
        ]
    return {
        "auto": _status(None, both),
        "cal": cal,
        "catalog": database,
        "manual": _status(None, ["distortion", "vignetting"]),
    }
