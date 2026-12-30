"""Accordion section: mild multiscale sharpening, applied in calibrated mode only."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QWidget,
)

from scientific_raw.detail.sharpen import LIMITS
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "SharpnessSection"
_PER_UNIT = 100  # slider positions for one unit of a value


class SharpnessSection(QWidget):
    """Amount 0 leaves the development untouched; there is no separate switch.

    Each value has a slider and a number; the number is the parameter, the slider a way to
    set it.
    """

    loupe_requested = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(6)
        layout.setColumnStretch(1, 1)

        self.mode_hint = bind_ui_id(QLabel(), "sharpen.mode_hint")
        self.mode_hint.setWordWrap(True)
        self.mode_hint.setStyleSheet("color: #fbbf24; font-size: 11px;")
        layout.addWidget(self.mode_hint, 0, 0, 1, 3)
        self.amount = bind_ui_id(QDoubleSpinBox(), "sharpen.amount")
        self.radius = bind_ui_id(QDoubleSpinBox(), "sharpen.radius")
        self.noise_threshold = bind_ui_id(QDoubleSpinBox(), "sharpen.noise_threshold")
        self.halo_limit = bind_ui_id(QDoubleSpinBox(), "sharpen.halo_limit")
        self._fields = {
            "amount": self.amount,
            "radius": self.radius,
            "noise_threshold": self.noise_threshold,
            "halo_limit": self.halo_limit,
        }
        self.amount_lbl = QLabel()
        self.radius_lbl = QLabel()
        self.noise_threshold_lbl = QLabel()
        self.halo_limit_lbl = QLabel()
        labels = (self.amount_lbl, self.radius_lbl, self.noise_threshold_lbl, self.halo_limit_lbl)
        steps = {"amount": 0.05, "radius": 0.1, "noise_threshold": 0.25, "halo_limit": 0.05}
        self.sliders: dict[str, QSlider] = {}
        rows = zip(labels, self._fields.items(), strict=True)
        for row, (label, (name, spin)) in enumerate(rows, 1):
            low, high = LIMITS[name]
            spin.setRange(low, high)
            spin.setSingleStep(steps[name])
            spin.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )  # just the digits
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(round(low * _PER_UNIT), round(high * _PER_UNIT))
            slider.setSingleStep(round(steps[name] * _PER_UNIT))
            slider.setPageStep(2 * round(steps[name] * _PER_UNIT))
            slider.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            slider.setMinimumWidth(60)
            self.sliders[name] = slider
            layout.addWidget(label, row, 0)
            layout.addWidget(slider, row, 1)
            layout.addWidget(spin, row, 2)
        self.loupe_button = bind_ui_id(QPushButton(), "sharpen.loupe_button")
        self.loupe_button.clicked.connect(self.loupe_requested.emit)
        layout.addWidget(self.loupe_button, 5, 0, 1, 3)
        self.note_label = bind_ui_id(QLabel(), "sharpen.note")
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addWidget(self.note_label, 6, 0, 1, 3)

        self.sync_from_state()
        self.retranslate_ui()
        for name, spin in self._fields.items():
            spin.valueChanged.connect(self._sync_to_state)
            self.sliders[name].valueChanged.connect(
                lambda position, spin=spin: spin.setValue(position / _PER_UNIT)
            )
        state.params_changed.connect(self.sync_mode)
        self.sync_mode()

    def sync_from_state(self) -> None:
        """Show the session values, for recipes and agent changes."""
        for name, spin in self._fields.items():
            with QSignalBlocker(spin):
                spin.setValue(getattr(self._state.params, f"sharpen_{name}"))
            self._follow(name)

    def _follow(self, name: str) -> None:
        """Move the slider to its number without announcing a change."""
        with QSignalBlocker(self.sliders[name]):
            self.sliders[name].setValue(round(self._fields[name].value() * _PER_UNIT))

    def sync_mode(self) -> None:
        """Enable the controls only in the mode that applies the correction."""
        calibrated = self._state.params.mode == "standard"
        self.mode_hint.setVisible(not calibrated)
        for widget in (*self._fields.values(), *self.sliders.values(), self.loupe_button):
            widget.setEnabled(calibrated)

    def _sync_to_state(self) -> None:
        for name, spin in self._fields.items():
            setattr(self._state.params, f"sharpen_{name}", float(spin.value()))
            self._follow(name)
        self._state.notify_params_changed(refresh_preview=False)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.mode_hint.setText(
            tr_ui(_CTX, "sharpen.mode_hint", "Sharpening applies only in Fine Tuning mode.")
        )
        self.amount_lbl.setText(tr_ui(_CTX, "sharpen.amount_lbl", "Amount:"))
        self.radius_lbl.setText(tr_ui(_CTX, "sharpen.radius_lbl", "Radius (px):"))
        self.noise_threshold_lbl.setText(
            tr_ui(_CTX, "sharpen.noise_threshold_lbl", "Noise threshold (σ):")
        )
        self.halo_limit_lbl.setText(tr_ui(_CTX, "sharpen.halo_limit_lbl", "Halo limit:"))
        amount_tip = tr_ui(
            _CTX,
            "sharpen.amount.tooltip",
            "Strength of the enhancement. 0 leaves the image untouched.",
        )
        radius_tip = tr_ui(
            _CTX,
            "sharpen.radius.tooltip",
            "Size of the detail to reinforce: finer below 1, coarser above.",
        )
        noise_tip = tr_ui(
            _CTX,
            "sharpen.noise_threshold.tooltip",
            "Detail below this many times the noise is left as it is.",
        )
        halo_tip = tr_ui(
            _CTX,
            "sharpen.halo_limit.tooltip",
            "How much overshoot beside edges is held back. 1 allows none.",
        )
        tips = (amount_tip, radius_tip, noise_tip, halo_tip)
        for name, tip in zip(self._fields, tips, strict=True):
            self._fields[name].setToolTip(tip)
            self.sliders[name].setToolTip(tip)
        self.loupe_button.setText(tr_ui(_CTX, "sharpen.loupe_button", "Loupe 100%"))
        self.note_label.setText(
            tr_ui(
                _CTX,
                "sharpen.note",
                "The fast preview does not show sharpening. See it in the loupe, in HFP or in the "
                "exported file.",
            )
        )
