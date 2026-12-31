"""Window that shows one crop of the development at 100 % while sharpening is adjusted."""

from __future__ import annotations

import time
from collections.abc import Callable

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.core.framing import Framing
from scientific_raw.detail.loupe import SIZE, LoupeBase, to_display
from scientific_raw.detail.sharpen import SharpenSettings
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "LoupeDialog"

_BACKDROP = QColor("#0d1016")  # where images appear, darker than the window
_BORDER = QColor("#2d333b")
_ACCENT = QColor("#38bdf8")


def _pixmap(rgb: np.ndarray) -> QPixmap:
    height, width = rgb.shape[:2]
    data = np.ascontiguousarray(rgb)
    image = QImage(data.data, width, height, 3 * width, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(image.copy())


def _backdrop(painter: QPainter, widget: QWidget) -> None:
    """The dark area that shows where an image goes, before there is one."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(_BORDER, 1))
    painter.setBrush(_BACKDROP)
    painter.drawRoundedRect(QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)


class _Overview(QWidget):
    """Reduced image; a click chooses where the loupe looks."""

    picked = Signal(float, float)  # fractions of width and height

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pixmap: QPixmap | None = None
        self.marker: tuple[float, float, float, float] | None = None
        self.outline: tuple[float, float, float, float] | None = None  # the exported part
        self.setFixedSize(260, 260)

    def set_image(self, rgb: np.ndarray | None) -> None:
        if rgb is None:
            self.pixmap = None
        else:
            limit = self.size() * self.devicePixelRatioF()
            self.pixmap = _pixmap(rgb).scaled(
                limit,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self.update()

    def _target(self) -> QRect:
        if self.pixmap is None:
            return QRect()
        room = self.size() - QSize(8, 8)
        size = self.pixmap.size().scaled(room, Qt.AspectRatioMode.KeepAspectRatio)
        return QRect(
            QPoint((self.width() - size.width()) // 2, (self.height() - size.height()) // 2), size
        )

    def paintEvent(self, _event: QEvent) -> None:
        painter = QPainter(self)
        _backdrop(painter, self)
        if self.pixmap is None:
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        target = self._target()
        painter.drawPixmap(target, self.pixmap)
        if self.outline is not None:
            x, y, w, h = self.outline
            painter.setPen(QPen(QColor("#ffffff"), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(
                int(target.x() + x * target.width()),
                int(target.y() + y * target.height()),
                int(w * target.width()),
                int(h * target.height()),
            )
        if self.marker is not None:
            x, y, w, h = self.marker
            painter.setPen(QPen(QColor("#fbbf24"), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(
                int(target.x() + x * target.width()),
                int(target.y() + y * target.height()),
                max(int(w * target.width()), 3),
                max(int(h * target.height()), 3),
            )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        target = self._target()
        if event.button() == Qt.MouseButton.LeftButton and target.contains(
            event.position().toPoint()
        ):
            self.picked.emit(
                (event.position().x() - target.x()) / target.width(),
                (event.position().y() - target.y()) / target.height(),
            )


class _Spinner(QWidget):
    """A turning arc while the image is developed; it only runs while it is shown."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(48, 48)
        self._angle = 0
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._turn)

    def _turn(self) -> None:
        self._angle = (self._angle + 9) % 360
        self.update()

    def showEvent(self, event: QEvent) -> None:
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event: QEvent) -> None:
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self, _event: QEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        pen = QPen(_BORDER, 5)
        painter.setPen(pen)
        painter.drawEllipse(area)
        pen.setColor(_ACCENT)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(area, -self._angle * 16, 100 * 16)


class _Canvas(QWidget):
    """The crop, one image pixel per screen pixel, on a dark area; dragging moves it.

    Its child widgets show what is happening, over the crop when there is one.
    """

    dragged = Signal(int, int)  # image pixels

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pixmap: QPixmap | None = None
        self.dimmed = False
        self._last: QPoint | None = None
        self.setMinimumSize(SIZE + 2, SIZE + 2)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self.pixmap = pixmap
        self.update()

    def paintEvent(self, _event: QEvent) -> None:
        painter = QPainter(self)
        _backdrop(painter, self)
        if self.pixmap is None:
            return
        size = self.pixmap.deviceIndependentSize()
        painter.drawPixmap(
            QPointF(
                round((self.width() - size.width()) / 2), round((self.height() - size.height()) / 2)
            ),
            self.pixmap,
        )
        if self.dimmed:
            veil = QColor(_BACKDROP)
            veil.setAlpha(170)
            painter.fillRect(self.rect(), veil)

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

    def __init__(
        self, settings: Callable[[], SharpenSettings], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self.base: LoupeBase | None = None
        self._center = (0, 0)
        self._status = "empty"  # empty, running, ready, stale, cancelled, error
        self._message = ""
        self.box: tuple[int, int, int, int] | None = None
        self.changed_fraction: float | None = None
        bind_ui_id(self, "loupe.title")
        # Crop, centre and box are sensor coordinates; only what is painted is turned.
        self.framing = Framing()
        self._crop: tuple[float, float, float, float] | None = None
        self._preview: np.ndarray | None = None  # the image of the main window, for the navigator
        self._reduced: np.ndarray | None = None  # the developed image, if that one cannot serve

        layout = QHBoxLayout(self)
        layout.setSpacing(10)
        # A fixed-width panel lets the wrapped labels take the height they need.
        panel = QWidget()
        panel.setFixedWidth(260)
        side = QVBoxLayout(panel)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(8)
        layout.addWidget(panel)
        self.overview = _Overview()
        self.overview.picked.connect(self._pick)
        side.addWidget(self.overview)
        self.original = bind_ui_id(QCheckBox(), "loupe.original")
        self.original.setEnabled(False)
        self.original.toggled.connect(lambda _checked: self.render_crop())
        side.addWidget(self.original)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: #9ca3af; font-size: 11px;")
        side.addWidget(self.info)
        side.addStretch(1)
        self.hint = bind_ui_id(QLabel(), "loupe.hint")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #9ca3af; font-size: 11px;")
        side.addWidget(self.hint)

        self.crop = _Canvas()
        self.crop.dragged.connect(self._drag)
        layout.addWidget(self.crop, 1)
        self._over = QVBoxLayout(self.crop)
        self._over.setContentsMargins(16, 16, 16, 16)
        self._over.addStretch(1)
        self.card = QFrame()
        self.card.setObjectName("loupeCard")
        self.card.setFixedWidth(360)
        self.card.setCursor(Qt.CursorShape.ArrowCursor)
        self.card.setStyleSheet(
            "#loupeCard { background: rgba(31, 36, 45, 235); border: 1px solid #2d333b;"
            " border-radius: 8px; }"
        )
        card = QVBoxLayout(self.card)
        card.setContentsMargins(16, 14, 16, 14)
        card.setSpacing(10)
        self.spinner = _Spinner()
        card.addWidget(self.spinner, 0, Qt.AlignmentFlag.AlignHCenter)
        self.status_label = bind_ui_id(QLabel(), "loupe.status")
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.addWidget(self.status_label)
        self.update_button = bind_ui_id(QPushButton(), "loupe.update_button")
        self.update_button.clicked.connect(self.update_requested.emit)
        card.addWidget(self.update_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.cancel_button = bind_ui_id(QPushButton(), "loupe.cancel_button")
        self.cancel_button.clicked.connect(self.cancel_requested.emit)
        card.addWidget(self.cancel_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self._over.addWidget(self.card, 0, Qt.AlignmentFlag.AlignHCenter)
        self._over.addStretch(1)

        self.finished.connect(lambda _result: self.cancel_requested.emit())
        self._started = 0.0
        self._slow = False
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(lambda: self.set_status(self._status, self._message))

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
        running = status == "running"
        # The button only appears when developing again would change something.
        again = status in ("empty", "stale", "cancelled", "error")
        self.update_button.setVisible(again)
        self.update_button.setEnabled(again)
        self.cancel_button.setVisible(running)
        self.spinner.setVisible(running)
        if not running:
            self._clock.stop()
        elif not self._clock.isActive():
            self._clock.start()
        text = tr_ui(_CTX, "loupe.status.running", "Developing the image…")
        if running:
            text = f"{text} {self.elapsed():.0f} s"
            if self._slow:
                text += "\n\n" + tr_ui(
                    _CTX,
                    "loupe.status.slow",
                    "Noise reduction on the CPU can take minutes. With a compatible GPU, "
                    "choose it in Options > Compute device.",
                )
        texts = {
            "empty": tr_ui(_CTX, "loupe.status.empty", "There is no developed image yet."),
            "running": text,
            "ready": "",
            "stale": tr_ui(
                _CTX,
                "loupe.status.stale",
                "Another development setting changed: this crop is out of date.",
            ),
            "cancelled": tr_ui(_CTX, "loupe.status.cancelled", "Development cancelled."),
            "error": message,
        }
        self.status_label.setText(texts[status])
        self.status_label.setStyleSheet("color: #fbbf24;" if status in ("stale", "error") else "")
        self.card.setVisible(status != "ready")
        # An outdated crop stays readable, with the notice on top of it.
        self._over.setStretch(0, 0 if status == "stale" else 1)
        self.crop.dimmed = status in ("running", "cancelled", "error")
        self.crop.update()

    def set_preview(self, rgb: np.ndarray | None) -> None:
        """The image already on screen in the main window: the navigator needs no development."""
        self._preview = rgb
        self._show_overview()

    def _show_overview(self) -> None:
        # Once developed, its own image: the marker then matches the crop exactly.
        image = self._preview if self._reduced is None else self._reduced
        self.overview.set_image(None if image is None else self.framing.apply(image))

    def set_crop(self, crop: tuple[float, float, float, float] | None) -> None:
        """Mark what will be exported; the loupe itself still reaches the whole image."""
        self._crop = crop
        self._show_outline()

    def _show_outline(self) -> None:
        outline = None
        if self._crop is not None:
            left, top, width, height = self._crop
            corners = [(left, top), (left + width, top + height)]
            shown = self.framing.to_output(corners, 1.0, 1.0)  # fractions, as on screen
            (x0, y0), (x1, y1) = shown.min(axis=0), shown.max(axis=0)
            outline = (float(x0), float(y0), float(x1 - x0), float(y1 - y0))
        self.overview.outline = outline
        self.overview.update()

    def set_framing(self, framing: Framing) -> None:
        self.framing = framing
        self._show_outline()
        self._show_overview()
        self.render_crop()

    def set_base(self, base: LoupeBase) -> None:
        previous, self.base = self.base, base
        height, width = base.size
        if previous is None or previous.size != base.size:
            self._center = (width // 2, height // 2)
        if previous is not None:
            previous.close()
        self._reduced = base.overview()
        self._show_overview()
        self.original.setEnabled(True)
        self.set_status("ready")
        self.render_crop()

    def clear(self) -> None:
        self._timer.stop()
        if self.base is not None:
            self.base.close()
        self.base = self.box = self.changed_fraction = None
        self._preview = self._reduced = self.overview.marker = None
        self.overview.set_image(None)
        self.original.setEnabled(False)
        self.crop.set_pixmap(None)
        self.info.clear()
        self.set_status("empty")

    def schedule_render(self) -> None:
        # Not restarted while pending, so that the crop follows a slider being dragged.
        if self.base is not None and self.isVisible() and not self._timer.isActive():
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
        pixmap = _pixmap(self.framing.apply(to_display(xyz)))
        pixmap.setDevicePixelRatio(self.crop.devicePixelRatioF())
        self.crop.set_pixmap(pixmap)
        height, width = self.base.size
        left, top, w, h = box
        corners = [(left / width, top / height), ((left + w) / width, (top + h) / height)]
        shown = self.framing.to_output(corners, 1.0, 1.0)  # fractions, as on screen
        (x0, y0), (x1, y1) = shown.min(axis=0), shown.max(axis=0)
        self.overview.marker = (float(x0), float(y0), float(x1 - x0), float(y1 - y0))
        self.overview.update()
        self._show_info()

    def _show_info(self) -> None:
        if self.base is None or self.box is None:
            self.info.clear()
            return
        left, top, width, height = self.box
        lines = [
            tr_ui(_CTX, "loupe.info.crop", "Crop {width}×{height} px at x={left}, y={top}").format(
                width=width, height=height, left=left, top=top
            )
        ]
        if self.changed_fraction is None:
            lines.append(tr_ui(_CTX, "loupe.info.original", "Without sharpening."))
        else:
            lines.append(
                tr_ui(_CTX, "loupe.info.changed", "Pixels changed: {percent} %").format(
                    percent=f"{100 * self.changed_fraction:.1f}"
                )
            )
        if "+" not in self.base.noise.source:
            lines.append(
                tr_ui(
                    _CTX,
                    "loupe.info.no_model",
                    "Noise estimated from the image only: textured areas may be left as they are.",
                )
            )
        lines.append(
            tr_ui(_CTX, "loupe.info.display", "Shown in sRGB, one image pixel per screen pixel.")
        )
        self.info.setText("\n".join(lines))

    def _pick(self, x: float, y: float) -> None:
        if self.base is None:
            return
        height, width = self.base.size
        x, y = self.framing.to_sensor([(x, y)], 1.0, 1.0)[0]
        self._center = (round(float(x) * width), round(float(y) * height))
        self.render_crop()

    def _drag(self, dx: int, dy: int) -> None:
        if self.base is None:
            return
        left, top, width, height = self.base.box(*self._center, SIZE)
        rows, columns = self.base.size
        dx, dy = (round(v) for v in self.framing.vector_to_sensor(dx, dy))
        self._center = (
            min(max(left + width // 2 + dx, 0), columns),
            min(max(top + height // 2 + dy, 0), rows),
        )
        self.schedule_render()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr_ui(_CTX, "loupe.title", "Sharpness loupe (100%)"))
        self.original.setText(tr_ui(_CTX, "loupe.original", "Show without sharpening"))
        self.hint.setText(
            tr_ui(
                _CTX,
                "loupe.hint",
                "Sharpness controls apply at once. After changing any other development setting, "
                "the image has to be developed again.",
            )
        )
        self.update_button.setText(tr_ui(_CTX, "loupe.update_button", "Develop again"))
        self.cancel_button.setText(tr_ui(_CTX, "loupe.cancel_button", "Cancel"))
        self.set_status(self._status, self._message)
        self._show_info()
