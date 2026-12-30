"""Numerical and integration tests for XYZ_D50 -> sRGB/ProPhoto and --wb modes."""

from pathlib import Path

import numpy as np
import pytest
import tifffile

from scientific_raw.color import D50_WHITE_XYZ, xyz_d50_to_working_rgb
from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    Geometry,
    ImageBuffer,
    Layout,
    RawFrame,
    SensorMetadata,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer
from scientific_raw.workflows import develop_frame_service

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
)


def test_explicit_neutral_is_used_once_and_recorded(tmp_path: Path) -> None:
    pattern = BAYER_PATTERNS["GBRG"]
    cfa = np.full((12, 12), 1500.0, dtype=np.float64)
    frame = RawFrame(
        buffer=ImageBuffer(
            data=cfa,
            descriptor=SignalDescriptor(
                domain=Domain.DECODED_CFA_DN,
                layout=Layout.BAYER,
                channels=("R", "G1", "G2", "B"),
                unit="DN",
                encoding="raw_native",
                white_balance_state=WhiteBalanceState.UNBALANCED,
                coordinate_system=CoordinateSystem.RAW_VISIBLE,
                geometry=Geometry(visible_size=(12, 12)),
                dtype="float64",
            ),
        ),
        sensor=SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="GBRG",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 3827.0),
        ),
        source_sha256="acd70bbbabd0b109c03e01603058969f164ae962196af606d1867ce66dcb8053",
    )
    path = tmp_path / "out.tif"
    first, report1, _ = develop_frame_service(
        frame,
        pattern,
        output_path=path,
        manifest_path=FIXTURE_PATH,
        mode="standard",
        wb_mode="camera",
        camera_neutral_override=(0.8, 1.0, 1.2),
    )
    second, report2, _ = develop_frame_service(
        frame,
        pattern,
        output_path=path,
        manifest_path=FIXTURE_PATH,
        mode="standard",
        wb_mode="camera",
        camera_neutral_override=(1.0, 1.0, 1.0),
    )
    assert not np.allclose(first.data, second.data)
    assert report1.recipe_sha256 != report2.recipe_sha256
    dcp = next(step for step in report1.steps if step.operator_id == "color.dcp_transform")
    assert dcp.resolved_params["camera_neutral"] == [0.8, 1.0, 1.2]
    _, report_menon, _ = develop_frame_service(
        frame,
        pattern,
        output_path=path,
        manifest_path=FIXTURE_PATH,
        mode="standard",
        demosaicing="menon2007",
        demosaicing_params={"refining": False},
    )
    step_menon = next(s for s in report_menon.steps if s.operator_id == "reconstruction.menon2007")
    assert step_menon.diagnostics["refining"] is False
    evidence = {
        "wb": {
            "capture_sha256": frame.source_sha256,
            "manifest_sha256": report1.manifest_sha256,
            "profile_sha256": report1.profile_sha256,
            "neutral": [0.8, 1.0, 1.2],
        }
    }
    _, report_ev, _ = develop_frame_service(
        frame,
        pattern,
        output_path=path,
        manifest_path=FIXTURE_PATH,
        mode="standard",
        camera_neutral_override=(0.8, 1.0, 1.2),
        chart_evidence=evidence,
    )
    assert report_ev.chart_calibration == evidence
    evidence["wb"]["capture_sha256"] = "different-capture"
    with pytest.raises(ScientificRawError, match="capture changed"):
        develop_frame_service(
            frame,
            pattern,
            output_path=path,
            manifest_path=FIXTURE_PATH,
            mode="standard",
            camera_neutral_override=(0.8, 1.0, 1.2),
            chart_evidence=evidence,
        )
    nodes = ((0.1, 0.2, 0.5), (0.2, 0.4, 1.0))
    toned, report3, _ = develop_frame_service(
        frame,
        pattern,
        output_path=path,
        manifest_path=FIXTURE_PATH,
        mode="standard",
        camera_neutral_override=(0.8, 1.0, 1.2),
        chart_tone_nodes=nodes,
    )
    np.testing.assert_allclose(toned.data, first.data * 2, atol=1e-12)
    step = next(s for s in report3.steps if s.operator_id == "tone.chart_curve")
    assert step.resolved_params["extrapolation"] == "proportional_endpoints"
    assert report1.recipe_sha256 != report3.recipe_sha256
    tone_evidence = {
        "tone": {
            "capture_sha256": frame.source_sha256,
            "manifest_sha256": report3.manifest_sha256,
            "profile_sha256": report3.profile_sha256,
            "nodes": [list(nodes[0]), list(nodes[1])],
        }
    }
    _, recorded, _ = develop_frame_service(
        frame,
        pattern,
        output_path=path,
        manifest_path=FIXTURE_PATH,
        mode="standard",
        chart_tone_nodes=nodes,
        chart_evidence=tone_evidence,
    )
    assert recorded.chart_calibration == tone_evidence
    tone_evidence["tone"]["nodes"][1][0] = 123.0
    with pytest.raises(ScientificRawError, match="curve does not match"):
        develop_frame_service(
            frame,
            pattern,
            output_path=path,
            manifest_path=FIXTURE_PATH,
            mode="standard",
            chart_tone_nodes=nodes,
            chart_evidence=tone_evidence,
        )
    _, report4, _ = develop_frame_service(
        frame,
        pattern,
        output_path=path,
        manifest_path=FIXTURE_PATH,
        mode="standard",
        chart_tone_nodes=nodes,
    )
    assert any(step.operator_id == "tone.chart_curve" for step in report4.steps)
    gain_ev = {
        "tone": {
            "capture_sha256": frame.source_sha256,
            "manifest_sha256": report3.manifest_sha256,
            "profile_sha256": report3.profile_sha256,
            "model": "scalar_gain",
            "gain": 2.0,
        }
    }
    gained, report5, _ = develop_frame_service(
        frame,
        pattern,
        output_path=path,
        manifest_path=FIXTURE_PATH,
        mode="standard",
        camera_neutral_override=(0.8, 1.0, 1.2),
        chart_exposure_gain=2.0,
        chart_evidence=gain_ev,
    )
    np.testing.assert_allclose(gained.data, first.data * 2.0, atol=1e-12)
    assert any(step.operator_id == "tone.exposure_gain" for step in report5.steps)
    with pytest.raises(ScientificRawError, match="cannot be combined"):
        develop_frame_service(
            frame,
            pattern,
            output_path=path,
            manifest_path=FIXTURE_PATH,
            mode="standard",
            chart_tone_nodes=nodes,
            chart_exposure_gain=2.0,
        )
    with pytest.raises(ScientificRawError, match="requires standard mode"):
        develop_frame_service(
            frame,
            pattern,
            output_path=path,
            manifest_path=FIXTURE_PATH,
            mode="strict",
            chart_tone_nodes=nodes,
        )


def test_preview_and_final_share_explicit_neutral_on_constant_field(
    tmp_path: Path, monkeypatch
) -> None:
    from types import SimpleNamespace

    from scientific_raw.gui.preview_service import PreviewService

    pattern = BAYER_PATTERNS["GBRG"]
    rgb = np.broadcast_to(np.array([1000.0, 1300.0, 1500.0]), (16, 16, 3)).copy()
    cfa = remosaic_rgb_to_bayer(rgb, pattern)
    frame = RawFrame(
        buffer=ImageBuffer(
            data=cfa,
            descriptor=SignalDescriptor(
                domain=Domain.DECODED_CFA_DN,
                layout=Layout.BAYER,
                channels=("R", "G1", "G2", "B"),
                unit="DN",
                encoding="raw_native",
                white_balance_state=WhiteBalanceState.UNBALANCED,
                coordinate_system=CoordinateSystem.RAW_VISIBLE,
                geometry=Geometry(visible_size=(16, 16)),
                dtype="float64",
            ),
        ),
        sensor=SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="GBRG",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 3827.0),
        ),
        source_sha256="acd70bbbabd0b109c03e01603058969f164ae962196af606d1867ce66dcb8053",
    )
    neutral = (0.8, 1.0, 1.2)
    service = PreviewService()
    monkeypatch.setattr(
        service,
        "_load_frame",
        lambda _: (frame, SimpleNamespace(camera_whitebalance=None), pattern),
    )
    preview = service.render_fast_preview(
        Path("synthetic.raw"), manifest_path=FIXTURE_PATH, camera_neutral_override=neutral
    )
    final, _, _ = develop_frame_service(
        frame,
        pattern,
        output_path=tmp_path / "out.tif",
        manifest_path=FIXTURE_PATH,
        mode="standard",
        demosaicing="bilinear",
        color_space="srgb_linear",
        camera_neutral_override=neutral,
    )
    np.testing.assert_allclose(preview.linear_rgb, final.data[::2, ::2], atol=2e-6, rtol=2e-6)
    nodes = ((0.1, 0.2, 0.5), (0.2, 0.4, 1.0))
    preview_toned = service.render_fast_preview(
        Path("synthetic.raw"),
        manifest_path=FIXTURE_PATH,
        camera_neutral_override=neutral,
        chart_tone_nodes=nodes,
    )
    final_toned, _, _ = develop_frame_service(
        frame,
        pattern,
        output_path=tmp_path / "out.tif",
        manifest_path=FIXTURE_PATH,
        mode="standard",
        demosaicing="bilinear",
        color_space="srgb_linear",
        camera_neutral_override=neutral,
        chart_tone_nodes=nodes,
    )
    np.testing.assert_allclose(
        preview_toned.linear_rgb, final_toned.data[::2, ::2], atol=2e-6, rtol=2e-6
    )


def test_xyz_d50_white_maps_to_equal_rgb_in_srgb_and_prophoto() -> None:
    srgb_lin = xyz_d50_to_working_rgb(D50_WHITE_XYZ, color_space="srgb", apply_srgb_trc=False)
    np.testing.assert_allclose(srgb_lin, [1.0, 1.0, 1.0], atol=1e-4)

    srgb_trc = xyz_d50_to_working_rgb(D50_WHITE_XYZ, color_space="srgb", apply_srgb_trc=True)
    np.testing.assert_allclose(srgb_trc, [1.0, 1.0, 1.0], atol=1e-4)

    prophoto = xyz_d50_to_working_rgb(D50_WHITE_XYZ, color_space="prophoto")
    np.testing.assert_allclose(prophoto, [1.0, 1.0, 1.0], atol=5e-4)


def test_develop_with_wb_measured_and_srgb_linear(tmp_path: Path) -> None:
    # Construct a neutral patch matching manifest white_balance.measured_neutral
    # [0.4782569099056281, 1.0, 0.9082634040674264] scaled by 0.5
    pattern = BAYER_PATTERNS["GBRG"]
    gt = np.zeros((12, 12, 3), dtype=np.float64)
    gt[..., 0] = 0.4782569099056281 * 0.5 * 3827.0
    gt[..., 1] = 1.0 * 0.5 * 3827.0
    gt[..., 2] = 0.9082634040674264 * 0.5 * 3827.0
    cfa_dn = remosaic_rgb_to_bayer(gt, pattern)

    frame = RawFrame(
        buffer=ImageBuffer(
            data=cfa_dn,
            descriptor=SignalDescriptor(
                domain=Domain.DECODED_CFA_DN,
                layout=Layout.BAYER,
                channels=("R", "G1", "G2", "B"),
                unit="DN",
                encoding="raw_native",
                white_balance_state=WhiteBalanceState.UNBALANCED,
                coordinate_system=CoordinateSystem.RAW_VISIBLE,
                geometry=Geometry(visible_size=(12, 12)),
                dtype="float64",
            ),
        ),
        sensor=SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="GBRG",
            black_level_per_plane={"R": 0.0, "G1": 0.0, "G2": 0.0, "B": 0.0},
            white_level_per_plane={"R": 3827.0, "G1": 3827.0, "G2": 3827.0, "B": 3827.0},
        ),
        source_sha256="acd70bbbabd0b109c03e01603058969f164ae962196af606d1867ce66dcb8053",
    )

    out_srgb = tmp_path / "measured_srgb.tiff"
    out_buf, report, _ = develop_frame_service(
        frame,
        pattern,
        output_path=out_srgb,
        manifest_path=FIXTURE_PATH,
        demosaicing="malvar2004",
        encoding="float32",
        wb_mode="measured",
        color_space="srgb_linear",
    )
    assert report.status == "success"
    assert [s.operator_id for s in report.steps][-2:] == [
        "color.xyz_to_working_rgb",
        "export.tiff",
    ]
    arr = tifffile.imread(str(out_srgb))
    center = arr[6, 6]
    # Under measured WB, the measured neutral should have near-equal R, G, B in linear sRGB!
    np.testing.assert_allclose(center / center[1], [1.0, 1.0, 1.0], atol=5e-3)


@pytest.mark.parametrize(
    "color_space",
    [
        "srgb_linear",
        "srgb",
        "adobe_rgb_linear",
        "adobe_rgb",
        "prophoto_linear",
        "prophoto",
    ],
)
def test_profile_develop_converts_to_working_rgb_exactly_once(tmp_path: Path, color_space) -> None:
    pattern = BAYER_PATTERNS["GBRG"]
    planes = ("R", "G1", "G2", "B")
    frame = RawFrame(
        buffer=ImageBuffer(
            data=np.full((12, 12), 1500.0),
            descriptor=SignalDescriptor(
                domain=Domain.DECODED_CFA_DN,
                layout=Layout.BAYER,
                channels=planes,
                unit="DN",
                encoding="raw_native",
                white_balance_state=WhiteBalanceState.UNBALANCED,
                coordinate_system=CoordinateSystem.RAW_VISIBLE,
                geometry=Geometry(visible_size=(12, 12)),
                dtype="float64",
            ),
        ),
        sensor=SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="GBRG",
            black_level_per_plane=dict.fromkeys(planes, 0.0),
            white_level_per_plane=dict.fromkeys(planes, 3827.0),
        ),
        source_sha256="acd70bbbabd0b109c03e01603058969f164ae962196af606d1867ce66dcb8053",
    )
    common = dict(manifest_path=FIXTURE_PATH, mode="standard")
    xyz, _, _ = develop_frame_service(frame, pattern, output_path=tmp_path / "xyz.tif", **common)
    rgb, report, _ = develop_frame_service(
        frame, pattern, output_path=tmp_path / "rgb.tif", color_space=color_space, **common
    )
    assert [s.operator_id for s in report.steps].count("color.xyz_to_working_rgb") == 1
    expected = xyz_d50_to_working_rgb(
        xyz.data,
        color_space=color_space.removesuffix("_linear"),
        apply_trc=not color_space.endswith("_linear"),
    )
    np.testing.assert_allclose(rgb.data, expected, rtol=0, atol=1e-12)


@pytest.mark.parametrize(
    "bad_neutral",
    [
        [0.5, 0.0, 0.8],
        [0.0, 1.0, 0.8],
        [-0.5, 1.0, 0.8],
        [float("nan"), 1.0, 0.8],
        [0.5, float("inf"), 0.8],
        [True, 1.0, 0.8],
        ["0.5", 1.0, 0.8],
    ],
)
def test_resolve_wb_neutral_rejects_invalid_measured_and_camera_values(bad_neutral) -> None:
    from scientific_raw.core.errors import ErrorCode
    from scientific_raw.workflows.pipeline import _resolve_wb_neutral

    with pytest.raises(ScientificRawError) as exc_measured:
        _resolve_wb_neutral(
            "measured",
            manifest={"white_balance": {"measured_neutral": bad_neutral}},
            profile=None,
        )
    assert exc_measured.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN

    with pytest.raises(ScientificRawError) as exc_camera:
        _resolve_wb_neutral(
            "camera",
            manifest=None,
            profile=None,
            camera_whitebalance=tuple(bad_neutral),  # type: ignore[arg-type]
        )
    assert exc_camera.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN
