"""Accordion section: Optional denoising, lateral CA, and authorized exposure gain."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState


class OpticsNoiseToneSection(QWidget):
    """Controls for noise.denoise_cfa, optics.lca_*, and tone.exposure_gain."""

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

        self.lca_check = QCheckBox("Corrección LCA (aberración cromática)")
        self.lca_domain_combo = QComboBox()
        self.lca_domain_combo.addItem("Dominio CFA", "cfa")
        self.lca_domain_combo.addItem("Dominio RGB", "rgb")
        layout.addRow(self.lca_check)
        layout.addRow("Dominio LCA:", self.lca_domain_combo)

        self.ev_spin = QDoubleSpinBox()
        self.ev_spin.setRange(-4.0, 4.0)
        self.ev_spin.setSingleStep(0.25)
        self.ev_spin.setSuffix(" EV")
        self.ev_spin.setValue(0.0)
        self.ev_auth_check = QCheckBox("Autorizar ganancia en export (CAL-007)")
        layout.addRow("Exposición:", self.ev_spin)
        layout.addRow(self.ev_auth_check)

        note = QLabel("En modo strict, ruido y ganancia requieren autorización explícita.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(note)

        self.denoise_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_radius.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_strength.valueChanged.connect(
            lambda: self._sync_to_state(refresh_preview=False)
        )
        self.lca_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.lca_domain_combo.currentIndexChanged.connect(
            lambda: self._sync_to_state(refresh_preview=False)
        )
        self.ev_spin.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.ev_auth_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.denoise_enabled = self.denoise_check.isChecked()
        p.denoise_radius = self.denoise_radius.value()
        p.denoise_strength = float(self.denoise_strength.value())
        p.lca_enabled = self.lca_check.isChecked()
        p.lca_domain = self.lca_domain_combo.currentData()
        p.exposure_ev = float(self.ev_spin.value())
        p.exposure_authorized = self.ev_auth_check.isChecked()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
