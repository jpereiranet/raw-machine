"""Main window for Scientific RAW GUI (1/4 left accordion, 3/4 right preview)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QDragEnterEvent,
    QDropEvent,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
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

from scientific_raw.auth import KnowledgeAuthManager
from scientific_raw.calibration import CalibrationResolution
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.gui import window_settings
from scientific_raw.gui.preview_service import PreviewResult, PreviewService
from scientific_raw.gui.sections import (
    ColorWbSection,
    DemosaicingSection,
    ExportOutputSection,
    FramingSection,
    InputCalibrationSection,
    NoiseSection,
    OpticsSection,
    PrecisionExecSection,
    SharpnessSection,
    ToneSection,
)
from scientific_raw.gui.state import (
    GuiSessionState,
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
from scientific_raw.gui.window_parts.agent_plane import AgentPlane
from scientific_raw.gui.window_parts.analysis import AnalysisActions
from scientific_raw.gui.window_parts.chart import ChartActions
from scientific_raw.gui.window_parts.chart_tuning import ChartTuningActions
from scientific_raw.gui.window_parts.menus import MenuActions
from scientific_raw.gui.window_parts.preview import PreviewActions
from scientific_raw.gui.window_parts.recipes import RecipeActions
from scientific_raw.gui.window_parts.tasks import TaskActions
from scientific_raw.gui.workers import CANCELLED_PREFIX
from scientific_raw.i18n import (
    LANGUAGE_LABELS,
    SUPPORTED_LANGS,
    bind_ui_id,
    get_translation_manager,
    tr_ui,
)
from scientific_raw.mcp.schemas import McpServerConfig
from scientific_raw.noise.source_status import cal_noise_block, noise_source_status

_CTX = "MainWindow"


class ScientificRawMainWindow(
    MenuActions,
    AgentPlane,
    TaskActions,
    RecipeActions,
    PreviewActions,
    ChartActions,
    ChartTuningActions,
    AnalysisActions,
    QMainWindow,
):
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
        self._task_dialog.cancel_requested.connect(self._cancel_active_task)
        self._task_dialog.quit_requested.connect(self._force_quit_requested)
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
        self._preview_lca_label = ""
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
        # Enter keeps the crop being edited and Esc restores it; active only meanwhile.
        self.crop_shortcuts = []
        for key, keep in (
            (Qt.Key.Key_Return, True),
            (Qt.Key.Key_Enter, True),
            (Qt.Key.Key_Escape, False),
        ):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setEnabled(False)
            shortcut.activated.connect(
                lambda keep=keep: self.state.set_crop_editing(False, keep=keep)
            )
            self.crop_shortcuts.append(shortcut)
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

    # Set by the process evidence to receive each console message, before it is shown.
    console_observer: Callable[[str, bool], None] | None = None
    evidence_action: QAction | None = None

    def _log(self, message: str) -> None:
        if self.console_observer is not None:
            self.console_observer(message, False)
        self.log_view.appendPlainText(f"[{datetime.now():%H:%M:%S}] {message}")

    def _warning(self, message: str) -> None:
        if self.console_observer is not None:
            self.console_observer(message, True)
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
            tr_ui(_CTX, "section.tone.title", "3. Tone-OECF"),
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

        self.framing_section = FramingSection(self.state)
        sec_frame = AccordionSection(
            tr_ui(_CTX, "section.framing.title", "8. Crop & Rotate"),
            icon_name="scan",
            expanded=False,
        )
        sec_frame.set_content_widget(self.framing_section)
        self.accordion.add_section(sec_frame)

        self.precision_section = PrecisionExecSection(self.state)
        sec_prec = AccordionSection(
            tr_ui(_CTX, "section.precision.title", "9. Precision & Execution"),
            icon_name="cpu",
            expanded=False,
        )
        sec_prec.set_content_widget(self.precision_section)
        self.accordion.add_section(sec_prec)

        self.export_section = ExportOutputSection(self.state, self.pool)
        self.export_section.task_started.connect(self._show_task)
        self.export_section.task_finished.connect(self._finish_task)
        sec_exp = AccordionSection(
            tr_ui(_CTX, "section.export.title", "10. Output & Export"),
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
            "framing": sec_frame,
            "precision": sec_prec,
            "export": sec_exp,
        }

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
        if self.evidence_action is not None:
            self.evidence_action.setText(
                tr_ui("Evidence", "evidence.menu_export", "Export process evidence…")
            )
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
        self._accordion_sections["tone"].set_title(
            tr_ui(_CTX, "section.tone.title", "3. Tone-OECF")
        )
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
        self._accordion_sections["framing"].set_title(
            tr_ui(_CTX, "section.framing.title", "8. Crop & Rotate")
        )
        self._accordion_sections["precision"].set_title(
            tr_ui(_CTX, "section.precision.title", "9. Precision & Execution")
        )
        self._accordion_sections["export"].set_title(
            tr_ui(_CTX, "section.export.title", "10. Output & Export")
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
        self.state.raw_loaded.connect(self._frame_views)
        self.state.framing_changed.connect(self._apply_framing_parameters)
        self.preview_canvas.crop_edited.connect(self.state.set_crop)
        self.preview_canvas.crop_changing.connect(self.framing_section.show_crop_size)
        for button in (self.chart_controls.place_button, self.chart_controls.auto_button):
            button.clicked.connect(lambda: self.state.set_crop_editing(False))  # charts need clicks
        self.state.raw_loaded.connect(self._invalidate_hfp)
        self.state.calibration_updated.connect(self._invalidate_hfp)
        self.preview_canvas.chart_roi_changed.connect(self._invalidate_hfp)
        self.optics_section.lens_manual.grid_toggled.connect(self.preview_canvas.set_grid)
        self.optics_section.lca.analysis_made.connect(self._lca_analysis_made)
        self.optics_section.lca.view_requested.connect(
            lambda: self.preview_tabs.setCurrentWidget(self.lca_tab)
        )
        self.preview_canvas.chart_roi_moving.connect(self._invalidate_hfp)
        self.chart_controls.reference_changed.connect(self._invalidate_hfp)
        self.chart_controls.chart_combo.currentIndexChanged.connect(self._invalidate_hfp)
        self.tone_section.tone_source_changed.connect(self._invalidate_hfp)
        for area in (self.accordion, self.chart_controls):
            for widget in area.findChildren(QComboBox):
                if widget is not self.framing_section.aspect_combo:
                    widget.currentIndexChanged.connect(self._invalidate_hfp)
            for widget_type in (QSpinBox, QDoubleSpinBox, QSlider):
                for widget in area.findChildren(widget_type):
                    widget.valueChanged.connect(self._invalidate_hfp)
            for widget in area.findChildren(QAbstractButton):
                if widget not in (
                    self.chart_controls.hfp_button,
                    self.sharpness_section.loupe_button,
                    # Framing invalidates the HFP itself, and only when its crop changes.
                    *self.framing_section.findChildren(QAbstractButton),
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
        self.input_section.color_availability_changed.connect(self.color_section.sync_color_source)
        self.color_section.color_source_selected.connect(self.input_section.set_color_source)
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
        if message.startswith(CANCELLED_PREFIX):
            text = tr_ui(_CTX, "task.cancelled", "Task cancelled.")
            self._log(f"{text} {message.removeprefix(CANCELLED_PREFIX).strip()}")
            self.statusBar().showMessage(text)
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
