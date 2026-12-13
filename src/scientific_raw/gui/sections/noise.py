"""Accordion section: Optional CFA denoising."""

from __future__ import annotations

from PySide6.QtCore import Signal

from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState


class NoiseSection(QWidget):
    """Experimental CFA-NLM export controls and measured ROI diagnostics."""

    evaluate_requested = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.denoise_check = QCheckBox("Autorizar CFA-NLM")
        self.denoise_check.setToolTip("Autorizar reducción de ruido CFA-NLM.")
        self.source = QComboBox()
        self.source.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.source.addItem("Automático (puede quedar en bypass)", "AUTO")
        self.source.addItem("Manifiesto compatible", "MANIFEST")
        self.source.addItem("Manual: sigma por fase", "MANUAL")
        self.backend = QComboBox()
        self.backend.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.backend.addItem("CPU float64 (referencia)", "cpu")
        self.backend.addItem("GPU float32 (experimental)", "gpu")
        self.denoise_radius = QSpinBox()
        self.denoise_radius.setRange(0, 18)
        self.denoise_radius.setSingleStep(2)
        self.denoise_radius.setValue(10)
        self.denoise_strength = QDoubleSpinBox()
        self.denoise_strength.setRange(0.0, 1.0)
        self.denoise_strength.setSingleStep(0.1)
        self.denoise_strength.setValue(0.3)
        self.selectivity = QDoubleSpinBox()
        self.selectivity.setRange(0.1, 4.0)
        self.selectivity.setSingleStep(0.1)
        self.selectivity.setValue(0.8)
        self.patch_size = QSpinBox()
        self.patch_size.setRange(1, 31)
        self.patch_size.setSingleStep(2)
        self.patch_size.setValue(5)
        layout.addRow(self.denoise_check)
        layout.addRow("Origen:", self.source)
        layout.addRow("Ejecución:", self.backend)
        layout.addRow("Radio:", self.denoise_radius)
        self.denoise_radius.setToolTip("Radio RAW, expresado como entero par.")
        layout.addRow("Fuerza:", self.denoise_strength)
        layout.addRow("Selectividad:", self.selectivity)
        layout.addRow("Bloque:", self.patch_size)
        self.patch_size.setToolTip("Tamaño del bloque RAW, expresado como entero impar.")
        layout.addRow(QLabel("Sigmas"))
        sigma_grid = QGridLayout()
        self.sigmas: dict[str, QDoubleSpinBox] = {}
        for index, phase in enumerate(("R", "G1", "G2", "B")):
            spin = QDoubleSpinBox()
            spin.setDecimals(6)
            spin.setRange(0.0, 1.0)
            spin.setSingleStep(0.001)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            self.sigmas[phase] = spin
            sigma_grid.addWidget(QLabel(f"{phase}:"), (index // 2) * 2, index % 2)
            sigma_grid.addWidget(spin, (index // 2) * 2 + 1, index % 2)
        layout.addRow(sigma_grid)
        self.signal_min = QDoubleSpinBox()
        self.signal_max = QDoubleSpinBox()
        for spin in (self.signal_min, self.signal_max):
            spin.setDecimals(4)
            spin.setRange(0.0, 16.0)
        self.signal_max.setValue(1.0)
        layout.addRow(QLabel("Señal"))
        signal_grid = QGridLayout()
        signal_grid.addWidget(QLabel("Mínima:"), 0, 0)
        signal_grid.addWidget(QLabel("Máxima:"), 0, 1)
        signal_grid.addWidget(self.signal_min, 1, 0)
        signal_grid.addWidget(self.signal_max, 1, 1)
        layout.addRow(signal_grid)
        self.evaluate_button = QPushButton("Evaluar en carta")
        layout.addRow(self.evaluate_button)
        self.evaluate_button.clicked.connect(self.evaluate_requested.emit)
        note = QLabel("La vista previa no incluye denoise. La pestaña Ruido muestra el ensayo local de carta; "
                      "el revelado aplica la corrección a la imagen completa.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(note)

        self.denoise_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.source.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.backend.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_radius.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_strength.valueChanged.connect(
            lambda: self._sync_to_state(refresh_preview=False)
        )
        self.selectivity.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.patch_size.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        for spin in (*self.sigmas.values(), self.signal_min, self.signal_max):
            spin.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self._sync_to_state(refresh_preview=False)

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.denoise_enabled = self.denoise_check.isChecked()
        p.denoise_radius = self.denoise_radius.value()
        p.denoise_strength = float(self.denoise_strength.value())
        p.denoise_h = float(self.selectivity.value())
        p.denoise_patch_size = self.patch_size.value()
        p.denoise_source = self.source.currentData()
        p.denoise_backend = self.backend.currentData()
        for phase, spin in self.sigmas.items():
            setattr(p, f"denoise_sigma_{phase.lower()}", float(spin.value()))
            spin.setEnabled(p.denoise_source == "MANUAL")
        p.denoise_signal_min = float(self.signal_min.value())
        p.denoise_signal_max = float(self.signal_max.value())
        self.signal_min.setEnabled(p.denoise_source == "MANUAL")
        self.signal_max.setEnabled(p.denoise_source == "MANUAL")
        self._state.notify_params_changed(refresh_preview=refresh_preview)
