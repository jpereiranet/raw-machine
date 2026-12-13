"""Chart and reference selection for the measurement workflow."""
from __future__ import annotations

import json
from pathlib import Path
from importlib.resources import files

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState
from scientific_raw.measurement.catalog import load_catalog
from scientific_raw.measurement.cgats import read_cgats


class StatusLabel(QLabel):
    """Keep the complete status available when its reserved space is exceeded."""

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)


class ChartControls(QWidget):
    """Select an external chart catalogue and a reference; analysis remains pending."""

    place_requested = Signal()
    auto_requested = Signal()
    measure_requested = Signal()
    reference_changed = Signal()
    visibility_changed = Signal(bool)
    sampling_changed = Signal(bool)

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.catalog = None
        self.cgats_path: Path | None = None
        self.cgats_table = None
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(2)
        self.chart_combo = QComboBox()
        self.hfp_button = QPushButton("High-Fidelity Preview")
        self.place_button = QPushButton("Situar carta")
        self.auto_button = QPushButton("Auto")
        self.measure_button = QPushButton("Medir CFA")
        chart_row = QHBoxLayout()
        chart_row.addWidget(QLabel("Carta:"))
        chart_row.addWidget(self.chart_combo, 1)
        left.addLayout(chart_row)
        row = QHBoxLayout()
        row.addWidget(self.place_button)
        row.addWidget(self.auto_button)
        row.addWidget(self.measure_button)
        left.addLayout(row)
        self.reference_label = QLabel("Referencia:")
        self.cgats_button = QPushButton("CGATS…")
        self.reset_button = QPushButton("Usar CAL")
        row_ref = QHBoxLayout()
        row_ref.addWidget(self.reference_label)
        row_ref.addWidget(self.cgats_button)
        row_ref.addWidget(self.reset_button)
        left.addLayout(row_ref)
        self.visibility_button = QPushButton("Ocultar carta")
        self.visibility_button.setCheckable(True)
        self.visibility_button.toggled.connect(self._visibility_toggled)
        self.sample_button = QPushButton("Muestra")
        self.sample_button.setCheckable(True)
        self.sample_button.toggled.connect(self._sampling_toggled)
        sample_row = QHBoxLayout()
        sample_row.addWidget(self.visibility_button)
        sample_row.addWidget(self.sample_button)
        left.addLayout(sample_row)
        self.status = StatusLabel("ROI, análisis y aplicación pendientes de implementación")
        self.status.setWordWrap(True)
        self.status.setFixedHeight(self.status.fontMetrics().lineSpacing() * 2)
        self.status.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        left.addWidget(self.status)
        left.addStretch()
        outer.addLayout(left, 1)
        right = QVBoxLayout()
        self.function_buttons_layout = right
        right.setContentsMargins(0, 0, 0, 0)
        right.addWidget(self.hfp_button)
        recipe_row = QHBoxLayout()
        self.save_recipe_button = QPushButton("Guardar receta")
        self.load_recipe_button = QPushButton("Cargar receta")
        self.load_recipe_button.setToolTip("Comprobar y cargar una receta para el RAW actual")
        recipe_row.addWidget(self.save_recipe_button, 1)
        recipe_row.addWidget(self.load_recipe_button, 1)
        right.addLayout(recipe_row)
        right.addStretch()
        outer.addLayout(right, 1)
        self._update_reference_style()
        self.place_button.clicked.connect(self.place_requested.emit)
        self.auto_button.clicked.connect(self.auto_requested.emit)
        self.measure_button.clicked.connect(self.measure_requested.emit)
        self.cgats_button.clicked.connect(self._select_cgats)
        self.reset_button.clicked.connect(self._use_manifest)
        state.calibration_updated.connect(self._sync_manifest)
        self._load_catalog(Path(str(files("scientific_raw.measurement").joinpath("card_catalog.json"))))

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
        self._update_reference_style()
        path = self.state.manifest_path
        if path is None or self.catalog is None:
            return
        try:
            if path.suffix.lower() == ".recipe":
                from scientific_raw.calibration.manifest import load_manifest_json

                doc, _ = load_manifest_json(path)
            elif path.stat().st_size > 16_000_000:
                raise ValueError("manifiesto demasiado grande")
            else:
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
            self._update_reference_style()
            self.reference_changed.emit()

    def _use_manifest(self) -> None:
        self.cgats_path = None
        self.cgats_table = None
        self._update_reference_style()
        self.reference_changed.emit()

    def _visibility_toggled(self, hidden: bool) -> None:
        self.visibility_button.setText("Mostrar carta" if hidden else "Ocultar carta")
        self.visibility_changed.emit(not hidden)

    def _sampling_toggled(self, active: bool) -> None:
        self.sample_button.setText("Borrar muestras" if active else "Muestra")
        self.sampling_changed.emit(active)

    def _update_reference_style(self) -> None:
        active = "background-color: #1d4ed8; color: white;"
        self.cgats_button.setStyleSheet(active if self.cgats_path is not None else "")
        self.reset_button.setStyleSheet(active if self.cgats_path is None and self.state.manifest_path is not None else "")
