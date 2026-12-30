"""In-memory TIFF/DNG DCP binary parser and inspector (DCP-001, DCP-008).

Parses raw bytes in memory without writing temporary files or opening paths.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

from scientific_raw.color.hue_sat_map import make_table
from scientific_raw.color.profile import (
    EvaluatorContext,
    Matrix3x3,
    ProfileDefinition,
    is_identity_hue_sat_map,
)
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.provenance.hashing import sha256_hex

# TIFF field type sizes in bytes
_TIFF_TYPES: dict[int, tuple[str, int]] = {
    1: ("B", 1),  # BYTE
    2: ("s", 1),  # ASCII
    3: ("H", 2),  # SHORT
    4: ("I", 4),  # LONG
    5: ("II", 8),  # RATIONAL
    6: ("b", 1),  # SBYTE
    7: ("B", 1),  # UNDEFINED
    8: ("h", 2),  # SSHORT
    9: ("i", 4),  # SLONG
    10: ("ii", 8),  # SRATIONAL
    11: ("f", 4),  # FLOAT
    12: ("d", 8),  # DOUBLE
}

# Relevant DNG/DCP IFD tags
TAG_UNIQUE_CAMERA_MODEL = 50708
TAG_COLOR_MATRIX_1 = 50721
TAG_COLOR_MATRIX_2 = 50722
TAG_CAMERA_CALIBRATION_1 = 50723
TAG_CAMERA_CALIBRATION_2 = 50724
TAG_CALIBRATION_ILLUMINANT_1 = 50778
TAG_CALIBRATION_ILLUMINANT_2 = 50779
TAG_PROFILE_NAME = 50936
TAG_PROFILE_HUE_SAT_MAP_DIMS = 50937
TAG_PROFILE_HUE_SAT_MAP_DATA_1 = 50938
TAG_PROFILE_HUE_SAT_MAP_DATA_2 = 50939
TAG_PROFILE_HUE_SAT_MAP_ENCODING = 51107
TAG_PROFILE_TONE_CURVE = 50940
TAG_PROFILE_EMBED_POLICY = 50941
TAG_PROFILE_COPYRIGHT = 50942
TAG_FORWARD_MATRIX_1 = 50964
TAG_FORWARD_MATRIX_2 = 50965
TAG_PROFILE_LOOK_TABLE_DIMS = 50981
TAG_PROFILE_LOOK_TABLE_DATA = 50982
TAG_PROFILE_LOOK_TABLE_ENCODING = 51108
TAG_BASELINE_EXPOSURE_OFFSET = 51109
TAG_DEFAULT_BLACK_RENDER = 51110


@dataclass(frozen=True)
class DcpInspectionResult:
    """Structured inspection output of a binary DCP payload."""

    size_bytes: int
    sha256: str
    byte_order: str
    ifd_tag_ids: tuple[int, ...]
    tags: dict[int, Any]


def _to_matrix_3x3(values: list[float] | tuple[float, ...], tag_id: int) -> Matrix3x3:
    if len(values) != 9:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_PROFILE_TAG,
            f"DCP tag {tag_id} expected 9 values for 3x3 matrix, got {len(values)}",
        )
    return (
        (float(values[0]), float(values[1]), float(values[2])),
        (float(values[3]), float(values[4]), float(values[5])),
        (float(values[6]), float(values[7]), float(values[8])),
    )


class BinaryDcpAdapter:
    """Bounds-checked, in-memory DCP parser and ProfileDefinition adapter."""

    @staticmethod
    def inspect_bytes(data: bytes) -> DcpInspectionResult:
        """Parse DCP header and IFD0 tags from raw bytes in memory."""
        n = len(data)
        if n < 10:
            raise ScientificRawError(
                ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
                f"DCP payload too short ({n} bytes)",
            )

        endian_marker = data[:2]
        if endian_marker == b"II":
            endian = "<"
        elif endian_marker == b"MM":
            endian = ">"
        else:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"Invalid DCP byte order marker: {endian_marker!r}",
            )

        magic, ifd_offset = struct.unpack(f"{endian}HI", data[2:8])
        if magic != 0x4352:  # 'CR' DNG/DCP magic
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"Invalid DCP magic number 0x{magic:04x} (expected 0x4352)",
            )
        if ifd_offset < 8 or ifd_offset + 2 > n:
            raise ScientificRawError(
                ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
                f"DCP IFD offset {ifd_offset} out of bounds (size {n})",
            )

        (entry_count,) = struct.unpack(f"{endian}H", data[ifd_offset : ifd_offset + 2])
        entries_end = ifd_offset + 2 + entry_count * 12
        if entries_end > n:
            raise ScientificRawError(
                ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
                f"DCP IFD entries exceed payload size ({entries_end} > {n})",
            )

        tags: dict[int, Any] = {}
        tag_ids: list[int] = []

        for idx in range(entry_count):
            pos = ifd_offset + 2 + idx * 12
            tag_id, field_type, count, value_or_offset = struct.unpack(
                f"{endian}HHII", data[pos : pos + 12]
            )
            tag_ids.append(tag_id)
            if field_type not in _TIFF_TYPES:
                raise ScientificRawError(
                    ErrorCode.UNSUPPORTED_PROFILE_TAG,
                    f"Unsupported TIFF field type {field_type} in tag {tag_id}",
                )
            fmt, unit_size = _TIFF_TYPES[field_type]
            total_bytes = unit_size * count
            if total_bytes <= 4:
                raw_val_bytes = data[pos + 8 : pos + 8 + total_bytes]
            else:
                if value_or_offset + total_bytes > n:
                    raise ScientificRawError(
                        ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
                        f"Tag {tag_id} data out of bounds ({value_or_offset}+{total_bytes} > {n})",
                    )
                raw_val_bytes = data[value_or_offset : value_or_offset + total_bytes]

            if field_type == 2:  # ASCII
                tags[tag_id] = raw_val_bytes.rstrip(b"\x00").decode("ascii", errors="replace")
            elif field_type in (5, 10):  # RATIONAL / SRATIONAL
                pairs = struct.unpack(f"{endian}{fmt * count}", raw_val_bytes)
                vals = []
                for j in range(0, len(pairs), 2):
                    num, den = pairs[j], pairs[j + 1]
                    if den == 0:
                        raise ScientificRawError(
                            ErrorCode.INVALID_NUMERICAL_DOMAIN,
                            f"Zero denominator in rational tag {tag_id}",
                        )
                    vals.append(num / den)
                tags[tag_id] = vals[0] if count == 1 else vals
            else:
                unpacked = struct.unpack(f"{endian}{fmt * count}", raw_val_bytes)
                tags[tag_id] = unpacked[0] if count == 1 else list(unpacked)

        return DcpInspectionResult(
            size_bytes=n,
            sha256=sha256_hex(data),
            byte_order="little" if endian == "<" else "big",
            ifd_tag_ids=tuple(tag_ids),
            tags=tags,
        )

    @classmethod
    def to_profile_definition(
        cls,
        data: bytes,
        *,
        payload_source: str = "external_binary",
        evaluator_context: EvaluatorContext | None = None,
        camera_neutral: tuple[float, float, float] | None = None,
    ) -> ProfileDefinition:
        """Build a ProfileDefinition from binary DCP bytes."""
        insp = cls.inspect_bytes(data)
        tags = insp.tags
        if TAG_COLOR_MATRIX_1 not in tags:
            raise ScientificRawError(
                ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
                "DCP binary missing required ColorMatrix1 (50721)",
            )

        cm1 = _to_matrix_3x3(tags[TAG_COLOR_MATRIX_1], TAG_COLOR_MATRIX_1)
        fm1 = (
            _to_matrix_3x3(tags[TAG_FORWARD_MATRIX_1], TAG_FORWARD_MATRIX_1)
            if TAG_FORWARD_MATRIX_1 in tags
            else None
        )
        cm2 = (
            _to_matrix_3x3(tags[TAG_COLOR_MATRIX_2], TAG_COLOR_MATRIX_2)
            if TAG_COLOR_MATRIX_2 in tags
            else None
        )
        fm2 = (
            _to_matrix_3x3(tags[TAG_FORWARD_MATRIX_2], TAG_FORWARD_MATRIX_2)
            if TAG_FORWARD_MATRIX_2 in tags
            else None
        )

        tone_curve = tags.get(TAG_PROFILE_TONE_CURVE)
        has_non_identity_tc = False
        if tone_curve is not None:
            has_non_identity_tc = list(tone_curve) != [0.0, 0.0, 1.0, 1.0]

        has_hsm = TAG_PROFILE_HUE_SAT_MAP_DIMS in tags or TAG_PROFILE_HUE_SAT_MAP_DATA_1 in tags
        hsm_payload = TAG_PROFILE_HUE_SAT_MAP_DATA_1 in tags
        if hsm_payload and all(
            is_identity_hue_sat_map(tags[tag])
            for tag in (TAG_PROFILE_HUE_SAT_MAP_DATA_1, TAG_PROFILE_HUE_SAT_MAP_DATA_2)
            if tag in tags
        ):
            has_hsm = hsm_payload = False
        tables = [
            make_table(
                tags.get(TAG_PROFILE_HUE_SAT_MAP_DIMS),
                tags[tag],
                tags.get(TAG_PROFILE_HUE_SAT_MAP_ENCODING, 0),
            )
            if hsm_payload and tag in tags
            else None
            for tag in (TAG_PROFILE_HUE_SAT_MAP_DATA_1, TAG_PROFILE_HUE_SAT_MAP_DATA_2)
        ]
        has_lt = TAG_PROFILE_LOOK_TABLE_DIMS in tags or TAG_PROFILE_LOOK_TABLE_DATA in tags

        look_table = None
        if TAG_PROFILE_LOOK_TABLE_DIMS in tags and TAG_PROFILE_LOOK_TABLE_DATA in tags:
            look_table = make_table(
                tags[TAG_PROFILE_LOOK_TABLE_DIMS],
                tags[TAG_PROFILE_LOOK_TABLE_DATA],
                tags.get(TAG_PROFILE_LOOK_TABLE_ENCODING, 0),
            )

        src_mode = "embedded_binary" if payload_source == "embedded_binary" else "external_binary"
        return ProfileDefinition(
            profile_name=tags.get(TAG_PROFILE_NAME),
            unique_camera_model=tags.get(TAG_UNIQUE_CAMERA_MODEL),
            calibration_illuminant_1=tags.get(TAG_CALIBRATION_ILLUMINANT_1),
            calibration_illuminant_2=tags.get(TAG_CALIBRATION_ILLUMINANT_2),
            color_matrix_1=cm1,
            forward_matrix_1=fm1,
            color_matrix_2=cm2,
            forward_matrix_2=fm2,
            effective_camera_neutral=camera_neutral,
            camera_neutral_source="explicit" if camera_neutral is not None else None,
            evaluator_context=evaluator_context or EvaluatorContext(),
            has_hue_sat_map=has_hsm,
            hue_sat_map_payload_present=hsm_payload,
            hue_sat_map_1=tables[0],
            hue_sat_map_2=tables[1],
            has_look_table=has_lt,
            look_table=look_table,
            tone_curve=tuple(float(v) for v in tone_curve) if has_non_identity_tc else None,
            has_non_identity_tone_curve=has_non_identity_tc,
            baseline_exposure_offset_ev=float(tags.get(TAG_BASELINE_EXPOSURE_OFFSET, 0.0)),
            default_black_render=(
                int(tags[TAG_DEFAULT_BLACK_RENDER]) if TAG_DEFAULT_BLACK_RENDER in tags else None
            ),
            profile_sha256=insp.sha256,
            payload_source=src_mode,
            binary_integrity="verified",
            semantic_equivalence="not_checked",
        )
