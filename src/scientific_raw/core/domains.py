"""Canonical processing domains, layouts, coordinate systems, and versioned aliases."""

from __future__ import annotations

from enum import StrEnum

from scientific_raw.core.errors import ErrorCode, ScientificRawError


class Domain(StrEnum):
    """Canonical signal domains in the Scientific RAW pipeline."""

    RAW_ENCODED = "RAW_ENCODED"
    DECODED_CFA_DN = "DECODED_CFA_DN"
    LINEAR_CFA_DN = "LINEAR_CFA_DN"
    BLACK_CORRECTED_CFA_DN = "BLACK_CORRECTED_CFA_DN"
    NORMALIZED_LINEAR_CFA = "NORMALIZED_LINEAR_CFA"
    LINEAR_CAMERA_RGB = "LINEAR_CAMERA_RGB"
    BALANCED_CAMERA_RGB = "BALANCED_CAMERA_RGB"
    DCP_INPUT_CAMERA_RGB = "DCP_INPUT_CAMERA_RGB"
    XYZ_SCENE_REFERRED = "XYZ_SCENE_REFERRED"
    XYZ_D50 = "XYZ_D50"
    WORKING_LINEAR_RGB = "WORKING_LINEAR_RGB"
    OUTPUT_ENCODED_RGB = "OUTPUT_ENCODED_RGB"


# Versioned explicit alias table (RAW-DOM-001: no heuristic case folding).
DOMAIN_ALIASES_V1: dict[str, Domain] = {
    "file_bytes": Domain.RAW_ENCODED,
    "decoded_cfa_dn": Domain.DECODED_CFA_DN,
    "linear_cfa_dn": Domain.LINEAR_CFA_DN,
    "linear_cfa_black_corrected_dn": Domain.BLACK_CORRECTED_CFA_DN,
    "linear_cfa_normalized": Domain.NORMALIZED_LINEAR_CFA,
    "linear_camera_rgb_unbalanced": Domain.LINEAR_CAMERA_RGB,
    "balanced_camera_rgb": Domain.BALANCED_CAMERA_RGB,
    "dcp_input_camera_rgb": Domain.DCP_INPUT_CAMERA_RGB,
    "xyz_scene_relative": Domain.XYZ_SCENE_REFERRED,
    "xyz_d50_relative": Domain.XYZ_D50,
    "working_linear_rgb": Domain.WORKING_LINEAR_RGB,
    "output_encoded_rgb": Domain.OUTPUT_ENCODED_RGB,
}


def resolve_domain(name: str | Domain) -> Domain:
    """Resolve an internal Domain or exact versioned manifest alias."""
    if isinstance(name, Domain):
        return name
    if name in Domain.__members__:
        return Domain[name]
    if name in DOMAIN_ALIASES_V1:
        return DOMAIN_ALIASES_V1[name]
    raise ScientificRawError(
        ErrorCode.DOMAIN_MISMATCH,
        f"Unknown or unmapped domain identifier: {name!r}",
        details={"domain": name},
    )


class Layout(StrEnum):
    """Physical and logical data layouts."""

    FILE_BYTES = "FILE_BYTES"
    BAYER = "BAYER"
    XTRANS = "XTRANS"
    MONOCHROME = "MONOCHROME"
    LINEAR_RGB = "LINEAR_RGB"
    RGB = "RGB"
    XYZ = "XYZ"
    SEQUENCE = "SEQUENCE"
    PATCH_TABLE = "PATCH_TABLE"


class CoordinateSystem(StrEnum):
    """Spatial coordinate systems tracked across the pipeline."""

    RAW_FULL = "RAW_FULL"
    RAW_VISIBLE = "RAW_VISIBLE"
    RECONSTRUCTED = "RECONSTRUCTED"
    DISPLAY_ORIENTED = "DISPLAY_ORIENTED"
    UNKNOWN = "UNKNOWN"


class WhiteBalanceState(StrEnum):
    """Explicit white balance state of an image buffer."""

    UNBALANCED = "UNBALANCED"
    CAMERA_NEUTRAL_APPLIED = "CAMERA_NEUTRAL_APPLIED"
    CUSTOM_APPLIED = "CUSTOM_APPLIED"
    D50_ADAPTED = "D50_ADAPTED"
    NOT_APPLICABLE = "NOT_APPLICABLE"
