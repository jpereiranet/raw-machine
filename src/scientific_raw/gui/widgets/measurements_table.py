"""Display explicitly provisional chart measurements."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEvent, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "MeasurementsTable"


class MeasurementsTable(QWidget):
    color_space_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._has_measurements = False
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.rgb_lbl = QLabel()
        controls.addWidget(self.rgb_lbl)
        self.color_space = bind_ui_id(QComboBox(), "measurements.color_space_combo")
        self.color_space.addItem("sRGB", "srgb")
        self.color_space.addItem("Adobe RGB (1998)", "adobe_rgb")
        self.color_space.addItem("ProPhoto RGB", "prophoto")
        controls.addWidget(self.color_space)
        controls.addStretch()
        layout.addLayout(controls)
        self.delta_summary = bind_ui_id(QLabel(), "measurements.delta_summary")
        layout.addWidget(self.delta_summary)
        self.description = bind_ui_id(QLabel(), "measurements.description")
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        self.table = bind_ui_id(QTableWidget(0, 13), "measurements.table")
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(35)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        self.retranslate_ui()
        self.color_space.currentIndexChanged.connect(lambda _index: self.color_space_changed.emit())

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.rgb_lbl.setText(tr_ui(_CTX, "measurements.rgb_lbl", "Linear RGB:"))
        self.table.setHorizontalHeaderLabels(
            [
                tr_ui(_CTX, "measurements.col_patch", "Patch"),
                "R DN",
                "G1 DN",
                "G2 DN",
                "B DN",
                "R",
                "G",
                "B",
                "L*",
                "a*",
                "b*",
                tr_ui(_CTX, "measurements.col_cells", "Cells"),
                "ΔE00",
            ]
        )
        if not self._has_measurements:
            self.delta_summary.setText(
                tr_ui(_CTX, "measurements.delta_none", "ΔE00 — no comparison")
            )
            self.description.setText(
                tr_ui(
                    _CTX,
                    "measurements.desc_empty",
                    "No measurements. Place the chart and click Measure CFA.",
                )
            )

    def clear_measurements(self, message: str | None = None) -> None:
        self._has_measurements = False
        self.table.setRowCount(0)
        self.description.setText(
            message
            or tr_ui(
                _CTX,
                "measurements.desc_pending",
                "Measurements pending; click Measure CFA.",
            )
        )
        self.delta_summary.setText(tr_ui(_CTX, "measurements.delta_none", "ΔE00 — no comparison"))

    def show_measurements(
        self,
        measurements: list[tuple[str, dict, dict]],
        calibrated: bool,
        comparison_status: str | None = None,
    ) -> None:
        self._has_measurements = True
        status_txt = comparison_status or tr_ui(
            _CTX, "measurements.ref_unavailable", "Reference unavailable"
        )
        if calibrated:
            name = self.color_space.currentText()
            self.description.setText(
                tr_ui(
                    _CTX,
                    "measurements.desc_calibrated",
                    "Decoded RAW DN; linear {name} RGB and D50 Lab computed from superpixel "
                    "preview XYZ mean (float32). Provisional; unverified against final develop. "
                    "Saturation not excluded.",
                ).format(name=name)
            )
        else:
            self.description.setText(
                tr_ui(
                    _CTX,
                    "measurements.desc_uncalibrated",
                    "Decoded RAW DN; camera linear RGB from superpixel preview, provisional. "
                    "No profile: working RGB and Lab unavailable. Saturation not excluded.",
                )
            )
        self.table.setRowCount(len(measurements))
        errors = [
            color["delta_e"] for _, _, color in measurements if color.get("delta_e") is not None
        ]
        if errors:
            self.delta_summary.setText(
                tr_ui(
                    _CTX,
                    "measurements.delta_provisional",
                    "Provisional ΔE00 — mean: {mean:.3f} | max: {mx:.3f} | min: {mn:.3f} "
                    "| {count}/{total} patches — {status}",
                ).format(
                    mean=np.mean(errors),
                    mx=max(errors),
                    mn=min(errors),
                    count=len(errors),
                    total=len(measurements),
                    status=status_txt,
                )
            )
        else:
            self.delta_summary.setText(
                tr_ui(
                    _CTX,
                    "measurements.delta_unavailable",
                    "ΔE00 unavailable — {status}",
                ).format(status=status_txt)
            )

        def display(value: object) -> str:
            return "—" if value is None else f"{float(value):.5g}"

        for row, (ident, raw, color) in enumerate(measurements):
            rgb = color["rgb"] if color["rgb"] is not None else (None, None, None)
            lab = color["lab"] if color["lab"] is not None else (None, None, None)
            data = [
                ident,
                *(display(raw[c]["mean"]) for c in ("R", "G1", "G2", "B")),
                *(display(x) for x in rgb),
                *(display(x) for x in lab),
                str(color["count"]),
                display(color.get("delta_e")),
            ]
            for col, value in enumerate(data):
                self.table.setItem(row, col, QTableWidgetItem(value))
