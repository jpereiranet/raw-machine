"""Combined manufacturer DNG inspector for pixel-shift verification (H10.1, PS-011)."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

from scientific_raw.core.domains import Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import StrictModel
from scientific_raw.provenance.hashing import sha256_hex

# Standard TIFF/DNG tags relevant to PS-011
TAG_IMAGE_WIDTH = 256
TAG_IMAGE_LENGTH = 257
TAG_BITS_PER_SAMPLE = 258
TAG_PHOTOMETRIC_INTERPRETATION = 262
TAG_SAMPLES_PER_PIXEL = 277
TAG_COLOR_MATRIX_1 = 50721
TAG_BLACK_LEVEL = 50714
TAG_WHITE_LEVEL = 50717
TAG_AS_SHOT_NEUTRAL = 50728

_TIFF_TYPES: dict[int, tuple[str, int]] = {
    1: ("B", 1),
    2: ("s", 1),
    3: ("H", 2),
    4: ("I", 4),
    5: ("II", 8),
    10: ("ii", 8),
    11: ("f", 4),
    12: ("d", 8),
}


class CombinedDngInspection(StrictModel):
    """Inspection result for a manufacturer combined DNG (e.g. Fujifilm Pixel Shift Combiner)."""

    sha256: str
    width: int | None = None
    height: int | None = None
    samples_per_pixel: int | None = None
    photometric_interpretation: int | None = None
    detected_layout: Layout
    requires_demosaicing: bool
    has_color_matrix_1: bool = False
    has_as_shot_neutral: bool = False
    verification_status: str = "unverified_manufacturer_domain"


def inspect_combined_dng_bytes(data: bytes) -> CombinedDngInspection:
    """Inspect TIFF/DNG IFD0 tags in memory to classify LinearRaw RGB vs CFA mosaic (PS-011)."""
    n = len(data)
    if n < 8:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"DNG payload too short ({n} bytes)",
        )
    marker = data[:2]
    if marker == b"II":
        endian = "<"
    elif marker == b"MM":
        endian = ">"
    else:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Invalid TIFF/DNG byte order marker: {marker!r}",
        )
    magic, ifd_offset = struct.unpack(f"{endian}HI", data[2:8])
    if magic != 42:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Invalid TIFF/DNG magic {magic} (expected 42)",
        )
    if ifd_offset + 2 > n:
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            "DNG IFD offset out of bounds",
        )
    (count_entries,) = struct.unpack(f"{endian}H", data[ifd_offset : ifd_offset + 2])
    if ifd_offset + 2 + count_entries * 12 > n:
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            "DNG IFD entries exceed payload size",
        )

    tags: dict[int, Any] = {}
    for idx in range(count_entries):
        pos = ifd_offset + 2 + idx * 12
        tag_id, field_type, count, val_off = struct.unpack(f"{endian}HHII", data[pos : pos + 12])
        if field_type not in _TIFF_TYPES:
            continue
        fmt, unit_size = _TIFF_TYPES[field_type]
        total = unit_size * count
        raw_bytes = (
            data[pos + 8 : pos + 8 + total] if total <= 4 else data[val_off : val_off + total]
        )
        if len(raw_bytes) < total:
            continue
        if field_type != 2:
            unpacked = struct.unpack(f"{endian}{fmt * count}", raw_bytes)
            tags[tag_id] = unpacked[0] if count == 1 else list(unpacked)

    photometric = (
        int(tags[TAG_PHOTOMETRIC_INTERPRETATION])
        if TAG_PHOTOMETRIC_INTERPRETATION in tags
        else None
    )
    spp = int(tags[TAG_SAMPLES_PER_PIXEL]) if TAG_SAMPLES_PER_PIXEL in tags else None

    # PhotometricInterpretation 34892 = LinearRaw; 32803 = CFA
    if photometric == 34892 and spp == 3:
        layout = Layout.LINEAR_RGB
        needs_demosaic = False
    elif photometric == 32803:
        layout = Layout.BAYER
        needs_demosaic = True
    else:
        layout = Layout.LINEAR_RGB if spp == 3 else Layout.BAYER
        needs_demosaic = spp != 3

    return CombinedDngInspection(
        sha256=sha256_hex(data),
        width=int(tags[TAG_IMAGE_WIDTH]) if TAG_IMAGE_WIDTH in tags else None,
        height=int(tags[TAG_IMAGE_LENGTH]) if TAG_IMAGE_LENGTH in tags else None,
        samples_per_pixel=spp,
        photometric_interpretation=photometric,
        detected_layout=layout,
        requires_demosaicing=needs_demosaic,
        has_color_matrix_1=(TAG_COLOR_MATRIX_1 in tags),
        has_as_shot_neutral=(TAG_AS_SHOT_NEUTRAL in tags),
    )


def inspect_combined_dng(path: Path) -> CombinedDngInspection:
    """Inspect a combined DNG file on disk."""
    if not path.is_file():
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"DNG file does not exist: {path}",
        )
    return inspect_combined_dng_bytes(path.read_bytes())
