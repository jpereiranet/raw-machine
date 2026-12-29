"""Window that shows one crop of the development at 100 % while sharpening is adjusted."""

from __future__ import annotations

import time
from collections.abc import Callable

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.detail.loupe import SIZE, LoupeBase, to_display
from scientific_raw.detail.sharpen import SharpenSettings
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "LoupeDialog"


def _pixmap(rgb: np.ndarray) -> QPixmap:
    height, width = rgb.shape[:2]
    data = np.ascontiguousarray(rgb)
    image = QImage(data.data, width, height, 3 * width, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(image.copy())


class _Overview(QWidget):
    """Reduced image; a click chooses where the loupe looks."""

    picked = Signal(float, float)  # fractions of width and height

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pixmap: QPixmap | None = None
        self.marker: tuple[float, float, float, float] | None = None
        self.setFixedSize(260, 260)

    def _target(self) -> QRect:
        if self.pixmap is None:
            return QRect()
        size = self.pixmap.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRect(QPoint((self.width() - size.width()) // 2, 0), size)

    def paintEvent(self, _event: QEvent) -> None:
        if self.pixmap is None:
            return
        painter = QPainter(self)
        target = self._target()
        painter.drawPixmap(target, self.pixmap)
        if self.marker is not None:
            x, y, w, h = self.marker
            painter.setPen(QPen(QColor("#fbbf24"), 2))
            painter.drawRect(int(target.x() + x * target.width()), int(target.y() + y * target.height()),
                             max(int(w * target.width()), 3), max(int(h * target.height()), 3))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        target = self._target()
        if event.button() == Qt.MouseButton.LeftButton and target.contains(event.position().toPoint()):
            self.picked.emit((event.position().x() - target.x()) / target.width(),
                             (event.position().y() - target.y()) / target.height())


class _Crop(QLabel):
    """One image pixel per screen pixel; dragging moves the crop."""

    dragged = Signal(int, int)  # image pixels

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._last: QPoint | None = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._last = event.position().toPoint()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._last is None:
            return
        position = event.position().toPoint()
        ratio = self.devicePixelRatioF()
        delta = self._last - position
        self._last = position
        self.dragged.emit(round(delta.x() * ratio), round(delta.y() * ratio))

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._last = None


class LoupeDialog(QDialog):
    """Owns the developed base it shows and releases it when replaced or cleared."""

    update_requested = Signal()
    cancel_requested = Signal()  # the button, or closing the window

    def __init__(self, settings: Callable[[], SharpenSettings], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self.base: LoupeBase | None = None
        self._center = (0, 0)
        self._status = "empty"  # empty, running, ready, stale, cancelled, error
        self._message = ""
        self.box: tuple[int, int, int, int] | None = None
        self.changed_fraction: float | None = None
        bind_ui_id(self, "loupe.title")

        layout = QHBoxLayout(self)
        # A fixed-width panel lets the wrapped labels take the height they need.
        panel = QWidget()
        panel.setFixedWidth(260)
        side = QVBoxLayout(panel)
        side.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(panel)
        self.overview = _Overview()
        self.overview.picked.connect(self._pick)
        side.addWidget(self.overview)
        self.original = bind_ui_id(QCheckBox(), "loupe.original")
        self.original.toggled.connect(lambda _checked: self.render_crop())
        side.addWidget(self.original)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: #9ca3af; font-size: 11px;")
        side.addWidget(self.info)
        self.status_label = bind_ui_id(QLabel(), "loupe.status")
        self.status_label.setWordWrap(True)
        side.addWidget(self.status_label)
        self.update_button = bind_ui_id(QPushButton(), "loupe.update_button")
        self.update_button.clicked.connect(self.update_requested.emit)
        side.addWidget(self.update_button)
        self.cancel_button = bind_ui_id(QPushButton(), "loupe.cancel_button")
        self.cancel_button.clicked.connect(self.cancel_requested.emit)
        side.addWidget(self.cancel_button)
        self.finished.connect(lambda _result: self.cancel_requested.emit())
        self._started = 0.0
        self._slow = False
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(lambda: self.set_status(self._status, self._message))
        side.addStretch(1)
        self.crop = _Crop()
        self.crop.setMinimumSize(SIZE, SIZE)
        self.crop.dragged.connect(self._drag)
        layout.addWidget(self.crop, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self.render_crop)
        self.retranslate_ui()

    @property
    def status(self) -> str:
        return self._status

    def set_running(self, slow_noise_reduction: bool) -> None:
        """A development starts: count its seconds and say why it may take long."""
        self._started, self._slow = time.monotonic(), slow_noise_reduction
        self.set_status("running")

    def elapsed(self) -> float:
        """Seconds since the last development started."""
        return time.monotonic() - self._started

    def set_status(self, status: str, message: str = "") -> None:
        self._status, self._message = status, message
        self.update_button.setEnabled(status in ("stale", "cancelled", "error"))
        self.cancel_button.setVisible(status == "running")
        if status != "running":
            self._clock.stop()
        elif not self._clock.isActive():
            self._clock.start()
        running = tr_ui(_CTX, "loupe.status.running", "Developing the image…")
        if status == "running":
            running = f"{running} {self.elapsed():.0f} s"
            if self._slow:
                running += "\n" + tr_ui(
                    _CTX,
                    "loupe.status.slow",
                    "Noise reduction on the CPU can take minutes. With a compatible GPU, "
                    "choose it in Options > Compute device.",
                )
        texts = {
            "empty": "",
            "running": running,
            "ready": "",
            "stale": tr_ui(_CTX, "loupe.status.stale",
                           "Development settings changed. Press Update."),
            "cancelled": tr_ui(_CTX, "loupe.status.cancelled",
                               "Development cancelled. Press Update to start again."),
            "error": message,
        }
        self.status_label.setText(texts[status])
        self.status_label.setStyleSheet("color: #fbbf24;" if status in ("stale", "error") else "")

    def set_base(self, base: LoupeBase) -> None:
        previous, self.base = self.base, base
        height, width = base.size
        if previous is None or previous.size != base.size:
            self._center = (width // 2, height // 2)
        if previous is not None:
            previous.close()
        self.overview.pixmap = _pixmap(base.overview())
        self.set_status("ready")
        self.render_crop()

    def clear(self) -> None:
        self._timer.stop()
        if self.base is not None:
            self.base.close()
        self.base = self.box = self.changed_fraction = None
        self.overview.pixmap = self.overview.marker = None
        self.overview.update()
        self.crop.clear()
        self.info.clear()
        self.set_status("empty")

    def schedule_render(self) -> None:
        if self.base is not None and self.isVisible():
            self._timer.start()

    def render_crop(self) -> None:
        if self.base is None:
            return
        box = self.base.box(*self._center, SIZE)
        try:
            if self.original.isChecked():
                xyz, self.changed_fraction = self.base.original(box), None
            else:
                xyz, diagnostics = self.base.sharpened(box, self._settings())
                self.changed_fraction = diagnostics.get("changed_fraction", 0.0)
        except (ScientificRawError, ValueError) as exc:
            self.set_status("error", str(exc))
            return
        self.box = box
        pixmap = _pixmap(to_display(xyz))
        pixmap.setDevicePixelRatio(self.crop.devicePixelRatioF())
        self.crop.setPixmap(pixmap)
        height, width = self.base.size
        left, top, w, h = box
        self.overview.marker = (left / width, top / height, w / width, h / height)
        self.overview.update()
        self._show_info()

    def _show_info(self) -> None:
        if self.base is None or self.box is None:
            self.info.clear()
            return
        left, top, width, height = self.box
        lines = [tr_ui(_CTX, "loupe.info.crop", "Crop {width}×{height} px at x={left}, y={top}").format(
            width=width, height=height, left=left, top=top)]
        if self.changed_fraction is None:
            lines.append(tr_ui(_CTX, "loupe.info.original", "Without sharpening."))
        else:
            lines.append(tr_ui(_CTX, "loupe.info.changed", "Pixels changed: {percent} %").format(
                percent=f"{100 * self.changed_fraction:.1f}"))
        if "+" not in self.base.noise.source:
            lines.append(tr_ui(
                _CTX, "loupe.info.no_model",
                "Noise estimated from the image only: textured areas may be left as they are."))
        lines.append(tr_ui(_CTX, "loupe.info.display", "Shown in sRGB, one image pixel per screen pixel."))
        self.info.setText("\n".join(lines))

    def _pick(self, x: float, y: float) -> None:
        if self.base is None:
            return
        height, width = self.base.size
        self._center = (round(x * width), round(y * height))
        self.render_crop()

    def _drag(self, dx: int, dy: int) -> None:
        if self.base is None:
            return
        left, top, width, height = self.base.box(*self._center, SIZE)
        rows, columns = self.base.size
        self._center = (min(max(left + width // 2 + dx, 0), columns),
                        min(max(top + height // 2 + dy, 0), rows))
        self.schedule_render()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr_ui(_CTX, "loupe.title", "Sharpness loupe (100%)"))
        self.original.setText(tr_ui(_CTX, "loupe.original", "Show without sharpening"))
        self.update_button.setText(tr_ui(_CTX, "loupe.update_button", "Update"))
        self.cancel_button.setText(tr_ui(_CTX, "loupe.cancel_button", "Cancel"))
        self.set_status(self._status, self._message)
        self._show_info()
