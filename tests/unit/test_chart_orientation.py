"""Chart orientation (0/90/180/270): patch mapping, ROI footprint, GUI selector and MCP parity."""

from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import McpParameterError
from scientific_raw.measurement.chart_geometry import orient_corners, rotated_chart_regions

GRID = {"kind": "rectangular_grid", "columns": 3, "rows": 2, "inset": 0.1}
CORNERS = ((10.0, 10.0), (100.0, 10.0), (10.0, 70.0))  # origin, horizontal end, vertical end


def _centers(patches):
    return {p.patch_id: tuple(np.round(np.mean(p.polygon, axis=0), 6)) for p in patches}


@pytest.mark.parametrize(
    "orientation, image_corner", [(0, (10, 10)), (90, (100, 10)), (180, (100, 70)), (270, (10, 70))]
)
def test_first_patch_follows_clockwise_rotation(orientation, image_corner):
    patches = rotated_chart_regions(GRID, CORNERS, (100, 120), orientation=orientation)
    first = np.array(_centers(patches)["001"])
    others = [(10, 10), (100, 10), (100, 70), (10, 70)]
    assert min(others, key=lambda c: np.linalg.norm(first - c)) == image_corner
    # The footprint never moves.
    points = np.vstack([p.polygon for p in patches])
    assert points[:, 0].min() > 10 and points[:, 0].max() < 100
    assert points[:, 1].min() > 10 and points[:, 1].max() < 70


def test_half_turn_reverses_patch_positions():
    upright = _centers(rotated_chart_regions(GRID, CORNERS, (100, 120)))
    turned = _centers(rotated_chart_regions(GRID, CORNERS, (100, 120), orientation=180))
    assert turned["001"] == pytest.approx(upright["006"])
    assert turned["002"] == pytest.approx(upright["005"])


def test_invalid_orientation_is_rejected():
    with pytest.raises(ValueError):
        orient_corners(CORNERS, 45)


def _footprint(window):
    size = window.preview_canvas.chart_roi.size()
    return float(size.x()), float(size.y())


def test_gui_selector_reassigns_patches_and_turns_footprint_only_when_needed():
    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    try:
        controls = window.chart_controls
        controls.set_orientation(0)
        window.preview_canvas.set_image(np.zeros((400, 600, 3), np.uint8))
        controls.chart_combo.setCurrentIndex(controls.chart_combo.findData("classic"))
        window._place_chart()
        app.processEvents()
        width, height = _footprint(window)
        assert width > height
        upright = _centers(window._chart_patches)

        controls.set_orientation(180)  # same footprint, reversed patches
        assert _footprint(window) == pytest.approx((width, height))
        assert _centers(window._chart_patches)["001"] == pytest.approx(upright["024"])

        controls.set_orientation(90)  # a wide box no longer fits: it turns about its centre
        assert _footprint(window) == pytest.approx((height, width))
        assert len(window._chart_patches) == 24

        # A footprint already tall (e.g. detected on a vertical chart) is left alone.
        controls.set_orientation(270)
        assert _footprint(window) == pytest.approx((height, width))

        window._place_chart()  # Place honours the selector
        width, height = _footprint(window)
        assert height > width
    finally:
        window.close()


def test_headless_mcp_places_and_rotates():
    controller = ScientificRawAgentController()
    controller._headless_preview = SimpleNamespace(
        display_rgb_u8=np.zeros((400, 600, 3), np.uint8),
        below_zero_fraction=0.0,
        above_one_fraction=0.0,
        wb_applied=False,
        calibrated_rgb=False,
    )
    placed = controller.select_chart_and_place_roi(chart_id="classic")["data"]
    assert placed["patch_count"] == 24 and placed["orientation"] == 0
    upright = _centers(controller._headless_patches)

    turned = controller.select_chart_and_place_roi(orientation=180)["data"]
    assert turned["orientation"] == 180
    assert _centers(controller._headless_patches)["001"] == pytest.approx(upright["024"])
    assert controller.get_chart_regions()["data"]["orientation"] == 180
    assert controller.get_session_overview()["data"]["chart"]["orientation"] == 180

    controller.select_chart_and_place_roi(orientation=90)
    x, y = np.ptp(np.vstack([p.polygon for p in controller._headless_patches]), axis=0)
    assert y > x

    with pytest.raises(McpParameterError):
        controller.select_chart_and_place_roi(orientation=45)
