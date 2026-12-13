"""Accordion section: Exposure and tonal gain controls."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Signal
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
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "ToneSection"


class ToneSection(QWidget):
    """Controls for preview exposure and authorized tone.exposure_gain."""

    tone_model_changed = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.ev_lbl = QLabel()
        self.ev_spin = bind_ui_id(QDoubleSpinBox(), "tone.ev_spin")
        self.ev_spin.setRange(-4.0, 4.0)
        self.ev_spin.setSingleStep(0.25)
        self.ev_spin.setSuffix(" EV")
        self.ev_spin.setValue(0.0)
        self.ev_auth_check = bind_ui_id(QCheckBox(), "tone.ev_auth_check")
        layout.addRow(self.ev_lbl, self.ev_spin)
        layout.addRow(self.ev_auth_check)

        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.note_label)

        self.model_lbl = QLabel()
        self.tone_model_combo = bind_ui_id(QComboBox(), "tone.tone_model_combo")
        self.tone_model_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.tone_model_combo.addItem("", "pchip")
        self.tone_model_combo.addItem("", "scalar_gain")
        layout.addRow(self.model_lbl, self.tone_model_combo)

        self.fine_tuning = FineTuningControls(
            estimate_label="",
            apply_label="",
            applied_label="",
            estimate_tooltip="",
            apply_tooltip="",
        )
        layout.addRow(self.fine_tuning)

        self.retranslate_ui()
        self.ev_spin.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.ev_auth_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.tone_model_combo.currentIndexChanged.connect(lambda _index: self.tone_model_changed.emit())

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.ev_lbl.setText(tr_ui(_CTX, "tone.ev_lbl", "Exposure:"))
        self.ev_auth_check.setText(tr_ui(_CTX, "tone.ev_auth_check", "Authorize gain"))
        self.ev_auth_check.setToolTip(
            tr_ui(
                _CTX,
                "tone.ev_auth_check.tooltip",
                "Authorize exposure gain during export (CAL-007).",
            )
        )
        self.note_label.setText(
            tr_ui(
                _CTX,
                "tone.note_label",
                "In strict mode, exposure gain during export requires explicit authorization.",
            )
        )
        self.model_lbl.setText(tr_ui(_CTX, "tone.model_lbl", "Model:"))
        with QSignalBlocker(self.tone_model_combo):
            self.tone_model_combo.setItemText(
                0,
                tr_ui(_CTX, "tone.tone_model_combo.opt_pchip", "Monotonic PCHIP curve"),
            )
            self.tone_model_combo.setItemText(
                1,
                tr_ui(_CTX, "tone.tone_model_combo.opt_scalar", "Scalar gain (1 param.)"),
            )
        self.tone_model_combo.setToolTip(
            tr_ui(
                _CTX,
                "tone.tone_model_combo.tooltip",
                "Scalar gain (1 parameter) avoids overfitting curves to small exposure offsets.",
            )
        )
        self.fine_tuning.set_texts(
            estimate_label=tr_ui(_CTX, "tone.fine_tuning_btn", "Estimate Tone"),
            apply_label=tr_ui(_CTX, "tone.fine_tuning_btn_apply", "Apply Tone"),
            applied_label=tr_ui(_CTX, "tone.fine_tuning_btn_applied", "Tone applied ✓"),
            estimate_tooltip=tr_ui(
                _CTX,
                "tone.fine_tuning_btn.tooltip_est",
                "Compute a candidate tonal curve or gain from CFA measurement.",
            ),
            apply_tooltip=tr_ui(
                _CTX,
                "tone.fine_tuning_btn.tooltip_apply",
                "Apply the candidate tonal curve or gain to preview and export.",
            ),
        )

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.exposure_ev = float(self.ev_spin.value())
        p.exposure_authorized = self.ev_auth_check.isChecked()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
