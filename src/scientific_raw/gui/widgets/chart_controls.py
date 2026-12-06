"""Chart and reference selection for the measurement workflow."""
from __future__ import annotations

import json
from pathlib import Path
from importlib.resources import files

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState
from scientific_raw.measurement.catalog import load_catalog
from scientific_raw.measurement.cgats import read_cgats


class ChartControls(QWidget):
    """Select an external chart catalogue and a reference; analysis remains pending."""

    place_requested = Signal()
    measure_requested = Signal()
    reference_changed = Signal()
    tonal_requested = Signal()
    wb_requested = Signal()
    compare_requested = Signal()
    tone_model_changed = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.catalog = None
        self.cgats_path: Path | None = None
        self.cgats_table = None
        form = QFormLayout(self)
        self.chart_combo = QComboBox()
        self.place_button = QPushButton("Situar carta")
        self.measure_button = QPushButton("Medir CFA")
        self.wb_button = QPushButton("Estimar WB")
        self.apply_wb = QPushButton("Aplicar WB")
        self.apply_wb.setCheckable(True)
        self.apply_wb.setEnabled(False)
        self.apply_wb.setToolTip(
            "Requiere estimar un candidato y seleccionar Modo «experimental» en 1. Entrada y Calibración."
        )
        self.tonal_button = QPushButton("Estimar Tonal")
        self.apply_tone = QPushButton("Aplicar Tonal")
        self.apply_tone.setCheckable(True)
        self.apply_tone.setEnabled(False)
        self.apply_tone.setToolTip(
            "Requiere estimar una curva o ganancia candidata y seleccionar Modo «experimental» en 1. Entrada y Calibración."
        )
        self.tone_model_combo = QComboBox()
        self.tone_model_combo.addItem("Ganancia escalar (1 param.)", "scalar_gain")
        self.tone_model_combo.addItem("Curva PCHIP monótona", "pchip")
        self.tone_model_combo.setToolTip(
            "Ganancia escalar (1 parámetro) evita sobreajustar curvas ante pequeños desvíos de exposición."
        )
        apply_style = (
            "QPushButton:checked {"
            " background-color: #166534;"
            " color: #ffffff;"
            " font-weight: 600;"
            " border: 1px solid #22c55e;"
            " border-radius: 4px;"
            " padding: 4px 8px;"
            "}"
        )
        self.apply_wb.setStyleSheet(apply_style)
        self.apply_tone.setStyleSheet(apply_style)
        self.compare_button = QPushButton("Comparar demosaicing (vs superpixel)")
        self.compare_button.setToolTip(
            "Compara demosaicing final − superpixel en RGB lineal de cámara sin balancear (no es calibración WB/tonal)."
        )
        row = QHBoxLayout()
        row.addWidget(self.chart_combo, 1)
        row.addWidget(self.place_button)
        row.addWidget(self.measure_button)
        form.addRow("Carta:", row)
        self.reference_label = QLabel("Referencia: JSON de calibración")
        self.cgats_button = QPushButton("Seleccionar CGATS…")
        self.reset_button = QPushButton("Usar JSON")
        self.numeric_ids = QCheckBox("CGATS: ID numérico = sample-N")
        self.numeric_ids.setToolTip("Active solo si el ID numérico del CGATS corresponde al número de parche del catálogo")
        self.numeric_ids.setEnabled(False)
        row_ref = QHBoxLayout()
        row_ref.addWidget(self.reference_label, 1)
        row_ref.addWidget(self.cgats_button)
        row_ref.addWidget(self.reset_button)
        form.addRow(row_ref)
        form.addRow(self.numeric_ids)
        form.addRow("Modelo tonal:", self.tone_model_combo)
        calibration_grid = QGridLayout()
        calibration_grid.setContentsMargins(0, 0, 0, 0)
        calibration_grid.setSpacing(6)
        calibration_grid.addWidget(self.wb_button, 0, 0)
        calibration_grid.addWidget(self.apply_wb, 0, 1)
        calibration_grid.addWidget(self.tonal_button, 1, 0)
        calibration_grid.addWidget(self.apply_tone, 1, 1)
        calibration_grid.addWidget(self.compare_button, 2, 0, 1, 2)
        calibration_grid.setColumnStretch(0, 1)
        calibration_grid.setColumnStretch(1, 1)
        form.addRow(calibration_grid)
        self.status = QLabel("ROI, análisis y aplicación pendientes de implementación")
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.place_button.clicked.connect(self.place_requested.emit)
        self.measure_button.clicked.connect(self.measure_requested.emit)
        self.tonal_button.clicked.connect(lambda _checked=False: self.tonal_requested.emit())
        self.wb_button.clicked.connect(lambda _checked=False: self.wb_requested.emit())
        self.compare_button.clicked.connect(lambda _checked=False: self.compare_requested.emit())
        self.apply_wb.toggled.connect(lambda _checked: self.sync_apply_labels())
        self.apply_tone.toggled.connect(lambda _checked: self.sync_apply_labels())
        self.tone_model_combo.currentIndexChanged.connect(lambda _index: self.tone_model_changed.emit())
        self.cgats_button.clicked.connect(self._select_cgats)
        self.reset_button.clicked.connect(self._use_manifest)
        self.numeric_ids.toggled.connect(lambda _checked: self.reference_changed.emit())
        state.calibration_updated.connect(self._sync_manifest)
        self._load_catalog(Path(str(files("scientific_raw.measurement").joinpath("card_catalog.json"))))

    def sync_apply_labels(self) -> None:
        self.apply_wb.setText("WB aplicado ✓" if self.apply_wb.isChecked() else "Aplicar WB")
        self.apply_tone.setText("Tonal aplicada ✓" if self.apply_tone.isChecked() else "Aplicar Tonal")

    def _load_catalog(self, path: Path) -> None:
        try:
            catalog = load_catalog(path)
        except (OSError, ValueError, UnicodeError) as exc:
            self.status.setText(f"No se puede cargar el catálogo: {exc}")
            return
        self.catalog = catalog
        self.chart_combo.clear()
        for chart in catalog.charts:
            self.chart_combo.addItem(chart.label, chart.id)
        self.chart_combo.setCurrentIndex(-1)
        self._sync_manifest()

    def _sync_manifest(self, *_args: object) -> None:
        path = self.state.manifest_path
        if path is None or self.catalog is None:
            return
        try:
            if path.stat().st_size > 16_000_000:
                raise ValueError("manifiesto demasiado grande")
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            chart_id = doc.get("reference_target", {}).get("catalog_card_id")
            index = self.chart_combo.findData(chart_id)
            if index >= 0:
                self.chart_combo.setCurrentIndex(index)
            else:
                self.chart_combo.setCurrentIndex(-1)
                self.status.setText("Carta del manifiesto ausente del catálogo; selección manual necesaria")
        except (OSError, ValueError, AttributeError) as exc:
            self.status.setText(f"No se puede leer la carta del manifiesto: {exc}")

    def _select_cgats(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Seleccionar referencia CGATS", "", "CGATS (*.txt *.cgats *.ti3 *.it8);;Todos (*)")
        if path:
            try:
                table = read_cgats(Path(path))
            except (OSError, ValueError, UnicodeError) as exc:
                self.status.setText(f"CGATS no válido: {exc}")
                return
            self.cgats_path = Path(path)
            self.cgats_table = table
            self.numeric_ids.setEnabled(True)
            self.reference_label.setText(f"CGATS: {self.cgats_path.name} ({len(table.rows)} filas; sin asociar)")
            self.reference_changed.emit()

    def _use_manifest(self) -> None:
        self.cgats_path = None
        self.cgats_table = None
        self.numeric_ids.setChecked(False)
        self.numeric_ids.setEnabled(False)
        self.reference_label.setText("Referencia: JSON de calibración")
        self.reference_changed.emit()
