"""Square (1:1) PyQtGraph image preview canvas with synchronized zoom.

The image, the chart ROI and the patch overlays live in sensor preview coordinates; only their
common parent is turned by the ``Framing``. Every coordinate the canvas takes or emits is
therefore a sensor coordinate, whatever the screen shows.

A crop is shown in one of three ways: the kept part alone; the whole image with the rest
shaded while a chart is on screen; or the same with draggable handles while it is edited.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import pyqtgraph as pg  # type: ignore[import-untyped]
from numpy.typing import NDArray
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGridLayout,
    QLabel,
    QWidget,
)

from scientific_raw.core.crop import FULL, Fractions, Rect, pixel_rect, to_fractions
from scientific_raw.core.framing import Framing
from scientific_raw.gui.widgets.crop_overlay import CropOverlay
from scientific_raw.gui.widgets.deferred_menu_view_box import DeferredMenuViewBox
from scientific_raw.i18n import tr_ui

_CTX = "PreviewCanvas"


class PreviewCanvas(QWidget):
    """Full-area PyQtGraph canvas supporting aspect-locked pan, zoom percentage, and picking."""

    zoom_percent_changed = Signal(float)
    pixel_clicked = Signal(int, int)
    chart_roi_changed = Signal(object)
    chart_roi_moving = Signal()
    crop_changing = Signal(object)  # fractions or None, while dragging
    crop_edited = Signal(object)  # fractions or None, when the drag ends

    def __init__(self, parent: QWidget | None = None, *, enable_menu: bool = True) -> None:
        super().__init__(parent)
        self._image_shape: tuple[int, int] | None = None
        self._syncing_zoom = False

        self.plot_widget = pg.PlotWidget(
            viewBox=DeferredMenuViewBox(enableMenu=enable_menu), enableMenu=enable_menu
        )
        self.plot_widget.setAspectLocked(True)
        self.plot_widget.invertY(True)
        self.plot_widget.showGrid(x=False, y=False)
        self.plot_widget.setBackground("#1e1e1e")
        self.plot_widget.getPlotItem().hideAxis("left")
        self.plot_widget.getPlotItem().hideAxis("bottom")
        self.plot_widget.hideButtons()

        self._framing = Framing()
        self._crop: Fractions | None = None
        self._crop_editing = False
        self._sensor_size: tuple[int, int] | None = None
        self._ratio_key = "free"
        self._view_key: tuple[int, Fractions | None] = (0, None)
        # Sensor coordinates; carries the framing transform and clips to the crop.
        self.content = QGraphicsRectItem()
        self.content.setPen(QPen(Qt.PenStyle.NoPen))
        self.plot_widget.addItem(self.content, ignoreBounds=True)
        self.image_item = pg.ImageItem(axisOrder="row-major")
        self.add_content_item(self.image_item)
        self.chart_roi = None
        self._chart_visible = True
        self._grid_lines: list[Any] = []
        self._grid_visible = False
        self._patch_overlays: list[Any] = []
        self._overlay_normalized: list[tuple[Any, np.ndarray]] = []

        self.crop_shade = QGraphicsPathItem(self.content)
        self.crop_shade.setPen(QPen(Qt.PenStyle.NoPen))
        self.crop_shade.setBrush(QBrush(QColor(0, 0, 0, 150)))
        self.crop_shade.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.crop_shade.setZValue(50)
        self.crop_shade.setVisible(False)
        self.crop_overlay = CropOverlay()
        self.crop_overlay.setParentItem(self.content)
        self.crop_overlay.setVisible(False)
        self.crop_overlay.changing.connect(lambda rect: self._crop_dragged(rect, final=False))
        self.crop_overlay.changed.connect(lambda rect: self._crop_dragged(rect, final=True))

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plot_widget, 0, 0)
        self.sample_label = QLabel(self)
        self.sample_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.sample_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.sample_label.setStyleSheet(
            "color: white; background-color: rgba(0, 0, 0, 130); padding: 5px;"
        )
        self.sample_label.hide()
        self.sample_label.move(8, 8)
        self.plot_widget.getViewBox().sigRangeChanged.connect(self._on_view_range_changed)
        self.plot_widget.scene().sigMouseClicked.connect(self._on_mouse_clicked)

    def set_sample_text(self, text: str) -> None:
        self.sample_label.setText(text)
        self.sample_label.adjustSize()
        self.sample_label.setVisible(bool(text))

    def set_image(self, rgb_u8: NDArray[np.uint8], *, reset_zoom: bool = True) -> None:
        """Display an (H, W, 3) uint8 image, in sensor orientation, in the square viewport."""
        previous = self.display_size()
        self._image_shape = (int(rgb_u8.shape[0]), int(rgb_u8.shape[1]))
        self.image_item.setImage(rgb_u8, autoLevels=False, levels=(0, 255))
        self._update_view(fit=False)
        if reset_zoom or self.display_size() != previous:
            self.fit_to_view()

    def add_content_item(self, item: Any) -> None:
        """Add a graphics item drawn in sensor preview coordinates."""
        item.setParentItem(self.content)

    def _remove_content_item(self, item: Any) -> None:
        item.setParentItem(None)
        if item.scene() is not None:
            item.scene().removeItem(item)

    @property
    def framing(self) -> Framing:
        return self._framing

    def set_framing(self, framing: Framing) -> None:
        """Turn what is shown. Coordinates taken and emitted by the canvas do not change."""
        if framing.crop is not None:
            raise ValueError("Give the canvas its crop with set_crop")
        if framing == self._framing:
            return
        self._framing = framing
        self._update_view()

    def set_crop(
        self,
        crop: Fractions | None,
        sensor_size: tuple[int, int] | None = None,
        *,
        editing: bool = False,
        ratio_key: str = "free",
    ) -> None:
        """Show a rectangle of the sensor image; coordinates taken and emitted do not change."""
        self._crop, self._sensor_size = crop, sensor_size
        self._crop_editing, self._ratio_key = editing, ratio_key
        self._update_view()

    @property
    def crop(self) -> Fractions | None:
        return self._crop

    @property
    def crop_mode(self) -> str:
        """``full``, ``cropped``, ``outlined`` (a chart needs the rest) or ``editing``."""
        if self._crop_editing:
            return "editing"
        if self._crop is None:
            return "full"
        chart = self.chart_roi is not None or bool(self._patch_overlays)
        return "outlined" if chart and self._chart_visible else "cropped"

    def _view_framing(self) -> Framing:
        return self._framing.cropped(self._crop if self.crop_mode == "cropped" else None)

    def _update_view(self, *, fit: bool = True) -> None:
        """Turn, clip and shade; fit again only when what is framed changes."""
        mode = self.crop_mode
        for item in (self.chart_roi, *self._patch_overlays):
            if item is not None:
                item.setVisible(self._chart_visible and mode != "editing")
        view = self._view_framing()
        key = (view.orientation, view.crop)
        changed, self._view_key = key != self._view_key, key
        if self._image_shape is None:
            self.crop_shade.setVisible(False)
            self.crop_overlay.setVisible(False)
            return
        height, width = self._image_shape
        m = view.matrix(width, height)
        self.content.setTransform(QTransform(m[0, 0], m[1, 0], m[0, 1], m[1, 1], m[0, 2], m[1, 2]))
        left, top, w, h = self._crop or FULL
        kept = QRectF(left * width, top * height, w * width, h * height)
        self.content.setRect(kept if mode == "cropped" else QRectF(0, 0, width, height))
        self.content.setFlag(
            QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape, mode == "cropped"
        )
        self._shade_outside(kept, visible=mode in ("outlined", "editing"))
        self.crop_overlay.setVisible(mode == "editing")
        if mode == "editing":
            size = self._sensor_size or (width, height)
            self.crop_overlay.set_geometry(
                pixel_rect(self._crop or FULL, size), size, (width, height), self._ratio_key
            )
        self._draw_grid()
        if changed and fit:
            self.fit_to_view()

    def _shade_outside(self, kept: QRectF, *, visible: bool) -> None:
        self.crop_shade.setVisible(visible and self._crop is not None)
        if self._image_shape is None:
            return
        height, width = self._image_shape
        path = QPainterPath()  # odd-even fill: the inner rectangle is a hole
        path.addRect(QRectF(0, 0, width, height))
        path.addRect(kept)
        self.crop_shade.setPath(path)

    def _crop_dragged(self, rect: Rect, *, final: bool) -> None:
        if self._image_shape is None:
            return
        height, width = self._image_shape
        size = self._sensor_size or (width, height)
        self._crop = to_fractions(rect, size)
        left, top, w, h = self._crop or FULL
        self._shade_outside(QRectF(left * width, top * height, w * width, h * height), visible=True)
        (self.crop_edited if final else self.crop_changing).emit(self._crop)

    def display_size(self) -> tuple[float, float] | None:
        """Width and height of the image as shown."""
        if self._image_shape is None:
            return None
        height, width = self._image_shape
        return self._view_framing().output_size(width, height)

    def map_scene_to_image(self, position: Any) -> Any:
        """Scene position as sensor preview coordinates."""
        return self.content.mapFromScene(position)

    def set_grid(self, visible: bool) -> None:
        """Straight reference lines over the image, to judge distortion by eye."""
        self._grid_visible = visible
        self._draw_grid()

    def _draw_grid(self) -> None:
        for line in self._grid_lines:
            self.plot_widget.removeItem(line)
        self._grid_lines.clear()
        shown = self.display_size()
        if not self._grid_visible or shown is None:
            return
        width, height = shown  # the grid stays level on screen
        step = max(width, height) / 12
        pen = pg.mkPen((255, 255, 255, 110), width=1)
        # Centred, so that the two middle lines cross at the optical centre of a centred lens.
        xs, ys = [], []
        for size, across, vertical in ((width, height, True), (height, width, False)):
            count = int(size / 2 // step)
            for index in range(-count, count + 1):
                at = size / 2 + index * step
                xs += [at, at] if vertical else [0, across]
                ys += [0, across] if vertical else [at, at]
        lines = pg.PlotCurveItem(np.array(xs, float), np.array(ys, float), pen=pen, connect="pairs")
        self.plot_widget.addItem(lines, ignoreBounds=True)
        self._grid_lines.append(lines)

    def clear_image(self) -> None:
        """Clear the current image."""
        self._image_shape = None
        self.image_item.clear()
        self._draw_grid()
        self.crop_shade.setVisible(False)
        self.crop_overlay.setVisible(False)
        self.content.setFlag(QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape, False)
        self.clear_chart_roi()
        self._emit_current_zoom()

    def clear_chart_roi(self) -> None:
        self._remove_chart()
        self._update_view()

    def _remove_chart(self) -> None:
        self._remove_patches()
        if self.chart_roi is not None:
            self._remove_content_item(self.chart_roi)
            self.chart_roi = None
            self.chart_roi_changed.emit(None)

    def set_chart_visible(self, visible: bool) -> None:
        """Show or hide chart graphics without changing their geometry."""
        self._chart_visible = visible
        self._update_view()

    def _remove_patches(self) -> None:
        for item in self._patch_overlays:
            self._remove_content_item(item)
        self._patch_overlays.clear()
        self._overlay_normalized.clear()

    def set_patch_regions(self, patches: Any, neutral_ids: Sequence[str] = ()) -> None:
        neutral_ids = frozenset(neutral_ids)
        self._remove_patches()
        for patch in patches:
            if patch.polygon:
                points = list(patch.polygon) + [patch.polygon[0]]
                xs, ys = zip(*points, strict=True)
            else:
                r = patch.preview
                xs, ys = [r.x0, r.x1, r.x1, r.x0, r.x0], [r.y0, r.y0, r.y1, r.y1, r.y0]
            pen = (
                pg.mkPen("#00e5ff", width=2)
                if patch.patch_id in neutral_ids
                else pg.mkPen((255, 255, 255, 165), width=1)
            )
            item = pg.PlotCurveItem(np.asarray(xs), np.asarray(ys), pen=pen)
            self.add_content_item(item)
            item.setVisible(self._chart_visible)
            self._patch_overlays.append(item)
            self._remember_overlay(item, xs, ys)
            if patch.sampling_polygon:
                points = list(patch.sampling_polygon) + [patch.sampling_polygon[0]]
                xs, ys = zip(*points, strict=True)
                inner = pg.PlotCurveItem(
                    np.asarray(xs), np.asarray(ys), pen=pg.mkPen("#ffd600", width=1.5)
                )
                self.add_content_item(inner)
                inner.setVisible(self._chart_visible)
                self._patch_overlays.append(inner)
                self._remember_overlay(inner, xs, ys)
        self._update_view()

    def _remember_overlay(self, item: Any, xs: Any, ys: Any) -> None:
        if self.chart_roi is None:
            return
        size = self.chart_roi.size()
        points = [
            self.chart_roi.mapFromParent(pg.Point(float(x), float(y)))
            for x, y in zip(xs, ys, strict=True)
        ]
        normalized = np.array([(p.x() / size.x(), p.y() / size.y()) for p in points])
        self._overlay_normalized.append((item, normalized))

    def _move_chart_overlay(self, *_args: object) -> None:
        if self.chart_roi is None:
            return
        self.chart_roi_moving.emit()
        size = self.chart_roi.size()
        for item, normalized in self._overlay_normalized:
            points = [
                self.chart_roi.mapToParent(pg.Point(x * size.x(), y * size.y()))
                for x, y in normalized
            ]
            item.setData(np.array([p.x() for p in points]), np.array([p.y() for p in points]))

    def _create_chart_roi(
        self,
        pos: tuple[float, float],
        size: tuple[float, float],
        *,
        angle: float = 0.0,
        rotation_allowed: bool = True,
    ) -> None:
        """Create and attach a movable chart ROI with proportional scaling."""
        self._remove_chart()
        amber = pg.mkPen("#fbbf24", width=3)
        self.chart_roi = pg.ROI(
            pos,
            size,
            angle=angle,
            pen=amber,
            handlePen=amber,
            rotatable=rotation_allowed,
            aspectLocked=False,
        )
        self.chart_roi.addScaleHandle((1, 1), (0, 0), lockAspect=True)
        self.chart_roi.addScaleHandle((0, 0), (1, 1), lockAspect=True)
        self.chart_roi.addScaleHandle((1, 0), (0, 1), lockAspect=True)
        self.chart_roi.addScaleHandle((0, 1), (1, 0), lockAspect=True)
        if rotation_allowed:
            self.chart_roi.addRotateHandle((0.5, 0), (0.5, 0.5))
        fill = QGraphicsRectItem(self.chart_roi)
        fill.setPen(QPen(Qt.PenStyle.NoPen))
        fill.setBrush(QBrush(QColor(251, 191, 36, 20)))
        fill.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

        def resize_fill(*_args: object) -> None:
            roi_size = self.chart_roi.size()
            fill.setRect(0, 0, float(roi_size.x()), float(roi_size.y()))

        resize_fill()
        self.chart_roi.sigRegionChanged.connect(resize_fill)
        self.chart_roi.sigRegionChanged.connect(self._move_chart_overlay)
        self.chart_roi.sigRegionChangeFinished.connect(self._emit_chart_roi)
        self.add_content_item(self.chart_roi)
        self._update_view()
        self._emit_chart_roi()

    def place_chart_roi(
        self, aspect_ratio: float | None = None, rotation_allowed: bool = True
    ) -> None:
        """Place a movable chart ROI with proportional scaling and optional rotation."""
        if self._image_shape is None:
            raise ValueError(tr_ui(_CTX, "preview_canvas.err_load_preview", "Load a preview first"))
        height, width = self._image_shape
        w, h = self._framing.output_size(width, height)  # as seen
        ratio = aspect_ratio if aspect_ratio is not None else w / h
        if not np.isfinite(ratio) or ratio <= 0:
            raise ValueError(
                tr_ui(_CTX, "preview_canvas.err_invalid_aspect", "Invalid chart aspect ratio")
            )
        rw = min(w * 0.6, h * 0.6 * ratio)
        rh = rw / ratio
        x0, y0 = (w - rw) / 2, (h - rh) / 2
        shown = [(x0, y0), (x0 + rw, y0), (x0 + rw, y0 + rh), (x0, y0 + rh)]
        sensor = self._framing.to_sensor(shown, width, height)
        self.place_chart_roi_from_corners(sensor, rotation_allowed=rotation_allowed)

    def place_chart_roi_from_corners(
        self,
        corners: Sequence[tuple[float, float]] | np.ndarray,
        *,
        rotation_allowed: bool = True,
    ) -> None:
        """Place the chart ROI on four preview corners (TL, TR, BR, BL of the chart)."""
        if self._image_shape is None:
            raise ValueError(tr_ui(_CTX, "preview_canvas.err_load_preview", "Load a preview first"))
        pts = np.asarray(corners, dtype=np.float64)
        if pts.shape != (4, 2) or not np.all(np.isfinite(pts)):
            raise ValueError(
                tr_ui(_CTX, "preview_canvas.err_invalid_corners", "Invalid chart corners")
            )
        tl, tr, br, bl = self._framing.rectangle_corners(pts)
        avg_x = 0.5 * ((tr - tl) + (br - bl))
        avg_y = 0.5 * ((bl - tl) + (br - tr))
        rw = float(np.linalg.norm(avg_x))
        rh = float(np.linalg.norm(avg_y))
        if rw <= 1.0 or rh <= 1.0:
            raise ValueError(
                tr_ui(_CTX, "preview_canvas.err_roi_too_small", "Detected ROI is too small")
            )
        angle_deg = (
            float(math.degrees(math.atan2(float(avg_x[1]), float(avg_x[0]))))
            if rotation_allowed
            else self._framing.sensor_angle()
        )
        center = 0.25 * (tl + tr + br + bl)
        rad = math.radians(angle_deg)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        offset_x = 0.5 * rw * cos_a - 0.5 * rh * sin_a
        offset_y = 0.5 * rw * sin_a + 0.5 * rh * cos_a
        pos = (float(center[0] - offset_x), float(center[1] - offset_y))
        self._create_chart_roi(pos, (rw, rh), angle=angle_deg, rotation_allowed=rotation_allowed)

    def transpose_chart_roi(self) -> None:
        """Swap the ROI width and height about its centre, keeping its angle."""
        if self.chart_roi is None:
            return
        size = self.chart_roi.size()
        width, height = float(size.x()), float(size.y())
        angle = float(self.chart_roi.angle())
        center = self.chart_roi.mapToParent(pg.Point(width / 2, height / 2))
        rad = math.radians(angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        pos = (
            float(center.x()) - 0.5 * (height * cos_a - width * sin_a),
            float(center.y()) - 0.5 * (height * sin_a + width * cos_a),
        )
        self._create_chart_roi(
            pos, (height, width), angle=angle, rotation_allowed=self.chart_roi.rotatable
        )

    def refresh_chart_roi(self) -> None:
        """Announce the current ROI again, e.g. after its orientation changed."""
        self._emit_chart_roi()

    def _emit_chart_roi(self) -> None:
        if self.chart_roi is not None:
            s = self.chart_roi.size()
            local = [(0, 0), (s.x(), 0), (0, s.y())]  # origin, horizontal and vertical ends
            if self._framing.mirrored:  # see Framing.rectangle_corners
                local = [(s.x(), 0), (0, 0), (s.x(), s.y())]
            points = [self.chart_roi.mapToParent(pg.Point(x, y)) for x, y in local]
            self.chart_roi_changed.emit(tuple((float(p.x()), float(p.y())) for p in points))

    def fit_to_view(self) -> None:
        """Fit the full image inside the square viewport."""
        shown = self.display_size()
        if shown is None:
            return
        w, h = shown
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
        # Zero tells the zoom bar that there is no image to report a zoom level for.
        percent = self.current_zoom_percent() if self._image_shape is not None else 0.0
        self.zoom_percent_changed.emit(percent)

    def _on_mouse_clicked(self, event: Any) -> None:
        if (
            self._image_shape is None
            or self._crop_editing
            or event.button() != Qt.MouseButton.LeftButton
        ):
            return
        pos = self.map_scene_to_image(event.scenePos())
        ix, iy = math.floor(pos.x()), math.floor(pos.y())
        h, w = self._image_shape
        if self.crop_mode == "cropped" and not self.content.rect().contains(pos):
            return
        if 0 <= ix < w and 0 <= iy < h:
            self.pixel_clicked.emit(ix, iy)
