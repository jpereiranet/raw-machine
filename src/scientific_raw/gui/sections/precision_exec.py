"""Accordion section: Numerical precision and task execution status."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker
from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QWidget

from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "PrecisionExecSection"


class PrecisionExecSection(QWidget):
    """Select internal floating-point precision (float64 reference vs float32)."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.precision_lbl = QLabel()
        self.precision_combo = bind_ui_id(QComboBox(), "precision.precision_combo")
        self.precision_combo.addItem("", "float64")
        self.precision_combo.addItem("", "float32")
        layout.addRow(self.precision_lbl, self.precision_combo)

        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.note_label)

        self.retranslate_ui()
        self.precision_combo.currentIndexChanged.connect(self._sync_to_state)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.precision_lbl.setText(tr_ui(_CTX, "precision.precision_lbl", "Precision:"))
        with QSignalBlocker(self.precision_combo):
            self.precision_combo.setItemText(
                0,
                tr_ui(
                    _CTX,
                    "precision.precision_combo.opt_float64",
                    "float64 (scientific reference)",
                ),
            )
            self.precision_combo.setItemText(
                1,
                tr_ui(
                    _CTX,
                    "precision.precision_combo.opt_float32",
                    "float32 (production / lower RAM)",
                ),
            )
        self.note_label.setText(
            tr_ui(_CTX, "precision.note_label", "Preview always runs in fast float32.")
        )

    def _sync_to_state(self) -> None:
        self._state.params.target_dtype = self.precision_combo.currentData()
        self._state.notify_params_changed(refresh_preview=False)
