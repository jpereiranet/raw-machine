"""Types of what the main window creates and its parts share."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from PySide6.QtCore import QThreadPool, QTimer
    from PySide6.QtGui import QAction, QShortcut
    from PySide6.QtWidgets import QLabel, QMenu, QPlainTextEdit, QPushButton, QTabWidget, QWidget

    # To the type checker the parts are the window itself; at run time they are plain mixins.
    from PySide6.QtWidgets import QMainWindow as _Base

    from scientific_raw.auth import KnowledgeAuthManager
    from scientific_raw.execution.cancellation import CancellationToken
    from scientific_raw.gui.agent_highlighter import AgentUiHighlighter
    from scientific_raw.gui.preview_service import PreviewResult, PreviewService
    from scientific_raw.gui.sections import (
        ColorWbSection,
        ExportOutputSection,
        InputCalibrationSection,
        NoiseSection,
        OpticsSection,
        ToneSection,
    )
    from scientific_raw.gui.state import GuiSessionState
    from scientific_raw.gui.task_dialog import TaskDialog
    from scientific_raw.gui.widgets import AccordionSection, HistogramWidget, PreviewCanvas, ZoomBar
    from scientific_raw.gui.widgets.analysis_tabs import (
        DeltaETab,
        LcaTab,
        NoiseTab,
        OecfTab,
        WbTab,
    )
    from scientific_raw.gui.widgets.chart_controls import ChartControls
    from scientific_raw.gui.widgets.detail_tab import DetailTab
    from scientific_raw.gui.widgets.loupe_dialog import LoupeDialog
    from scientific_raw.gui.widgets.measurements_table import MeasurementsTable
    from scientific_raw.mcp.qt_bridge import GuiMcpBridge
else:
    _Base = object


class WindowAttributes(_Base):
    """Declarations only: ``ScientificRawMainWindow`` and its parts assign them.

    Without this, a part cannot check what it does with an attribute created elsewhere.
    """

    if TYPE_CHECKING:
        state: GuiSessionState
        pool: QThreadPool
        preview_service: PreviewService
        auth_manager: KnowledgeAuthManager
        mcp_bridge: GuiMcpBridge
        agent_highlighter: AgentUiHighlighter

        input_section: InputCalibrationSection
        color_section: ColorWbSection
        tone_section: ToneSection
        optics_section: OpticsSection
        noise_section: NoiseSection
        export_section: ExportOutputSection
        _accordion_sections: dict[str, AccordionSection]

        preview_canvas: PreviewCanvas
        preview_tabs: QTabWidget
        hfp_canvas: PreviewCanvas
        hfp_tab: QWidget
        hfp_zoom: ZoomBar
        zoom_bar: ZoomBar
        histogram: HistogramWidget
        chart_controls: ChartControls
        measurements_table: MeasurementsTable
        delta_tab: DeltaETab
        detail_tab: DetailTab
        lca_tab: LcaTab
        noise_tab: NoiseTab
        oecf_tab: OecfTab
        wb_tab: WbTab
        loupe_dialog: LoupeDialog | None

        file_menu: QMenu
        recent_menu: QMenu
        options_menu: QMenu
        compute_menu: QMenu
        mcp_menu: QMenu
        _compute_actions: dict[str, QAction]
        open_raw_action: QAction
        export_action: QAction
        batch_action: QAction
        save_recipe_action: QAction
        load_recipe_action: QAction
        preferences_action: QAction
        quit_action: QAction
        clear_highlights_action: QAction
        copy_cfg_action: QAction
        follow_agent_action: QAction
        kb_auth_action: QAction
        kb_logout_action: QAction
        mcp_toggle_action: QAction

        agent_current_label: QLabel
        agent_history_view: QPlainTextEdit
        kb_status_label: QLabel
        mcp_status_label: QLabel
        batch_status_widget: QWidget
        batch_status_lbl: QLabel
        batch_cancel_btn: QPushButton
        batch_details_btn: QPushButton

        _task_dialog: TaskDialog
        _task_dialog_delay: QTimer
        _task_progress_timer: QTimer
        _preview_timer: QTimer
        _detail_token: CancellationToken | None
        _loupe_token: CancellationToken | None
        _noise_token: CancellationToken | None
        _latest_preview: PreviewResult | None
        _preview_lca_label: str
        crop_shortcuts: list[QShortcut]

        _active_agent_tools: dict[tuple[str, str], int]
        _batch_listener: Any
        _batch_progress_dialog: Any
        _last_batch_snapshot: Any
        _kb_auth_listener: Any
        _calibration_inputs: Any
        _chart_geometry_hold: bool
        _chart_orientation: int
        _chart_patches: tuple[Any, ...]
        _closed: bool
        _has_chart_measurements: bool
        _has_preview_image: bool
        _hfp_diagnostic: Any
        _hfp_error_message: Any
        _hfp_result: Any
        _hfp_revision: int
        _hfp_running: bool
        _hfp_stale: bool
        _logged_params: dict[str, Any]
        _logged_preview_backend: str | None
        _noise_generation: int
        _noise_neutral_ids: Any
        _point_samples: list[str]
        _preview_deferred: bool
        _preview_generation: int
        _tone_baseline_points: Any
        _tone_candidate: Any
        _tone_evidence: Any
        _wb_baseline_measurements: Any
        _wb_candidate: tuple[float, float, float] | None
        _wb_evidence: Any
