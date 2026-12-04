"""Numerical and synthetic tests for H03 radiometry (RAW-T01..RAW-T05)."""

import json
from pathlib import Path

import numpy as np
import pytest

from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    ErrorCode,
    Geometry,
    ImageBuffer,
    Layout,
    ProcessingContext,
    ScientificRawError,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.provenance import ProcessingRecipe, RecipeExecutor, RecipeStep
from scientific_raw.radiometry import (
    LinearizeTableOperator,
    NormalizePerPlaneOperator,
    SubtractBlackOperator,
    apply_linearization_lut,
    compute_raw_domain_id,
    normalize_cfa_dng_per_plane,
    normalize_raw_vector_4plane,
)
from scientific_raw.registry import OperatorRegistry

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
)


def test_raw_t01_manifest_vectors_float64_and_float32() -> None:
    manifest = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    tv = next(t for t in manifest["test_vectors"] if t["level"] == "raw_to_canonical")
    atol_f64 = float(tv["tolerance_abs"])
    black = tv["black_level_dn"]
    white = [b + d for b, d in zip(black, tv["denominator_dn"], strict=True)]

    for case in tv["cases"]:
        out64, sat = normalize_raw_vector_4plane(
            case["input_decoded_cfa_dn"], black, white, dtype="float64"
        )
        expected = np.asarray(case["expected_linear_cfa_normalized"], dtype=np.float64)
        assert np.max(np.abs(out64 - expected)) <= atol_f64
        assert list(sat) == case["expected_saturated"]

        out32, _ = normalize_raw_vector_4plane(
            case["input_decoded_cfa_dn"], black, white, dtype="float32"
        )
        assert np.max(np.abs(out32.astype(np.float64) - expected)) <= 1e-6


def test_raw_domain_id_matches_manifest() -> None:
    manifest = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    computed = compute_raw_domain_id(
        source_kind="RAW",
        channel_layout="CFA",
        normalization_type="common_denominator",
        radiometric_mode="NORMALIZED_LINEAR",
    )
    assert computed == manifest["raw_domain"]["id"]


def test_raw_t02_saturation_exact_and_above_with_nonzero_black() -> None:
    vis = (("R", "G1"), ("G2", "B"))
    dn = np.array([[16383, 16001], [15999, 510]], dtype=np.uint16)
    black = {"R": 512.0, "G1": 514.0, "G2": 514.0, "B": 520.0}
    white = {"R": 16383.0, "G1": 16000.0, "G2": 16000.0, "B": 15800.0}

    norm, masks, info = normalize_cfa_dng_per_plane(dn, vis, black, white)
    assert info["normalization_type"] == "per_plane_denominator"
    assert info["common_denominator_dn"] is None
    assert masks.saturated is not None
    assert masks.saturated.tolist() == [[True, True], [False, False]]
    assert masks.negative is not None
    assert masks.negative.tolist() == [[False, False], [False, True]]
    assert norm[1, 1] == pytest.approx(-10.0 / (15800.0 - 520.0), abs=1e-12)


def test_raw_t04_lut_and_no_negative_indexing_or_double_linearization() -> None:
    lut = np.array([0.0, 10.0, 20.0, 30.0], dtype=np.float64)
    good = np.array([[0, 2], [3, 99]], dtype=np.int32)
    out = apply_linearization_lut(good, lut)
    assert out.tolist() == [[0.0, 20.0], [30.0, 30.0]]

    neg = np.array([[0, -1]], dtype=np.int32)
    with pytest.raises(ScientificRawError) as exc_neg:
        apply_linearization_lut(neg, lut)
    assert exc_neg.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN


def test_raw_t05_spatial_black_deltas_and_full_radiometry_recipe() -> None:
    vis = (("G1", "B"), ("R", "G2"))
    # Odd shape (3, 5) with spatial deltas
    dn = np.full((3, 5), 4479.75, dtype=np.float64)
    black = {"R": 512.0, "G1": 514.0, "G2": 514.0, "B": 520.0}
    white = {"R": 16383.0, "G1": 16000.0, "G2": 16000.0, "B": 15800.0}
    delta_h = np.array([0.0, 2.0, 0.0, 4.0, 0.0], dtype=np.float64)
    delta_v = np.array([0.0, 1.0, 0.0], dtype=np.float64)

    norm, _, info = normalize_cfa_dng_per_plane(
        dn, vis, black, white, delta_h=delta_h, delta_v=delta_v
    )
    # R appears at (1, 0), (1, 2), (1, 4): delta_v[1]=1, delta_h=0 -> b_max(R) = 513
    assert info["b_max_per_plane"]["R"] == 513.0
    # G1 appears at (0, 0), (0, 2), (0, 4), (2, 0), (2, 2), (2, 4) -> delta_h=0, delta_v=0 -> 514
    assert info["b_max_per_plane"]["G1"] == 514.0
    # B appears at (0, 1), (0, 3), (2, 1), (2, 3) -> max delta_h=4 -> b_max(B) = 524
    assert info["b_max_per_plane"]["B"] == 524.0
    assert norm.shape == (3, 5)

    # Full H03 RecipeExecutor pipeline
    registry = OperatorRegistry()
    registry.register(LinearizeTableOperator())
    registry.register(SubtractBlackOperator())
    registry.register(NormalizePerPlaneOperator())
    executor = RecipeExecutor(registry)

    raw_desc = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(5, 3)),
        dtype="float64",
    )
    raw_buf = ImageBuffer(data=dn, descriptor=raw_desc)
    recipe = ProcessingRecipe(
        steps=(
            RecipeStep(
                id="lin",
                operator="raw.linearize_table",
                params={"already_linear": True},
            ),
            RecipeStep(
                id="blk",
                operator="raw.subtract_black",
                params={
                    "visible_pattern": vis,
                    "black_per_plane": black,
                    "white_per_plane": white,
                },
            ),
            RecipeStep(
                id="norm",
                operator="raw.normalize_per_plane",
                params={
                    "visible_pattern": vis,
                    "white_per_plane": white,
                    "b_max_per_plane": black,
                },
            ),
        )
    )
    out_buf, report = executor.execute(recipe, raw_buf, ProcessingContext())
    assert out_buf.descriptor.domain == Domain.NORMALIZED_LINEAR_CFA
    assert out_buf.descriptor.normalization_id is not None
    assert report.applied_corrections == (
        "linearization_lut",
        "black_subtraction",
        "radiometric_normalization",
    )
