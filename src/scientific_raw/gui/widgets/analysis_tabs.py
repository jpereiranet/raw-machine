"""Dedicated two-column Delta-E, OECF, and WB tabs with metric cards."""
from __future__ import annotations

from typing import Any

import numpy as np
import pyqtgraph as pg  # type: ignore[import-untyped]
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.measurement.plot_data import (
    graph_data,
    wb_calibration_plot_data,
)
from scientific_raw.measurement.reference_color import LabReference


class MetricCard(QFrame):
    """Compact dark metric tile: small top-left label, large bold value below."""

    def __init__(self, title: str, value: str = "—", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "MetricCard {"
            " background-color: #25262b;"
            " border: 1px solid #374151;"
            " border-radius: 6px;"
            "}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        self.title_label = QLabel(title)
        self.title_label.setStyleSheet("font-size: 11px; color: #9ca3af; border: none;")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        self.value_label = QLabel(value)
        self.value_label.setStyleSheet("font-size: 15px; font-weight: 700; color: #f3f4f6; border: none;")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.value_label.setWordWrap(True)

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label, 1)

    def set_metric(self, title: str, value: str, *, color: str = "#f3f4f6") -> None:
        self.title_label.setText(title)
        self.value_label.setText(value)
        self.value_label.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {color}; border: none;")


class _TwoColumnAnalysisTab(QWidget):
    """Left full-width/height plot (50%); right top metric cards + bottom explanation (50%)."""

    def __init__(self, title: str, card_titles: tuple[str, str, str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(10)

        self.plot = pg.PlotWidget(title=title)
        self.plot.setBackground("#1e1e1e")
        self.plot.showGrid(x=False, y=True, alpha=0.25)
        self.legend = self.plot.addLegend()
        root.addWidget(self.plot, 1)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        top_box = QWidget()
        top_layout = QVBoxLayout(top_box)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(8)

        self.state_label = QLabel()
        self.state_label.setWordWrap(True)
        self.state_label.setStyleSheet("font-weight: 600;")
        top_layout.addWidget(self.state_label)

        self.cards: list[MetricCard] = []
        cards_grid = QGridLayout()
        cards_grid.setContentsMargins(0, 0, 0, 0)
        cards_grid.setSpacing(8)
        for idx, card_title in enumerate(card_titles):
            card = MetricCard(card_title)
            self.cards.append(card)
            cards_grid.addWidget(card, idx // 2, idx % 2)
        cards_grid.setColumnStretch(0, 1)
        cards_grid.setColumnStretch(1, 1)
        cards_grid.setRowStretch(0, 1)
        cards_grid.setRowStretch(1, 1)
        top_layout.addLayout(cards_grid, 1)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFrameShadow(QFrame.Shadow.Sunken)

        bottom_box = QWidget()
        bottom_layout = QVBoxLayout(bottom_box)
        self.detail_layout = bottom_layout
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.setSpacing(4)
        self.detail_title = QLabel("Explicación y diagnóstico")
        self.detail_title.setStyleSheet("font-weight: 600; color: #cbd5e1;")
        self.detail_label = QLabel()
        self.detail_label.setWordWrap(True)
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        bottom_layout.addWidget(self.detail_title)
        bottom_layout.addWidget(self.detail_label, 1)

        right_layout.addWidget(top_box, 1)
        right_layout.addWidget(divider)
        right_layout.addWidget(bottom_box, 1)
        root.addWidget(right, 1)


class NoiseTab(_TwoColumnAnalysisTab):
    """Noise model and local neutral-patch measurements in native CFA."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Ruido: varianza frente a señal", ("Estado", "Parches", "Δ SNR", "Origen"), parent)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(["Parche", "Fase", "N", "Media antes", "Media después", "Δ media",
                                              "σ antes", "σ después", "Δ SNR dB"])
        self.detail_layout.addWidget(self.table)
        self.clear_noise()

    def clear_noise(self, message: str = "Sitúe una carta y pulse Medir CFA.") -> None:
        self.plot.clear()
        self.table.setRowCount(0)
        self.state_label.setText("Ruido — sin medición")
        self.detail_label.setText(message)
        for card in self.cards:
            card.set_metric(card.title_label.text(), "—")

    def show_noise(self, result: dict) -> None:
        self.plot.clear()
        self.legend.clear()
        self.plot.setLabel("bottom", "Señal CFA normalizada")
        self.plot.setLabel("left", "Varianza espacial")
        colors = {"R": "r", "G1": "g", "G2": "c", "B": "b"}
        deltas = []
        for phase, color in colors.items():
            samples = [p["channels"].get(phase, {}) for p in result.get("patches", [])]
            samples = [s for s in samples if s.get("variance_before") is not None]
            if samples:
                self.plot.plot([s["mean_before"] for s in samples], [s["variance_before"] for s in samples],
                               pen=None, symbol="o", symbolBrush=color, name=f"{phase} antes")
                if result.get("status") == "usable":
                    self.plot.plot([s["mean_after"] for s in samples], [s["variance_after"] for s in samples],
                                   pen=None, symbol="t", symbolBrush=color, name=f"{phase} después")
                deltas.extend(s["delta_snr_db"] for s in samples if s.get("delta_snr_db") is not None)
            channel = (result.get("model") or {}).get("channels", {}).get(phase, {})
            interval = channel.get("usable_range") or channel.get("observed_range")
            if interval:
                x = np.asarray(interval, dtype=float)
                y = channel.get("a", 0) * x + channel.get("b", channel.get("variance", 0))
                self.plot.plot(x, y, pen=pg.mkPen(color, width=2), name=f"Modelo {phase}")
        status = "Ensayo local" if result.get("status") == "usable" else "Medición base"
        rows = [(p["patch_id"], phase, data) for p in result.get("patches", [])
                for phase, data in p["channels"].items()]
        self.table.setRowCount(len(rows))
        for row, (patch, phase, data) in enumerate(rows):
            before, after = data.get("variance_before"), data.get("variance_after")
            values = (patch, phase, data.get("count"), data.get("mean_before"),
                      data.get("mean_after") if result.get("status") == "usable" else None,
                      data.get("mean_shift") if result.get("status") == "usable" else None,
                      np.sqrt(before) if before is not None else None,
                      np.sqrt(after) if after is not None and result.get("status") == "usable" else None,
                      data.get("delta_snr_db") if result.get("status") == "usable" else None)
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem("—" if value is None else
                    f"{value:.5g}" if isinstance(value, (float, np.floating)) else str(value)))
        self.state_label.setText(f"Ruido — {status}")
        self.cards[0].set_metric("Estado", status)
        self.cards[1].set_metric("Parches", str(len(result.get("patches", []))))
        self.cards[2].set_metric("Δ SNR", f"{np.mean(deltas):+.2f} dB" if deltas and result.get("status") == "usable" else "—")
        self.cards[3].set_metric("Origen", str(result.get("source") or "sin aplicar"))
        self.detail_label.setText("Mismas máscaras CFA en parches neutrales. Dispersión espacial; no mide ruido temporal ni preservación de textura. " + str(result.get("reason") or ""))


class LcaTab(_TwoColumnAnalysisTab):
    """Display projected chromatic edge shifts measured on the preview CFA."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("LCA: desplazamiento proyectado", ("Estado", "Bordes aceptados", "R RMS antes → después", "B RMS antes → después"), parent)
        self.plot.setLabel("left", "Desplazamiento proyectado", units="px")
        self.plot.setLabel("bottom", "Índice de borde")
        self.clear_plot()

    def clear_plot(self) -> None:
        self.plot.clear()
        self.legend.clear()
        zero_line = pg.InfiniteLine(pos=0, angle=0, pen=pg.mkPen("#f8fafc", width=2))
        zero_line.setZValue(5)
        self.plot.addItem(zero_line)
        self.state_label.setText("LCA — sin análisis")
        for card, title in zip(self.cards, ("Estado", "Bordes aceptados", "R RMS antes → después", "B RMS antes → después"), strict=True):
            card.set_metric(title, "—")
        self.detail_label.setText("Active LCA en Óptica para analizar la imagen CFA de previsualización.")

    def show_diagnostics(self, result: dict[str, Any] | None) -> None:
        self.clear_plot()
        if result is None:
            return
        stats = result.get("statistics", {})
        rows = [o for o in result.get("observations", []) if o.get("accepted")]
        self.state_label.setText("LCA — diagnóstico de previsualización")
        self.cards[0].set_metric("Estado", str(result.get("status", "—")))
        self.cards[1].set_metric("Bordes aceptados", str(len(rows)))
        after_by_position = {(o["x"], o["y"]): o for o in result.get("after", []) if o.get("accepted")}
        for channel, color, index in (("R", "#ef4444", 2), ("B", "#60a5fa", 3)):
            values = [o["shift"][channel] for o in rows]
            if values:
                self.plot.plot(np.arange(len(values)), values, pen=None, symbol="o", symbolSize=5,
                               symbolBrush=color, name=f"{channel} antes")
            pairs = [(i, after_by_position[(o["x"], o["y"])]["shift"][channel])
                     for i, o in enumerate(rows) if "x" in o and "y" in o and (o["x"], o["y"]) in after_by_position]
            if pairs:
                self.plot.plot([p[0] for p in pairs], [p[1] for p in pairs], pen=None,
                               symbol="x", symbolSize=8, symbolPen=color, name=f"{channel} después")
            verified = stats.get("verification", {}).get(channel, {})
            before, after_rms = verified.get("before_projected_rms_px"), verified.get("after_projected_rms_px")
            label = f"{channel} RMS antes → después"
            self.cards[index].set_metric(label, f"{before:.3f} → {after_rms:.3f} px" if before is not None and after_rms is not None else "—")
        detail = (
            "Desplazamientos proyectados sobre las normales de bordes aceptados. "
            "El RMS usa solo las regiones verificadas; no es una validación física independiente. "
            "La vista previa utiliza float32; la exportación vuelve a calcular el ajuste."
        )
        if result.get("status") == "INSUFFICIENT_COVERAGE":
            count = stats.get("accepted", len(rows))
            minimum = stats.get("config", {}).get("min_rois", 12)
            sectors = stats.get("sectors")
            radius = stats.get("radial_max")
            leverage = stats.get("max_projected_leverage")
            detail = (
                "Cobertura insuficiente para ajustar el campo completo; no se ha aplicado corrección. "
                f"Bordes: {count} (mínimo {minimum}); sectores: {sectors if sectors is not None else '—'} de 8 (mínimo 4); "
                f"radio máximo: {radius:.3f} (referencia de cobertura 0.65); sensibilidad radial máxima: {leverage:.3f} (mínimo 0.12). "
                "El radio se normaliza a la esquina más alejada. Muchos bordes concentrados en una zona "
                "no garantizan cobertura espacial; una carta central puede ser insuficiente. "
                "La sensibilidad depende también de la orientación de los bordes."
            ) if radius is not None and leverage is not None else detail
        elif "LOW_RADIAL_COVERAGE" in stats.get("coverage_warnings", []):
            radius = stats.get("radial_max")
            detail = (
                f"Cobertura radial limitada (radio máximo {radius:.3f}, referencia 0.65). "
                "El ajuste lineal se extrapola fuera de las zonas medidas; el resultado solo "
                "tiene evidencia local, no garantiza precisión en las esquinas. " + detail
            ) if radius is not None else detail
        self.detail_label.setText(detail)


class DeltaETab(_TwoColumnAnalysisTab):
    """Per-patch ΔE00 comparison with overlaid hatched bars for before vs. after."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            "Error ΔE00 por parche",
            ("ΔE00 medio", "ΔE00 máximo", "ΔE00 mínimo", "Parches asociados"),
            parent,
        )
        self.plot.setLabel("left", "ΔE00")
        self.plot.setLabel("bottom", "Parche")
        self.clear_plot()

    def clear_plot(self, message: str = "Gráfico pendiente; sitúe la carta y pulse Medir CFA.") -> None:
        self.plot.clear()
        self.legend.clear()
        self.plot.getAxis("bottom").setTicks(None)
        self.plot.setYRange(0.0, 5.0, padding=0.0)
        self.state_label.setText("ΔE00 — sin medición")
        self.state_label.setStyleSheet("font-weight: 600;")
        for card, title in zip(
            self.cards,
            ("ΔE00 medio", "ΔE00 máximo", "ΔE00 mínimo", "Parches asociados"),
            strict=True,
        ):
            card.set_metric(title, "—")
        self.detail_label.setText(message)

    def show_delta(
        self,
        measurements: list[tuple[str, dict, dict]],
        reference: LabReference | None,
        comparison_status: str,
        *,
        baseline_measurements: list[tuple[str, dict, dict]] | None = None,
        override_active: bool = False,
    ) -> None:
        self.clear_plot()
        bars, _ = graph_data(measurements, reference, ())
        if not bars:
            self.detail_label.setText(
                f"Sin pares ΔE00 válidos ({comparison_status}). "
                "Cargue un perfil compatible y una referencia Lab D50/2°."
            )
            return

        self.plot.addItem(pg.InfiniteLine(pos=1.0, angle=0, pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine)))
        self.plot.addItem(pg.InfiniteLine(pos=2.0, angle=0, pen=pg.mkPen("#9ca3af", style=Qt.PenStyle.DotLine)))

        x = np.arange(len(bars), dtype=float)
        after_vals = [float(p["delta_e"]) for p in bars]
        max_de = max(after_vals)

        before_vals: list[float] | None = None
        if override_active and baseline_measurements is not None:
            base_bars, _ = graph_data(baseline_measurements, reference, ())
            base_by_id = {b["id"]: float(b["delta_e"]) for b in base_bars}
            if all(b["id"] in base_by_id for b in bars):
                before_vals = [base_by_id[b["id"]] for b in bars]
                max_de = max(max_de, max(before_vals))

        if before_vals is not None:
            before_item = pg.BarGraphItem(
                x=x,
                height=before_vals,
                width=0.78,
                brushes=[pg.mkBrush(*p["color"]) for p in bars],
                pen=pg.mkPen("#aaaaaa", width=0.5),
            )
            hatched_brush = QBrush(QColor(255, 255, 255, 210), Qt.BrushStyle.BDiagPattern)
            after_item = pg.BarGraphItem(
                x=x,
                height=after_vals,
                width=0.78,
                brush=hatched_brush,
                pen=pg.mkPen("#f8fafc", width=1.4),
            )
            self.plot.addItem(before_item)
            self.plot.addItem(after_item)
            self.legend.addItem(pg.PlotDataItem(pen=pg.mkPen("#94a3b8", width=6)), "Antes (color sólido)")
            self.legend.addItem(pg.PlotDataItem(pen=pg.mkPen("#f8fafc", width=2, style=Qt.PenStyle.DashLine)), "Después (rayado)")
            self.state_label.setText("ΔE00 provisional — Antes → Después")
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
            mean_b, mean_a = float(np.mean(before_vals)), float(np.mean(after_vals))
            max_b, max_a = max(before_vals), max(after_vals)
            min_b, min_a = min(before_vals), min(after_vals)
            mean_color = "#f87171" if mean_a > mean_b + 1e-4 else "#34d399"
            self.cards[0].set_metric("ΔE00 medio", f"{mean_b:.2f} → {mean_a:.2f}", color=mean_color)
            self.cards[1].set_metric("ΔE00 máximo", f"{max_b:.2f} → {max_a:.2f}")
            self.cards[2].set_metric("ΔE00 mínimo", f"{min_b:.2f} → {min_a:.2f}")
            self.cards[3].set_metric("Parches asociados", f"{len(bars)} / {len(measurements)}")
        else:
            self.plot.addItem(
                pg.BarGraphItem(
                    x=x,
                    height=after_vals,
                    width=0.78,
                    brushes=[pg.mkBrush(*p["color"]) for p in bars],
                    pen=pg.mkPen("#aaaaaa", width=0.4),
                )
            )
            self.state_label.setText("ΔE00 provisional — medición actual")
            self.state_label.setStyleSheet("font-weight: 600; color: #e5e7eb;")
            self.cards[0].set_metric("ΔE00 medio", f"{np.mean(after_vals):.2f}")
            self.cards[1].set_metric("ΔE00 máximo", f"{max(after_vals):.2f}")
            self.cards[2].set_metric("ΔE00 mínimo", f"{min(after_vals):.2f}")
            self.cards[3].set_metric("Parches asociados", f"{len(bars)} / {len(measurements)}")

        self.plot.getAxis("bottom").setTicks(
            [[(i, str(int(p["id"])) if p["id"].isdigit() else p["id"]) for i, p in enumerate(bars)]]
        )
        self.plot.setYRange(0.0, max(5.0, max_de * 1.1), padding=0.0)
        self.detail_label.setText(
            f"Referencia: {comparison_status}.\n"
            "Escala orientativa (CIE ΔE00): < 1,0 diferencia apenas perceptible; "
            "1,0–2,0 desviación leve; > 2,0 diferencia cromática apreciable.\n"
            "Medición provisional sobre preview superpixel; colores de barras aproximados en sRGB de pantalla."
        )


class OecfTab(_TwoColumnAnalysisTab):
    """OECF response plot integrating measurement, estimation, and applied before/after."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            "Respuesta tonal (OECF)",
            ("Ganancia / ΔEV", "RMSE Y", "No linealidad máx.", "ΔE00 global"),
            parent,
        )
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.plot.setLabel("bottom", "Y relativa de referencia")
        self.plot.setLabel("left", "Y medida / blanco de referencia")
        self._last_diagnosis: tuple[dict[str, Any], str] | None = None
        self.clear_plot()

    def _apply_range(self, *arrays: np.ndarray) -> None:
        top = 1.05
        for arr in arrays:
            if arr.size:
                top = max(top, float(np.max(arr)) * 1.05)
        self.plot.setXRange(0.0, top, padding=0.0)
        self.plot.setYRange(0.0, top, padding=0.0)

    def clear_plot(
        self,
        message: str = "Gráfico pendiente; sitúe la carta, pulse Medir CFA y luego Estimar Tonal.",
        *,
        drop_diagnosis: bool = True,
    ) -> None:
        self.plot.clear()
        self.legend.clear()
        self._apply_range()
        if drop_diagnosis:
            self._last_diagnosis = None
        self.state_label.setText("Estado tonal: sin medición")
        self.state_label.setStyleSheet("font-weight: 600;")
        for card, title in zip(
            self.cards,
            ("Ganancia / ΔEV", "RMSE Y", "No linealidad máx.", "ΔE00 global"),
            strict=True,
        ):
            card.set_metric(title, "—")
        self.detail_label.setText(message)

    def show_measurement(
        self,
        measurements: list[tuple[str, dict, dict]],
        reference: LabReference | None,
        neutral_sequence: tuple[str, ...],
        comparison_status: str,
        *,
        baseline_points: list[dict[str, Any]] | None = None,
        applied: bool = False,
    ) -> None:
        self.clear_plot(drop_diagnosis=False)
        _, points = graph_data(measurements, reference, neutral_sequence)
        if not points:
            reason = (
                "La carta no declara secuencia neutral en el catálogo."
                if not neutral_sequence
                else "Sin pares válidos de la escala neutral."
            )
            self.detail_label.setText(f"{comparison_status}. {reason}")
            return

        x = np.array([p["reference_y"] for p in points], dtype=np.float64)
        y = np.array([p["measured_y"] for p in points], dtype=np.float64)

        if applied and baseline_points:
            bx = np.array([p["reference_y"] for p in baseline_points], dtype=np.float64)
            by = np.array([p["measured_y"] for p in baseline_points], dtype=np.float64)
            top = max(1.05, float(np.max(x)) * 1.05, float(np.max(y)) * 1.05, float(np.max(bx)) * 1.05, float(np.max(by)) * 1.05)
            self.plot.plot([0.0, top], [0.0, top], name="Ideal (y = x)", pen=pg.mkPen("#a0a0a0", width=1.8, style=Qt.PenStyle.DashLine))
            self.plot.plot(bx, by, name="Antes (sin curva)", pen=pg.mkPen("#fbbf24", width=1.6, style=Qt.PenStyle.DashLine), symbol="o", symbolSize=5)
            self.plot.plot(x, y, name="Después (aplicada real)", pen=pg.mkPen("#10b981", width=2.2), symbol="o", symbolSize=7)
            self._apply_range(x, y, bx, by)
            rmse_before = float(np.sqrt(np.mean((by - bx) ** 2)))
            rmse_after = float(np.sqrt(np.mean((y - x) ** 2)))
            self.state_label.setText("Estado tonal: Curva aplicada (Antes → Después real)")
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
            self.cards[1].set_metric("RMSE Y (antes → real)", f"{rmse_before:.4g} → {rmse_after:.4g}", color="#34d399")
            if self._last_diagnosis is not None:
                diag_data, detail_msg = self._last_diagnosis
                self.cards[0].set_metric("Ganancia / ΔEV", f"{diag_data['gain']:.4g}× ({diag_data['ev_shift']:+.2f} EV)")
                self.cards[2].set_metric("No linealidad máx.", f"{diag_data['max_nonlinear']:.4g}")
                self._set_impact_card(diag_data.get("delta_e_impact"))
                self.detail_label.setText(f"{diag_data['recommendation']}\n\n{detail_msg}")
            else:
                self.cards[0].set_metric("Niveles neutrales", f"{len(points)} / {len(neutral_sequence)}")
                self.detail_label.setText(
                    f"{comparison_status}. {len(points)}/{len(neutral_sequence)} parches neutrales.\n"
                    "Y de referencia derivada de L*; no es densidad medida."
                )
            return

        if self._last_diagnosis is not None and not applied:
            diag_data, detail_msg = self._last_diagnosis
            self.show_diagnosis(diag_data, detail_msg, applied=False)
            return

        top = max(1.05, float(np.max(x)) * 1.05, float(np.max(y)) * 1.05)
        self.plot.plot([0.0, top], [0.0, top], name="Ideal (y = x)", pen=pg.mkPen("#a0a0a0", width=1.8, style=Qt.PenStyle.DashLine))
        self.plot.plot(x, y, name="Medida actual", pen=pg.mkPen("#fbbf24", width=2.0), symbol="o", symbolSize=7)
        self._apply_range(x, y)
        rmse = float(np.sqrt(np.mean((y - x) ** 2)))
        self.state_label.setText("Estado tonal: Medición base (sin estimar)")
        self.state_label.setStyleSheet("font-weight: 600; color: #e5e7eb;")
        self.cards[0].set_metric("Niveles neutrales", f"{len(points)} / {len(neutral_sequence)}")
        self.cards[1].set_metric("RMSE Y actual", f"{rmse:.4g}")
        self.cards[2].set_metric("Ganancia / ΔEV", "—")
        self.cards[3].set_metric("ΔE00 global", "—")
        self.detail_label.setText(
            f"{comparison_status}. {len(points)}/{len(neutral_sequence)} parches neutrales.\n"
            "Y de referencia derivada de L*; no es densidad medida.\n"
            "Pulse «Estimar Tonal» para evaluar ganancia EV y curva candidata."
        )

    def _set_impact_card(self, impact: dict[str, Any] | None) -> None:
        if impact is None:
            self.cards[3].set_metric("ΔE00 global", "—")
            return
        if impact.get("mean_curve") is not None:
            worsens = bool(impact.get("worsens_global"))
            color = "#f87171" if worsens else "#34d399"
            title = f"ΔE00 global ({impact['count']} p.) — NO REC." if worsens else f"ΔE00 global ({impact['count']} p.)"
            self.cards[3].set_metric(title, f"{impact['mean_before']:.2f} → {impact['mean_curve']:.2f}", color=color)
        else:
            worsens = bool(impact.get("worsens_global"))
            color = "#f87171" if worsens else "#34d399"
            title = f"ΔE00 global ({impact['count']} p.) — NO REC." if worsens else f"ΔE00 global ({impact['count']} p.)"
            self.cards[3].set_metric(
                title,
                f"{impact['mean_before']:.2f} → {impact['mean_gain']:.2f}",
                color=color,
            )

    def show_diagnosis(self, data: dict[str, Any], detail_message: str, *, applied: bool = False) -> None:
        self._last_diagnosis = (data, detail_message)
        self.plot.clear()
        self.legend.clear()

        ref_y = data["reference_y"]
        meas_y = data["measured_y"]
        gain_y = data["gain_pred_y"]
        top = max(
            1.05,
            float(np.max(ref_y)) * 1.05 if ref_y.size else 1.05,
            float(np.max(meas_y)) * 1.05 if meas_y.size else 1.05,
            float(np.max(gain_y)) * 1.05 if gain_y.size else 1.05,
        )
        self.plot.plot([0.0, top], [0.0, top], name="Ideal (y = x)", pen=pg.mkPen("#a0a0a0", width=1.8, style=Qt.PenStyle.DashLine))
        if ref_y.size:
            self.plot.plot(ref_y, meas_y, name="Actual (sin corregir)", pen=pg.mkPen("#fbbf24", width=1.8, style=Qt.PenStyle.DashLine), symbol="o", symbolSize=6)
            self.plot.plot(ref_y, gain_y, name=f"Propuesta ganancia ({data['ev_shift']:+.2f} EV)", pen=pg.mkPen("#38bdf8", width=1.8, style=Qt.PenStyle.DotLine), symbol="t", symbolSize=6)
        if data["curve_y"] is not None and ref_y.size:
            self.plot.plot(ref_y, ref_y, name="Curva PCHIP (nodos)", pen=pg.mkPen("#10b981", width=2.0), symbol="o", symbolSize=5)
            self.plot.addItem(pg.InfiniteLine(pos=data["ref_min"], angle=90, pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine)))
            self.plot.addItem(pg.InfiniteLine(pos=data["ref_max"], angle=90, pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine)))

        self._apply_range(ref_y, meas_y, gain_y)
        self.set_applied(applied)
        self.cards[0].set_metric("Ganancia / ΔEV", f"{data['gain']:.4g}× ({data['ev_shift']:+.2f} EV)")
        self.cards[1].set_metric("RMSE Y (base → escalar)", f"{data['rmse_before']:.4g} → {data['rmse_gain']:.4g}")
        self.cards[2].set_metric("No linealidad máx.", f"{data['max_nonlinear']:.4g}")
        self._set_impact_card(data.get("delta_e_impact"))
        self.detail_label.setText(f"{data['recommendation']}\n\n{detail_message}")

    def set_applied(self, applied: bool) -> None:
        if self._last_diagnosis is None and not applied:
            return
        severity = self._last_diagnosis[0].get("severity") if self._last_diagnosis else None
        if applied:
            self.state_label.setText("Estado tonal: Aplicada en preview y exportación")
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
        elif severity == "not_recommended":
            self.state_label.setText("Estado tonal: Propuesta estimada (no recomendada)")
            self.state_label.setStyleSheet("font-weight: 600; color: #f87171;")
        else:
            color = {"negligible": "#34d399", "exposure_only": "#fbbf24", "nonlinear": "#f87171"}.get(severity, "#e5e7eb")
            self.state_label.setText("Estado tonal: Propuesta estimada (no aplicada)")
            self.state_label.setStyleSheet(f"font-weight: 600; color: {color};")


class WbTab(_TwoColumnAnalysisTab):
    """Unified neutral chromaticity WB tab (base, estimated proposal, and applied before/after)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            "Desviación cromática neutral (WB)",
            ("Δa* medio", "Δb* medio", "RMS ΔC*ab", "Parches neutrales"),
            parent,
        )
        self.plot.setLabel("bottom", "Y relativa de referencia")
        self.plot.setLabel("left", "Desviación Lab (medida − referencia)")
        self._last_diagnosis: tuple[dict[str, Any], str] | None = None
        self.clear_plot()

    def _add_guides(self) -> None:
        self.plot.addItem(pg.InfiniteLine(pos=0.0, angle=0, pen=pg.mkPen("#aaaaaa", style=Qt.PenStyle.DashLine)))
        self.plot.addItem(pg.InfiniteLine(pos=1.0, angle=0, pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine)))
        self.plot.addItem(pg.InfiniteLine(pos=-1.0, angle=0, pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine)))

    def _apply_y_range(self, *arrays: np.ndarray) -> None:
        max_abs = max((float(np.max(np.abs(a))) for a in arrays if a.size), default=0.0)
        limit = max(4.0, max_abs * 1.1)
        self.plot.setYRange(-limit, limit, padding=0.0)

    def clear_plot(
        self,
        message: str = "Gráfico pendiente; sitúe la carta, pulse Medir CFA y luego Estimar WB.",
        *,
        drop_diagnosis: bool = True,
    ) -> None:
        self.plot.clear()
        self.legend.clear()
        self.plot.setYRange(-4.0, 4.0, padding=0.0)
        if drop_diagnosis:
            self._last_diagnosis = None
        self.state_label.setText("Estado WB: sin medición")
        self.state_label.setStyleSheet("font-weight: 600;")
        for card, title in zip(
            self.cards,
            ("Δa* medio", "Δb* medio", "RMS ΔC*ab", "Parches neutrales"),
            strict=True,
        ):
            card.set_metric(title, "—")
        self.detail_label.setText(message)

    def show_measurement(
        self,
        measurements: list[tuple[str, dict, dict]],
        reference: LabReference | None,
        neutral_sequence: tuple[str, ...],
        comparison_status: str,
        *,
        baseline_measurements: list[tuple[str, dict, dict]] | None = None,
        applied: bool = False,
    ) -> None:
        self.clear_plot(drop_diagnosis=False)
        if reference is None or not neutral_sequence:
            reason = (
                "La carta no declara secuencia neutral en el catálogo."
                if not neutral_sequence
                else f"Sin referencia compatible ({comparison_status})."
            )
            self.detail_label.setText(reason)
            return

        data = wb_calibration_plot_data(measurements, reference, neutral_sequence)
        x = data["x"]
        if not x.size:
            self.detail_label.setText(f"{comparison_status}. Sin pares neutrales válidos en Lab.")
            return

        self._add_guides()
        if applied and baseline_measurements is not None:
            base = wb_calibration_plot_data(baseline_measurements, reference, neutral_sequence)
            bx = base["x"]
            if bx.size:
                self.plot.plot(bx, base["before_da"], name="Δa* antes", pen=pg.mkPen("#e879f9", width=1.5, style=Qt.PenStyle.DashLine))
                self.plot.plot(bx, base["before_db"], name="Δb* antes", pen=pg.mkPen("#fbbf24", width=1.5, style=Qt.PenStyle.DashLine))
            self.plot.plot(x, data["before_da"], name="Δa* después (real)", pen=pg.mkPen("#e879f9", width=2.2), symbol="o", symbolSize=6)
            self.plot.plot(x, data["before_db"], name="Δb* después (real)", pen=pg.mkPen("#fbbf24", width=2.2), symbol="o", symbolSize=6)
            self._apply_y_range(data["before_da"], data["before_db"], base["before_da"], base["before_db"])
            self.state_label.setText("Estado WB: Aplicado en preview y exportación")
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
            self.cards[0].set_metric("Δa* medio", f"{base['mean_da']:+.2f} → {data['mean_da']:+.2f}")
            self.cards[1].set_metric("Δb* medio", f"{base['mean_db']:+.2f} → {data['mean_db']:+.2f}")
            rms_color = "#f87171" if data["rms_before"] > base["rms_before"] + 1e-4 else "#34d399"
            self.cards[2].set_metric("RMS ΔC*ab (real)", f"{base['rms_before']:.3f} → {data['rms_before']:.3f}", color=rms_color)
            if self._last_diagnosis is not None:
                diag_data, detail_msg = self._last_diagnosis
                if diag_data["gain_delta_pct"] is not None:
                    dr, db = diag_data["gain_delta_pct"]
                    self.cards[3].set_metric("Ajuste R/G | B/G", f"{dr:+.2f}% | {db:+.2f}%")
                else:
                    self.cards[3].set_metric("Parches neutrales", f"{x.size} / {len(neutral_sequence)}")
                self.detail_label.setText(f"{diag_data['recommendation']}\n\n{detail_msg}")
            else:
                self.cards[3].set_metric("Parches neutrales", f"{x.size} / {len(neutral_sequence)}")
                self.detail_label.setText(f"{comparison_status}. Curvas medidas tras aplicar el WB candidato.")
            return

        if self._last_diagnosis is not None and not applied:
            diag_data, detail_msg = self._last_diagnosis
            self.show_diagnosis(diag_data, detail_msg, applied=False)
            return

        self.plot.plot(x, data["before_da"], name="Δa* verde − / magenta +", pen=pg.mkPen("#e879f9", width=2.0), symbol="o", symbolSize=6)
        self.plot.plot(x, data["before_db"], name="Δb* azul − / amarillo +", pen=pg.mkPen("#fbbf24", width=2.0), symbol="o", symbolSize=6)
        self._apply_y_range(data["before_da"], data["before_db"])
        self.state_label.setText("Estado WB: Medición base (sin estimar)")
        self.state_label.setStyleSheet("font-weight: 600; color: #e5e7eb;")
        self.cards[0].set_metric("Δa* medio", f"{data['mean_da']:+.3f}")
        self.cards[1].set_metric("Δb* medio", f"{data['mean_db']:+.3f}")
        self.cards[2].set_metric("RMS ΔC*ab", f"{data['rms_before']:.3f}")
        self.cards[3].set_metric("Parches neutrales", f"{x.size} / {len(neutral_sequence)}")
        self.detail_label.setText(
            f"{data['recommendation']}\n"
            f"Referencia: {comparison_status}.\n"
            "Pulse «Estimar WB» para calcular la propuesta y comparar antes vs. predicho."
        )

    def _set_impact_card(self, impact: dict[str, Any] | None) -> None:
        if impact is None:
            self.cards[3].set_metric("ΔE00 global", "—")
            return
        worsens = bool(impact.get("worsens_global"))
        color = "#f87171" if worsens else "#34d399"
        title = f"ΔE00 global ({impact['count']} p.) — NO REC." if worsens else f"ΔE00 global ({impact['count']} p.)"
        self.cards[3].set_metric(
            title,
            f"{impact['mean_before']:.2f} → {impact['mean_after']:.2f} (máx. {impact['max_after']:.2f})",
            color=color,
        )

    def show_diagnosis(self, data: dict[str, Any], detail_message: str, *, applied: bool = False) -> None:
        self._last_diagnosis = (data, detail_message)
        self.plot.clear()
        self.legend.clear()
        self._add_guides()

        all_vals: list[np.ndarray] = []
        x = data["x"]
        if x.size:
            self.plot.plot(
                x, data["before_da"], name="Δa* actual",
                pen=pg.mkPen("#e879f9", width=2.0), symbol="o", symbolSize=6,
            )
            self.plot.plot(
                x, data["before_db"], name="Δb* actual",
                pen=pg.mkPen("#fbbf24", width=2.0), symbol="o", symbolSize=6,
            )
            all_vals.extend((data["before_da"], data["before_db"]))

        pred_x = data["pred_x"]
        if pred_x.size:
            self.plot.plot(
                pred_x, data["pred_da"], name="Δa* predicho",
                pen=pg.mkPen("#e879f9", width=1.8, style=Qt.PenStyle.DashLine),
            )
            self.plot.plot(
                pred_x, data["pred_db"], name="Δb* predicho",
                pen=pg.mkPen("#fbbf24", width=1.8, style=Qt.PenStyle.DashLine),
            )
            all_vals.extend((data["pred_da"], data["pred_db"]))

        self._apply_y_range(*all_vals)
        self.set_applied(applied)

        self.cards[0].set_metric("Δa* / Δb* medio", f"{data['mean_da']:+.2f} / {data['mean_db']:+.2f}")
        if data["rms_after"] is not None:
            self.cards[1].set_metric("RMS ΔC*ab (predicho)", f"{data['rms_before']:.3f} → {data['rms_after']:.3f}")
        else:
            self.cards[1].set_metric("RMS ΔC*ab", f"{data['rms_before']:.3f}")
        if data["gain_delta_pct"] is not None:
            dr, db = data["gain_delta_pct"]
            self.cards[2].set_metric("Ajuste R/G | B/G", f"{dr:+.2f}% | {db:+.2f}%")
        else:
            self.cards[2].set_metric("Ajuste R/G | B/G", "—")
        self._set_impact_card(data.get("delta_e_impact"))
        self.detail_label.setText(f"{data['recommendation']}\n\n{detail_message}")

    def set_applied(self, applied: bool) -> None:
        if self._last_diagnosis is None and not applied:
            return
        severity = self._last_diagnosis[0].get("severity") if self._last_diagnosis else None
        if applied:
            self.state_label.setText("Estado WB: Aplicado en preview y exportación")
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
        elif severity == "not_recommended":
            self.state_label.setText("Estado WB: Propuesta estimada (no recomendada)")
            self.state_label.setStyleSheet("font-weight: 600; color: #f87171;")
        else:
            color = {"negligible": "#34d399", "mild": "#fbbf24", "significant": "#f87171"}.get(severity, "#e5e7eb")
            self.state_label.setText("Estado WB: Propuesta estimada (no aplicada)")
            self.state_label.setStyleSheet(f"font-weight: 600; color: {color};")
