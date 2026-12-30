"""Main window for Scientific RAW GUI (1/4 left accordion, 3/4 right preview)."""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QDragEnterEvent,
    QDropEvent,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.auth import KnowledgeAuthManager, KnowledgeAuthSnapshot
from scientific_raw.calibration import CalibrationResolution
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.core.output_guard import RAW_EXTENSIONS
from scientific_raw.detail.loupe import build_loupe_base, loupe_request_from_state
from scientific_raw.detail.render import export_analysis, export_paths
from scientific_raw.detail.service import request_from_state, run_detail_analysis
from scientific_raw.detail.sharpen import SharpenSettings
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.execution.device import (
    COMPUTE_DEVICES,
    compute_device,
    device_report,
    set_preferred_device,
)
from scientific_raw.execution.tasks import (
    CHART_MEASURE,
    CHART_TONE,
    CHART_WB,
    EXPORT,
    PREVIEW,
    TaskFinalStatus,
)
from scientific_raw.gui import agent_texts, window_settings
from scientific_raw.gui.agent_highlighter import (
    AGENT_HIGHLIGHT_QSS,
    AgentUiHighlighter,
    register_workbench_elements,
)
from scientific_raw.gui.hfp_service import capture_hfp_request, render_hfp_with_fallback
from scientific_raw.gui.knowledge_auth_dialog import KnowledgeAuthDialog
from scientific_raw.gui.preview_service import PreviewResult, PreviewService, render_stored_preview
from scientific_raw.gui.sections import (
    ColorWbSection,
    DemosaicingSection,
    ExportOutputSection,
    InputCalibrationSection,
    NoiseSection,
    OpticsSection,
    PrecisionExecSection,
    SharpnessSection,
    ToneSection,
)
from scientific_raw.gui.state import (
    GuiSessionState,
    lca_active,
    lca_options_from_parameters,
    lens_options_from_parameters,
    noise_options_from_parameters,
)
from scientific_raw.gui.widgets import (
    AccordionContainer,
    AccordionSection,
    HistogramWidget,
    PreviewCanvas,
    ZoomBar,
)
from scientific_raw.gui.widgets.analysis_tabs import DeltaETab, LcaTab, NoiseTab, OecfTab, WbTab
from scientific_raw.gui.widgets.chart_controls import ChartControls
from scientific_raw.gui.widgets.detail_tab import DetailTab
from scientific_raw.gui.widgets.loupe_dialog import LoupeDialog
from scientific_raw.gui.widgets.measurements_table import MeasurementsTable
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import (
    LANGUAGE_LABELS,
    SUPPORTED_LANGS,
    bind_ui_id,
    get_translation_manager,
    tr_ui,
)
from scientific_raw.mcp.qt_bridge import GuiMcpBridge
from scientific_raw.mcp.schemas import McpServerConfig
from scientific_raw.measurement.catalog import neutral_patch_ids
from scientific_raw.measurement.chart_detection import detect_colour_checker_classic
from scientific_raw.measurement.chart_geometry import (
    PatchRegion,
    footprint_needs_transpose,
    oriented_aspect_ratio,
    rotated_chart_regions,
)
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
from scientific_raw.noise.source_status import cal_noise_block, noise_source_status
from scientific_raw.optics.source_status import lens_source_status
from scientific_raw.provenance.develop_recipe import has_cal
from scientific_raw.workflows.pipeline import _resolve_profile_inputs, _resolve_wb_neutral

_CTX = "MainWindow"


class ScientificRawMainWindow(QMainWindow):
    """Desktop workbench for Scientific RAW inspection, preview, and export."""

    _kb_auth_changed_signal = Signal(object)
    _batch_progress_signal = Signal(object)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        mcp_config: McpServerConfig | None = None,
        start_mcp: bool = False,
        auth_manager: KnowledgeAuthManager | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr_ui(_CTX, "window.title", "Scientific RAW — Workbench"))
        self.resize(1360, 860)

        self.state = GuiSessionState(self)
        from scientific_raw.gui.task_dialog import TaskDialog

        self._task_dialog = TaskDialog(self)
        self._task_progress_timer = QTimer(self)
        self._task_progress_timer.setInterval(100)
        self._task_progress_timer.timeout.connect(self._refresh_task_progress)
        # A short task (most previews) must not flash a modal dialog over the controls.
        self._task_dialog_delay = QTimer(self)
        self._task_dialog_delay.setSingleShot(True)
        self._task_dialog_delay.setInterval(500)
        self._task_dialog_delay.timeout.connect(self._open_task_dialog)
        self.pool = QThreadPool.globalInstance()
        self.preview_service = PreviewService()
        self._closed = False
        self._preview_generation = 0
        self._preview_deferred = False
        self._hfp_revision = 0
        self._hfp_running = False
        self._hfp_result = None
        self._hfp_stale = False
        self._hfp_error_message = None
        self._hfp_diagnostic = None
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
        self._chart_geometry_hold = False
        self._chart_patches = ()
        self._chart_orientation = 0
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
        self.detail_tab = DetailTab()
        self._detail_token: CancellationToken | None = None
        self.loupe_dialog: LoupeDialog | None = None
        self._loupe_token: CancellationToken | None = None
        self.preview_tabs.addTab(image_tab, tr_ui(_CTX, "tab.preview", "Preview"))
        self.hfp_tab = QWidget()
        hfp_layout = QVBoxLayout(self.hfp_tab)
        hfp_layout.setContentsMargins(0, 0, 0, 0)
        self.hfp_canvas = PreviewCanvas(enable_menu=False)
        self.hfp_zoom = ZoomBar()
        self.hfp_zoom.set_low_quality_warning(False)
        hfp_layout.addWidget(self.hfp_canvas, 1)
        hfp_layout.addWidget(self.hfp_zoom)
        self.preview_tabs.addTab(
            self.measurements_table, tr_ui(_CTX, "tab.measurements", "Measurements")
        )
        self.preview_tabs.addTab(self.delta_tab, tr_ui(_CTX, "tab.delta_e", "Delta-E"))
        self.preview_tabs.addTab(self.oecf_tab, tr_ui(_CTX, "tab.oecf", "OECF"))
        self.preview_tabs.addTab(self.wb_tab, tr_ui(_CTX, "tab.wb", "WB"))
        self.preview_tabs.addTab(self.lca_tab, tr_ui(_CTX, "tab.lca", "LCA"))
        self.preview_tabs.addTab(self.noise_tab, tr_ui(_CTX, "tab.noise", "Noise"))
        self.preview_tabs.addTab(self.detail_tab, tr_ui(_CTX, "tab.detail", "Detail"))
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
        from scientific_raw.scratch import consume_fallback_warning, recover_abandoned_sessions

        try:
            for failure in recover_abandoned_sessions():
                self._warning(
                    tr_ui(
                        _CTX,
                        "scratch.cleanup_failed",
                        "Could not clean up a temporary session: {failure}",
                    ).format(failure=failure)
                )
            fallback_warning = consume_fallback_warning()
            if fallback_warning is not None:
                self._warning(
                    tr_ui(
                        _CTX,
                        "scratch.unavailable",
                        "Temporary directory unavailable: {exc}",
                    ).format(exc=fallback_warning)
                )
        except (OSError, ValueError) as exc:
            self._warning(
                tr_ui(
                    _CTX,
                    "scratch.unavailable",
                    "Temporary directory unavailable: {exc}",
                ).format(exc=exc)
            )
        self.options_menu = self.menuBar().addMenu(tr_ui(_CTX, "menu.options", "Options"))
        bind_ui_id(self.options_menu, "menu.options")
        self.preferences_action = self.options_menu.addAction(
            tr_ui(_CTX, "menu.options.preferences", "Preferences…")
        )
        bind_ui_id(self.preferences_action, "menu.options.preferences")
        self.preferences_action.triggered.connect(self._scratch_preferences)
        self._build_compute_menu()

        self.tools_menu = self.menuBar().addMenu(tr_ui(_CTX, "menu.tools", "Tools"))
        bind_ui_id(self.tools_menu, "menu.tools")
        self.batch_action = self.tools_menu.addAction(
            tr_ui(_CTX, "menu.tools.batch", "Batch Processing...")
        )
        bind_ui_id(self.batch_action, "menu.tools.batch")
        self.batch_action.triggered.connect(self._open_batch_dialog)

        self._build_mcp_agent_plane(
            splitter=splitter,
            mcp_config=mcp_config,
            start_mcp=start_mcp,
            auth_manager=auth_manager,
        )
        self._build_file_menu()
        self._logged_params = asdict(self.state.params)
        self._logged_preview_backend: str | None = None
        self._connect_signals()
        self._accept_dropped_raw_files()
        self._sync_chart_apply_controls()
        self.statusBar().showMessage(
            tr_ui(_CTX, "status.ready", "Ready. Load a RAW file to begin.")
        )
        self._log("Session started. Initial parameters: " + repr(self._logged_params))
        self._log_compute_device()
        geometry = window_settings.load(window_settings.GEOMETRY_KEY)
        if geometry:
            self.restoreGeometry(geometry)

    def _build_file_menu(self) -> None:
        self.file_menu = QMenu(tr_ui(_CTX, "menu.file", "File"), self)
        bind_ui_id(self.file_menu, "menu.file")
        self.menuBar().insertMenu(self.menuBar().actions()[0], self.file_menu)

        self.open_raw_action = self.file_menu.addAction(
            tr_ui(_CTX, "menu.file.open_raw", "Open RAW…")
        )
        bind_ui_id(self.open_raw_action, "menu.file.open_raw")
        self.open_raw_action.setShortcut(QKeySequence("Ctrl+O"))
        self.open_raw_action.triggered.connect(lambda: self.input_section.raw_btn.click())

        self.recent_menu = self.file_menu.addMenu(
            tr_ui(_CTX, "menu.file.recent", "Recent RAW files")
        )
        bind_ui_id(self.recent_menu, "menu.file.recent")
        self.file_menu.aboutToShow.connect(self._fill_recent_menu)
        self._fill_recent_menu()

        self.file_menu.addSeparator()
        self.load_recipe_action = self.file_menu.addAction(
            tr_ui(_CTX, "menu.file.load_recipe", "Load recipe…")
        )
        bind_ui_id(self.load_recipe_action, "menu.file.load_recipe")
        self.load_recipe_action.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.load_recipe_action.triggered.connect(
            lambda: self.chart_controls.load_recipe_button.click()
        )
        self.save_recipe_action = self.file_menu.addAction(
            tr_ui(_CTX, "menu.file.save_recipe", "Save recipe…")
        )
        bind_ui_id(self.save_recipe_action, "menu.file.save_recipe")
        self.save_recipe_action.setShortcut(QKeySequence("Ctrl+S"))
        self.save_recipe_action.triggered.connect(
            lambda: self.chart_controls.save_recipe_button.click()
        )
        self.export_action = self.file_menu.addAction(
            tr_ui(_CTX, "menu.file.export", "Process and Export…")
        )
        bind_ui_id(self.export_action, "menu.file.export")
        self.export_action.setShortcut(QKeySequence("Ctrl+E"))
        self.export_action.triggered.connect(lambda: self.export_section.export_btn.click())

        self.file_menu.addSeparator()
        self.quit_action = self.file_menu.addAction(tr_ui(_CTX, "menu.file.quit", "Quit"))
        bind_ui_id(self.quit_action, "menu.file.quit")
        self.quit_action.setShortcut(QKeySequence("Ctrl+Q"))
        self.quit_action.triggered.connect(self.close)

        self.batch_action.setShortcut(QKeySequence("Ctrl+B"))
        self.preferences_action.setShortcut(QKeySequence("Ctrl+,"))
        self.state.raw_loaded.connect(self._remember_raw_file)

    def _remember_raw_file(self, _report: object) -> None:
        if self.state.raw_path is not None:
            window_settings.add_recent_raw_file(self.state.raw_path)

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        recent = window_settings.recent_raw_files()
        self.recent_menu.setEnabled(bool(recent))
        for path in recent:
            action = self.recent_menu.addAction(path.replace("&", "&&"))
            action.triggered.connect(lambda _checked=False, p=path: self._open_recent_raw(p))
        if recent:
            self.recent_menu.addSeparator()
            clear = self.recent_menu.addAction(tr_ui(_CTX, "menu.file.recent.clear", "Clear list"))
            clear.triggered.connect(window_settings.clear_recent_raw_files)

    def _open_recent_raw(self, path: str) -> None:
        if not Path(path).is_file():
            window_settings.remove_recent_raw_file(path)
            self._warning(
                tr_ui(_CTX, "recent.missing", "The file no longer exists: {path}").format(path=path)
            )
            return
        self.input_section.start_raw_path(Path(path))

    def _accept_dropped_raw_files(self) -> None:
        """Plots and read-only fields accept drops they ignore, which would keep a file from the window."""
        self.setAcceptDrops(True)
        for view in self.findChildren(QGraphicsView):
            view.setAcceptDrops(False)
            view.viewport().setAcceptDrops(False)
        for field in (*self.findChildren(QLineEdit), *self.findChildren(QPlainTextEdit)):
            if field.isReadOnly():
                field.setAcceptDrops(False)
                if isinstance(field, QPlainTextEdit):
                    field.viewport().setAcceptDrops(False)

    @staticmethod
    def _dropped_raw(event: QDragEnterEvent | QDropEvent) -> Path | None:
        urls = event.mimeData().urls()
        if len(urls) != 1 or not urls[0].isLocalFile():
            return None
        path = Path(urls[0].toLocalFile())
        return path if path.suffix.lower() in RAW_EXTENSIONS else None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if self._dropped_raw(event) is not None:
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        path = self._dropped_raw(event)
        if path is None:
            return
        event.acceptProposedAction()
        self.input_section.start_raw_path(path)

    def _build_console(self) -> None:
        self.log_dock = QDockWidget(
            tr_ui(_CTX, "dock.console.title", "Scientific console & warnings"), self
        )
        bind_ui_id(self.log_dock, "dock.console.title")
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
        self.console_tabs.addTab(self.log_view, tr_ui(_CTX, "console.tab.log", "Execution log"))
        self.console_tabs.addTab(
            self.warnings_view,
            tr_ui(_CTX, "console.tab.warnings", "Scientific warnings ({count})").format(count=0),
        )

        agent_tab = QWidget()
        agent_layout = QVBoxLayout(agent_tab)
        agent_layout.setContentsMargins(4, 4, 4, 4)
        self.agent_current_label = QLabel(
            tr_ui(_CTX, "agent.active_tasks_none", "Active tasks: none")
        )
        self.agent_current_label.setWordWrap(True)
        self.agent_history_view = QPlainTextEdit()
        self.agent_history_view.setReadOnly(True)
        agent_layout.addWidget(self.agent_current_label)
        agent_layout.addWidget(self.agent_history_view)
        self.console_tabs.addTab(agent_tab, tr_ui(_CTX, "console.tab.agent", "Agent"))
        self._active_agent_tools: dict[tuple[str, str], int] = {}

        layout.addWidget(self.console_tabs)
        self.clear_console_button = QPushButton(tr_ui(_CTX, "console.clear", "Clear console"))
        bind_ui_id(self.clear_console_button, "console.clear")
        self.clear_console_button.clicked.connect(self._clear_console)
        layout.addWidget(self.clear_console_button, 0, Qt.AlignmentFlag.AlignRight)
        self.log_dock.setWidget(container)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.log_dock)
        self.resizeDocks([self.log_dock], [190], Qt.Orientation.Vertical)
        self.view_menu = self.menuBar().addMenu(tr_ui(_CTX, "menu.view", "View"))
        bind_ui_id(self.view_menu, "menu.view")
        self.console_toggle_action = self.log_dock.toggleViewAction()
        self.console_toggle_action.setText(
            tr_ui(_CTX, "menu.view.console", "Scientific console & warnings")
        )
        bind_ui_id(self.console_toggle_action, "menu.view.console")
        self.view_menu.addAction(self.console_toggle_action)

        self.language_menu = self.view_menu.addMenu(tr_ui(_CTX, "menu.view.language", "Language"))
        bind_ui_id(self.language_menu, "menu.view.language")
        lang_group = QActionGroup(self)
        lang_group.setExclusive(True)
        current_lang = get_translation_manager().current_lang
        self._language_actions: dict[str, QAction] = {}
        for code in SUPPORTED_LANGS:
            act = QAction(LANGUAGE_LABELS[code], self)
            act.setCheckable(True)
            act.setChecked(code == current_lang)
            bind_ui_id(act, f"menu.view.language.{code}")
            act.triggered.connect(lambda _checked, c=code: self._switch_language(c))
            lang_group.addAction(act)
            self.language_menu.addAction(act)
            self._language_actions[code] = act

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
        mcp_menu = self.menuBar().addMenu(tr_ui(_CTX, "menu.agent", "AI Agent (MCP)"))
        bind_ui_id(mcp_menu, "menu.agent")
        self.mcp_menu = mcp_menu

        self.mcp_toggle_action = QAction(
            tr_ui(_CTX, "menu.agent.mcp_toggle", "Enable local MCP server"), self
        )
        bind_ui_id(self.mcp_toggle_action, "menu.agent.mcp_toggle")
        self.mcp_toggle_action.setCheckable(True)
        self.mcp_toggle_action.toggled.connect(self._on_toggle_mcp_server)
        mcp_menu.addAction(self.mcp_toggle_action)

        self.follow_agent_action = QAction(tr_ui(_CTX, "menu.agent.follow", "Follow agent"), self)
        bind_ui_id(self.follow_agent_action, "menu.agent.follow")
        self.follow_agent_action.setCheckable(True)
        self.follow_agent_action.setChecked(True)
        self.follow_agent_action.toggled.connect(self.agent_highlighter.set_follow_agent)
        mcp_menu.addAction(self.follow_agent_action)

        self.clear_highlights_action = QAction(
            tr_ui(_CTX, "menu.agent.clear_highlights", "Clear agent highlights"), self
        )
        bind_ui_id(self.clear_highlights_action, "menu.agent.clear_highlights")
        self.clear_highlights_action.triggered.connect(
            lambda: self.agent_highlighter.clear_highlights()
        )
        mcp_menu.addAction(self.clear_highlights_action)

        self.copy_cfg_action = QAction(
            tr_ui(_CTX, "menu.agent.copy_config", "Copy MCP client JSON configuration"), self
        )
        bind_ui_id(self.copy_cfg_action, "menu.agent.copy_config")
        self.copy_cfg_action.triggered.connect(self._copy_mcp_client_config)
        mcp_menu.addAction(self.copy_cfg_action)

        mcp_menu.addSeparator()
        self.kb_auth_action = QAction(
            tr_ui(_CTX, "menu.agent.kb_auth", "Knowledge DB Authentication..."), self
        )
        bind_ui_id(self.kb_auth_action, "menu.agent.kb_auth")
        self.kb_auth_action.triggered.connect(self._open_knowledge_auth_dialog)
        mcp_menu.addAction(self.kb_auth_action)

        self.kb_logout_action = QAction(
            tr_ui(_CTX, "menu.agent.kb_logout", "Sign out of Knowledge DB"), self
        )
        bind_ui_id(self.kb_logout_action, "menu.agent.kb_logout")
        self.kb_logout_action.triggered.connect(self._logout_knowledge_db)
        mcp_menu.addAction(self.kb_logout_action)

        self.kb_status_label = QLabel()
        self.mcp_status_label = QLabel(tr_ui(_CTX, "status.mcp.inactive", "MCP: Inactive"))
        self._build_batch_status_bar()
        self.statusBar().addPermanentWidget(self.batch_status_widget)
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

        self._batch_progress_dialog = None
        self._last_batch_snapshot = None
        self._batch_progress_signal.connect(
            self._on_batch_progress_ui, Qt.ConnectionType.QueuedConnection
        )
        self._batch_listener = self._on_batch_manager_event
        self.mcp_bridge.controller.batch_manager.add_listener(self._batch_listener)

        if start_mcp:
            self.mcp_toggle_action.setChecked(True)

    def _log(self, message: str) -> None:
        self.log_view.appendPlainText(f"[{datetime.now():%H:%M:%S}] {message}")

    def _warning(self, message: str) -> None:
        self._warning_count += 1
        self.warnings_view.appendPlainText(f"[{datetime.now():%H:%M:%S}] {message}")
        self.console_tabs.setTabText(
            1,
            tr_ui(_CTX, "console.tab.warnings", "Scientific warnings ({count})").format(
                count=self._warning_count
            ),
        )
        self._log(
            tr_ui(_CTX, "console.warning_prefix", "Warning: {message}").format(message=message)
        )

    def _clear_console(self) -> None:
        self.log_view.clear()
        self.warnings_view.clear()
        self._warning_count = 0
        self.console_tabs.setTabText(
            1,
            tr_ui(_CTX, "console.tab.warnings", "Scientific warnings ({count})").format(count=0),
        )

    def _log_params(self) -> set[str]:
        current = asdict(self.state.params)
        changed: set[str] = set()
        for name, value in current.items():
            if self._logged_params.get(name) != value:
                changed.add(name)
                self._log(
                    tr_ui(
                        _CTX,
                        "log.param_changed",
                        "Parameter {name}: {old!r} → {new!r}",
                    ).format(name=name, old=self._logged_params.get(name), new=value)
                )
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
            # The chosen source is kept: a .cal of another capture cannot serve this one.
            path = self.state.manifest_path
            if noise_source_status(path, self.state.inspection)["MANIFEST"]["available"]:
                self.noise_tab.show_noise(
                    {
                        "status": "measured",
                        "source": "manifest",
                        "model": cal_noise_block(path)["model"],
                        "patches": [],
                    }
                )

    def _log_calibration(self, resolution: CalibrationResolution | None) -> None:
        if resolution is None:
            self._log(tr_ui(_CTX, "log.no_calibration", "No calibration selected."))
            return
        self._log(
            tr_ui(
                _CTX,
                "log.calibration_summary",
                "Calibration: source={source}, binding={binding}, integrity={integrity}",
            ).format(
                source=resolution.profile_source,
                binding=resolution.binding_status,
                integrity=resolution.binary_integrity,
            )
        )
        for check in resolution.checks:
            if check.status in ("conditional", "incompatible", "unverified"):
                self._warning(f"{check.id} ({check.status}): {check.reason}")
        for decision in resolution.skipped_corrections:
            self._warning(f"{decision.id} ({decision.policy}): {decision.reason}")

    def _sync_color_wb_combo(self) -> None:
        with QSignalBlocker(self.color_section.wb_combo):
            self.color_section.wb_combo.setCurrentIndex(
                self.color_section.wb_combo.findData(self.state.params.wb_mode)
            )

    def _build_sidebar(self) -> None:
        self.input_section = InputCalibrationSection(self.state, self.pool)
        self.input_section.task_started.connect(self._show_task)
        self.input_section.task_finished.connect(self._finish_task)
        sec_in = AccordionSection(
            tr_ui(_CTX, "section.input.title", "1. Input & Calibration"),
            icon_name="folder-open",
            expanded=True,
        )
        sec_in.set_content_widget(self.input_section)
        self.accordion.add_section(sec_in)

        self.color_section = ColorWbSection(self.state)
        sec_color = AccordionSection(
            tr_ui(_CTX, "section.color_wb.title", "2. White Balance & Color"),
            icon_name="sun-medium",
            expanded=False,
        )
        sec_color.set_content_widget(self.color_section)
        self.accordion.add_section(sec_color)

        self.tone_section = ToneSection(self.state)
        sec_tone = AccordionSection(
            tr_ui(_CTX, "section.tone.title", "3. Tone"),
            icon_name="sun-medium",
            expanded=False,
        )
        sec_tone.set_content_widget(self.tone_section)
        self.accordion.add_section(sec_tone)

        self.demosaic_section = DemosaicingSection(self.state)
        sec_dem = AccordionSection(
            tr_ui(_CTX, "section.demosaicing.title", "4. Demosaicing"),
            icon_name="grid-3x3",
            expanded=False,
        )
        sec_dem.set_content_widget(self.demosaic_section)
        self.accordion.add_section(sec_dem)

        self.optics_section = OpticsSection(self.state)
        sec_opt = AccordionSection(
            tr_ui(_CTX, "section.optics.title", "5. Optics"),
            icon_name="scan",
            expanded=False,
        )
        sec_opt.set_content_widget(self.optics_section)
        self.accordion.add_section(sec_opt)

        self.noise_section = NoiseSection(self.state)
        sec_noise = AccordionSection(
            tr_ui(_CTX, "section.noise.title", "6. Noise"),
            icon_name="sliders-horizontal",
            expanded=False,
        )
        sec_noise.set_content_widget(self.noise_section)
        self.accordion.add_section(sec_noise)

        self.sharpness_section = SharpnessSection(self.state)
        sec_sharp = AccordionSection(
            tr_ui(_CTX, "section.sharpness.title", "7. Sharpness"),
            icon_name="scan",
            expanded=False,
        )
        sec_sharp.set_content_widget(self.sharpness_section)
        self.accordion.add_section(sec_sharp)

        self.precision_section = PrecisionExecSection(self.state)
        sec_prec = AccordionSection(
            tr_ui(_CTX, "section.precision.title", "8. Precision & Execution"),
            icon_name="cpu",
            expanded=False,
        )
        sec_prec.set_content_widget(self.precision_section)
        self.accordion.add_section(sec_prec)

        self.export_section = ExportOutputSection(self.state, self.pool)
        self.export_section.task_started.connect(self._show_task)
        self.export_section.task_finished.connect(self._finish_task)
        sec_exp = AccordionSection(
            tr_ui(_CTX, "section.export.title", "9. Output & Export"),
            icon_name="download",
            expanded=False,
        )
        sec_exp.set_content_widget(self.export_section)
        self.accordion.add_section(sec_exp)

        self._accordion_sections: dict[str, AccordionSection] = {
            "input": sec_in,
            "color_wb": sec_color,
            "tone": sec_tone,
            "demosaicing": sec_dem,
            "optics": sec_opt,
            "noise": sec_noise,
            "sharpness": sec_sharp,
            "precision": sec_prec,
            "export": sec_exp,
        }

    def _build_compute_menu(self) -> None:
        """Options > Compute device: one choice for every process of the application."""
        self.compute_menu = self.options_menu.addMenu("")
        bind_ui_id(self.compute_menu, "menu.options.compute")
        self.compute_menu.setToolTipsVisible(True)
        group = QActionGroup(self)
        self._compute_actions: dict[str, QAction] = {}
        for device in COMPUTE_DEVICES:
            action = QAction("", self, checkable=True)
            bind_ui_id(action, f"menu.options.compute.{device}")
            action.triggered.connect(lambda _checked, d=device: self.choose_compute_device(d))
            group.addAction(action)
            self.compute_menu.addAction(action)
            self._compute_actions[device] = action
        self.sync_compute_device()

    def sync_compute_device(self) -> None:
        """Show the detected GPU and the device in use in the menu."""
        report = device_report()
        gpu = self._compute_actions["gpu"]
        self.compute_menu.setTitle(tr_ui(_CTX, "menu.options.compute", "Compute device"))
        if report["gpu_available"]:
            gpu.setText(
                tr_ui(_CTX, "menu.options.compute.gpu", "GPU: {name} ({memory} GB)").format(
                    name=report["gpu_name"], memory=round(report["gpu_vram_bytes"] / 2**30)
                )
            )
            gpu.setToolTip("")
        else:
            gpu.setText(tr_ui(_CTX, "menu.options.compute.no_gpu", "GPU: none compatible detected"))
            gpu.setToolTip(str(report["gpu_unavailable_reason"]))
        gpu.setEnabled(report["gpu_available"])
        self._compute_actions["cpu"].setText(tr_ui(_CTX, "menu.options.compute.cpu", "CPU"))
        self._compute_actions[report["in_use"]].setChecked(True)

    def choose_compute_device(self, device: str) -> None:
        """The user's choice in the menu, kept for the next sessions."""
        set_preferred_device(device, persist=True)
        self.sync_compute_device()
        self._log_compute_device()
        self.state.notify_params_changed()

    def _log_compute_device(self) -> None:
        report = device_report()
        if report["in_use"] == "gpu":
            self._log(
                tr_ui(_CTX, "compute.log_gpu", "Compute device: GPU, {name}.").format(
                    name=report["gpu_name"]
                )
            )
        elif report["preferred"] == "gpu":
            self._log(
                tr_ui(
                    _CTX,
                    "compute.log_no_gpu",
                    "Compute device: CPU, because no compatible GPU was detected ({reason}).",
                ).format(reason=report["gpu_unavailable_reason"])
            )
        else:
            self._log(tr_ui(_CTX, "compute.log_cpu", "Compute device: CPU."))

    def _switch_language(self, lang: str) -> None:
        get_translation_manager().apply_language(lang, QApplication.instance())

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr_ui(_CTX, "window.title", "Scientific RAW — Workbench"))
        self.preview_tabs.setTabText(0, tr_ui(_CTX, "tab.preview", "Preview"))
        idx_meas = self.preview_tabs.indexOf(self.measurements_table)
        if idx_meas >= 0:
            self.preview_tabs.setTabText(idx_meas, tr_ui(_CTX, "tab.measurements", "Measurements"))
        idx_de = self.preview_tabs.indexOf(self.delta_tab)
        if idx_de >= 0:
            self.preview_tabs.setTabText(idx_de, tr_ui(_CTX, "tab.delta_e", "Delta-E"))
        idx_oecf = self.preview_tabs.indexOf(self.oecf_tab)
        if idx_oecf >= 0:
            self.preview_tabs.setTabText(idx_oecf, tr_ui(_CTX, "tab.oecf", "OECF"))
        idx_wb = self.preview_tabs.indexOf(self.wb_tab)
        if idx_wb >= 0:
            self.preview_tabs.setTabText(idx_wb, tr_ui(_CTX, "tab.wb", "WB"))
        idx_lca = self.preview_tabs.indexOf(self.lca_tab)
        if idx_lca >= 0:
            self.preview_tabs.setTabText(idx_lca, tr_ui(_CTX, "tab.lca", "LCA"))
        idx_noise = self.preview_tabs.indexOf(self.noise_tab)
        if idx_noise >= 0:
            self.preview_tabs.setTabText(idx_noise, tr_ui(_CTX, "tab.noise", "Noise"))
        idx_detail = self.preview_tabs.indexOf(self.detail_tab)
        if idx_detail >= 0:
            self.preview_tabs.setTabText(idx_detail, tr_ui(_CTX, "tab.detail", "Detail"))
        self.file_menu.setTitle(tr_ui(_CTX, "menu.file", "File"))
        self.open_raw_action.setText(tr_ui(_CTX, "menu.file.open_raw", "Open RAW…"))
        self.recent_menu.setTitle(tr_ui(_CTX, "menu.file.recent", "Recent RAW files"))
        self.load_recipe_action.setText(tr_ui(_CTX, "menu.file.load_recipe", "Load recipe…"))
        self.save_recipe_action.setText(tr_ui(_CTX, "menu.file.save_recipe", "Save recipe…"))
        self.export_action.setText(tr_ui(_CTX, "menu.file.export", "Process and Export…"))
        self.quit_action.setText(tr_ui(_CTX, "menu.file.quit", "Quit"))
        self.options_menu.setTitle(tr_ui(_CTX, "menu.options", "Options"))
        self.preferences_action.setText(tr_ui(_CTX, "menu.options.preferences", "Preferences…"))
        self.sync_compute_device()
        self.tools_menu.setTitle(tr_ui(_CTX, "menu.tools", "Tools"))
        self.batch_action.setText(tr_ui(_CTX, "menu.tools.batch", "Batch Processing..."))
        self.batch_details_btn.setText(tr_ui(_CTX, "batch.status_details_btn", "Details"))
        self.batch_cancel_btn.setText(tr_ui(_CTX, "batch.status_cancel_btn", "Cancel"))
        if self._last_batch_snapshot is not None:
            self._update_batch_status_bar(self._last_batch_snapshot)
        self.log_dock.setWindowTitle(
            tr_ui(_CTX, "dock.console.title", "Scientific console & warnings")
        )
        self.console_tabs.setTabText(0, tr_ui(_CTX, "console.tab.log", "Execution log"))
        self.console_tabs.setTabText(
            1,
            tr_ui(_CTX, "console.tab.warnings", "Scientific warnings ({count})").format(
                count=self._warning_count
            ),
        )
        self.console_tabs.setTabText(2, tr_ui(_CTX, "console.tab.agent", "Agent"))
        self.clear_console_button.setText(tr_ui(_CTX, "console.clear", "Clear console"))
        self.view_menu.setTitle(tr_ui(_CTX, "menu.view", "View"))
        self.console_toggle_action.setText(
            tr_ui(_CTX, "menu.view.console", "Scientific console & warnings")
        )
        self.language_menu.setTitle(tr_ui(_CTX, "menu.view.language", "Language"))
        current_lang = get_translation_manager().current_lang
        for code, act in self._language_actions.items():
            act.setChecked(code == current_lang)
        self.mcp_menu.setTitle(tr_ui(_CTX, "menu.agent", "AI Agent (MCP)"))
        self.mcp_toggle_action.setText(
            tr_ui(_CTX, "menu.agent.mcp_toggle", "Enable local MCP server")
        )
        self.follow_agent_action.setText(tr_ui(_CTX, "menu.agent.follow", "Follow agent"))
        self.clear_highlights_action.setText(
            tr_ui(_CTX, "menu.agent.clear_highlights", "Clear agent highlights")
        )
        self.copy_cfg_action.setText(
            tr_ui(_CTX, "menu.agent.copy_config", "Copy MCP client JSON configuration")
        )
        self.kb_auth_action.setText(
            tr_ui(_CTX, "menu.agent.kb_auth", "Knowledge DB Authentication...")
        )
        self.kb_logout_action.setText(
            tr_ui(_CTX, "menu.agent.kb_logout", "Sign out of Knowledge DB")
        )
        self._accordion_sections["input"].set_title(
            tr_ui(_CTX, "section.input.title", "1. Input & Calibration")
        )
        self._accordion_sections["color_wb"].set_title(
            tr_ui(_CTX, "section.color_wb.title", "2. White Balance & Color")
        )
        self._accordion_sections["tone"].set_title(tr_ui(_CTX, "section.tone.title", "3. Tone"))
        self._accordion_sections["demosaicing"].set_title(
            tr_ui(_CTX, "section.demosaicing.title", "4. Demosaicing")
        )
        self._accordion_sections["optics"].set_title(
            tr_ui(_CTX, "section.optics.title", "5. Optics")
        )
        self._accordion_sections["noise"].set_title(tr_ui(_CTX, "section.noise.title", "6. Noise"))
        self._accordion_sections["sharpness"].set_title(
            tr_ui(_CTX, "section.sharpness.title", "7. Sharpness")
        )
        self._accordion_sections["precision"].set_title(
            tr_ui(_CTX, "section.precision.title", "8. Precision & Execution")
        )
        self._accordion_sections["export"].set_title(
            tr_ui(_CTX, "section.export.title", "9. Output & Export")
        )
        self._on_mcp_state_changed(self.mcp_bridge.is_running, self.mcp_bridge.http_url or "")
        self._apply_kb_auth_snapshot(self.auth_manager.get_snapshot())
        if not self._active_agent_tools:
            self.agent_current_label.setText(
                tr_ui(_CTX, "agent.active_tasks_none", "Active tasks: none")
            )
        if not self._has_preview_image:
            self.statusBar().showMessage(
                tr_ui(_CTX, "status.ready", "Ready. Load a RAW file to begin.")
            )

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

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
        self.optics_section.lens_manual.grid_toggled.connect(self.preview_canvas.set_grid)
        self.preview_canvas.chart_roi_moving.connect(self._invalidate_hfp)
        self.chart_controls.reference_changed.connect(self._invalidate_hfp)
        self.chart_controls.chart_combo.currentIndexChanged.connect(self._invalidate_hfp)
        self.tone_section.tone_source_changed.connect(self._invalidate_hfp)
        for area in (self.accordion, self.chart_controls):
            for widget in area.findChildren(QComboBox):
                widget.currentIndexChanged.connect(self._invalidate_hfp)
            for widget_type in (QSpinBox, QDoubleSpinBox, QSlider):
                for widget in area.findChildren(widget_type):
                    widget.valueChanged.connect(self._invalidate_hfp)
            for widget in area.findChildren(QAbstractButton):
                if widget not in (
                    self.chart_controls.hfp_button,
                    self.sharpness_section.loupe_button,
                ):
                    widget.clicked.connect(self._invalidate_hfp)
        self.chart_controls.visibility_changed.connect(self.preview_canvas.set_chart_visible)
        self.chart_controls.sampling_changed.connect(self._sampling_changed)
        self.preview_canvas.pixel_clicked.connect(self._sample_pixel)
        self.chart_controls.place_requested.connect(self._place_chart)
        self.chart_controls.auto_requested.connect(self._auto_detect_chart)
        self.chart_controls.measure_requested.connect(self._start_chart_measurement)
        self.chart_controls.orientation_changed.connect(self._chart_orientation_changed)
        self.color_section.fine_tuning.estimate_requested.connect(
            lambda: self._start_chart_diagnostic("wb")
        )
        self.color_section.fine_tuning.apply_toggled.connect(self._apply_chart_wb)
        self.color_section.fine_tuning.reset_requested.connect(self._reset_chart_wb)
        self.color_section.fine_tuning.strict_blocked.connect(self._notify_strict_apply_blocked)
        self.tone_section.fine_tuning.estimate_requested.connect(
            lambda: self._start_chart_diagnostic("tone")
        )
        self.tone_section.fine_tuning.apply_toggled.connect(self._apply_chart_tone)
        self.tone_section.fine_tuning.reset_requested.connect(self._reset_chart_tone)
        self.tone_section.fine_tuning.strict_blocked.connect(self._notify_strict_apply_blocked)
        self.tone_section.tone_source_changed.connect(self._drop_chart_tone)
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
        self.input_section.catalog_updated.connect(self._on_catalog_updated)
        self.optics_section.catalog_read.connect(self.input_section.refresh_catalog_status)
        self.input_section.calibration_source_changed.connect(self._drop_chart_wb)
        self.input_section.wb_changed.connect(self._sync_color_wb_combo)
        self.input_section.color_source_changed.connect(self._drop_chart_wb)
        self.export_section.batch_requested.connect(self._open_batch_dialog)
        self.state.preview_requested.connect(self._schedule_preview)
        self.state.status_message.connect(self.statusBar().showMessage)
        self.state.status_message.connect(self._log)
        self.state.params_changed.connect(self._on_params_changed)
        self.state.calibration_updated.connect(self._log_calibration)
        self.state.calibration_updated.connect(self._on_calibration_updated)
        self.state.warning_occurred.connect(self._warning)
        self.state.error_occurred.connect(self._on_error)
        self.sharpness_section.loupe_requested.connect(self._open_loupe)
        self.state.raw_loaded.connect(self._discard_loupe)
        self.state.params_changed.connect(self._check_loupe)
        self.state.calibration_updated.connect(self._check_loupe)
        self.detail_tab.analyze_requested.connect(self._start_detail_analysis)
        self.detail_tab.cancel_requested.connect(self._cancel_detail_analysis)
        self.detail_tab.export_requested.connect(self._export_detail_analysis)
        self.state.raw_loaded.connect(self._discard_detail_analysis)
        self.state.params_changed.connect(self._check_detail_outdated)
        self.state.calibration_updated.connect(self._check_detail_outdated)

    def _save_develop_recipe(self) -> None:
        proposed_path = (
            str(self.state.raw_path.with_suffix(".recipe")) if self.state.raw_path else ""
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr_ui(_CTX, "recipe.save.title", "Save recipe"),
            proposed_path,
            tr_ui(_CTX, "recipe.file_filter", "Recipe (*.recipe)"),
        )
        if not path:
            return
        if not path.lower().endswith(".recipe"):
            path += ".recipe"
        try:
            self.mcp_bridge.controller.save_develop_recipe(path)
        except Exception as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "recipe.save.failed", "Could not save recipe"), str(exc)
            )
            return
        self.state.status_message.emit(
            tr_ui(_CTX, "recipe.save.ok", "Recipe saved: {path}").format(path=path)
        )

    def _on_catalog_updated(self) -> None:
        self.input_section.refresh_catalog_status()
        self.preview_service.drop_lens_data()
        self.optics_section.reload_if_loaded()
        self.noise_section.sync_sources()
        self.optics_section.sync_sources()
        if self.state.engine_color_source() == "catalog":
            self.input_section._revalidate_calibration()
        self.state.preview_requested.emit()

    def _load_develop_recipe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr_ui(_CTX, "recipe.load.title", "Load recipe"),
            "",
            tr_ui(_CTX, "recipe.file_filter", "Recipe (*.recipe)"),
        )
        if not path:
            return
        try:
            result = self.mcp_bridge.controller.audit_develop_recipe(path)["data"]
            lines = []
            capture_title = tr_ui(_CTX, "recipe.audit.capture", "Capture")
            cal_title = tr_ui(_CTX, "recipe.audit.calibration", "Calibration")
            for title, block in (
                (capture_title, result["capture"]),
                (cal_title, result["calibration"]),
            ):
                lines.append(f"{title}: {block['status']}")
                if block.get("reason") == "no_current_manifest":
                    lines.append(
                        tr_ui(
                            _CTX,
                            "recipe.audit.no_session_cal",
                            "  No session CAL available for comparison.",
                        )
                    )
                for check in block["checks"]:
                    if check["status"] != "match":
                        left = check.get("reference", check.get("recipe"))
                        right = check.get("actual", check.get("current"))
                        lines.append(
                            tr_ui(
                                _CTX,
                                "recipe.audit.mismatch",
                                "  {field}: {status}\n    Recipe: {left}\n    Current: {right}",
                            ).format(
                                field=check["field"],
                                status=check["status"],
                                left=left,
                                right=right,
                            )
                        )
            if result["calibration"].get("reason") == "recipe_without_cal":
                lines.append(
                    tr_ui(
                        _CTX,
                        "recipe.audit.without_cal",
                        "The recipe has no CAL: only the camera model can be checked.",
                    )
                )
            lines.append(
                tr_ui(
                    _CTX,
                    "recipe.audit.unverified_identity",
                    "Unit identity and illumination are not verified.",
                )
            )
            if result["current_manifest_sha256"] and not result["current_manifest_validated"]:
                lines.append(
                    tr_ui(
                        _CTX,
                        "recipe.audit.unvalidated_cal",
                        "Session CAL is not validated or has changed since validation.",
                    )
                )
            if result["external_reference_not_embedded"]:
                lines.append(
                    tr_ui(
                        _CTX,
                        "recipe.audit.external_ref",
                        "Evidence uses an unembedded external reference; charts will use the "
                        "CAL reference.",
                    )
                )
            lines.append(
                tr_ui(
                    _CTX,
                    "recipe.audit.confirm_question",
                    "Do you want to accept the differences and load the recipe for this image?",
                )
            )
            choice = QMessageBox.question(
                self,
                tr_ui(_CTX, "recipe.load.confirm_title", "Confirm recipe load"),
                "\n".join(lines),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if choice != QMessageBox.StandardButton.Yes:
                return
            self.mcp_bridge.controller.load_develop_recipe(
                path,
                accepted_recipe_sha256=result["recipe_sha256"],
                accepted_capture_sha256=result["capture"]["capture_sha256"],
                accepted_current_manifest_sha256=result["current_manifest_sha256"],
                accept_deviations=True,
            )
        except Exception as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "recipe.load.failed", "Could not load recipe"), str(exc)
            )

    def _on_recipe_discarded(self) -> None:
        self.mcp_bridge._sync_widgets_from_params()
        self._logged_params = asdict(self.state.params)
        self.state.status_message.emit(
            tr_ui(
                _CTX,
                "recipe.discarded",
                "Previous recipe deactivated; load it again for the new RAW.",
            )
        )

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
            self.histogram.hfp_button.setText(tr_ui(_CTX, "hfp.button.stale", "HFP (stale)"))
            self.hfp_canvas.set_sample_text(
                tr_ui(
                    _CTX,
                    "hfp.canvas.stale",
                    "Stale preview\nSettings changed. Generate a new High-Fidelity Preview.",
                )
            )

    def _hfp_tab_changed(self, _index: int) -> None:
        active = self.preview_tabs.currentWidget() is self.hfp_tab
        if active and self._hfp_result is not None:
            self.histogram.set_hfp_histogram(self._hfp_result.histogram, select=True)
        elif not active:
            self.histogram.hfp_button.setChecked(False)
        for control in (
            self.chart_controls.place_button,
            self.chart_controls.auto_button,
            self.chart_controls.orientation_combo,
            self.chart_controls.sample_button,
            self.chart_controls.measure_button,
        ):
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
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "hfp.task.name", "Generating High-Fidelity Preview")
        )
        if task_id is None:
            self.state.warning_occurred.emit(
                self._with_active_task(
                    tr_ui(
                        _CTX, "task.busy", "Another task is running; please wait until it finishes."
                    )
                )
            )
            return
        self._show_task(
            task_id, tr_ui(_CTX, "hfp.task.progress", "Generating High-Fidelity Preview…")
        )
        if self.preview_tabs.indexOf(self.hfp_tab) < 0:
            self.preview_tabs.insertTab(1, self.hfp_tab, "HFP")
        self.preview_tabs.setCurrentWidget(self.hfp_tab)
        self._hfp_running = True
        self._hfp_error_message = None
        self._hfp_diagnostic = None
        self.chart_controls.hfp_button.setEnabled(False)
        revision = self._hfp_revision
        self.hfp_zoom.set_status_text(
            tr_ui(_CTX, "hfp.status.generating", "Generating High-Fidelity Preview…")
        )
        worker = FunctionWorker(
            render_hfp_with_fallback, request, self.state.scratch, signals_parent=self
        )
        self._track_task_worker(worker, task_id)
        worker.signals.finished.connect(lambda result: self._hfp_ready(revision, result))
        worker.signals.error.connect(self._hfp_error)
        self._submit_task_worker(worker, task_id)

    def _with_active_task(self, message: str) -> str:
        """``message`` followed by the name of the task that holds the session."""
        name = self.state.tasks.active_name()
        return message if name is None else f"{message} ({name})"

    def _show_task(self, task_id: str, message: str) -> None:
        self._task_dialog.label.setText(message)
        self._task_dialog.show_progress(None)
        self._task_progress_timer.start()
        if not self._task_dialog.isVisible():
            self._task_dialog_delay.start()

    def _open_task_dialog(self) -> None:
        if self.state.tasks.snapshot()["active"] is not None:
            self._task_dialog.show()

    def _refresh_task_progress(self) -> None:
        active = self.state.tasks.snapshot()["active"]
        if active is not None:
            self._task_dialog.label.setText(
                active.get("phase") or f"{agent_texts.task_name(active['name'])}…"
            )
            self._task_dialog.show_progress(active.get("progress"))

    def _track_task_worker(
        self,
        worker: FunctionWorker,
        task_id: str,
        *,
        is_cancelled: object | None = None,
    ) -> None:
        def _cancelled() -> bool:
            return worker.cancelled or (callable(is_cancelled) and bool(is_cancelled()))

        worker.signals.finished.connect(
            lambda result: self._finish_task(
                task_id,
                result.get("message") if isinstance(result, dict) and result.get("code") else None,
                status="cancelled" if _cancelled() else None,
            )
        )
        worker.signals.error.connect(
            lambda message: self._finish_task(
                task_id,
                message.splitlines()[0],
                status="cancelled" if _cancelled() else None,
            )
        )

    def _submit_task_worker(self, worker: FunctionWorker, task_id: str) -> None:
        try:
            self.pool.start(worker)
        except Exception as exc:
            worker.signals.error.emit(str(exc))

    def _start_mcp_read_task(self, name: str, fn: object) -> str:
        """Run an isolated MCP inspection without blocking the GUI thread."""
        task_id = self.state.tasks.begin(name, origin="mcp")
        if task_id is None:
            from scientific_raw.mcp.exceptions import ScientificRawMcpError

            raise ScientificRawMcpError(
                "A task is in progress; wait for it to finish.",
                code="TASK_BUSY",
                stage="session",
                details={"active": self.state.tasks.snapshot()["active"]},
            )
        self._show_task(task_id, f"{agent_texts.task_name(name)}…")
        worker = FunctionWorker(fn, signals_parent=self)
        worker.signals.finished.connect(lambda result: self._finish_task(task_id, None, result))
        worker.signals.error.connect(
            lambda message: self._finish_task(
                task_id,
                message.splitlines()[0],
                status="cancelled" if worker.cancelled else None,
            )
        )
        try:
            self.pool.start(worker)
        except BaseException as exc:
            self._finish_task(task_id, str(exc))
            raise
        return task_id

    def _finish_task(
        self,
        task_id: str,
        error: str | None,
        result: dict | None = None,
        *,
        status: TaskFinalStatus | None = None,
    ) -> None:
        finished = self.state.tasks.finish(task_id, status=status, error=error, result=result)
        snapshot = self.state.tasks.snapshot()
        if finished or (
            snapshot["active"] is None and snapshot["last"] and snapshot["last"]["id"] == task_id
        ):
            self._task_dialog_delay.stop()
            self._task_dialog.hide()
            self._task_progress_timer.stop()
            if self._preview_deferred:
                self._preview_deferred = False
                self._preview_timer.start()

    def _hfp_ready(self, revision: int, result: object) -> None:
        if self._closed:
            return
        if isinstance(result, dict):
            self._hfp_running = False
            self.chart_controls.hfp_button.setEnabled(True)
            self._hfp_diagnostic = result
            self._hfp_error_message = result["message"]
            self._hfp_stale = self._hfp_result is not None
            if self._hfp_stale:
                self.histogram.hfp_button.setText(tr_ui(_CTX, "hfp.button.stale", "HFP (stale)"))
                self.hfp_canvas.set_sample_text(
                    tr_ui(
                        _CTX,
                        "hfp.canvas.not_generated",
                        "Stale preview\nNew HFP has not been generated.",
                    )
                )
            reasons = "; ".join(
                c["reason"] for c in result["checks"] if c["status"] == "incompatible"
            )
            self.preview_tabs.setCurrentIndex(0)
            self.state.warning_occurred.emit(f"{result['message']} {reasons} {result['action']}")
            return
        self._hfp_running = False
        self.chart_controls.hfp_button.setEnabled(True)
        self._hfp_result = result
        self._hfp_stale = revision != self._hfp_revision
        self.histogram.hfp_button.setText(
            tr_ui(_CTX, "hfp.button.stale", "HFP (stale)") if self._hfp_stale else "HFP"
        )
        self.histogram.set_hfp_histogram(
            result.histogram, select=self.preview_tabs.currentWidget() is self.hfp_tab
        )
        self.hfp_canvas.set_image(result.image)
        meta = result.metadata
        self.hfp_zoom.set_status_text(
            tr_ui(
                _CTX,
                "hfp.zoom.status",
                "High quality: {width}×{height} px · {demosaicing} · {precision} · "
                "{working_space} · assumed sRGB display",
            ).format(
                width=meta["width"],
                height=meta["height"],
                demosaicing=meta["demosaicing"],
                precision=meta["precision"],
                working_space=meta["working_space"],
            )
        )
        self.hfp_canvas.set_sample_text(
            tr_ui(
                _CTX,
                "hfp.canvas.stale",
                "Stale preview\nSettings changed. Generate a new High-Fidelity Preview.",
            )
            if self._hfp_stale
            else ""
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
        if (
            frame is None
            or result is None
            or self.preview_service._cached_path != self.state.raw_path
        ):
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "sample.need_preview",
                    "Load an up-to-date preview to sample",
                )
            )
            return
        if not result.calibrated_rgb:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "sample.no_profile",
                    "No calibrated profile: Lab unavailable",
                )
            )
            return
        if len(self._point_samples) >= 20:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "sample.limit_reached",
                    "Limit of 20 samples reached; clear samples to continue",
                )
            )
            return
        region = Region(x, y, x + 1, y + 1)
        patch = PatchRegion(
            "point", region, region.raw_support(), raw_selection=np.ones((2, 2), dtype=bool)
        )
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        try:
            color = preview_patch_color(
                result.linear_rgb,
                patch,
                calibrated_rgb=True,
                color_space="srgb",
                invalid_mask=invalid,
            )
        except ValueError as exc:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "sample.measure_failed", "Cannot measure sample: {exc}").format(exc=exc)
            )
            return
        lab = color["lab"]
        if lab is None:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "sample.no_cfa_cells", "Sample has no valid CFA cells")
            )
            return
        self._point_samples.append(
            f"{len(self._point_samples) + 1:02d}  {lab[0]:.2f}  {lab[1]:.2f}  {lab[2]:.2f}"
        )
        self.preview_canvas.set_sample_text(
            tr_ui(
                _CTX, "sample.overlay_header", "Lab D50 · preview\nNo.      L*       a*       b*\n"
            )
            + "\n".join(self._point_samples)
        )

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
        if self._chart_geometry_hold:
            self._chart_geometry_hold = False
            self.state.preview_requested.emit()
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
        remeasure = tr_ui(_CTX, "chart.msg_roi_changed", "The ROI has changed; measure again.")
        self.measurements_table.clear_measurements(remeasure)
        self.delta_tab.clear_plot(remeasure)
        self.oecf_tab.clear_plot(remeasure)
        self.wb_tab.clear_plot(remeasure)
        self.histogram.clear_measured_patches()

    def _preview_lens_kwargs(self) -> dict:
        """Chart positions are read from the RAW, so the preview keeps its geometry while one is placed."""
        options = lens_options_from_parameters(self.state.params)
        self.optics_section.lens_manual.set_geometry_hidden(
            bool(self._chart_patches or self._chart_geometry_hold)
        )
        if options is None:
            return {}
        if (
            not options["lens_id"]
            and "tca" not in options
            and not lens_source_status(self.state.manifest_path, self.state.inspection)["cal"][
                "available"
            ]
        ):
            return {}
        if self._chart_patches or self._chart_geometry_hold:
            components = [c for c in options["components"] if c == "vignetting"]
            if not components:
                return {}
            options = {**options, "components": components}
        return {"lens_options": options}

    def _hold_geometry_for_chart(self) -> bool:
        """True when the preview must be redrawn without geometric correction first."""
        options = self._preview_lens_kwargs().get("lens_options")
        if options is None or set(options["components"]) <= {"vignetting"}:
            return False
        self._chart_geometry_hold = True
        self.state.preview_requested.emit()
        self.chart_controls.status.setText(
            tr_ui(
                _CTX,
                "chart.lens_geometry_hold",
                "Lens geometry is now hidden in the preview; place or detect the chart again",
            )
        )
        return True

    def _place_chart(self) -> None:
        if self._hold_geometry_for_chart():
            return
        if self.chart_controls.chart_combo.currentData() is None:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "chart.select_from_catalog", "Select a chart from the catalog")
            )
            return
        try:
            catalog = self.chart_controls.catalog
            chart = next(
                c for c in catalog.charts if c.id == self.chart_controls.chart_combo.currentData()
            )
            self.preview_canvas.place_chart_roi(
                oriented_aspect_ratio(chart.aspect_ratio, self.chart_controls.orientation()),
                chart.rotation_allowed,
            )
        except ValueError as exc:
            self.chart_controls.status.setText(str(exc))

    def _chart_orientation_changed(self, orientation: int) -> None:
        """Re-assign patches inside the ROI; turn the footprint only if it no longer fits."""
        previous, self._chart_orientation = self._chart_orientation, orientation
        roi = self.preview_canvas.chart_roi
        catalog = self.chart_controls.catalog
        if roi is None or catalog is None:
            return
        ident = self.chart_controls.chart_combo.currentData()
        chart = next((c for c in catalog.charts if c.id == ident), None)
        if chart is None:
            return
        self._invalidate_chart_measurement()
        size = roi.size()
        if (previous - orientation) % 180 and footprint_needs_transpose(
            float(size.x()), float(size.y()), chart.aspect_ratio, orientation
        ):
            self.preview_canvas.transpose_chart_roi()
        else:
            self.preview_canvas.refresh_chart_roi()

    def _auto_detect_chart(self, *, origin: str = "gui", angle: float | None = None) -> str | None:
        if self._hold_geometry_for_chart():
            return None
        preview = self._latest_preview
        if preview is None or self.preview_canvas._image_shape is None:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX, "chart.detect.need_preview", "Load a preview before detecting the chart"
                )
            )
            return
        chart_id = self.chart_controls.chart_combo.currentData()
        if chart_id != "classic":
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.detect.requires_classic",
                    "Automatic detection requires ColorChecker Classic.",
                )
            )
            return
        catalog = self.chart_controls.catalog
        chart = next((c for c in catalog.charts if c.id == chart_id), None) if catalog else None
        if chart is None:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "chart.select_from_catalog", "Select a chart from the catalog")
            )
            return

        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "chart.detect.task_name", "Detecting chart"), origin=origin
        )
        if task_id is None:
            self.state.warning_occurred.emit(
                self._with_active_task(
                    tr_ui(
                        _CTX, "task.busy", "Another task is running; please wait until it finishes."
                    )
                )
            )
            return
        self._show_task(task_id, tr_ui(_CTX, "chart.detect.task_progress", "Detecting chart…"))

        self.chart_controls.auto_button.setEnabled(False)
        self.chart_controls.status.setText(
            tr_ui(_CTX, "chart.detect.searching", "Searching for ColorChecker chart…")
        )
        worker = FunctionWorker(
            detect_colour_checker_classic,
            preview.display_rgb_u8,
            chart_id=chart_id,
            signals_parent=self,
        )

        def finish_detection(candidates: object) -> None:
            valid = (
                isinstance(candidates, list)
                and len(candidates) == 1
                and self._latest_preview is preview
                and self.chart_controls.chart_combo.currentData() == chart_id
            )
            self._finish_task(
                task_id,
                None
                if valid
                else tr_ui(_CTX, "chart.detect.no_valid_chart", "Detection without a valid chart"),
            )
            self._on_auto_detect_finished(preview, chart_id, chart.rotation_allowed, candidates)
            if (
                angle is not None
                and isinstance(candidates, list)
                and len(candidates) == 1
                and self._latest_preview is preview
                and self.preview_canvas.chart_roi is not None
            ):
                self.preview_canvas.chart_roi.setAngle(float(angle), finish=True)

        worker.signals.finished.connect(finish_detection)
        worker.signals.error.connect(
            lambda message: self._finish_task(
                task_id,
                message.splitlines()[0],
                status="cancelled" if worker.cancelled else None,
            )
        )
        worker.signals.error.connect(self._on_auto_detect_error)
        self._submit_task_worker(worker, task_id)
        return task_id

    def _on_auto_detect_finished(
        self,
        preview: PreviewResult,
        chart_id: object,
        rotation_allowed: bool,
        candidates: object,
    ) -> None:
        self.chart_controls.auto_button.setEnabled(
            self.preview_tabs.currentWidget() is not self.hfp_tab
        )
        if (
            self._latest_preview is not preview
            or self.chart_controls.chart_combo.currentData() != chart_id
            or self.preview_tabs.currentWidget() is self.hfp_tab
        ):
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.detect.discarded",
                    "Image or chart changed during detection; result discarded.",
                )
            )
            return
        detected = list(candidates) if isinstance(candidates, list) else []
        if not detected:
            message = tr_ui(
                _CTX,
                "chart.detect.not_found_msg",
                "Could not find the ColorChecker chart in the image.",
            )
            self.chart_controls.status.setText(message)
            QMessageBox.information(
                self,
                tr_ui(_CTX, "chart.detect.not_found_title", "Chart not found"),
                message,
            )
            return
        if len(detected) != 1:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.detect.multiple",
                    "Detected {count} charts. Adjust the ROI manually.",
                ).format(count=len(detected))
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
        self._log(
            tr_ui(
                _CTX,
                "chart.detect.success_log",
                "ColorChecker Classic chart detected automatically; verify the ROI before measuring.",
            )
        )

    def _on_auto_detect_error(self, error: str) -> None:
        self.chart_controls.auto_button.setEnabled(
            self.preview_tabs.currentWidget() is not self.hfp_tab
        )
        first_line = (
            error.strip().splitlines()[0]
            if error.strip()
            else tr_ui(_CTX, "chart.detect.error_generic", "Detection error")
        )
        self.chart_controls.status.setText(
            tr_ui(_CTX, "chart.detect.error_status", "Detection error: {detail}").format(
                detail=first_line
            )
        )
        self._warning(
            tr_ui(
                _CTX,
                "chart.detect.error_warning",
                "Automatic chart detection error: {detail}",
            ).format(detail=first_line)
        )

    def _update_chart_regions(self, bounds: object) -> None:
        self._chart_patches = ()
        self.state.noise_chart_regions = ()
        self.state.noise_chart_capture_sha256 = None
        self.state.invalidate_noise_diagnostics()
        self.preview_canvas.set_patch_regions(())
        if (
            bounds is None
            or self.chart_controls.catalog is None
            or self.preview_canvas._image_shape is None
        ):
            return
        ident = self.chart_controls.chart_combo.currentData()
        chart = next((c for c in self.chart_controls.catalog.charts if c.id == ident), None)
        if chart is None:
            return
        try:
            self._chart_patches = rotated_chart_regions(
                chart.sample_pattern,
                bounds,
                self.preview_canvas._image_shape,
                orientation=self.chart_controls.orientation(),
            )
        except (ValueError, KeyError, TypeError) as exc:
            self.chart_controls.status.setText(str(exc))
            return
        self.preview_canvas.set_patch_regions(self._chart_patches, chart.neutral_sequence)
        if (
            self.state.inspection is not None
            and self.preview_service._cached_path == self.state.raw_path
            and self.preview_service._cached_frame is not None
            and self.preview_service._cached_frame.source_sha256
            == self.state.inspection.file_sha256
        ):
            self.state.noise_chart_regions = self._chart_patches
            self.state.noise_chart_capture_sha256 = self.state.inspection.file_sha256
        self.chart_controls.status.setText(
            tr_ui(
                _CTX,
                "chart.regions.summary",
                "{count} patches; cyan: catalog neutral; yellow: readout (60 % per side). Unverified.",
            ).format(count=len(self._chart_patches))
        )

    def _start_chart_measurement(
        self, *, switch_tab: bool = True, origin: str = "gui"
    ) -> str | None:
        """Measure chart pixels off the Qt thread and apply only current results."""
        frame = self.preview_service._cached_frame
        pattern = self.preview_service._cached_pattern
        result = self._latest_preview
        if (
            not self._chart_patches
            or frame is None
            or pattern is None
            or result is None
            or self.preview_service._cached_path != self.state.raw_path
        ):
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.measure.need_preview",
                    "Load an up-to-date preview and place a compatible chart",
                )
            )
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "chart.measure.task_name", "Measuring chart"),
            origin=origin,
            kind=CHART_MEASURE,
        )
        if task_id is None:
            self.state.warning_occurred.emit(
                self._with_active_task(
                    tr_ui(
                        _CTX, "task.busy", "Another task is running; please wait until it finishes."
                    )
                )
            )
            return
        self._show_task(
            task_id,
            tr_ui(_CTX, "chart.measure.task_progress", "Measuring chart and computing results…"),
        )
        patches = tuple(self._chart_patches)
        raw_path = self.state.raw_path
        revision = self._preview_generation
        color_space = self.measurements_table.color_space.currentData()
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None

        def measure() -> list:
            return [
                (
                    p.patch_id,
                    measure_cfa(frame.buffer.data, pattern, p.raw, invalid, p.raw_selection),
                    preview_patch_color(
                        result.linear_rgb,
                        p,
                        calibrated_rgb=result.calibrated_rgb,
                        color_space=color_space,
                        invalid_mask=invalid,
                    ),
                )
                for p in patches
            ]

        worker = FunctionWorker(measure, signals_parent=self)

        def ready(measurements: list) -> None:
            if (
                self._closed
                or self._latest_preview is not result
                or self.state.raw_path != raw_path
                or self._preview_generation != revision
                or tuple(map(id, self._chart_patches)) != tuple(map(id, patches))
            ):
                self._finish_task(
                    task_id,
                    tr_ui(_CTX, "task.discarded", "Result discarded: session changed"),
                )
                return
            try:
                self._measure_chart_cfa(
                    switch_tab=switch_tab, _precomputed=measurements, _defer_noise=True
                )
            except Exception as exc:
                self._finish_task(task_id, str(exc))
                self.state.error_occurred.emit(str(exc))
                return
            self._finish_task(task_id, None)
            self._evaluate_noise_chart(baseline_only=True)

        def failed(message: str) -> None:
            self._finish_task(task_id, message.splitlines()[0])
            self.chart_controls.status.setText(
                tr_ui(_CTX, "chart.measure.failed", "Cannot measure: {detail}").format(
                    detail=message.splitlines()[0]
                )
            )

        worker.signals.finished.connect(ready)
        worker.signals.error.connect(failed)
        self._submit_task_worker(worker, task_id)
        return task_id

    def _measure_chart_cfa(
        self,
        *,
        switch_tab: bool = True,
        _precomputed: list | None = None,
        _defer_noise: bool = False,
    ) -> None:
        frame = self.preview_service._cached_frame
        pattern = self.preview_service._cached_pattern
        result = self._latest_preview
        if (
            not self._chart_patches
            or frame is None
            or pattern is None
            or result is None
            or self.preview_service._cached_path != self.state.raw_path
        ):
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.measure.need_preview",
                    "Load an up-to-date preview and place a compatible chart",
                )
            )
            return
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        try:
            measurements = (
                _precomputed
                if _precomputed is not None
                else [
                    (
                        p.patch_id,
                        measure_cfa(frame.buffer.data, pattern, p.raw, invalid, p.raw_selection),
                        preview_patch_color(
                            result.linear_rgb,
                            p,
                            calibrated_rgb=result.calibrated_rgb,
                            color_space=self.measurements_table.color_space.currentData(),
                            invalid_mask=invalid,
                        ),
                    )
                    for p in self._chart_patches
                ]
            )
        except ValueError as exc:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "chart.measure.failed", "Cannot measure: {detail}").format(detail=exc)
            )
            return
        comparison_status = tr_ui(
            _CTX, "chart.measure.no_profile_lab", "No profile: Lab unavailable"
        )
        reference = None
        if result.calibrated_rgb:
            try:
                chart_id = self.chart_controls.chart_combo.currentData()
                if self.chart_controls.cgats_table is not None:
                    reference = cgats_reference(self.chart_controls.cgats_table, chart_id)
                elif has_cal(self.state.manifest_path):
                    reference = manifest_reference(self.state.manifest_path, chart_id)
                else:
                    raise ValueError(
                        tr_ui(
                            _CTX,
                            "chart.measure.need_cal_or_cgats",
                            "Select a calibration JSON or CGATS",
                        )
                    )
                for ident, _, color in measurements:
                    if color.get("xyz_d50") is not None:
                        color["lab"] = xyz_to_lab(color["xyz_d50"], reference.white_xyz)
                        if ident in reference.labs:
                            color["delta_e"] = delta_e_for_xyz(
                                color["xyz_d50"], reference.labs[ident], reference.white_xyz
                            )
                comparison_status = reference.description
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                reference = None
                for _, _, color in measurements:
                    color.pop("delta_e", None)
                comparison_status = str(exc)
        self.measurements_table.show_measurements(
            measurements, result.calibrated_rgb, comparison_status
        )
        catalog = self.chart_controls.catalog
        chart = (
            next(
                (
                    c
                    for c in catalog.charts
                    if c.id == self.chart_controls.chart_combo.currentData()
                ),
                None,
            )
            if catalog
            else None
        )
        neutral_ids = (
            neutral_patch_ids(chart, tuple(p.patch_id for p in self._chart_patches))
            if chart
            else ()
        )
        self._noise_neutral_ids = neutral_ids
        if not _defer_noise:
            self._evaluate_noise_chart(baseline_only=True)
        tone_applied = (
            self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        )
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
            vals = result.linear_rgb[reg.y0 : reg.y1, reg.x0 : reg.x1]
            if p.raw_selection is not None and p.raw_selection.shape == (
                vals.shape[0] * 2,
                vals.shape[1] * 2,
            ):
                cells = p.raw_selection.reshape(vals.shape[0], 2, vals.shape[1], 2).all(axis=(1, 3))
                sel = vals[cells]
            else:
                sel = vals.reshape(-1, 3)
            if sel.size:
                patch_samples_list.append(sel)
        patch_samples = np.concatenate(patch_samples_list, axis=0) if patch_samples_list else None
        patch_means = [
            (ident, color["rgb"])
            for ident, _, color in measurements
            if color.get("rgb") is not None
        ]
        self.histogram.set_measured_patches(patch_samples, patch_means)
        self._sync_chart_apply_controls()
        if switch_tab:
            self.preview_tabs.setCurrentWidget(self.measurements_table)
        self._log(
            tr_ui(
                _CTX,
                "chart.measure.log",
                "{count} patches measured; DN and provisional preview color, saturation not excluded.",
            ).format(count=len(measurements))
        )
        detail = (
            tr_ui(_CTX, "chart.measure.detail_rgb_lab", "provisional preview RGB and Lab")
            if result.calibrated_rgb
            else tr_ui(
                _CTX,
                "chart.measure.detail_rgb_only",
                "provisional camera RGB; Lab unavailable",
            )
        )
        self.chart_controls.status.setText(
            tr_ui(_CTX, "chart.measure.status", "{count} patches measured; {detail}.").format(
                count=len(measurements), detail=detail
            )
        )

    def _invalidate_noise_chart(self, value: object) -> None:
        if value is None:
            if self._noise_token is not None:
                self._noise_token.cancel()
            self.state.noise_analysis = None
            self.state.noise_analysis_context = None
            self.state.noise_analysis_error = None
            self.state.noise_analysis_status = "stale"
            self.noise_tab.clear_noise()

    def _evaluate_noise_chart(self, baseline_only: bool = False, *, origin: str = "gui") -> None:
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
            message = tr_ui(
                _CTX,
                "noise.eval.need_chart",
                "Place and measure a chart with an identified neutral sequence.",
            )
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
            message = tr_ui(
                _CTX,
                "noise.eval.enable_denoise",
                "Noise reduction applies only in Fine Tuning mode.",
            )
            self.state.noise_analysis_status, self.state.noise_analysis_error = "error", message
            self.noise_tab.clear_noise(message)
            self.preview_tabs.setCurrentWidget(self.noise_tab)
            self.state.warning_occurred.emit(message)
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "noise.eval.task_name", "Evaluating chart noise"), origin=origin
        )
        if task_id is None:
            self.state.noise_analysis_status = "error"
            self.state.noise_analysis_error = tr_ui(
                _CTX, "noise.eval.task_busy", "Another task is running"
            )
            return
        self._show_task(task_id, tr_ui(_CTX, "noise.eval.task_progress", "Evaluating chart noise…"))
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
            "capture_sha256": getattr(frame, "source_sha256", None),
            "manifest_sha256": (
                self.state.calibration.manifest_sha256 if self.state.calibration else None
            ),
            "chart_id": self.chart_controls.chart_combo.currentData(),
            "neutral_sequence": list(ids),
            "noise_revision": revision,
            "baseline_only": baseline_only,
            "options": deepcopy(options),
            "regions": [
                {
                    "patch_id": p.patch_id,
                    "bounds_raw": [p.raw.x0, p.raw.y0, p.raw.x1, p.raw.y1],
                    "mask_sha256": hashlib.sha256(
                        np.ascontiguousarray(p.raw_selection).tobytes()
                    ).hexdigest()
                    if p.raw_selection is not None
                    else None,
                }
                for p in regions
            ],
        }
        self.noise_tab.clear_noise(
            tr_ui(
                _CTX,
                "noise.eval.computing",
                "Computing CFA statistics for the neutral scale…",
            )
        )

        def evaluate() -> dict:
            try:
                from scientific_raw.noise.chart_evaluation import evaluate_chart_frame
            except ModuleNotFoundError as exc:
                if exc.name == "sensor_noise_core":
                    raise RuntimeError(
                        tr_ui(
                            _CTX,
                            "noise.eval.missing_core",
                            "Missing sensor-noise-core; install the local package "
                            "packages/sensor-noise-core in the application environment to "
                            "evaluate noise.",
                        )
                    ) from exc
                raise
            return evaluate_chart_frame(
                frame,
                pattern,
                regions,
                manifest_path,
                options,
                cancelled=token.is_cancelled,
                **({"recipe_authorization": recipe_authorization} if recipe_authorization else {}),
            )

        worker = FunctionWorker(evaluate, signals_parent=self)
        self._track_task_worker(worker, task_id, is_cancelled=token.is_cancelled)

        def finished(result: dict) -> None:
            if (
                revision != self.state.noise_revision
                or generation != self._noise_generation
                or token.is_cancelled()
            ):
                return
            self.state.noise_analysis = result
            self.state.noise_analysis_status = "completed"
            self.noise_tab.show_noise(result)

        def failed(error: str) -> None:
            if (
                revision != self.state.noise_revision
                or generation != self._noise_generation
                or token.is_cancelled()
            ):
                return
            self.state.noise_analysis_status = "error"
            self.state.noise_analysis_error = error.splitlines()[0]
            self.noise_tab.clear_noise(self.state.noise_analysis_error)

        worker.signals.finished.connect(finished)
        worker.signals.error.connect(failed)
        self._submit_task_worker(worker, task_id)

    def _loupe_settings(self) -> SharpenSettings:
        p = self.state.params
        return SharpenSettings(
            amount=p.sharpen_amount,
            method=p.sharpen_method,
            radius=p.sharpen_radius,
            noise_threshold=p.sharpen_noise_threshold,
            halo_limit=p.sharpen_halo_limit,
        )

    def _open_loupe(self) -> None:
        """Show the loupe, developing the image if what it holds is missing or outdated."""
        if self.loupe_dialog is None:
            self.loupe_dialog = LoupeDialog(self._loupe_settings, self)
            self.loupe_dialog.update_requested.connect(self._start_loupe)
            self.loupe_dialog.cancel_requested.connect(self._cancel_loupe)
        if self._latest_preview is not None:
            self.loupe_dialog.set_preview(self._latest_preview.display_rgb_u8)
        self.loupe_dialog.show()
        self.loupe_dialog.raise_()
        self._check_loupe()
        if self.loupe_dialog.status == "ready":
            self.loupe_dialog.render_crop()
        elif self.loupe_dialog.status != "running":
            self._start_loupe()

    def _start_loupe(self) -> None:
        dialog = self.loupe_dialog
        try:
            request = loupe_request_from_state(self.state)
        except (ScientificRawError, ValueError, OSError) as exc:
            self._loupe_failed(str(exc))
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "loupe.task_name", "Preparing the 100% loupe"), origin="gui"
        )
        if task_id is None:
            self._loupe_failed(
                self._with_active_task(tr_ui(_CTX, "loupe.task_busy", "Another task is running"))
            )
            return
        token = self._loupe_token = CancellationToken()
        noise = (request.develop_options or {}).get("noise_options") or {}
        dialog.set_running(bool(noise.get("strength")) and noise.get("backend") == "cpu")
        scratch = self.state.scratch
        worker = FunctionWorker(
            lambda: build_loupe_base(request, scratch, token.is_cancelled), signals_parent=self
        )
        self._track_task_worker(worker, task_id, is_cancelled=token.is_cancelled)

        def finished(base: object) -> None:
            if token is not self._loupe_token or token.is_cancelled():
                base.close()
                return
            dialog.set_base(base)
            self._log(
                tr_ui(_CTX, "loupe.log_ready", "Loupe: image developed in {seconds} s.").format(
                    seconds=f"{dialog.elapsed():.1f}"
                )
            )
            self._check_loupe()

        def failed(error: str) -> None:
            if token is self._loupe_token and not token.is_cancelled():
                self._loupe_failed(error.splitlines()[0])

        worker.signals.finished.connect(finished)
        worker.signals.error.connect(failed)
        self._submit_task_worker(worker, task_id)

    def _cancel_loupe(self) -> None:
        """Stop a development still running; a loupe already shown stays as it is."""
        dialog = self.loupe_dialog
        if dialog is None or dialog.status != "running" or self._loupe_token is None:
            return
        self._loupe_token.cancel()
        dialog.set_status("cancelled")

    def _loupe_failed(self, message: str) -> None:
        self.loupe_dialog.set_status("error", message)
        self._log(message)

    def _check_loupe(self, *_args: object) -> None:
        """Sharpening changes repaint the crop; other development changes outdate the base."""
        dialog = self.loupe_dialog
        if dialog is None or dialog.base is None or dialog.status == "running":
            return
        try:
            current = loupe_request_from_state(self.state).fingerprint()
        except (ScientificRawError, ValueError, OSError):
            current = None
        dialog.set_status("ready" if current == dialog.base.fingerprint else "stale")
        dialog.schedule_render()

    def _discard_loupe(self, *_args: object) -> None:
        """A crop of another capture must never stay on screen."""
        if self._loupe_token is not None:
            self._loupe_token.cancel()
        if self.loupe_dialog is not None:
            self.loupe_dialog.clear()

    def _start_detail_analysis(self, *, origin: str = "gui") -> None:
        """Analyse the chosen stage in the background; the tab keeps the Cancel button."""
        try:
            request = request_from_state(
                self.state, self.detail_tab.stage(), self.detail_tab.window_size()
            )
        except (ScientificRawError, ValueError, OSError) as exc:
            self._detail_failed(str(exc))
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "detail.task_name", "Analyzing detail"), origin=origin
        )
        if task_id is None:
            self._detail_failed(
                self._with_active_task(tr_ui(_CTX, "detail.task_busy", "Another task is running"))
            )
            return
        token = self._detail_token = CancellationToken()
        self.state.detail_status, self.state.detail_error = "running", None
        self.detail_tab.set_status("running")
        scratch = self.state.scratch
        worker = FunctionWorker(
            lambda: run_detail_analysis(request, scratch=scratch, cancelled=token.is_cancelled),
            signals_parent=self,
        )
        self._track_task_worker(worker, task_id, is_cancelled=token.is_cancelled)

        def finished(analysis: object) -> None:
            if token is not self._detail_token or token.is_cancelled():
                return
            self.state.detail_analysis = analysis
            self.state.detail_status = "completed"
            self.detail_tab.show_analysis(analysis)
            self._check_detail_outdated()

        def failed(error: str) -> None:
            if token is self._detail_token and not token.is_cancelled():
                self._detail_failed(error.splitlines()[0])

        worker.signals.finished.connect(finished)
        worker.signals.error.connect(failed)
        self._submit_task_worker(worker, task_id)

    def _detail_failed(self, message: str) -> None:
        self.state.detail_status, self.state.detail_error = "error", message
        self.detail_tab.set_status("error", message)
        self._log(message)

    def _cancel_detail_analysis(self) -> None:
        if self._detail_token is None or self.state.detail_status != "running":
            return
        self._detail_token.cancel()
        self.state.detail_status = "cancelled"
        self.detail_tab.set_status("cancelled")

    def _discard_detail_analysis(self, *_args: object) -> None:
        """A map of another capture must never stay on screen."""
        if self._detail_token is not None:
            self._detail_token.cancel()
        self.state.detail_analysis = None
        self.state.detail_status, self.state.detail_error = "unavailable", None
        self.detail_tab.clear()

    def _check_detail_outdated(self, *_args: object) -> None:
        analysis = self.state.detail_analysis
        if analysis is None or self.state.detail_status == "running":
            return
        try:
            window = analysis.result.config.window
            current = request_from_state(self.state, analysis.stage, window).fingerprint()
        except (ScientificRawError, ValueError, OSError):
            current = None
        status = "completed" if current == analysis.fingerprint else "stale"
        self.state.detail_status = status
        self.detail_tab.set_status("ready" if status == "completed" else "stale")

    def _export_detail_analysis(self) -> None:
        analysis = self.state.detail_analysis
        if analysis is None or self.state.raw_path is None:
            return
        proposed = str(self.state.raw_path.with_name(f"{self.state.raw_path.stem}_detail.json"))
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr_ui(_CTX, "detail.export.title", "Export detail analysis"),
            proposed,
            tr_ui(_CTX, "detail.export.filter", "Detail analysis (*.json)"),
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        target = Path(path)
        existing = [p.name for p in export_paths(target) if p.exists()]
        if (
            existing
            and QMessageBox.question(
                self,
                tr_ui(_CTX, "detail.export.title", "Export detail analysis"),
                tr_ui(_CTX, "detail.export.overwrite", "Replace {files}?").format(
                    files=", ".join(existing)
                ),
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            written = export_analysis(
                analysis.result,
                target,
                preview=analysis.preview,
                preview_scale=analysis.preview_scale,
                map_name=self.detail_tab.map_name(),
                limits=self.detail_tab.limits(),
                opacity=self.detail_tab.opacity(),
                overwrite=True,
            )
        except (ScientificRawError, OSError, ValueError) as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "detail.export.failed", "Could not export"), str(exc)
            )
            return
        self.state.status_message.emit(
            tr_ui(_CTX, "detail.export.ok", "Detail analysis saved: {path}").format(
                path=written["json"]
            )
        )

    def _refresh_measurement_color(self) -> None:
        if self.measurements_table.table.rowCount():
            self._start_chart_measurement(switch_tab=False)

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
            if (
                self.state.chart_tone_nodes is not None
                or self.state.chart_exposure_gain is not None
            ):
                self.state.chart_tone_nodes = None
                self.state.chart_exposure_gain = None
                self.state.chart_tone_evidence = None
                need_preview = True

        wb_applied = self.state.chart_neutral is not None
        tone_applied = (
            self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        )
        has_measurement = (
            self._has_chart_measurements
            or self._calibration_inputs is not None
            or (self.state.recipe_authorization is not None and (wb_applied or tone_applied))
        )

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
                tr_ui(
                    _CTX,
                    "chart.strict_disabled",
                    "Calibrated (scientific) mode: chart adjustments disabled (candidates preserved).",
                )
            )
            self.state.preview_requested.emit()
        self.wb_tab.set_applied(wb_applied)
        self.oecf_tab.set_applied(tone_applied)

    def _notify_strict_apply_blocked(self) -> None:
        msg = tr_ui(
            _CTX,
            "chart.strict_blocked",
            "Calibrated (scientific) mode active: switch Mode to «Fine Tuning» in 1. Input & Calibration to apply.",
        )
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
            self._start_chart_measurement(switch_tab=False)

    def _apply_chart_wb(self, checked: bool) -> None:
        if checked and (
            self._wb_candidate is None
            or self._wb_evidence is None
            or self.state.params.mode != "standard"
        ):
            self._sync_chart_apply_controls()
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.wb.require_candidate",
                    "Chart WB requires a candidate and Fine Tuning mode",
                )
            )
            return
        self._drop_chart_tone()
        self.state.chart_neutral = self._wb_candidate if checked else None
        self.state.chart_wb_evidence = self._wb_evidence if checked else None
        self._sync_chart_apply_controls()
        self.state.preview_requested.emit()

    def _drop_chart_tone(self) -> None:
        had_applied = (
            self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        )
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
        had_applied = (
            self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        )
        self._drop_chart_tone()
        if not had_applied and self._has_chart_measurements and self._latest_preview is not None:
            self._start_chart_measurement(switch_tab=False)

    def _apply_chart_tone(self, checked: bool) -> None:
        if checked and (
            self._tone_candidate is None
            or self._tone_evidence is None
            or self.state.params.mode != "standard"
        ):
            self._sync_chart_apply_controls()
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.tone.require_candidate",
                    "Tone curve or gain requires a candidate and Fine Tuning mode",
                )
            )
            return
        if not checked:
            self.state.chart_tone_nodes = None
            self.state.chart_exposure_gain = None
            self.state.chart_tone_evidence = None
        elif isinstance(self._tone_candidate, ExposureDiagnostic):
            self.state.params.apply_tone_curve = False
            self.state.chart_tone_nodes = None
            self.state.chart_exposure_gain = float(self._tone_candidate.gain)
            self.state.chart_tone_evidence = self._tone_evidence
        else:
            self.state.params.apply_tone_curve = False
            self.state.chart_exposure_gain = None
            self.state.chart_tone_nodes = (
                self._tone_candidate.input_y,
                self._tone_candidate.output_y,
            )
            self.state.chart_tone_evidence = self._tone_evidence
        self.tone_section.sync_from_state()
        self._sync_chart_apply_controls()
        self.state.preview_requested.emit()

    def _start_chart_diagnostic(self, kind: str, *, origin: str = "gui") -> str | None:
        """Run chart fitting on a worker; Qt widgets are only touched here and in the callback."""
        inputs = self._calibration_inputs
        frame = self.preview_service._cached_frame
        insp = self.preview_service._cached_insp
        pattern = self.preview_service._cached_pattern
        if inputs is None or frame is None or insp is None or pattern is None:
            (self._diagnose_wb if kind == "wb" else self._diagnose_tonal)()
            return
        _, reference, sequence = inputs
        if reference is None or not sequence:
            (self._diagnose_wb if kind == "wb" else self._diagnose_tonal)()
            return
        if (kind == "wb" and self.state.chart_neutral is not None) or (
            kind == "tone"
            and (
                self.state.chart_tone_nodes is not None
                or self.state.chart_exposure_gain is not None
            )
        ):
            (self._diagnose_wb if kind == "wb" else self._diagnose_tonal)()
            return
        task_name = (
            tr_ui(_CTX, "chart.diag.task_wb", "Calculating white balance")
            if kind == "wb"
            else tr_ui(_CTX, "chart.diag.task_tone", "Calculating tone")
        )
        task_id = self.state.tasks.begin(
            task_name, origin=origin, kind=CHART_WB if kind == "wb" else CHART_TONE
        )
        if task_id is None:
            self.state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "chart.diag.msg_task_busy",
                    "Another task is in progress; wait for it to finish.",
                )
            )
            return
        if kind == "wb":
            self._wb_candidate = None
            self._wb_evidence = None
        else:
            self._tone_candidate = None
            self._tone_evidence = None
        self._sync_chart_apply_controls()
        self._show_task(task_id, f"{task_name}…")
        raw_path = self.state.raw_path
        manifest_path, profile_path = self.state.manifest_path, self.state.profile_path
        wb_mode = self.state.params.wb_mode
        color_source = self.state.engine_color_source()
        exposure = self.state.params.exposure_ev
        neutral_override = self.state.chart_neutral
        patches = tuple(self._chart_patches)
        generation, parameters = self._preview_generation, asdict(self.state.params)

        def calculate() -> tuple:
            try:
                if exposure != 0:
                    raise ValueError("set preview exposure to 0 EV before diagnostics")
                if (
                    frame.sensor.black_level_per_plane is None
                    or frame.sensor.white_level_per_plane is None
                ):
                    raise ValueError("missing per-plane RAW levels")
                manifest, manifest_sha, profile, _ = _resolve_profile_inputs(
                    manifest_path,
                    profile_path,
                    sensor=frame.sensor,
                    mode="standard",
                    color_source=color_source,
                )
                if profile is None:
                    raise ValueError("missing camera profile")
                initial = neutral_override if kind == "tone" else None
                if initial is None:
                    initial = _resolve_wb_neutral(
                        wb_mode,
                        manifest=manifest,
                        profile=profile,
                        camera_whitebalance=insp.camera_whitebalance,
                    )
                if initial is None:
                    initial = profile.effective_camera_neutral
                if initial is None:
                    raise ValueError("missing explicit effective neutral")
                masks = frame.buffer.masks
                invalid = masks.invalid if masks is not None else None
                saturated = masks.saturated if masks is not None else None
                if kind == "tone":
                    value = estimate_chart_tone(
                        frame.buffer.data,
                        pattern,
                        patches,
                        sequence,
                        reference,
                        profile,
                        initial,
                        frame.sensor.black_level_per_plane,
                        frame.sensor.white_level_per_plane,
                        already_linear=True,
                        invalid_mask=invalid,
                        saturated_mask=saturated,
                    )
                else:
                    ratios = np.asarray(initial, dtype=np.float64)[[0, 2]] / initial[1]
                    lower, upper = tuple(ratios / 10), tuple(ratios * 10)
                    candidate, used, rejected = estimate_chart_wb(
                        frame.buffer.data,
                        pattern,
                        patches,
                        sequence,
                        reference,
                        profile,
                        initial,
                        frame.sensor.black_level_per_plane,
                        frame.sensor.white_level_per_plane,
                        already_linear=True,
                        lower_ratios=lower,
                        upper_ratios=upper,
                        invalid_mask=invalid,
                        saturated_mask=saturated,
                    )
                    impact = predict_wb_delta_e_impact(
                        frame.buffer.data,
                        pattern,
                        patches,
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
                    value = (candidate, used, rejected, impact)
                return (manifest_sha, profile.profile_sha256, value, None)
            except (
                ScientificRawError,
                OSError,
                ValueError,
                TypeError,
                KeyError,
                np.linalg.LinAlgError,
            ) as exc:
                return (None, None, None, exc)

        worker = FunctionWorker(calculate, signals_parent=self)

        def ready(computed: tuple) -> None:
            if (
                self._closed
                or self.state.raw_path != raw_path
                or self._calibration_inputs is not inputs
                or self._preview_generation != generation
                or asdict(self.state.params) != parameters
                or self.state.chart_neutral != neutral_override
                or self.state.manifest_path != manifest_path
                or self.state.profile_path != profile_path
                or tuple(map(id, self._chart_patches)) != tuple(map(id, patches))
            ):
                self._finish_task(
                    task_id, tr_ui(_CTX, "task.discarded", "Result discarded: session changed")
                )
                return
            try:
                (self._diagnose_wb if kind == "wb" else self._diagnose_tonal)(_computed=computed)
            except Exception as exc:
                self._finish_task(task_id, str(exc))
                self.state.error_occurred.emit(str(exc))
                return
            candidate = self._wb_candidate if kind == "wb" else self._tone_candidate
            error = (
                str(computed[3])
                if computed[3]
                else (
                    tr_ui(
                        _CTX, "diag.no_valid_candidate", "Diagnostics returned no valid candidate"
                    )
                    if candidate is None
                    else None
                )
            )
            self._finish_task(task_id, error)

        worker.signals.finished.connect(ready)
        worker.signals.error.connect(
            lambda message: (
                self._finish_task(
                    task_id,
                    message.splitlines()[0],
                    status="cancelled" if worker.cancelled else None,
                ),
                self.state.error_occurred.emit(message),
            )
        )
        self._submit_task_worker(worker, task_id)
        return task_id

    def _diagnose_tonal(self, *, _computed: tuple | None = None) -> None:
        if self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.tone.disable_first",
                    "Disable tone adjustment and re-measure before recalculating",
                )
            )
            return
        if self._calibration_inputs is None:
            if (
                self._has_chart_measurements
                and self._latest_preview is None
                and self.state.raw_path is not None
            ):
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.wait_preview",
                        "Updating preview; wait for it to finish before diagnosing",
                    )
                )
            else:
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.measure_first",
                        "First measure the chart with a compatible profile and reference",
                    )
                )
            return
        measurements, reference, sequence = self._calibration_inputs
        if reference is None or not sequence:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.tone.unavailable_ref",
                    "Tone diagnostics unavailable: missing reference or neutral sequence",
                )
            )
            return
        tone_model = self.tone_section.chart_model()
        frame = self.preview_service._cached_frame
        insp = self.preview_service._cached_insp
        pattern = self.preview_service._cached_pattern
        curve = None
        points: list[dict] = []
        fit = None
        fallback_reason: str | None = None
        try:
            if self.state.params.exposure_ev != 0:
                raise ValueError("set preview exposure to 0 EV before computing the curve")
            if (
                frame is None
                or insp is None
                or pattern is None
                or frame.sensor.black_level_per_plane is None
                or frame.sensor.white_level_per_plane is None
            ):
                raise ValueError("missing per-plane RAW levels")
            if _computed is not None and _computed[3] is not None:
                raise _computed[3]
            manifest, manifest_sha, profile, _ = _resolve_profile_inputs(
                self.state.manifest_path,
                self.state.profile_path,
                sensor=frame.sensor,
                mode="standard",
                color_source=self.state.engine_color_source(),
            )
            if profile is None:
                raise ValueError("missing camera profile")
            if _computed is not None and (
                manifest_sha != _computed[0] or profile.profile_sha256 != _computed[1]
            ):
                raise ValueError("profile or manifest changed during diagnostics")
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
                raise ValueError("missing explicit effective neutral")

            masks = frame.buffer.masks
            invalid = masks.invalid if masks is not None else None
            saturated = masks.saturated if masks is not None else None
            fit, curve, points, used, rejected, curve_error = (
                _computed[2]
                if _computed is not None
                else estimate_chart_tone(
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
            )
            if tone_model == "scalar_gain":
                curve = None
            message = tr_ui(
                _CTX,
                "diag.tone.summary",
                "Tone diagnostics (CFA float64, L* cauchy): gain {gain}; "
                "RMSE Y {rmse_before} → {rmse_after}; "
                "{used_count} patches used, {rejected_count} excluded. "
                "Not applied; saturation excluded and final render unverified.",
            ).format(
                gain=f"{fit.gain:.6g}",
                rmse_before=f"{fit.rmse_before:.6g}",
                rmse_after=f"{fit.rmse_after:.6g}",
                used_count=len(used),
                rejected_count=len(rejected),
            )
            apply_hint = (
                tr_ui(
                    _CTX,
                    "diag.tone.hint_calibrated",
                    "enable «Apply Tone» in Fine Tuning mode.",
                )
                if self.state.params.mode == "standard"
                else tr_ui(
                    _CTX,
                    "diag.hint_switch_mode",
                    "switch Mode to «Fine Tuning» in 1. Input & Calibration to apply.",
                )
            )
            if tone_model == "scalar_gain":
                evidence = self._chart_evidence(list(used))
                if (
                    _computed is not None
                    and (evidence["manifest_sha256"], evidence["profile_sha256"]) != _computed[:2]
                ):
                    raise ValueError("profile or manifest changed during diagnostics")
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
                message += " " + tr_ui(
                    _CTX,
                    "diag.tone.scalar_note",
                    "Selected model: scalar gain ({gain}×); {hint} Linear RAW assumed and "
                    "final demosaicing unverified.",
                ).format(gain=f"{fit.gain:.6g}", hint=apply_hint)
            elif curve is not None:
                evidence = self._chart_evidence(list(used))
                if (
                    _computed is not None
                    and (evidence["manifest_sha256"], evidence["profile_sha256"]) != _computed[:2]
                ):
                    raise ValueError("profile or manifest changed during diagnostics")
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
                message += " " + tr_ui(
                    _CTX,
                    "diag.tone.curve_note",
                    "Candidate curve: {levels} levels, measured range [{y0}, {y1}]; explicit "
                    "proportional extrapolation; {hint} Linear RAW assumed and final "
                    "demosaicing unverified.",
                ).format(
                    levels=len(curve.input_y),
                    y0=f"{curve.input_y[0]:.6g}",
                    y1=f"{curve.input_y[-1]:.6g}",
                    hint=apply_hint,
                )
            else:
                message += " " + tr_ui(
                    _CTX,
                    "diag.tone.curve_unavailable",
                    "Candidate curve unavailable: {reason}.",
                ).format(reason=curve_error)
        except (OSError, ValueError, KeyError, ScientificRawError) as exc:
            fallback_reason = str(exc)

        if fit is None:
            _, points = graph_data(measurements, reference, sequence)
            try:
                fit = fit_perceptual_exposure(
                    [p["measured_y"] for p in points], [p["reference_y"] for p in points]
                )
            except ValueError as exc:
                detail = fallback_reason or str(exc)
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.tone.unavailable_detail",
                        "Tone diagnostics unavailable: {detail}",
                    ).format(detail=detail)
                )
                return
            message = tr_ui(
                _CTX,
                "diag.tone.provisional",
                "Provisional tone diagnostics: gain {gain}; RMSE Y {rmse_before} → "
                "{rmse_after}; {count} patches. Not applied; saturation and final render "
                "unverified. Candidate curve unavailable: {reason}.",
            ).format(
                gain=f"{fit.gain:.6g}",
                rmse_before=f"{fit.rmse_before:.6g}",
                rmse_after=f"{fit.rmse_after:.6g}",
                count=fit.count,
                reason=fallback_reason,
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
            pred_val = (
                de_impact["mean_curve"]
                if de_impact.get("mean_curve") is not None
                else de_impact["mean_gain"]
            )
            message += " " + tr_ui(
                _CTX,
                "chart.diag.tone_predicted_worse",
                "Not recommended: it worsens the predicted global ΔE00 "
                "({before:.3f} → {after:.3f} over {count} patches).",
                before=de_impact["mean_before"],
                after=pred_val,
                count=de_impact["count"],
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
            applied=(
                self.state.chart_tone_nodes is not None
                or self.state.chart_exposure_gain is not None
            ),
        )
        self.preview_tabs.setCurrentWidget(self.oecf_tab)

    def _diagnose_wb(self, *, _computed: tuple | None = None) -> None:
        if self.state.chart_neutral is not None:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.wb.disable_first",
                    "Disable candidate WB and re-measure before recalculating",
                )
            )
            return
        if self._calibration_inputs is None:
            if (
                self._has_chart_measurements
                and self._latest_preview is None
                and self.state.raw_path is not None
            ):
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.wait_preview",
                        "Updating preview; wait for it to finish before diagnosing",
                    )
                )
            else:
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.measure_first",
                        "First measure the chart with a compatible profile and reference",
                    )
                )
            return
        measurements, reference, sequence = self._calibration_inputs
        if reference is None or not sequence:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.wb.unavailable_ref",
                    "WB unavailable: missing reference or neutral sequence",
                )
            )
            return
        by_id = {ident: color for ident, _, color in measurements}
        residuals = [
            by_id[ident]["lab"][1:] - reference.labs[ident][1:]
            for ident in sequence
            if ident in by_id and ident in reference.labs and by_id[ident].get("lab") is not None
        ]
        if len(residuals) < 2:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.wb.need_two_patches",
                    "WB unavailable: at least two matched neutral patches are required",
                )
            )
            return
        import numpy as np

        mean = np.mean(residuals, axis=0)
        summary = (
            tr_ui(
                _CTX,
                "diag.wb.provisional",
                "Provisional WB diagnostics: mean Δa* {da}, mean Δb* {db}; {count} patches.",
            ).format(da=f"{mean[0]:.4g}", db=f"{mean[1]:.4g}", count=len(residuals))
            + " "
        )
        candidate = None
        used = None
        initial = None
        wb_de_impact = None
        try:
            if self.state.params.exposure_ev != 0:
                raise ValueError("set preview exposure to 0 EV before computing WB")
            frame = self.preview_service._cached_frame
            insp = self.preview_service._cached_insp
            pattern = self.preview_service._cached_pattern
            if (
                frame is None
                or insp is None
                or pattern is None
                or frame.sensor.black_level_per_plane is None
                or frame.sensor.white_level_per_plane is None
            ):
                raise ValueError("missing RAW, CFA phase, or per-plane levels")
            if _computed is not None and _computed[3] is not None:
                raise _computed[3]
            manifest, manifest_sha, profile, _ = _resolve_profile_inputs(
                self.state.manifest_path,
                self.state.profile_path,
                sensor=frame.sensor,
                mode="standard",
                color_source=self.state.engine_color_source(),
            )
            if profile is None:
                raise ValueError("missing camera profile")
            if _computed is not None and (
                manifest_sha != _computed[0] or profile.profile_sha256 != _computed[1]
            ):
                raise ValueError("profile or manifest changed during diagnostics")
            initial = _resolve_wb_neutral(
                self.state.params.wb_mode,
                manifest=manifest,
                profile=profile,
                camera_whitebalance=insp.camera_whitebalance,
            )
            if initial is None:
                initial = profile.effective_camera_neutral
            if initial is None:
                raise ValueError("missing explicit effective neutral")
            ratios = np.asarray(initial, dtype=np.float64)[[0, 2]] / initial[1]
            lower, upper = tuple(ratios / 10), tuple(ratios * 10)
            invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
            saturated = frame.buffer.masks.saturated if frame.buffer.masks is not None else None
            candidate, used, rejected = (
                _computed[2][:3]
                if _computed is not None
                else estimate_chart_wb(
                    frame.buffer.data,
                    pattern,
                    self._chart_patches,
                    sequence,
                    reference,
                    profile,
                    initial,
                    frame.sensor.black_level_per_plane,
                    frame.sensor.white_level_per_plane,
                    already_linear=True,
                    lower_ratios=lower,
                    upper_ratios=upper,
                    invalid_mask=invalid,
                    saturated_mask=saturated,
                )
            )
            wb_de_impact = (
                _computed[2][3]
                if _computed is not None
                else predict_wb_delta_e_impact(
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
            )
            evidence = self._chart_evidence(list(used))
            if (
                _computed is not None
                and (evidence["manifest_sha256"], evidence["profile_sha256"]) != _computed[:2]
            ):
                raise ValueError("profile or manifest changed during diagnostics")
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
                tr_ui(
                    _CTX,
                    "diag.wb.hint_calibrated",
                    "enable «Apply WB» to apply in Fine Tuning mode.",
                )
                if self.state.params.mode == "standard"
                else tr_ui(
                    _CTX,
                    "diag.hint_switch_mode",
                    "switch Mode to «Fine Tuning» in 1. Input & Calibration to apply.",
                )
            )
            summary += tr_ui(
                _CTX,
                "diag.wb.candidate_note",
                "Candidate neutral {neutral}; {used_count} patches used, {rejected_count} excluded; "
                "search bounds 0.1×–10× initial neutral; robust soft_l1 loss and tapered weight "
                "in shadows (Y<0.18). Assumes linear RAW and scalar black level, unverified; "
                "{hint} Not validated with final demosaicing.",
            ).format(
                neutral=candidate.neutral,
                used_count=len(used),
                rejected_count=len(rejected),
                hint=apply_hint,
            )
            if wb_de_impact is not None and wb_de_impact.get("worsens_global"):
                summary += " " + tr_ui(
                    _CTX,
                    "diag.wb.not_recommended",
                    "Not recommended: global ΔE00 {mean_before} → {mean_after} "
                    "(max {max_before} → {max_after} across {count} patches).",
                ).format(
                    mean_before=f"{wb_de_impact['mean_before']:.3f}",
                    mean_after=f"{wb_de_impact['mean_after']:.3f}",
                    max_before=f"{wb_de_impact['max_before']:.3f}",
                    max_after=f"{wb_de_impact['max_after']:.3f}",
                    count=wb_de_impact["count"],
                )
        except (ScientificRawError, OSError, ValueError, TypeError, np.linalg.LinAlgError) as exc:
            candidate = None
            used = None
            wb_de_impact = None
            summary += tr_ui(
                _CTX,
                "diag.wb.unavailable_reason",
                "WB candidate unavailable: {exc}. Not applied.",
            ).format(exc=exc)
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
        self.wb_tab.show_diagnosis(wb_data, summary, applied=self.state.chart_neutral is not None)
        self.preview_tabs.setCurrentWidget(self.wb_tab)

    def _chart_evidence(self, patch_ids: list[str]) -> dict:
        frame = self.preview_service._cached_frame
        if frame is None or frame.source_sha256 is None:
            raise ValueError("the capture hash is missing")
        _, manifest_hash, profile, _ = _resolve_profile_inputs(
            self.state.manifest_path,
            self.state.profile_path,
            sensor=frame.sensor,
            mode="standard",
            color_source=self.state.engine_color_source(),
        )
        if profile is None or profile.profile_sha256 is None:
            raise ValueError("the profile hash is missing")
        wanted = set(patch_ids)
        return {
            "capture_sha256": frame.source_sha256,
            "manifest_sha256": manifest_hash,
            "profile_sha256": profile.profile_sha256,
            "reference_sha256": self.chart_controls.cgats_table.sha256
            if self.chart_controls.cgats_table
            else manifest_hash,
            "catalog_sha256": self.chart_controls.catalog.sha256
            if self.chart_controls.catalog
            else None,
            "chart_id": self.chart_controls.chart_combo.currentData(),
            "chart_orientation": self.chart_controls.orientation(),
            "reference_mapping": "numeric_order_or_classic_coordinate",
            "reference_illuminant": "D50",
            "reference_observer": "CIE_1931_2",
            "reference_white_xyz": self._calibration_inputs[1].white_xyz.tolist()
            if self._calibration_inputs and self._calibration_inputs[1]
            else None,
            "raw_assumption": "linearization_unverified_scalar_black",
            "sampling_fraction": 0.6,
            "coordinate_system": "RAW_VISIBLE",
            "preview_to_raw_scale": 2,
            "visible_shape": list(frame.buffer.data.shape),
            "cfa_pattern_visible": [list(row) for row in self.preview_service._cached_pattern],
            "patches": [
                {
                    "id": p.patch_id,
                    "sampling_polygon_preview": [list(v) for v in p.sampling_polygon],
                    "raw_bounds": [p.raw.x0, p.raw.y0, p.raw.x1, p.raw.y1],
                    "selection_mask_sha256": hashlib.sha256(p.raw_selection.tobytes()).hexdigest(),
                }
                for p in self._chart_patches
                if p.patch_id in wanted
            ],
        }

    def _schedule_preview(self) -> None:
        self._clear_point_samples()
        self._calibration_inputs = None
        self._preview_generation += 1
        self._latest_preview = None
        if self._has_chart_measurements and self._chart_patches and self.state.raw_path is not None:
            self.measurements_table.clear_measurements(
                tr_ui(
                    _CTX, "preview.remeasure_pending", "Updating preview; re-measurement pending..."
                )
            )
        else:
            msg = tr_ui(_CTX, "preview.settings_changed", "Settings changed; please re-measure.")
            self.measurements_table.clear_measurements(msg)
            self.delta_tab.clear_plot(msg)
            self.oecf_tab.clear_plot(msg, drop_diagnosis=True)
            self.wb_tab.clear_plot(msg, drop_diagnosis=True)
        if self.state.raw_path is not None and not self.input_section.suppress_auto_preview:
            self.statusBar().showMessage(tr_ui(_CTX, "preview.updating", "Updating preview…"))
            self._preview_timer.start()

    def _run_fast_preview(self, *, origin: str = "gui") -> str | None:
        if self.state.calibration_validation_pending:
            return
        raw_path = self.state.raw_path
        if raw_path is None:
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "preview.task_name", "Generating preview"), origin=origin, kind=PREVIEW
        )
        if task_id is None:
            self._preview_deferred = True
            return
        self._show_task(task_id, tr_ui(_CTX, "preview.task_progress", "Generating preview…"))
        self._preview_generation += 1
        gen = self._preview_generation
        p = self.state.params
        self._log(
            tr_ui(
                _CTX,
                "preview.log.requested",
                "Fast preview requested: RAW={raw_name}, WB={wb_mode}, exposure={ev} EV; "
                "algorithm=superpixel",
            ).format(raw_name=raw_path.name, wb_mode=p.wb_mode, ev=p.exposure_ev)
        )

        worker = FunctionWorker(
            render_stored_preview,
            self.preview_service,
            self.state.scratch,
            raw_path,
            manifest_path=self.state.manifest_path,
            profile_path=self.state.profile_path,
            color_source=self.state.engine_color_source(),
            **(
                {"recipe_authorization": self.state.recipe_authorization}
                if self.state.recipe_authorization
                else {}
            ),
            wb_mode=p.wb_mode,
            exposure_ev=p.exposure_ev,
            camera_neutral_override=self.state.chart_neutral,
            chart_tone_nodes=self.state.chart_tone_nodes,
            chart_exposure_gain=self.state.chart_exposure_gain,
            lca_enabled=lca_active(p),
            lca_options=lca_options_from_parameters(p),
            apply_hue_sat_map=p.apply_hue_sat_map,
            apply_look_table=p.apply_look_table,
            apply_tone_curve=p.apply_tone_curve,
            apply_baseline_exposure=p.apply_baseline_exposure,
            **self._preview_lens_kwargs(),
            **({"lens_draft": True} if self.state.lens_draft else {}),
            backend=compute_device(),
            signals_parent=self,
        )
        self._track_task_worker(worker, task_id)
        worker.signals.finished.connect(lambda res: self._on_preview_ready(gen, res))
        baseline_requested = p.apply_baseline_exposure
        worker.signals.error.connect(
            lambda message: self._on_preview_error(gen, baseline_requested, message)
        )
        self._submit_task_worker(worker, task_id)
        return task_id

    def _on_preview_error(self, generation: int, baseline_requested: bool, message: str) -> None:
        if generation != self._preview_generation:
            return
        first_line = message.splitlines()[0] if message else ""
        missing_baseline = first_line.startswith(
            (
                "[MISSING_CALIBRATION_CONTEXT] CATALOG_BASELINE_EXPOSURE_UNAVAILABLE:",
                "[MISSING_CALIBRATION_CONTEXT] CATALOG_BASELINE_EXPOSURE_NOT_DOWNLOADED:",
            )
        )
        if baseline_requested and self.state.params.apply_baseline_exposure and missing_baseline:
            self.state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "preview.baseline_unavailable_disabled",
                    "BaselineExposure is unavailable or ambiguous for this camera. "
                    "It has been turned off; the preview will be regenerated without it.",
                )
            )
            if self.color_section.baseline_check.isChecked():
                self.color_section.baseline_check.setChecked(False)
            else:
                self.state.params.apply_baseline_exposure = False
                self.state.notify_params_changed(refresh_preview=True)
            return
        self.state.error_occurred.emit(message)

    def _on_preview_ready(self, generation: int, result: PreviewResult) -> None:
        if generation != self._preview_generation:
            return
        self._latest_preview = result
        if result.backend != self._logged_preview_backend:
            self._logged_preview_backend = result.backend
            self._log(
                tr_ui(_CTX, "preview.log.backend", "Preview computed on: {backend}").format(
                    backend=result.backend.upper()
                )
            )
        self.lca_tab.show_diagnostics(result.lca_diagnostics)
        self.optics_section.show_lens_diagnostics(result.lens_diagnostics)
        reset_zoom = not self._has_preview_image
        self._has_preview_image = True
        self.preview_canvas.set_image(result.display_rgb_u8, reset_zoom=reset_zoom)
        if self.loupe_dialog is not None:
            self.loupe_dialog.set_preview(result.display_rgb_u8)
        self.histogram.update_from_rgb(
            result.linear_rgb,
            below_zero_fraction=result.below_zero_fraction,
            above_one_fraction=result.above_one_fraction,
            xyz_d50=result.xyz_d50,
        )
        h, w = result.display_rgb_u8.shape[:2]
        lca = result.lca_diagnostics
        if lca is None:
            lca_label = tr_ui(_CTX, "preview.lca.disabled", "LCA disabled")
        elif lca.get("applied"):
            lca_label = tr_ui(_CTX, "preview.lca.applied", "LCA applied")
            if lca.get("status") == "CORRECTION_APPLIED_LOCAL_EVIDENCE":
                lca_label += " " + tr_ui(_CTX, "preview.lca.local_evidence", "(local evidence)")
        else:
            lca_label = tr_ui(_CTX, "preview.lca.not_applied", "LCA not applied ({status})").format(
                status=lca.get(
                    "status", tr_ui(_CTX, "preview.lca.no_diagnostics", "no diagnostics")
                )
            )
        self._log(
            tr_ui(
                _CTX,
                "preview.log.completed",
                "Preview completed: {w}×{h} px; fraction < 0: {below}, fraction > 1: {above}; {lca}",
            ).format(
                w=w,
                h=h,
                below=f"{result.below_zero_fraction:.6g}",
                above=f"{result.above_one_fraction:.6g}",
                lca=lca_label,
            )
        )
        self.zoom_bar.set_status_text(
            tr_ui(
                _CTX,
                "preview.zoom.status",
                "Fast preview (superpixel): {w}×{h} px · {lca}",
            ).format(w=w, h=h, lca=lca_label)
        )
        self.zoom_bar.set_low_quality_warning(True)
        self.statusBar().showMessage(
            tr_ui(_CTX, "preview.status.updated", "Preview updated: {lca}.").format(lca=lca_label)
        )
        if self._has_chart_measurements and self._chart_patches:
            self._start_chart_measurement(switch_tab=False)

    def _on_agent_tool_started(self, tool_name: str, stage: str) -> None:
        key = (tool_name, stage)
        self._active_agent_tools[key] = self._active_agent_tools.get(key, 0) + 1
        self._record_agent_tool(tr_ui(_CTX, "agent.status.started", "Started"), tool_name, stage)

    def _on_agent_tool_finished(self, tool_name: str, stage: str, succeeded: bool) -> None:
        key = (tool_name, stage)
        count = self._active_agent_tools.get(key, 0)
        if count > 1:
            self._active_agent_tools[key] = count - 1
        else:
            self._active_agent_tools.pop(key, None)
        status_text = (
            tr_ui(_CTX, "agent.status.finished", "Finished")
            if succeeded
            else tr_ui(_CTX, "agent.status.failed", "Failed")
        )
        self._record_agent_tool(status_text, tool_name, stage)

    def _record_agent_tool(self, status: str, tool_name: str, stage: str) -> None:
        active = [
            f"{name} ({task_stage})" + (f" ×{count}" if count > 1 else "")
            for (name, task_stage), count in self._active_agent_tools.items()
        ]
        self.agent_current_label.setText(
            tr_ui(_CTX, "agent.active_tasks", "Active tasks: {tasks}").format(
                tasks=", ".join(active) or tr_ui(_CTX, "agent.none", "none")
            )
        )
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.agent_history_view.appendPlainText(f"[{timestamp}] {status}: {tool_name} ({stage})")

    def _on_toggle_mcp_server(self, enabled: bool) -> None:
        if enabled:
            try:
                self.mcp_bridge.start_server()
            except Exception as exc:  # noqa: BLE001
                self._log(
                    tr_ui(
                        _CTX, "mcp.start_error", "[MCP Error] Could not start MCP server: {exc}"
                    ).format(exc=exc)
                )
                self.mcp_toggle_action.blockSignals(True)
                self.mcp_toggle_action.setChecked(False)
                self.mcp_toggle_action.blockSignals(False)
        else:
            self.mcp_bridge.stop_server()

    def _on_mcp_state_changed(self, running: bool, url: str) -> None:
        self.mcp_status_label.setText(
            tr_ui(_CTX, "status.mcp.active", "MCP: Active ({url})").format(url=url)
            if running
            else tr_ui(_CTX, "status.mcp.inactive", "MCP: Inactive")
        )

    def _on_mcp_agent_activity(self, tool_name: str) -> None:
        if self.mcp_bridge.is_running:
            self.mcp_status_label.setText(
                tr_ui(
                    _CTX,
                    "status.mcp.active_tool",
                    "MCP: Active ({url}) · Last action: {tool_name}",
                ).format(url=self.mcp_bridge.http_url, tool_name=tool_name)
            )

    def _open_knowledge_auth_dialog(self) -> None:
        dlg = KnowledgeAuthDialog(self.auth_manager, parent=self)
        dlg.exec()
        self._apply_kb_auth_snapshot(self.auth_manager.get_snapshot())

    def _logout_knowledge_db(self) -> None:
        snap = self.auth_manager.logout(clear_persisted=True)
        self._apply_kb_auth_snapshot(snap)
        self._log(tr_ui(_CTX, "kb.signed_out", "[Knowledge DB] Signed out."))

    def _on_knowledge_auth_event(self, snap: KnowledgeAuthSnapshot) -> None:
        self._kb_auth_changed_signal.emit(snap)

    def _apply_kb_auth_snapshot(self, snap: KnowledgeAuthSnapshot) -> None:
        if snap.authenticated:
            self.kb_status_label.setText(f"KB: {snap.username} ({snap.default_channel})")
            self.kb_status_label.setToolTip(
                tr_ui(
                    _CTX,
                    "kb.tooltip.authenticated",
                    "Server: {server}\nRole: {role} | Visibilities: {vis}\nExpires: {expires}",
                ).format(
                    server=snap.server_url,
                    role=snap.role,
                    vis=", ".join(snap.allowed_visibilities),
                    expires=snap.effective_expires_at_utc
                    or tr_ui(_CTX, "kb.expires_never", "no limit"),
                )
            )
            self.kb_logout_action.setEnabled(True)
        elif snap.status == "expired":
            self.kb_status_label.setText(tr_ui(_CTX, "status.kb.expired", "KB: Session expired"))
            self.kb_status_label.setToolTip(
                snap.expired_reason
                or tr_ui(
                    _CTX,
                    "kb.tooltip.expired",
                    "Token has expired; sign in again.",
                )
            )
            self.kb_logout_action.setEnabled(True)
        else:
            self.kb_status_label.setText(
                tr_ui(_CTX, "status.kb.unauthenticated", "KB: Not authenticated")
            )
            self.kb_status_label.setToolTip(
                tr_ui(
                    _CTX,
                    "kb.tooltip.unauthenticated",
                    "Sign in via AI Agent (MCP) -> Knowledge DB Authentication...",
                )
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
        self._log(
            tr_ui(
                _CTX,
                "mcp.config_copied",
                "[MCP] Client configuration copied to clipboard:\n{text}",
            ).format(text=text)
        )

    def _work_in_progress(self) -> list[str]:
        """What closing the window would cut short."""
        reasons = []
        active = self.state.tasks.snapshot()["active"]
        if active is not None and active["kind"] == EXPORT:
            reasons.append(
                tr_ui(
                    _CTX, "close.export_running", "An export is running and may be left unfinished."
                )
            )
        batch = self.mcp_bridge.controller.batch_manager.get_status()["active"]
        if batch is not None and batch["status"] not in ("completed", "failed", "cancelled"):
            reasons.append(
                tr_ui(_CTX, "close.batch_running", "A batch is running and will be cancelled.")
            )
        return reasons

    def _confirm_close(self) -> bool:
        reasons = self._work_in_progress()
        if not reasons:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            tr_ui(_CTX, "close.title", "Work in progress"),
            "\n".join([*reasons, tr_ui(_CTX, "close.question", "Close anyway?")]),
            buttons.Yes | buttons.No,
            buttons.No,
        )
        return answer == buttons.Yes

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._confirm_close():
            event.ignore()
            return
        self._closed = True
        window_settings.save(window_settings.GEOMETRY_KEY, self.saveGeometry())
        self._preview_timer.stop()
        self._task_dialog_delay.stop()
        if self._detail_token is not None:
            self._detail_token.cancel()
        self._discard_loupe()
        self.auth_manager.remove_listener(self._kb_auth_listener)
        if hasattr(self, "_batch_listener"):
            self.mcp_bridge.controller.batch_manager.remove_listener(self._batch_listener)
            self.mcp_bridge.controller.batch_manager.cancel_job()
            self.mcp_bridge.controller.batch_manager.wait_for_done(timeout_s=2.0)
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

        from scientific_raw.scratch import (
            ScratchSession,
            configured_directory,
            save_directory,
            validate_directory,
        )

        dialog = QDialog(self)
        dialog.setWindowTitle(tr_ui(_CTX, "prefs.title", "Options"))
        layout = QFormLayout(dialog)
        row = QHBoxLayout()
        directory_edit = QLineEdit(str(configured_directory()))
        browse = QPushButton(tr_ui(_CTX, "prefs.browse", "Browse…"))
        row.addWidget(directory_edit)
        row.addWidget(browse)
        layout.addRow(tr_ui(_CTX, "prefs.temp_dir.label", "Temporary directory:"), row)
        info_label = QLabel(
            tr_ui(
                _CTX,
                "prefs.temp_dir.info",
                "Working files are stored in application-specific subfolders.",
            )
        )
        info_label.setWordWrap(True)
        layout.addRow(info_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        layout.addRow(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        def choose_directory() -> None:
            selected = QFileDialog.getExistingDirectory(
                dialog,
                tr_ui(_CTX, "prefs.temp_dir.dialog_title", "Temporary directory"),
                directory_edit.text(),
            )
            if selected:
                directory_edit.setText(selected)

        browse.clicked.connect(choose_directory)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = directory_edit.text().strip()
        try:
            if not selected:
                raise ValueError(
                    tr_ui(_CTX, "prefs.temp_dir.empty_error", "Select a temporary directory")
                )
            if self.state.scratch.status()["active_jobs"]:
                raise ValueError(
                    tr_ui(
                        _CTX,
                        "prefs.temp_dir.busy_error",
                        "Wait for running jobs to finish before changing the directory",
                    )
                )
            info = validate_directory(Path(selected))
            old_scratch = self.state.scratch
            old_scratch.retire_for_reconfiguration()
            self.state.scratch = ScratchSession()
            save_directory(Path(selected))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "prefs.temp_dir.dialog_title", "Temporary directory"), str(exc)
            )
            return
        self.statusBar().showMessage(
            tr_ui(
                _CTX,
                "prefs.temp_dir.updated",
                "Temporary directory: {directory} · free: {free_bytes} bytes",
            ).format(directory=info["directory"], free_bytes=info["free_bytes"])
        )

    def _on_error(self, message: str) -> None:
        if self._closed:
            return
        self._warning(tr_ui(_CTX, "error.log_prefix", "Error: {message}").format(message=message))
        first_line = (
            message.strip().splitlines()[0]
            if message.strip()
            else tr_ui(_CTX, "error.unknown", "Unknown error")
        )
        self.statusBar().showMessage(
            tr_ui(_CTX, "error.status_prefix", "Error: {detail}").format(detail=first_line)
        )
        if self.isVisible():
            QMessageBox.critical(
                self, tr_ui(_CTX, "error.dialog_title", "Scientific RAW Error"), first_line
            )

    def _build_batch_status_bar(self) -> None:
        self.batch_status_widget = QWidget(self)
        row = QHBoxLayout(self.batch_status_widget)
        row.setContentsMargins(4, 0, 4, 0)
        row.setSpacing(4)
        self.batch_status_lbl = bind_ui_id(QLabel(), "batch.status_lbl")
        self.batch_details_btn = bind_ui_id(QPushButton(), "batch.status_details_btn")
        self.batch_details_btn.setText(tr_ui(_CTX, "batch.status_details_btn", "Details"))
        self.batch_cancel_btn = bind_ui_id(QPushButton(), "batch.status_cancel_btn")
        self.batch_cancel_btn.setText(tr_ui(_CTX, "batch.status_cancel_btn", "Cancel"))
        row.addWidget(self.batch_status_lbl)
        row.addWidget(self.batch_details_btn)
        row.addWidget(self.batch_cancel_btn)
        self.batch_details_btn.clicked.connect(self._show_batch_progress_dialog)
        self.batch_cancel_btn.clicked.connect(self._cancel_active_batch)
        self.batch_status_widget.hide()

    def _open_batch_dialog(self) -> None:
        from scientific_raw.gui.batch_dialog import BatchConfigDialog
        from scientific_raw.scratch import resolve_batch_scratch_directory

        dlg = BatchConfigDialog(self.state, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.accepted_spec is None:
            return
        spec = dlg.accepted_spec
        scratch_dir, scratch_warnings = resolve_batch_scratch_directory(self.state.scratch)
        for warn in scratch_warnings:
            self._warning(
                tr_ui(
                    _CTX,
                    "scratch.unavailable",
                    "Temporary directory unavailable: {exc}",
                ).format(exc=warn)
            )
        try:
            snap = self.mcp_bridge.controller.batch_manager.start_job(
                spec, scratch_directory=scratch_dir
            )
            self._log(
                tr_ui(_CTX, "batch.log_started", "Batch job started ({batch_id}).").format(
                    batch_id=snap.batch_id[:8]
                )
            )
        except Exception as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "batch.start_error_title", "Batch Error"), str(exc)
            )

    def _on_batch_manager_event(self, snap: object) -> None:
        if not self._closed:
            self._batch_progress_signal.emit(snap)

    def _on_batch_progress_ui(self, snap: object) -> None:
        if self._closed:
            return
        from scientific_raw.batch.schemas import BatchProgressSnapshot

        if not isinstance(snap, BatchProgressSnapshot):
            return
        self._last_batch_snapshot = snap
        self._update_batch_status_bar(snap)
        if self._batch_progress_dialog is not None:
            self._batch_progress_dialog.update_snapshot(snap)
        if snap.status in ("completed", "failed", "cancelled"):
            self._log(
                tr_ui(
                    _CTX,
                    "batch.log_finished",
                    "Batch {status}: {ok} succeeded, {skip} skipped, {fail} failed.",
                ).format(
                    status=snap.status,
                    ok=snap.succeeded,
                    skip=snap.skipped,
                    fail=snap.failed,
                )
            )

    def _update_batch_status_bar(self, snap: object) -> None:
        from scientific_raw.batch.schemas import BatchProgressSnapshot

        if not isinstance(snap, BatchProgressSnapshot):
            return
        cur = f" — {snap.current_file}" if snap.current_file and snap.status == "running" else ""
        if snap.status == "running":
            self.batch_status_lbl.setText(
                tr_ui(
                    _CTX, "batch.status_running_fmt", "Batch: {completed}/{total}{current}"
                ).format(completed=snap.completed, total=snap.total, current=cur)
            )
        else:
            self.batch_status_lbl.setText(
                tr_ui(
                    _CTX,
                    "batch.status_done_fmt",
                    "Batch {status}: {completed}/{total}",
                ).format(status=snap.status, completed=snap.completed, total=snap.total)
            )
        self.batch_cancel_btn.setEnabled(snap.status == "running")
        self.batch_status_widget.show()

    def _show_batch_progress_dialog(self) -> None:
        from scientific_raw.gui.batch_dialog import BatchProgressDialog

        if self._batch_progress_dialog is None:
            self._batch_progress_dialog = BatchProgressDialog(
                on_cancel_requested=self._cancel_active_batch,
                parent=self,
            )
        if self._last_batch_snapshot is not None:
            self._batch_progress_dialog.update_snapshot(self._last_batch_snapshot, append_log=False)
        self._batch_progress_dialog.show()
        self._batch_progress_dialog.raise_()

    def _cancel_active_batch(self) -> None:
        self.mcp_bridge.controller.batch_manager.cancel_job()
