"""Dual-illuminant interpolation of the DCP matrices (DCP-005, DCP-T06)."""

import numpy as np
import pytest

from scientific_raw.color.evaluator import (
    compute_camera_neutral,
    compute_camera_to_xyz_d50_matrix,
    evaluate_camera_rgb_to_xyz_d50,
    resolve_illuminant_mix,
)
from scientific_raw.color.illuminants import illuminant_cct, weight_of_first
from scientific_raw.color.profile import EvaluatorContext, ProfileDefinition
from scientific_raw.core import ErrorCode, ScientificRawError

D50 = (0.9642, 1.0, 0.8249)
WHITE_A = (1.09850, 1.0, 0.35585)
CM_A = ((0.41, -0.13, 0.01), (-0.23, 0.58, 0.16), (-0.03, 0.06, 0.40))
CM_D50 = ((0.31, -0.07, -0.02), (-0.21, 0.51, 0.09), (-0.02, 0.05, 0.34))
FM_A = ((0.77, 0.12, 0.0742), (0.29, 0.82, -0.11), (0.04, -0.31, 1.0949))
FM_D50 = ((0.75, 0.19, 0.0242), (0.31, 0.85, -0.16), (0.01, -0.11, 0.9249))


def _profile(**changes) -> ProfileDefinition:
    values = {
        "calibration_illuminant_1": 17,
        "calibration_illuminant_2": "D50",
        "color_matrix_1": CM_A,
        "color_matrix_2": CM_D50,
        "forward_matrix_1": FM_A,
        "forward_matrix_2": FM_D50,
    }
    return ProfileDefinition(**(values | changes))


@pytest.mark.parametrize(
    ("white", "matrix", "forward", "weight"),
    [(WHITE_A, CM_A, FM_A, 1.0), (D50, CM_D50, FM_D50, 0.0)],
)
def test_neutral_of_a_calibration_light_selects_its_matrices(white, matrix, forward, weight):
    neutral = compute_camera_neutral(np.asarray(matrix), white)
    profile = _profile()
    assert resolve_illuminant_mix(profile, camera_neutral=neutral).weight_first == pytest.approx(
        weight, abs=5e-3
    )
    result = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=neutral)
    np.testing.assert_allclose(evaluate_camera_rgb_to_xyz_d50(neutral, result), D50, atol=2e-4)
    np.testing.assert_allclose(result, np.asarray(forward) @ np.diag(1.0 / neutral), atol=1e-2)


def test_intermediate_target_is_linear_in_inverse_temperature() -> None:
    cct_1, cct_2 = 2856.0, 5003.0
    middle = 2.0 / (1.0 / cct_1 + 1.0 / cct_2)
    profile = _profile(evaluator_context=EvaluatorContext(target_cct=middle))
    mix = resolve_illuminant_mix(profile, camera_neutral=(0.45, 1.0, 0.8))
    assert (mix.source, mix.weight_first) == ("target_cct", pytest.approx(0.5))
    assert weight_of_first(cct_1, cct_2, 10_000.0) == 0.0
    assert weight_of_first(cct_1, cct_2, 1_000.0) == pytest.approx(1.0)


def test_reproduction_without_target_keeps_the_first_set() -> None:
    neutral = (0.45, 1.0, 0.8)
    assert resolve_illuminant_mix(_profile(), mode="evaluator_reproduction") is None
    single = _profile(color_matrix_2=None, forward_matrix_2=None, calibration_illuminant_2=None)
    np.testing.assert_array_equal(
        compute_camera_to_xyz_d50_matrix(
            _profile(), camera_neutral=neutral, mode="evaluator_reproduction"
        ),
        compute_camera_to_xyz_d50_matrix(single, camera_neutral=neutral),
    )


def test_without_forward_matrices_the_shot_white_lands_on_d50() -> None:
    neutral = np.asarray((0.45, 1.0, 0.8))
    profile = _profile(forward_matrix_1=None, forward_matrix_2=None)
    result = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=neutral)
    xyz = evaluate_camera_rgb_to_xyz_d50(neutral, result)
    np.testing.assert_allclose(xyz / xyz[1], D50, atol=1e-6)


def test_unknown_calibration_illuminant_is_rejected() -> None:
    with pytest.raises(ScientificRawError) as exc_info:
        compute_camera_to_xyz_d50_matrix(
            _profile(calibration_illuminant_2=255), camera_neutral=(0.45, 1.0, 0.8)
        )
    assert exc_info.value.code == ErrorCode.INCOMPLETE_PROFILE_PAYLOAD
    assert illuminant_cct(23) == illuminant_cct("d50") == 5003.0


@pytest.mark.parametrize(
    "changes",
    [
        {"forward_matrix_2": None},
        {"forward_matrix_1": None},
        {"color_matrix_2": None, "calibration_illuminant_2": None, "forward_matrix_1": None},
    ],
)
def test_incomplete_forward_matrix_pair_is_rejected(changes: dict) -> None:
    with pytest.raises(ScientificRawError) as exc_info:
        compute_camera_to_xyz_d50_matrix(
            _profile(**changes), camera_neutral=(0.45, 1.0, 0.8)
        )
    assert exc_info.value.code == ErrorCode.INCOMPLETE_PROFILE_PAYLOAD
