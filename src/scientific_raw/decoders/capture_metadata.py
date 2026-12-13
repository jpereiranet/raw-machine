"""Read available capture metadata without changing the RAW pixel data."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from scientific_raw.core.metadata import CaptureMetadata


def _positive(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        if isinstance(value, (tuple, list)):
            value = float(value[0]) / float(value[1]) if len(value) == 2 else value[0]
        result = float(value)
    except (ValueError, TypeError, ZeroDivisionError, IndexError, OverflowError):
        return None
    return result if math.isfinite(result) and result > 0 else None


def _text(value: Any) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return value.strip(" \x00") or None if isinstance(value, str) else None


def read_capture_metadata(path: Path, raw: Any) -> tuple[CaptureMetadata, dict[str, str], dict[str, str | None]]:
    """Use LibRaw values first, then TIFF EXIF for missing values; preserve origins."""
    tags: dict[str, Any] = {}
    try:
        import tifffile

        with tifffile.TiffFile(path) as tif:
            if len(tif.pages):
                page_tags = tif.pages[0].tags
                for name in ("Make", "Model"):
                    tag = page_tags.get(name)
                    if tag is not None:
                        tags[name] = tag.value
                exif = page_tags.get("ExifTag")
                if exif is not None and isinstance(exif.value, dict):
                    tags.update(exif.value)
    except (OSError, ValueError, KeyError, TypeError, ImportError):
        pass

    other = getattr(raw, "other", None)
    metadata = getattr(raw, "metadata", None)
    sources: dict[str, str] = {}
    values: dict[str, Any] = {}
    fields = {
        "iso": ("iso_speed", "iso_speed", ("PhotographicSensitivity", "ISOSpeedRatings")),
        "exposure_time_s": ("shutter_speed", "shutter", ("ExposureTime",)),
        "aperture_f_number": ("aperture", "aperture", ("FNumber",)),
        "focal_length_mm": ("focal_length", "focal_len", ("FocalLength",)),
    }
    for field, (other_name, metadata_name, exif_names) in fields.items():
        value = _positive(getattr(other, other_name, None))
        if value is None:
            value = _positive(getattr(metadata, metadata_name, None))
        source = "rawpy_libraw" if value is not None else "unknown"
        if value is None:
            for name in exif_names:
                value = _positive(tags.get(name))
                if value is not None:
                    source = "tiff_exif"
                    break
        values[field] = value
        sources[field] = source
    lens = _text(tags.get("LensModel"))
    values["lens_model"] = lens
    sources["lens_model"] = "tiff_exif" if lens else "unknown"
    device = {}
    for field, tag in (("camera_make", "Make"), ("camera_model", "Model")):
        value = _text(getattr(metadata, field.removeprefix("camera_"), None)) or _text(tags.get(tag))
        device[field] = value
        sources[field] = ("rawpy_libraw" if _text(getattr(metadata, field.removeprefix("camera_"), None))
                          else "tiff_ifd" if value else "unknown")
    return CaptureMetadata(**values), sources, device
