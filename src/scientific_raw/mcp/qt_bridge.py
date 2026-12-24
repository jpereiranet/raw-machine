"""Thread-safe PySide6 bridge synchronizing MCP agent calls with ScientificRawMainWindow."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import QApplication, QComboBox

from scientific_raw.auth.knowledge_client import RemoteKnowledgeMcpClient
from scientific_raw.auth.manager import KnowledgeAuthManager
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.schemas import McpServerConfig
from scientific_raw.mcp.server import (
    EmbeddedHttpMcpServer,
    McpProtocolHandler,
    build_default_registry,
)

if TYPE_CHECKING:
    from scientific_raw.gui.main_window import ScientificRawMainWindow


def _set_combo_by_data(combo: QComboBox, value: Any) -> None:
    idx = combo.findData(value)
    if idx >= 0 and combo.currentIndex() != idx:
        combo.setCurrentIndex(idx)


class QtMainThreadDispatcher(QObject):
    """Execute callables safely on the Qt main GUI thread from background HTTP worker threads."""

    _invoke_signal = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._invoke_signal.connect(self._execute_slot, Qt.ConnectionType.QueuedConnection)

    def _execute_slot(self, box: tuple[Callable[[], Any], Future[Any]]) -> None:
        fn, fut = box
        if fut.cancelled():
            return
        try:
            res = fn()
        except Exception as exc:  # noqa: BLE001
            fut.set_exception(exc)
        else:
            fut.set_result(res)

    def run_on_main_thread(self, fn: Callable[[], Any], *, timeout: float = 120.0) -> Any:
        app = QApplication.instance()
        if app is None or QThread.currentThread() == self.thread():
            return fn()
        fut: Future[Any] = Future()
        self._invoke_signal.emit((fn, fut))
        return fut.result(timeout=timeout)


class GuiMcpBridge(QObject):
    """Live MCP server lifecycle and bidirectional synchronizer for ScientificRawMainWindow."""

    server_state_changed = Signal(bool, str)
    agent_activity = Signal(str)
    tool_started = Signal(str, str)
    tool_finished = Signal(str, str, bool)

    def __init__(
        self,
        window: ScientificRawMainWindow,
        config: McpServerConfig | None = None,
        *,
        auth_manager: KnowledgeAuthManager | None = None,
        knowledge_client: RemoteKnowledgeMcpClient | None = None,
    ) -> None:
        super().__init__(window)
        self.window = window
        self.config = config or McpServerConfig()
        self.dispatcher = QtMainThreadDispatcher(window)
        self.auth_manager = auth_manager or (
            knowledge_client.auth_manager
            if knowledge_client is not None
            else KnowledgeAuthManager()
        )
        self.knowledge_client = knowledge_client or RemoteKnowledgeMcpClient(self.auth_manager)
        self._last_tool_name: str | None = None

        self.controller = ScientificRawAgentController(
            session=window.state,
            preview_service=window.preview_service,
            auth_manager=self.auth_manager,
            ui_sync_callback=self._sync_gui_from_controller,
            ui_highlight_callback=self._handle_ui_highlight,
            ui_list_elements_callback=self._list_ui_elements,
            ui_window_provider=lambda: self.window,
        )
        self.registry = build_default_registry(
            self.controller,
            auth_manager=self.auth_manager,
            knowledge_client=self.knowledge_client,
        )
        self.protocol = McpProtocolHandler(
            self.registry,
            self.config,
            dispatch_wrapper=self._dispatch_mcp_call,
            on_background_tool_executed=self._on_background_tool_executed,
            on_tool_started=self._handle_tool_started,
            on_tool_finished=self._handle_tool_finished,
        )
        self.http_server = EmbeddedHttpMcpServer(
            self.protocol,
            self.config,
            health_provider=self._build_health_snapshot,
        )

    @property
    def is_running(self) -> bool:
        return self.http_server.is_running

    @property
    def http_url(self) -> str:
        return self.http_server.http_url

    def start_server(self) -> str:
        url = self.http_server.start()
        self.window._log(f"[MCP] Servidor activo en {url}")
        self.server_state_changed.emit(True, url)
        return url

    def stop_server(self) -> None:
        if self.http_server.is_running:
            self.http_server.stop()
            self.window._log("[MCP] Servidor detenido.")
        self.server_state_changed.emit(False, "")

    def _handle_tool_started(self, tool_name: str, stage: str) -> None:
        self._last_tool_name = tool_name
        self.tool_started.emit(tool_name, stage)

    def _handle_tool_finished(self, tool_name: str, stage: str, succeeded: bool) -> None:
        self._last_tool_name = tool_name
        self.tool_finished.emit(tool_name, stage, succeeded)

    def _dispatch_mcp_call(self, fn: Callable[[], Any]) -> Any:
        result = self.dispatcher.run_on_main_thread(
            fn, timeout=self.config.request_timeout_seconds
        )
        if self._last_tool_name:
            tool = self._last_tool_name
            self.dispatcher.run_on_main_thread(lambda: self.agent_activity.emit(tool))
        return result

    def _on_background_tool_executed(self, tool_name: str) -> None:
        self._last_tool_name = tool_name
        if tool_name == "update_camera_data":  # runs off the GUI thread; widgets refresh on it
            self.dispatcher.run_on_main_thread(self.window._on_catalog_updated)
        self.agent_activity.emit(tool_name)

    def _list_ui_elements(self, section_key: str | None = None) -> list[dict[str, str]]:
        highlighter = getattr(self.window, "agent_highlighter", None)
        if highlighter is None:
            return []
        res: list[dict[str, str]] = highlighter.list_elements(section_key=section_key)
        return res

    def _handle_ui_highlight(self, payload: dict[str, Any]) -> dict[str, Any]:
        highlighter = getattr(self.window, "agent_highlighter", None)
        if highlighter is None:
            return {"applied": False, "reason": "no_highlighter"}
        if payload.get("action") == "clear":
            res: dict[str, Any] = highlighter.clear_highlights(payload.get("element_ids"))
            return res
        res = highlighter.highlight_elements(
            list(payload.get("element_ids") or []),
            mode=str(payload.get("mode", "review")),
            section_key=payload.get("section_key"),
            note=payload.get("note"),
            clear_previous=bool(payload.get("clear_previous", False)),
            pulse=bool(payload.get("pulse", True)),
        )
        return res

    def _build_health_snapshot(self) -> dict[str, Any]:
        snap: dict[str, Any] = self.dispatcher.run_on_main_thread(
            lambda: {
                "gui_connected": True,
                "raw_loaded": self.window.state.raw_path is not None,
                "raw_name": self.window.state.raw_path.name if self.window.state.raw_path else None,
                "mode": self.window.state.params.mode,
                "knowledge_auth": self.auth_manager.get_snapshot().to_dict(),
            },
            timeout=5.0,
        )
        return snap

    def _sync_widgets_from_params(self) -> None:
        w = self.window
        p = w.state.params
        widgets: list[Any] = [
            w.input_section.mode_combo,
            w.color_section.wb_combo,
            w.color_section.hsm_check,
            w.color_section.look_check,
            w.color_section.tone_check,
            w.color_section.baseline_check,
            w.tone_section.ev_spin,
            w.tone_section.ev_auth_check,
            w.demosaic_section.algo_combo,
            w.demosaic_section.sp_strict,
            w.demosaic_section.menon_refining,
            w.demosaic_section.mlri_radius,
            w.demosaic_section.mlri_reg,
            w.demosaic_section.dl_sigma,
            w.demosaic_section.dl_noise_var,
            w.demosaic_section.ari_iters,
            w.demosaic_section.ari_reg,
            w.demosaic_section.dcb_iters,
            w.demosaic_section.vng_k1,
            w.demosaic_section.vng_k2,
            w.optics_section.lca_check,
            w.noise_section.denoise_check,
            w.noise_section.catalog_check,
            w.noise_section.denoise_radius,
            w.noise_section.denoise_strength,
            w.noise_section.selectivity,
            w.noise_section.patch_size,
            w.noise_section.source,
            w.noise_section.backend,
            *w.noise_section.sigmas.values(),
            w.noise_section.signal_min,
            w.noise_section.signal_max,
            w.precision_section.precision_combo,
            w.export_section.format_combo,
            w.export_section.cs_combo,
            w.export_section.encoding_combo,
            w.export_section.quality_spin,
            w.export_section.report_check,
        ]
        for widget in widgets:
            widget.blockSignals(True)
        try:
            _set_combo_by_data(w.input_section.mode_combo, p.mode)
            w.input_section.sync_color_source()
            _set_combo_by_data(w.color_section.wb_combo, p.wb_mode)
            w.color_section.hsm_check.setChecked(p.apply_hue_sat_map)
            w.color_section.look_check.setChecked(p.apply_look_table)
            w.color_section.tone_check.setChecked(p.apply_tone_curve)
            w.color_section.baseline_check.setChecked(p.apply_baseline_exposure)
            w.tone_section.ev_spin.setValue(p.exposure_ev)
            w.tone_section.ev_auth_check.setChecked(p.exposure_authorized)

            _set_combo_by_data(w.demosaic_section.algo_combo, p.demosaicing)
            idx = w.demosaic_section._page_index.get(p.demosaicing, 0)
            w.demosaic_section.params_stack.setCurrentIndex(idx)
            dp = p.demosaicing_params
            if p.demosaicing == "superpixel" and "strict" in dp:
                w.demosaic_section.sp_strict.setChecked(bool(dp["strict"]))
            elif p.demosaicing == "menon2007" and "refining" in dp:
                w.demosaic_section.menon_refining.setChecked(bool(dp["refining"]))
            elif p.demosaicing == "mlri":
                if "radius" in dp:
                    w.demosaic_section.mlri_radius.setValue(int(dp["radius"]))
                if "regularization" in dp:
                    w.demosaic_section.mlri_reg.setValue(float(dp["regularization"]))
            elif p.demosaicing == "dlmmse2005":
                if "sigma" in dp:
                    w.demosaic_section.dl_sigma.setValue(float(dp["sigma"]))
                if "noise_variance" in dp:
                    w.demosaic_section.dl_noise_var.setValue(float(dp["noise_variance"]))
            elif p.demosaicing == "ari":
                if "iterations" in dp:
                    w.demosaic_section.ari_iters.setValue(int(dp["iterations"]))
                if "regularization" in dp:
                    w.demosaic_section.ari_reg.setValue(float(dp["regularization"]))
            elif p.demosaicing == "dcb" and "iterations" in dp:
                w.demosaic_section.dcb_iters.setValue(int(dp["iterations"]))
            elif p.demosaicing == "vng4":
                if "k1" in dp:
                    w.demosaic_section.vng_k1.setValue(float(dp["k1"]))
                if "k2" in dp:
                    w.demosaic_section.vng_k2.setValue(float(dp["k2"]))

            w.optics_section.lca_check.setChecked(p.lca_enabled)
            w.optics_section.sync_lens_from_state()
            w.noise_section.denoise_check.setChecked(p.denoise_enabled)
            w.noise_section.denoise_radius.setValue(p.denoise_radius)
            w.noise_section.denoise_strength.setValue(p.denoise_strength)
            w.noise_section.selectivity.setValue(p.denoise_h)
            w.noise_section.patch_size.setValue(p.denoise_patch_size)
            _set_combo_by_data(w.noise_section.source, p.denoise_source)
            w.noise_section.catalog_check.setChecked(p.denoise_catalog)
            _set_combo_by_data(w.noise_section.backend, p.denoise_backend)
            for phase, spin in w.noise_section.sigmas.items():
                spin.setValue(getattr(p, f"denoise_sigma_{phase.lower()}"))
                spin.setEnabled(p.denoise_source == "MANUAL")
            w.noise_section.signal_min.setValue(p.denoise_signal_min)
            w.noise_section.signal_max.setValue(p.denoise_signal_max)
            w.noise_section.signal_min.setEnabled(p.denoise_source == "MANUAL")
            w.noise_section.signal_max.setEnabled(p.denoise_source == "MANUAL")
            _set_combo_by_data(w.precision_section.precision_combo, p.target_dtype)
            _set_combo_by_data(w.precision_section.backend_combo, w.state.preview_backend)
            _set_combo_by_data(
                w.precision_section.export_backend_combo, w.state.export_backend
            )

            _set_combo_by_data(w.export_section.format_combo, p.output_format)
            is_tiff = p.output_format == "tiff"
            w.export_section.encoding_combo.setEnabled(is_tiff)
            w.export_section.quality_spin.setEnabled(not is_tiff)
            _set_combo_by_data(w.export_section.cs_combo, p.color_space)
            if is_tiff:
                _set_combo_by_data(w.export_section.encoding_combo, p.encoding)
            w.export_section.quality_spin.setValue(p.jpeg_quality)
            w.export_section.report_check.setChecked(p.export_report_json)
        finally:
            for widget in widgets:
                widget.blockSignals(False)

    def _sync_gui_from_controller(self, action: str, payload: dict[str, Any]) -> None:
        w = self.window
        if action == "recipe_load_rolled_back":
            self._sync_widgets_from_params()
            w.input_section.manifest_edit.setText(w.state.manifest_path.name if w.state.manifest_path else "")
            w.input_section.dcp_edit.setText(w.state.profile_path.name if w.state.profile_path else "")
            w._last_calibration_key = w._calibration_key(w.state.calibration)
            w._sync_chart_apply_controls()
            w.state.preview_requested.emit()
        elif action == "recipe_loaded":
            from dataclasses import asdict

            w._clear_chart()
            self._sync_widgets_from_params()
            w.input_section.manifest_edit.setText(Path(str(payload["path"])).name)
            w.input_section.dcp_edit.clear()
            w.chart_controls.cgats_path = None
            w.chart_controls.cgats_table = None
            w.chart_controls._sync_manifest()
            w._logged_params = asdict(w.state.params)
            w._last_calibration_key = w._calibration_key(w.state.calibration)
            w._wb_candidate = w.state.chart_neutral
            w._wb_evidence = w.state.chart_wb_evidence
            w._tone_evidence = w.state.chart_tone_evidence
            w._sync_chart_apply_controls()
            w.input_section._refresh_summary()
            w.state.notify_params_changed()
        elif action == "params_updated":
            self._sync_widgets_from_params()
            refresh = bool(payload.get("refresh_preview", False))
            w.state.notify_params_changed(refresh_preview=refresh)
        elif action == "raw_loaded":
            w.input_section._raw_revision += 1
            w.input_section._validation_revision += 1
            path = Path(str(payload["path"]))
            report = payload["report"]
            self._sync_widgets_from_params()
            w.input_section.raw_edit.setText(path.name)
            manifest = str(w.state.manifest_path) if w.state.manifest_path else ""
            w.input_section.manifest_edit.setText(manifest)
            w.input_section.manifest_edit.setToolTip(manifest)
            if w.state.profile_path is None:
                w.input_section.dcp_edit.clear()
            w._clear_chart()
            w._has_preview_image = False
            w.state.raw_loaded.emit(report)
            w.input_section._refresh_summary()
        elif action == "manifest_loaded":
            w.input_section._manifest_revision += 1
            w.input_section._validation_revision += 1
            w.state.invalidate_noise_diagnostics()
            path = Path(str(payload["path"]))
            w.input_section.manifest_edit.setText(str(path))
            w.input_section.manifest_edit.setToolTip(str(path))
            w.input_section.calibration_source_changed.emit()
        elif action == "profile_loaded":
            w.state.invalidate_noise_diagnostics()
            path = Path(str(payload["path"]))
            w.input_section.dcp_edit.setText(path.name)
            w.input_section.calibration_source_changed.emit()
        elif action == "calibration_cleared":
            w.state.invalidate_noise_diagnostics()
            if payload.get("clear_manifest"):
                w.input_section.manifest_edit.clear()
            if payload.get("clear_profile"):
                w.input_section.dcp_edit.clear()
            w.input_section.calibration_source_changed.emit()
        elif action == "cal_discovery_updated":
            discovery = payload.get("discovery") or {}
            if discovery.get("status") == "error" or discovery.get("validation") == "error":
                w.state.warning_occurred.emit(f"CAL automático: {discovery.get('error')}")
            w.input_section._refresh_summary()
        elif action == "calibration_updated":
            res = payload.get("resolution")
            w.state.calibration_updated.emit(res)
            w.input_section._refresh_summary()
        elif action == "preview_ready":
            result = payload["result"]
            w._preview_generation += 1
            w._on_preview_ready(w._preview_generation, result)
        elif action == "export_completed":
            w.export_section._noise_run_revision = payload.get("noise_revision")
            w.export_section._export_capture_sha256 = payload.get("capture_sha256")
            w.export_section._on_export_done((str(payload["output_path"]), payload["report"]))
