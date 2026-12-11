"""Accordion section: Optional CFA denoising."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState


class NoiseSection(QWidget):
    """Experimental CFA-NLM export controls and measured ROI diagnostics."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.denoise_check = QCheckBox("Autorizar reducción de ruido CFA-NLM")
        self.source = QComboBox()
        self.source.addItem("Automático (puede quedar en bypass)", "AUTO")
        self.source.addItem("Manifiesto compatible", "MANIFEST")
        self.source.addItem("Carta actual (diagnóstico)", "CHART")
        self.source.addItem("Estimación ciega (diagnóstico)", "BLIND")
        self.source.addItem("Manual: sigma por fase", "MANUAL")
        self.backend = QComboBox()
        self.backend.addItem("CPU float64 (referencia)", "cpu")
        self.backend.addItem("GPU float32 (experimental)", "gpu")
        self.denoise_radius = QSpinBox()
        self.denoise_radius.setRange(0, 18)
        self.denoise_radius.setSingleStep(2)
        self.denoise_radius.setValue(10)
        self.denoise_strength = QDoubleSpinBox()
        self.denoise_strength.setRange(0.0, 1.0)
        self.denoise_strength.setSingleStep(0.1)
        self.denoise_strength.setValue(0.3)
        self.selectivity = QDoubleSpinBox()
        self.selectivity.setRange(0.1, 4.0)
        self.selectivity.setSingleStep(0.1)
        self.selectivity.setValue(0.8)
        self.patch_size = QSpinBox()
        self.patch_size.setRange(1, 31)
        self.patch_size.setSingleStep(2)
        self.patch_size.setValue(5)
        layout.addRow(self.denoise_check)
        layout.addRow("Origen:", self.source)
        layout.addRow("Ejecución:", self.backend)
        layout.addRow("Radio RAW (par):", self.denoise_radius)
        layout.addRow("Fuerza:", self.denoise_strength)
        layout.addRow("Selectividad h:", self.selectivity)
        layout.addRow("Bloque RAW (impar):", self.patch_size)
        self.sigmas: dict[str, QDoubleSpinBox] = {}
        for phase in ("R", "G1", "G2", "B"):
            spin = QDoubleSpinBox()
            spin.setDecimals(6)
            spin.setRange(0.0, 1.0)
            spin.setSingleStep(0.001)
            self.sigmas[phase] = spin
            layout.addRow(f"Sigma manual {phase}:", spin)
        self.signal_min = QDoubleSpinBox()
        self.signal_max = QDoubleSpinBox()
        for spin in (self.signal_min, self.signal_max):
            spin.setDecimals(4)
            spin.setRange(0.0, 16.0)
        self.signal_max.setValue(1.0)
        layout.addRow("Señal mínima:", self.signal_min)
        layout.addRow("Señal máxima:", self.signal_max)
        self.diagnostics_button = QPushButton("Ver diagnóstico antes/después")
        self.diagnostics_button.setEnabled(False)
        layout.addRow(self.diagnostics_button)
        self._last_diagnostics: dict | None = None
        self._dialog: QDialog | None = None
        self.diagnostics_button.clicked.connect(self._show_diagnostics)
        state.noise_diagnostics_ready.connect(self._set_diagnostics)
        note = QLabel("La vista previa no incluye denoise. El informe de exportación indica aplicación o bypass. "
                      "El modo automático puede quedar en bypass; los valores manuales no están validados.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(note)

        self.denoise_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.source.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.backend.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_radius.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_strength.valueChanged.connect(
            lambda: self._sync_to_state(refresh_preview=False)
        )
        self.selectivity.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.patch_size.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        for spin in (*self.sigmas.values(), self.signal_min, self.signal_max):
            spin.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self._sync_to_state(refresh_preview=False)

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.denoise_enabled = self.denoise_check.isChecked()
        p.denoise_radius = self.denoise_radius.value()
        p.denoise_strength = float(self.denoise_strength.value())
        p.denoise_h = float(self.selectivity.value())
        p.denoise_patch_size = self.patch_size.value()
        p.denoise_source = self.source.currentData()
        p.denoise_backend = self.backend.currentData()
        for phase, spin in self.sigmas.items():
            setattr(p, f"denoise_sigma_{phase.lower()}", float(spin.value()))
            spin.setEnabled(p.denoise_source == "MANUAL")
        p.denoise_signal_min = float(self.signal_min.value())
        p.denoise_signal_max = float(self.signal_max.value())
        self.signal_min.setEnabled(p.denoise_source == "MANUAL")
        self.signal_max.setEnabled(p.denoise_source == "MANUAL")
        self._state.notify_params_changed(refresh_preview=refresh_preview)

    def _set_diagnostics(self, diagnostics: object) -> None:
        self._last_diagnostics = diagnostics if isinstance(diagnostics, dict) else None
        self.diagnostics_button.setEnabled(self._last_diagnostics is not None)
        if self._last_diagnostics is None and self._dialog is not None:
            self._dialog.close()
            self._dialog = None

    def _show_diagnostics(self) -> None:
        info = self._last_diagnostics or {}
        dialog = QDialog(self)
        dialog.setWindowTitle("Ruido CFA: diagnóstico espacial")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"Estado: {info.get('status', 'sin datos')} · origen: {info.get('source') or 'no disponible'}"))
        attempts = info.get("source_attempts", [])
        if attempts:
            details = QLabel("\n".join(f"{a.get('source')}: {a.get('status')} — {', '.join(a.get('reasons', [])) or 'sin rechazo'}"
                                       for a in attempts))
            details.setWordWrap(True)
            layout.addWidget(details)
        plot = pg.PlotWidget()
        plot.setLabel("bottom", "Señal CFA normalizada")
        plot.setLabel("left", "Varianza espacial")
        plot.addLegend()
        colors = {"R": "r", "G1": "g", "G2": "c", "B": "b"}
        for attempt in attempts:
            for phase, channel in attempt.get("diagnostic", {}).get("channels", {}).items():
                color = colors.get(phase, "w")
                points = channel.get("points", [])
                if points:
                    plot.plot([p["mean"] for p in points], [p["variance"] for p in points],
                              pen=None, symbol="o", symbolSize=5, symbolBrush=color,
                              name=f"{attempt['source']} {phase}")
                if "a" in channel and "b" in channel and channel.get("observed_range"):
                    x = np.asarray(channel["observed_range"], dtype=np.float64)
                    plot.plot(x, channel["a"]*x+channel["b"], pen=pg.mkPen(color, width=2))
        model = info.get("resolved_model") or {}
        for phase, channel in model.get("channels", {}).items():
            if not channel.get("usable_range"):
                continue
            x = np.asarray(channel["usable_range"], dtype=np.float64)
            variance = (channel["a"]*x+channel["b"] if model.get("model_type") == "poisson_gaussian"
                        else np.full_like(x, channel.get("variance", 0.0)))
            plot.plot(x, variance, pen=pg.mkPen(colors.get(phase, "w"), width=2), name=f"Modelo {phase}")
        layout.addWidget(plot)
        comparison = info.get("chart_comparison") or {}
        rows = [(p["patch_id"], phase, data) for p in comparison.get("patches", [])
                for phase, data in p["channels"].items()]
        table = QTableWidget(len(rows), 7)
        table.setHorizontalHeaderLabels(["Parche", "Fase", "N", "Media antes", "Media después", "Reducción var.", "Δ SNR dB"])
        for row, (patch, phase, data) in enumerate(rows):
            values = [patch, phase, data.get("count"), data.get("mean_before"), data.get("mean_after"),
                      data.get("variance_reduction"), data.get("delta_snr_db")]
            for col, value in enumerate(values):
                text = "—" if value is None else (f"{value:.6g}" if isinstance(value, float) else str(value))
                table.setItem(row, col, QTableWidgetItem(text))
        layout.addWidget(table)
        if not rows:
            layout.addWidget(QLabel("Sin ROI de carta vinculada o comparación disponible."))
        layout.addWidget(QLabel("Dispersión espacial; no mide ruido temporal aislado ni preservación de textura."))
        dialog.resize(780, 400)
        self._dialog = dialog
        dialog.show()
