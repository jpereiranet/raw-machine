"""Accordion section: Optical corrections (lateral chromatic aberration)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState


class OpticsSection(QWidget):
    """Controls for optics.lca_* corrections."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.lca_check = QCheckBox("Corrección LCA (aberración cromática)")
        self.lca_domain_combo = QComboBox()
        self.lca_domain_combo.addItem("Dominio CFA", "cfa")
        self.lca_domain_combo.addItem("Dominio RGB", "rgb")
        layout.addRow(self.lca_check)
        layout.addRow("Dominio LCA:", self.lca_domain_combo)

        self.lca_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.lca_domain_combo.currentIndexChanged.connect(
            lambda: self._sync_to_state(refresh_preview=False)
        )

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.lca_enabled = self.lca_check.isChecked()
        p.lca_domain = self.lca_domain_combo.currentData()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
