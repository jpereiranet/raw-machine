"""Accordion section: White balance, color temperature/tint, and DCP profile layers."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QWidget,
)

from scientific_raw.gui.resources.icons import lucide_icon
from scientific_raw.gui.state import GuiSessionState


class ColorWbSection(QWidget):
    """White balance source, CCT/Tint controls (backend pending for free CCT), and DCP flags."""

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

        cct_row = QHBoxLayout()
        self.cct_slider = QSlider(Qt.Orientation.Horizontal)
        self.cct_slider.setRange(2000, 12000)
        self.cct_slider.setValue(5500)
        self.cct_spin = QDoubleSpinBox()
        self.cct_spin.setRange(2000.0, 12000.0)
        self.cct_spin.setSuffix(" K")
        self.cct_spin.setDecimals(0)
        self.cct_spin.setValue(5500.0)
        cct_row.addWidget(self.cct_slider, 1)
        cct_row.addWidget(self.cct_spin)
        layout.addRow("Temp. (K):", cct_row)

        self.tint_spin = QDoubleSpinBox()
        self.tint_spin.setRange(-100.0, 100.0)
        self.tint_spin.setValue(0.0)
        self.pick_wb_btn = QPushButton("Cuentagotas")
        self.pick_wb_btn.setIcon(lucide_icon("pipette", size=14))
        self.pick_wb_btn.setCheckable(True)
        self.pick_wb_btn.setEnabled(False)
        self.pick_wb_btn.setToolTip("Pendiente de conversor CCT/Tint libre en backend")
        tint_row = QHBoxLayout()
        tint_row.addWidget(self.tint_spin, 1)
        tint_row.addWidget(self.pick_wb_btn)
        layout.addRow("Matiz (Tint):", tint_row)

        self.hsm_check = QCheckBox("Aplicar HueSatMap (si disponible)")
        self.hsm_check.setChecked(True)
        self.look_check = QCheckBox("Aplicar LookTable (no por defecto)")
        self.tone_check = QCheckBox("Aplicar ToneCurve DCP (no por defecto)")
        layout.addRow(self.hsm_check)
        layout.addRow(self.look_check)
        layout.addRow(self.tone_check)

        note = QLabel("Nota: CCT libre requiere conectar target_cct / conversor en backend.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(note)

        self.wb_combo.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.cct_slider.valueChanged.connect(lambda v: self.cct_spin.setValue(float(v)))
        self.cct_spin.valueChanged.connect(lambda v: self.cct_slider.setValue(int(round(v))))
        self.cct_spin.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.tint_spin.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.hsm_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.look_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.tone_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))

    def _sync_to_state(self, *, refresh_preview: bool = False) -> None:
        p = self._state.params
        p.wb_mode = self.wb_combo.currentData()
        p.target_cct = float(self.cct_spin.value())
        p.tint = float(self.tint_spin.value())
        p.apply_hue_sat_map = self.hsm_check.isChecked()
        p.apply_look_table = self.look_check.isChecked()
        p.apply_tone_curve = self.tone_check.isChecked()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
