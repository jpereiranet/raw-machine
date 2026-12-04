"""Top-of-preview PyQtGraph binned RGB/Luminance histogram with out-of-range indicators."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg  # type: ignore[import-untyped]
from numpy.typing import NDArray
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

_HIST_BINS = 96


class HistogramWidget(QWidget):
    """Classic photography binned bar histogram (R/G/B/Luminance) with Lin/Log toggle."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._last_rgb: NDArray[np.float32] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        self.title_label = QLabel("Histograma (Lineal)")
        self.title_label.setStyleSheet("font-weight: 600; color: #dcdce0;")
        header.addWidget(self.title_label)
        header.addStretch(1)

        self.range_label = QLabel("<0: 0.00%  |  >1: 0.00%")
        self.range_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        header.addWidget(self.range_label)

        self.log_check = QCheckBox("Log")
        self.log_check.toggled.connect(self._replot)
        header.addWidget(self.log_check)
        layout.addLayout(header)

        self.plot = pg.PlotWidget()
        self.plot.setFixedHeight(120)
        self.plot.setBackground("#1e1e1e")
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.hideButtons()
        self.plot.showGrid(x=True, y=False, alpha=0.2)
        self.plot.getPlotItem().hideAxis("left")
        self.plot.setXRange(0.0, 1.0, padding=0.01)
        self.plot.setYRange(0.0, 1.05, padding=0.0)

        bin_width = 1.0 / _HIST_BINS
        empty = np.zeros(0, dtype=np.float64)
        self._bars_y = pg.BarGraphItem(
            x=empty,
            height=empty,
            width=bin_width,
            brush=pg.mkBrush(229, 231, 235, 55),
            pen=pg.mkPen(None),
        )
        self._bars_r = pg.BarGraphItem(
            x=empty,
            height=empty,
            width=bin_width,
            brush=pg.mkBrush(239, 68, 68, 105),
            pen=pg.mkPen(None),
        )
        self._bars_g = pg.BarGraphItem(
            x=empty,
            height=empty,
            width=bin_width,
            brush=pg.mkBrush(34, 197, 94, 105),
            pen=pg.mkPen(None),
        )
        self._bars_b = pg.BarGraphItem(
            x=empty,
            height=empty,
            width=bin_width,
            brush=pg.mkBrush(59, 130, 246, 105),
            pen=pg.mkPen(None),
        )
        for item in (self._bars_y, self._bars_r, self._bars_g, self._bars_b):
            self.plot.addItem(item)

        layout.addWidget(self.plot)

    def update_from_rgb(
        self,
        linear_rgb: NDArray[np.float32] | None,
        *,
        below_zero_fraction: float = 0.0,
        above_one_fraction: float = 0.0,
    ) -> None:
        """Update histogram bars from a linear RGB image."""
        self._last_rgb = linear_rgb
        self.range_label.setText(
            f"<0: {below_zero_fraction * 100:.2f}%  |  >1: {above_one_fraction * 100:.2f}%"
        )
        self._replot()

    def _replot(self) -> None:
        if self._last_rgb is None or self._last_rgb.size == 0:
            empty = np.zeros(0, dtype=np.float64)
            for bar in (self._bars_y, self._bars_r, self._bars_g, self._bars_b):
                bar.setOpts(x=empty, height=empty)
            return

        arr = self._last_rgb
        step_y = max(1, arr.shape[0] // 512)
        step_x = max(1, arr.shape[1] // 512)
        sub = arr[::step_y, ::step_x]

        edges = np.linspace(0.0, 1.0, _HIST_BINS + 1)
        centers = 0.5 * (edges[:-1] + edges[1:])
        bin_width = 1.0 / _HIST_BINS
        use_log = self.log_check.isChecked()
        self.title_label.setText("Histograma (Log)" if use_log else "Histograma (Lineal)")

        def _compute_heights(channel_data: NDArray[np.float32]) -> NDArray[np.float64]:
            hist, _ = np.histogram(np.clip(channel_data, 0.0, 1.0), bins=edges)
            vals = np.log1p(hist.astype(np.float64)) if use_log else hist.astype(np.float64)
            peak = float(np.max(vals))
            return vals / peak if peak > 0.0 else vals

        self._bars_r.setOpts(x=centers, height=_compute_heights(sub[:, :, 0]), width=bin_width)
        self._bars_g.setOpts(x=centers, height=_compute_heights(sub[:, :, 1]), width=bin_width)
        self._bars_b.setOpts(x=centers, height=_compute_heights(sub[:, :, 2]), width=bin_width)

        lum = (0.2126 * sub[:, :, 0] + 0.7152 * sub[:, :, 1] + 0.0722 * sub[:, :, 2]).astype(
            np.float32
        )
        self._bars_y.setOpts(x=centers, height=_compute_heights(lum), width=bin_width)
