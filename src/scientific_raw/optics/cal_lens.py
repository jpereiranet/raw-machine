"""The lens a ``.cal`` carries (block ``lens_calibration``, written by camera-calibrations).

It was measured on that very camera and lens, so where it applies it wins over the catalogue.
It is used only when camera, image size and focal length agree with the capture; otherwise the
reason is reported. Nothing is read from the network here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scientific_raw.calibration.compatibility import match_camera_model
from scientific_raw.core.buffers import RawFrame
from scientific_raw.core.errors import ScientificRawError

#: Value of ``lens_id`` that asks for the lens of the loaded ``.cal`` and no catalogue lens.
CAL_LENS_ID = "cal"
_FOCAL_TOLERANCE = 0.02

LENS_NAME_DIFFERS = "LENS_NAME_DIFFERS_FROM_EXIF"


def lens_block(manifest: dict[str, Any] | None) -> dict[str, Any] | None:
    block = (manifest or {}).get("lens_calibration")
    return block if isinstance(block, dict) else None


def lens_block_of_file(path: Path | None) -> dict[str, Any] | None:
    """The lens of a ``.cal`` or recipe on disk; ``None`` if it cannot be read or has none."""
    from scientific_raw.calibration.manifest import load_manifest_json

    if path is None:
        return None
    try:
        manifest, _ = load_manifest_json(Path(path))
    except (ScientificRawError, OSError, ValueError):
        return None
    return lens_block(manifest)


def lens_name(block: dict[str, Any]) -> str:
    return str((block.get("lens") or {}).get("model") or "")


def _same_camera(block: dict[str, Any], frame: RawFrame) -> bool:
    measured = str((block.get("lens") or {}).get("camera_model") or "").strip()
    make, model = frame.sensor.camera_make, frame.sensor.camera_model
    if not measured or not model:
        return False
    exif = frame.sensor.camera_model_exif
    return (
        measured.casefold() in {name.strip().casefold() for name in (model, exif) if name}
        or match_camera_model(make, model, measured, exif) is not None
    )


def rejection(block: dict[str, Any], frame: RawFrame) -> str | None:
    """Why the block cannot correct this capture; ``None`` when it can."""
    try:
        if not str(block["schema_version"]).startswith("1."):
            return "CAL_LENS_VERSION_UNSUPPORTED"
        if block.get("application_policy") == "forbidden":
            return "CAL_LENS_NOT_FOR_RAW"
        domain = block["capture_domain"]
        if domain["orientation"] != "sensor_native":
            return "CAL_LENS_ORIENTATION_UNSUPPORTED"
        profiles = block["optical_profiles"]
        if not profiles or any(p["source"] != "user" for p in profiles):
            return "CAL_LENS_INVALID"
        if not _same_camera(block, frame):
            return "CAL_LENS_OTHER_CAMERA"
        width, height = frame.buffer.descriptor.geometry.visible_size
        if (int(domain["width_px"]), int(domain["height_px"])) != (width, height):
            return "CAL_LENS_OTHER_SIZE"
        focal = frame.capture.focal_length_mm
        if not focal:
            return "FOCAL_LENGTH_UNKNOWN"
        focals = [float(r["focal_mm"]) for p in profiles for r in p["distortion"]]
        if (
            not min(focals) * (1 - _FOCAL_TOLERANCE)
            <= focal
            <= max(focals) * (1 + _FOCAL_TOLERANCE)
        ):
            return "CAL_LENS_OTHER_FOCAL"
    except (KeyError, TypeError, ValueError):
        return "CAL_LENS_INVALID"
    return None


def cal_plan(block: dict[str, Any], frame: RawFrame, components: tuple[str, ...]) -> dict[str, Any]:
    """``optics_core.select`` on the block, which must have passed :func:`rejection`."""
    from optics_core import Image, select

    width, height = frame.buffer.descriptor.geometry.visible_size
    profiles = block["optical_profiles"]
    plan = select(
        profiles,
        Image(width, height, float(profiles[0]["sensor_crop_factor"])),
        focal_mm=float(frame.capture.focal_length_mm),
        aperture=frame.capture.aperture_f_number,
        focus_distance_m=frame.capture.focus_distance_m,
        components=components,
    )
    # The user typed the lens name when measuring, so a difference is told, not refused.
    exif = str(frame.capture.lens_model or "").strip().casefold()
    name = lens_name(block).strip().casefold()
    if exif and name and exif not in name and name not in exif:
        for part in plan["components"].values():
            part["notes"] = [*part["notes"], LENS_NAME_DIFFERS]
    return plan
