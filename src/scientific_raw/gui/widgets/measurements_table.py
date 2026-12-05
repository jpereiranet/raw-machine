"""Display explicitly provisional chart measurements."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHeaderView, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget


class MeasurementsTable(QWidget):
    color_space_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("RGB lineal:"))
        self.color_space = QComboBox()
        self.color_space.addItem("sRGB", "srgb")
        self.color_space.addItem("Adobe RGB (1998)", "adobe_rgb")
        self.color_space.addItem("ProPhoto RGB", "prophoto")
        controls.addWidget(self.color_space)
        controls.addStretch()
        layout.addLayout(controls)
        self.delta_summary = QLabel("ΔE00 — sin comparación")
        layout.addWidget(self.delta_summary)
        self.description = QLabel("Sin mediciones. Sitúe la carta y pulse Medir CFA.")
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        self.table = QTableWidget(0, 16)
        self.table.setHorizontalHeaderLabels(["Parche", "R DN", "G1 DN", "G2 DN", "B DN", "R", "G", "B", "L*", "a*", "b*", "Celdas", "ΔE00", "ΔR", "ΔG", "ΔB"])
        for column in (13, 14, 15):
            self.table.horizontalHeaderItem(column).setToolTip("Demosaicing final menos superpixel, RGB lineal de cámara; comparación experimental")
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(35)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        self.color_space.currentIndexChanged.connect(lambda _index: self.color_space_changed.emit())

    def clear_measurements(self, message: str = "Mediciones pendientes; pulse Medir CFA.") -> None:
        self.table.setRowCount(0)
        self.description.setText(message)
        self.delta_summary.setText("ΔE00 — sin comparación")

    def show_measurements(self, measurements: list[tuple[str, dict, dict]], calibrated: bool,
                          comparison_status: str = "Referencia no disponible") -> None:
        if calibrated:
            name = self.color_space.currentText()
            self.description.setText(f"DN de RAW decodificado; RGB lineal {name} y Lab D50 calculados desde la media de XYZ de la preview superpixel (float32). Provisionales; no verificados contra el revelado final. Saturación no excluida.")
        else:
            self.description.setText("DN de RAW decodificado; RGB lineal de cámara de la preview superpixel, provisional. Sin perfil: RGB de trabajo y Lab no disponibles. Saturación no excluida.")
        self.table.setRowCount(len(measurements))
        errors = [color["delta_e"] for _, _, color in measurements if color.get("delta_e") is not None]
        if errors:
            self.delta_summary.setText(f"ΔE00 provisional — media: {np.mean(errors):.3f} | máximo: {max(errors):.3f} | mínimo: {min(errors):.3f} | {len(errors)}/{len(measurements)} parches — {comparison_status}")
        else:
            self.delta_summary.setText(f"ΔE00 no disponible — {comparison_status}")
        def display(value: object) -> str:
            return "—" if value is None else f"{float(value):.5g}"
        for row, (ident, raw, color) in enumerate(measurements):
            rgb = color["rgb"] if color["rgb"] is not None else (None, None, None)
            lab = color["lab"] if color["lab"] is not None else (None, None, None)
            data = [ident, *(display(raw[c]["mean"]) for c in ("R", "G1", "G2", "B")),
                    *(display(x) for x in rgb), *(display(x) for x in lab), str(color["count"]), display(color.get("delta_e")), "—", "—", "—"]
            for col, value in enumerate(data):
                self.table.setItem(row, col, QTableWidgetItem(value))

    def clear_comparison(self) -> None:
        for row in range(self.table.rowCount()):
            for col in (13, 14, 15):
                self.table.setItem(row, col, QTableWidgetItem("—"))

    def show_comparison(self, results: list[dict]) -> None:
        by_id = {result["patch_id"]: result for result in results}
        self.clear_comparison()
        for row in range(self.table.rowCount()):
            label = self.table.item(row, 0)
            result = by_id.get(label.text()) if label is not None else None
            if result is not None:
                for col, value in enumerate(result["difference"], 13):
                    self.table.setItem(row, col, QTableWidgetItem(f"{float(value):.5g}"))
