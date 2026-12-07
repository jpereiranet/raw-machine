"""Accordion section: White balance source and DCP profile layers."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QWidget,
)

from scientific_raw.gui.sections.fine_tuning import FineTuningControls
from scientific_raw.gui.state import GuiSessionState


class ColorWbSection(QWidget):
    """White balance source and DCP profile flags."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.wb_combo = QComboBox()
        self.wb_combo.addItem("Evaluador (nominal perfil)", "evaluator")
        self.wb_combo.addItem("Medido (JSON measured_neutral)", "measured")
        self.wb_combo.addItem("Cámara (EXIF)", "camera")
        layout.addRow("Origen WB:", self.wb_combo)

        self.hsm_check = QCheckBox("Aplicar HueSatMap (si disponible)")
        self.hsm_check.setChecked(True)
        self.look_check = QCheckBox("Aplicar LookTable (no por defecto)")
        self.tone_check = QCheckBox("Aplicar ToneCurve DCP (no por defecto)")
        layout.addRow(self.hsm_check)
        layout.addRow(self.look_check)
        layout.addRow(self.tone_check)

        self.fine_tuning = FineTuningControls(
            estimate_label="Estimar WB",
            apply_label="Aplicar WB",
            applied_label="WB aplicado ✓",
            estimate_tooltip="Calcular una propuesta de WB a partir de la medición CFA.",
            apply_tooltip="Aplicar el WB candidato estimado a la imagen y exportación.",
        )
        layout.addRow(self.fine_tuning)

        self.wb_combo.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.hsm_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.look_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.tone_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))

    def _sync_to_state(self, *, refresh_preview: bool = False) -> None:
        p = self._state.params
        p.wb_mode = self.wb_combo.currentData()
        p.apply_hue_sat_map = self.hsm_check.isChecked()
        p.apply_look_table = self.look_check.isChecked()
        p.apply_tone_curve = self.tone_check.isChecked()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
