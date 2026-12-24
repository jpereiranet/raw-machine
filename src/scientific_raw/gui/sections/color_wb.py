"""Accordion section: White balance source and DCP profile layers."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QWidget,
)

from scientific_raw.gui.sections.fine_tuning import FineTuningControls
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "ColorWbSection"


class ColorWbSection(QWidget):
    """White balance source and DCP profile flags."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.wb_lbl = QLabel()
        self.wb_combo = bind_ui_id(QComboBox(), "color_wb.wb_combo")
        self.wb_combo.addItem("", "evaluator")
        self.wb_combo.addItem("", "measured")
        self.wb_combo.addItem("", "camera")
        layout.addRow(self.wb_lbl, self.wb_combo)

        self.hsm_check = bind_ui_id(QCheckBox(), "color_wb.hsm_check")
        self.hsm_check.setChecked(True)
        self.look_check = bind_ui_id(QCheckBox(), "color_wb.look_check")
        self.tone_check = bind_ui_id(QCheckBox(), "color_wb.tone_check")
        self.baseline_check = bind_ui_id(QCheckBox(), "color_wb.baseline_check")
        layout.addRow(self.hsm_check)
        layout.addRow(self.look_check)
        layout.addRow(self.tone_check)
        layout.addRow(self.baseline_check)

        self.fine_tuning = FineTuningControls(
            estimate_label="",
            apply_label="",
            applied_label="",
            estimate_tooltip="",
            apply_tooltip="",
        )
        layout.addRow(self.fine_tuning)

        self.retranslate_ui()
        self.wb_combo.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.hsm_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.look_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.tone_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.baseline_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=True))

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.wb_lbl.setText(tr_ui(_CTX, "color_wb.wb_lbl", "WB source:"))
        with QSignalBlocker(self.wb_combo):
            self.wb_combo.setItemText(
                0, tr_ui(_CTX, "color_wb.wb_combo.opt_evaluator", "Evaluator (nominal profile)")
            )
            self.wb_combo.setItemText(
                1, tr_ui(_CTX, "color_wb.wb_combo.opt_measured", "Measured (JSON measured_neutral)")
            )
            self.wb_combo.setItemText(
                2, tr_ui(_CTX, "color_wb.wb_combo.opt_camera", "Camera (EXIF)")
            )
        self.hsm_check.setText(
            tr_ui(_CTX, "color_wb.hsm_check", "Apply HueSatMap (if available)")
        )
        self.look_check.setText(
            tr_ui(_CTX, "color_wb.look_check", "Apply LookTable (off by default)")
        )
        self.tone_check.setText(
            tr_ui(_CTX, "color_wb.tone_check", "Apply DCP ToneCurve (off by default)")
        )
        self.baseline_check.setText(
            tr_ui(_CTX, "color_wb.baseline_check", "Apply BaselineExposure (off by default)")
        )
        for check in (self.look_check, self.tone_check, self.baseline_check):
            check.setToolTip(tr_ui(_CTX, "color_wb.layers.tooltip",
                                   "Changes the colorimetry on purpose; export needs calibrated mode."))
        self.fine_tuning.set_texts(
            estimate_label=tr_ui(_CTX, "color_wb.fine_tuning_btn", "Estimate WB"),
            apply_label=tr_ui(_CTX, "color_wb.fine_tuning_btn_apply", "Apply WB"),
            applied_label=tr_ui(_CTX, "color_wb.fine_tuning_btn_applied", "WB applied ✓"),
            estimate_tooltip=tr_ui(
                _CTX,
                "color_wb.fine_tuning_btn.tooltip_est",
                "Compute a WB proposal from the CFA chart measurement.",
            ),
            apply_tooltip=tr_ui(
                _CTX,
                "color_wb.fine_tuning_btn.tooltip_apply",
                "Apply the estimated candidate WB to preview and export.",
            ),
        )

    def _sync_to_state(self, *, refresh_preview: bool = False) -> None:
        p = self._state.params
        p.wb_mode = self.wb_combo.currentData()
        p.apply_hue_sat_map = self.hsm_check.isChecked()
        p.apply_look_table = self.look_check.isChecked()
        p.apply_tone_curve = self.tone_check.isChecked()
        p.apply_baseline_exposure = self.baseline_check.isChecked()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
