"""Provisional ΔE00 and relative luminance response plots."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget

from scientific_raw.measurement.plot_data import graph_data
from scientific_raw.measurement.reference_color import LabReference


class MeasurementGraphs(QWidget):
    def __init__(self, parent: QWidget | None = None, summary: QLabel | None = None) -> None:
        super().__init__(parent)
        layout = QGridLayout(self)
        self.status = QLabel("Sin gráficos; sitúe la carta y pulse Medir CFA.")
        self.status.setWordWrap(True)
        self.delta_plot = pg.PlotWidget(title="Error ΔE00 por parche")
        self.oecf_plot = pg.PlotWidget(title="Respuesta tonal: luminancia relativa")
        self.chroma_plot = pg.PlotWidget(title="Desviación cromática de la escala neutral")
        for plot in (self.delta_plot, self.oecf_plot, self.chroma_plot):
            plot.setBackground("#1e1e1e")
            plot.showGrid(x=False, y=True, alpha=.25)
        layout.addWidget(self.delta_plot, 0, 0)
        layout.addWidget(self.oecf_plot, 1, 0)
        layout.addWidget(self.chroma_plot, 0, 1)
        details = QWidget()
        details_layout = QVBoxLayout(details)
        if summary is not None:
            summary.setWordWrap(True)
            details_layout.addWidget(summary)
        details_layout.addWidget(self.status)
        details_layout.addStretch()
        layout.addWidget(details, 1, 1)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        layout.setRowStretch(0, 1)
        layout.setRowStretch(1, 1)
        self.delta_plot.setLabel("left", "ΔE00")
        self.delta_plot.setLabel("bottom", "Parche")
        self.oecf_plot.setLabel("left", "Y medida / blanco de referencia")
        self.oecf_plot.setLabel("bottom", "Y relativa de referencia")
        self.legend = self.oecf_plot.addLegend()
        self.chroma_plot.setLabel("bottom", "Y relativa de referencia")
        self.chroma_plot.setLabel("left", "Desviación Lab (medida − referencia)")
        self.chroma_legend = self.chroma_plot.addLegend()

    def clear_graphs(self, message: str = "Gráficos pendientes; pulse Medir CFA.") -> None:
        self.delta_plot.clear()
        self.delta_plot.getAxis("bottom").setTicks(None)
        self.oecf_plot.clear()
        self.legend.clear()
        self.chroma_plot.clear()
        self.chroma_legend.clear()
        self.status.setText(message)

    def show_graphs(self, measurements: list[tuple[str, dict, dict]], reference: LabReference | None,
                    neutral_sequence: tuple[str, ...], comparison_status: str) -> None:
        self.clear_graphs()
        bars, points = graph_data(measurements, reference, neutral_sequence)
        if bars:
            x = np.arange(len(bars), dtype=float)
            self.delta_plot.addItem(pg.BarGraphItem(x=x, height=[p["delta_e"] for p in bars], width=.8,
                                                  brushes=[pg.mkBrush(*p["color"]) for p in bars],
                                                  pen=pg.mkPen("#aaaaaa", width=.4)))
            self.delta_plot.getAxis("bottom").setTicks([[(i, p["id"]) for i, p in enumerate(bars)]])
        if points:
            x = np.array([p["reference_y"] for p in points])
            y = np.array([p["measured_y"] for p in points])
            self.oecf_plot.plot(x, x, name="Ideal", pen=pg.mkPen("#a0a0a0", width=2, style=pg.QtCore.Qt.PenStyle.DashLine))
            self.oecf_plot.plot(x, y, name="Medida", pen=pg.mkPen("#fbbf24", width=2), symbol="o", symbolSize=7)
            by_id = {ident: color for ident, _, color in measurements}
            valid = [p for p in points if by_id[p["id"]].get("lab") is not None]
            if valid and reference is not None:
                cx = np.array([p["reference_y"] for p in valid])
                delta = np.array([np.asarray(by_id[p["id"]]["lab"]) - reference.labs[p["id"]] for p in valid])
                self.chroma_plot.addItem(pg.InfiniteLine(pos=0, angle=0, pen=pg.mkPen("#aaaaaa", style=pg.QtCore.Qt.PenStyle.DashLine)))
                self.chroma_plot.plot(cx, delta[:, 1], name="Δa* verde − / magenta +", pen=pg.mkPen("#e879f9", width=2), symbol="o")
                self.chroma_plot.plot(cx, delta[:, 2], name="Δb* azul − / amarillo +", pen=pg.mkPen("#fbbf24", width=2), symbol="o")
        if not neutral_sequence:
            detail = "La carta no declara secuencia neutral en el catálogo."
        elif not points:
            detail = "Sin pares válidos de la escala neutral."
        else:
            detail = f"{len(points)}/{len(neutral_sequence)} parches neutrales. Y de referencia derivada de L*; no es densidad medida."
        self.status.setText(f"Preview superpixel provisional; colores de barras de referencia (sRGB de pantalla). {comparison_status}. {detail}")
