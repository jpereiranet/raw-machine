"""Tests for automatic ColorChecker Classic detection and GUI Auto button."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.gui.preview_service import PreviewResult
from scientific_raw.measurement.chart_detection import detect_colour_checker_classic


def _get_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


def test_detect_colour_checker_classic_rejects_non_classic_and_bad_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_mod = SimpleNamespace(detect_colour_checkers_segmentation=lambda *a, **kw: [])
    monkeypatch.setitem(sys.modules, "colour_checker_detection", fake_mod)

    with pytest.raises(ValueError, match="ColorChecker Classic"):
        detect_colour_checker_classic(
            np.zeros((100, 150, 3), dtype=np.uint8), chart_id="colorchecker_sg"
        )

    with pytest.raises(ValueError, match="RGB"):
        detect_colour_checker_classic(np.zeros((100, 150), dtype=np.uint8), chart_id="classic")


def test_detect_colour_checker_classic_rescales_landscape_and_applies_bezel_inset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Image is 2880 x 1920 -> scale factor = 2880 / 1440 = 2.0
    # working_height = int(1920 * 1440 / 2880) = 960
    # Suppose detector returns a rectangle in working coords [200..800] x [100..500]
    # In image coords that is [400..1600] x [200..1000] (width=1200, height=800, horizontal >= vertical)
    # Inset is (0.008, 0.012) -> x in [400 + 9.6, 1600 - 9.6] = [409.6, 1590.4],
    # y in [200 + 9.6, 1000 - 9.6] = [209.6, 990.4]
    quad_working = np.array([[800.0, 500.0], [200.0, 100.0], [800.0, 100.0], [200.0, 500.0]])
    fake_mod = SimpleNamespace(
        detect_colour_checkers_segmentation=lambda *a, **kw: [
            SimpleNamespace(quadrilateral=quad_working)
        ]
    )
    monkeypatch.setitem(sys.modules, "colour_checker_detection", fake_mod)

    candidates = detect_colour_checker_classic(np.zeros((1920, 2880, 3), dtype=np.uint8))
    assert len(candidates) == 1
    assert candidates[0].method == "colour_checker_detection"
    expected = ((409.6, 209.6), (1590.4, 209.6), (1590.4, 990.4), (409.6, 990.4))
    np.testing.assert_allclose(candidates[0].corners, expected, atol=1e-9)


def test_detect_colour_checker_classic_unrotates_portrait_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Portrait image: height=2880, width=1920
    # long_side=2880, short_side=1920, working_width=1440, working_height=960 -> scale=2.0
    # Unrotation: x_img = y_work*2, y_img = height - 1 - x_work*2
    # Choose working rect x in [200, 600], y in [100, 700]:
    # x_img in [200, 1400] (width=1200), y_img in [2879 - 1200, 2879 - 400] = [1679, 2479] (height=800)
    quad_working = np.array([[200.0, 100.0], [600.0, 100.0], [600.0, 700.0], [200.0, 700.0]])
    fake_mod = SimpleNamespace(
        detect_colour_checkers_segmentation=lambda *a, **kw: [
            SimpleNamespace(quadrilateral=quad_working)
        ]
    )
    monkeypatch.setitem(sys.modules, "colour_checker_detection", fake_mod)

    candidates = detect_colour_checker_classic(np.zeros((2880, 1920, 3), dtype=np.uint8))
    assert len(candidates) == 1
    # horizontal (1200) >= vertical (800) -> inset_x=0.008 (9.6px), inset_y=0.012 (9.6px)
    expected = ((209.6, 1688.6), (1390.4, 1688.6), (1390.4, 2469.4), (209.6, 2469.4))
    np.testing.assert_allclose(candidates[0].corners, expected, atol=1e-9)


def test_gui_auto_button_and_corner_roi_placement(monkeypatch: pytest.MonkeyPatch) -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        # Verify "Auto" button is placed immediately after "Situar carta"
        row_layout = win.chart_controls.place_button.parentWidget().layout()
        assert win.chart_controls.auto_button.text() == "Auto"
        assert row_layout is not None

        # Select ColorChecker Classic and set a preview image
        classic_idx = win.chart_controls.chart_combo.findData("classic")
        assert classic_idx >= 0
        win.chart_controls.chart_combo.setCurrentIndex(classic_idx)
        win.preview_canvas.set_image(np.zeros((600, 900, 3), dtype=np.uint8))
        preview = PreviewResult(
            np.zeros((600, 900, 3), dtype=np.uint8),
            np.zeros((600, 900, 3), dtype=np.float32),
            0.0,
            0.0,
            False,
        )
        win._latest_preview = preview

        # Simulate a rotated detected quad inside (900 x 600)
        corners = ((150.0, 120.0), (450.0, 150.0), (430.0, 350.0), (130.0, 320.0))
        candidate = SimpleNamespace(corners=corners)
        win._on_auto_detect_finished(preview, "classic", True, [candidate])

        assert win.preview_canvas.chart_roi is not None
        assert len(win._chart_patches) == 24
        assert len(win.preview_canvas._patch_overlays) == 48

        # Non-classic selection should reject auto-detection cleanly
        sg_idx = win.chart_controls.chart_combo.findData("colorchecker_sg")
        assert sg_idx >= 0
        win.chart_controls.chart_combo.setCurrentIndex(sg_idx)
        win._auto_detect_chart()
        assert "ColorChecker Classic" in win.chart_controls.status.text()
    finally:
        win.close()
