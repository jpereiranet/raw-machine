"""Checks for the experimental CFA LCA adapter, not production validation."""

import numpy as np
import pytest

from scientific_raw.core import (
    Domain,
    Geometry,
    ImageBuffer,
    Layout,
    ProcessingContext,
    ScientificRawError,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.core.buffers import MaskSet
from scientific_raw.export.validity import invalidity_summary
from scientific_raw.optics.lca_adapter import analyze_lca
from scientific_raw.optics.lca_engine import Geometry as LcaGeometry
from scientific_raw.optics.lca_engine import fit_lca, manual_profile
from scientific_raw.optics.lca_engine.synthetic import edge_scene
from scientific_raw.optics.lca_operator import LcaCfaOperator
from scientific_raw.reconstruction.demosaicing.operators import _propagate_fullres_masks
from scientific_raw.workflows import build_default_registry


@pytest.mark.parametrize("pattern", ["RGGB", "BGGR", "GRBG", "GBRG"])
def test_flat_scene_keeps_data_and_mask(pattern: str) -> None:
    data = np.full((64, 64), 0.25, dtype=np.float64)
    data[2, 2] = -0.2
    invalid = np.zeros(data.shape, dtype=bool)
    invalid[3, 3] = True
    descriptor = SignalDescriptor(
        domain=Domain.NORMALIZED_LINEAR_CFA,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=Geometry(visible_size=(64, 64)),
        dtype="float64",
    )
    buffer = ImageBuffer(data, descriptor, MaskSet(invalid=invalid))
    out, result = analyze_lca(buffer, pattern)
    assert not result.applied
    assert result.status == "INSUFFICIENT_FEATURES"
    np.testing.assert_array_equal(out.data, data)
    np.testing.assert_array_equal(out.masks.invalid, invalid)


def test_operator_profile_propagates_support_and_leaves_green_unchanged() -> None:
    data = np.arange(64 * 64, dtype=np.float64).reshape(64, 64) / 4096
    descriptor = SignalDescriptor(
        domain=Domain.NORMALIZED_LINEAR_CFA,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=Geometry(visible_size=(64, 64)),
        dtype="float64",
    )
    invalid = np.zeros(data.shape, dtype=bool)
    invalid[20, 20] = True
    profile = manual_profile(LcaGeometry(64, 64, "RGGB"), red_xy=(2, 0))
    result = LcaCfaOperator().execute(
        ImageBuffer(data, descriptor, MaskSet(invalid=invalid)),
        {"visible_pattern": "RGGB", "mode": "profile", "profile": profile.to_dict()},
        ProcessingContext(),
    )
    np.testing.assert_array_equal(result.buffer.data[0::2, 1::2], data[0::2, 1::2])
    np.testing.assert_array_equal(result.buffer.data[1::2, 0::2], data[1::2, 0::2])
    assert result.buffer.masks.invalid[20, 18]
    assert result.diagnostics["status"] == "CORRECTION_APPLIED_UNVERIFIED"
    assert result.applied_correction_id == "lateral_chromatic_aberration"


@pytest.mark.parametrize("radius", [1, 2])
def test_demosaicing_marks_neighbours_with_invalid_support(radius: int) -> None:
    invalid = np.zeros((11, 11), dtype=bool)
    invalid[5, 5] = True
    output = _propagate_fullres_masks(
        MaskSet(invalid=invalid), np.zeros((11, 11, 3)), invalid_radius=radius
    )
    expected = np.zeros_like(invalid)
    expected[5 - radius : 6 + radius, 5 - radius : 6 + radius] = True
    np.testing.assert_array_equal(output.invalid, expected)


def test_automatic_operator_detects_synthetic_aberration() -> None:
    frame, profile = edge_scene()
    data = frame.mosaic.astype(np.float64)
    h, w = data.shape
    descriptor = SignalDescriptor(
        domain=Domain.NORMALIZED_LINEAR_CFA,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=Geometry(visible_size=(w, h)),
        dtype="float64",
    )
    result = LcaCfaOperator().execute(
        ImageBuffer(data, descriptor),
        {"visible_pattern": frame.cfa, "mode": "auto", "config": {"max_rois": 70}},
        ProcessingContext(),
    )
    assert result.diagnostics["status"] == "CORRECTION_APPLIED"
    estimated = result.diagnostics["profile"]
    assert abs(sum(estimated["red"]) * profile.radius - 2.0) < 0.30
    assert abs(sum(estimated["blue"]) * profile.radius + 1.5) < 0.30


def test_export_summarizes_invalid_without_mask_file() -> None:
    data = np.zeros((8, 8), dtype=np.float64)
    invalid = np.zeros(data.shape, dtype=bool)
    invalid[1, 2] = True
    descriptor = SignalDescriptor(
        domain=Domain.NORMALIZED_LINEAR_CFA,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=Geometry(visible_size=(8, 8)),
        dtype="float64",
    )
    buffer = ImageBuffer(data, descriptor, MaskSet(invalid=invalid), ("optics.lca_cfa@2.0.0",))
    assert invalidity_summary(buffer) == {
        "invalid_fraction": 1 / 64,
        "invalid_mask_exported": False,
    }


def test_jpeg_export_records_invalidity_without_writing_mask(tmp_path) -> None:
    from scientific_raw.export.jpeg import export_derived_jpeg

    data = np.full((8, 8, 3), 0.5, dtype=np.float32)
    invalid = np.zeros((8, 8), dtype=bool)
    invalid[1, 2] = True
    desc = SignalDescriptor(
        domain=Domain.WORKING_LINEAR_RGB,
        layout=Layout.RGB,
        channels=("R", "G", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=Geometry(visible_size=(8, 8)),
        dtype="float32",
    )
    buffer = ImageBuffer(data, desc, MaskSet(invalid=invalid), ("optics.lca_cfa@2.0.0",))
    output = tmp_path / "image.jpg"
    metadata = export_derived_jpeg(buffer, output)
    assert output.is_file()
    assert not (tmp_path / "image.jpg.invalid.tif").exists()
    assert metadata["invalid_fraction"] == 1 / 64
    assert metadata["invalid_mask_exported"] is False


def test_registry_rejects_old_models_and_double_correction() -> None:
    registry = build_default_registry()
    assert registry.get("optics.lca_cfa").describe().version == "2.0.0"
    with pytest.raises(ScientificRawError):
        registry.get("optics.lca_rgb")
    with pytest.raises(ScientificRawError):
        registry.get("optics.lca_cfa", "1.0.0")
    data = np.ones((8, 8), dtype=np.float64)
    descriptor = SignalDescriptor(
        domain=Domain.NORMALIZED_LINEAR_CFA,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=Geometry(visible_size=(8, 8)),
        dtype="float64",
    )
    context = ProcessingContext(applied_corrections=("lateral_chromatic_aberration",))
    with pytest.raises(ScientificRawError, match="DUPLICATE_CORRECTION"):
        registry.get("optics.lca_cfa").execute(
            ImageBuffer(data, descriptor), {"visible_pattern": "RGGB"}, context
        )


def test_many_central_edges_do_not_imply_global_coverage() -> None:
    geometry = LcaGeometry(1000, 1000, "RGGB")
    observations = [
        {
            "accepted": True,
            "x": 510 + i,
            "y": 510 + i % 4,
            "normal": [1.0, 0.0],
            "profiles": {"G": {"mu": 0.0}},
        }
        for i in range(30)
    ]
    estimate = fit_lca(observations, geometry)
    assert estimate.status == "INSUFFICIENT_COVERAGE"
    assert estimate.statistics["accepted"] == 30
    assert estimate.statistics["radial_max"] < 0.65
    assert estimate.profile is None


def test_low_radial_coverage_fits_linear_model_with_warning_and_holdout() -> None:
    geometry = LcaGeometry(1000, 1000, "RGGB")
    center = np.array(geometry.center)
    radius = np.hypot(*center)
    observations = []
    for angle in np.linspace(0, 2 * np.pi, 40, endpoint=False):
        normal = np.array([np.cos(angle), np.sin(angle)])
        position = center + normal * radius * (0.25 + 0.1 * (1 + np.cos(3 * angle)))
        projection = np.dot((position - center) / radius, normal)
        observations.append(
            {
                "accepted": True,
                "x": float(position[0]),
                "y": float(position[1]),
                "normal": normal.tolist(),
                "profiles": {"G": {"mu": 0.0}},
                "shift": {"R": float(2 * projection), "B": float(-1.5 * projection)},
                "se": {"R": 0.01, "B": 0.01},
            }
        )
    result = fit_lca(observations, geometry)
    assert result.status == "ESTIMATED"
    assert result.statistics["coverage_warnings"] == ["LOW_RADIAL_COVERAGE"]
    assert result.statistics["extrapolation"] is True
    assert result.statistics["holdout_count"] > 0
    assert result.statistics["channels"]["R"]["order"] == 1


def test_preview_demosaics_corrected_cfa_and_restores_original(monkeypatch) -> None:
    from pathlib import Path
    from types import SimpleNamespace

    from scientific_raw.core import RawFrame, SensorMetadata
    from scientific_raw.gui.preview_service import PreviewService
    from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS
    from scientific_raw.reconstruction.demosaicing.algorithms.superpixel import demosaic_superpixel

    synthetic, _ = edge_scene(cfa="GBRG")
    data = synthetic.mosaic.astype(np.float32)
    h, w = data.shape
    desc = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=Geometry(visible_size=(w, h)),
        dtype="float32",
    )
    sensor = SensorMetadata(
        black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
        white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1.0),
    )
    frame = RawFrame(ImageBuffer(data, desc), sensor)
    pattern = BAYER_PATTERNS["GBRG"]
    service = PreviewService()
    monkeypatch.setattr(
        service,
        "_load_frame",
        lambda _: (frame, SimpleNamespace(camera_whitebalance=None), pattern),
    )
    initial = service.render_fast_preview(Path("synthetic.raw"), lca_enabled=False)
    corrected = service.render_fast_preview(Path("synthetic.raw"), lca_enabled=True)
    restored = service.render_fast_preview(Path("synthetic.raw"), lca_enabled=False)
    assert corrected.lca_diagnostics["applied"]
    normalized = service.normalized_cfa(frame, pattern, require_levels=True)
    corrected_cfa, _ = analyze_lca(normalized, pattern)
    expected, _ = demosaic_superpixel(corrected_cfa.data, pattern, dtype="float32")
    np.testing.assert_array_equal(corrected.linear_rgb, expected)
    assert np.max(np.abs(corrected.linear_rgb - initial.linear_rgb)) > 1e-4
    np.testing.assert_array_equal(restored.linear_rgb, initial.linear_rgb)
    np.testing.assert_array_equal(frame.buffer.data, data)
