"""Dedicated two-column Noise, LCA, Delta-E, OECF, and WB tabs with metric cards."""

from __future__ import annotations

from typing import Any

import numpy as np
import pyqtgraph as pg  # type: ignore[import-untyped]
from PySide6.QtCore import QEvent, Qt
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

from scientific_raw.gui import agent_texts
from scientific_raw.gui.widgets.deferred_menu_view_box import DeferredMenuViewBox
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.measurement.plot_data import (
    graph_data,
    wb_calibration_plot_data,
)
from scientific_raw.measurement.reference_color import LabReference
from scientific_raw.optics.lca_manual import terms_of_profile

_CTX = "AnalysisTabs"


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
        self.value_label.setStyleSheet(
            "font-size: 15px; font-weight: 700; color: #f3f4f6; border: none;"
        )
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.value_label.setWordWrap(True)

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label, 1)

    def set_metric(self, title: str, value: str, *, color: str = "#f3f4f6") -> None:
        self.title_label.setText(title)
        self.value_label.setText(value)
        self.value_label.setStyleSheet(
            f"font-size: 15px; font-weight: 700; color: {color}; border: none;"
        )


class _TwoColumnAnalysisTab(QWidget):
    """Left full-width/height plot (50%); right top metric cards + bottom explanation (50%)."""

    def __init__(
        self,
        title: str,
        card_titles: tuple[str, str, str, str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(10)

        self.plot = pg.PlotWidget(title=title, viewBox=DeferredMenuViewBox())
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
        self.detail_title = QLabel()
        bind_ui_id(self.detail_title, "analysis.common.detail_title")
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
        self._retranslate_base()

    def _retranslate_base(self) -> None:
        self.detail_title.setText(
            tr_ui(_CTX, "analysis.common.detail_title", "Explanation & diagnostics")
        )

    def retranslate_ui(self) -> None:
        self._retranslate_base()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)


class NoiseTab(_TwoColumnAnalysisTab):
    """Noise model and local neutral-patch measurements in native CFA."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            tr_ui(_CTX, "analysis.noise.plot_title", "Noise: variance vs signal"),
            (
                tr_ui(_CTX, "analysis.noise.card.status", "Status"),
                tr_ui(_CTX, "analysis.noise.card.patches", "Patches"),
                tr_ui(_CTX, "analysis.noise.card.delta_snr", "Δ SNR"),
                tr_ui(_CTX, "analysis.noise.card.source", "Source"),
            ),
            parent,
        )
        bind_ui_id(self, "analysis.noise.tab")
        self.table = QTableWidget(0, 9)
        self.detail_layout.addWidget(self.table)
        self._last_result: dict[str, Any] | None = None
        self._last_clear_message: str | None = None
        self._apply_static_texts()
        self.clear_noise()

    def _apply_static_texts(self) -> None:
        self.plot.setTitle(tr_ui(_CTX, "analysis.noise.plot_title", "Noise: variance vs signal"))
        self.plot.setLabel("bottom", tr_ui(_CTX, "analysis.noise.axis.x", "Normalized CFA signal"))
        self.plot.setLabel("left", tr_ui(_CTX, "analysis.noise.axis.y", "Spatial variance"))
        self.table.setHorizontalHeaderLabels(
            [
                tr_ui(_CTX, "analysis.noise.col.patch", "Patch"),
                tr_ui(_CTX, "analysis.noise.col.phase", "Phase"),
                tr_ui(_CTX, "analysis.noise.col.n", "N"),
                tr_ui(_CTX, "analysis.noise.col.mean_before", "Mean before"),
                tr_ui(_CTX, "analysis.noise.col.mean_after", "Mean after"),
                tr_ui(_CTX, "analysis.noise.col.mean_delta", "Δ mean"),
                tr_ui(_CTX, "analysis.noise.col.sigma_before", "σ before"),
                tr_ui(_CTX, "analysis.noise.col.sigma_after", "σ after"),
                tr_ui(_CTX, "analysis.noise.col.delta_snr", "Δ SNR dB"),
            ]
        )

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        self._apply_static_texts()
        if self._last_result is not None:
            self.show_noise(self._last_result)
        else:
            self.clear_noise(self._last_clear_message)

    def clear_noise(self, message: str | None = None) -> None:
        self._last_result = None
        self._last_clear_message = message
        self.plot.clear()
        self.table.setRowCount(0)
        self.state_label.setText(tr_ui(_CTX, "analysis.noise.state.empty", "Noise — unmeasured"))
        self.detail_label.setText(
            message
            if message is not None
            else tr_ui(
                _CTX,
                "analysis.noise.detail.empty",
                "Place a chart and click Measure CFA.",
            )
        )
        titles = (
            tr_ui(_CTX, "analysis.noise.card.status", "Status"),
            tr_ui(_CTX, "analysis.noise.card.patches", "Patches"),
            tr_ui(_CTX, "analysis.noise.card.delta_snr", "Δ SNR"),
            tr_ui(_CTX, "analysis.noise.card.source", "Source"),
        )
        for card, title in zip(self.cards, titles, strict=True):
            card.set_metric(title, "—")

    def show_noise(self, result: dict[str, Any]) -> None:
        self._last_result = result
        self._last_clear_message = None
        self.plot.clear()
        self.legend.clear()
        self.plot.setLabel("bottom", tr_ui(_CTX, "analysis.noise.axis.x", "Normalized CFA signal"))
        self.plot.setLabel("left", tr_ui(_CTX, "analysis.noise.axis.y", "Spatial variance"))
        colors = {"R": "r", "G1": "g", "G2": "c", "B": "b"}
        deltas: list[float] = []
        before_tpl = tr_ui(_CTX, "analysis.noise.legend.before", "{phase} before")
        after_tpl = tr_ui(_CTX, "analysis.noise.legend.after", "{phase} after")
        model_tpl = tr_ui(_CTX, "analysis.noise.legend.model", "Model {phase}")
        for phase, color in colors.items():
            samples = [p["channels"].get(phase, {}) for p in result.get("patches", [])]
            samples = [s for s in samples if s.get("variance_before") is not None]
            if samples:
                self.plot.plot(
                    [s["mean_before"] for s in samples],
                    [s["variance_before"] for s in samples],
                    pen=None,
                    symbol="o",
                    symbolBrush=color,
                    name=before_tpl.format(phase=phase),
                )
                if result.get("status") == "usable":
                    self.plot.plot(
                        [s["mean_after"] for s in samples],
                        [s["variance_after"] for s in samples],
                        pen=None,
                        symbol="t",
                        symbolBrush=color,
                        name=after_tpl.format(phase=phase),
                    )
                deltas.extend(
                    s["delta_snr_db"] for s in samples if s.get("delta_snr_db") is not None
                )
            channel = (result.get("model") or {}).get("channels", {}).get(phase, {})
            interval = channel.get("usable_range") or channel.get("observed_range")
            if interval:
                x = np.asarray(interval, dtype=float)
                y = channel.get("a", 0) * x + channel.get("b", channel.get("variance", 0))
                self.plot.plot(
                    x, y, pen=pg.mkPen(color, width=2), name=model_tpl.format(phase=phase)
                )
        status = (
            tr_ui(_CTX, "analysis.noise.status.usable", "Local trial")
            if result.get("status") == "usable"
            else tr_ui(_CTX, "analysis.noise.status.base", "Baseline measurement")
        )
        rows = [
            (p["patch_id"], phase, data)
            for p in result.get("patches", [])
            for phase, data in p["channels"].items()
        ]
        self.table.setRowCount(len(rows))
        for row, (patch, phase, data) in enumerate(rows):
            before, after = data.get("variance_before"), data.get("variance_after")
            values = (
                patch,
                phase,
                data.get("count"),
                data.get("mean_before"),
                data.get("mean_after") if result.get("status") == "usable" else None,
                data.get("mean_shift") if result.get("status") == "usable" else None,
                np.sqrt(before) if before is not None else None,
                np.sqrt(after) if after is not None and result.get("status") == "usable" else None,
                data.get("delta_snr_db") if result.get("status") == "usable" else None,
            )
            for col, value in enumerate(values):
                self.table.setItem(
                    row,
                    col,
                    QTableWidgetItem(
                        "—"
                        if value is None
                        else f"{value:.5g}"
                        if isinstance(value, (float, np.floating))
                        else str(value)
                    ),
                )
        self.state_label.setText(
            tr_ui(_CTX, "analysis.noise.state.value", "Noise — {status}").format(status=status)
        )
        self.cards[0].set_metric(tr_ui(_CTX, "analysis.noise.card.status", "Status"), status)
        self.cards[1].set_metric(
            tr_ui(_CTX, "analysis.noise.card.patches", "Patches"),
            str(len(result.get("patches", []))),
        )
        self.cards[2].set_metric(
            tr_ui(_CTX, "analysis.noise.card.delta_snr", "Δ SNR"),
            f"{np.mean(deltas):+.2f} dB" if deltas and result.get("status") == "usable" else "—",
        )
        source_text = str(
            result.get("source") or tr_ui(_CTX, "analysis.noise.source.none", "not applied")
        )
        if source_text.startswith("external"):
            source_text = tr_ui(_CTX, "analysis.noise.source.database", "Camera database profile")
        self.cards[3].set_metric(tr_ui(_CTX, "analysis.noise.card.source", "Source"), source_text)
        note = tr_ui(
            _CTX,
            "analysis.noise.detail.measured",
            "Same CFA masks on neutral patches. Spatial dispersion; does not measure temporal "
            "noise or texture preservation.",
        )
        reason = str(result.get("reason") or "")
        self.detail_label.setText(f"{note} {reason}".strip())


class LcaTab(_TwoColumnAnalysisTab):
    """Display projected chromatic edge shifts measured on the preview CFA."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            tr_ui(_CTX, "analysis.lca.plot_title", "LCA: projected shift"),
            (
                tr_ui(_CTX, "analysis.lca.card.status", "Status"),
                tr_ui(_CTX, "analysis.lca.card.edges", "Accepted edges"),
                tr_ui(_CTX, "analysis.lca.card.r_rms", "R RMS before → after"),
                tr_ui(_CTX, "analysis.lca.card.b_rms", "B RMS before → after"),
            ),
            parent,
        )
        bind_ui_id(self, "analysis.lca.tab")
        self._last_result: dict[str, Any] | None = None
        self._apply_static_texts()
        self.clear_plot()

    def _apply_static_texts(self) -> None:
        self.plot.setTitle(tr_ui(_CTX, "analysis.lca.plot_title", "LCA: projected shift"))
        self.plot.setLabel(
            "left",
            tr_ui(_CTX, "analysis.lca.axis.y", "Projected shift"),
            units="px",
        )
        self.plot.setLabel("bottom", tr_ui(_CTX, "analysis.lca.axis.x", "Edge index"))

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        self._apply_static_texts()
        if self._last_result is not None:
            self.show_diagnostics(self._last_result)
        else:
            self.clear_plot()

    def clear_plot(self) -> None:
        self._last_result = None
        self.plot.clear()
        self.legend.clear()
        zero_line = pg.InfiniteLine(pos=0, angle=0, pen=pg.mkPen("#f8fafc", width=2))
        zero_line.setZValue(5)
        self.plot.addItem(zero_line)
        self.state_label.setText(tr_ui(_CTX, "analysis.lca.state.empty", "LCA — no analysis"))
        titles = (
            tr_ui(_CTX, "analysis.lca.card.status", "Status"),
            tr_ui(_CTX, "analysis.lca.card.edges", "Accepted edges"),
            tr_ui(_CTX, "analysis.lca.card.r_rms", "R RMS before → after"),
            tr_ui(_CTX, "analysis.lca.card.b_rms", "B RMS before → after"),
        )
        for card, title in zip(self.cards, titles, strict=True):
            card.set_metric(title, "—")
        self.detail_label.setText(
            tr_ui(
                _CTX,
                "analysis.lca.detail.empty",
                "Choose Automatic or Manual as the aberration source in Optics to analyze the edges "
                "of this image.",
            )
        )

    def show_diagnostics(self, result: dict[str, Any] | None) -> None:
        self.clear_plot()
        self._last_result = result
        if result is None:
            return
        if result.get("status") == "NOT_ANALYZED" or (
            result.get("status") == "CORRECTION_APPLIED_UNVERIFIED" and "observations" not in result
        ):
            self.state_label.setText(
                tr_ui(_CTX, "analysis.lca.state.not_analyzed", "LCA — manual values not analyzed")
            )
            self.detail_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.lca.detail.not_analyzed",
                    "Press Analyze values in Optics to measure the edges before and after them.",
                )
            )
            return
        stats = result.get("statistics", {})
        rows = [o for o in result.get("observations", []) if o.get("accepted")]
        if "in_image" not in result:
            state = tr_ui(_CTX, "analysis.lca.state.ready", "LCA — preview diagnostics")
        elif result["in_image"]:
            state = tr_ui(
                _CTX, "analysis.lca.state.in_image", "LCA — applied to preview and export"
            )
        elif result.get("applied"):
            state = tr_ui(
                _CTX,
                "analysis.lca.state.analysis_only",
                "LCA — analysis only: optics corrections are off",
            )
        else:
            state = tr_ui(_CTX, "analysis.lca.state.no_correction", "LCA — no correction")
        self.state_label.setText(state)
        status = str(result.get("status", "—"))
        if result.get("applied") and result.get("in_image") is False:
            status = tr_ui(_CTX, "analysis.lca.card.found_not_applied", "Found, not applied")
        self.cards[0].set_metric(tr_ui(_CTX, "analysis.lca.card.status", "Status"), status)
        self.cards[1].set_metric(
            tr_ui(_CTX, "analysis.lca.card.edges", "Accepted edges"), str(len(rows))
        )
        after_by_position = {
            (o["x"], o["y"]): o for o in result.get("after", []) if o.get("accepted")
        }
        before_tpl = tr_ui(_CTX, "analysis.lca.legend.before", "{channel} before")
        after_tpl = tr_ui(_CTX, "analysis.lca.legend.after", "{channel} after")
        rms_titles = {
            "R": tr_ui(_CTX, "analysis.lca.card.r_rms", "R RMS before → after"),
            "B": tr_ui(_CTX, "analysis.lca.card.b_rms", "B RMS before → after"),
        }
        for channel, color, index in (("R", "#ef4444", 2), ("B", "#60a5fa", 3)):
            values = [o["shift"][channel] for o in rows]
            if values:
                self.plot.plot(
                    np.arange(len(values)),
                    values,
                    pen=None,
                    symbol="o",
                    symbolSize=5,
                    symbolBrush=color,
                    name=before_tpl.format(channel=channel),
                )
            pairs = [
                (i, after_by_position[(o["x"], o["y"])]["shift"][channel])
                for i, o in enumerate(rows)
                if "x" in o and "y" in o and (o["x"], o["y"]) in after_by_position
            ]
            if pairs:
                self.plot.plot(
                    [p[0] for p in pairs],
                    [p[1] for p in pairs],
                    pen=None,
                    symbol="x",
                    symbolSize=8,
                    symbolPen=color,
                    name=after_tpl.format(channel=channel),
                )
            verified = stats.get("verification", {}).get(channel, {})
            before, after_rms = (
                verified.get("before_projected_rms_px"),
                verified.get("after_projected_rms_px"),
            )
            self.cards[index].set_metric(
                rms_titles[channel],
                f"{before:.3f} → {after_rms:.3f} px"
                if before is not None and after_rms is not None
                else "—",
            )
        detail = tr_ui(
            _CTX,
            "analysis.lca.detail.base",
            "Projected shifts along the normals of accepted edges. RMS uses only verified "
            "regions; it is not an independent physical validation. Preview uses float32; "
            "export recomputes the fit.",
        )
        if result.get("status") == "INSUFFICIENT_COVERAGE":
            count = stats.get("accepted", len(rows))
            minimum = stats.get("config", {}).get("min_rois", 12)
            sectors = stats.get("sectors")
            radius = stats.get("radial_max")
            leverage = stats.get("max_projected_leverage")
            if radius is not None and leverage is not None:
                detail = tr_ui(
                    _CTX,
                    "analysis.lca.detail.insufficient_coverage",
                    "Insufficient coverage to fit the full field; no correction applied. "
                    "Edges: {count} (minimum {minimum}); sectors: {sectors} of 8 (minimum 4); "
                    "max radius: {radius} (coverage reference 0.65); max radial sensitivity: "
                    "{leverage} (minimum 0.12). Radius is normalized to the farthest corner. "
                    "Many edges clustered in one area do not guarantee spatial coverage; a "
                    "central chart may be insufficient. Sensitivity also depends on edge "
                    "orientation.",
                ).format(
                    count=count,
                    minimum=minimum,
                    sectors=sectors if sectors is not None else "—",
                    radius=f"{radius:.3f}",
                    leverage=f"{leverage:.3f}",
                )
        elif "LOW_RADIAL_COVERAGE" in stats.get("coverage_warnings", []):
            radius = stats.get("radial_max")
            if radius is not None:
                prefix = tr_ui(
                    _CTX,
                    "analysis.lca.detail.low_radial_coverage",
                    "Limited radial coverage (max radius {radius}, reference 0.65). The linear "
                    "fit is extrapolated outside measured zones; the result only has local "
                    "evidence and does not guarantee corner accuracy.",
                ).format(radius=f"{radius:.3f}")
                detail = f"{prefix} {detail}"
        if result.get("applied") and result.get("profile"):
            red, blue = terms_of_profile(result["profile"])
            shift = tr_ui(
                _CTX,
                "analysis.lca.detail.corner_shift",
                "Correction at the farthest corner: red {red} px, blue {blue} px.",
            ).format(red=f"{sum(red):+.2f}", blue=f"{sum(blue):+.2f}")
            detail = f"{shift} {detail}"
        self.detail_label.setText(detail)


class DeltaETab(_TwoColumnAnalysisTab):
    """Per-patch ΔE00 comparison with overlaid hatched bars for before vs. after."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            tr_ui(_CTX, "analysis.delta_e.plot_title", "ΔE00 error per patch"),
            (
                tr_ui(_CTX, "analysis.delta_e.card.mean", "Mean ΔE00"),
                tr_ui(_CTX, "analysis.delta_e.card.max", "Max ΔE00"),
                tr_ui(_CTX, "analysis.delta_e.card.min", "Min ΔE00"),
                tr_ui(_CTX, "analysis.delta_e.card.patches", "Matched patches"),
            ),
            parent,
        )
        bind_ui_id(self, "analysis.delta_e.tab")
        self._last_args: (
            tuple[
                list[tuple[str, dict[str, Any], dict[str, Any]]],
                LabReference | None,
                str,
                list[tuple[str, dict[str, Any], dict[str, Any]]] | None,
                bool,
            ]
            | None
        ) = None
        self._last_clear_message: str | None = None
        self._apply_static_texts()
        self.clear_plot()

    def _apply_static_texts(self) -> None:
        self.plot.setTitle(tr_ui(_CTX, "analysis.delta_e.plot_title", "ΔE00 error per patch"))
        self.plot.setLabel("left", tr_ui(_CTX, "analysis.delta_e.axis.y", "ΔE00"))
        self.plot.setLabel("bottom", tr_ui(_CTX, "analysis.delta_e.axis.x", "Patch"))

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        self._apply_static_texts()
        if self._last_args is not None:
            measurements, reference, status, baseline, override_active = self._last_args
            self.show_delta(
                measurements,
                reference,
                status,
                baseline_measurements=baseline,
                override_active=override_active,
            )
        else:
            self.clear_plot(self._last_clear_message)

    def clear_plot(self, message: str | None = None) -> None:
        self._last_args = None
        self._last_clear_message = message
        self.plot.clear()
        self.legend.clear()
        self.plot.getAxis("bottom").setTicks(None)
        self.plot.setYRange(0.0, 5.0, padding=0.0)
        self.state_label.setText(tr_ui(_CTX, "analysis.delta_e.state.empty", "ΔE00 — unmeasured"))
        self.state_label.setStyleSheet("font-weight: 600;")
        titles = (
            tr_ui(_CTX, "analysis.delta_e.card.mean", "Mean ΔE00"),
            tr_ui(_CTX, "analysis.delta_e.card.max", "Max ΔE00"),
            tr_ui(_CTX, "analysis.delta_e.card.min", "Min ΔE00"),
            tr_ui(_CTX, "analysis.delta_e.card.patches", "Matched patches"),
        )
        for card, title in zip(self.cards, titles, strict=True):
            card.set_metric(title, "—")
        self.detail_label.setText(
            message
            if message is not None
            else tr_ui(
                _CTX,
                "analysis.delta_e.detail.empty",
                "Plot pending; place the chart and click Measure CFA.",
            )
        )

    def show_delta(
        self,
        measurements: list[tuple[str, dict[str, Any], dict[str, Any]]],
        reference: LabReference | None,
        comparison_status: str,
        *,
        baseline_measurements: list[tuple[str, dict[str, Any], dict[str, Any]]] | None = None,
        override_active: bool = False,
    ) -> None:
        self.clear_plot()
        self._last_args = (
            measurements,
            reference,
            comparison_status,
            baseline_measurements,
            override_active,
        )
        bars, _ = graph_data(measurements, reference, ())
        if not bars:
            self.detail_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.delta_e.detail.no_pairs",
                    "No valid ΔE00 pairs ({status}). Load a compatible profile and a D50/2° Lab "
                    "reference.",
                ).format(status=comparison_status)
            )
            return

        self.plot.addItem(
            pg.InfiniteLine(pos=1.0, angle=0, pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine))
        )
        self.plot.addItem(
            pg.InfiniteLine(pos=2.0, angle=0, pen=pg.mkPen("#9ca3af", style=Qt.PenStyle.DotLine))
        )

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

        mean_title = tr_ui(_CTX, "analysis.delta_e.card.mean", "Mean ΔE00")
        max_title = tr_ui(_CTX, "analysis.delta_e.card.max", "Max ΔE00")
        min_title = tr_ui(_CTX, "analysis.delta_e.card.min", "Min ΔE00")
        patches_title = tr_ui(_CTX, "analysis.delta_e.card.patches", "Matched patches")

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
            self.legend.addItem(
                pg.PlotDataItem(pen=pg.mkPen("#94a3b8", width=6)),
                tr_ui(_CTX, "analysis.delta_e.legend.before", "Before (solid color)"),
            )
            self.legend.addItem(
                pg.PlotDataItem(pen=pg.mkPen("#f8fafc", width=2, style=Qt.PenStyle.DashLine)),
                tr_ui(_CTX, "analysis.delta_e.legend.after", "After (hatched)"),
            )
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.delta_e.state.before_after",
                    "Provisional ΔE00 — Before → After",
                )
            )
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
            mean_b, mean_a = float(np.mean(before_vals)), float(np.mean(after_vals))
            max_b, max_a = max(before_vals), max(after_vals)
            min_b, min_a = min(before_vals), min(after_vals)
            mean_color = "#f87171" if mean_a > mean_b + 1e-4 else "#34d399"
            self.cards[0].set_metric(mean_title, f"{mean_b:.2f} → {mean_a:.2f}", color=mean_color)
            self.cards[1].set_metric(max_title, f"{max_b:.2f} → {max_a:.2f}")
            self.cards[2].set_metric(min_title, f"{min_b:.2f} → {min_a:.2f}")
            self.cards[3].set_metric(patches_title, f"{len(bars)} / {len(measurements)}")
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
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.delta_e.state.current",
                    "Provisional ΔE00 — current measurement",
                )
            )
            self.state_label.setStyleSheet("font-weight: 600; color: #e5e7eb;")
            self.cards[0].set_metric(mean_title, f"{np.mean(after_vals):.2f}")
            self.cards[1].set_metric(max_title, f"{max(after_vals):.2f}")
            self.cards[2].set_metric(min_title, f"{min(after_vals):.2f}")
            self.cards[3].set_metric(patches_title, f"{len(bars)} / {len(measurements)}")

        self.plot.getAxis("bottom").setTicks(
            [[(i, str(int(p["id"])) if p["id"].isdigit() else p["id"]) for i, p in enumerate(bars)]]
        )
        self.plot.setYRange(0.0, max(5.0, max_de * 1.1), padding=0.0)
        self.detail_label.setText(
            tr_ui(
                _CTX,
                "analysis.delta_e.detail.measured",
                "Reference: {status}.\n"
                "Guidance scale (CIE ΔE00): < 1.0 barely perceptible difference; "
                "1.0–2.0 slight deviation; > 2.0 noticeable chromatic difference.\n"
                "Provisional measurement on superpixel preview; bar colors approximated in "
                "display sRGB.",
            ).format(status=comparison_status)
        )


class OecfTab(_TwoColumnAnalysisTab):
    """OECF response plot integrating measurement, estimation, and applied before/after."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            tr_ui(_CTX, "analysis.oecf.plot_title", "Tone response (OECF)"),
            (
                tr_ui(_CTX, "analysis.oecf.card.gain", "Gain / ΔEV"),
                tr_ui(_CTX, "analysis.oecf.card.rmse", "RMSE Y"),
                tr_ui(_CTX, "analysis.oecf.card.nonlin", "Max nonlinearity"),
                tr_ui(_CTX, "analysis.oecf.card.global_de", "Global ΔE00"),
            ),
            parent,
        )
        bind_ui_id(self, "analysis.oecf.tab")
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self._last_diagnosis: tuple[dict[str, Any], str] | None = None
        self._last_measurement: (
            tuple[
                list[tuple[str, dict[str, Any], dict[str, Any]]],
                LabReference | None,
                tuple[str, ...],
                str,
                list[dict[str, Any]] | None,
                bool,
            ]
            | None
        ) = None
        self._last_diag_applied: bool = False
        self._last_clear_message: str | None = None
        self._apply_static_texts()
        self.clear_plot()

    def _apply_static_texts(self) -> None:
        self.plot.setTitle(tr_ui(_CTX, "analysis.oecf.plot_title", "Tone response (OECF)"))
        self.plot.setLabel("bottom", tr_ui(_CTX, "analysis.oecf.axis.x", "Reference relative Y"))
        self.plot.setLabel(
            "left", tr_ui(_CTX, "analysis.oecf.axis.y", "Measured Y / reference white")
        )

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        self._apply_static_texts()
        if self._last_measurement is not None:
            meas, ref, neutral_seq, status, baseline, applied = self._last_measurement
            self.show_measurement(
                meas,
                ref,
                neutral_seq,
                status,
                baseline_points=baseline,
                applied=applied,
            )
        elif self._last_diagnosis is not None:
            data, detail_message = self._last_diagnosis
            self.show_diagnosis(data, detail_message, applied=self._last_diag_applied)
        else:
            self.clear_plot(self._last_clear_message)

    def _apply_range(self, *arrays: np.ndarray) -> None:
        top = 1.05
        for arr in arrays:
            if arr.size:
                top = max(top, float(np.max(arr)) * 1.05)
        self.plot.setXRange(0.0, top, padding=0.0)
        self.plot.setYRange(0.0, top, padding=0.0)

    def clear_plot(
        self,
        message: str | None = None,
        *,
        drop_diagnosis: bool = True,
    ) -> None:
        if drop_diagnosis:
            self._last_measurement = None
            self._last_diagnosis = None
        self._last_clear_message = message
        self.plot.clear()
        self.legend.clear()
        self._apply_range()
        self.state_label.setText(
            tr_ui(_CTX, "analysis.oecf.state.empty", "Tone status: unmeasured")
        )
        self.state_label.setStyleSheet("font-weight: 600;")
        titles = (
            tr_ui(_CTX, "analysis.oecf.card.gain", "Gain / ΔEV"),
            tr_ui(_CTX, "analysis.oecf.card.rmse", "RMSE Y"),
            tr_ui(_CTX, "analysis.oecf.card.nonlin", "Max nonlinearity"),
            tr_ui(_CTX, "analysis.oecf.card.global_de", "Global ΔE00"),
        )
        for card, title in zip(self.cards, titles, strict=True):
            card.set_metric(title, "—")
        self.detail_label.setText(
            message
            if message is not None
            else tr_ui(
                _CTX,
                "analysis.oecf.detail.empty",
                "Plot pending; place the chart, click Measure CFA, and then Estimate Tone.",
            )
        )

    def show_measurement(
        self,
        measurements: list[tuple[str, dict[str, Any], dict[str, Any]]],
        reference: LabReference | None,
        neutral_sequence: tuple[str, ...],
        comparison_status: str,
        *,
        baseline_points: list[dict[str, Any]] | None = None,
        applied: bool = False,
    ) -> None:
        self.clear_plot(drop_diagnosis=False)
        self._last_measurement = (
            measurements,
            reference,
            neutral_sequence,
            comparison_status,
            baseline_points,
            applied,
        )
        _, points = graph_data(measurements, reference, neutral_sequence)
        if not points:
            reason = (
                tr_ui(
                    _CTX,
                    "analysis.oecf.detail.no_neutral_catalog",
                    "The chart does not declare a neutral sequence in the catalog.",
                )
                if not neutral_sequence
                else tr_ui(
                    _CTX,
                    "analysis.oecf.detail.no_neutral_pairs",
                    "No valid neutral scale pairs.",
                )
            )
            self.detail_label.setText(f"{comparison_status}. {reason}")
            return

        x = np.array([p["reference_y"] for p in points], dtype=np.float64)
        y = np.array([p["measured_y"] for p in points], dtype=np.float64)

        if applied and baseline_points:
            bx = np.array([p["reference_y"] for p in baseline_points], dtype=np.float64)
            by = np.array([p["measured_y"] for p in baseline_points], dtype=np.float64)
            top = max(
                1.05,
                float(np.max(x)) * 1.05,
                float(np.max(y)) * 1.05,
                float(np.max(bx)) * 1.05,
                float(np.max(by)) * 1.05,
            )
            self.plot.plot(
                [0.0, top],
                [0.0, top],
                name=tr_ui(_CTX, "analysis.oecf.legend.ideal", "Ideal (y = x)"),
                pen=pg.mkPen("#a0a0a0", width=1.8, style=Qt.PenStyle.DashLine),
            )
            self.plot.plot(
                bx,
                by,
                name=tr_ui(_CTX, "analysis.oecf.legend.before", "Before (no curve)"),
                pen=pg.mkPen("#fbbf24", width=1.6, style=Qt.PenStyle.DashLine),
                symbol="o",
                symbolSize=5,
            )
            self.plot.plot(
                x,
                y,
                name=tr_ui(_CTX, "analysis.oecf.legend.after_applied", "After (actual applied)"),
                pen=pg.mkPen("#10b981", width=2.2),
                symbol="o",
                symbolSize=7,
            )
            self._apply_range(x, y, bx, by)
            rmse_before = float(np.sqrt(np.mean((by - bx) ** 2)))
            rmse_after = float(np.sqrt(np.mean((y - x) ** 2)))
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.oecf.state.applied_before_after",
                    "Tone status: Curve applied (Before → Actual after)",
                )
            )
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
            self.cards[1].set_metric(
                tr_ui(_CTX, "analysis.oecf.card.rmse_before_after", "RMSE Y (before → actual)"),
                f"{rmse_before:.4g} → {rmse_after:.4g}",
                color="#34d399",
            )
            if self._last_diagnosis is not None:
                diag_data, detail_msg = self._last_diagnosis
                self.cards[0].set_metric(
                    tr_ui(_CTX, "analysis.oecf.card.gain", "Gain / ΔEV"),
                    f"{diag_data['gain']:.4g}× ({diag_data['ev_shift']:+.2f} EV)",
                )
                self.cards[2].set_metric(
                    tr_ui(_CTX, "analysis.oecf.card.nonlin", "Max nonlinearity"),
                    f"{diag_data['max_nonlinear']:.4g}",
                )
                self._set_impact_card(diag_data.get("delta_e_impact"))
                self.detail_label.setText(
                    f"{agent_texts.recommendation(diag_data)}\n\n{detail_msg}"
                )
            else:
                self.cards[0].set_metric(
                    tr_ui(_CTX, "analysis.oecf.card.neutral_levels", "Neutral levels"),
                    f"{len(points)} / {len(neutral_sequence)}",
                )
                self.detail_label.setText(
                    tr_ui(
                        _CTX,
                        "analysis.oecf.detail.applied_no_diag",
                        "{status}. {count}/{total} neutral patches.\n"
                        "Reference Y derived from L*; not measured density.",
                    ).format(
                        status=comparison_status,
                        count=len(points),
                        total=len(neutral_sequence),
                    )
                )
            return

        if self._last_diagnosis is not None and not applied:
            diag_data, detail_msg = self._last_diagnosis
            self.show_diagnosis(diag_data, detail_msg, applied=False)
            return

        top = max(1.05, float(np.max(x)) * 1.05, float(np.max(y)) * 1.05)
        self.plot.plot(
            [0.0, top],
            [0.0, top],
            name=tr_ui(_CTX, "analysis.oecf.legend.ideal", "Ideal (y = x)"),
            pen=pg.mkPen("#a0a0a0", width=1.8, style=Qt.PenStyle.DashLine),
        )
        self.plot.plot(
            x,
            y,
            name=tr_ui(_CTX, "analysis.oecf.legend.current", "Current measurement"),
            pen=pg.mkPen("#fbbf24", width=2.0),
            symbol="o",
            symbolSize=7,
        )
        self._apply_range(x, y)
        rmse = float(np.sqrt(np.mean((y - x) ** 2)))
        self.state_label.setText(
            tr_ui(
                _CTX,
                "analysis.oecf.state.base",
                "Tone status: Baseline measurement (not estimated)",
            )
        )
        self.state_label.setStyleSheet("font-weight: 600; color: #e5e7eb;")
        self.cards[0].set_metric(
            tr_ui(_CTX, "analysis.oecf.card.neutral_levels", "Neutral levels"),
            f"{len(points)} / {len(neutral_sequence)}",
        )
        self.cards[1].set_metric(
            tr_ui(_CTX, "analysis.oecf.card.rmse_current", "Current RMSE Y"), f"{rmse:.4g}"
        )
        self.cards[2].set_metric(tr_ui(_CTX, "analysis.oecf.card.gain", "Gain / ΔEV"), "—")
        self.cards[3].set_metric(tr_ui(_CTX, "analysis.oecf.card.global_de", "Global ΔE00"), "—")
        self.detail_label.setText(
            tr_ui(
                _CTX,
                "analysis.oecf.detail.base",
                "{status}. {count}/{total} neutral patches.\n"
                "Reference Y derived from L*; not measured density.\n"
                "Click «Estimate Tone» to evaluate EV gain and candidate curve.",
            ).format(status=comparison_status, count=len(points), total=len(neutral_sequence))
        )

    def _set_impact_card(self, impact: dict[str, Any] | None) -> None:
        if impact is None:
            self.cards[3].set_metric(
                tr_ui(_CTX, "analysis.oecf.card.global_de", "Global ΔE00"), "—"
            )
            return
        worsens = bool(impact.get("worsens_global"))
        color = "#f87171" if worsens else "#34d399"
        title = (
            tr_ui(
                _CTX,
                "analysis.oecf.card.global_de_not_rec",
                "Global ΔE00 ({count} p.) — NOT REC.",
            )
            if worsens
            else tr_ui(_CTX, "analysis.oecf.card.global_de_count", "Global ΔE00 ({count} p.)")
        ).format(count=impact["count"])
        if impact.get("mean_curve") is not None:
            self.cards[3].set_metric(
                title, f"{impact['mean_before']:.2f} → {impact['mean_curve']:.2f}", color=color
            )
        else:
            self.cards[3].set_metric(
                title, f"{impact['mean_before']:.2f} → {impact['mean_gain']:.2f}", color=color
            )

    def show_diagnosis(
        self, data: dict[str, Any], detail_message: str, *, applied: bool = False
    ) -> None:
        self._last_diagnosis = (data, detail_message)
        self._last_diag_applied = applied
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
        self.plot.plot(
            [0.0, top],
            [0.0, top],
            name=tr_ui(_CTX, "analysis.oecf.legend.ideal", "Ideal (y = x)"),
            pen=pg.mkPen("#a0a0a0", width=1.8, style=Qt.PenStyle.DashLine),
        )
        if ref_y.size:
            self.plot.plot(
                ref_y,
                meas_y,
                name=tr_ui(_CTX, "analysis.oecf.legend.uncorrected", "Current (uncorrected)"),
                pen=pg.mkPen("#fbbf24", width=1.8, style=Qt.PenStyle.DashLine),
                symbol="o",
                symbolSize=6,
            )
            self.plot.plot(
                ref_y,
                gain_y,
                name=tr_ui(
                    _CTX,
                    "analysis.oecf.legend.gain_proposal",
                    "Gain proposal ({ev_shift} EV)",
                ).format(ev_shift=f"{data['ev_shift']:+.2f}"),
                pen=pg.mkPen("#38bdf8", width=1.8, style=Qt.PenStyle.DotLine),
                symbol="t",
                symbolSize=6,
            )
        if data["curve_y"] is not None and ref_y.size:
            self.plot.plot(
                ref_y,
                ref_y,
                name=tr_ui(_CTX, "analysis.oecf.legend.pchip_nodes", "PCHIP curve (nodes)"),
                pen=pg.mkPen("#10b981", width=2.0),
                symbol="o",
                symbolSize=5,
            )
            self.plot.addItem(
                pg.InfiniteLine(
                    pos=data["ref_min"],
                    angle=90,
                    pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine),
                )
            )
            self.plot.addItem(
                pg.InfiniteLine(
                    pos=data["ref_max"],
                    angle=90,
                    pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine),
                )
            )

        self._apply_range(ref_y, meas_y, gain_y)
        self.set_applied(applied)
        self.cards[0].set_metric(
            tr_ui(_CTX, "analysis.oecf.card.gain", "Gain / ΔEV"),
            f"{data['gain']:.4g}× ({data['ev_shift']:+.2f} EV)",
        )
        self.cards[1].set_metric(
            tr_ui(_CTX, "analysis.oecf.card.rmse_scalar", "RMSE Y (base → scalar)"),
            f"{data['rmse_before']:.4g} → {data['rmse_gain']:.4g}",
        )
        self.cards[2].set_metric(
            tr_ui(_CTX, "analysis.oecf.card.nonlin", "Max nonlinearity"),
            f"{data['max_nonlinear']:.4g}",
        )
        self._set_impact_card(data.get("delta_e_impact"))
        self.detail_label.setText(f"{agent_texts.recommendation(data)}\n\n{detail_message}")

    def set_applied(self, applied: bool) -> None:
        self._last_diag_applied = applied
        if self._last_diagnosis is None and not applied:
            return
        severity = self._last_diagnosis[0].get("severity") if self._last_diagnosis else None
        if applied:
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.oecf.state.applied",
                    "Tone status: Applied in preview and export",
                )
            )
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
        elif severity == "not_recommended":
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.oecf.state.not_recommended",
                    "Tone status: Estimated proposal (not recommended)",
                )
            )
            self.state_label.setStyleSheet("font-weight: 600; color: #f87171;")
        else:
            color = {
                "negligible": "#34d399",
                "exposure_only": "#fbbf24",
                "nonlinear": "#f87171",
            }.get(severity, "#e5e7eb")
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.oecf.state.not_applied",
                    "Tone status: Estimated proposal (not applied)",
                )
            )
            self.state_label.setStyleSheet(f"font-weight: 600; color: {color};")


class WbTab(_TwoColumnAnalysisTab):
    """Unified neutral chromaticity WB tab (base, estimated proposal, and applied before/after)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            tr_ui(_CTX, "analysis.wb.plot_title", "Neutral chromatic deviation (WB)"),
            (
                tr_ui(_CTX, "analysis.wb.card.mean_da", "Mean Δa*"),
                tr_ui(_CTX, "analysis.wb.card.mean_db", "Mean Δb*"),
                tr_ui(_CTX, "analysis.wb.card.rms_dc", "RMS ΔC*ab"),
                tr_ui(_CTX, "analysis.wb.card.neutral_patches", "Neutral patches"),
            ),
            parent,
        )
        bind_ui_id(self, "analysis.wb.tab")
        self._last_diagnosis: tuple[dict[str, Any], str] | None = None
        self._last_measurement: (
            tuple[
                list[tuple[str, dict[str, Any], dict[str, Any]]],
                LabReference | None,
                tuple[str, ...],
                str,
                list[tuple[str, dict[str, Any], dict[str, Any]]] | None,
                bool,
            ]
            | None
        ) = None
        self._last_diag_applied: bool = False
        self._last_clear_message: str | None = None
        self._apply_static_texts()
        self.clear_plot()

    def _apply_static_texts(self) -> None:
        self.plot.setTitle(
            tr_ui(_CTX, "analysis.wb.plot_title", "Neutral chromatic deviation (WB)")
        )
        self.plot.setLabel("bottom", tr_ui(_CTX, "analysis.wb.axis.x", "Reference relative Y"))
        self.plot.setLabel(
            "left", tr_ui(_CTX, "analysis.wb.axis.y", "Lab deviation (measured − reference)")
        )

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        self._apply_static_texts()
        if self._last_measurement is not None:
            meas, ref, neutral_seq, status, baseline, applied = self._last_measurement
            self.show_measurement(
                meas,
                ref,
                neutral_seq,
                status,
                baseline_measurements=baseline,
                applied=applied,
            )
        elif self._last_diagnosis is not None:
            data, detail_message = self._last_diagnosis
            self.show_diagnosis(data, detail_message, applied=self._last_diag_applied)
        else:
            self.clear_plot(self._last_clear_message)

    def _add_guides(self) -> None:
        self.plot.addItem(
            pg.InfiniteLine(pos=0.0, angle=0, pen=pg.mkPen("#aaaaaa", style=Qt.PenStyle.DashLine))
        )
        self.plot.addItem(
            pg.InfiniteLine(pos=1.0, angle=0, pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine))
        )
        self.plot.addItem(
            pg.InfiniteLine(pos=-1.0, angle=0, pen=pg.mkPen("#6b7280", style=Qt.PenStyle.DotLine))
        )

    def _apply_y_range(self, *arrays: np.ndarray) -> None:
        max_abs = max((float(np.max(np.abs(a))) for a in arrays if a.size), default=0.0)
        limit = max(4.0, max_abs * 1.1)
        self.plot.setYRange(-limit, limit, padding=0.0)

    def clear_plot(
        self,
        message: str | None = None,
        *,
        drop_diagnosis: bool = True,
    ) -> None:
        if drop_diagnosis:
            self._last_measurement = None
            self._last_diagnosis = None
        self._last_clear_message = message
        self.plot.clear()
        self.legend.clear()
        self.plot.setYRange(-4.0, 4.0, padding=0.0)
        self.state_label.setText(tr_ui(_CTX, "analysis.wb.state.empty", "WB status: unmeasured"))
        self.state_label.setStyleSheet("font-weight: 600;")
        titles = (
            tr_ui(_CTX, "analysis.wb.card.mean_da", "Mean Δa*"),
            tr_ui(_CTX, "analysis.wb.card.mean_db", "Mean Δb*"),
            tr_ui(_CTX, "analysis.wb.card.rms_dc", "RMS ΔC*ab"),
            tr_ui(_CTX, "analysis.wb.card.neutral_patches", "Neutral patches"),
        )
        for card, title in zip(self.cards, titles, strict=True):
            card.set_metric(title, "—")
        self.detail_label.setText(
            message
            if message is not None
            else tr_ui(
                _CTX,
                "analysis.wb.detail.empty",
                "Plot pending; place the chart, click Measure CFA, and then Estimate WB.",
            )
        )

    def show_measurement(
        self,
        measurements: list[tuple[str, dict[str, Any], dict[str, Any]]],
        reference: LabReference | None,
        neutral_sequence: tuple[str, ...],
        comparison_status: str,
        *,
        baseline_measurements: list[tuple[str, dict[str, Any], dict[str, Any]]] | None = None,
        applied: bool = False,
    ) -> None:
        self.clear_plot(drop_diagnosis=False)
        self._last_measurement = (
            measurements,
            reference,
            neutral_sequence,
            comparison_status,
            baseline_measurements,
            applied,
        )
        if reference is None or not neutral_sequence:
            reason = (
                tr_ui(
                    _CTX,
                    "analysis.wb.detail.no_neutral_catalog",
                    "The chart does not declare a neutral sequence in the catalog.",
                )
                if not neutral_sequence
                else tr_ui(
                    _CTX,
                    "analysis.wb.detail.no_reference",
                    "No compatible reference ({status}).",
                ).format(status=comparison_status)
            )
            self.detail_label.setText(reason)
            return

        data = wb_calibration_plot_data(measurements, reference, neutral_sequence)
        x = data["x"]
        if not x.size:
            self.detail_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.wb.detail.no_neutral_pairs",
                    "{status}. No valid neutral Lab pairs.",
                ).format(status=comparison_status)
            )
            return

        self._add_guides()
        if applied and baseline_measurements is not None:
            base = wb_calibration_plot_data(baseline_measurements, reference, neutral_sequence)
            bx = base["x"]
            if bx.size:
                self.plot.plot(
                    bx,
                    base["before_da"],
                    name=tr_ui(_CTX, "analysis.wb.legend.da_before", "Δa* before"),
                    pen=pg.mkPen("#e879f9", width=1.5, style=Qt.PenStyle.DashLine),
                )
                self.plot.plot(
                    bx,
                    base["before_db"],
                    name=tr_ui(_CTX, "analysis.wb.legend.db_before", "Δb* before"),
                    pen=pg.mkPen("#fbbf24", width=1.5, style=Qt.PenStyle.DashLine),
                )
            self.plot.plot(
                x,
                data["before_da"],
                name=tr_ui(_CTX, "analysis.wb.legend.da_after_actual", "Δa* after (actual)"),
                pen=pg.mkPen("#e879f9", width=2.2),
                symbol="o",
                symbolSize=6,
            )
            self.plot.plot(
                x,
                data["before_db"],
                name=tr_ui(_CTX, "analysis.wb.legend.db_after_actual", "Δb* after (actual)"),
                pen=pg.mkPen("#fbbf24", width=2.2),
                symbol="o",
                symbolSize=6,
            )
            self._apply_y_range(
                data["before_da"], data["before_db"], base["before_da"], base["before_db"]
            )
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.wb.state.applied",
                    "WB status: Applied in preview and export",
                )
            )
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
            self.cards[0].set_metric(
                tr_ui(_CTX, "analysis.wb.card.mean_da", "Mean Δa*"),
                f"{base['mean_da']:+.2f} → {data['mean_da']:+.2f}",
            )
            self.cards[1].set_metric(
                tr_ui(_CTX, "analysis.wb.card.mean_db", "Mean Δb*"),
                f"{base['mean_db']:+.2f} → {data['mean_db']:+.2f}",
            )
            rms_color = "#f87171" if data["rms_before"] > base["rms_before"] + 1e-4 else "#34d399"
            self.cards[2].set_metric(
                tr_ui(_CTX, "analysis.wb.card.rms_dc_actual", "RMS ΔC*ab (actual)"),
                f"{base['rms_before']:.3f} → {data['rms_before']:.3f}",
                color=rms_color,
            )
            if self._last_diagnosis is not None:
                diag_data, detail_msg = self._last_diagnosis
                if diag_data["gain_delta_pct"] is not None:
                    dr, db = diag_data["gain_delta_pct"]
                    self.cards[3].set_metric(
                        tr_ui(_CTX, "analysis.wb.card.gain_adj", "R/G | B/G adjustment"),
                        f"{dr:+.2f}% | {db:+.2f}%",
                    )
                else:
                    self.cards[3].set_metric(
                        tr_ui(_CTX, "analysis.wb.card.neutral_patches", "Neutral patches"),
                        f"{x.size} / {len(neutral_sequence)}",
                    )
                self.detail_label.setText(
                    f"{agent_texts.recommendation(diag_data)}\n\n{detail_msg}"
                )
            else:
                self.cards[3].set_metric(
                    tr_ui(_CTX, "analysis.wb.card.neutral_patches", "Neutral patches"),
                    f"{x.size} / {len(neutral_sequence)}",
                )
                self.detail_label.setText(
                    tr_ui(
                        _CTX,
                        "analysis.wb.detail.applied_no_diag",
                        "{status}. Curves measured after applying the candidate WB.",
                    ).format(status=comparison_status)
                )
            return

        if self._last_diagnosis is not None and not applied:
            diag_data, detail_msg = self._last_diagnosis
            self.show_diagnosis(diag_data, detail_msg, applied=False)
            return

        self.plot.plot(
            x,
            data["before_da"],
            name=tr_ui(_CTX, "analysis.wb.legend.da_axis", "Δa* green − / magenta +"),
            pen=pg.mkPen("#e879f9", width=2.0),
            symbol="o",
            symbolSize=6,
        )
        self.plot.plot(
            x,
            data["before_db"],
            name=tr_ui(_CTX, "analysis.wb.legend.db_axis", "Δb* blue − / yellow +"),
            pen=pg.mkPen("#fbbf24", width=2.0),
            symbol="o",
            symbolSize=6,
        )
        self._apply_y_range(data["before_da"], data["before_db"])
        self.state_label.setText(
            tr_ui(
                _CTX,
                "analysis.wb.state.base",
                "WB status: Baseline measurement (not estimated)",
            )
        )
        self.state_label.setStyleSheet("font-weight: 600; color: #e5e7eb;")
        self.cards[0].set_metric(
            tr_ui(_CTX, "analysis.wb.card.mean_da", "Mean Δa*"), f"{data['mean_da']:+.3f}"
        )
        self.cards[1].set_metric(
            tr_ui(_CTX, "analysis.wb.card.mean_db", "Mean Δb*"), f"{data['mean_db']:+.3f}"
        )
        self.cards[2].set_metric(
            tr_ui(_CTX, "analysis.wb.card.rms_dc", "RMS ΔC*ab"), f"{data['rms_before']:.3f}"
        )
        self.cards[3].set_metric(
            tr_ui(_CTX, "analysis.wb.card.neutral_patches", "Neutral patches"),
            f"{x.size} / {len(neutral_sequence)}",
        )
        self.detail_label.setText(
            tr_ui(
                _CTX,
                "analysis.wb.detail.base",
                "{recommendation}\nReference: {status}.\n"
                "Click «Estimate WB» to compute the proposal and compare before vs. predicted.",
            ).format(recommendation=agent_texts.recommendation(data), status=comparison_status)
        )

    def _set_impact_card(self, impact: dict[str, Any] | None) -> None:
        if impact is None:
            self.cards[3].set_metric(tr_ui(_CTX, "analysis.wb.card.global_de", "Global ΔE00"), "—")
            return
        worsens = bool(impact.get("worsens_global"))
        color = "#f87171" if worsens else "#34d399"
        title = (
            tr_ui(_CTX, "analysis.wb.card.global_de_not_rec", "Global ΔE00 ({count} p.) — NOT REC.")
            if worsens
            else tr_ui(_CTX, "analysis.wb.card.global_de_count", "Global ΔE00 ({count} p.)")
        ).format(count=impact["count"])
        val = tr_ui(
            _CTX,
            "analysis.wb.card.global_de_val",
            "{mean_before} → {mean_after} (max {max_after})",
        ).format(
            mean_before=f"{impact['mean_before']:.2f}",
            mean_after=f"{impact['mean_after']:.2f}",
            max_after=f"{impact['max_after']:.2f}",
        )
        self.cards[3].set_metric(title, val, color=color)

    def show_diagnosis(
        self, data: dict[str, Any], detail_message: str, *, applied: bool = False
    ) -> None:
        self._last_diagnosis = (data, detail_message)
        self._last_diag_applied = applied
        self.plot.clear()
        self.legend.clear()
        self._add_guides()

        all_vals: list[np.ndarray] = []
        x = data["x"]
        if x.size:
            self.plot.plot(
                x,
                data["before_da"],
                name=tr_ui(_CTX, "analysis.wb.legend.da_current", "Current Δa*"),
                pen=pg.mkPen("#e879f9", width=2.0),
                symbol="o",
                symbolSize=6,
            )
            self.plot.plot(
                x,
                data["before_db"],
                name=tr_ui(_CTX, "analysis.wb.legend.db_current", "Current Δb*"),
                pen=pg.mkPen("#fbbf24", width=2.0),
                symbol="o",
                symbolSize=6,
            )
            all_vals.extend((data["before_da"], data["before_db"]))

        pred_x = data["pred_x"]
        if pred_x.size:
            self.plot.plot(
                pred_x,
                data["pred_da"],
                name=tr_ui(_CTX, "analysis.wb.legend.da_pred", "Predicted Δa*"),
                pen=pg.mkPen("#e879f9", width=1.8, style=Qt.PenStyle.DashLine),
            )
            self.plot.plot(
                pred_x,
                data["pred_db"],
                name=tr_ui(_CTX, "analysis.wb.legend.db_pred", "Predicted Δb*"),
                pen=pg.mkPen("#fbbf24", width=1.8, style=Qt.PenStyle.DashLine),
            )
            all_vals.extend((data["pred_da"], data["pred_db"]))

        self._apply_y_range(*all_vals)
        self.set_applied(applied)

        self.cards[0].set_metric(
            tr_ui(_CTX, "analysis.wb.card.mean_da_db", "Mean Δa* / Δb*"),
            f"{data['mean_da']:+.2f} / {data['mean_db']:+.2f}",
        )
        if data["rms_after"] is not None:
            self.cards[1].set_metric(
                tr_ui(_CTX, "analysis.wb.card.rms_dc_pred", "RMS ΔC*ab (predicted)"),
                f"{data['rms_before']:.3f} → {data['rms_after']:.3f}",
            )
        else:
            self.cards[1].set_metric(
                tr_ui(_CTX, "analysis.wb.card.rms_dc", "RMS ΔC*ab"),
                f"{data['rms_before']:.3f}",
            )
        if data["gain_delta_pct"] is not None:
            dr, db = data["gain_delta_pct"]
            self.cards[2].set_metric(
                tr_ui(_CTX, "analysis.wb.card.gain_adj", "R/G | B/G adjustment"),
                f"{dr:+.2f}% | {db:+.2f}%",
            )
        else:
            self.cards[2].set_metric(
                tr_ui(_CTX, "analysis.wb.card.gain_adj", "R/G | B/G adjustment"), "—"
            )
        self._set_impact_card(data.get("delta_e_impact"))
        self.detail_label.setText(f"{agent_texts.recommendation(data)}\n\n{detail_message}")

    def set_applied(self, applied: bool) -> None:
        self._last_diag_applied = applied
        if self._last_diagnosis is None and not applied:
            return
        severity = self._last_diagnosis[0].get("severity") if self._last_diagnosis else None
        if applied:
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.wb.state.applied",
                    "WB status: Applied in preview and export",
                )
            )
            self.state_label.setStyleSheet("font-weight: 600; color: #34d399;")
        elif severity == "not_recommended":
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.wb.state.not_recommended",
                    "WB status: Estimated proposal (not recommended)",
                )
            )
            self.state_label.setStyleSheet("font-weight: 600; color: #f87171;")
        else:
            color = {
                "negligible": "#34d399",
                "mild": "#fbbf24",
                "significant": "#f87171",
            }.get(severity, "#e5e7eb")
            self.state_label.setText(
                tr_ui(
                    _CTX,
                    "analysis.wb.state.not_applied",
                    "WB status: Estimated proposal (not applied)",
                )
            )
            self.state_label.setStyleSheet(f"font-weight: 600; color: {color};")
