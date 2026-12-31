"""Draggable crop rectangle drawn over a preview, snapped to whole sensor pixels."""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg  # type: ignore[import-untyped]
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainterPath

from scientific_raw.core.crop import CORNERS, HANDLES, Rect, moved, ratio_for, resized

_GRAB_PX = 10  # screen pixels around a handle that still take hold of it
_HANDLE_PX = 9


class CropOverlay(pg.GraphicsObject):  # type: ignore[misc]
    """Item coordinates are preview pixels; the rectangle it edits is in sensor pixels.

    The item is a child of the turned canvas content, so its sides are the sensor ones
    whatever the screen shows.
    """

    changing = Signal(object)  # Rect, while it is being dragged
    changed = Signal(object)  # Rect, when the button is released

    def __init__(self) -> None:
        super().__init__()
        self._rect: Rect = (0, 0, 1, 1)
        self._size = (1, 1)  # sensor width and height
        self._preview = (1, 1)
        self._ratio_key = "free"
        self._drag: str | None = None
        self._start: Rect = self._rect
        self.setZValue(100)

    @property
    def rect(self) -> Rect:
        return self._rect

    def set_geometry(
        self, rect: Rect, size: tuple[int, int], preview: tuple[int, int], ratio_key: str
    ) -> None:
        self.prepareGeometryChange()
        self._rect, self._size, self._preview, self._ratio_key = rect, size, preview, ratio_key
        self.update()

    def _scale(self) -> tuple[float, float]:
        """Preview pixels per sensor pixel."""
        return self._preview[0] / self._size[0], self._preview[1] / self._size[1]

    def _shown(self) -> QRectF:
        sx, sy = self._scale()
        x0, y0, w, h = self._rect
        return QRectF(x0 * sx, y0 * sy, w * sx, h * sy)

    def _unit(self) -> float:
        """Item units covered by one screen pixel."""
        vector = self.pixelVectors()[0]
        return float(vector.length()) if vector is not None else 1.0

    def boundingRect(self) -> QRectF:
        margin = _GRAB_PX * self._unit()
        return self._shown().adjusted(-margin, -margin, margin, margin)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.boundingRect())
        return path

    def viewTransformChanged(self) -> None:
        self.prepareGeometryChange()  # the grab margin is fixed on screen
        self.update()

    def _handle_point(self, handle: str) -> QPointF:
        rect = self._shown()
        x = rect.left() if "l" in handle else rect.right() if "r" in handle else rect.center().x()
        y = rect.top() if "t" in handle else rect.bottom() if "b" in handle else rect.center().y()
        return QPointF(x, y)

    def _handles(self) -> tuple[str, ...]:
        return HANDLES if self._ratio_key == "free" else CORNERS

    def hit(self, position: QPointF) -> str | None:
        """The handle at an item position, ``move`` inside the rectangle, else ``None``."""
        reach = _GRAB_PX * self._unit()
        # Corners first: on a small rectangle they overlap the sides.
        for handle in sorted(self._handles(), key=len, reverse=True):
            at = self._handle_point(handle)
            if abs(position.x() - at.x()) <= reach and abs(position.y() - at.y()) <= reach:
                return handle
        return "move" if self._shown().contains(position) else None

    def begin_drag(self, position: QPointF) -> bool:
        self._drag, self._start = self.hit(position), self._rect
        return self._drag is not None

    def drag_to(self, start: QPointF, position: QPointF) -> None:
        """Update the rectangle for a drag that went from ``start`` to ``position``."""
        if self._drag is None:
            return
        sx, sy = self._scale()
        if self._drag == "move":
            rect = moved(
                self._start,
                (position.x() - start.x()) / sx,
                (position.y() - start.y()) / sy,
                self._size,
            )
        else:
            rect = resized(
                self._start,
                self._drag,
                (position.x() / sx, position.y() / sy),
                ratio_for(self._ratio_key, self._start, self._size),
                self._size,
            )
        if rect != self._rect:
            self.prepareGeometryChange()
            self._rect = rect
            self.update()
            self.changing.emit(rect)

    def hoverEvent(self, event: Any) -> None:
        handle = None if event.isExit() else self.hit(event.pos())
        if handle is None:
            self.unsetCursor()
            return
        event.acceptDrags(Qt.MouseButton.LeftButton)
        self.setCursor(
            Qt.CursorShape.SizeAllCursor if handle == "move" else Qt.CursorShape.CrossCursor
        )

    def mouseDragEvent(self, event: Any) -> None:
        if event.button() != Qt.MouseButton.LeftButton or (
            event.isStart() and not self.begin_drag(event.buttonDownPos())
        ):
            event.ignore()  # the view pans
            return
        event.accept()
        self.drag_to(event.buttonDownPos(), event.pos())
        if event.isFinish():
            self._drag = None
            self.changed.emit(self._rect)

    def paint(self, painter: Any, *_args: Any) -> None:
        rect = self._shown()
        thin = pg.mkPen((255, 255, 255, 90), width=1)
        painter.setPen(thin)
        for third in (1, 2):
            x = rect.left() + rect.width() * third / 3
            y = rect.top() + rect.height() * third / 3
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        painter.setPen(pg.mkPen("#fbbf24", width=2))
        painter.drawRect(rect)
        half = _HANDLE_PX * self._unit() / 2
        for handle in self._handles():
            at = self._handle_point(handle)
            painter.fillRect(
                QRectF(at.x() - half, at.y() - half, 2 * half, 2 * half), QColor("#fbbf24")
            )
