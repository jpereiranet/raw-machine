"""Read available capture metadata without changing the RAW pixel data."""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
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


def _parse_exif_datetime(raw_dt: Any) -> datetime | None:
    text = _text(raw_dt)
    if not text:
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _parse_offset(raw: Any) -> str | None:
    text = _text(raw)
    if text == "Z":
        return "+00:00"
    if text and re.fullmatch(r"[+-](0\d|1[0-4]):[0-5]\d", text):
        return text
    return None


def _libraw_wall_clock(raw: Any) -> datetime | None:
    """LibRaw capture time as the camera wall clock.

    LibRaw converts the EXIF text with the time zone of this computer, and rawpy converts it
    back (a naive datetime), so the clock reading survives but no UTC instant is implied.
    A file without a date gives the epoch, which is rejected.
    """
    value = getattr(getattr(raw, "other", None), "timestamp", None)
    if value is None:
        value = getattr(getattr(raw, "metadata", None), "timestamp", None)
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = datetime.fromtimestamp(value) if math.isfinite(value) and value > 0 else None
    except (OSError, OverflowError, ValueError):
        return None
    if not isinstance(value, datetime) or value.year < 1971:
        return None
    return value.replace(tzinfo=None)


def _capture_time(
    tags: dict[str, Any], raw: Any, exif_source: str
) -> tuple[dict[str, str | None], dict[str, str]]:
    """Local time, UTC offset and UTC instant; EXIF first because it keeps offset and decimals."""
    local: datetime | None = None
    offset: str | None = None
    subsec = ""
    source = "unknown"
    for dt_tag, off_tag, sub_tag in (
        ("DateTimeOriginal", "OffsetTimeOriginal", "SubsecTimeOriginal"),
        ("DateTimeDigitized", "OffsetTimeDigitized", "SubsecTimeDigitized"),
        (None, None, None),
        ("DateTime", "OffsetTime", "SubsecTime"),
    ):
        if dt_tag is None:
            local = _libraw_wall_clock(raw)
            if local is not None:
                source = "rawpy_libraw"
                break
            continue
        local = _parse_exif_datetime(tags.get(dt_tag))
        if local is not None:
            source = exif_source
            offset = _parse_offset(tags.get(off_tag))
            digits = _text(tags.get(sub_tag)) or ""
            subsec = digits if re.fullmatch(r"[0-9]+", digits) else ""
            break

    local_iso: str | None = None
    utc_iso: str | None = None
    if local is not None:
        timespec = "auto"
        if subsec:
            local = local.replace(microsecond=int(subsec[:6].ljust(6, "0")))
            timespec = "milliseconds" if len(subsec) <= 3 else "microseconds"
        local_iso = local.isoformat(timespec=timespec)
        if offset:
            sign = 1 if offset[0] == "+" else -1
            zone = timezone(sign * timedelta(hours=int(offset[1:3]), minutes=int(offset[4:6])))
            utc_iso = local.replace(tzinfo=zone).astimezone(UTC).isoformat(timespec=timespec)
    values = {"timestamp_local": local_iso, "utc_offset": offset, "timestamp_utc": utc_iso}
    sources = {name: source if value is not None else "unknown" for name, value in values.items()}
    return values, sources


def _thumbnail_exif(raw: Any) -> dict[str, Any]:
    """EXIF of the embedded JPEG preview, for containers that are not TIFF (RAF, CR3).

    Best effort: a preview without EXIF, or any decoding problem, yields nothing.
    """
    try:
        from PIL import ExifTags, Image

        thumb = raw.extract_thumb()
        if getattr(thumb.format, "name", None) != "JPEG":
            return {}
        with Image.open(BytesIO(thumb.data)) as image:
            exif = image.getexif()
            entries = {**exif, **exif.get_ifd(0x8769)}
        return {ExifTags.TAGS[key]: value for key, value in entries.items() if key in ExifTags.TAGS}
    except Exception:  # optional metadata must never stop the decoding of the RAW
        return {}


_CR3_CANON_UUID = bytes.fromhex("85c0b687820f11e08111f4ce462b6a48")
_CR3_MAX_HEADER_BYTES = 1 << 16


def _cr3_model(path: Path) -> str | None:
    """EXIF ``Model`` of a CR3: the TIFF stream in ``moov`` / Canon ``uuid`` / ``CMT1``."""
    try:
        with path.open("rb") as handle:
            start, end = 0, handle.seek(0, 2)
            for wanted in (b"ftyp", b"moov", b"uuid", b"CMT1"):
                position = start
                while True:
                    handle.seek(position)
                    header = handle.read(8)
                    if len(header) < 8:
                        return None
                    size, kind, skip = int.from_bytes(header[:4], "big"), header[4:], 8
                    if size == 1:
                        size, skip = int.from_bytes(handle.read(8), "big"), 16
                    if size < skip or position + size > end:
                        return None
                    if kind == wanted and (
                        wanted != b"uuid" or handle.read(16) == _CR3_CANON_UUID
                    ):
                        break
                    position += size
                if wanted == b"ftyp":
                    if handle.read(4) != b"crx ":
                        return None
                    start = position + size
                    continue
                start, end = position + skip + (16 if wanted == b"uuid" else 0), position + size
            handle.seek(start)
            from PIL import Image

            exif = Image.Exif()
            exif.load(handle.read(min(end - start, _CR3_MAX_HEADER_BYTES)))
            return _text(exif.get(0x0110))
    except Exception:  # optional metadata must never stop the decoding of the RAW
        return None


def read_capture_metadata(
    path: Path, raw: Any
) -> tuple[CaptureMetadata, dict[str, str], dict[str, str | None]]:
    """Use LibRaw values first, then EXIF for missing values; preserve origins.

    The capture time is the exception: see ``_capture_time``.
    """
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
    exif_source, device_source = "tiff_exif", "tiff_ifd"
    if not tags:
        tags = _thumbnail_exif(raw)
        exif_source = device_source = "embedded_jpeg_exif"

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
                    source = exif_source
                    break
        values[field] = value
        sources[field] = source

    fl35 = _positive(tags.get("FocalLengthIn35mmFilm"))
    values["focal_length_35mm"] = fl35
    sources["focal_length_35mm"] = exif_source if fl35 is not None else "unknown"

    focus_dist = _positive(tags.get("SubjectDistance"))
    values["focus_distance_m"] = focus_dist
    sources["focus_distance_m"] = exif_source if focus_dist is not None else "unknown"

    time_values, time_sources = _capture_time(tags, raw, exif_source)
    values.update(time_values)
    sources.update(time_sources)

    lens = _text(tags.get("LensModel"))
    lens_source = exif_source
    if lens is None:
        lens = _text(getattr(getattr(raw, "lens", None), "model", None))
        lens_source = "rawpy_libraw"
    values["lens_model"] = lens
    sources["lens_model"] = lens_source if lens else "unknown"
    device = {}
    for field, tag in (("camera_make", "Make"), ("camera_model", "Model")):
        value = _text(getattr(metadata, field.removeprefix("camera_"), None)) or _text(
            tags.get(tag)
        )
        device[field] = value
        sources[field] = (
            "rawpy_libraw"
            if _text(getattr(metadata, field.removeprefix("camera_"), None))
            else device_source
            if value
            else "unknown"
        )
    # LibRaw renames some models (EOS R5m2 -> EOS R5 Mark II), and so does the CR3 preview
    # that it extracts; calibrations may carry the name the camera wrote.
    cr3_model = _cr3_model(path)
    exif_model = cr3_model or _text(tags.get("Model"))
    device["camera_model_exif"] = exif_model
    sources["camera_model_exif"] = (
        "cr3_cmt1" if cr3_model else device_source if exif_model else "unknown"
    )
    return CaptureMetadata(**values), sources, device
