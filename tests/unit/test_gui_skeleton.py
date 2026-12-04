"""Smoke tests for the Scientific RAW PySide6 + PyQtGraph GUI skeleton."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication, QSplitter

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
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer
from scientific_raw.workflows import develop_frame_service


def _get_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


def test_gui_main_window_instantiates_and_updates_viewport() -> None:
    """Verify main window layout (preview left, accordion right), histogram, and zoom."""
    _get_app()
    win = ScientificRawMainWindow()
    try:
        assert win.accordion is not None
        assert win.preview_canvas is not None
        assert win.histogram is not None
        assert win.zoom_bar is not None

        # Preview panel is on the left (index 0), accordion on the right (index 1)
        splitter = win.centralWidget()
        assert isinstance(splitter, QSplitter)
        assert splitter.indexOf(win.accordion) == 1

        # Verify demosaicing section switches parameter pages cleanly
        idx = win.demosaic_section.algo_combo.findData("mlri")
        assert idx >= 0
        win.demosaic_section.algo_combo.setCurrentIndex(idx)
        assert win.state.params.demosaicing == "mlri"
        assert "radius" in win.state.params.demosaicing_params

        # Verify JPEG export option enables quality and switches away from xyz_d50
        jpeg_idx = win.export_section.format_combo.findData("jpeg")
        assert jpeg_idx >= 0
        win.export_section.format_combo.setCurrentIndex(jpeg_idx)
        assert win.export_section.quality_spin.isEnabled()
        assert not win.export_section.encoding_combo.isEnabled()
        assert win.state.params.color_space == "srgb"

        # Verify synthetic image and binned histogram update
        rgb_u8 = np.zeros((64, 96, 3), dtype=np.uint8)
        lin = np.linspace(0.0, 1.0, 64 * 96 * 3, dtype=np.float32).reshape(64, 96, 3)
        win.preview_canvas.set_image(rgb_u8, reset_zoom=True)
        win.histogram.update_from_rgb(lin, below_zero_fraction=0.0, above_one_fraction=0.0)
        win.zoom_bar.zoom_percent_selected.emit(100.0)
    finally:
        win.close()


def test_adobe_rgb_and_jpeg_export_end_to_end(tmp_path: Path) -> None:
    """Verify AdobeRGB transform and JPEG/TIFF RGB export in develop_frame_service."""
    adobe_white = xyz_d50_to_working_rgb(D50_WHITE_XYZ, color_space="adobe_rgb", apply_trc=True)
    np.testing.assert_allclose(adobe_white, [1.0, 1.0, 1.0], atol=1e-4)

    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    pattern = BAYER_PATTERNS["GBRG"]
    gt = np.full((12, 12, 3), 0.5 * 3827.0, dtype=np.float64)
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

    out_jpg = tmp_path / "out.jpg"
    _, report, _ = develop_frame_service(
        frame,
        pattern,
        output_path=out_jpg,
        manifest_path=fixture,
        color_space="adobe_rgb",
        output_format="jpeg",
        jpeg_quality=92,
    )
    assert report.status == "success"
    assert out_jpg.is_file()
    with Image.open(out_jpg) as img:
        assert img.size == (12, 12)
        assert img.mode == "RGB"
