"""Thread-safe PySide6 bridge synchronizing MCP agent calls with ScientificRawMainWindow."""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, QSignalBlocker, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QStackedWidget,
    QWidget,
)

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


class _DispatcherState:
    """Cycle-free synchronization state shared between Qt callbacks and QObject destruction."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.closed = False
        self.in_flight: set[Future[Any]] = set()

    def close(self, *_args: object) -> None:
        with self.lock:
            self.closed = True
            pending = list(self.in_flight)
        for fut in pending:
            fut.cancel()


class QtMainThreadDispatcher(QObject):
    """Execute callables safely on the Qt main GUI thread from background HTTP worker threads."""

    _invoke_signal = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._state = _DispatcherState()
        self._invoke_signal.connect(self._execute_slot, Qt.ConnectionType.QueuedConnection)
        self.destroyed.connect(self._state.close)

    def close(self) -> None:
        """Stop accepting new dispatches and cancel pending futures immediately."""
        self._state.close()

    def reopen(self) -> None:
        """Allow dispatches again after an interactive server stop/restart."""
        with self._state.lock:
            self._state.closed = False

    def _execute_slot(self, box: tuple[Callable[[], Any], Future[Any]]) -> None:
        fn, fut = box
        if self._state.closed or fut.cancelled() or not fut.set_running_or_notify_cancel():
            return
        try:
            res = fn()
        except Exception as exc:  # noqa: BLE001
            fut.set_exception(exc)
        else:
            fut.set_result(res)

    def run_on_main_thread(self, fn: Callable[[], Any], *, timeout: float = 120.0) -> Any:
        with self._state.lock:
            if self._state.closed:
                raise RuntimeError("La interfaz gráfica se está cerrando; llamada cancelada.")
        app = QApplication.instance()
        if app is None or QThread.currentThread() == self.thread():
            return fn()
        fut: Future[Any] = Future()
        with self._state.lock:
            if self._state.closed:
                raise RuntimeError("La interfaz gráfica se está cerrando; llamada cancelada.")
            self._state.in_flight.add(fut)
        try:
            try:
                self._invoke_signal.emit((fn, fut))
            except RuntimeError as exc:
                raise RuntimeError("El despachador Qt ya fue destruido.") from exc
            with self._state.lock:
                if self._state.closed:
                    fut.cancel()
                    raise RuntimeError("La interfaz gráfica se está cerrando; llamada cancelada.")
            try:
                return fut.result(timeout=timeout)
            except BaseException:
                fut.cancel()
                raise
        finally:
            with self._state.lock:
                self._state.in_flight.discard(fut)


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
        self._tool_state_lock = threading.Lock()
        self._active_tool_tls = threading.local()
        self._last_tool_name: str | None = None
        self._closed = False
        self._health_cache_lock = threading.Lock()
        self._health_probe_timeout: float = 0.25
        self._cached_health_fields: dict[str, Any] = self._snapshot_gui_health_fields()
        for sig_name in ("raw_loaded", "params_changed", "calibration_updated"):
            sig = getattr(window.state, sig_name, None)
            if sig is not None and hasattr(sig, "connect"):
                sig.connect(self._refresh_health_cache)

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

    def _is_closing(self) -> bool:
        return self._closed or bool(getattr(self.window, "_closed", False))

    def _emit_safe(self, signal: Any, *args: Any) -> None:
        if self._is_closing():
            return
        try:
            signal.emit(*args)
        except RuntimeError:
            pass

    def start_server(self) -> str:
        self._closed = False
        self.dispatcher.reopen()
        url = self.http_server.start()
        self.window._log(f"[MCP] Servidor activo en {url}")
        self._emit_safe(self.server_state_changed, True, url)
        return url

    def stop_server(self) -> None:
        was_running = self.http_server.is_running
        window_closed = bool(getattr(self.window, "_closed", False))
        self._closed = True
        self.dispatcher.close()
        if was_running:
            self.http_server.stop()
            if not window_closed:
                try:
                    self.window._log("[MCP] Servidor detenido.")
                except RuntimeError:
                    pass
        if not window_closed:
            try:
                self.server_state_changed.emit(False, "")
            except RuntimeError:
                pass

    def _handle_tool_started(self, tool_name: str, stage: str) -> None:
        self._active_tool_tls.tool_name = tool_name
        with self._tool_state_lock:
            self._last_tool_name = tool_name
        self._emit_safe(self.tool_started, tool_name, stage)

    def _handle_tool_finished(self, tool_name: str, stage: str, succeeded: bool) -> None:
        self._active_tool_tls.tool_name = None
        with self._tool_state_lock:
            self._last_tool_name = tool_name
        self._emit_safe(self.tool_finished, tool_name, stage, succeeded)

    def _dispatch_mcp_call(self, fn: Callable[[], Any]) -> Any:
        tool = getattr(self._active_tool_tls, "tool_name", None)
        result = self.dispatcher.run_on_main_thread(
            fn, timeout=self.config.request_timeout_seconds
        )
        if isinstance(tool, str) and tool and not self._is_closing():
            try:
                self.dispatcher.run_on_main_thread(
                    lambda name=tool: self._emit_safe(self.agent_activity, name)
                )
            except RuntimeError:
                pass
        return result

    def _on_background_tool_executed(self, tool_name: str) -> None:
        with self._tool_state_lock:
            self._last_tool_name = tool_name
        if self._is_closing():
            return
        if tool_name == "update_camera_data":  # runs off the GUI thread; widgets refresh on it
            try:
                self.dispatcher.run_on_main_thread(self.window._on_catalog_updated)
            except RuntimeError:
                return
        self._emit_safe(self.agent_activity, tool_name)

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

    def _snapshot_gui_health_fields(self) -> dict[str, Any]:
        raw_path = getattr(self.window.state, "raw_path", None)
        params = getattr(self.window.state, "params", None)
        return {
            "raw_loaded": raw_path is not None,
            "raw_name": raw_path.name if raw_path is not None else None,
            "mode": getattr(params, "mode", None),
        }

    def _refresh_health_cache(self, *_args: Any) -> None:
        fields = self._snapshot_gui_health_fields()
        with self._health_cache_lock:
            self._cached_health_fields = fields

    def _build_health_snapshot(self) -> dict[str, Any]:
        def _probe_on_gui() -> dict[str, Any]:
            fields = self._snapshot_gui_health_fields()
            with self._health_cache_lock:
                self._cached_health_fields = fields
            return dict(fields)

        gui_responsive = True
        try:
            fields = self.dispatcher.run_on_main_thread(
                _probe_on_gui,
                timeout=self._health_probe_timeout,
            )
        except TimeoutError:
            gui_responsive = False
            with self._health_cache_lock:
                fields = dict(self._cached_health_fields)
        return {
            "gui_connected": True,
            "gui_responsive": gui_responsive,
            **fields,
            "knowledge_auth": self.auth_manager.get_snapshot().to_dict(),
        }

    def _sync_widgets_from_params(self) -> None:
        w = self.window
        p = w.state.params
        sections: tuple[QWidget, ...] = (
            w.input_section,
            w.color_section,
            w.tone_section,
            w.demosaic_section,
            w.optics_section,
            w.noise_section,
            w.precision_section,
            w.export_section,
        )
        control_types = (QComboBox, QCheckBox, QAbstractSpinBox, QAbstractSlider, QStackedWidget)
        with ExitStack() as stack:
            seen_ids: set[int] = set()
            for section in sections:
                for widget_type in control_types:
                    for widget in section.findChildren(widget_type):
                        wid = id(widget)
                        if wid not in seen_ids:
                            seen_ids.add(wid)
                            stack.enter_context(QSignalBlocker(widget))

            _set_combo_by_data(w.input_section.mode_combo, p.mode)
            w.input_section.sync_color_source()
            _set_combo_by_data(w.color_section.wb_combo, p.wb_mode)
            w.color_section.hsm_check.setChecked(p.apply_hue_sat_map)
            w.color_section.look_check.setChecked(p.apply_look_table)
            w.color_section.baseline_check.setChecked(p.apply_baseline_exposure)
            w.tone_section.ev_spin.setValue(p.exposure_ev)
            w.tone_section.sync_from_state()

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

            w.optics_section.sync_lens_from_state()
            w.noise_section.denoise_radius.setValue(p.denoise_radius)
            w.noise_section.denoise_strength.setValue(p.denoise_strength)
            w.noise_section.selectivity.setValue(p.denoise_h)
            w.noise_section.patch_size.setValue(p.denoise_patch_size)
            _set_combo_by_data(w.noise_section.source, p.denoise_source)
            w.noise_section.sync_sources()
            _set_combo_by_data(w.noise_section.backend, p.denoise_backend)
            for phase, spin in w.noise_section.sigmas.items():
                spin.setValue(getattr(p, f"denoise_sigma_{phase.lower()}"))
            w.noise_section.signal_min.setValue(p.denoise_signal_min)
            w.noise_section.signal_max.setValue(p.denoise_signal_max)
            w.noise_section.sync_mode()
            w.sharpness_section.sync_from_state()
            w.sharpness_section.sync_mode()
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

    def _sync_gui_from_controller(self, action: str, payload: dict[str, Any]) -> None:
        if self._is_closing():
            return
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
            if payload.get("removed_dcp"):
                w.input_section.dcp_edit.clear()
            w.input_section.calibration_source_changed.emit()
        elif action == "profile_loaded":
            w.state.invalidate_noise_diagnostics()
            path = Path(str(payload["path"]))
            w.input_section.dcp_edit.setText(path.name)
            if payload.get("removed_cal"):
                w.input_section.manifest_edit.clear()
                w.input_section.manifest_edit.setToolTip("")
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
