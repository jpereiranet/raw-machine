"""Chart and reference selection for the measurement workflow."""
from __future__ import annotations

import json
from pathlib import Path
from importlib.resources import files

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.measurement.catalog import load_catalog
from scientific_raw.measurement.cgats import read_cgats
from scientific_raw.measurement.chart_geometry import CHART_ORIENTATIONS

_CTX = "ChartControls"


class StatusLabel(QLabel):
    """Keep the complete status available when its reserved space is exceeded."""

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)


class ChartControls(QWidget):
    """Select an external chart catalogue and a reference; analysis remains pending."""

    place_requested = Signal()
    auto_requested = Signal()
    measure_requested = Signal()
    reference_changed = Signal()
    visibility_changed = Signal(bool)
    sampling_changed = Signal(bool)
    orientation_changed = Signal(int)

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.catalog = None
        self.cgats_path: Path | None = None
        self.cgats_table = None
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(2)
        self.chart_combo = bind_ui_id(QComboBox(), "chart.chart_combo")
        # Long card labels must not push the Place button out of the column.
        self.chart_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.chart_combo.setMinimumContentsLength(14)
        self.orientation_combo = bind_ui_id(QComboBox(), "chart.orientation_combo")
        for degrees in CHART_ORIENTATIONS:
            self.orientation_combo.addItem(f"{degrees}°", degrees)
        self.hfp_button = bind_ui_id(QPushButton("High-Fidelity Preview"), "chart.hfp_button")
        self.place_button = bind_ui_id(QPushButton(), "chart.place_button")
        self.auto_button = bind_ui_id(QPushButton("Auto"), "chart.auto_button")
        self.measure_button = bind_ui_id(QPushButton(), "chart.measure_button")
        chart_row = QHBoxLayout()
        self.chart_lbl = QLabel()
        chart_row.addWidget(self.chart_lbl)
        chart_row.addWidget(self.chart_combo, 1)
        chart_row.addWidget(self.place_button)
        left.addLayout(chart_row)
        row = QHBoxLayout()
        row.addWidget(self.auto_button, 1)
        row.addWidget(self.orientation_combo)
        row.addWidget(self.measure_button, 1)
        left.addLayout(row)
        self.reference_label = QLabel()
        self.cgats_button = bind_ui_id(QPushButton("CGATS…"), "chart.cgats_button")
        self.reset_button = bind_ui_id(QPushButton(), "chart.reset_button")
        row_ref = QHBoxLayout()
        row_ref.addWidget(self.reference_label)
        row_ref.addWidget(self.cgats_button)
        row_ref.addWidget(self.reset_button)
        left.addLayout(row_ref)
        self.visibility_button = bind_ui_id(QPushButton(), "chart.visibility_button")
        self.visibility_button.setCheckable(True)
        self.visibility_button.toggled.connect(self._visibility_toggled)
        self.sample_button = bind_ui_id(QPushButton(), "chart.sample_button")
        self.sample_button.setCheckable(True)
        self.sample_button.toggled.connect(self._sampling_toggled)
        sample_row = QHBoxLayout()
        sample_row.addWidget(self.visibility_button)
        sample_row.addWidget(self.sample_button)
        left.addLayout(sample_row)
        self.status = StatusLabel("")
        self.status.setWordWrap(True)
        self.status.setFixedHeight(self.status.fontMetrics().lineSpacing() * 2)
        self.status.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._has_custom_status = False
        left.addWidget(self.status)
        left.addStretch()
        outer.addLayout(left, 1)
        right = QVBoxLayout()
        self.function_buttons_layout = right
        right.setContentsMargins(0, 0, 0, 0)
        right.addWidget(self.hfp_button)
        recipe_row = QHBoxLayout()
        self.save_recipe_button = bind_ui_id(QPushButton(), "chart.save_recipe_button")
        self.load_recipe_button = bind_ui_id(QPushButton(), "chart.load_recipe_button")
        recipe_row.addWidget(self.save_recipe_button, 1)
        recipe_row.addWidget(self.load_recipe_button, 1)
        right.addLayout(recipe_row)
        right.addStretch()
        outer.addLayout(right, 1)
        self.retranslate_ui()
        self._update_reference_style()
        self.place_button.clicked.connect(self.place_requested.emit)
        self.auto_button.clicked.connect(self.auto_requested.emit)
        self.measure_button.clicked.connect(self.measure_requested.emit)
        self.orientation_combo.currentIndexChanged.connect(
            lambda _index: self.orientation_changed.emit(self.orientation())
        )
        self.cgats_button.clicked.connect(self._select_cgats)
        self.reset_button.clicked.connect(self._use_manifest)
        state.calibration_updated.connect(self._sync_manifest)
        self._load_catalog(Path(str(files("scientific_raw.measurement").joinpath("card_catalog.json"))))

    def orientation(self) -> int:
        """Clockwise rotation of the chart inside its ROI, in degrees."""
        return int(self.orientation_combo.currentData() or 0)

    def set_orientation(self, degrees: int) -> None:
        index = self.orientation_combo.findData(int(degrees))
        if index >= 0:
            self.orientation_combo.setCurrentIndex(index)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.chart_lbl.setText(tr_ui(_CTX, "chart.chart_lbl", "Chart:"))
        self.place_button.setText(tr_ui(_CTX, "chart.place_button", "Place"))
        self.orientation_combo.setToolTip(
            tr_ui(_CTX, "chart.orientation_combo.tooltip", "Chart orientation (clockwise)")
        )
        self.measure_button.setText(tr_ui(_CTX, "chart.measure_button", "Measure CFA"))
        self.reference_label.setText(tr_ui(_CTX, "chart.reference_lbl", "Reference:"))
        self.reset_button.setText(tr_ui(_CTX, "chart.reset_button", "Use CAL"))
        if self.visibility_button.isChecked():
            self.visibility_button.setText(tr_ui(_CTX, "chart.visibility_show", "Show chart"))
        else:
            self.visibility_button.setText(tr_ui(_CTX, "chart.visibility_button", "Hide chart"))
        if self.sample_button.isChecked():
            self.sample_button.setText(tr_ui(_CTX, "chart.sample_clear", "Clear samples"))
        else:
            self.sample_button.setText(tr_ui(_CTX, "chart.sample_button", "Sample"))
        if not self._has_custom_status:
            self.status.setText(
                tr_ui(
                    _CTX,
                    "chart.status_pending",
                    "ROI, analysis, and application pending",
                )
            )
        self.save_recipe_button.setText(tr_ui(_CTX, "chart.save_recipe_button", "Save recipe"))
        self.load_recipe_button.setText(tr_ui(_CTX, "chart.load_recipe_button", "Load recipe"))
        self.load_recipe_button.setToolTip(
            tr_ui(
                _CTX,
                "chart.load_recipe_button.tooltip",
                "Check and load a recipe for the current RAW",
            )
        )

    def _load_catalog(self, path: Path) -> None:
        try:
            catalog = load_catalog(path)
        except (OSError, ValueError, UnicodeError) as exc:
            self._has_custom_status = True
            self.status.setText(
                tr_ui(_CTX, "chart.err_catalog_load", "Cannot load catalog: {exc}").format(
                    exc=exc
                )
            )
            return
        self.catalog = catalog
        self.chart_combo.clear()
        for chart in catalog.charts:
            self.chart_combo.addItem(chart.label, chart.id)
        self.chart_combo.setCurrentIndex(-1)
        self._sync_manifest()

    def _sync_manifest(self, *_args: object) -> None:
        self._update_reference_style()
        path = self.state.manifest_path
        if path is None or self.catalog is None:
            return
        try:
            if path.suffix.lower() == ".recipe":
                from scientific_raw.calibration.manifest import load_manifest_json
                from scientific_raw.provenance.develop_recipe import has_cal

                if not has_cal(path):
                    return
                doc, _ = load_manifest_json(path)
            elif path.stat().st_size > 16_000_000:
                raise ValueError(
                    tr_ui(_CTX, "chart.err_manifest_too_large", "manifest too large")
                )
            else:
                doc = json.loads(path.read_text(encoding="utf-8-sig"))
            chart_id = doc.get("reference_target", {}).get("catalog_card_id")
            index = self.chart_combo.findData(chart_id)
            if index >= 0:
                self.chart_combo.setCurrentIndex(index)
            else:
                self.chart_combo.setCurrentIndex(-1)
                self._has_custom_status = True
                self.status.setText(
                    tr_ui(
                        _CTX,
                        "chart.err_manifest_chart_missing",
                        "Manifest chart missing from catalog; manual selection required",
                    )
                )
        except (OSError, ValueError, AttributeError) as exc:
            self._has_custom_status = True
            self.status.setText(
                tr_ui(_CTX, "chart.err_manifest_chart_read", "Cannot read manifest chart: {exc}").format(
                    exc=exc
                )
            )

    def _select_cgats(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr_ui(_CTX, "chart.dlg_select_cgats", "Select CGATS reference"),
            "",
            tr_ui(
                _CTX,
                "chart.filter_cgats",
                "CGATS (*.txt *.cgats *.ti3 *.it8);;All (*.*)",
            ),
        )
        if path:
            try:
                table = read_cgats(Path(path))
            except (OSError, ValueError, UnicodeError) as exc:
                self._has_custom_status = True
                self.status.setText(
                    tr_ui(_CTX, "chart.err_invalid_cgats", "Invalid CGATS: {exc}").format(exc=exc)
                )
                return
            self.cgats_path = Path(path)
            self.cgats_table = table
            self._update_reference_style()
            self.reference_changed.emit()

    def _use_manifest(self) -> None:
        self.cgats_path = None
        self.cgats_table = None
        self._update_reference_style()
        self.reference_changed.emit()

    def _visibility_toggled(self, hidden: bool) -> None:
        self.visibility_button.setText(
            tr_ui(_CTX, "chart.visibility_show", "Show chart")
            if hidden
            else tr_ui(_CTX, "chart.visibility_button", "Hide chart")
        )
        self.visibility_changed.emit(not hidden)

    def _sampling_toggled(self, active: bool) -> None:
        self.sample_button.setText(
            tr_ui(_CTX, "chart.sample_clear", "Clear samples")
            if active
            else tr_ui(_CTX, "chart.sample_button", "Sample")
        )
        self.sampling_changed.emit(active)

    def _update_reference_style(self) -> None:
        active = "background-color: #1d4ed8; color: white;"
        self.cgats_button.setStyleSheet(active if self.cgats_path is not None else "")
        self.reset_button.setStyleSheet(active if self.cgats_path is None and self.state.manifest_path is not None else "")
