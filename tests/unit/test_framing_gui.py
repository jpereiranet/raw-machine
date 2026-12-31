"""A turned preview still takes and gives sensor coordinates (synthetic data, offscreen Qt)."""

from __future__ import annotations

import os
from types import SimpleNamespace

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

from scientific_raw.core.framing import Framing
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.gui.widgets.preview_canvas import PreviewCanvas
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.measurement.chart_geometry import (
    fit_detected_orientation,
    rotated_chart_regions,
)

WIDTH, HEIGHT = 600, 400
GRID = {"kind": "rectangular_grid", "columns": 3, "rows": 2, "inset": 0.1}


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def canvas(app: QApplication) -> PreviewCanvas:
    widget = PreviewCanvas()
    widget.resize(500, 500)
    widget.show()
    app.processEvents()
    widget.set_image(np.zeros((HEIGHT, WIDTH, 3), np.uint8))
    yield widget
    widget.close()


def _on_screen(canvas: PreviewCanvas, x: float, y: float) -> QPointF:
    """Scene position of a sensor point."""
    return canvas.content.mapToScene(QPointF(x, y))


@pytest.mark.parametrize("orientation", range(8))
def test_chart_roi_is_placed_upright_and_stays_on_the_sensor(
    canvas: PreviewCanvas, orientation: int
) -> None:
    canvas.set_framing(Framing(orientation))
    emitted: list = []
    canvas.chart_roi_changed.connect(emitted.append)
    canvas.place_chart_roi(1.5)
    origin, horizontal, vertical = emitted[-1]
    for x, y in emitted[-1]:
        assert -1e-6 <= x <= WIDTH + 1e-6 and -1e-6 <= y <= HEIGHT + 1e-6
    across = _on_screen(canvas, *horizontal) - _on_screen(canvas, *origin)
    down = _on_screen(canvas, *vertical) - _on_screen(canvas, *origin)
    assert across.x() > 0 and abs(across.y()) < 1e-6
    assert down.y() > 0 and abs(down.x()) < 1e-6
    assert across.x() / down.y() == pytest.approx(1.5)

    # The first patch of the chart is the one at the top left of the screen.
    patches = rotated_chart_regions(GRID, emitted[-1], (HEIGHT, WIDTH))
    centres = [
        _on_screen(canvas, (p.preview.x0 + p.preview.x1) / 2, (p.preview.y0 + p.preview.y1) / 2)
        for p in patches
    ]
    assert centres[0].x() < centres[1].x() and centres[0].y() < centres[3].y()


def test_clicks_give_sensor_pixels_and_the_fit_uses_the_turned_size(
    canvas: PreviewCanvas,
) -> None:
    canvas.set_framing(Framing(6))
    assert canvas.display_size() == (HEIGHT, WIDTH)
    clicked: list = []
    canvas.pixel_clicked.connect(lambda x, y: clicked.append((x, y)))

    class Click:
        def button(self):
            return Qt.MouseButton.LeftButton

        def scenePos(self):
            return _on_screen(canvas, 10.5, 20.5)

    canvas._on_mouse_clicked(Click())
    assert clicked == [(10, 20)]
    (x0, x1), (y0, y1) = canvas.plot_widget.getViewBox().viewRange()
    assert x0 <= 0 and x1 >= HEIGHT and y0 <= 0 and y1 >= WIDTH


@pytest.mark.parametrize("orientation", (0, 6, 5))
def test_resizing_by_a_handle_follows_the_screen(canvas: PreviewCanvas, orientation: int) -> None:
    canvas.set_framing(Framing(orientation))
    canvas.place_chart_roi(1.5)
    roi = canvas.chart_roi
    handle = roi.getHandles()[0]  # local (1, 1): the bottom right corner on screen
    corner, origin = handle.scenePos(), roi.mapToScene(QPointF(0.0, 0.0))
    size = roi.size()
    roi.movePoint(handle, corner + QPointF(30.0, 20.0), coords="scene")
    moved = handle.scenePos() - corner
    assert moved.x() > 0 and moved.y() > 0
    assert roi.size().x() / roi.size().y() == pytest.approx(size.x() / size.y())
    fixed = roi.mapToScene(QPointF(0.0, 0.0)) - origin
    assert abs(fixed.x()) < 1e-6 and abs(fixed.y()) < 1e-6


def test_window_turns_its_views_and_drops_the_image_of_the_previous_capture(
    app: QApplication,
) -> None:
    window = ScientificRawMainWindow()
    try:
        image = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
        window.preview_canvas.set_image(image)
        report = SimpleNamespace(geometry=SimpleNamespace(orientation=6))
        window._frame_views(report)
        assert window.preview_canvas.framing == window.detail_tab.canvas.framing == Framing(6)
        assert window.preview_canvas.display_size() is None
        window.preview_canvas.set_image(image)
        window._frame_views(report)  # same orientation: the image stays
        assert window.preview_canvas.display_size() == (HEIGHT, WIDTH)
    finally:
        window.close()


def test_headless_mcp_places_the_chart_upright_on_a_portrait_capture() -> None:
    controller = ScientificRawAgentController()
    controller.session.inspection = SimpleNamespace(
        geometry=SimpleNamespace(orientation=6), file_sha256="0" * 64
    )
    controller._headless_preview = SimpleNamespace(
        display_rgb_u8=np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    )
    controller.select_chart_and_place_roi(chart_id="classic")
    origin, horizontal, vertical = Framing(6).to_output(controller._headless_corners, WIDTH, HEIGHT)
    assert horizontal[0] > origin[0] and horizontal[1] == pytest.approx(origin[1])
    assert vertical[1] > origin[1] and vertical[0] == pytest.approx(origin[0])


@pytest.mark.parametrize(("orientation", "quarter_turns"), [(90, -1), (270, 1)])
def test_auto_detection_turns_the_selector_for_a_sideways_chart(
    orientation: int, quarter_turns: int
) -> None:
    colours = np.random.default_rng(1).integers(20, 235, (4, 6, 3))
    # Bottom row: greys under an uncorrected white balance.
    colours[3] = np.outer((240, 190, 140, 100, 60, 30), (0.7, 1.0, 0.6))
    card = np.kron(colours, np.ones((100, 100, 1))).astype(np.uint8)
    image = np.rot90(card, quarter_turns)
    quad = np.array([(0, 0), (400, 0), (400, 600), (0, 600)], float)
    pattern = {"kind": "rectangular_grid", "columns": 6, "rows": 4, "inset": 0.1}
    neutrals = tuple(f"{i:03d}" for i in range(19, 25))
    assert fit_detected_orientation(image, quad, pattern, neutrals, 1.5, 0) == orientation
    # A quad that already fits keeps what was chosen.
    assert fit_detected_orientation(image, quad, pattern, neutrals, 1.5, 90) == 90
