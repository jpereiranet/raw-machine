"""RAW decoders and CFA layout utilities (H02)."""

from scientific_raw.decoders.cfa import (
    CFA_PLANE_ORDER,
    bayer_plane_masks,
    cfa_pattern_to_string,
    classify_bayer_pattern,
    decode_color_desc,
    detect_layout,
    shift_bayer_pattern,
)
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport, RawPyDecoder

__all__ = [
    "CFA_PLANE_ORDER",
    "RawInspectionReport",
    "RawPyDecoder",
    "bayer_plane_masks",
    "cfa_pattern_to_string",
    "classify_bayer_pattern",
    "decode_color_desc",
    "detect_layout",
    "shift_bayer_pattern",
]
