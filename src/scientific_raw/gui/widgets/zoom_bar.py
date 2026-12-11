"""Bottom zoom control bar (20%..300% selector + zoom-out/zoom-in/100%/fit buttons)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QWidget

from scientific_raw.gui.resources.icons import lucide_icon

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

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(6)

        self.preview_warning = QLabel("⚠")
        self.preview_warning.setStyleSheet("color: #facc15; font-weight: bold;")
        self.preview_warning.setToolTip("Atención: previsualización de baja calidad con ajustes mínimos")
        self.preview_warning.hide()
        layout.addWidget(self.preview_warning)

        self.info_label = QLabel("Sin imagen")
        self.info_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addWidget(self.info_label)
        layout.addStretch(1)

        self.zoom_out_btn = QPushButton()
        self.zoom_out_btn.setIcon(lucide_icon("zoom-out", size=15))
        self.zoom_out_btn.setToolTip("Reducir zoom")
        self.zoom_out_btn.setFixedWidth(30)
        layout.addWidget(self.zoom_out_btn)

        self.zoom_combo = QComboBox()
        self.zoom_combo.setMinimumWidth(95)
        self.zoom_combo.addItem("Ajustar", userData=None)
        for pct in ZOOM_LEVELS_PERCENT:
            self.zoom_combo.addItem(f"{pct}%", userData=float(pct))
        layout.addWidget(self.zoom_combo)

        self.zoom_in_btn = QPushButton()
        self.zoom_in_btn.setIcon(lucide_icon("zoom-in", size=15))
        self.zoom_in_btn.setToolTip("Ampliar zoom")
        self.zoom_in_btn.setFixedWidth(30)
        layout.addWidget(self.zoom_in_btn)

        self.one_to_one_btn = QPushButton("100%")
        self.one_to_one_btn.setIcon(lucide_icon("scan", size=14))
        self.one_to_one_btn.setToolTip("Zoom 1:1 (100%)")
        layout.addWidget(self.one_to_one_btn)

        self.fit_btn = QPushButton("Ajustar")
        self.fit_btn.setIcon(lucide_icon("maximize-2", size=14))
        self.fit_btn.setToolTip("Ajustar imagen al visor")
        layout.addWidget(self.fit_btn)

        self.zoom_combo.currentIndexChanged.connect(self._on_combo_changed)
        self.zoom_out_btn.clicked.connect(lambda: self._step_zoom(-1))
        self.zoom_in_btn.clicked.connect(lambda: self._step_zoom(1))
        self.one_to_one_btn.clicked.connect(lambda: self.zoom_percent_selected.emit(100.0))
        self.fit_btn.clicked.connect(self.fit_requested.emit)

    def set_status_text(self, text: str) -> None:
        """Update left status summary (resolution / zoom info)."""
        self.info_label.setText(text)

    def set_low_quality_warning(self, visible: bool) -> None:
        """Indicate when the displayed image is the approximate fast preview."""
        self.preview_warning.setVisible(visible)

    def sync_zoom_percent(self, percent: float) -> None:
        """Update displayed zoom value without re-emitting selection signals."""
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
