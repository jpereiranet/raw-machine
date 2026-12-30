"""Accordion section: Exposure and the single tone source selector."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.color.tone_source_status import (
    CHART_TONE_SOURCES,
    TONE_SOURCES,
    active_tone_source,
    tone_source_status,
)
from scientific_raw.gui.sections.fine_tuning import FineTuningControls
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "ToneSection"


class ToneSection(QWidget):
    """Exposure, and where the tone curve comes from: none, the profile or the chart."""

    tone_source_changed = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        # The word-wrapped status and the buttons stay outside the form: QFormLayout
        # underestimates the height of a wrapped spanning row and squashes what follows.
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)
        layout = QFormLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        root.addLayout(layout)

        self.ev_lbl = QLabel()
        self.ev_spin = bind_ui_id(QDoubleSpinBox(), "tone.ev_spin")
        self.ev_spin.setRange(-4.0, 4.0)
        self.ev_spin.setSingleStep(0.25)
        self.ev_spin.setSuffix(" EV")
        self.ev_spin.setValue(0.0)
        layout.addRow(self.ev_lbl, self.ev_spin)

        self.source_lbl = QLabel()
        self.tone_source_combo = bind_ui_id(QComboBox(), "tone.tone_source_combo")
        self.tone_source_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for source in TONE_SOURCES:
            self.tone_source_combo.addItem("", source)
        layout.addRow(self.source_lbl, self.tone_source_combo)

        self.source_status = QLabel()
        self.source_status.setWordWrap(True)
        root.addWidget(self.source_status)
        self._chart_model = "pchip"  # last chart model chosen

        self.fine_tuning = FineTuningControls(
            estimate_label="",
            apply_label="",
            applied_label="",
            estimate_tooltip="",
            apply_tooltip="",
        )
        root.addWidget(self.fine_tuning)

        self.retranslate_ui()
        self.ev_spin.valueChanged.connect(self._sync_to_state)
        self.tone_source_combo.currentIndexChanged.connect(self._on_source_selected)
        state.params_changed.connect(self.sync_from_state)
        state.raw_loaded.connect(lambda _report: self.sync_from_state())
        state.calibration_updated.connect(lambda _resolution: self.sync_from_state())
        self.sync_from_state()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.ev_lbl.setText(tr_ui(_CTX, "tone.ev_lbl", "Exposure:"))
        self.source_lbl.setText(tr_ui(_CTX, "tone.source_lbl", "Tone source:"))
        texts = (
            tr_ui(_CTX, "tone.tone_source_combo.opt_off", "None"),
            tr_ui(_CTX, "tone.tone_source_combo.opt_profile", "Profile curve (.cal / DCP)"),
            tr_ui(_CTX, "tone.tone_source_combo.opt_pchip", "Chart: monotonic PCHIP curve"),
            tr_ui(_CTX, "tone.tone_source_combo.opt_scalar", "Chart: scalar gain (1 param.)"),
        )
        with QSignalBlocker(self.tone_source_combo):
            for index, text in enumerate(texts):
                self.tone_source_combo.setItemText(index, text)
        self.tone_source_combo.setToolTip(
            tr_ui(
                _CTX,
                "tone.tone_source_combo.tooltip",
                "One tone adjustment at a time: the curve stored in the profile, "
                "or one fitted on the chart of this capture.",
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
        self._sync_status()

    def source(self) -> str:
        return self.tone_source_combo.currentData()

    def chart_model(self) -> str:
        return self._chart_model

    def set_source(self, source: str) -> None:
        """Choose a source as the user would."""
        self.tone_source_combo.setCurrentIndex(self.tone_source_combo.findData(source))

    def _on_source_selected(self) -> None:
        source = self.source()
        if source in CHART_TONE_SOURCES:
            self._chart_model = source
        p = self._state.params
        profile_toggled = p.apply_tone_curve != (source == "profile")
        p.apply_tone_curve = source == "profile"
        self.tone_source_changed.emit()
        if profile_toggled:  # choosing a chart model changes no pixel until it is applied
            self._state.notify_params_changed(refresh_preview=True)
        else:
            self._sync_status()

    def sync_from_state(self) -> None:
        """Show what the next development will use (MCP, recipes and resets change the state)."""
        p = self._state.params
        previous = self.source()
        source = active_tone_source(
            p.apply_tone_curve, self._state.chart_tone_nodes, self._state.chart_exposure_gain
        )
        if source == "off" and previous != "profile":
            source = previous  # a chart source that is chosen but not applied yet
        if source in CHART_TONE_SOURCES:
            self._chart_model = source
        with QSignalBlocker(self.tone_source_combo):
            self.tone_source_combo.setCurrentIndex(self.tone_source_combo.findData(source))
        if source == "profile" and previous != "profile":
            self.tone_source_changed.emit()  # the profile curve replaces any chart adjustment
        self._sync_status()

    def _sync_status(self) -> None:
        state = self._state
        p = state.params
        status = tone_source_status(
            state.manifest_path,
            state.profile_path,
            state.inspection,
            state.engine_color_source(),
            p.mode,
        )
        selected = self.source()
        profile = status["profile"]
        index = self.tone_source_combo.findData("profile")
        offered = profile["available"] or selected == "profile"
        self.tone_source_combo.model().item(index).setEnabled(offered)
        lines = []
        if not profile["available"] and profile["reason"] != "NO_PROFILE":
            lines.append(
                tr_ui(
                    _CTX, "tone.source_status.profile", "Profile curve not usable: {reason}"
                ).format(reason=self._reason(profile["reason"]))
            )
        if selected == "profile" and p.mode != "standard":
            lines.append(
                tr_ui(
                    _CTX,
                    "tone.source_status.needs_fine_tuning",
                    "The profile curve needs Fine Tuning mode.",
                )
            )
        self.source_status.setText("\n".join(lines))
        self.source_status.setVisible(bool(lines))
        self.fine_tuning.setVisible(selected in CHART_TONE_SOURCES)

    @staticmethod
    def _reason(code: str) -> str:
        texts = {
            "NO_TONE_CURVE": tr_ui(_CTX, "tone.reason.no_curve", "it has no tone curve"),
            "CURVE_NOT_DELIVERED": tr_ui(
                _CTX, "tone.reason.not_delivered", "this color source does not carry the curve data"
            ),
            "PROFILE_NOT_USABLE": tr_ui(
                _CTX, "tone.reason.not_usable", "the profile cannot be read"
            ),
        }
        return texts.get(code, code)

    def _sync_to_state(self) -> None:
        p = self._state.params
        p.exposure_ev = float(self.ev_spin.value())
        self._state.notify_params_changed(refresh_preview=True)
