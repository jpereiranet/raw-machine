"""Main window for Scientific RAW GUI (1/4 left accordion, 3/4 right preview)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from threading import Event
import hashlib

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtWidgets import (
    QDockWidget,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.calibration import CalibrationResolution
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.gui.preview_service import PreviewResult, PreviewService
from scientific_raw.gui.sections import (
    ColorWbSection,
    DemosaicingSection,
    ExportOutputSection,
    InputCalibrationSection,
    OpticsNoiseToneSection,
    PrecisionExecSection,
)
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.gui.widgets.chart_controls import ChartControls
from scientific_raw.gui.widgets.measurements_table import MeasurementsTable
from scientific_raw.gui.widgets.measurement_graphs import MeasurementGraphs
from scientific_raw.measurement.chart_geometry import rotated_chart_regions
from scientific_raw.measurement.regions import measure_cfa
from scientific_raw.measurement.color_readings import preview_patch_color
from scientific_raw.measurement.reference_color import cgats_reference, delta_e_for_xyz, manifest_reference, xyz_to_lab
from scientific_raw.measurement.plot_data import graph_data
from scientific_raw.measurement.tonal import fit_exposure
from scientific_raw.measurement.tone_curve import build_tone_candidate
from scientific_raw.measurement.wb_chart import estimate_chart_wb
from scientific_raw.measurement.radiometric_samples import normalized_patch
from scientific_raw.measurement.reconstruction_comparison import compare_patch_from_cfa
from scientific_raw.measurement.catalog import neutral_patch_ids
from scientific_raw.workflows.pipeline import _resolve_profile_inputs, _resolve_wb_neutral
from scientific_raw.gui.widgets import (
    AccordionContainer,
    AccordionSection,
    HistogramWidget,
    PreviewCanvas,
    ZoomBar,
)
from scientific_raw.gui.workers import FunctionWorker


class ScientificRawMainWindow(QMainWindow):
    """Desktop workbench for Scientific RAW inspection, preview, and export."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Scientific RAW — Workbench")
        self.resize(1360, 860)

        self.state = GuiSessionState(self)
        self.pool = QThreadPool.globalInstance()
        self.preview_service = PreviewService()
        self._preview_generation = 0
        self._has_preview_image = False
        self._latest_preview: PreviewResult | None = None
        self._calibration_inputs = None
        self._wb_candidate: tuple[float, float, float] | None = None
        self._tone_candidate = None
        self._wb_evidence = None
        self._tone_evidence = None
        self._comparison_cancel: Event | None = None
        self._comparison_generation = 0

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(120)
        self._preview_timer.timeout.connect(self._run_fast_preview)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setHandleWidth(4)

        # Left 3/4: Histogram (top) + Full-area Preview (center) + ZoomBar (bottom)
        preview_panel = QWidget()
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(6, 6, 6, 6)
        preview_layout.setSpacing(6)

        self.histogram = HistogramWidget()
        self.preview_canvas = PreviewCanvas()
        self.zoom_bar = ZoomBar()

        self.chart_controls = ChartControls(self.state)
        self._chart_patches = ()
        top_row = QHBoxLayout()
        top_row.addWidget(self.histogram, 1)
        top_row.addWidget(self.chart_controls, 1)
        preview_layout.addLayout(top_row)
        self.preview_tabs = QTabWidget()
        image_tab = QWidget()
        image_layout = QVBoxLayout(image_tab)
        image_layout.setContentsMargins(0, 0, 0, 0)
        image_layout.addWidget(self.preview_canvas, 1)
        image_layout.addWidget(self.zoom_bar, 0)
        self.measurements_table = MeasurementsTable()
        self.measurement_graphs = MeasurementGraphs(summary=self.measurements_table.delta_summary)
        self.preview_tabs.addTab(image_tab, "Preview")
        self.preview_tabs.addTab(self.measurements_table, "Mediciones")
        self.preview_tabs.addTab(self.measurement_graphs, "Gráficos")
        preview_layout.addWidget(self.preview_tabs, 1)
        splitter.addWidget(preview_panel)

        # Right 1/4: Accordion tool sidebar
        self.accordion = AccordionContainer()
        self.accordion.setMinimumWidth(330)
        self._build_sidebar()
        splitter.addWidget(self.accordion)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([1020, 340])
        self.setCentralWidget(splitter)

        self._build_console()
        self._logged_params = asdict(self.state.params)
        self._connect_signals()
        self.statusBar().showMessage("Listo. Carga un archivo RAW para comenzar.")
        self._log("Sesión iniciada. Parámetros iniciales: " + repr(self._logged_params))

    def _build_console(self) -> None:
        self.log_dock = QDockWidget("Consola científica y advertencias", self)
        self.log_dock.setObjectName("scientificConsole")
        self.log_dock.setAllowedAreas(Qt.DockWidgetArea.BottomDockWidgetArea)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        self.console_tabs = QTabWidget()
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.warnings_view = QPlainTextEdit()
        self.warnings_view.setReadOnly(True)
        self.console_tabs.addTab(self.log_view, "Registro de ejecución")
        self.console_tabs.addTab(self.warnings_view, "Advertencias científicas (0)")
        layout.addWidget(self.console_tabs)
        clear_button = QPushButton("Borrar consola")
        clear_button.clicked.connect(self._clear_console)
        layout.addWidget(clear_button, 0, Qt.AlignmentFlag.AlignRight)
        self.log_dock.setWidget(container)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.log_dock)
        self.resizeDocks([self.log_dock], [190], Qt.Orientation.Vertical)
        view_menu = self.menuBar().addMenu("Vista")
        action = self.log_dock.toggleViewAction()
        action.setText("Consola científica y advertencias")
        view_menu.addAction(action)
        self._warning_count = 0

    def _log(self, message: str) -> None:
        self.log_view.appendPlainText(f"[{datetime.now():%H:%M:%S}] {message}")

    def _warning(self, message: str) -> None:
        self._warning_count += 1
        self.warnings_view.appendPlainText(f"[{datetime.now():%H:%M:%S}] {message}")
        self.console_tabs.setTabText(1, f"Advertencias científicas ({self._warning_count})")
        self._log(f"Advertencia: {message}")

    def _clear_console(self) -> None:
        self.log_view.clear()
        self.warnings_view.clear()
        self._warning_count = 0
        self.console_tabs.setTabText(1, "Advertencias científicas (0)")

    def _log_params(self) -> None:
        current = asdict(self.state.params)
        for name, value in current.items():
            if self._logged_params.get(name) != value:
                self._log(f"Parámetro {name}: {self._logged_params.get(name)!r} → {value!r}")
        self._logged_params = current

    def _log_calibration(self, resolution: CalibrationResolution | None) -> None:
        if resolution is None:
            self._log("Sin calibración seleccionada.")
            return
        self._log(
            f"Calibración: fuente={resolution.profile_source}, "
            f"vinculación={resolution.binding_status}, integridad={resolution.binary_integrity}"
        )
        for check in resolution.checks:
            if check.status in ("conditional", "incompatible", "unverified"):
                self._warning(f"{check.id} ({check.status}): {check.reason}")
        for decision in resolution.skipped_corrections:
            self._warning(f"{decision.id} ({decision.policy}): {decision.reason}")

    def _build_sidebar(self) -> None:
        self.input_section = InputCalibrationSection(self.state, self.pool)
        sec_in = AccordionSection(
            "1. Entrada y Calibración", icon_name="folder-open", expanded=True
        )
        sec_in.set_content_widget(self.input_section)
        self.accordion.add_section(sec_in)

        self.color_section = ColorWbSection(self.state)
        sec_color = AccordionSection(
            "2. Balance de Blancos y Color", icon_name="sun-medium", expanded=False
        )
        sec_color.set_content_widget(self.color_section)
        self.accordion.add_section(sec_color)

        self.demosaic_section = DemosaicingSection(self.state)
        sec_dem = AccordionSection("3. Demosaicing", icon_name="grid-3x3", expanded=False)
        sec_dem.set_content_widget(self.demosaic_section)
        self.accordion.add_section(sec_dem)

        self.optics_section = OpticsNoiseToneSection(self.state)
        sec_opt = AccordionSection(
            "4. Óptica, Ruido y Tono",
            icon_name="sliders-horizontal",
            expanded=False,
        )
        sec_opt.set_content_widget(self.optics_section)
        self.accordion.add_section(sec_opt)

        self.precision_section = PrecisionExecSection(self.state)
        sec_prec = AccordionSection("5. Precisión y Ejecución", icon_name="cpu", expanded=False)
        sec_prec.set_content_widget(self.precision_section)
        self.accordion.add_section(sec_prec)

        self.export_section = ExportOutputSection(self.state, self.pool)
        sec_exp = AccordionSection("6. Salida y Exportación", icon_name="download", expanded=False)
        sec_exp.set_content_widget(self.export_section)
        self.accordion.add_section(sec_exp)

    def _connect_signals(self) -> None:
        self.chart_controls.place_requested.connect(self._place_chart)
        self.chart_controls.measure_requested.connect(self._measure_chart_cfa)
        self.chart_controls.tonal_requested.connect(self._diagnose_tonal)
        self.chart_controls.wb_requested.connect(self._diagnose_wb)
        self.chart_controls.compare_requested.connect(self._compare_demosaicing)
        self.chart_controls.apply_wb.toggled.connect(self._apply_chart_wb)
        self.chart_controls.apply_tone.toggled.connect(self._apply_chart_tone)
        self.measurements_table.color_space_changed.connect(self._refresh_measurement_color)
        self.chart_controls.reference_changed.connect(self._reference_changed)
        self.chart_controls.chart_combo.currentIndexChanged.connect(self._clear_chart)
        self.preview_canvas.chart_roi_changed.connect(self._update_chart_regions)
        self.preview_canvas.chart_roi_moving.connect(self._invalidate_chart_measurement)
        self.zoom_bar.zoom_percent_selected.connect(self.preview_canvas.set_zoom_percent)
        self.zoom_bar.fit_requested.connect(self.preview_canvas.fit_to_view)
        self.preview_canvas.zoom_percent_changed.connect(self.zoom_bar.sync_zoom_percent)

        self.input_section.raw_selected.connect(self._on_new_raw_selected)
        self.state.preview_requested.connect(self._schedule_preview)
        self.state.status_message.connect(self.statusBar().showMessage)
        self.state.status_message.connect(self._log)
        self.state.params_changed.connect(self._log_params)
        self.state.params_changed.connect(self._drop_chart_wb)
        self.state.params_changed.connect(self._cancel_demosaic_comparison)
        self.state.calibration_updated.connect(self._log_calibration)
        self.state.calibration_updated.connect(lambda _resolution: self._drop_chart_wb())
        self.state.warning_occurred.connect(self._warning)
        self.state.error_occurred.connect(self._on_error)

    def _on_new_raw_selected(self) -> None:
        self._clear_chart()
        self._has_preview_image = False
        self.preview_service.invalidate()
        self._schedule_preview()

    def _clear_chart(self, *_args: object) -> None:
        self._cancel_demosaic_comparison()
        self._drop_chart_wb()
        self._calibration_inputs = None
        self._chart_patches = ()
        self.measurements_table.clear_measurements()
        self.measurement_graphs.clear_graphs()
        self.preview_canvas.clear_chart_roi()

    def _invalidate_chart_measurement(self) -> None:
        self._cancel_demosaic_comparison()
        self._drop_chart_wb()
        self._calibration_inputs = None
        self._chart_patches = ()
        self.measurements_table.clear_measurements("La ROI ha cambiado; vuelva a medir.")
        self.measurement_graphs.clear_graphs("La ROI ha cambiado; vuelva a medir.")

    def _place_chart(self) -> None:
        if self.chart_controls.chart_combo.currentData() is None:
            self.chart_controls.status.setText("Seleccione una carta del catálogo")
            return
        try:
            catalog = self.chart_controls.catalog
            chart = next(c for c in catalog.charts if c.id == self.chart_controls.chart_combo.currentData())
            self.preview_canvas.place_chart_roi(chart.aspect_ratio, chart.rotation_allowed)
        except ValueError as exc:
            self.chart_controls.status.setText(str(exc))

    def _update_chart_regions(self, bounds: object) -> None:
        self._chart_patches = ()
        self.preview_canvas.set_patch_regions(())
        if bounds is None or self.chart_controls.catalog is None or self.preview_canvas._image_shape is None:
            return
        ident = self.chart_controls.chart_combo.currentData()
        chart = next((c for c in self.chart_controls.catalog.charts if c.id == ident), None)
        if chart is None:
            return
        try:
            self._chart_patches = rotated_chart_regions(chart.sample_pattern, bounds, self.preview_canvas._image_shape)
        except (ValueError, KeyError, TypeError) as exc:
            self.chart_controls.status.setText(str(exc))
            return
        self.preview_canvas.set_patch_regions(self._chart_patches)
        self.chart_controls.status.setText(f"{len(self._chart_patches)} parches; amarillo: lectura (60 % por lado). Sin verificar.")

    def _measure_chart_cfa(self, *, switch_tab: bool = True) -> None:
        frame = self.preview_service._cached_frame
        pattern = self.preview_service._cached_pattern
        result = self._latest_preview
        if (not self._chart_patches or frame is None or pattern is None or result is None
                or self.preview_service._cached_path != self.state.raw_path):
            self.chart_controls.status.setText("Cargue una preview actualizada y sitúe una carta compatible")
            return
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        try:
            measurements = [(p.patch_id,
                             measure_cfa(frame.buffer.data, pattern, p.raw, invalid, p.raw_selection),
                             preview_patch_color(result.linear_rgb, p, calibrated_rgb=result.calibrated_rgb,
                                                 color_space=self.measurements_table.color_space.currentData(),
                                                 invalid_mask=invalid)) for p in self._chart_patches]
        except ValueError as exc:
            self.chart_controls.status.setText(f"No se puede medir: {exc}")
            return
        comparison_status = "Sin perfil: Lab no disponible"
        reference = None
        if result.calibrated_rgb:
            try:
                chart_id = self.chart_controls.chart_combo.currentData()
                if self.chart_controls.cgats_table is not None:
                    reference = cgats_reference(self.chart_controls.cgats_table, chart_id,
                                               numeric_sample_ids=self.chart_controls.numeric_ids.isChecked())
                elif self.state.manifest_path is not None:
                    reference = manifest_reference(self.state.manifest_path, chart_id)
                else:
                    raise ValueError("Seleccione un JSON de calibración o CGATS")
                for ident, _, color in measurements:
                    if color.get("xyz_d50") is not None:
                        color["lab"] = xyz_to_lab(color["xyz_d50"], reference.white_xyz)
                        if ident in reference.labs:
                            color["delta_e"] = delta_e_for_xyz(color["xyz_d50"], reference.labs[ident], reference.white_xyz)
                comparison_status = reference.description
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                reference = None
                for _, _, color in measurements:
                    color.pop("delta_e", None)
                comparison_status = str(exc)
        self.measurements_table.show_measurements(measurements, result.calibrated_rgb, comparison_status)
        catalog = self.chart_controls.catalog
        chart = next((c for c in catalog.charts if c.id == self.chart_controls.chart_combo.currentData()), None) if catalog else None
        neutral_ids = neutral_patch_ids(chart, tuple(p.patch_id for p in self._chart_patches)) if chart else ()
        self.measurement_graphs.show_graphs(measurements, reference, neutral_ids, comparison_status)
        self._calibration_inputs = (measurements, reference, neutral_ids)
        if switch_tab:
            self.preview_tabs.setCurrentWidget(self.measurements_table)
        self._log(f"{len(measurements)} parches medidos; DN y color provisional de preview, sin excluir saturación.")
        detail = "RGB y Lab provisionales de preview" if result.calibrated_rgb else "RGB de cámara provisional; Lab no disponible"
        self.chart_controls.status.setText(f"{len(measurements)} parches medidos; {detail}.")

    def _refresh_measurement_color(self) -> None:
        if self.measurements_table.table.rowCount():
            self._measure_chart_cfa(switch_tab=False)

    def _reference_changed(self) -> None:
        self._drop_chart_wb()
        self._refresh_measurement_color()

    def _drop_chart_wb(self) -> None:
        self._drop_chart_tone()
        had_applied = self.state.chart_neutral is not None
        self._wb_candidate = None
        self._wb_evidence = None
        self.state.chart_neutral = None
        self.state.chart_wb_evidence = None
        self.chart_controls.apply_wb.blockSignals(True)
        self.chart_controls.apply_wb.setChecked(False)
        self.chart_controls.apply_wb.setEnabled(False)
        self.chart_controls.apply_wb.blockSignals(False)
        if had_applied:
            self.state.preview_requested.emit()

    def _apply_chart_wb(self, checked: bool) -> None:
        if checked and (self._wb_candidate is None or self._wb_evidence is None or self.state.params.mode != "experimental"):
            self.chart_controls.apply_wb.blockSignals(True)
            self.chart_controls.apply_wb.setChecked(False)
            self.chart_controls.apply_wb.blockSignals(False)
            self.chart_controls.status.setText("El WB de carta requiere un candidato y modo experimental")
            return
        self._drop_chart_tone()
        self.state.chart_neutral = self._wb_candidate if checked else None
        self.state.chart_wb_evidence = self._wb_evidence if checked else None
        self.state.preview_requested.emit()

    def _drop_chart_tone(self) -> None:
        had_applied = self.state.chart_tone_nodes is not None
        self._tone_candidate = None
        self._tone_evidence = None
        self.state.chart_tone_nodes = None
        self.state.chart_tone_evidence = None
        self.chart_controls.apply_tone.blockSignals(True)
        self.chart_controls.apply_tone.setChecked(False)
        self.chart_controls.apply_tone.setEnabled(False)
        self.chart_controls.apply_tone.blockSignals(False)
        if had_applied:
            self.state.preview_requested.emit()

    def _apply_chart_tone(self, checked: bool) -> None:
        if checked and (self._tone_candidate is None or self._tone_evidence is None or self.state.params.mode != "experimental"):
            self.chart_controls.apply_tone.blockSignals(True)
            self.chart_controls.apply_tone.setChecked(False)
            self.chart_controls.apply_tone.blockSignals(False)
            self.chart_controls.status.setText("La curva tonal requiere un candidato y modo experimental")
            return
        self.state.chart_tone_nodes = ((self._tone_candidate.input_y, self._tone_candidate.output_y)
                                       if checked else None)
        self.state.chart_tone_evidence = self._tone_evidence if checked else None
        self.state.preview_requested.emit()

    def _diagnose_tonal(self) -> None:
        if self.state.chart_tone_nodes is not None:
            self.chart_controls.status.setText("Desactive la curva tonal y vuelva a medir antes de recalcularla")
            return
        if self._calibration_inputs is None:
            self.chart_controls.status.setText("Primero mida la carta con perfil y referencia compatibles")
            return
        measurements, reference, sequence = self._calibration_inputs
        _, points = graph_data(measurements, reference, sequence)
        try:
            fit = fit_exposure([p["measured_y"] for p in points], [p["reference_y"] for p in points], [1.0] * len(points))
        except ValueError as exc:
            self.chart_controls.status.setText(f"Diagnóstico tonal no disponible: {exc}")
            return
        message = (f"Diagnóstico tonal provisional: ganancia {fit.gain:.6g}; RMSE Y {fit.rmse_before:.6g} → "
                   f"{fit.rmse_after:.6g}; {fit.count} parches. No aplicada; saturación y revelado final sin verificar.")
        try:
            if self.state.params.exposure_ev != 0:
                raise ValueError("ajuste la exposición de preview a 0 EV antes de calcular la curva")
            if len(points) < 6:
                raise ValueError("se necesitan al menos seis niveles de referencia")
            frame, pattern = self.preview_service._cached_frame, self.preview_service._cached_pattern
            if frame is None or pattern is None or frame.sensor.black_level_per_plane is None or frame.sensor.white_level_per_plane is None:
                raise ValueError("faltan niveles RAW por plano")
            by_id = {p.patch_id: p for p in self._chart_patches}
            masks = frame.buffer.masks
            for point in points:
                patch = by_id[point["id"]]
                if masks is not None and masks.saturated is not None:
                    s = masks.saturated[patch.raw.y0:patch.raw.y1, patch.raw.x0:patch.raw.x1]
                    if (s & patch.raw_selection).any():
                        raise ValueError("parche neutral con máscara de saturación")
                normalized_patch(frame.buffer.data, pattern, patch.raw, patch.raw_selection,
                                 frame.sensor.black_level_per_plane, frame.sensor.white_level_per_plane,
                                 already_linear=True, invalid_mask=masks.invalid if masks else None)
            curve = build_tone_candidate([p["measured_y"] for p in points], [p["reference_y"] for p in points])
            evidence = self._chart_evidence([p["id"] for p in points])
            evidence["nodes"] = [list(curve.input_y), list(curve.output_y)]
            evidence["extrapolation"] = "proportional_endpoints"
            evidence["wb_mode"] = self.state.params.wb_mode
            evidence["camera_neutral_override"] = list(self.state.chart_neutral) if self.state.chart_neutral else None
            self._tone_candidate = curve
            self._tone_evidence = evidence
            self.chart_controls.apply_tone.setEnabled(True)
            message += (f" Curva candidata: {len(curve.input_y)} niveles, intervalo medido "
                        f"[{curve.input_y[0]:.6g}, {curve.input_y[-1]:.6g}]; extrapolación proporcional explícita; "
                        "active la casilla en modo experimental. RAW lineal supuesto y demosaicing final no verificados.")
        except (OSError, ValueError, KeyError, ScientificRawError) as exc:
            message += f" Curva candidata no disponible: {exc}."
        self.measurement_graphs.status.setText(message)
        self.preview_tabs.setCurrentWidget(self.measurement_graphs)

    def _diagnose_wb(self) -> None:
        if self.state.chart_neutral is not None:
            self.chart_controls.status.setText("Desactive el WB candidato y vuelva a medir antes de recalcularlo")
            return
        if self._calibration_inputs is None:
            self.chart_controls.status.setText("Primero mida la carta con perfil y referencia compatibles")
            return
        measurements, reference, sequence = self._calibration_inputs
        if reference is None or not sequence:
            self.chart_controls.status.setText("WB no disponible: falta referencia o secuencia neutral")
            return
        by_id = {ident: color for ident, _, color in measurements}
        residuals = [by_id[ident]["lab"][1:] - reference.labs[ident][1:]
                     for ident in sequence if ident in by_id and ident in reference.labs and by_id[ident].get("lab") is not None]
        if len(residuals) < 2:
            self.chart_controls.status.setText("WB no disponible: se necesitan al menos dos parches neutrales asociados")
            return
        import numpy as np
        mean = np.mean(residuals, axis=0)
        summary = f"Diagnóstico WB provisional: Δa* medio {mean[0]:.4g}, Δb* medio {mean[1]:.4g}; {len(residuals)} parches. "
        try:
            if self.state.params.exposure_ev != 0:
                raise ValueError("ajuste la exposición de preview a 0 EV antes de calcular WB")
            frame = self.preview_service._cached_frame
            insp = self.preview_service._cached_insp
            pattern = self.preview_service._cached_pattern
            if frame is None or insp is None or pattern is None or frame.sensor.black_level_per_plane is None or frame.sensor.white_level_per_plane is None:
                raise ValueError("faltan RAW, fase o niveles por plano")
            manifest, _, profile, _ = _resolve_profile_inputs(self.state.manifest_path, self.state.profile_path,
                                                               sensor=frame.sensor, mode="experimental")
            if profile is None:
                raise ValueError("falta perfil de cámara")
            initial = _resolve_wb_neutral(self.state.params.wb_mode, manifest=manifest, profile=profile,
                                          camera_whitebalance=insp.camera_whitebalance)
            if initial is None:
                initial = profile.effective_camera_neutral
            if initial is None:
                raise ValueError("falta neutral efectivo explícito")
            ratios = np.asarray(initial, dtype=np.float64)[[0, 2]] / initial[1]
            lower, upper = tuple(ratios / 10), tuple(ratios * 10)
            invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
            saturated = frame.buffer.masks.saturated if frame.buffer.masks is not None else None
            candidate, used, rejected = estimate_chart_wb(frame.buffer.data, pattern, self._chart_patches, sequence,
                reference, profile, initial, frame.sensor.black_level_per_plane, frame.sensor.white_level_per_plane,
                already_linear=True, lower_ratios=lower, upper_ratios=upper, invalid_mask=invalid,
                saturated_mask=saturated)
            evidence = self._chart_evidence(list(used))
            evidence["neutral"] = list(candidate.neutral)
            evidence["initial_neutral"] = list(initial)
            evidence["excluded"] = rejected
            evidence["ratio_bounds"] = [list(lower), list(upper)]
            self._wb_candidate = candidate.neutral
            self._wb_evidence = evidence
            self.chart_controls.apply_wb.setEnabled(True)
            summary += (f"Neutral candidato {candidate.neutral}; {len(used)} parches utilizados, "
                        f"{len(rejected)} excluidos; límites de búsqueda 0,1×–10× el neutral inicial. "
                        "Asume RAW lineal y negro escalar, sin verificar; active la casilla para aplicar experimentalmente. No validado con demosaicing final.")
        except (ScientificRawError, OSError, ValueError, TypeError, np.linalg.LinAlgError) as exc:
            summary += f"Candidato WB no disponible: {exc}. No aplicado."
        self.measurement_graphs.status.setText(summary)
        self.preview_tabs.setCurrentWidget(self.measurement_graphs)

    def _chart_evidence(self, patch_ids: list[str]) -> dict:
        frame = self.preview_service._cached_frame
        if frame is None or frame.source_sha256 is None:
            raise ValueError("falta el hash de la captura")
        _, manifest_hash, profile, _ = _resolve_profile_inputs(self.state.manifest_path, self.state.profile_path,
                                                               sensor=frame.sensor, mode="experimental")
        if profile is None or profile.profile_sha256 is None:
            raise ValueError("falta el hash del perfil")
        wanted = set(patch_ids)
        return {"capture_sha256": frame.source_sha256, "manifest_sha256": manifest_hash,
                "profile_sha256": profile.profile_sha256,
                "reference_sha256": self.chart_controls.cgats_table.sha256 if self.chart_controls.cgats_table else manifest_hash,
                "catalog_sha256": self.chart_controls.catalog.sha256 if self.chart_controls.catalog else None,
                "chart_id": self.chart_controls.chart_combo.currentData(),
                "reference_mapping": "numeric_id_to_sample" if self.chart_controls.cgats_table and self.chart_controls.numeric_ids.isChecked() else "explicit_patch_id_or_classic_coordinate",
                "reference_illuminant": "D50", "reference_observer": "CIE_1931_2",
                "reference_white_xyz": self._calibration_inputs[1].white_xyz.tolist() if self._calibration_inputs and self._calibration_inputs[1] else None,
                "raw_assumption": "linearization_unverified_scalar_black", "sampling_fraction": 0.6,
                "coordinate_system": "RAW_VISIBLE", "preview_to_raw_scale": 2,
                "visible_shape": list(frame.buffer.data.shape),
                "cfa_pattern_visible": [list(row) for row in self.preview_service._cached_pattern],
                "patches": [{"id": p.patch_id, "sampling_polygon_preview": [list(v) for v in p.sampling_polygon],
                             "raw_bounds": [p.raw.x0, p.raw.y0, p.raw.x1, p.raw.y1],
                             "selection_mask_sha256": hashlib.sha256(p.raw_selection.tobytes()).hexdigest()}
                            for p in self._chart_patches if p.patch_id in wanted]}

    def _cancel_demosaic_comparison(self) -> None:
        self._comparison_generation += 1
        self.measurements_table.clear_comparison()
        if self._comparison_cancel is not None:
            self._comparison_cancel.set()
            self._comparison_cancel = None

    def _compare_demosaicing(self) -> None:
        frame, pattern = self.preview_service._cached_frame, self.preview_service._cached_pattern
        algorithm = self.state.params.demosaicing.removeprefix("reconstruction.")
        if not self._chart_patches or frame is None or pattern is None or self._latest_preview is None:
            self.chart_controls.status.setText("Cargue una preview y sitúe la carta antes de comparar")
            return
        if algorithm not in ("superpixel", "bilinear", "malvar2004", "menon2007"):
            self.chart_controls.status.setText("Comparación localizada disponible para superpixel, bilinear, Malvar y Menon")
            return
        if frame.sensor.black_level_per_plane is None or frame.sensor.white_level_per_plane is None:
            self.chart_controls.status.setText("Faltan niveles de negro o blanco de la captura")
            return
        self._cancel_demosaic_comparison()
        cancel = Event()
        self._comparison_cancel = cancel
        generation = self._comparison_generation
        patches = tuple(self._chart_patches)
        refining = bool(self.state.params.demosaicing_params.get("refining", True))
        black, white = dict(frame.sensor.black_level_per_plane), dict(frame.sensor.white_level_per_plane)
        masks = frame.buffer.masks
        import numpy as np
        invalid = None
        if masks is not None:
            present = [m for m in (masks.invalid, masks.saturated) if m is not None]
            if present:
                invalid = np.logical_or.reduce(present)

        def compare() -> tuple[list, list]:
            results, failures = [], []
            for patch in patches:
                if cancel.is_set():
                    return [], ["Cancelado por cambio de configuración"]
                try:
                    results.append(compare_patch_from_cfa(frame.buffer.data, pattern, patch, black, white,
                        algorithm, already_linear=True, invalid_raw=invalid, refining=refining))
                except (ValueError, ScientificRawError) as exc:
                    failures.append(f"{patch.patch_id}: {exc}")
            return results, failures

        def completed(payload: tuple[list, list]) -> None:
            if generation != self._comparison_generation:
                return
            self._comparison_cancel = None
            results, failures = payload
            if results:
                self.measurements_table.show_comparison(results)
                maximum = max(float(np.max(np.abs(r["difference"]))) for r in results)
                self.chart_controls.status.setText(f"{algorithm}: {len(results)} parches, máximo |Δ RGB lineal| {maximum:.6g}; {len(failures)} excluidos. RAW lineal supuesto; no verificado físicamente.")
                self._log("Comparación superpixel/demosaicing: " + repr(results))
            else:
                self.chart_controls.status.setText("Sin parches comparables; consulte consola")
            if failures:
                self._log("Comparación: parches excluidos: " + repr(failures))

        self.chart_controls.status.setText("Comparando demosaicing; se puede cancelar cambiando la ROI o configuración…")
        worker = FunctionWorker(compare, signals_parent=self)
        worker.signals.finished.connect(completed)
        worker.signals.error.connect(lambda message: self.state.error_occurred.emit(message)
                                     if generation == self._comparison_generation else None)
        self.pool.start(worker)

    def _schedule_preview(self) -> None:
        self._cancel_demosaic_comparison()
        self._calibration_inputs = None
        self._preview_generation += 1
        self._latest_preview = None
        self.measurements_table.clear_measurements("La configuración ha cambiado; vuelva a medir.")
        self.measurement_graphs.clear_graphs("La configuración ha cambiado; vuelva a medir.")
        if self.state.raw_path is not None:
            self._preview_timer.start()

    def _run_fast_preview(self) -> None:
        raw_path = self.state.raw_path
        if raw_path is None:
            return
        self._preview_generation += 1
        gen = self._preview_generation
        p = self.state.params
        self._log(
            f"Vista previa rápida solicitada: RAW={raw_path.name}, "
            f"WB={p.wb_mode}, exposición={p.exposure_ev} EV; algoritmo=superpixel"
        )

        worker = FunctionWorker(
            self.preview_service.render_fast_preview,
            raw_path,
            manifest_path=self.state.manifest_path,
            profile_path=self.state.profile_path,
            wb_mode=p.wb_mode,
            exposure_ev=p.exposure_ev,
            camera_neutral_override=self.state.chart_neutral,
            chart_tone_nodes=self.state.chart_tone_nodes,
            signals_parent=self,
        )
        worker.signals.finished.connect(lambda res: self._on_preview_ready(gen, res))
        worker.signals.error.connect(self.state.error_occurred.emit)
        self.pool.start(worker)

    def _on_preview_ready(self, generation: int, result: PreviewResult) -> None:
        if generation != self._preview_generation:
            return
        self._latest_preview = result
        reset_zoom = not self._has_preview_image
        self._has_preview_image = True
        self.preview_canvas.set_image(result.display_rgb_u8, reset_zoom=reset_zoom)
        self.histogram.update_from_rgb(
            result.linear_rgb,
            below_zero_fraction=result.below_zero_fraction,
            above_one_fraction=result.above_one_fraction,
        )
        h, w = result.display_rgb_u8.shape[:2]
        self._log(f"Vista previa completada: {w}×{h} px; "
                  f"fracción < 0: {result.below_zero_fraction:.6g}, "
                  f"fracción > 1: {result.above_one_fraction:.6g}")
        self.zoom_bar.set_status_text(f"Preview rápida (superpixel): {w}×{h} px")
        self.statusBar().showMessage("Vista previa actualizada.")

    def _on_error(self, message: str) -> None:
        self._warning(f"Error: {message}")
        first_line = message.strip().splitlines()[0] if message.strip() else "Error desconocido"
        self.statusBar().showMessage(f"Error: {first_line}")
        QMessageBox.critical(self, "Error en Scientific RAW", first_line)
