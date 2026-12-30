"""Top-of-preview PyQtGraph RGB/Luminance histogram with channel selector and patch-selection view."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg  # type: ignore[import-untyped]
from numpy.typing import NDArray
from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.color import apply_working_trc, xyz_d50_to_working_rgb
from scientific_raw.gui.widgets.deferred_menu_view_box import DeferredMenuViewBox
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "HistogramWidget"

_HIST_BINS = 256
_SCALE_OPTIONS: tuple[tuple[str, str], ...] = (
    ("sRGB", "srgb"),
    ("AdobeRGB", "adobe_rgb"),
    ("ProphotoRGB", "prophoto"),
    ("Gamma 2.2", "gamma_2_2"),
    ("Linear", "linear"),
)
_CHANNEL_COLORS: dict[str, tuple[tuple[int, int, int, int], tuple[int, int, int, int]]] = {
    "r": ((239, 68, 68, 220), (239, 68, 68, 70)),
    "g": ((34, 197, 94, 220), (34, 197, 94, 70)),
    "b": ((59, 130, 246, 220), (59, 130, 246, 70)),
    "luminance": ((229, 231, 235, 230), (229, 231, 235, 85)),
}

_SCOPE_BUTTON_STYLE = (
    "QPushButton {"
    " background-color: #323236;"
    " color: #ebebeb;"
    " border: 1px solid #4a4a50;"
    " border-radius: 3px;"
    " padding: 2px 8px;"
    " font-size: 11px;"
    "}"
    "QPushButton:hover {"
    " background-color: #3c3c42;"
    " border-color: #606068;"
    "}"
    "QPushButton:disabled {"
    " color: #6b7280;"
    " background-color: #27272a;"
    " border: 1px solid #35353a;"
    "}"
    "QPushButton:checked {"
    " background-color: #1d4ed8;"
    " color: #ffffff;"
    " font-weight: 600;"
    " border: 1px solid #60a5fa;"
    "}"
)


class HistogramWidget(QWidget):
    """Smooth 256-bin histogram (0-255) with Luminance/RGB/R/G/B selector and patch view."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._last_rgb: NDArray[np.float32] | None = None
        self._last_xyz_d50: NDArray[np.float32] | None = None
        self._below_zero_fraction = 0.0
        self._above_one_fraction = 0.0
        self._patch_samples: NDArray[np.float32] | None = None
        self._patch_means: list[tuple[str, NDArray[np.float64]]] = []
        self._patch_lines: list[pg.InfiniteLine] = []
        self._hfp_histogram: dict | None = None
        self._previous_scale: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        header.setSpacing(6)

        self.channel_combo = bind_ui_id(QComboBox(), "histogram.channel_combo")
        self.channel_combo.addItem("", "luminance")
        self.channel_combo.addItem("RGB", "rgb")
        self.channel_combo.addItem("R", "r")
        self.channel_combo.addItem("G", "g")
        self.channel_combo.addItem("B", "b")
        self.channel_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.channel_combo.currentIndexChanged.connect(self._replot)
        header.addWidget(self.channel_combo)

        self.scope_button = bind_ui_id(QPushButton(), "histogram.scope_button")
        self.scope_button.setCheckable(True)
        self.scope_button.setEnabled(False)
        self.scope_button.setStyleSheet(_SCOPE_BUTTON_STYLE)
        self.scope_button.toggled.connect(self._on_scope_toggled)
        header.addWidget(self.scope_button)

        self.hfp_button = bind_ui_id(QPushButton("HFP"), "histogram.hfp_button")
        self.hfp_button.setCheckable(True)
        self.hfp_button.setEnabled(False)
        self.hfp_button.setStyleSheet(_SCOPE_BUTTON_STYLE)
        self.hfp_button.toggled.connect(self._on_hfp_toggled)
        header.addWidget(self.hfp_button)

        header.addStretch(1)

        self.range_label = bind_ui_id(QLabel("<0: 0.00%  |  >1: 0.00%"), "histogram.range_label")
        self.range_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        header.addWidget(self.range_label)

        self.scale_combo = bind_ui_id(QComboBox(), "histogram.scale_combo")
        for label, key in _SCALE_OPTIONS:
            self.scale_combo.addItem(label, key)
        self.scale_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.scale_combo.currentIndexChanged.connect(self._replot)
        header.addWidget(self.scale_combo)
        layout.addLayout(header)
        self._has_patch_data = False

        self.plot = pg.PlotWidget(viewBox=DeferredMenuViewBox())
        self.plot.setFixedHeight(120)
        self.plot.setBackground("#1e1e1e")
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.hideButtons()
        self.plot.showGrid(x=True, y=False, alpha=0.2)
        self.plot.getPlotItem().hideAxis("left")
        bottom_axis = self.plot.getPlotItem().getAxis("bottom")
        bottom_axis.setTicks([[(0, "0"), (64, "64"), (128, "128"), (192, "192"), (255, "255")]])
        self.plot.setXRange(0.0, 255.0, padding=0.01)
        self.plot.setYRange(0.0, 1.05, padding=0.0)

        empty = np.zeros(0, dtype=np.float64)
        self._curves: dict[str, pg.PlotCurveItem] = {}
        for key in ("r", "g", "b", "luminance"):
            pen_rgba, brush_rgba = _CHANNEL_COLORS[key]
            curve = pg.PlotCurveItem(
                x=empty,
                y=empty,
                pen=pg.mkPen(pen_rgba, width=1.4),
                fillLevel=0.0,
                brush=pg.mkBrush(*brush_rgba),
                antialias=True,
            )
            self._curves[key] = curve
            self.plot.addItem(curve)

        layout.addWidget(self.plot)
        self.retranslate_ui()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        with QSignalBlocker(self.channel_combo):
            self.channel_combo.setItemText(
                0, tr_ui(_CTX, "histogram.channel_combo.opt_luminance", "Luminance")
            )
        self.scope_button.setText(
            tr_ui(_CTX, "histogram.scope_selection", "Selection")
            if self.scope_button.isChecked()
            else tr_ui(_CTX, "histogram.scope_full_image", "Full image")
        )
        self.scope_button.setToolTip(
            tr_ui(
                _CTX,
                "histogram.scope_button.tooltip_toggle",
                "Toggle between full-image histogram and measured patches",
            )
            if self._has_patch_data
            else tr_ui(
                _CTX,
                "histogram.scope_button.tooltip_need_cfa",
                "Run CFA measurement first",
            )
        )
        self.hfp_button.setToolTip(
            tr_ui(
                _CTX,
                "histogram.hfp_button.tooltip",
                "Histogram of the HFP view in its export color space",
            )
        )
        self.range_label.setToolTip(
            tr_ui(
                _CTX,
                "histogram.range_label.tooltip",
                "Percentage of out-of-range samples (<0: out-of-gamut / negative; >1: highlight clipping)",
            )
        )
        self.scale_combo.setToolTip(
            tr_ui(
                _CTX,
                "histogram.scale_combo.tooltip",
                "Histogram color space / tone curve (Linear or output gamma/TRC corrected)",
            )
        )
        with QSignalBlocker(self.scale_combo):
            idx_lin = self.scale_combo.findData("linear")
            if idx_lin >= 0:
                self.scale_combo.setItemText(
                    idx_lin, tr_ui(_CTX, "histogram.scale_combo.opt_linear", "Linear")
                )

    def _on_scope_toggled(self, checked: bool) -> None:
        if self.hfp_button.isChecked():
            self.hfp_button.setChecked(False)
            self.scope_button.blockSignals(True)
            self.scope_button.setChecked(False)
            self.scope_button.blockSignals(False)
            checked = False
        elif (
            checked
            and not self._patch_means
            and (self._patch_samples is None or not self._patch_samples.size)
        ):
            self.scope_button.blockSignals(True)
            self.scope_button.setChecked(False)
            self.scope_button.blockSignals(False)
            checked = False
        self.scope_button.setText(
            tr_ui(_CTX, "histogram.scope_selection", "Selection")
            if checked
            else tr_ui(_CTX, "histogram.scope_full_image", "Full image")
        )
        self._replot()

    def set_hfp_histogram(self, histogram: dict | None, *, select: bool = False) -> None:
        self._hfp_histogram = histogram
        if histogram is None:
            self.hfp_button.setChecked(False)
        self.hfp_button.setEnabled(histogram is not None)
        self.scope_button.setEnabled(
            histogram is not None
            or bool(self._patch_means)
            or (self._patch_samples is not None and self._patch_samples.size > 0)
        )
        if select and histogram is not None:
            if self.hfp_button.isChecked():
                self._on_hfp_toggled(True)
            else:
                self.hfp_button.setChecked(True)
        else:
            self._replot()

    def _on_hfp_toggled(self, checked: bool) -> None:
        if checked and self._hfp_histogram is not None:
            if self._previous_scale is None:
                self._previous_scale = str(self.scale_combo.currentData())
            self.scope_button.blockSignals(True)
            self.scope_button.setChecked(False)
            self.scope_button.setText(tr_ui(_CTX, "histogram.scope_full_image", "Full image"))
            self.scope_button.blockSignals(False)
            self.scale_combo.setCurrentIndex(
                self.scale_combo.findData(self._hfp_histogram["space"])
            )
            self.scale_combo.setEnabled(False)
        else:
            self.scale_combo.setEnabled(True)
            if self._previous_scale is not None:
                self.scale_combo.setCurrentIndex(self.scale_combo.findData(self._previous_scale))
                self._previous_scale = None
        self._replot()

    def update_from_rgb(
        self,
        linear_rgb: NDArray[np.float32] | None,
        *,
        below_zero_fraction: float = 0.0,
        above_one_fraction: float = 0.0,
        xyz_d50: NDArray[np.float32] | None = None,
    ) -> None:
        """Update histogram curves from linear RGB (and optional XYZ_D50 for exact output spaces)."""
        self._last_rgb = linear_rgb
        self._last_xyz_d50 = xyz_d50
        self._below_zero_fraction = below_zero_fraction
        self._above_one_fraction = above_one_fraction
        self._replot()

    def set_measured_patches(
        self,
        patch_samples: NDArray[np.float32] | None,
        patch_means: list[tuple[str, NDArray[np.float64]]],
    ) -> None:
        """Store measured patch pixels and mean RGB values for selection view."""
        self._patch_samples = patch_samples
        self._patch_means = patch_means
        has_data = bool(patch_means) or (patch_samples is not None and patch_samples.size > 0)
        self._has_patch_data = has_data
        self.scope_button.setEnabled(has_data or self._hfp_histogram is not None)
        if has_data:
            self.scope_button.setToolTip(
                tr_ui(
                    _CTX,
                    "histogram.scope_button.tooltip_toggle",
                    "Toggle between full-image histogram and measured patches",
                )
            )
        else:
            self.scope_button.setToolTip(
                tr_ui(_CTX, "histogram.scope_button.tooltip_need_cfa", "Run CFA measurement first")
            )
            self.scope_button.setChecked(False)
        self._replot()

    def clear_measured_patches(self) -> None:
        """Clear measured patch data and return to full-image view."""
        self._patch_samples = None
        self._patch_means = []
        self._has_patch_data = False
        self.scope_button.blockSignals(True)
        self.scope_button.setChecked(False)
        self.scope_button.setText(tr_ui(_CTX, "histogram.scope_full_image", "Full image"))
        self.scope_button.setEnabled(self._hfp_histogram is not None)
        self.scope_button.setToolTip(
            tr_ui(_CTX, "histogram.scope_button.tooltip_need_cfa", "Run CFA measurement first")
        )
        self.scope_button.blockSignals(False)
        self._replot()

    def _clear_patch_lines(self) -> None:
        for line in self._patch_lines:
            self.plot.removeItem(line)
        self._patch_lines.clear()

    def _prepare_pixels(
        self,
        source: NDArray[np.float32],
        scale_mode: str,
        *,
        use_selection: bool,
    ) -> tuple[NDArray[np.float32], float, float]:
        if (
            not use_selection
            and scale_mode in ("srgb", "adobe_rgb", "prophoto")
            and self._last_xyz_d50 is not None
        ):
            xyz = self._last_xyz_d50
            step_y = max(1, xyz.shape[0] // 512)
            step_x = max(1, xyz.shape[1] // 512)
            sub_xyz = xyz[::step_y, ::step_x]
            lin_space = xyz_d50_to_working_rgb(
                sub_xyz,
                color_space=scale_mode,
                apply_trc=False,
                dtype="float32",
            )
            total = int(lin_space.size) if lin_space.size else 1
            below_zero = float(np.count_nonzero(lin_space < 0.0) / total)
            above_one = float(np.count_nonzero(lin_space > 1.0) / total)
            encoded = apply_working_trc(lin_space, scale_mode).astype(np.float32, copy=False)
            return encoded.reshape(-1, 3), below_zero, above_one

        if source.ndim == 3:
            step_y = max(1, source.shape[0] // 512)
            step_x = max(1, source.shape[1] // 512)
            pixels = source[::step_y, ::step_x].reshape(-1, 3)
        else:
            pixels = source.reshape(-1, 3)

        if scale_mode != "linear":
            pixels = apply_working_trc(pixels, scale_mode).astype(np.float32, copy=False)
        return pixels, self._below_zero_fraction, self._above_one_fraction

    def _replot(self) -> None:
        self._clear_patch_lines()
        if self.hfp_button.isChecked() and self._hfp_histogram is not None:
            hist = self._hfp_histogram
            self.range_label.setText(
                f"<0: {hist['below_zero_fraction'] * 100:.2f}%  |  >1: {hist['above_one_fraction'] * 100:.2f}%"
            )
            mode = self.channel_combo.currentData() or "luminance"
            visible = {"r", "g", "b"} if mode == "rgb" else {mode}
            centers = (np.arange(256) + 0.5) * (255.0 / 256)
            for key, curve in self._curves.items():
                counts = np.asarray(hist["counts"][key], dtype=np.float64)
                peak = float(counts.max())
                curve.setData(
                    centers if key in visible else [],
                    counts / peak if key in visible and peak else [],
                )
                curve.setVisible(key in visible)
            return
        scale_mode = str(self.scale_combo.currentData() or "srgb")

        use_selection = self.scope_button.isChecked() and self.scope_button.isEnabled()
        source = self._patch_samples if use_selection else self._last_rgb
        if use_selection and (source is None or source.size == 0) and self._patch_means:
            source = np.asarray([rgb for _, rgb in self._patch_means], dtype=np.float32)

        if source is None or source.size == 0:
            self.range_label.setText("<0: 0.00%  |  >1: 0.00%")
            empty = np.zeros(0, dtype=np.float64)
            for curve in self._curves.values():
                curve.setData(empty, empty)
            return

        pixels, below_zero, above_one = self._prepare_pixels(
            source, scale_mode, use_selection=use_selection
        )
        self.range_label.setText(f"<0: {below_zero * 100:.2f}%  |  >1: {above_one * 100:.2f}%")

        edges = np.linspace(0.0, 255.0, _HIST_BINS + 1)
        centers = 0.5 * (edges[:-1] + edges[1:])

        def _compute_heights(channel_data: NDArray[np.float32]) -> NDArray[np.float64]:
            scaled = np.clip(channel_data, 0.0, 1.0) * 255.0
            hist, _ = np.histogram(scaled, bins=edges)
            vals = hist.astype(np.float64)
            peak = float(np.max(vals))
            return vals / peak if peak > 0.0 else vals

        mode = self.channel_combo.currentData() or "luminance"
        visible = {"r", "g", "b"} if mode == "rgb" else {mode}
        lum = (0.2126 * pixels[:, 0] + 0.7152 * pixels[:, 1] + 0.0722 * pixels[:, 2]).astype(
            np.float32
        )
        channel_arrays = {
            "r": pixels[:, 0],
            "g": pixels[:, 1],
            "b": pixels[:, 2],
            "luminance": lum,
        }

        empty = np.zeros(0, dtype=np.float64)
        for key, curve in self._curves.items():
            if key in visible:
                curve.setData(centers, _compute_heights(channel_arrays[key]))
                curve.setVisible(True)
            else:
                curve.setData(empty, empty)
                curve.setVisible(False)

        if use_selection and self._patch_means:
            for _patch_id, rgb in self._patch_means:
                rgb_plot = (
                    apply_working_trc(np.asarray(rgb, dtype=np.float64), scale_mode)
                    if scale_mode != "linear"
                    else rgb
                )
                if mode == "r":
                    val = float(rgb_plot[0])
                elif mode == "g":
                    val = float(rgb_plot[1])
                elif mode == "b":
                    val = float(rgb_plot[2])
                else:
                    val = float(0.2126 * rgb_plot[0] + 0.7152 * rgb_plot[1] + 0.0722 * rgb_plot[2])
                pos = float(np.clip(val, 0.0, 1.0) * 255.0)
                line = pg.InfiniteLine(
                    pos=pos,
                    angle=90,
                    pen=pg.mkPen((250, 204, 21, 175), width=1.1, style=Qt.PenStyle.DashLine),
                )
                self.plot.addItem(line)
                self._patch_lines.append(line)
