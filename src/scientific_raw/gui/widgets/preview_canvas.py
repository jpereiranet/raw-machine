"""Square (1:1) PyQtGraph image preview canvas with synchronized zoom."""

from __future__ import annotations

from typing import Any

import numpy as np
import pyqtgraph as pg  # type: ignore[import-untyped]
from numpy.typing import NDArray
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QWidget


class PreviewCanvas(QWidget):
    """Full-area PyQtGraph canvas supporting aspect-locked pan, zoom percentage, and picking."""

    zoom_percent_changed = Signal(float)
    pixel_clicked = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image_shape: tuple[int, int] | None = None
        self._syncing_zoom = False

        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setAspectLocked(True)
        self.plot_widget.invertY(True)
        self.plot_widget.showGrid(x=False, y=False)
        self.plot_widget.setBackground("#1e1e1e")
        self.plot_widget.getPlotItem().hideAxis("left")
        self.plot_widget.getPlotItem().hideAxis("bottom")
        self.plot_widget.hideButtons()

        self.image_item = pg.ImageItem(axisOrder="row-major")
        self.plot_widget.addItem(self.image_item)

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plot_widget, 0, 0)

        self.plot_widget.getViewBox().sigRangeChanged.connect(self._on_view_range_changed)
        self.plot_widget.scene().sigMouseClicked.connect(self._on_mouse_clicked)

    def set_image(self, rgb_u8: NDArray[np.uint8], *, reset_zoom: bool = True) -> None:
        """Display an (H, W, 3) uint8 image in the square viewport."""
        self._image_shape = (int(rgb_u8.shape[0]), int(rgb_u8.shape[1]))
        self.image_item.setImage(rgb_u8, autoLevels=False, levels=(0, 255))
        if reset_zoom:
            self.fit_to_view()

    def clear_image(self) -> None:
        """Clear the current image."""
        self._image_shape = None
        self.image_item.clear()

    def fit_to_view(self) -> None:
        """Fit the full image inside the square viewport."""
        if self._image_shape is None:
            return
        h, w = self._image_shape
        self._syncing_zoom = True
        try:
            self.plot_widget.getViewBox().setRange(
                xRange=(0, w),
                yRange=(0, h),
                padding=0.02,
            )
        finally:
            self._syncing_zoom = False
        self._emit_current_zoom()

    def set_zoom_percent(self, percent: float) -> None:
        """Zoom around the current view center to a specific percentage (100% = 1:1 pixel)."""
        if self._image_shape is None or percent <= 0.0:
            return
        vb = self.plot_widget.getViewBox()
        vb_px_w = max(1.0, float(vb.width()))
        vb_px_h = max(1.0, float(vb.height()))
        scale = percent / 100.0
        target_data_w = vb_px_w / scale
        target_data_h = vb_px_h / scale

        (x0, x1), (y0, y1) = vb.viewRange()
        cx = 0.5 * (x0 + x1)
        cy = 0.5 * (y0 + y1)

        self._syncing_zoom = True
        try:
            vb.setRange(
                xRange=(cx - 0.5 * target_data_w, cx + 0.5 * target_data_w),
                yRange=(cy - 0.5 * target_data_h, cy + 0.5 * target_data_h),
                padding=0.0,
            )
        finally:
            self._syncing_zoom = False
        self._emit_current_zoom()

    def current_zoom_percent(self) -> float:
        """Compute approximate current zoom percentage relative to 1:1 screen pixels."""
        if self._image_shape is None:
            return 100.0
        vb = self.plot_widget.getViewBox()
        (x0, x1), _ = vb.viewRange()
        data_w = max(1e-6, abs(x1 - x0))
        px_w = max(1.0, float(vb.width()))
        return float((px_w / data_w) * 100.0)

    def _on_view_range_changed(self, *_args: Any) -> None:
        if not self._syncing_zoom:
            self._emit_current_zoom()

    def _emit_current_zoom(self) -> None:
        self.zoom_percent_changed.emit(self.current_zoom_percent())

    def _on_mouse_clicked(self, event: Any) -> None:
        if self._image_shape is None or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = self.plot_widget.getViewBox().mapSceneToView(event.scenePos())
        ix, iy = int(pos.x()), int(pos.y())
        h, w = self._image_shape
        if 0 <= ix < w and 0 <= iy < h:
            self.pixel_clicked.emit(ix, iy)
