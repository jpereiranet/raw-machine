"""Accordion section: Numerical precision and task execution status."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QWidget

from scientific_raw.gui.state import GuiSessionState


class PrecisionExecSection(QWidget):
    """Select internal floating-point precision (float64 reference vs float32)."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.precision_combo = QComboBox()
        self.precision_combo.addItem("float64 (referencia científica)", "float64")
        self.precision_combo.addItem("float32 (producción / menor RAM)", "float32")
        layout.addRow("Precisión:", self.precision_combo)

        note = QLabel("La vista previa siempre se ejecuta en float32 rápido.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(note)

        self.precision_combo.currentIndexChanged.connect(self._sync_to_state)

    def _sync_to_state(self) -> None:
        self._state.params.target_dtype = self.precision_combo.currentData()
        self._state.notify_params_changed(refresh_preview=False)
