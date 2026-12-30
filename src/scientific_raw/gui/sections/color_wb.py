"""Accordion section: color source, white balance source and DCP profile layers."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QWidget,
)

from scientific_raw.color.color_source_status import color_source_status
from scientific_raw.gui.sections.fine_tuning import FineTuningControls
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "ColorWbSection"


class ColorWbSection(QWidget):
    """Color source, white balance source and DCP profile flags."""

    color_source_selected = Signal(str)

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.color_source_lbl = QLabel()
        self.color_source_combo = bind_ui_id(QComboBox(), "input.color_source_combo")
        for source in ("auto", "cal", "dcp", "catalog"):
            self.color_source_combo.addItem(source, source)
        layout.addRow(self.color_source_lbl, self.color_source_combo)

        self.wb_lbl = QLabel()
        self.wb_combo = bind_ui_id(QComboBox(), "color_wb.wb_combo")
        self.wb_combo.addItem("", "evaluator")
        self.wb_combo.addItem("", "measured")
        self.wb_combo.addItem("", "camera")
        layout.addRow(self.wb_lbl, self.wb_combo)

        self.hsm_check = bind_ui_id(QCheckBox(), "color_wb.hsm_check")
        self.hsm_check.setChecked(True)
        self.look_check = bind_ui_id(QCheckBox(), "color_wb.look_check")
        self.baseline_check = bind_ui_id(QCheckBox(), "color_wb.baseline_check")
        layout.addRow(self.hsm_check)
        layout.addRow(self.look_check)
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
        self.color_source_combo.currentIndexChanged.connect(
            lambda _index: self.color_source_selected.emit(self.color_source_combo.currentData())
        )
        self._state.params_changed.connect(self.sync_color_source)
        self.wb_combo.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.hsm_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.look_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=True))
        self.baseline_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=True))

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.color_source_lbl.setText(tr_ui(_CTX, "input.color_source_lbl", "Color source:"))
        with QSignalBlocker(self.color_source_combo):
            for index, text in enumerate(
                (
                    tr_ui(_CTX, "input.color_source.opt_auto", "Automatic"),
                    tr_ui(_CTX, "input.color_source.opt_cal", "CAL"),
                    tr_ui(_CTX, "input.color_source.opt_dcp", "DCP"),
                    tr_ui(_CTX, "input.color_source.opt_catalog", "Camera database"),
                )
            ):
                self.color_source_combo.setItemText(index, text)
        self.color_source_combo.setToolTip(
            tr_ui(
                _CTX,
                "input.color_source.tooltip",
                "Automatic uses the CAL, then the DCP. Without them, Fine Tuning mode uses downloaded "
                "camera data; Calibrated (scientific) mode only if you choose it. "
                "Camera data is downloaded in 1. Input & Calibration.",
            )
        )
        self.sync_color_source()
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
        self.hsm_check.setText(tr_ui(_CTX, "color_wb.hsm_check", "Apply HueSatMap (if available)"))
        self.look_check.setText(
            tr_ui(_CTX, "color_wb.look_check", "Apply LookTable (off by default)")
        )
        self.baseline_check.setText(
            tr_ui(_CTX, "color_wb.baseline_check", "Apply BaselineExposure (off by default)")
        )
        for check in (self.look_check, self.baseline_check):
            check.setToolTip(
                tr_ui(
                    _CTX,
                    "color_wb.layers.tooltip",
                    "Changes the colorimetry on purpose; export needs Fine Tuning mode.",
                )
            )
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

    def sync_color_source(self) -> None:
        """Show the selected source and offer only those that can be used."""
        status = color_source_status(
            self._state.manifest_path, self._state.profile_path, self._state.inspection
        )
        selected = self._state.params.color_source
        with QSignalBlocker(self.color_source_combo):
            for index in range(self.color_source_combo.count()):
                source = self.color_source_combo.itemData(index)
                self.color_source_combo.model().item(index).setEnabled(
                    status[source]["available"] or source == selected
                )
            self.color_source_combo.setCurrentIndex(self.color_source_combo.findData(selected))

    def _sync_to_state(self, *, refresh_preview: bool = False) -> None:
        p = self._state.params
        p.wb_mode = self.wb_combo.currentData()
        p.apply_hue_sat_map = self.hsm_check.isChecked()
        p.apply_look_table = self.look_check.isChecked()
        p.apply_baseline_exposure = self.baseline_check.isChecked()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
