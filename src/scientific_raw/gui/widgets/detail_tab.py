"""Detail tab: false-color map of local band energy, its reliability and statistics."""

from __future__ import annotations

from typing import Any

import numpy as np
import pyqtgraph as pg  # type: ignore[import-untyped]
from PySide6.QtCore import QEvent, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.detail.engine import BAND_NAMES, BANDS, WINDOW_SIZES, DetailState
from scientific_raw.detail.render import (
    FIXED_RANGES,
    MAP_UNITS,
    STATE_COLORS,
    overlay_rect,
    render_map,
    viridis,
)
from scientific_raw.detail.service import DetailAnalysis
from scientific_raw.gui.widgets.analysis_tabs import MetricCard
from scientific_raw.gui.widgets.preview_canvas import PreviewCanvas
from scientific_raw.gui.widgets.zoom_bar import ZoomBar
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "DetailTab"
_WARNING_STYLE = "color: #fbbf24; font-weight: 600;"
_NORMAL_STYLE = "font-weight: 600;"


class DetailTab(QWidget):
    """Controls, map viewer and figures of one detail analysis."""

    analyze_requested = Signal()
    cancel_requested = Signal()
    export_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        bind_ui_id(self, "detail.tab")
        self.analysis: DetailAnalysis | None = None
        self._limits = dict(FIXED_RANGES)
        self._hover: tuple[int, int] | None = None
        self._status = "empty"
        self._message = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(4)

        run_row = QHBoxLayout()
        self.stage_lbl = QLabel()
        self.stage_combo = bind_ui_id(QComboBox(), "detail.stage_combo")
        self.stage_combo.addItem("", "capture")
        self.stage_combo.addItem("", "developed")
        self.window_lbl = QLabel()
        self.window_combo = bind_ui_id(QComboBox(), "detail.window_combo")
        for size in WINDOW_SIZES:
            self.window_combo.addItem(f"{size} px", size)
        self.window_combo.setCurrentIndex(WINDOW_SIZES.index(128))
        self.analyze_btn = bind_ui_id(QPushButton(), "detail.analyze_btn")
        self.cancel_btn = bind_ui_id(QPushButton(), "detail.cancel_btn")
        self.export_btn = bind_ui_id(QPushButton(), "detail.export_btn")
        for widget in (
            self.stage_lbl,
            self.stage_combo,
            self.window_lbl,
            self.window_combo,
            self.analyze_btn,
            self.cancel_btn,
            self.export_btn,
        ):
            run_row.addWidget(widget)
        run_row.addStretch(1)
        root.addLayout(run_row)

        map_row = QHBoxLayout()
        self.map_lbl = QLabel()
        self.map_combo = bind_ui_id(QComboBox(), "detail.map_combo")
        for name in ("fine_band_energy", *BAND_NAMES, "hfer", "centroid", "state"):
            self.map_combo.addItem("", name)
        self.scale_combo = bind_ui_id(QComboBox(), "detail.scale_combo")
        self.scale_combo.addItem("", "auto")
        self.scale_combo.addItem("", "fixed")
        self.low_spin = bind_ui_id(QDoubleSpinBox(), "detail.scale_low")
        self.high_spin = bind_ui_id(QDoubleSpinBox(), "detail.scale_high")
        for spin in (self.low_spin, self.high_spin):
            spin.setRange(-200.0, 200.0)
            spin.setDecimals(2)
        self.opacity_lbl = QLabel()
        self.opacity_slider = bind_ui_id(QSlider(Qt.Orientation.Horizontal), "detail.opacity")
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(65)
        self.opacity_slider.setFixedWidth(120)
        for widget in (
            self.map_lbl,
            self.map_combo,
            self.scale_combo,
            self.low_spin,
            self.high_spin,
            self.opacity_lbl,
            self.opacity_slider,
        ):
            map_row.addWidget(widget)
        map_row.addStretch(1)
        root.addLayout(map_row)

        self.state_label = bind_ui_id(QLabel(), "detail.status_label")
        self.state_label.setWordWrap(True)

        # Two halves of fixed ratio, as in the other analysis tabs: map left, figures right.
        columns = QHBoxLayout()
        columns.setSpacing(10)
        root.addLayout(columns, 1)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(3)
        self.canvas = PreviewCanvas(enable_menu=False)
        self.overlay = pg.ImageItem(axisOrder="row-major")
        self.overlay.setZValue(10)
        self.canvas.plot_widget.addItem(self.overlay)
        self.window_marker = pg.PlotCurveItem(pen=pg.mkPen((255, 255, 255, 220), width=2))
        self.window_marker.setZValue(11)
        self.canvas.plot_widget.addItem(self.window_marker, ignoreBounds=True)
        left_layout.addWidget(self.canvas, 1)

        legend_row = QHBoxLayout()
        self.low_label = QLabel()
        self.colorbar = QLabel()
        self.colorbar.setFixedHeight(12)
        self.colorbar.setScaledContents(True)
        gradient = viridis(np.linspace(0, 1, 256)[None, :]).copy()
        self.colorbar.setPixmap(
            QPixmap.fromImage(
                QImage(gradient.data, 256, 1, 768, QImage.Format.Format_RGB888).copy()
            )
        )
        self.high_label = QLabel()
        legend_row.addWidget(self.low_label)
        legend_row.addWidget(self.colorbar, 1)
        legend_row.addWidget(self.high_label)
        left_layout.addLayout(legend_row)
        self.legend_label = QLabel()
        self.legend_label.setWordWrap(True)
        self.legend_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        left_layout.addWidget(self.legend_label)
        self.zoom = ZoomBar()
        self.zoom.set_low_quality_warning(False)
        left_layout.addWidget(self.zoom)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)
        right_layout.addWidget(self.state_label)
        cards = QGridLayout()
        cards.setSpacing(6)
        self.cards = [MetricCard("") for _ in range(4)]
        for index, card in enumerate(self.cards):
            cards.addWidget(card, index // 2, index % 2)
        right_layout.addLayout(cards)
        # Chart and table take turns, so each gets the whole height below the cards.
        self.figure_tabs = bind_ui_id(QTabWidget(), "detail.figure_tabs")
        right_layout.addWidget(self.figure_tabs, 1)
        chart_page = QWidget()
        chart_layout = QVBoxLayout(chart_page)
        chart_layout.setContentsMargins(4, 4, 4, 4)
        table_page = QWidget()
        table_layout = QVBoxLayout(table_page)
        table_layout.setContentsMargins(4, 4, 4, 4)
        self.figure_tabs.addTab(chart_page, "")
        self.figure_tabs.addTab(table_page, "")
        self.band_table = bind_ui_id(QTableWidget(len(BANDS), 5), "detail.band_table")
        self.band_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.band_table.verticalHeader().hide()
        self.band_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.band_table.verticalHeader().setDefaultSectionSize(34)
        self.band_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.band_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table_layout.addWidget(self.band_table)
        table_layout.addStretch(1)
        self.window_label = bind_ui_id(QLabel(), "detail.window_info")
        self.window_label.setWordWrap(True)
        self.window_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        chart_layout.addWidget(self.window_label)
        self.spectrum = pg.PlotWidget(enableMenu=False)
        self.spectrum.setBackground("#1e1e1e")
        self.spectrum.showGrid(x=False, y=True, alpha=0.25)
        for axis in ("bottom", "left"):
            self.spectrum.getAxis(axis).enableAutoSIPrefix(False)
        self.spectrum.setMinimumHeight(120)
        for _, low, _ in BANDS:
            self.spectrum.addItem(pg.InfiniteLine(low, angle=90, pen=pg.mkPen("#4b5563")))
        self.spectrum_curve = self.spectrum.plot(pen=pg.mkPen("#60a5fa", width=2))
        chart_layout.addWidget(self.spectrum, 1)
        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        right_layout.addWidget(self.note_label)
        for column in (left, right):
            # Equal halves whatever each side would prefer to measure.
            column.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            columns.addWidget(column, 1)
        self.columns = (left, right)

        self.analyze_btn.clicked.connect(self.analyze_requested)
        self.cancel_btn.clicked.connect(self.cancel_requested)
        self.export_btn.clicked.connect(self.export_requested)
        self.map_combo.currentIndexChanged.connect(self._on_map_changed)
        self.scale_combo.currentIndexChanged.connect(self._redraw_overlay)
        self.low_spin.valueChanged.connect(self._on_limits_changed)
        self.high_spin.valueChanged.connect(self._on_limits_changed)
        self.opacity_slider.valueChanged.connect(
            lambda value: self.overlay.setOpacity(value / 100.0)
        )
        self.zoom.zoom_percent_selected.connect(self.canvas.set_zoom_percent)
        self.zoom.fit_requested.connect(self.canvas.fit_to_view)
        self.canvas.zoom_percent_changed.connect(self.zoom.sync_zoom_percent)
        self.canvas.plot_widget.scene().sigMouseMoved.connect(self._on_mouse_moved)

        self._load_limits()
        self.retranslate_ui()

    # -- values read by the window and by MCP ---------------------------------

    def stage(self) -> str:
        return str(self.stage_combo.currentData())

    def window_size(self) -> int:
        return int(self.window_combo.currentData())

    def map_name(self) -> str:
        return str(self.map_combo.currentData())

    def limits(self) -> tuple[float, float] | None:
        """Scale limits, or ``None`` for the relative scale of this image."""
        if self.scale_combo.currentData() != "fixed" or self.map_name() == "state":
            return None
        return self._limits[self.map_name()]

    def opacity(self) -> float:
        return self.opacity_slider.value() / 100.0

    def select(
        self, *, stage: str | None = None, window: int | None = None, map_name: str | None = None
    ) -> None:
        for combo, value in (
            (self.stage_combo, stage),
            (self.window_combo, window),
            (self.map_combo, map_name),
        ):
            if value is not None:
                index = combo.findData(value)
                if index >= 0:
                    combo.setCurrentIndex(index)

    # -- state ----------------------------------------------------------------

    def set_status(self, status: str, message: str = "") -> None:
        """``empty``, ``running``, ``ready``, ``stale``, ``error`` or ``cancelled``."""
        self._status, self._message = status, message
        running = status == "running"
        self.analyze_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        self.export_btn.setEnabled(self.analysis is not None and not running)
        texts = {
            "empty": tr_ui(_CTX, "detail.status.empty", "Load a RAW file and click Analyze."),
            "running": tr_ui(_CTX, "detail.status.running", "Analyzing detail…"),
            "ready": tr_ui(_CTX, "detail.status.ready", "Analysis complete."),
            "stale": tr_ui(
                _CTX,
                "detail.status.stale",
                "Outdated: a setting of this stage changed. Click Analyze again.",
            ),
            "error": tr_ui(_CTX, "detail.status.error", "Analysis failed."),
            "cancelled": tr_ui(_CTX, "detail.status.cancelled", "Analysis cancelled."),
        }
        self.state_label.setText(f"{texts[status]} {message}".strip())
        self.state_label.setStyleSheet(
            _WARNING_STYLE if status in ("stale", "error") else _NORMAL_STYLE
        )

    def status(self) -> str:
        return self._status

    def show_analysis(self, analysis: DetailAnalysis) -> None:
        previous = self.analysis
        self.analysis = analysis
        self._hover = None
        gray = np.ascontiguousarray(np.repeat(analysis.preview[..., None], 3, axis=2))
        same_view = previous is not None and previous.preview.shape == analysis.preview.shape
        self.canvas.set_image(gray, reset_zoom=not same_view)
        height, width = analysis.result.image_shape
        self.zoom.set_status_text(f"{width}×{height} px")
        self._redraw_overlay()
        self._fill_figures()
        self._show_window(None)
        self.set_status("ready")

    def clear(self) -> None:
        self.analysis = None
        self._hover = None
        self.canvas.clear_image()
        self.zoom.set_status_text("")
        self.zoom.retranslate_ui()
        self.overlay.clear()
        self.window_marker.setData([], [])
        self.spectrum_curve.setData([], [])
        self._fill_figures()
        self._redraw_overlay()
        self._show_window(None)
        self.set_status("empty")

    # -- drawing --------------------------------------------------------------

    def _load_limits(self) -> None:
        name = self.map_name()
        if name == "state":
            return
        low, high = self._limits[name]
        for spin, value in ((self.low_spin, low), (self.high_spin, high)):
            with QSignalBlocker(spin):
                spin.setValue(value)

    def _on_map_changed(self) -> None:
        self._load_limits()
        self._redraw_overlay()
        self._fill_figures()

    def _on_limits_changed(self) -> None:
        if self.map_name() != "state":
            self._limits[self.map_name()] = (self.low_spin.value(), self.high_spin.value())
            self._redraw_overlay()

    def _state_name(self, state: DetailState) -> str:
        return {
            DetailState.VALID: tr_ui(_CTX, "detail.validity.opt_valid", "Valid"),
            DetailState.LOW_CONFIDENCE: tr_ui(
                _CTX, "detail.validity.opt_low_confidence", "Low confidence"
            ),
            DetailState.INSUFFICIENT_STRUCTURE: tr_ui(
                _CTX, "detail.validity.opt_no_structure", "No structure"
            ),
            DetailState.BELOW_NOISE_FLOOR: tr_ui(
                _CTX, "detail.validity.opt_noise", "Below noise floor"
            ),
            DetailState.CLIPPED: tr_ui(_CTX, "detail.validity.opt_clipped", "Clipped"),
            DetailState.INVALID_DATA: tr_ui(_CTX, "detail.validity.opt_invalid", "Invalid data"),
        }[state]

    def _redraw_overlay(self) -> None:
        name = self.map_name()
        fixed = self.scale_combo.currentData() == "fixed"
        for spin in (self.low_spin, self.high_spin):
            spin.setEnabled(fixed and name != "state")
        self.scale_combo.setEnabled(name != "state")
        picture = None
        if self.analysis is not None:
            picture = render_map(self.analysis.result, name, limits=self.limits())
            self.overlay.setImage(picture.rgba, autoLevels=False, levels=(0, 255))
            x, y, width, height = overlay_rect(self.analysis.result)
            scale = self.analysis.preview_scale
            self.overlay.setRect(QRectF(x / scale, y / scale, width / scale, height / scale))
            self.overlay.setOpacity(self.opacity())
        for widget in (self.low_label, self.colorbar, self.high_label):
            widget.setVisible(name != "state")
        low = picture.low if picture is not None else None
        high = picture.high if picture is not None else None
        unit = MAP_UNITS[name]
        self.low_label.setText("—" if low is None else f"{low:.2f} {unit}")
        self.high_label.setText("—" if high is None else f"{high:.2f} {unit}")
        if name == "state":
            self.legend_label.setText(self._reliability_legend())
            return
        scale_text = (
            tr_ui(_CTX, "detail.legend.fixed", "Fixed scale, comparable between images.")
            if fixed
            else tr_ui(
                _CTX,
                "detail.legend.relative",
                "Relative contrast of this image: not comparable between images.",
            )
        )
        hatching = tr_ui(
            _CTX,
            "detail.legend.hatching",
            "Grey hatching: not evaluable. Dark hatching: low confidence.",
        )
        self.legend_label.setText(f"{scale_text} {hatching}")

    def _reliability_legend(self) -> str:
        """Color key with the share of windows of each state, and what the map means."""
        result = self.analysis.result if self.analysis else None

        def share(state: DetailState) -> str:
            if result is None:
                return ""
            percent = 100.0 * np.count_nonzero(result.state == state) / result.state.size
            # A few windows must not read as none, nor almost all of them as all.
            if 0 < percent < 1:
                return " &lt;1 %"
            if 99 < percent < 100:
                return " &gt;99 %"
            return f" {percent:.0f} %"

        keys = " &nbsp; ".join(
            f"<span style='color: rgb{color};'>■</span> {self._state_name(state)}{share(state)}"
            for state, color in STATE_COLORS.items()
        )
        lines = [
            keys,
            tr_ui(
                _CTX,
                "detail.legend.reliability",
                "Where the other maps can be trusted, not how much detail there is. "
                "Percentages are of analysis windows; the statistics use only the valid ones.",
            ),
        ]
        if result is not None and result.noise_energy is None:
            lines.append(
                tr_ui(
                    _CTX,
                    "detail.legend.no_noise",
                    "Noise floor unknown: noise cannot be told apart from detail here.",
                )
            )
        return "<br>".join(lines)

    def _fill_figures(self) -> None:
        summary = self.analysis.result.summary() if self.analysis else None

        def db(value: float | None) -> str:
            return "—" if value is None or value <= 0 else f"{10 * np.log10(value):.1f}"

        def spread(stats: dict[str, Any] | None) -> str:
            if stats is None:
                return "—"
            return f"{db(stats['p25'])} … {db(stats['p75'])}"

        fine = summary["fine_band_energy"] if summary else None
        hfer = summary["hfer_percent"]["median"] if summary else None
        coverage = "—"
        if summary:
            coverage = (
                f"{summary['valid_coverage_percent']:.0f} % "
                f"({summary['valid_windows']}/{summary['windows']})"
            )
        self.cards[0].set_metric(
            tr_ui(_CTX, "detail.card.fine", "Fine detail (median, dB)"),
            "—" if fine is None else f"{db(fine['median'])}  [{spread(fine)}]",
        )
        self.cards[1].set_metric(
            tr_ui(_CTX, "detail.card.hfer", "HFER (median)"),
            "—" if hfer is None else f"{hfer:.1f} %",
        )
        self.cards[2].set_metric(tr_ui(_CTX, "detail.card.coverage", "Valid windows"), coverage)
        noise = "—"
        if self.analysis:
            info = self.analysis.result.provenance.get("noise", {})
            noise = {
                "modelled": tr_ui(_CTX, "detail.noise.opt_modelled", "Modelled"),
                "approximate": tr_ui(_CTX, "detail.noise.opt_approximate", "Approximate"),
                "unknown": tr_ui(_CTX, "detail.noise.opt_unknown", "Unknown"),
            }[info.get("status", "unknown")]
            if info.get("source"):
                noise = f"{noise} ({info['source']})"
        self.cards[3].set_metric(
            tr_ui(_CTX, "detail.card.noise", "Noise floor"),
            noise,
            color="#fbbf24"
            if self.analysis and self.analysis.result.noise_energy is None
            else "#f3f4f6",
        )

        names = {
            "very_fine": tr_ui(_CTX, "detail.band.opt_very_fine", "Very fine"),
            "fine": tr_ui(_CTX, "detail.band.opt_fine", "Fine"),
            "medium": tr_ui(_CTX, "detail.band.opt_medium", "Medium"),
            "coarse": tr_ui(_CTX, "detail.band.opt_coarse", "Coarse"),
        }
        for row, (band, low, high) in enumerate(BANDS):
            stats = summary["bands"][band] if summary else None
            values = (
                names[band],
                f"{low:g}–{high:g}",
                f"{1 / high:.0f}–{1 / low:.0f}",
                db(stats["median"]) if stats else "—",
                spread(stats),
            )
            for column, value in enumerate(values):
                self.band_table.setItem(row, column, QTableWidgetItem(value))
        self.band_table.setFixedHeight(
            self.band_table.horizontalHeader().sizeHint().height()
            + self.band_table.verticalHeader().length()
            + 2 * self.band_table.frameWidth()
        )

    def _on_mouse_moved(self, position: Any) -> None:
        if self.analysis is None:
            return
        view = self.canvas.plot_widget.getViewBox().mapSceneToView(position)
        scale = self.analysis.preview_scale
        cell = self.analysis.result.window_at(view.x() * scale, view.y() * scale)
        if cell is not None and cell != self._hover:
            self._show_window(cell)

    def _show_window(self, cell: tuple[int, int] | None) -> None:
        self._hover = cell
        if self.analysis is None or cell is None:
            self.window_marker.setData([], [])
            self.spectrum_curve.setData([], [])
            self.window_label.setText(
                tr_ui(_CTX, "detail.window.empty", "Point at the map to inspect one window.")
            )
            return
        result = self.analysis.result
        info = result.window_info(*cell)
        scale = self.analysis.preview_scale
        x0, y0 = info["x"] / scale, info["y"] / scale
        side = info["size"] / scale
        self.window_marker.setData(
            [x0, x0 + side, x0 + side, x0, x0], [y0, y0, y0 + side, y0 + side, y0]
        )

        def number(value: float | None, pattern: str) -> str:
            return "—" if value is None else pattern.format(value)

        energy = info["fine_band_energy"]
        self.window_label.setText(
            tr_ui(
                _CTX,
                "detail.window.info",
                "Window x={x} y={y} ({size} px): {state}\n"
                "Fine detail {fine} dB · HFER {hfer} % · centroid {centroid} cyc/px",
            ).format(
                x=info["x"],
                y=info["y"],
                size=info["size"],
                state=self._state_name(DetailState[info["state"]]),
                fine=number(None if not energy else 10 * np.log10(energy), "{:.1f}"),
                hfer=number(info["hfer_percent"], "{:.1f}"),
                centroid=number(info["spectral_centroid_cyc_per_px"], "{:.3f}"),
            )
        )
        power = result.radial[cell].astype(np.float64)
        keep = np.isfinite(power) & (power > 0)
        self.spectrum_curve.setData(result.radial_frequency[keep], 10 * np.log10(power[keep]))

    # -- translation ----------------------------------------------------------

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.stage_lbl.setText(tr_ui(_CTX, "detail.stage_label", "Stage"))
        self.stage_combo.setItemText(
            0, tr_ui(_CTX, "detail.stage.opt_capture", "Capture (demosaic only)")
        )
        self.stage_combo.setItemText(
            1, tr_ui(_CTX, "detail.stage.opt_developed", "Developed (current settings)")
        )
        self.stage_combo.setToolTip(
            tr_ui(
                _CTX,
                "detail.stage_combo.tooltip",
                "Capture: camera green without denoising, optics or profile. Developed: linear "
                "luminance after every current setting. Their values are not comparable.",
            )
        )
        self.window_lbl.setText(tr_ui(_CTX, "detail.window_label", "Window"))
        self.analyze_btn.setText(tr_ui(_CTX, "detail.analyze_btn", "Analyze"))
        self.cancel_btn.setText(tr_ui(_CTX, "detail.cancel_btn", "Cancel"))
        self.export_btn.setText(tr_ui(_CTX, "detail.export_btn", "Export…"))
        self.map_lbl.setText(tr_ui(_CTX, "detail.map_label", "Map"))
        labels = {
            "fine_band_energy": tr_ui(
                _CTX, "detail.map.opt_fine_detail", "Fine detail (very fine + fine)"
            ),
            "very_fine": tr_ui(_CTX, "detail.map.opt_very_fine", "Very fine band (2–4 px)"),
            "fine": tr_ui(_CTX, "detail.map.opt_fine", "Fine band (4–8 px)"),
            "medium": tr_ui(_CTX, "detail.map.opt_medium", "Medium band (8–16 px)"),
            "coarse": tr_ui(_CTX, "detail.map.opt_coarse", "Coarse band (16–64 px)"),
            "hfer": tr_ui(_CTX, "detail.map.opt_hfer", "High-frequency energy ratio (HFER)"),
            "centroid": tr_ui(_CTX, "detail.map.opt_centroid", "Spectral centroid"),
            "state": tr_ui(_CTX, "detail.map.opt_state", "Measurement reliability"),
        }
        for index in range(self.map_combo.count()):
            self.map_combo.setItemText(index, labels[self.map_combo.itemData(index)])
        self.scale_combo.setItemText(0, tr_ui(_CTX, "detail.scale.opt_auto", "Automatic scale"))
        self.scale_combo.setItemText(1, tr_ui(_CTX, "detail.scale.opt_fixed", "Fixed scale"))
        self.opacity_lbl.setText(tr_ui(_CTX, "detail.opacity_label", "Overlay"))
        self.figure_tabs.setTabText(0, tr_ui(_CTX, "detail.figures.tab_chart", "Frequency chart"))
        self.figure_tabs.setTabText(1, tr_ui(_CTX, "detail.figures.tab_table", "Statistics table"))
        self.band_table.setHorizontalHeaderLabels(
            [
                tr_ui(_CTX, "detail.table.col_band", "Band"),
                tr_ui(_CTX, "detail.table.col_frequency", "cyc/px"),
                tr_ui(_CTX, "detail.table.col_period", "Period px"),
                tr_ui(_CTX, "detail.table.col_median", "Median dB"),
                tr_ui(_CTX, "detail.table.col_range", "P25 … P75"),
            ]
        )
        self.spectrum.setLabel(
            "bottom", tr_ui(_CTX, "detail.spectrum.axis_x", "Radial frequency (cyc/px)")
        )
        self.spectrum.setLabel("left", tr_ui(_CTX, "detail.spectrum.axis_y", "Power (dB)"))
        self.note_label.setText(
            tr_ui(
                _CTX,
                "detail.note",
                "Detail energy depends on scene texture, noise and demosaicing. A low value does "
                "not prove defocus, and no map says that any area is in focus.",
            )
        )
        self._redraw_overlay()
        self._fill_figures()
        self._show_window(self._hover)
        self.set_status(self._status, self._message)
