"""Color engine: ProfileDefinition, BinaryDcpAdapter, matrix evaluator, and DCP operator."""

from scientific_raw.color.dcp_parser import BinaryDcpAdapter, DcpInspectionResult
from scientific_raw.color.evaluator import (
    D50_WHITE_XYZ,
    apply_profile_hue_sat_map,
    compute_camera_neutral,
    compute_camera_to_xyz_d50_matrix,
    evaluate_camera_rgb_to_xyz_d50,
    resolve_hue_sat_table,
    without_hue_sat_map,
)
from scientific_raw.color.operators import DcpTransformOperator
from scientific_raw.color.profile import EvaluatorContext, ProfileDefinition
from scientific_raw.color.transforms import (
    D65_WHITE_XYZ,
    XyzToWorkingRgbOperator,
    apply_working_trc,
    xyz_d50_to_working_matrix,
    xyz_d50_to_working_rgb,
)

__all__ = [
    "apply_profile_hue_sat_map",
    "resolve_hue_sat_table",
    "without_hue_sat_map",
    "BinaryDcpAdapter",
    "D50_WHITE_XYZ",
    "D65_WHITE_XYZ",
    "DcpInspectionResult",
    "DcpTransformOperator",
    "EvaluatorContext",
    "ProfileDefinition",
    "XyzToWorkingRgbOperator",
    "apply_working_trc",
    "compute_camera_neutral",
    "compute_camera_to_xyz_d50_matrix",
    "evaluate_camera_rgb_to_xyz_d50",
    "xyz_d50_to_working_matrix",
    "xyz_d50_to_working_rgb",
]
