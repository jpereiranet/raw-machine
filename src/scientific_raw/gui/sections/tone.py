"""Accordion section: Exposure and tonal gain controls."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSizePolicy,
    QWidget,
)

from scientific_raw.gui.sections.fine_tuning import FineTuningControls
from scientific_raw.gui.state import GuiSessionState


class ToneSection(QWidget):
    """Controls for preview exposure and authorized tone.exposure_gain."""

    tone_model_changed = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.ev_spin = QDoubleSpinBox()
        self.ev_spin.setRange(-4.0, 4.0)
        self.ev_spin.setSingleStep(0.25)
        self.ev_spin.setSuffix(" EV")
        self.ev_spin.setValue(0.0)
        self.ev_auth_check = QCheckBox("Autorizar ganancia")
        self.ev_auth_check.setToolTip("Autorizar la ganancia de exposición en exportación (CAL-007).")
        layout.addRow("Exposición:", self.ev_spin)
        layout.addRow(self.ev_auth_check)

        note = QLabel("En modo strict, la ganancia de exposición en export requiere autorización explícita.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(note)

        self.tone_model_combo = QComboBox()
        self.tone_model_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.tone_model_combo.addItem("Curva PCHIP monótona", "pchip")
        self.tone_model_combo.addItem("Ganancia escalar (1 param.)", "scalar_gain")
        self.tone_model_combo.setToolTip(
            "Ganancia escalar (1 parámetro) evita sobreajustar curvas ante pequeños desvíos de exposición."
        )
        layout.addRow("Modelo:", self.tone_model_combo)

        self.fine_tuning = FineTuningControls(
            estimate_label="Estimar Tonal",
            apply_label="Aplicar Tonal",
            applied_label="Tonal aplicada ✓",
            estimate_tooltip="Calcular una curva o ganancia tonal candidata a partir de la medición CFA.",
            apply_tooltip="Aplicar la curva o ganancia tonal candidata a la imagen y exportación.",
        )
        layout.addRow(self.fine_tuning)

        self.ev_spin.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.ev_auth_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.tone_model_combo.currentIndexChanged.connect(lambda _index: self.tone_model_changed.emit())

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.exposure_ev = float(self.ev_spin.value())
        p.exposure_authorized = self.ev_auth_check.isChecked()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
