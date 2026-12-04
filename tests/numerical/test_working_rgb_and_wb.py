"""Numerical and integration tests for XYZ_D50 -> sRGB/ProPhoto and --wb modes."""

from pathlib import Path

import numpy as np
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
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer
from scientific_raw.workflows import develop_frame_service

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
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
