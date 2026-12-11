"""Accordion section: Optical corrections (lateral chromatic aberration)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFormLayout,
    QPushButton,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState
from scientific_raw.gui.sections.fine_tuning import _FINE_TUNING_BUTTON_STYLE


class OpticsSection(QWidget):
    """Controls for optics.lca_* corrections."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.lca_check = QPushButton("Corrección LCA Automatica")
        self.lca_check.setCheckable(True)
        self.lca_check.setStyleSheet(_FINE_TUNING_BUTTON_STYLE)
        layout.addRow(self.lca_check)

        self.lca_check.setToolTip("Disponible con demosaicing bilineal o Malvar; diagnóstico en la pestaña LCA.")
        self.lca_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=True))

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.lca_enabled = self.lca_check.isChecked()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
