"""Accordion section: Optional CFA denoising."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState


class NoiseSection(QWidget):
    """Controls for noise.denoise_cfa."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.denoise_check = QCheckBox("Reducción de ruido CFA (same-phase)")
        self.denoise_radius = QSpinBox()
        self.denoise_radius.setRange(1, 5)
        self.denoise_radius.setValue(1)
        self.denoise_strength = QDoubleSpinBox()
        self.denoise_strength.setRange(0.1, 5.0)
        self.denoise_strength.setSingleStep(0.1)
        self.denoise_strength.setValue(1.0)
        layout.addRow(self.denoise_check)
        layout.addRow("Radio ruido:", self.denoise_radius)
        layout.addRow("Fuerza:", self.denoise_strength)

        note = QLabel("En modo strict, la reducción de ruido requiere autorización explícita.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(note)

        self.denoise_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_radius.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_strength.valueChanged.connect(
            lambda: self._sync_to_state(refresh_preview=False)
        )

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.denoise_enabled = self.denoise_check.isChecked()
        p.denoise_radius = self.denoise_radius.value()
        p.denoise_strength = float(self.denoise_strength.value())
        self._state.notify_params_changed(refresh_preview=refresh_preview)
