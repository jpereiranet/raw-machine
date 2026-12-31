"""End-to-end integration tests for H07 (develop pipeline, TIFF export, tone auth, CLI)."""

import json
from pathlib import Path

import numpy as np
import pytest
import tifffile

from scientific_raw.cli import main as cli_main
from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    ErrorCode,
    Geometry,
    ImageBuffer,
    Layout,
    ProcessingContext,
    RawFrame,
    ScientificRawError,
    SensorMetadata,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer
from scientific_raw.tone import ExposureGainOperator
from scientific_raw.workflows import develop_frame_service

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
)


def _synthetic_d90_raw_frame() -> RawFrame:
    pattern = BAYER_PATTERNS["GBRG"]
    # Build a synthetic uniform camera RGB patch matching a known D90 vector:
    # RGB = [0.3276138638929202, 0.6823822422777053, 0.6147132165826785]
    # Multiply by 3827.0 to get DN values (black=0, white=3827)
    gt_rgb = np.zeros((16, 16, 3), dtype=np.float64)
    gt_rgb[..., 0] = 0.3276138638929202 * 3827.0
    gt_rgb[..., 1] = 0.6823822422777053 * 3827.0
    gt_rgb[..., 2] = 0.6147132165826785 * 3827.0
    cfa_dn = remosaic_rgb_to_bayer(gt_rgb, pattern)

    desc = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(16, 16)),
        dtype="float64",
    )
    buf = ImageBuffer(data=cfa_dn, descriptor=desc)
    sensor = SensorMetadata(
        camera_model="NIKON CORPORATION NIKON D90",
        cfa_pattern="GBRG",
        cfa_planes=("R", "G1", "G2", "B"),
        black_level_per_plane={"R": 0.0, "G1": 0.0, "G2": 0.0, "B": 0.0},
        white_level_per_plane={"R": 3827.0, "G1": 3827.0, "G2": 3827.0, "B": 3827.0},
    )
    return RawFrame(
        buffer=buf,
        sensor=sensor,
        source_sha256="acd70bbbabd0b109c03e01603058969f164ae962196af606d1867ce66dcb8053",
    )


def test_lca_pipeline_reports_automatic_result_without_mask_file(tmp_path: Path) -> None:
    from scientific_raw.optics.lca_engine.synthetic import edge_scene

    synthetic, _ = edge_scene(cfa="GBRG")
    h, w = synthetic.mosaic.shape
    original = _synthetic_d90_raw_frame()
    descriptor = original.buffer.descriptor.model_copy(
        update={"geometry": Geometry(visible_size=(w, h))}
    )
    data = synthetic.mosaic.astype(np.float64) * 3827.0
    frame = RawFrame(
        ImageBuffer(data, descriptor), original.sensor, source_sha256=original.source_sha256
    )
    path = tmp_path / "lca.tif"
    out, report, _ = develop_frame_service(
        frame,
        "GBRG",
        output_path=path,
        manifest_path=FIXTURE_PATH,
        demosaicing="malvar2004",
        lca_enabled=True,
    )
    step = next(s for s in report.steps if s.operator_id == "optics.lca_cfa")
    assert step.version == "2.0.0"
    assert step.diagnostics["status"] == "CORRECTION_APPLIED"
    assert not (tmp_path / "lca.tif.invalid.tif").exists()
    assert out.masks is not None and out.masks.invalid is not None
    with tifffile.TiffFile(path) as image:
        metadata = json.loads(image.pages[0].description)
    assert metadata["invalid_fraction"] == pytest.approx(out.masks.invalid_fraction())
    assert metadata["invalid_mask_exported"] is False
    assert any("spatial mask" in warning for warning in report.warnings)


def test_lca_rejects_unverified_demosaicing(tmp_path: Path) -> None:
    with pytest.raises(ScientificRawError, match="LCA requires bilinear or Malvar"):
        develop_frame_service(
            _synthetic_d90_raw_frame(),
            "GBRG",
            output_path=tmp_path / "no.tif",
            manifest_path=FIXTURE_PATH,
            demosaicing="menon2007",
            lca_enabled=True,
        )
    assert not (tmp_path / "no.tif").exists()


def test_lca_profile_options_apply_explicit_profile(tmp_path: Path) -> None:
    from scientific_raw.optics.lca_engine import Geometry as LcaGeometry
    from scientific_raw.optics.lca_engine import manual_profile

    profile = manual_profile(LcaGeometry(16, 16, "GBRG"), red_xy=(2.0, 0.0))
    path = tmp_path / "manual.tif"
    _, report, _ = develop_frame_service(
        _synthetic_d90_raw_frame(),
        "GBRG",
        output_path=path,
        manifest_path=FIXTURE_PATH,
        demosaicing="malvar2004",
        lca_enabled=True,
        lca_options={"mode": "profile", "profile": profile.to_dict()},
    )
    step = next(s for s in report.steps if s.operator_id == "optics.lca_cfa")
    assert step.diagnostics["status"] == "CORRECTION_APPLIED_UNVERIFIED"
    assert not (tmp_path / "manual.tif.invalid.tif").exists()


def test_h07_end_to_end_develop_float32_and_uint16_tiff(tmp_path: Path) -> None:
    frame = _synthetic_d90_raw_frame()
    out_f32 = tmp_path / "master_f32.tiff"

    out_buf, report, resolution = develop_frame_service(
        frame,
        "GBRG",
        output_path=out_f32,
        manifest_path=FIXTURE_PATH,
        demosaicing="malvar2004",
        encoding="float32",
        mode="strict",
    )

    assert resolution.binary_integrity == "verified"
    assert report.status == "success"
    assert [s.operator_id for s in report.steps] == [
        "raw.linearize_table",
        "raw.subtract_black",
        "raw.normalize_per_plane",
        "reconstruction.malvar2004",
        "color.dcp_transform",
        "export.tiff",
    ]
    assert out_f32.is_file()

    tiff_arr = tifffile.imread(str(out_f32))
    assert tiff_arr.dtype == np.float32
    assert tiff_arr.shape == (16, 16, 3)
    expected_xyz = np.array([0.8699905998456902, 0.9088965476275371, 0.6958880268985755])
    np.testing.assert_allclose(tiff_arr[8, 8], expected_xyz, atol=1e-6)

    with tifffile.TiffFile(str(out_f32)) as tf:
        desc_meta = json.loads(tf.pages[0].description)
        assert desc_meta["domain"] == "XYZ_D50"
        assert desc_meta["encoding"] == "float32"

    # Also verify uint16 export records quantization & clipping explicitly
    out_u16 = tmp_path / "master_u16.tiff"
    _, report_u16, _ = develop_frame_service(
        frame,
        "GBRG",
        output_path=out_u16,
        manifest_path=FIXTURE_PATH,
        demosaicing="superpixel",
        encoding="uint16",
        mode="strict",
    )
    u16_arr = tifffile.imread(str(out_u16))
    assert u16_arr.dtype == np.uint16
    assert u16_arr.shape == (8, 8, 3)
    assert report_u16.steps[-1].diagnostics["encoding"] == "uint16"


def test_exposure_gain_blocked_without_authorization() -> None:
    op = ExposureGainOperator()
    xyz = np.ones((2, 2, 3), dtype=np.float64) * 0.5
    desc = SignalDescriptor(
        domain=Domain.XYZ_D50,
        layout=Layout.XYZ,
        channels=("X", "Y", "Z"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.D50_ADAPTED,
        dtype="float64",
    )
    buf = ImageBuffer(data=xyz, descriptor=desc)
    with pytest.raises(ScientificRawError) as exc_info:
        op.execute(buf, {"gain": 1.0224483329457223}, ProcessingContext())
    assert exc_info.value.code == ErrorCode.CORRECTION_NOT_AUTHORIZED


def test_cli_validate_and_inspect_missing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc_val = cli_main(["validate", "--manifest", str(FIXTURE_PATH)])
    assert rc_val == 0
    out = json.loads(capsys.readouterr().out)
    assert out["manifest_id"] == "cm-7d6702a85449"
    assert out["binary_integrity"] == "verified"

    rc_err = cli_main(["inspect", str(tmp_path / "nonexistent.NEF")])
    assert rc_err == 2
    err = json.loads(capsys.readouterr().err)
    assert err["error"] == "UNSUPPORTED_INPUT"


def test_develop_turns_the_output_as_the_capture_says(tmp_path: Path) -> None:
    from scientific_raw.core.framing import SENSOR_FRAMING

    original = _synthetic_d90_raw_frame()
    # A marked, non square capture taken with the camera turned (LibRaw flip 6).
    data = original.buffer.data[:12].copy()
    data[:4, :4] *= 0.5
    descriptor = original.buffer.descriptor.model_copy(
        update={"geometry": Geometry(visible_size=(16, 12), orientation=6)}
    )
    frame = RawFrame(
        ImageBuffer(data, descriptor), original.sensor, source_sha256=original.source_sha256
    )
    options = {"manifest_path": FIXTURE_PATH, "demosaicing": "bilinear", "mode": "strict"}
    sensor, sensor_report, _ = develop_frame_service(
        frame, "GBRG", output_path=tmp_path / "sensor.tif", framing=SENSOR_FRAMING, **options
    )
    turned, report, _ = develop_frame_service(
        frame, "GBRG", output_path=tmp_path / "turned.tif", **options
    )
    assert turned.data.shape == (16, 12, 3)
    np.testing.assert_array_equal(turned.data, np.rot90(sensor.data, -1))
    np.testing.assert_array_equal(
        tifffile.imread(tmp_path / "turned.tif"),
        np.rot90(tifffile.imread(tmp_path / "sensor.tif"), -1),
    )
    assert [s.operator_id for s in report.steps][-2:] == ["geometry.framing", "export.tiff"]
    assert "geometry.framing" not in [s.operator_id for s in sensor_report.steps]
