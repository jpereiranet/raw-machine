"""Read available capture metadata without changing the RAW pixel data."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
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


def _parse_exif_timestamp(raw_dt: Any, offset_raw: Any = None) -> str | None:
    text = _text(raw_dt)
    if not text:
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(text, fmt)
            break
        except ValueError:
            continue
    else:
        return None
    offset_text = _text(offset_raw)
    if offset_text:
        if offset_text == "Z":
            return dt.replace(tzinfo=UTC).isoformat()
        if len(offset_text) == 6 and offset_text[0] in ("+", "-") and offset_text[3] == ":":
            try:
                sign = 1 if offset_text[0] == "+" else -1
                hours = int(offset_text[1:3])
                minutes = int(offset_text[4:6])
                tz = timezone(sign * timedelta(hours=hours, minutes=minutes))
                return dt.replace(tzinfo=tz).astimezone(UTC).isoformat()
            except ValueError:
                pass
    return dt.isoformat()


def read_capture_metadata(path: Path, raw: Any) -> tuple[CaptureMetadata, dict[str, str], dict[str, str | None]]:
    """Use LibRaw values first, then TIFF EXIF for missing values; preserve origins."""
    tags: dict[str, Any] = {}
    try:
        import tifffile

        with tifffile.TiffFile(path) as tif:
            if len(tif.pages):
                page_tags = tif.pages[0].tags
                for name in ("Make", "Model", "DateTime"):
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

    fl35 = _positive(tags.get("FocalLengthIn35mmFilm"))
    values["focal_length_35mm"] = fl35
    sources["focal_length_35mm"] = "tiff_exif" if fl35 is not None else "unknown"

    focus_dist = _positive(tags.get("SubjectDistance"))
    values["focus_distance_m"] = focus_dist
    sources["focus_distance_m"] = "tiff_exif" if focus_dist is not None else "unknown"

    ts_raw = getattr(other, "timestamp", None)
    if ts_raw is None:
        ts_raw = getattr(metadata, "timestamp", None)
    ts_iso: str | None = None
    ts_source = "unknown"
    if (
        isinstance(ts_raw, (int, float))
        and not isinstance(ts_raw, bool)
        and math.isfinite(ts_raw)
        and ts_raw > 0
    ):
        try:
            ts_iso = datetime.fromtimestamp(float(ts_raw), tz=UTC).isoformat()
            ts_source = "rawpy_libraw"
        except (OSError, OverflowError, ValueError):
            ts_iso = None
    if ts_iso is None:
        for dt_tag, off_tag in (
            ("DateTimeOriginal", "OffsetTimeOriginal"),
            ("DateTimeDigitized", "OffsetTimeDigitized"),
            ("DateTime", "OffsetTime"),
        ):
            ts_iso = _parse_exif_timestamp(tags.get(dt_tag), tags.get(off_tag))
            if ts_iso is not None:
                ts_source = "tiff_exif"
                break
    values["timestamp_utc"] = ts_iso
    sources["timestamp_utc"] = ts_source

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
