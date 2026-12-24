"""Immutable ProfileDefinition and EvaluatorContext models (SR-SPEC-DCP)."""

from __future__ import annotations

from typing import Literal

import numpy as np

from scientific_raw.color.hue_sat_map import HueSatTable
from scientific_raw.core.metadata import StrictModel

Matrix3x3 = tuple[
    tuple[float, float, float],
    tuple[float, float, float],
    tuple[float, float, float],
]


def identity_3x3() -> Matrix3x3:
    """Return 3x3 identity matrix."""
    return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


class EvaluatorContext(StrictModel):
    """Explicit evaluation context for DCP matrix transforms (CAL-017, DCP-009)."""

    analog_balance: Matrix3x3 = identity_3x3()
    analog_balance_source: str = "evaluator_default_identity"
    camera_calibration: Matrix3x3 = identity_3x3()
    camera_calibration_source: str = "evaluator_default_identity"
    source_white_xyz: tuple[float, float, float] | None = None
    target_cct: float | None = None
    apply_hue_sat_map: bool = True
    apply_look_table: bool = False
    apply_tone_curve: bool = False
    apply_baseline_exposure_offset: bool = False


def is_identity_hue_sat_map(values: object) -> bool:
    """True when every entry is (0 degrees, 1, 1): the table cannot change any colour."""
    try:
        table = np.asarray(values, dtype=np.float64).reshape(-1, 3)
    except (TypeError, ValueError):
        return False
    return table.size > 0 and bool(np.all(np.abs(table - (0.0, 1.0, 1.0)) <= 1e-6))


class ProfileDefinition(StrictModel):
    """Unified, immutable color profile consumed by the common DCP evaluator."""

    profile_name: str | None = None
    unique_camera_model: str | None = None
    calibration_illuminant_1: int | str | None = None
    calibration_illuminant_2: int | str | None = None
    color_matrix_1: Matrix3x3
    forward_matrix_1: Matrix3x3 | None = None
    color_matrix_2: Matrix3x3 | None = None
    forward_matrix_2: Matrix3x3 | None = None
    effective_camera_neutral: tuple[float, float, float] | None = None
    camera_neutral_source: str | None = None
    evaluator_context: EvaluatorContext = EvaluatorContext()
    has_hue_sat_map: bool = False
    hue_sat_map_payload_present: bool = False
    hue_sat_map_1: HueSatTable | None = None
    hue_sat_map_2: HueSatTable | None = None
    has_look_table: bool = False
    look_table: HueSatTable | None = None  # data of the LookTable, when the source delivers it
    tone_curve: tuple[float, ...] | None = None  # flat (input, output) pairs
    has_non_identity_tone_curve: bool = False
    baseline_exposure_offset_ev: float = 0.0
    default_black_render: int | None = None
    profile_sha256: str | None = None
    payload_source: Literal["structured_json", "embedded_binary", "external_binary", "catalog"] = (
        "structured_json"
    )
    binary_integrity: Literal["verified", "not_checked", "failed"] = "not_checked"
    semantic_equivalence: Literal["verified", "not_checked", "mismatch"] = "not_checked"
