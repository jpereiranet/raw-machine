"""Numerical tests for H05 DCP evaluator and 15 manifest vectors (DCP-T01..DCP-T10)."""

import copy
from pathlib import Path

import numpy as np
import pytest

from scientific_raw.calibration import (
    ManifestProfileAdapter,
    decode_embedded_dcp_bytes,
    load_manifest_json,
)
from scientific_raw.color import (
    BinaryDcpAdapter,
    DcpTransformOperator,
    EvaluatorContext,
    ProfileDefinition,
    compute_camera_neutral,
    compute_camera_to_xyz_d50_matrix,
    evaluate_camera_rgb_to_xyz_d50,
)
from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    ErrorCode,
    ImageBuffer,
    Layout,
    ProcessingContext,
    ScientificRawError,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.provenance import ProcessingRecipe, RecipeExecutor, RecipeStep
from scientific_raw.registry import OperatorRegistry

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
)


def test_dcp_t01_t10_seven_color_vectors_and_source_equivalence() -> None:
    manifest, _ = load_manifest_json(FIXTURE_PATH)
    profile_manifest = ManifestProfileAdapter.from_manifest(manifest)
    assert profile_manifest.binary_integrity == "verified"
    assert profile_manifest.semantic_equivalence == "verified"

    # Also test JSON-only (without embedded binary) and binary-only (BinaryDcpAdapter)
    manifest_no_bin = copy.deepcopy(manifest)
    manifest_no_bin["profile"].pop("embedded_dcp_base64", None)
    manifest_no_bin["profile"]["storage"] = "external"
    profile_json_only = ManifestProfileAdapter.from_manifest(manifest_no_bin)
    assert profile_json_only.binary_integrity == "not_checked"

    dcp_bytes = decode_embedded_dcp_bytes(manifest)
    assert dcp_bytes is not None
    profile_bin_only = BinaryDcpAdapter.to_profile_definition(
        dcp_bytes,
        evaluator_context=profile_manifest.evaluator_context,
        camera_neutral=profile_manifest.effective_camera_neutral,
    )

    mat_manifest = compute_camera_to_xyz_d50_matrix(profile_manifest, mode="evaluator_reproduction")
    mat_json_only = compute_camera_to_xyz_d50_matrix(
        profile_json_only, mode="evaluator_reproduction"
    )
    mat_bin_only = compute_camera_to_xyz_d50_matrix(profile_bin_only, mode="evaluator_reproduction")
    np.testing.assert_allclose(mat_manifest, mat_json_only, atol=1e-15)
    np.testing.assert_allclose(mat_manifest, mat_bin_only, atol=1e-15)

    tv = next(t for t in manifest["test_vectors"] if t["level"] == "camera_rgb_to_xyz")
    assert len(tv["cases"]) == 7

    for case in tv["cases"]:
        rgb = np.asarray(case["input_camera_rgb"], dtype=np.float64)
        expected = np.asarray(case["expected_xyz_d50"], dtype=np.float64)
        xyz64 = evaluate_camera_rgb_to_xyz_d50(rgb, mat_manifest, dtype="float64")
        assert np.max(np.abs(xyz64 - expected)) <= 1e-9

        xyz32 = evaluate_camera_rgb_to_xyz_d50(rgb, mat_manifest, dtype="float32")
        assert np.max(np.abs(xyz32.astype(np.float64) - expected)) <= 2e-6


def test_dcp_t02_five_gain_vectors_reproduced_without_auto_authorization() -> None:
    manifest, _ = load_manifest_json(FIXTURE_PATH)
    tv = next(t for t in manifest["test_vectors"] if t["level"] == "xyz_to_corrected_xyz")
    assert len(tv["cases"]) == 5
    gain = float(manifest["exposure_normalization"]["gain"])

    for case in tv["cases"]:
        xyz_in = np.asarray(case["input_xyz_d50"], dtype=np.float64)
        expected = np.asarray(case["expected_xyz_d50"], dtype=np.float64)
        actual = xyz_in * gain
        assert np.max(np.abs(actual - expected)) <= 1e-9


def test_dcp_t04_fallback_without_forward_matrix_and_non_identity_ab_cc() -> None:
    cm1 = ((0.6, -0.1, -0.05), (-0.4, 1.0, 0.2), (-0.08, 0.15, 0.6))
    ab = ((1.05, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 0.95))
    cc = ((1.0, 0.02, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.01))
    w_src = (0.9504559, 1.0, 1.0890578)
    ctx = EvaluatorContext(
        analog_balance=ab,
        camera_calibration=cc,
        source_white_xyz=w_src,
    )
    prof = ProfileDefinition(color_matrix_1=cm1, forward_matrix_1=None, evaluator_context=ctx)
    mat = compute_camera_to_xyz_d50_matrix(prof, mode="colorimetric")
    neutral = compute_camera_neutral(
        np.asarray(cm1),
        w_src,
        analog_balance=np.asarray(ab),
        camera_calibration=np.asarray(cc),
    )
    xyz = evaluate_camera_rgb_to_xyz_d50(neutral, mat)
    # Neutral adapted to D50 should land close to D50_WHITE_XYZ
    np.testing.assert_allclose(xyz, [0.9642, 1.0, 0.8249], atol=1e-6)


def test_dcp_t08_singular_matrix_and_non_positive_neutral_rejected() -> None:
    singular_cm = ((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    prof = ProfileDefinition(
        color_matrix_1=singular_cm,
        evaluator_context=EvaluatorContext(source_white_xyz=(0.95, 1.0, 1.08)),
    )
    with pytest.raises(ScientificRawError) as exc_sing:
        compute_camera_to_xyz_d50_matrix(prof)
    assert exc_sing.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN

    manifest, _ = load_manifest_json(FIXTURE_PATH)
    prof_good = ManifestProfileAdapter.from_manifest(manifest)
    with pytest.raises(ScientificRawError) as exc_neg:
        compute_camera_to_xyz_d50_matrix(prof_good, camera_neutral=(0.4, 0.0, 0.5))
    assert exc_neg.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN


def test_dcp_operator_recipe_and_duplicate_wb_rejection() -> None:
    manifest, _ = load_manifest_json(FIXTURE_PATH)
    profile = ManifestProfileAdapter.from_manifest(manifest)
    registry = OperatorRegistry()
    registry.register(DcpTransformOperator())
    executor = RecipeExecutor(registry)

    rgb = np.array([[[0.3276138638929202, 0.6823822422777053, 0.6147132165826785]]])
    desc = SignalDescriptor(
        domain=Domain.LINEAR_CAMERA_RGB,
        layout=Layout.LINEAR_RGB,
        channels=("R", "G", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RECONSTRUCTED,
        dtype="float64",
    )
    buf = ImageBuffer(data=rgb, descriptor=desc)
    recipe = ProcessingRecipe(
        steps=(
            RecipeStep(
                id="dcp",
                operator="color.dcp_transform",
                params={"profile": profile, "mode": "colorimetric"},
            ),
        )
    )
    out_buf, report = executor.execute(recipe, buf, ProcessingContext())
    assert out_buf.descriptor.domain == Domain.XYZ_D50
    assert out_buf.descriptor.white_balance_state == WhiteBalanceState.D50_ADAPTED
    assert report.applied_corrections == ("dcp_characterization",)
    np.testing.assert_allclose(
        out_buf.data[0, 0],
        [0.8699905998456902, 0.9088965476275371, 0.6958880268985755],
        atol=1e-9,
    )

    # Already-balanced RGB must be rejected to prevent double WB (CAL-006)
    balanced_buf = ImageBuffer(
        data=rgb,
        descriptor=desc.model_copy(
            update={"white_balance_state": WhiteBalanceState.CAMERA_NEUTRAL_APPLIED}
        ),
    )
    with pytest.raises(ScientificRawError) as exc_wb:
        executor.execute(recipe, balanced_buf, ProcessingContext())
    assert exc_wb.value.code == ErrorCode.DUPLICATE_CORRECTION
