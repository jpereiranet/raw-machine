"""Reusable Fine Tuning toggle + reset control block for calibration sections."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.i18n import tr_ui

_CTX = "FineTuningControls"

_FINE_TUNING_BUTTON_STYLE = (
    "QPushButton {"
    " background-color: #323236;"
    " color: #ebebeb;"
    " border: 1px solid #4a4a50;"
    " border-radius: 4px;"
    " padding: 5px 14px;"
    "}"
    "QPushButton:hover {"
    " background-color: #3c3c42;"
    " border-color: #606068;"
    "}"
    "QPushButton:pressed {"
    " background-color: #2a2a2e;"
    "}"
    "QPushButton:disabled {"
    " color: #6b7280;"
    " background-color: #27272a;"
    " border: 1px solid #35353a;"
    "}"
    "QPushButton:checked {"
    " background-color: #166534;"
    " color: #ffffff;"
    " font-weight: 600;"
    " border: 1px solid #22c55e;"
    " border-radius: 4px;"
    " padding: 5px 14px;"
    "}"
)


class FineTuningControls(QWidget):
    """Bottom Fine Tuning block with a state-mutating Estimate/Apply toggle and Reset."""

    estimate_requested = Signal()
    apply_toggled = Signal(bool)
    reset_requested = Signal()
    strict_blocked = Signal()

    def __init__(
        self,
        *,
        estimate_label: str,
        apply_label: str,
        applied_label: str,
        estimate_tooltip: str,
        apply_tooltip: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._estimate_label = estimate_label
        self._apply_label = apply_label
        self._applied_label = applied_label
        self._estimate_tooltip = estimate_tooltip
        self._apply_tooltip = apply_tooltip
        self._has_measurement = False
        self._has_candidate = False
        self._is_applied = False
        self._is_standard = False
        self._estimate_on_click = False
        # Sections without a chart measurement may narrow what the two buttons allow.
        self._can_act: bool | None = None
        self._can_reset: bool | None = None
        self._tooltips: tuple[str, str] | None = None  # (action disabled, reset)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(6)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        self.action_button = QPushButton(estimate_label)
        self.action_button.setStyleSheet(_FINE_TUNING_BUTTON_STYLE)
        self.reset_button = QPushButton()
        self.reset_button.setStyleSheet(_FINE_TUNING_BUTTON_STYLE)
        self._update_button_heights()

        row.addWidget(self.action_button, 1)
        row.addWidget(self.reset_button, 0)
        layout.addLayout(row)

        self.action_button.pressed.connect(self._on_action_pressed)
        self.action_button.clicked.connect(self._on_action_clicked)
        self.action_button.toggled.connect(self._on_action_toggled)
        self.reset_button.clicked.connect(lambda _checked=False: self.reset_requested.emit())

        self.retranslate_ui()

    def set_texts(
        self,
        *,
        estimate_label: str,
        apply_label: str,
        applied_label: str,
        estimate_tooltip: str,
        apply_tooltip: str,
    ) -> None:
        self._estimate_label = estimate_label
        self._apply_label = apply_label
        self._applied_label = applied_label
        self._estimate_tooltip = estimate_tooltip
        self._apply_tooltip = apply_tooltip
        self.retranslate_ui()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        elif event.type() in (QEvent.Type.FontChange, QEvent.Type.ApplicationFontChange):
            self._update_button_heights()
        super().changeEvent(event)

    def _update_button_heights(self) -> None:
        if not hasattr(self, "reset_button"):
            return
        for button in (self.action_button, self.reset_button):
            button.setMinimumHeight(button.fontMetrics().height() + 16)

    def retranslate_ui(self) -> None:
        self.reset_button.setText(tr_ui(_CTX, "fine_tuning.reset_btn", "Reset"))
        self.sync_state(
            has_measurement=self._has_measurement,
            has_candidate=self._has_candidate,
            is_applied=self._is_applied,
            is_standard=self._is_standard,
            can_act=self._can_act,
            can_reset=self._can_reset,
            tooltips=self._tooltips,
        )

    def _on_action_pressed(self) -> None:
        # What the button said when pressed: turning a change off may leave no candidate,
        # and that same click must not estimate again.
        self._estimate_on_click = not self._has_candidate

    def _on_action_clicked(self, _checked: bool = False) -> None:
        if self._estimate_on_click:
            self.estimate_requested.emit()
        elif not self._is_standard:
            self.strict_blocked.emit()

    def _on_action_toggled(self, checked: bool) -> None:
        if self._has_candidate and self._is_standard:
            self.apply_toggled.emit(checked)

    def sync_state(
        self,
        *,
        has_measurement: bool,
        has_candidate: bool,
        is_applied: bool,
        is_standard: bool,
        can_act: bool | None = None,
        can_reset: bool | None = None,
        tooltips: tuple[str, str] | None = None,
    ) -> None:
        """Update button text, checkable state, enabled state, and tooltips.

        ``can_act`` and ``can_reset`` override what follows from the state, and ``tooltips``
        (disabled action, reset) replace the ones that speak of the chart measurement.
        """
        self._can_act, self._can_reset, self._tooltips = can_act, can_reset, tooltips
        self._has_measurement = has_measurement
        self._has_candidate = has_candidate
        self._is_applied = is_applied
        self._is_standard = is_standard
        self.action_button.blockSignals(True)
        try:
            if not has_measurement:
                self.action_button.setCheckable(False)
                self.action_button.setChecked(False)
                self.action_button.setText(self._estimate_label)
                self.action_button.setEnabled(False)
                msg_need_cfa = tr_ui(
                    _CTX, "fine_tuning.tooltip_need_cfa", "Run CFA measurement first"
                )
                self.action_button.setToolTip(msg_need_cfa)
                self.reset_button.setEnabled(False)
                self.reset_button.setToolTip(msg_need_cfa)
            elif not has_candidate:
                self.action_button.setCheckable(False)
                self.action_button.setChecked(False)
                self.action_button.setText(self._estimate_label)
                self.action_button.setEnabled(True)
                self.action_button.setToolTip(self._estimate_tooltip)
                self.reset_button.setEnabled(False)
                self.reset_button.setToolTip(
                    tr_ui(_CTX, "fine_tuning.tooltip_no_changes", "No changes to reset")
                )
            else:
                self.action_button.setCheckable(is_standard)
                self.action_button.setChecked(is_applied if is_standard else False)
                self.action_button.setText(
                    self._applied_label if (is_applied and is_standard) else self._apply_label
                )
                self.action_button.setEnabled(True)
                if is_standard:
                    self.action_button.setToolTip(self._apply_tooltip)
                else:
                    self.action_button.setToolTip(
                        tr_ui(
                            _CTX,
                            "fine_tuning.tooltip_switch_calibrated",
                            "Candidate ready; switch Mode to 'Fine Tuning' in 1. Input & Calibration to apply.",
                        )
                    )
                self.reset_button.setEnabled(True)
                self.reset_button.setToolTip(
                    tr_ui(
                        _CTX,
                        "fine_tuning.tooltip_reset",
                        "Clear the change and reset the image",
                    )
                )
            if can_act is not None:
                self.action_button.setEnabled(can_act)
            if can_reset is not None:
                self.reset_button.setEnabled(can_reset)
            if tooltips is not None:
                if not self.action_button.isEnabled():
                    self.action_button.setToolTip(tooltips[0])
                self.reset_button.setToolTip(tooltips[1])
        finally:
            self.action_button.blockSignals(False)
