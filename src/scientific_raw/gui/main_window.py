"""Main window for Scientific RAW GUI (1/4 left accordion, 3/4 right preview)."""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict
from datetime import datetime

import numpy as np
from PySide6.QtCore import Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QAbstractButton,
    QComboBox,
    QDoubleSpinBox,
    QDockWidget,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.auth import KnowledgeAuthManager, KnowledgeAuthSnapshot
from scientific_raw.calibration import CalibrationResolution
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.gui.agent_highlighter import (
    AGENT_HIGHLIGHT_QSS,
    AgentUiHighlighter,
    register_workbench_elements,
)
from scientific_raw.gui.knowledge_auth_dialog import KnowledgeAuthDialog
from scientific_raw.gui.preview_service import PreviewResult, PreviewService, render_stored_preview
from scientific_raw.gui.hfp_service import capture_hfp_request, render_hfp
from scientific_raw.gui.sections import (
    ColorWbSection,
    DemosaicingSection,
    ExportOutputSection,
    InputCalibrationSection,
    NoiseSection,
    OpticsSection,
    PrecisionExecSection,
    ToneSection,
)
from scientific_raw.gui.state import GuiSessionState, noise_options_from_parameters
from scientific_raw.gui.widgets import (
    AccordionContainer,
    AccordionSection,
    HistogramWidget,
    PreviewCanvas,
    ZoomBar,
)
from scientific_raw.gui.widgets.analysis_tabs import DeltaETab, LcaTab, NoiseTab, OecfTab, WbTab
from scientific_raw.gui.widgets.chart_controls import ChartControls
from scientific_raw.gui.widgets.measurements_table import MeasurementsTable
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.mcp.qt_bridge import GuiMcpBridge
from scientific_raw.mcp.schemas import McpServerConfig
from scientific_raw.measurement.catalog import neutral_patch_ids
from scientific_raw.measurement.chart_detection import detect_colour_checker_classic
from scientific_raw.measurement.chart_geometry import PatchRegion, rotated_chart_regions
from scientific_raw.measurement.color_readings import preview_patch_color
from scientific_raw.measurement.plot_data import (
    graph_data,
    predict_tone_delta_e_impact,
    tone_calibration_plot_data,
    wb_calibration_plot_data,
)
from scientific_raw.measurement.reference_color import (
    cgats_reference,
    delta_e_for_xyz,
    manifest_reference,
    xyz_to_lab,
)
from scientific_raw.measurement.regions import Region, measure_cfa
from scientific_raw.measurement.tonal import ExposureDiagnostic, fit_perceptual_exposure
from scientific_raw.measurement.tone_chart import estimate_chart_tone
from scientific_raw.measurement.wb_chart import estimate_chart_wb, predict_wb_delta_e_impact
from scientific_raw.workflows.pipeline import _resolve_profile_inputs, _resolve_wb_neutral


class ScientificRawMainWindow(QMainWindow):
    """Desktop workbench for Scientific RAW inspection, preview, and export."""

    _kb_auth_changed_signal = Signal(object)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        mcp_config: McpServerConfig | None = None,
        start_mcp: bool = False,
        auth_manager: KnowledgeAuthManager | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Scientific RAW — Workbench")
        self.resize(1360, 860)

        self.state = GuiSessionState(self)
        self.pool = QThreadPool.globalInstance()
        self.preview_service = PreviewService()
        self._closed = False
        self._preview_generation = 0
        self._hfp_revision = 0
        self._hfp_running = False
        self._hfp_result = None
        self._hfp_stale = False
        self._hfp_error_message = None
        self._noise_generation = 0
        self._noise_token: CancellationToken | None = None
        self._has_preview_image = False
        self._latest_preview: PreviewResult | None = None
        self._calibration_inputs = None
        self._has_chart_measurements = False
        self._wb_baseline_measurements = None
        self._tone_baseline_points = None
        self._last_calibration_key: tuple[object, ...] | None = None
        self._wb_candidate: tuple[float, float, float] | None = None
        self._tone_candidate = None
        self._wb_evidence = None
        self._tone_evidence = None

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
        preview_layout.setSpacing(4)

        self.histogram = HistogramWidget()
        self.preview_canvas = PreviewCanvas()
        self.zoom_bar = ZoomBar()

        self.chart_controls = ChartControls(self.state)
        top_column_minimum = max(
            self.histogram.minimumSizeHint().width(),
            self.chart_controls.minimumSizeHint().width(),
        )
        self.histogram.setMinimumWidth(top_column_minimum)
        self.chart_controls.setMinimumWidth(top_column_minimum)
        self._point_samples: list[str] = []
        self._chart_patches = ()
        self.top_panel = QWidget()
        top_row = QHBoxLayout(self.top_panel)
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(4)
        top_row.addWidget(self.histogram, 1)
        top_row.addWidget(self.chart_controls, 1)
        self.top_panel.setFixedHeight(self.top_panel.sizeHint().height())
        preview_layout.addWidget(self.top_panel)
        self.preview_tabs = QTabWidget()
        image_tab = QWidget()
        image_layout = QVBoxLayout(image_tab)
        image_layout.setContentsMargins(0, 0, 0, 0)
        image_layout.addWidget(self.preview_canvas, 1)
        image_layout.addWidget(self.zoom_bar, 0)
        self.measurements_table = MeasurementsTable()
        self.delta_tab = DeltaETab()
        self.oecf_tab = OecfTab()
        self.wb_tab = WbTab()
        self.lca_tab = LcaTab()
        self.noise_tab = NoiseTab()
        self.preview_tabs.addTab(image_tab, "Preview")
        self.hfp_tab = QWidget()
        hfp_layout = QVBoxLayout(self.hfp_tab)
        hfp_layout.setContentsMargins(0, 0, 0, 0)
        self.hfp_canvas = PreviewCanvas(enable_menu=False)
        self.hfp_zoom = ZoomBar()
        self.hfp_zoom.set_low_quality_warning(False)
        hfp_layout.addWidget(self.hfp_canvas, 1)
        hfp_layout.addWidget(self.hfp_zoom)
        self.preview_tabs.addTab(self.measurements_table, "Mediciones")
        self.preview_tabs.addTab(self.delta_tab, "Delta-E")
        self.preview_tabs.addTab(self.oecf_tab, "OECF")
        self.preview_tabs.addTab(self.wb_tab, "WB")
        self.preview_tabs.addTab(self.lca_tab, "LCA")
        self.preview_tabs.addTab(self.noise_tab, "Ruido")
        preview_layout.addWidget(self.preview_tabs, 1)
        splitter.addWidget(preview_panel)

        # Fixed-width tool sidebar; the preview receives the remaining space.
        self.accordion = AccordionContainer()
        self.accordion.setFixedWidth(340)
        self._build_sidebar()
        self.noise_section.evaluate_requested.connect(self._evaluate_noise_chart)
        self.state.noise_diagnostics_ready.connect(self._invalidate_noise_chart)
        splitter.addWidget(self.accordion)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 0)
        splitter.setCollapsible(1, False)
        splitter.setSizes([1020, 340])
        self.setCentralWidget(splitter)

        self._build_console()
        from scientific_raw.scratch import recover_abandoned_sessions

        try:
            for failure in recover_abandoned_sessions():
                self._warning(f"No se pudo limpiar una sesión temporal: {failure}")
        except (OSError, ValueError) as exc:
            self._warning(f"Directorio temporal no disponible: {exc}")
        options_menu = self.menuBar().addMenu("Opciones")
        preferences_action = options_menu.addAction("Preferencias…")
        preferences_action.triggered.connect(self._scratch_preferences)
        self._build_mcp_agent_plane(
            splitter=splitter,
            mcp_config=mcp_config,
            start_mcp=start_mcp,
            auth_manager=auth_manager,
        )
        self._logged_params = asdict(self.state.params)
        self._connect_signals()
        self._sync_chart_apply_controls()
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

        agent_tab = QWidget()
        agent_layout = QVBoxLayout(agent_tab)
        agent_layout.setContentsMargins(4, 4, 4, 4)
        self.agent_current_label = QLabel("Tareas activas: ninguna")
        self.agent_current_label.setWordWrap(True)
        self.agent_history_view = QPlainTextEdit()
        self.agent_history_view.setReadOnly(True)
        agent_layout.addWidget(self.agent_current_label)
        agent_layout.addWidget(self.agent_history_view)
        self.console_tabs.addTab(agent_tab, "Agente")
        self._active_agent_tools: dict[tuple[str, str], int] = {}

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

    def _build_mcp_agent_plane(
        self,
        *,
        splitter: QSplitter,
        mcp_config: McpServerConfig | None,
        start_mcp: bool,
        auth_manager: KnowledgeAuthManager | None,
    ) -> None:
        self.auth_manager = auth_manager or KnowledgeAuthManager()
        self.agent_highlighter = AgentUiHighlighter(self)
        for sec_key, sec_widget in self._accordion_sections.items():
            self.agent_highlighter.register_section(sec_key, sec_widget)
        register_workbench_elements(self.agent_highlighter, self)
        splitter.setStyleSheet(AGENT_HIGHLIGHT_QSS)

        self.mcp_bridge = GuiMcpBridge(self, config=mcp_config, auth_manager=self.auth_manager)
        mcp_menu = self.menuBar().addMenu("Agente IA (MCP)")
        self.mcp_menu = mcp_menu

        self.mcp_toggle_action = QAction("Activar servidor MCP local", self)
        self.mcp_toggle_action.setCheckable(True)
        self.mcp_toggle_action.toggled.connect(self._on_toggle_mcp_server)
        mcp_menu.addAction(self.mcp_toggle_action)

        self.follow_agent_action = QAction("Seguir al agente", self)
        self.follow_agent_action.setCheckable(True)
        self.follow_agent_action.setChecked(True)
        self.follow_agent_action.toggled.connect(self.agent_highlighter.set_follow_agent)
        mcp_menu.addAction(self.follow_agent_action)

        clear_highlights_action = QAction("Limpiar resaltados del agente", self)
        clear_highlights_action.triggered.connect(lambda: self.agent_highlighter.clear_highlights())
        mcp_menu.addAction(clear_highlights_action)

        copy_cfg_action = QAction("Copiar configuración JSON para cliente MCP", self)
        copy_cfg_action.triggered.connect(self._copy_mcp_client_config)
        mcp_menu.addAction(copy_cfg_action)

        mcp_menu.addSeparator()
        self.kb_auth_action = QAction("Autenticación Knowledge DB...", self)
        self.kb_auth_action.triggered.connect(self._open_knowledge_auth_dialog)
        mcp_menu.addAction(self.kb_auth_action)

        self.kb_logout_action = QAction("Cerrar sesión Knowledge DB", self)
        self.kb_logout_action.triggered.connect(self._logout_knowledge_db)
        mcp_menu.addAction(self.kb_logout_action)

        self.kb_status_label = QLabel()
        self.mcp_status_label = QLabel("MCP: Inactivo")
        self.statusBar().addPermanentWidget(self.kb_status_label)
        self.statusBar().addPermanentWidget(self.mcp_status_label)

        self.mcp_bridge.server_state_changed.connect(self._on_mcp_state_changed)
        self.mcp_bridge.agent_activity.connect(self._on_mcp_agent_activity)
        self.mcp_bridge.tool_started.connect(self.agent_highlighter.on_tool_started)
        self.mcp_bridge.tool_finished.connect(self.agent_highlighter.on_tool_finished)
        self.mcp_bridge.tool_started.connect(self._on_agent_tool_started)
        self.mcp_bridge.tool_finished.connect(self._on_agent_tool_finished)
        self._kb_auth_changed_signal.connect(
            self._apply_kb_auth_snapshot, Qt.ConnectionType.QueuedConnection
        )
        self._kb_auth_listener = self._on_knowledge_auth_event
        self.auth_manager.add_listener(self._kb_auth_listener)
        self._apply_kb_auth_snapshot(self.auth_manager.get_snapshot())

        if start_mcp:
            self.mcp_toggle_action.setChecked(True)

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

    def _log_params(self) -> set[str]:
        current = asdict(self.state.params)
        changed: set[str] = set()
        for name, value in current.items():
            if self._logged_params.get(name) != value:
                changed.add(name)
                self._log(f"Parámetro {name}: {self._logged_params.get(name)!r} → {value!r}")
        self._logged_params = current
        return changed

    def _on_params_changed(self) -> None:
        changed = self._log_params()
        if {"wb_mode", "exposure_ev"} & changed:
            self._drop_chart_wb()
        if "mode" in changed:
            self._sync_chart_apply_controls()

    def _calibration_key(self, resolution: CalibrationResolution | None) -> tuple[object, ...]:
        if resolution is None:
            return (self.state.raw_path, self.state.manifest_path, self.state.profile_path, None)
        return (
            self.state.raw_path,
            self.state.manifest_path,
            self.state.profile_path,
            resolution.profile_source,
            resolution.manifest_id,
            resolution.manifest_sha256,
            resolution.binding_status,
            resolution.binary_integrity,
            resolution.resolved_neutral,
        )

    def _on_calibration_updated(self, resolution: CalibrationResolution | None) -> None:
        key = self._calibration_key(resolution)
        if key != self._last_calibration_key:
            self._last_calibration_key = key
            self._drop_chart_wb()
        else:
            self._sync_chart_apply_controls()
        if resolution is not None and self.state.manifest_path is not None:
            try:
                document = json.loads(self.state.manifest_path.read_text(encoding="utf-8-sig"))
                block = document.get("noise_statistics", {})
                if isinstance(block.get("model"), dict):
                    from sensor_noise_core import validate_noise_block
                    validate_noise_block(block)
                    self.noise_section.source.setCurrentIndex(self.noise_section.source.findData("MANIFEST"))
                    self.noise_tab.show_noise({"status": "measured", "source": "manifest",
                                               "model": block["model"], "patches": []})
            except (OSError, ValueError, AttributeError):
                pass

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

        self.tone_section = ToneSection(self.state)
        sec_tone = AccordionSection("3. Tono", icon_name="sun-medium", expanded=False)
        sec_tone.set_content_widget(self.tone_section)
        self.accordion.add_section(sec_tone)

        self.demosaic_section = DemosaicingSection(self.state)
        sec_dem = AccordionSection("4. Demosaicing", icon_name="grid-3x3", expanded=False)
        sec_dem.set_content_widget(self.demosaic_section)
        self.accordion.add_section(sec_dem)

        self.optics_section = OpticsSection(self.state)
        sec_opt = AccordionSection("5. Óptica", icon_name="scan", expanded=False)
        sec_opt.set_content_widget(self.optics_section)
        self.accordion.add_section(sec_opt)

        self.noise_section = NoiseSection(self.state)
        sec_noise = AccordionSection("6. Ruido", icon_name="sliders-horizontal", expanded=False)
        sec_noise.set_content_widget(self.noise_section)
        self.accordion.add_section(sec_noise)

        self.precision_section = PrecisionExecSection(self.state)
        sec_prec = AccordionSection("7. Precisión y Ejecución", icon_name="cpu", expanded=False)
        sec_prec.set_content_widget(self.precision_section)
        self.accordion.add_section(sec_prec)

        self.export_section = ExportOutputSection(self.state, self.pool)
        sec_exp = AccordionSection("8. Salida y Exportación", icon_name="download", expanded=False)
        sec_exp.set_content_widget(self.export_section)
        self.accordion.add_section(sec_exp)

        self._accordion_sections: dict[str, AccordionSection] = {
            "input": sec_in,
            "color_wb": sec_color,
            "tone": sec_tone,
            "demosaicing": sec_dem,
            "optics": sec_opt,
            "noise": sec_noise,
            "precision": sec_prec,
            "export": sec_exp,
        }

    def _connect_signals(self) -> None:
        self.chart_controls.hfp_button.clicked.connect(self._start_hfp)
        self.chart_controls.save_recipe_button.clicked.connect(self._save_develop_recipe)
        self.chart_controls.load_recipe_button.clicked.connect(self._load_develop_recipe)
        self.preview_tabs.currentChanged.connect(self._hfp_tab_changed)
        self.hfp_zoom.zoom_percent_selected.connect(self.hfp_canvas.set_zoom_percent)
        self.hfp_zoom.fit_requested.connect(self.hfp_canvas.fit_to_view)
        self.hfp_canvas.zoom_percent_changed.connect(self.hfp_zoom.sync_zoom_percent)
        self.state.params_changed.connect(self._invalidate_hfp)
        self.state.preview_requested.connect(self._invalidate_hfp)
        self.state.raw_loaded.connect(self._invalidate_hfp)
        self.state.calibration_updated.connect(self._invalidate_hfp)
        self.preview_canvas.chart_roi_changed.connect(self._invalidate_hfp)
        self.preview_canvas.chart_roi_moving.connect(self._invalidate_hfp)
        self.chart_controls.reference_changed.connect(self._invalidate_hfp)
        self.chart_controls.chart_combo.currentIndexChanged.connect(self._invalidate_hfp)
        self.tone_section.tone_model_changed.connect(self._invalidate_hfp)
        for area in (self.accordion, self.chart_controls):
            for widget in area.findChildren(QComboBox):
                widget.currentIndexChanged.connect(self._invalidate_hfp)
            for widget_type in (QSpinBox, QDoubleSpinBox, QSlider):
                for widget in area.findChildren(widget_type):
                    widget.valueChanged.connect(self._invalidate_hfp)
            for widget in area.findChildren(QAbstractButton):
                if widget is not self.chart_controls.hfp_button:
                    widget.clicked.connect(self._invalidate_hfp)
        self.chart_controls.visibility_changed.connect(self.preview_canvas.set_chart_visible)
        self.chart_controls.sampling_changed.connect(self._sampling_changed)
        self.preview_canvas.pixel_clicked.connect(self._sample_pixel)
        self.chart_controls.place_requested.connect(self._place_chart)
        self.chart_controls.auto_requested.connect(self._auto_detect_chart)
        self.chart_controls.measure_requested.connect(self._measure_chart_cfa)
        self.color_section.fine_tuning.estimate_requested.connect(self._diagnose_wb)
        self.color_section.fine_tuning.apply_toggled.connect(self._apply_chart_wb)
        self.color_section.fine_tuning.reset_requested.connect(self._reset_chart_wb)
        self.color_section.fine_tuning.strict_blocked.connect(self._notify_strict_apply_blocked)
        self.tone_section.fine_tuning.estimate_requested.connect(self._diagnose_tonal)
        self.tone_section.fine_tuning.apply_toggled.connect(self._apply_chart_tone)
        self.tone_section.fine_tuning.reset_requested.connect(self._reset_chart_tone)
        self.tone_section.fine_tuning.strict_blocked.connect(self._notify_strict_apply_blocked)
        self.tone_section.tone_model_changed.connect(self._drop_chart_tone)
        self.measurements_table.color_space_changed.connect(self._refresh_measurement_color)
        self.chart_controls.reference_changed.connect(self._reference_changed)
        self.chart_controls.chart_combo.currentIndexChanged.connect(self._clear_chart)
        self.preview_canvas.chart_roi_changed.connect(self._update_chart_regions)
        self.preview_canvas.chart_roi_moving.connect(self._invalidate_chart_measurement)
        self.zoom_bar.zoom_percent_selected.connect(self.preview_canvas.set_zoom_percent)
        self.zoom_bar.fit_requested.connect(self.preview_canvas.fit_to_view)
        self.preview_canvas.zoom_percent_changed.connect(self.zoom_bar.sync_zoom_percent)

        self.input_section.raw_selected.connect(self._on_new_raw_selected)
        self.input_section.recipe_discarded.connect(self._on_recipe_discarded)
        self.input_section.calibration_source_changed.connect(self._drop_chart_wb)
        self.state.preview_requested.connect(self._schedule_preview)
        self.state.status_message.connect(self.statusBar().showMessage)
        self.state.status_message.connect(self._log)
        self.state.params_changed.connect(self._on_params_changed)
        self.state.calibration_updated.connect(self._log_calibration)
        self.state.calibration_updated.connect(self._on_calibration_updated)
        self.state.warning_occurred.connect(self._warning)
        self.state.error_occurred.connect(self._on_error)

    def _save_develop_recipe(self) -> None:
        proposed_path = str(self.state.raw_path.with_suffix(".recipe")) if self.state.raw_path else ""
        path, _ = QFileDialog.getSaveFileName(self, "Guardar receta", proposed_path, "Receta (*.recipe)")
        if not path:
            return
        if not path.lower().endswith(".recipe"):
            path += ".recipe"
        try:
            self.mcp_bridge.controller.save_develop_recipe(path)
        except Exception as exc:
            QMessageBox.warning(self, "No se pudo guardar la receta", str(exc))
            return
        self.state.status_message.emit("Receta guardada: " + path)

    def _load_develop_recipe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Cargar receta", "", "Receta (*.recipe)")
        if not path:
            return
        try:
            result = self.mcp_bridge.controller.audit_develop_recipe(path)["data"]
            lines = []
            for title, block in (("Captura", result["capture"]), ("Calibración", result["calibration"])):
                lines.append(f"{title}: {block['status']}")
                if block.get("reason") == "no_current_manifest":
                    lines.append("  No hay CAL de sesión para comparar.")
                for check in block["checks"]:
                    if check["status"] != "match":
                        left = check.get("reference", check.get("recipe"))
                        right = check.get("actual", check.get("current"))
                        lines.append(f"  {check['field']}: {check['status']}\n    Receta: {left}\n    Actual: {right}")
            lines.append("La identidad de la unidad y la iluminación no están verificadas.")
            if result["current_manifest_sha256"] and not result["current_manifest_validated"]:
                lines.append("El CAL de sesión no está validado o ha cambiado desde su validación.")
            if result["external_reference_not_embedded"]:
                lines.append("La evidencia usa una referencia externa no incluida; los gráficos usarán la referencia del CAL.")
            lines.append("¿Desea asumir las diferencias y cargar la receta para esta imagen?")
            choice = QMessageBox.question(self, "Confirmar carga de receta", "\n".join(lines),
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                          QMessageBox.StandardButton.No)
            if choice != QMessageBox.StandardButton.Yes:
                return
            self.mcp_bridge.controller.load_develop_recipe(path,
                accepted_recipe_sha256=result["recipe_sha256"],
                accepted_capture_sha256=result["capture"]["capture_sha256"],
                accepted_current_manifest_sha256=result["current_manifest_sha256"], accept_deviations=True)
        except Exception as exc:
            QMessageBox.warning(self, "No se pudo cargar la receta", str(exc))

    def _on_recipe_discarded(self) -> None:
        self.mcp_bridge._sync_widgets_from_params()
        self._logged_params = asdict(self.state.params)
        self.state.status_message.emit("La receta anterior se desactivó; vuelva a cargarla para el nuevo RAW.")

    def _on_new_raw_selected(self) -> None:
        self._clear_chart()
        self._has_preview_image = False
        self.zoom_bar.set_low_quality_warning(False)
        self.preview_service.invalidate()
        self._schedule_preview()

    def _invalidate_hfp(self, *_args: object) -> None:
        self._hfp_revision += 1
        if self._hfp_result is not None:
            self._hfp_stale = True
            self.histogram.hfp_button.setText("HFP (obsoleta)")
            self.hfp_canvas.set_sample_text("Vista previa obsoleta\nLa configuración ha cambiado. Genera una nueva High-Fidelity Preview.")

    def _hfp_tab_changed(self, _index: int) -> None:
        active = self.preview_tabs.currentWidget() is self.hfp_tab
        if active and self._hfp_result is not None:
            self.histogram.set_hfp_histogram(self._hfp_result.histogram, select=True)
        elif not active:
            self.histogram.hfp_button.setChecked(False)
        for control in (self.chart_controls.place_button, self.chart_controls.auto_button,
                        self.chart_controls.sample_button, self.chart_controls.measure_button):
            control.setEnabled(not active)

    def _start_hfp(self) -> None:
        if self._hfp_running:
            return
        try:
            request = capture_hfp_request(self.state)
        except ValueError as exc:
            self.state.warning_occurred.emit(str(exc))
            if self.isVisible():
                QMessageBox.warning(self, "High-Fidelity Preview", str(exc))
            return
        if self.preview_tabs.indexOf(self.hfp_tab) < 0:
            self.preview_tabs.insertTab(1, self.hfp_tab, "HFP")
        self.preview_tabs.setCurrentWidget(self.hfp_tab)
        self._hfp_running = True
        self._hfp_error_message = None
        self.chart_controls.hfp_button.setEnabled(False)
        revision = self._hfp_revision
        self.hfp_zoom.set_status_text("Generando High-Fidelity Preview…")
        worker = FunctionWorker(render_hfp, request, self.state.scratch, signals_parent=self)
        worker.signals.finished.connect(lambda result: self._hfp_ready(revision, result))
        worker.signals.error.connect(self._hfp_error)
        self.pool.start(worker)

    def _hfp_ready(self, revision: int, result: object) -> None:
        if self._closed:
            return
        self._hfp_running = False
        self.chart_controls.hfp_button.setEnabled(True)
        self._hfp_result = result
        self._hfp_stale = revision != self._hfp_revision
        self.histogram.hfp_button.setText("HFP (obsoleta)" if self._hfp_stale else "HFP")
        self.histogram.set_hfp_histogram(result.histogram, select=self.preview_tabs.currentWidget() is self.hfp_tab)
        self.hfp_canvas.set_image(result.image)
        meta = result.metadata
        self.hfp_zoom.set_status_text(
            f"Alta calidad: {meta['width']}×{meta['height']} px · {meta['demosaicing']} · "
            f"{meta['precision']} · {meta['working_space']} · pantalla sRGB asumida"
        )
        self.hfp_canvas.set_sample_text(
            "Vista previa obsoleta\nLa configuración ha cambiado. Genera una nueva High-Fidelity Preview."
            if self._hfp_stale else ""
        )
        for warning in meta["warnings"]:
            self.state.warning_occurred.emit(warning)

    def _hfp_error(self, message: str) -> None:
        self._hfp_running = False
        self._hfp_error_message = message.splitlines()[0]
        self.chart_controls.hfp_button.setEnabled(True)
        self.state.error_occurred.emit(message)

    def _sampling_changed(self, active: bool) -> None:
        if not active:
            self._clear_point_samples()

    def _clear_point_samples(self) -> None:
        self._point_samples.clear()
        self.preview_canvas.set_sample_text("")

    def _sample_pixel(self, x: int, y: int) -> None:
        if not self.chart_controls.sample_button.isChecked():
            return
        frame = self.preview_service._cached_frame
        result = self._latest_preview
        if frame is None or result is None or self.preview_service._cached_path != self.state.raw_path:
            self.chart_controls.status.setText("Cargue una preview actualizada para muestrear")
            return
        if not result.calibrated_rgb:
            self.chart_controls.status.setText("Sin perfil calibrado: Lab no disponible")
            return
        if len(self._point_samples) >= 20:
            self.chart_controls.status.setText("Límite de 20 muestras; borre las muestras para continuar")
            return
        region = Region(x, y, x + 1, y + 1)
        patch = PatchRegion("punto", region, region.raw_support(), raw_selection=np.ones((2, 2), dtype=bool))
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        try:
            color = preview_patch_color(result.linear_rgb, patch, calibrated_rgb=True,
                                        color_space="srgb", invalid_mask=invalid)
        except ValueError as exc:
            self.chart_controls.status.setText(f"No se puede medir la muestra: {exc}")
            return
        lab = color["lab"]
        if lab is None:
            self.chart_controls.status.setText("Muestra sin celdas CFA válidas")
            return
        self._point_samples.append(f"{len(self._point_samples) + 1:02d}  {lab[0]:.2f}  {lab[1]:.2f}  {lab[2]:.2f}")
        self.preview_canvas.set_sample_text("Lab D50 · preview\nNº       L*       a*       b*\n" + "\n".join(self._point_samples))

    def _clear_chart(self, *_args: object) -> None:
        self._has_chart_measurements = False
        self._wb_baseline_measurements = None
        self._tone_baseline_points = None
        if self.state.recipe_authorization is None:
            self._drop_chart_wb()
        self._calibration_inputs = None
        self._chart_patches = ()
        self.state.noise_chart_regions = ()
        self.state.noise_chart_capture_sha256 = None
        self.state.invalidate_noise_diagnostics()
        self.measurements_table.clear_measurements()
        self.delta_tab.clear_plot()
        self.oecf_tab.clear_plot()
        self.wb_tab.clear_plot()
        self.lca_tab.clear_plot()
        self.preview_canvas.clear_chart_roi()
        self.histogram.clear_measured_patches()

    def _invalidate_chart_measurement(self) -> None:
        self._has_chart_measurements = False
        self._wb_baseline_measurements = None
        self._tone_baseline_points = None
        if self.state.recipe_authorization is None:
            self._drop_chart_wb()
        self._calibration_inputs = None
        self._chart_patches = ()
        self.state.noise_chart_regions = ()
        self.state.noise_chart_capture_sha256 = None
        self.state.invalidate_noise_diagnostics()
        self.measurements_table.clear_measurements("La ROI ha cambiado; vuelva a medir.")
        self.delta_tab.clear_plot("La ROI ha cambiado; vuelva a medir.")
        self.oecf_tab.clear_plot("La ROI ha cambiado; vuelva a medir.")
        self.wb_tab.clear_plot("La ROI ha cambiado; vuelva a medir.")
        self.histogram.clear_measured_patches()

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

    def _auto_detect_chart(self) -> None:
        preview = self._latest_preview
        if preview is None or self.preview_canvas._image_shape is None:
            self.chart_controls.status.setText("Cargue una preview antes de detectar la carta")
            return
        chart_id = self.chart_controls.chart_combo.currentData()
        if chart_id != "classic":
            self.chart_controls.status.setText("La detección automática requiere ColorChecker Classic.")
            return
        catalog = self.chart_controls.catalog
        chart = next((c for c in catalog.charts if c.id == chart_id), None) if catalog else None
        if chart is None:
            self.chart_controls.status.setText("Seleccione una carta del catálogo")
            return

        self.chart_controls.auto_button.setEnabled(False)
        self.chart_controls.status.setText("Buscando carta ColorChecker…")
        worker = FunctionWorker(
            detect_colour_checker_classic,
            preview.display_rgb_u8,
            chart_id=chart_id,
            signals_parent=self,
        )
        worker.signals.finished.connect(
            lambda candidates: self._on_auto_detect_finished(preview, chart_id, chart.rotation_allowed, candidates)
        )
        worker.signals.error.connect(self._on_auto_detect_error)
        self.pool.start(worker)

    def _on_auto_detect_finished(
        self,
        preview: PreviewResult,
        chart_id: object,
        rotation_allowed: bool,
        candidates: object,
    ) -> None:
        self.chart_controls.auto_button.setEnabled(self.preview_tabs.currentWidget() is not self.hfp_tab)
        if (
            self._latest_preview is not preview
            or self.chart_controls.chart_combo.currentData() != chart_id
            or self.preview_tabs.currentWidget() is self.hfp_tab
        ):
            self.chart_controls.status.setText(
                "La imagen o carta cambió durante la detección; resultado descartado."
            )
            return
        detected = list(candidates) if isinstance(candidates, list) else []
        if not detected:
            message = "No se ha podido encontrar la carta ColorChecker en la imagen."
            self.chart_controls.status.setText(message)
            QMessageBox.information(self, "Carta no encontrada", message)
            return
        if len(detected) != 1:
            self.chart_controls.status.setText(
                f"Se detectaron {len(detected)} cartas. Ajuste el ROI manualmente."
            )
            return
        try:
            self.preview_canvas.place_chart_roi_from_corners(
                detected[0].corners,
                rotation_allowed=rotation_allowed,
            )
        except ValueError as exc:
            self.chart_controls.status.setText(str(exc))
            return
        self._log("Carta ColorChecker Classic detectada automáticamente; revise el ROI antes de medir.")

    def _on_auto_detect_error(self, error: str) -> None:
        self.chart_controls.auto_button.setEnabled(self.preview_tabs.currentWidget() is not self.hfp_tab)
        first_line = error.strip().splitlines()[0] if error.strip() else "Error de detección"
        self.chart_controls.status.setText(f"Error de detección: {first_line}")
        self._warning(f"Error en detección automática de carta: {first_line}")

    def _update_chart_regions(self, bounds: object) -> None:
        self._chart_patches = ()
        self.state.noise_chart_regions = ()
        self.state.noise_chart_capture_sha256 = None
        self.state.invalidate_noise_diagnostics()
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
        if (self.state.inspection is not None and self.preview_service._cached_path == self.state.raw_path
                and self.preview_service._cached_frame is not None
                and self.preview_service._cached_frame.source_sha256 == self.state.inspection.file_sha256):
            self.state.noise_chart_regions = self._chart_patches
            self.state.noise_chart_capture_sha256 = self.state.inspection.file_sha256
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
                    reference = cgats_reference(self.chart_controls.cgats_table, chart_id)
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
        self._noise_neutral_ids = neutral_ids
        self._evaluate_noise_chart(baseline_only=True)
        tone_applied = self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        if self.state.chart_neutral is None and not tone_applied:
            self._wb_baseline_measurements = measurements
        if not tone_applied:
            _, self._tone_baseline_points = graph_data(measurements, reference, neutral_ids)
        override_active = self.state.chart_neutral is not None or tone_applied
        self.delta_tab.show_delta(
            measurements,
            reference,
            comparison_status,
            baseline_measurements=self._wb_baseline_measurements,
            override_active=override_active,
        )
        self.oecf_tab.show_measurement(
            measurements,
            reference,
            neutral_ids,
            comparison_status,
            baseline_points=self._tone_baseline_points,
            applied=tone_applied,
        )
        self.wb_tab.show_measurement(
            measurements,
            reference,
            neutral_ids,
            comparison_status,
            baseline_measurements=self._wb_baseline_measurements,
            applied=self.state.chart_neutral is not None,
        )
        self._calibration_inputs = (measurements, reference, neutral_ids)
        self._has_chart_measurements = True
        patch_samples_list = []
        for p in self._chart_patches:
            reg = p.preview
            vals = result.linear_rgb[reg.y0:reg.y1, reg.x0:reg.x1]
            if p.raw_selection is not None and p.raw_selection.shape == (vals.shape[0] * 2, vals.shape[1] * 2):
                cells = p.raw_selection.reshape(vals.shape[0], 2, vals.shape[1], 2).all(axis=(1, 3))
                sel = vals[cells]
            else:
                sel = vals.reshape(-1, 3)
            if sel.size:
                patch_samples_list.append(sel)
        patch_samples = np.concatenate(patch_samples_list, axis=0) if patch_samples_list else None
        patch_means = [(ident, color["rgb"]) for ident, _, color in measurements if color.get("rgb") is not None]
        self.histogram.set_measured_patches(patch_samples, patch_means)
        self._sync_chart_apply_controls()
        if switch_tab:
            self.preview_tabs.setCurrentWidget(self.measurements_table)
        self._log(f"{len(measurements)} parches medidos; DN y color provisional de preview, sin excluir saturación.")
        detail = "RGB y Lab provisionales de preview" if result.calibrated_rgb else "RGB de cámara provisional; Lab no disponible"
        self.chart_controls.status.setText(f"{len(measurements)} parches medidos; {detail}.")

    def _invalidate_noise_chart(self, value: object) -> None:
        if value is None:
            if self._noise_token is not None:
                self._noise_token.cancel()
            self.state.noise_analysis = None
            self.state.noise_analysis_context = None
            self.state.noise_analysis_error = None
            self.state.noise_analysis_status = "stale"
            self.noise_tab.clear_noise()

    def _evaluate_noise_chart(self, baseline_only: bool = False) -> None:
        from copy import deepcopy

        self._noise_generation += 1
        generation = self._noise_generation
        if self._noise_token is not None:
            self._noise_token.cancel()
        token = self._noise_token = CancellationToken()
        self.state.noise_analysis = None
        self.state.noise_analysis_context = None
        self.state.noise_analysis_error = None
        frame = self.preview_service._cached_frame
        pattern = self.preview_service._cached_pattern
        ids = getattr(self, "_noise_neutral_ids", ())
        if frame is None or pattern is None or not ids or not self._chart_patches:
            message = "Sitúe y mida una carta con secuencia neutral identificada."
            self.state.noise_analysis_status, self.state.noise_analysis_error = "error", message
            self.noise_tab.clear_noise(message)
            return
        try:
            options = None if baseline_only else noise_options_from_parameters(self.state.params)
        except ValueError as exc:
            self.state.noise_analysis_status, self.state.noise_analysis_error = "error", str(exc)
            self.noise_tab.clear_noise(str(exc))
            return
        if not baseline_only and options is None:
            message = "Active la reducción de ruido antes de evaluar la carta."
            self.state.noise_analysis_status, self.state.noise_analysis_error = "error", message
            self.noise_tab.clear_noise(message)
            return
        options = deepcopy(options)
        by_id = {p.patch_id: p for p in self._chart_patches}
        regions = tuple(deepcopy(by_id[i]) for i in ids if i in by_id)
        revision = self.state.noise_revision
        manifest_path = self.state.manifest_path
        recipe_authorization = deepcopy(self.state.recipe_authorization)
        self.state.noise_analysis = None
        self.state.noise_analysis_status = "running"
        self.state.noise_analysis_error = None
        self.state.noise_analysis_context = {
            "capture_sha256": getattr(frame, "source_sha256", None), "manifest_sha256": (
                self.state.calibration.manifest_sha256 if self.state.calibration else None),
            "chart_id": self.chart_controls.chart_combo.currentData(), "neutral_sequence": list(ids),
            "noise_revision": revision, "baseline_only": baseline_only, "options": deepcopy(options),
            "regions": [{"patch_id": p.patch_id, "bounds_raw": [p.raw.x0, p.raw.y0, p.raw.x1, p.raw.y1],
                         "mask_sha256": hashlib.sha256(np.ascontiguousarray(p.raw_selection).tobytes()).hexdigest()
                         if p.raw_selection is not None else None} for p in regions],
        }
        self.noise_tab.clear_noise("Calculando estadísticas CFA de la escala neutral…")

        def evaluate() -> dict:
            try:
                from scientific_raw.noise.chart_evaluation import evaluate_chart_frame
            except ModuleNotFoundError as exc:
                if exc.name == "sensor_noise_core":
                    raise RuntimeError(
                        "Falta sensor-noise-core; instale el paquete local packages/sensor-noise-core "
                        "en el entorno de la aplicación para evaluar ruido."
                    ) from exc
                raise
            return evaluate_chart_frame(frame, pattern, regions, manifest_path, options, cancelled=token.is_cancelled,
                **({"recipe_authorization": recipe_authorization} if recipe_authorization else {}))

        worker = FunctionWorker(evaluate, signals_parent=self)
        def finished(result: dict) -> None:
            if revision != self.state.noise_revision or generation != self._noise_generation or token.is_cancelled():
                return
            self.state.noise_analysis = result
            self.state.noise_analysis_status = "completed"
            self.noise_tab.show_noise(result)

        def failed(error: str) -> None:
            if revision != self.state.noise_revision or generation != self._noise_generation or token.is_cancelled():
                return
            self.state.noise_analysis_status = "error"
            self.state.noise_analysis_error = error.splitlines()[0]
            self.noise_tab.clear_noise(self.state.noise_analysis_error)

        worker.signals.finished.connect(finished)
        worker.signals.error.connect(failed)
        self.pool.start(worker)

    def _refresh_measurement_color(self) -> None:
        if self.measurements_table.table.rowCount():
            self._measure_chart_cfa(switch_tab=False)

    def _reference_changed(self) -> None:
        self._drop_chart_wb()
        self._refresh_measurement_color()

    def _sync_chart_apply_controls(self) -> None:
        is_standard = self.state.params.mode == "standard"
        need_preview = False
        if not is_standard:
            if self.state.chart_neutral is not None:
                self.state.chart_neutral = None
                self.state.chart_wb_evidence = None
                need_preview = True
            if self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None:
                self.state.chart_tone_nodes = None
                self.state.chart_exposure_gain = None
                self.state.chart_tone_evidence = None
                need_preview = True

        wb_applied = self.state.chart_neutral is not None
        tone_applied = self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        has_measurement = (self._has_chart_measurements or self._calibration_inputs is not None
                           or (self.state.recipe_authorization is not None and (wb_applied or tone_applied)))

        self.color_section.fine_tuning.sync_state(
            has_measurement=has_measurement,
            has_candidate=self._wb_candidate is not None or wb_applied,
            is_applied=wb_applied,
            is_standard=is_standard,
        )
        self.tone_section.fine_tuning.sync_state(
            has_measurement=has_measurement,
            has_candidate=self._tone_candidate is not None or tone_applied,
            is_applied=tone_applied,
            is_standard=is_standard,
        )

        if need_preview:
            self.chart_controls.status.setText(
                "Modo estricto: ajustes de carta desactivados (candidatos conservados)."
            )
            self.state.preview_requested.emit()
        self.wb_tab.set_applied(wb_applied)
        self.oecf_tab.set_applied(tone_applied)

    def _notify_strict_apply_blocked(self) -> None:
        msg = "Modo «strict» activo: cambie Modo a «calibrated» en 1. Entrada y Calibración para aplicar."
        self.chart_controls.status.setText(msg)
        self.statusBar().showMessage(msg)
        self._warning(msg)

    def _drop_chart_wb(self) -> None:
        self._drop_chart_tone()
        had_applied = self.state.chart_neutral is not None
        self._wb_candidate = None
        self._wb_evidence = None
        self._wb_baseline_measurements = None
        self.state.chart_neutral = None
        self.state.chart_wb_evidence = None
        self._sync_chart_apply_controls()
        self.wb_tab.clear_plot()
        if had_applied:
            self.state.preview_requested.emit()

    def _reset_chart_wb(self) -> None:
        had_applied = self.state.chart_neutral is not None
        self._drop_chart_wb()
        if not had_applied and self._has_chart_measurements and self._latest_preview is not None:
            self._measure_chart_cfa(switch_tab=False)

    def _apply_chart_wb(self, checked: bool) -> None:
        if checked and (self._wb_candidate is None or self._wb_evidence is None or self.state.params.mode != "standard"):
            self._sync_chart_apply_controls()
            self.chart_controls.status.setText("El WB de carta requiere un candidato y modo calibrated")
            return
        self._drop_chart_tone()
        self.state.chart_neutral = self._wb_candidate if checked else None
        self.state.chart_wb_evidence = self._wb_evidence if checked else None
        self._sync_chart_apply_controls()
        self.state.preview_requested.emit()

    def _drop_chart_tone(self) -> None:
        had_applied = self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        self._tone_candidate = None
        self._tone_evidence = None
        self._tone_baseline_points = None
        self.state.chart_tone_nodes = None
        self.state.chart_exposure_gain = None
        self.state.chart_tone_evidence = None
        self._sync_chart_apply_controls()
        self.oecf_tab.clear_plot()
        if had_applied:
            self.state.preview_requested.emit()

    def _reset_chart_tone(self) -> None:
        had_applied = self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        self._drop_chart_tone()
        if not had_applied and self._has_chart_measurements and self._latest_preview is not None:
            self._measure_chart_cfa(switch_tab=False)

    def _apply_chart_tone(self, checked: bool) -> None:
        if checked and (self._tone_candidate is None or self._tone_evidence is None or self.state.params.mode != "standard"):
            self._sync_chart_apply_controls()
            self.chart_controls.status.setText("La curva o ganancia tonal requiere un candidato y modo calibrated")
            return
        if not checked:
            self.state.chart_tone_nodes = None
            self.state.chart_exposure_gain = None
            self.state.chart_tone_evidence = None
        elif isinstance(self._tone_candidate, ExposureDiagnostic):
            self.state.chart_tone_nodes = None
            self.state.chart_exposure_gain = float(self._tone_candidate.gain)
            self.state.chart_tone_evidence = self._tone_evidence
        else:
            self.state.chart_exposure_gain = None
            self.state.chart_tone_nodes = (self._tone_candidate.input_y, self._tone_candidate.output_y)
            self.state.chart_tone_evidence = self._tone_evidence
        self._sync_chart_apply_controls()
        self.state.preview_requested.emit()

    def _diagnose_tonal(self) -> None:
        if self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None:
            self.chart_controls.status.setText("Desactive el ajuste tonal y vuelva a medir antes de recalcularlo")
            return
        if self._calibration_inputs is None:
            if self._has_chart_measurements and self._latest_preview is None and self.state.raw_path is not None:
                self.chart_controls.status.setText("Actualizando preview; espere a que termine antes de diagnosticar")
            else:
                self.chart_controls.status.setText("Primero mida la carta con perfil y referencia compatibles")
            return
        measurements, reference, sequence = self._calibration_inputs
        if reference is None or not sequence:
            self.chart_controls.status.setText("Diagnóstico tonal no disponible: falta referencia o secuencia neutral")
            return
        tone_model = self.tone_section.tone_model_combo.currentData() or "pchip"
        frame = self.preview_service._cached_frame
        insp = self.preview_service._cached_insp
        pattern = self.preview_service._cached_pattern
        curve = None
        points: list[dict] = []
        fit = None
        fallback_reason: str | None = None
        try:
            if self.state.params.exposure_ev != 0:
                raise ValueError("ajuste la exposición de preview a 0 EV antes de calcular la curva")
            if frame is None or insp is None or pattern is None or frame.sensor.black_level_per_plane is None or frame.sensor.white_level_per_plane is None:
                raise ValueError("faltan niveles RAW por plano")
            manifest, _, profile, _ = _resolve_profile_inputs(
                self.state.manifest_path,
                self.state.profile_path,
                sensor=frame.sensor,
                mode="standard",
            )
            if profile is None:
                raise ValueError("falta perfil de cámara")
            active_neutral = self.state.chart_neutral
            if active_neutral is None:
                active_neutral = _resolve_wb_neutral(
                    self.state.params.wb_mode,
                    manifest=manifest,
                    profile=profile,
                    camera_whitebalance=insp.camera_whitebalance,
                )
            if active_neutral is None:
                active_neutral = profile.effective_camera_neutral
            if active_neutral is None:
                raise ValueError("falta neutral efectivo explícito")

            masks = frame.buffer.masks
            invalid = masks.invalid if masks is not None else None
            saturated = masks.saturated if masks is not None else None
            fit, curve, points, used, rejected, curve_error = estimate_chart_tone(
                frame.buffer.data,
                pattern,
                self._chart_patches,
                sequence,
                reference,
                profile,
                active_neutral,
                frame.sensor.black_level_per_plane,
                frame.sensor.white_level_per_plane,
                already_linear=True,
                invalid_mask=invalid,
                saturated_mask=saturated,
            )
            if tone_model == "scalar_gain":
                curve = None
            message = (
                f"Diagnóstico tonal (CFA float64, L* cauchy): ganancia {fit.gain:.6g}; "
                f"RMSE Y {fit.rmse_before:.6g} → {fit.rmse_after:.6g}; "
                f"{len(used)} parches utilizados, {len(rejected)} excluidos. "
                "No aplicada; saturación excluida y revelado final sin verificar."
            )
            apply_hint = (
                "active «Aplicar Tonal» en modo calibrated."
                if self.state.params.mode == "standard"
                else "cambie Modo a «calibrated» en 1. Entrada y Calibración para poder aplicar."
            )
            if tone_model == "scalar_gain":
                evidence = self._chart_evidence(list(used))
                evidence["model"] = "scalar_gain"
                evidence["gain_method"] = "perceptual_l_star_cauchy"
                evidence["loss"] = "cauchy"
                evidence["f_scale"] = 1.0
                evidence["gain"] = float(fit.gain)
                evidence["wb_mode"] = self.state.params.wb_mode
                evidence["camera_neutral_override"] = (
                    list(self.state.chart_neutral) if self.state.chart_neutral else None
                )
                evidence["excluded"] = rejected
                evidence["radiometry_domain"] = "float64_cfa_dcp"
                self._tone_candidate = fit
                self._tone_evidence = evidence
                self._sync_chart_apply_controls()
                message += (
                    f" Modelo seleccionado: ganancia escalar ({fit.gain:.6g}×); "
                    f"{apply_hint} RAW lineal supuesto y demosaicing final no verificados."
                )
            elif curve is not None:
                evidence = self._chart_evidence(list(used))
                evidence["model"] = "pchip"
                evidence["nodes"] = [list(curve.input_y), list(curve.output_y)]
                evidence["extrapolation"] = "proportional_endpoints"
                evidence["wb_mode"] = self.state.params.wb_mode
                evidence["camera_neutral_override"] = (
                    list(self.state.chart_neutral) if self.state.chart_neutral else None
                )
                evidence["excluded"] = rejected
                evidence["radiometry_domain"] = "float64_cfa_dcp"
                self._tone_candidate = curve
                self._tone_evidence = evidence
                self._sync_chart_apply_controls()
                message += (
                    f" Curva candidata: {len(curve.input_y)} niveles, intervalo medido "
                    f"[{curve.input_y[0]:.6g}, {curve.input_y[-1]:.6g}]; extrapolación proporcional explícita; "
                    f"{apply_hint} RAW lineal supuesto y demosaicing final no verificados."
                )
            else:
                message += f" Curva candidata no disponible: {curve_error}."
        except (OSError, ValueError, KeyError, ScientificRawError) as exc:
            fallback_reason = str(exc)

        if fit is None:
            _, points = graph_data(measurements, reference, sequence)
            try:
                fit = fit_perceptual_exposure([p["measured_y"] for p in points], [p["reference_y"] for p in points])
            except ValueError as exc:
                detail = fallback_reason or str(exc)
                self.chart_controls.status.setText(f"Diagnóstico tonal no disponible: {detail}")
                return
            message = (
                f"Diagnóstico tonal provisional: ganancia {fit.gain:.6g}; RMSE Y {fit.rmse_before:.6g} → "
                f"{fit.rmse_after:.6g}; {fit.count} parches. No aplicada; saturación y revelado final sin verificar. "
                f"Curva candidata no disponible: {fallback_reason}."
            )

        if self._tone_baseline_points is None:
            self._tone_baseline_points = points
        de_impact = predict_tone_delta_e_impact(
            measurements,
            reference,
            curve=curve,
            gain=fit.gain,
        )
        if de_impact is not None and de_impact.get("worsens_global"):
            pred_val = de_impact["mean_curve"] if de_impact.get("mean_curve") is not None else de_impact["mean_gain"]
            message += (
                f" No recomendado: empeora el ΔE00 global predicho "
                f"({de_impact['mean_before']:.3f} → {pred_val:.3f} en {de_impact['count']} parches)."
            )
        tone_data = tone_calibration_plot_data(
            points,
            fit,
            curve=curve,
            delta_e_impact=de_impact,
        )
        self.oecf_tab.show_diagnosis(
            tone_data,
            message,
            applied=(self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None),
        )
        self.preview_tabs.setCurrentWidget(self.oecf_tab)

    def _diagnose_wb(self) -> None:
        if self.state.chart_neutral is not None:
            self.chart_controls.status.setText("Desactive el WB candidato y vuelva a medir antes de recalcularlo")
            return
        if self._calibration_inputs is None:
            if self._has_chart_measurements and self._latest_preview is None and self.state.raw_path is not None:
                self.chart_controls.status.setText("Actualizando preview; espere a que termine antes de diagnosticar")
            else:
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
        candidate = None
        used = None
        initial = None
        wb_de_impact = None
        try:
            if self.state.params.exposure_ev != 0:
                raise ValueError("ajuste la exposición de preview a 0 EV antes de calcular WB")
            frame = self.preview_service._cached_frame
            insp = self.preview_service._cached_insp
            pattern = self.preview_service._cached_pattern
            if frame is None or insp is None or pattern is None or frame.sensor.black_level_per_plane is None or frame.sensor.white_level_per_plane is None:
                raise ValueError("faltan RAW, fase o niveles por plano")
            manifest, _, profile, _ = _resolve_profile_inputs(self.state.manifest_path, self.state.profile_path,
                                                               sensor=frame.sensor, mode="standard")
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
            wb_de_impact = predict_wb_delta_e_impact(
                frame.buffer.data,
                pattern,
                self._chart_patches,
                reference,
                profile,
                initial,
                candidate.neutral,
                frame.sensor.black_level_per_plane,
                frame.sensor.white_level_per_plane,
                already_linear=True,
                invalid_mask=invalid,
                saturated_mask=saturated,
            )
            evidence = self._chart_evidence(list(used))
            evidence["neutral"] = list(candidate.neutral)
            evidence["initial_neutral"] = list(initial)
            evidence["excluded"] = rejected
            evidence["ratio_bounds"] = [list(lower), list(upper)]
            evidence["weight_policy"] = "luminance_taper_y_lt_0.18_min_0.1"
            evidence["loss"] = "soft_l1"
            evidence["f_scale"] = 1.0
            if candidate.weights is not None:
                evidence["weights"] = {
                    ident: float(w) for ident, w in zip(used, candidate.weights, strict=True)
                }
            self._wb_candidate = candidate.neutral
            self._wb_evidence = evidence
            self._sync_chart_apply_controls()
            apply_hint = (
                "active «Aplicar WB» para aplicar en modo calibrated."
                if self.state.params.mode == "standard"
                else "cambie Modo a «calibrated» en 1. Entrada y Calibración para poder aplicar."
            )
            summary += (f"Neutral candidato {candidate.neutral}; {len(used)} parches utilizados, "
                        f"{len(rejected)} excluidos; límites de búsqueda 0,1×–10× el neutral inicial; "
                        "pérdida robusta soft_l1 y ponderación atenuada en sombras (Y<0,18). "
                        f"Asume RAW lineal y negro escalar, sin verificar; {apply_hint} No validado con demosaicing final.")
            if wb_de_impact is not None and wb_de_impact.get("worsens_global"):
                summary += (
                    f" No recomendado: ΔE00 global {wb_de_impact['mean_before']:.3f} → {wb_de_impact['mean_after']:.3f} "
                    f"(máx. {wb_de_impact['max_before']:.3f} → {wb_de_impact['max_after']:.3f} en {wb_de_impact['count']} parches)."
                )
        except (ScientificRawError, OSError, ValueError, TypeError, np.linalg.LinAlgError) as exc:
            candidate = None
            used = None
            wb_de_impact = None
            summary += f"Candidato WB no disponible: {exc}. No aplicado."
        if self._wb_baseline_measurements is None:
            self._wb_baseline_measurements = measurements
        wb_data = wb_calibration_plot_data(
            measurements,
            reference,
            sequence,
            used_ids=used,
            initial_neutral=tuple(float(v) for v in initial) if initial is not None else None,
            candidate=candidate,
            delta_e_impact=wb_de_impact,
        )
        self.wb_tab.show_diagnosis(
            wb_data, summary, applied=self.state.chart_neutral is not None
        )
        self.preview_tabs.setCurrentWidget(self.wb_tab)

    def _chart_evidence(self, patch_ids: list[str]) -> dict:
        frame = self.preview_service._cached_frame
        if frame is None or frame.source_sha256 is None:
            raise ValueError("falta el hash de la captura")
        _, manifest_hash, profile, _ = _resolve_profile_inputs(self.state.manifest_path, self.state.profile_path,
                                                               sensor=frame.sensor, mode="standard")
        if profile is None or profile.profile_sha256 is None:
            raise ValueError("falta el hash del perfil")
        wanted = set(patch_ids)
        return {"capture_sha256": frame.source_sha256, "manifest_sha256": manifest_hash,
                "profile_sha256": profile.profile_sha256,
                "reference_sha256": self.chart_controls.cgats_table.sha256 if self.chart_controls.cgats_table else manifest_hash,
                "catalog_sha256": self.chart_controls.catalog.sha256 if self.chart_controls.catalog else None,
                "chart_id": self.chart_controls.chart_combo.currentData(),
                "reference_mapping": "numeric_order_or_classic_coordinate",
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

    def _schedule_preview(self) -> None:
        self._clear_point_samples()
        self._calibration_inputs = None
        self._preview_generation += 1
        self._latest_preview = None
        if self._has_chart_measurements and self._chart_patches and self.state.raw_path is not None:
            self.measurements_table.clear_measurements("Actualizando preview; remedición pendiente...")
        else:
            msg = "La configuración ha cambiado; vuelva a medir."
            self.measurements_table.clear_measurements(msg)
            self.delta_tab.clear_plot(msg)
            self.oecf_tab.clear_plot(msg, drop_diagnosis=True)
            self.wb_tab.clear_plot(msg, drop_diagnosis=True)
        if self.state.raw_path is not None:
            self.statusBar().showMessage("Actualizando vista previa…")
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
            render_stored_preview,
            self.preview_service,
            self.state.scratch,
            raw_path,
            manifest_path=self.state.manifest_path,
            profile_path=self.state.profile_path,
            **({"recipe_authorization": self.state.recipe_authorization} if self.state.recipe_authorization else {}),
            wb_mode=p.wb_mode,
            exposure_ev=p.exposure_ev,
            camera_neutral_override=self.state.chart_neutral,
            chart_tone_nodes=self.state.chart_tone_nodes,
            chart_exposure_gain=self.state.chart_exposure_gain,
            lca_enabled=p.lca_enabled,
            signals_parent=self,
        )
        worker.signals.finished.connect(lambda res: self._on_preview_ready(gen, res))
        worker.signals.error.connect(self.state.error_occurred.emit)
        self.pool.start(worker)

    def _on_preview_ready(self, generation: int, result: PreviewResult) -> None:
        if generation != self._preview_generation:
            return
        self._latest_preview = result
        self.lca_tab.show_diagnostics(result.lca_diagnostics)
        reset_zoom = not self._has_preview_image
        self._has_preview_image = True
        self.preview_canvas.set_image(result.display_rgb_u8, reset_zoom=reset_zoom)
        self.histogram.update_from_rgb(
            result.linear_rgb,
            below_zero_fraction=result.below_zero_fraction,
            above_one_fraction=result.above_one_fraction,
            xyz_d50=result.xyz_d50,
        )
        h, w = result.display_rgb_u8.shape[:2]
        lca = result.lca_diagnostics
        if lca is None:
            lca_label = "LCA desactivada"
        elif lca.get("applied"):
            lca_label = "LCA aplicada"
            if lca.get("status") == "CORRECTION_APPLIED_LOCAL_EVIDENCE":
                lca_label += " (evidencia local)"
        else:
            lca_label = f"LCA no aplicada ({lca.get('status', 'sin diagnóstico')})"
        self._log(f"Vista previa completada: {w}×{h} px; "
                  f"fracción < 0: {result.below_zero_fraction:.6g}, "
                  f"fracción > 1: {result.above_one_fraction:.6g}; {lca_label}")
        self.zoom_bar.set_status_text(f"Preview rápida (superpixel): {w}×{h} px · {lca_label}")
        self.zoom_bar.set_low_quality_warning(True)
        self.statusBar().showMessage(f"Vista previa actualizada: {lca_label}.")
        if self._has_chart_measurements and self._chart_patches:
            self._measure_chart_cfa(switch_tab=False)

    def _on_agent_tool_started(self, tool_name: str, stage: str) -> None:
        key = (tool_name, stage)
        self._active_agent_tools[key] = self._active_agent_tools.get(key, 0) + 1
        self._record_agent_tool("Iniciada", tool_name, stage)

    def _on_agent_tool_finished(self, tool_name: str, stage: str, succeeded: bool) -> None:
        key = (tool_name, stage)
        count = self._active_agent_tools.get(key, 0)
        if count > 1:
            self._active_agent_tools[key] = count - 1
        else:
            self._active_agent_tools.pop(key, None)
        self._record_agent_tool("Finalizada" if succeeded else "Fallida", tool_name, stage)

    def _record_agent_tool(self, status: str, tool_name: str, stage: str) -> None:
        active = [
            f"{name} ({task_stage})" + (f" ×{count}" if count > 1 else "")
            for (name, task_stage), count in self._active_agent_tools.items()
        ]
        self.agent_current_label.setText("Tareas activas: " + (", ".join(active) or "ninguna"))
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.agent_history_view.appendPlainText(f"[{timestamp}] {status}: {tool_name} ({stage})")

    def _on_toggle_mcp_server(self, enabled: bool) -> None:
        if enabled:
            try:
                self.mcp_bridge.start_server()
            except Exception as exc:  # noqa: BLE001
                self._log(f"[MCP Error] No se pudo iniciar el servidor MCP: {exc}")
                self.mcp_toggle_action.blockSignals(True)
                self.mcp_toggle_action.setChecked(False)
                self.mcp_toggle_action.blockSignals(False)
        else:
            self.mcp_bridge.stop_server()

    def _on_mcp_state_changed(self, running: bool, url: str) -> None:
        self.mcp_status_label.setText(f"MCP: Activo ({url})" if running else "MCP: Inactivo")

    def _on_mcp_agent_activity(self, tool_name: str) -> None:
        if self.mcp_bridge.is_running:
            self.mcp_status_label.setText(
                f"MCP: Activo ({self.mcp_bridge.http_url}) · Última acción: {tool_name}"
            )

    def _open_knowledge_auth_dialog(self) -> None:
        dlg = KnowledgeAuthDialog(self.auth_manager, parent=self)
        dlg.exec()
        self._apply_kb_auth_snapshot(self.auth_manager.get_snapshot())

    def _logout_knowledge_db(self) -> None:
        snap = self.auth_manager.logout(clear_persisted=True)
        self._apply_kb_auth_snapshot(snap)
        self._log("[Knowledge DB] Sesión cerrada.")

    def _on_knowledge_auth_event(self, snap: KnowledgeAuthSnapshot) -> None:
        self._kb_auth_changed_signal.emit(snap)

    def _apply_kb_auth_snapshot(self, snap: KnowledgeAuthSnapshot) -> None:
        if snap.authenticated:
            self.kb_status_label.setText(f"KB: {snap.username} ({snap.default_channel})")
            self.kb_status_label.setToolTip(
                f"Servidor: {snap.server_url}\n"
                f"Rol: {snap.role} | Visibilidades: {', '.join(snap.allowed_visibilities)}\n"
                f"Expira: {snap.effective_expires_at_utc or 'sin límite'}"
            )
            self.kb_logout_action.setEnabled(True)
        elif snap.status == "expired":
            self.kb_status_label.setText("KB: Sesión caducada")
            self.kb_status_label.setToolTip(
                snap.expired_reason or "El token ha caducado; vuelve a autenticarte."
            )
            self.kb_logout_action.setEnabled(True)
        else:
            self.kb_status_label.setText("KB: No autenticado")
            self.kb_status_label.setToolTip(
                "Inicia sesión desde Agente IA (MCP) -> Autenticación Knowledge DB..."
            )
            self.kb_logout_action.setEnabled(False)

    def _copy_mcp_client_config(self) -> None:
        snippets = self.mcp_bridge.config.build_client_config_snippets(
            python_executable=sys.executable
        )
        text = json.dumps(snippets, indent=2, ensure_ascii=False)
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self._log(f"[MCP] Configuración de cliente copiada al portapapeles:\n{text}")

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._closed = True
        self._preview_timer.stop()
        self.auth_manager.remove_listener(self._kb_auth_listener)
        self.mcp_bridge.stop_server()
        self.pool.waitForDone(2000)
        self._latest_preview = None
        self._hfp_result = None
        self.hfp_canvas.clear_image()
        self.histogram._last_rgb = None
        self.histogram._last_xyz_d50 = None
        self.preview_canvas.clear_image()
        self.state.scratch.close()
        super().closeEvent(event)

    def _scratch_preferences(self) -> None:
        from pathlib import Path
        from scientific_raw.scratch import ScratchSession, configured_directory, save_directory, validate_directory

        dialog = QDialog(self)
        dialog.setWindowTitle("Opciones")
        layout = QFormLayout(dialog)
        row = QHBoxLayout()
        directory_edit = QLineEdit(str(configured_directory()))
        browse = QPushButton("Examinar…")
        row.addWidget(directory_edit)
        row.addWidget(browse)
        layout.addRow("Directorio temporal:", row)
        info_label = QLabel("Los archivos de trabajo se guardan en subcarpetas propias de la aplicación.")
        info_label.setWordWrap(True)
        layout.addRow(info_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        layout.addRow(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        def choose_directory() -> None:
            selected = QFileDialog.getExistingDirectory(dialog, "Directorio temporal", directory_edit.text())
            if selected:
                directory_edit.setText(selected)
        browse.clicked.connect(choose_directory)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = directory_edit.text().strip()
        try:
            if not selected:
                raise ValueError("Seleccione un directorio temporal")
            if self.state.scratch.status()["active_jobs"]:
                raise ValueError("Espere a que terminen los trabajos antes de cambiar el directorio")
            info = validate_directory(Path(selected))
            old_scratch = self.state.scratch
            old_scratch.retire_for_reconfiguration()
            self.state.scratch = ScratchSession()
            save_directory(Path(selected))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Directorio temporal", str(exc))
            return
        self.statusBar().showMessage(f"Directorio temporal: {info['directory']} · libre: {info['free_bytes']} bytes")

    def _on_error(self, message: str) -> None:
        if self._closed:
            return
        self._warning(f"Error: {message}")
        first_line = message.strip().splitlines()[0] if message.strip() else "Error desconocido"
        self.statusBar().showMessage(f"Error: {first_line}")
        if self.isVisible():
            QMessageBox.critical(self, "Error en Scientific RAW", first_line)
