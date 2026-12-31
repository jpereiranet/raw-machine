"""Bottom zoom control bar (20%..300% selector + zoom-out/zoom-in/100%/fit buttons)."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QWidget

from scientific_raw.gui.resources.icons import lucide_icon
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "ZoomBar"

ZOOM_LEVELS_PERCENT: tuple[int, ...] = (
    20,
    30,
    40,
    50,
    60,
    70,
    80,
    90,
    100,
    125,
    150,
    175,
    200,
    250,
    300,
)


class ZoomBar(QWidget):
    """Zoom controls placed below the square preview area."""

    zoom_percent_selected = Signal(float)
    fit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_percent: float = 100.0
        self._shown_percent: float | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 3)
        layout.setSpacing(6)

        self.preview_warning = QLabel("⚠")
        self.preview_warning.setStyleSheet("color: #facc15; font-weight: bold;")
        self.preview_warning.hide()
        layout.addWidget(self.preview_warning)

        self.info_label = bind_ui_id(QLabel(), "zoom_bar.info_label")
        self.info_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        self._has_custom_status = False
        layout.addWidget(self.info_label)
        layout.addStretch(1)

        self.zoom_level_label = bind_ui_id(QLabel(), "zoom_bar.zoom_level_label")
        self.zoom_level_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.zoom_level_label)

        self.zoom_out_btn = bind_ui_id(QPushButton(), "zoom_bar.zoom_out_btn")
        self.zoom_out_btn.setIcon(lucide_icon("zoom-out", size=15))
        self.zoom_out_btn.setFixedWidth(30)
        layout.addWidget(self.zoom_out_btn)

        self.zoom_combo = bind_ui_id(QComboBox(), "zoom_bar.zoom_combo")
        self.zoom_combo.setMinimumWidth(95)
        self.zoom_combo.addItem("", userData=None)
        for pct in ZOOM_LEVELS_PERCENT:
            self.zoom_combo.addItem(f"{pct}%", userData=float(pct))
        layout.addWidget(self.zoom_combo)

        self.zoom_in_btn = bind_ui_id(QPushButton(), "zoom_bar.zoom_in_btn")
        self.zoom_in_btn.setIcon(lucide_icon("zoom-in", size=15))
        self.zoom_in_btn.setFixedWidth(30)
        layout.addWidget(self.zoom_in_btn)

        self.one_to_one_btn = bind_ui_id(QPushButton("100%"), "zoom_bar.one_to_one_btn")
        self.one_to_one_btn.setIcon(lucide_icon("scan", size=14))
        self.one_to_one_btn.setToolTip("Zoom 1:1 (100%)")
        layout.addWidget(self.one_to_one_btn)

        self.fit_btn = bind_ui_id(QPushButton(), "zoom_bar.fit_btn")
        self.fit_btn.setIcon(lucide_icon("maximize-2", size=14))
        layout.addWidget(self.fit_btn)

        self.retranslate_ui()
        self.zoom_combo.currentIndexChanged.connect(self._on_combo_changed)
        self.zoom_out_btn.clicked.connect(lambda: self._step_zoom(-1))
        self.zoom_in_btn.clicked.connect(lambda: self._step_zoom(1))
        self.one_to_one_btn.clicked.connect(lambda: self.zoom_percent_selected.emit(100.0))
        self.fit_btn.clicked.connect(self.fit_requested.emit)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.preview_warning.setToolTip(
            tr_ui(
                _CTX,
                "zoom_bar.preview_warning.tooltip",
                "Warning: low-quality preview with minimal adjustments",
            )
        )
        self.zoom_level_label.setToolTip(
            tr_ui(
                _CTX,
                "zoom_bar.zoom_level_label.tooltip",
                "Current zoom of the displayed image (100% = one image pixel per screen pixel)",
            )
        )
        self._update_zoom_level_label()
        if not self._has_custom_status:
            self.info_label.setText(tr_ui(_CTX, "zoom_bar.info_empty", "No image"))
        self.zoom_out_btn.setToolTip(tr_ui(_CTX, "zoom_bar.zoom_out_btn.tooltip", "Zoom out"))
        with QSignalBlocker(self.zoom_combo):
            self.zoom_combo.setItemText(0, tr_ui(_CTX, "zoom_bar.zoom_combo.opt_fit", "Fit"))
        self.zoom_in_btn.setToolTip(tr_ui(_CTX, "zoom_bar.zoom_in_btn.tooltip", "Zoom in"))
        self.fit_btn.setText(tr_ui(_CTX, "zoom_bar.fit_btn", "Fit"))
        self.fit_btn.setToolTip(tr_ui(_CTX, "zoom_bar.fit_btn.tooltip", "Fit image to viewer"))

    def _update_zoom_level_label(self) -> None:
        percent = "—" if self._shown_percent is None else f"{self._shown_percent:.0f}%"
        self.zoom_level_label.setText(
            tr_ui(_CTX, "zoom_bar.zoom_level_label", "Zoom: {percent}", percent=percent)
        )

    def set_status_text(self, text: str) -> None:
        """Update left status summary (resolution / zoom info)."""
        self._has_custom_status = bool(text)
        self.info_label.setText(text)

    def set_low_quality_warning(self, visible: bool) -> None:
        """Indicate when the displayed image is the approximate fast preview."""
        self.preview_warning.setVisible(visible)

    def sync_zoom_percent(self, percent: float) -> None:
        """Update displayed zoom value without re-emitting selection signals.

        A value of zero or less means that there is no image.
        """
        self._shown_percent = percent if percent > 0.0 else None
        self._update_zoom_level_label()
        if self._shown_percent is None:
            percent = 100.0
        self._current_percent = max(5.0, min(800.0, percent))
        self.zoom_combo.blockSignals(True)
        try:
            rounded = int(round(self._current_percent))
            idx = self.zoom_combo.findData(float(rounded), role=Qt.ItemDataRole.UserRole)
            if idx >= 0:
                self.zoom_combo.setCurrentIndex(idx)
            else:
                self.zoom_combo.setCurrentIndex(0)
        finally:
            self.zoom_combo.blockSignals(False)

    def _on_combo_changed(self, index: int) -> None:
        data = self.zoom_combo.itemData(index)
        if data is None:
            self.fit_requested.emit()
        else:
            self.zoom_percent_selected.emit(float(data))

    def _step_zoom(self, direction: int) -> None:
        levels = list(ZOOM_LEVELS_PERCENT)
        if direction > 0:
            nxt = next((p for p in levels if p > self._current_percent + 1.0), levels[-1])
        else:
            nxt = next((p for p in reversed(levels) if p < self._current_percent - 1.0), levels[0])
        self.zoom_percent_selected.emit(float(nxt))
