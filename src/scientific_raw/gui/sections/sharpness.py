"""Accordion section: mild multiscale sharpening, applied in calibrated mode only."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Signal
from PySide6.QtWidgets import QDoubleSpinBox, QFormLayout, QLabel, QPushButton, QWidget

from scientific_raw.detail.sharpen import LIMITS
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "SharpnessSection"


class SharpnessSection(QWidget):
    """Amount 0 leaves the development untouched; there is no separate switch."""

    loupe_requested = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.mode_hint = bind_ui_id(QLabel(), "sharpen.mode_hint")
        self.mode_hint.setWordWrap(True)
        self.mode_hint.setStyleSheet("color: #fbbf24; font-size: 11px;")
        layout.addRow(self.mode_hint)
        self.amount = bind_ui_id(QDoubleSpinBox(), "sharpen.amount")
        self.radius = bind_ui_id(QDoubleSpinBox(), "sharpen.radius")
        self.noise_threshold = bind_ui_id(QDoubleSpinBox(), "sharpen.noise_threshold")
        self.halo_limit = bind_ui_id(QDoubleSpinBox(), "sharpen.halo_limit")
        self._fields = {"amount": self.amount, "radius": self.radius,
                        "noise_threshold": self.noise_threshold, "halo_limit": self.halo_limit}
        steps = {"amount": 0.05, "radius": 0.1, "noise_threshold": 0.25, "halo_limit": 0.05}
        for name, spin in self._fields.items():
            spin.setRange(*LIMITS[name])
            spin.setSingleStep(steps[name])
        self.amount_lbl = QLabel()
        self.radius_lbl = QLabel()
        self.noise_threshold_lbl = QLabel()
        self.halo_limit_lbl = QLabel()
        layout.addRow(self.amount_lbl, self.amount)
        layout.addRow(self.radius_lbl, self.radius)
        layout.addRow(self.noise_threshold_lbl, self.noise_threshold)
        layout.addRow(self.halo_limit_lbl, self.halo_limit)
        self.loupe_button = bind_ui_id(QPushButton(), "sharpen.loupe_button")
        self.loupe_button.clicked.connect(self.loupe_requested.emit)
        layout.addRow(self.loupe_button)
        self.note_label = bind_ui_id(QLabel(), "sharpen.note")
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.note_label)

        self.sync_from_state()
        self.retranslate_ui()
        for spin in self._fields.values():
            spin.valueChanged.connect(self._sync_to_state)
        state.params_changed.connect(self.sync_mode)
        self.sync_mode()

    def sync_from_state(self) -> None:
        """Show the session values, for recipes and agent changes."""
        for name, spin in self._fields.items():
            with QSignalBlocker(spin):
                spin.setValue(getattr(self._state.params, f"sharpen_{name}"))

    def sync_mode(self) -> None:
        """Enable the controls only in the mode that applies the correction."""
        calibrated = self._state.params.mode == "standard"
        self.mode_hint.setVisible(not calibrated)
        for widget in (*self._fields.values(), self.loupe_button):
            widget.setEnabled(calibrated)

    def _sync_to_state(self) -> None:
        for name, spin in self._fields.items():
            setattr(self._state.params, f"sharpen_{name}", float(spin.value()))
        self._state.notify_params_changed(refresh_preview=False)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.mode_hint.setText(
            tr_ui(_CTX, "sharpen.mode_hint", "Sharpening applies only in Fine Tuning mode."))
        self.amount_lbl.setText(tr_ui(_CTX, "sharpen.amount_lbl", "Amount:"))
        self.radius_lbl.setText(tr_ui(_CTX, "sharpen.radius_lbl", "Radius (px):"))
        self.noise_threshold_lbl.setText(
            tr_ui(_CTX, "sharpen.noise_threshold_lbl", "Noise threshold (σ):"))
        self.halo_limit_lbl.setText(tr_ui(_CTX, "sharpen.halo_limit_lbl", "Halo limit:"))
        self.amount.setToolTip(tr_ui(
            _CTX, "sharpen.amount.tooltip", "Strength of the enhancement. 0 leaves the image untouched."))
        self.radius.setToolTip(tr_ui(
            _CTX, "sharpen.radius.tooltip", "Size of the detail to reinforce: finer below 1, coarser above."))
        self.noise_threshold.setToolTip(tr_ui(
            _CTX, "sharpen.noise_threshold.tooltip",
            "Detail below this many times the noise is left as it is."))
        self.halo_limit.setToolTip(tr_ui(
            _CTX, "sharpen.halo_limit.tooltip",
            "How much overshoot beside edges is held back. 1 allows none."))
        self.loupe_button.setText(tr_ui(_CTX, "sharpen.loupe_button", "Loupe 100%"))
        self.note_label.setText(tr_ui(
            _CTX, "sharpen.note",
            "The fast preview does not show sharpening. See it in the loupe, in HFP or in the "
            "exported file."))
