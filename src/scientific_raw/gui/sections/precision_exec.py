"""Accordion section: Numerical precision and task execution status."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker
from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QWidget

from scientific_raw.execution.backend import gpu_status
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

        self.backend_lbl = QLabel()
        self.backend_combo = bind_ui_id(QComboBox(), "precision.backend_combo")
        self.backend_combo.addItem("", "cpu")
        self.backend_combo.addItem("", "gpu")
        layout.addRow(self.backend_lbl, self.backend_combo)
        self.export_backend_lbl = QLabel()
        self.export_backend_combo = bind_ui_id(QComboBox(), "precision.export_backend_combo")
        self.export_backend_combo.addItem("", "cpu")
        self.export_backend_combo.addItem("", "gpu")
        layout.addRow(self.export_backend_lbl, self.export_backend_combo)
        self._gpu_error: str | None = None

        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.note_label)

        self.retranslate_ui()
        self.precision_combo.currentIndexChanged.connect(self._sync_to_state)
        self.backend_combo.currentIndexChanged.connect(self._sync_backend)
        self.export_backend_combo.currentIndexChanged.connect(self._sync_export_backend)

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
        self.backend_lbl.setText(tr_ui(_CTX, "precision.backend_lbl", "Preview engine:"))
        with QSignalBlocker(self.backend_combo):
            self.backend_combo.setItemText(
                0, tr_ui(_CTX, "precision.backend_combo.opt_cpu", "CPU")
            )
            self.backend_combo.setItemText(
                1, tr_ui(_CTX, "precision.backend_combo.opt_gpu", "GPU (NVIDIA CUDA)")
            )
        self.export_backend_lbl.setText(
            tr_ui(_CTX, "precision.export_backend_lbl", "Export engine:")
        )
        with QSignalBlocker(self.export_backend_combo):
            self.export_backend_combo.setItemText(
                0, tr_ui(_CTX, "precision.export_backend_combo.opt_cpu", "CPU")
            )
            self.export_backend_combo.setItemText(
                1,
                tr_ui(_CTX, "precision.export_backend_combo.opt_gpu", "GPU (CUDA, float32 only)"),
            )
        self._update_note()

    def _update_note(self) -> None:
        note = tr_ui(_CTX, "precision.note_label", "Preview always runs in fast float32.")
        if self._gpu_error:
            note += " " + tr_ui(
                _CTX, "precision.note_gpu_error", "GPU unavailable: {reason}"
            ).format(reason=self._gpu_error)
        self.note_label.setText(note)

    def _sync_backend(self) -> None:
        backend = self.backend_combo.currentData()
        self._gpu_error = None
        if backend == "gpu":
            status = gpu_status()
            if not status["available"]:
                self._gpu_error = str(status["reason"])
                backend = "cpu"
                with QSignalBlocker(self.backend_combo):
                    self.backend_combo.setCurrentIndex(0)
        self._update_note()
        if backend != self._state.preview_backend:
            self._state.preview_backend = backend
            self._state.notify_params_changed()

    def _sync_export_backend(self) -> None:
        backend = self.export_backend_combo.currentData()
        self._gpu_error = None
        if backend == "gpu":
            status = gpu_status()
            if not status["available"]:
                self._gpu_error = str(status["reason"])
                backend = "cpu"
                with QSignalBlocker(self.export_backend_combo):
                    self.export_backend_combo.setCurrentIndex(0)
        self._update_note()
        self._state.export_backend = backend

    def _sync_to_state(self) -> None:
        self._state.params.target_dtype = self.precision_combo.currentData()
        self._state.notify_params_changed(refresh_preview=False)
