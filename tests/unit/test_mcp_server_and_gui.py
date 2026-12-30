"""Unit and GUI integration tests for Scientific RAW MCP server and Knowledge Auth dialog."""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TypeVar

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from scientific_raw.auth import HttpResponseData, KnowledgeAuthManager
from scientific_raw.cli.main import main as cli_main
from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    Geometry,
    ImageBuffer,
    Layout,
    RawFrame,
    SensorMetadata,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.gui.knowledge_auth_dialog import KnowledgeAuthDialog
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.gui.preview_service import PreviewResult
from scientific_raw.mcp import (
    BridgeHttpClient,
    EmbeddedHttpMcpServer,
    McpExecutionMode,
    McpProtocolHandler,
    McpServerConfig,
    ScientificRawAgentController,
    StdioMcpServer,
    build_default_registry,
)
from scientific_raw.mcp.qt_bridge import QtMainThreadDispatcher
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer


def _get_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


def test_mcp_lca_tools_expose_diagnostics_and_independent_analysis(monkeypatch) -> None:
    from scientific_raw.gui.preview_service import PreviewService

    controller = ScientificRawAgentController()
    controller.session.raw_path = Path("synthetic.raw")
    data = np.full((64, 64), 0.3, dtype=np.float64)
    desc = SignalDescriptor(
        domain=Domain.NORMALIZED_LINEAR_CFA,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=Geometry(visible_size=(64, 64)),
        dtype="float64",
    )
    monkeypatch.setattr(
        PreviewService, "_load_frame", lambda self, path: (object(), None, BAYER_PATTERNS["RGGB"])
    )
    monkeypatch.setattr(
        PreviewService,
        "normalized_cfa",
        staticmethod(lambda frame, pattern, **kw: ImageBuffer(data, desc)),
    )
    registry = build_default_registry(controller)
    assert registry.get_tool("analyze_lca").read_only
    result = registry.call_tool("analyze_lca", {"mode": "auto", "dtype": "float64"})
    assert result["data"]["diagnostics"]["status"] == "INSUFFICIENT_FEATURES"
    assert result["data"]["session_modified"] is False
    controller._headless_preview = SimpleNamespace(
        lca_diagnostics={"status": "IDENTITY", "statistics": {}}
    )
    assert (
        registry.call_tool("get_lca_diagnostics", {})["data"]["diagnostics"]["status"] == "IDENTITY"
    )


_T = TypeVar("_T")


def _run_while_pumping_qt(app: QApplication, fn: Callable[[], _T]) -> _T:
    """Execute a blocking HTTP call off-thread while keeping Qt main loop responsive."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(fn)
        while not fut.done():
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        return fut.result()


def test_mcp_protocol_and_stdio_standalone(tmp_path: Path) -> None:
    cfg = McpServerConfig(port=0, discovery_path=str(tmp_path / "bridge.json"))
    stdio = StdioMcpServer(mode=McpExecutionMode.STANDALONE, config=cfg)

    in_lines = (
        "\n".join(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {"protocolVersion": "2025-03-26"},
                    }
                ),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps({"jsonrpc": "2.0", "id": 3, "method": "resources/list"}),
                json.dumps({"jsonrpc": "2.0", "id": 4, "method": "prompts/list"}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 5,
                        "method": "tools/call",
                        "params": {"name": "list_operators", "arguments": {}},
                    }
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 6,
                        "method": "tools/call",
                        "params": {
                            "name": "update_parameters",
                            "arguments": {"output_format": "jpeg", "color_space": "xyz_d50"},
                        },
                    }
                ),
            ]
        )
        + "\n"
    )
    out_buf = StringIO()
    rc = stdio.serve_streams(StringIO(in_lines), out_buf)
    assert rc == 0

    responses = [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]
    assert len(responses) == 6
    assert responses[0]["result"]["serverInfo"]["name"] == "scientific-raw-mcp"
    tool_names = {t["name"] for t in responses[1]["result"]["tools"]}
    assert {
        "get_session_overview",
        "update_parameters",
        "load_raw_file",
        "load_calibration_manifest",
        "develop_and_export",
        "knowledge_auth_status",
        "knowledge_search_scientific",
    }.issubset(tool_names)
    assert len(responses[2]["result"]["resources"]) >= 6
    assert len(responses[3]["result"]["prompts"]) >= 2
    assert responses[4]["result"]["isError"] is False
    assert responses[5]["result"]["isError"] is True
    assert responses[5]["result"]["structuredContent"]["error_code"] == "INVALID_PARAMETER"


def test_http_server_and_manifest_validation_headless(tmp_path: Path) -> None:
    manifest = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    cfg = McpServerConfig(port=0, discovery_path=str(tmp_path / "mcp_bridge.json"))
    ctrl = ScientificRawAgentController()
    reg = build_default_registry(ctrl)
    proto = McpProtocolHandler(reg, cfg)
    srv = EmbeddedHttpMcpServer(proto, cfg, health_provider=lambda: {"gui_connected": False})
    url = srv.start()
    try:
        assert "127.0.0.1" in url
        client = BridgeHttpClient(cfg)
        health = client.check_health()
        assert health["status"] == "ok"

        res = client.send_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "load_calibration_manifest",
                    "arguments": {"manifest_path": str(manifest)},
                },
            }
        )
        assert res is not None
        assert res["result"]["isError"] is False
        assert (
            res["result"]["structuredContent"]["data"]["calibration"]["profile_source"]
            == "manifest"
        )
    finally:
        srv.stop()
    assert not (tmp_path / "mcp_bridge.json").exists()


def test_gui_mcp_menu_bridge_highlights_and_develop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scientific_raw import scratch

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    app = _get_app()
    cfg = McpServerConfig(port=0, discovery_path=str(tmp_path / "gui_bridge.json"))
    auth_mgr = KnowledgeAuthManager(store_path=tmp_path / "auth.json", auto_load=False)
    win = ScientificRawMainWindow(mcp_config=cfg, start_mcp=False, auth_manager=auth_mgr)
    try:
        # Top menu bar contains "AI Agent (MCP)" with required actions
        menu_titles = [act.text() for act in win.menuBar().actions()]
        assert "AI Agent (MCP)" in menu_titles
        mcp_actions = [act.text() for act in win.mcp_menu.actions() if not act.isSeparator()]
        assert mcp_actions == [
            "Enable local MCP server",
            "Follow agent",
            "Clear agent highlights",
            "Copy MCP client JSON configuration",
            "Knowledge DB Authentication...",
            "Sign out of Knowledge DB",
        ]
        assert win.kb_status_label.text() == "KB: Not authenticated"
        assert win.mcp_status_label.text() == "MCP: Inactive"
        assert win.console_tabs.tabText(2) == "Agent"

        # Copy MCP client JSON config
        win._copy_mcp_client_config()
        copied = json.loads(QApplication.clipboard().text())
        assert "streamable_http" in copied
        assert "stdio_bridge" in copied
        assert "scientific-raw" in copied["streamable_http"]["mcpServers"]

        # Toggle embedded MCP HTTP server on and verify live JSON-RPC control
        win.mcp_toggle_action.setChecked(True)
        app.processEvents()
        assert win.mcp_bridge.is_running
        assert "MCP: Active" in win.mcp_status_label.text()

        client = BridgeHttpClient(cfg)
        health = _run_while_pumping_qt(app, client.check_health)
        assert health["gui_connected"] is True

        # Update parameters via MCP and verify GUI widgets synchronize
        upd = _run_while_pumping_qt(
            app,
            lambda: client.send_jsonrpc(
                {
                    "jsonrpc": "2.0",
                    "id": 20,
                    "method": "tools/call",
                    "params": {
                        "name": "update_parameters",
                        "arguments": {
                            "mode": "standard",
                            "demosaicing": "mlri",
                            "demosaicing_params": {"radius": 3, "regularization": 0.002},
                            "color_space": "srgb",
                            "target_dtype": "float32",
                            "export_report_json": True,
                        },
                    },
                }
            ),
        )
        assert upd is not None and upd["result"]["isError"] is False
        assert win.input_section.mode_combo.currentData() == "standard"
        assert win.demosaic_section.algo_combo.currentData() == "mlri"
        assert win.demosaic_section.mlri_radius.value() == 3
        assert win.export_section.cs_combo.currentData() == "srgb"
        assert win.precision_section.precision_combo.currentData() == "float32"

        # Highlight & clear UI elements via MCP
        hl = _run_while_pumping_qt(
            app,
            lambda: client.send_jsonrpc(
                {
                    "jsonrpc": "2.0",
                    "id": 21,
                    "method": "tools/call",
                    "params": {
                        "name": "highlight_ui_elements",
                        "arguments": {
                            "element_ids": ["export.export_btn"],
                            "section_key": "export",
                            "mode": "review",
                            "note": "Listo para exportar",
                            "pulse": False,
                        },
                    },
                }
            ),
        )
        assert hl is not None and hl["result"]["structuredContent"]["data"]["highlighted"] == [
            "export.export_btn"
        ]
        assert win.export_section.export_btn.property("agentHighlight") == "review"

        clr = _run_while_pumping_qt(
            app,
            lambda: client.send_jsonrpc(
                {
                    "jsonrpc": "2.0",
                    "id": 22,
                    "method": "tools/call",
                    "params": {"name": "clear_ui_highlights", "arguments": {}},
                }
            ),
        )
        assert (
            clr is not None
            and "export.export_btn" in clr["result"]["structuredContent"]["data"]["cleared"]
        )

        # Load manifest and run synthetic chart + develop_and_export via MCP
        manifest = (
            Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        )
        mf_res = _run_while_pumping_qt(
            app,
            lambda: client.send_jsonrpc(
                {
                    "jsonrpc": "2.0",
                    "id": 23,
                    "method": "tools/call",
                    "params": {
                        "name": "load_calibration_manifest",
                        "arguments": {"manifest_path": str(manifest)},
                    },
                }
            ),
        )
        assert mf_res is not None and mf_res["result"]["isError"] is False
        assert win.input_section.manifest_edit.text() == str(manifest)
        assert mf_res["result"]["structuredContent"]["data"]["status"] == "running"
        deadline = time.monotonic() + 10
        while win.state.tasks.snapshot()["active"] is not None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        app.processEvents()
        assert win.state.tasks.snapshot()["active"] is None

        # Inject synthetic cached preview/frame and test chart placement + measurement via MCP
        pattern = BAYER_PATTERNS["GBRG"]
        gt = np.full((100, 150, 3), 0.5 * 3827.0, dtype=np.float64)
        cfa_dn = remosaic_rgb_to_bayer(gt, pattern)
        sensor = SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="GBRG",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 3827.0),
        )
        frame = RawFrame(
            buffer=ImageBuffer(
                data=cfa_dn,
                descriptor=SignalDescriptor(
                    domain=Domain.DECODED_CFA_DN,
                    layout=Layout.BAYER,
                    channels=("R", "G1", "G2", "B"),
                    unit="DN",
                    encoding="raw_native",
                    white_balance_state=WhiteBalanceState.UNBALANCED,
                    coordinate_system=CoordinateSystem.RAW_VISIBLE,
                    geometry=Geometry(visible_size=(100, 150)),
                    dtype="float64",
                ),
            ),
            sensor=sensor,
            source_sha256="synthetic-raw-sha",
        )
        win.state.raw_path = Path("synthetic.nef")
        win.preview_service._cached_path = win.state.raw_path
        win.preview_service._cached_frame = frame
        win.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
        win.preview_service._cached_pattern = pattern
        win._latest_preview = PreviewResult(
            np.zeros((50, 75, 3), dtype=np.uint8),
            np.full((50, 75, 3), 0.5, dtype=np.float32),
            0.0,
            0.0,
            True,
            True,
        )
        win.preview_canvas.set_image(win._latest_preview.display_rgb_u8)

        roi_res = _run_while_pumping_qt(
            app,
            lambda: client.send_jsonrpc(
                {
                    "jsonrpc": "2.0",
                    "id": 24,
                    "method": "tools/call",
                    "params": {
                        "name": "select_chart_and_place_roi",
                        "arguments": {"chart_id": "classic"},
                    },
                }
            ),
        )
        assert (
            roi_res is not None
            and roi_res["result"]["structuredContent"]["data"]["patch_count"] == 24
        )

        meas_res = _run_while_pumping_qt(
            app,
            lambda: client.send_jsonrpc(
                {
                    "jsonrpc": "2.0",
                    "id": 25,
                    "method": "tools/call",
                    "params": {"name": "measure_chart_cfa", "arguments": {}},
                }
            ),
        )
        assert (
            meas_res is not None
            and meas_res["result"]["structuredContent"]["data"]["status"] == "running"
        )
        deadline = time.monotonic() + 10
        while win.state.tasks.snapshot()["active"] is not None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        app.processEvents()
        assert win.state.tasks.snapshot()["active"] is None
        assert win.mcp_bridge.controller.get_chart_measurements()["data"]["patch_count"] == 24

        # Verify develop_and_export executes through pipeline service
        out_tif = tmp_path / "mcp_out.tif"
        monkeypatch.setattr(
            "scientific_raw.mcp.controller_export.develop_raw_service",
            lambda raw_path, **kwargs: (
                None,
                SimpleNamespace(
                    model_dump=lambda mode="json": {
                        "status": "success",
                        "output": str(kwargs["output_path"]),
                    },
                    model_dump_json=lambda indent=2: json.dumps({"status": "success"}),
                    steps=[],
                    warnings=[],
                ),
                SimpleNamespace(model_dump=lambda mode="json": {"profile_source": "manifest"}),
            ),
        )
        completed: list[str] = []
        on_done = win.export_section._on_export_done

        def record_export(result: tuple) -> None:
            completed.append(result[0])
            on_done(result)

        monkeypatch.setattr(win.export_section, "_on_export_done", record_export)
        exp_res = _run_while_pumping_qt(
            app,
            lambda: client.send_jsonrpc(
                {
                    "jsonrpc": "2.0",
                    "id": 26,
                    "method": "tools/call",
                    "params": {
                        "name": "develop_and_export",
                        "arguments": {"output_path": str(out_tif)},
                    },
                }
            ),
        )
        assert exp_res is not None and exp_res["result"]["isError"] is False
        assert exp_res["result"]["structuredContent"]["data"]["status"] == "running"
        deadline = time.monotonic() + 10
        while win.state.tasks.snapshot()["active"] is not None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        app.processEvents()
        assert win.state.tasks.snapshot()["last"]["status"] == "completed"
        assert (tmp_path / "mcp_out.report.json").is_file()
        # The window is updated as after an export of its own.
        assert win.state.last_export_context["output_path"] == str(out_tif)
        assert win.state.last_export_report == {"status": "success", "output": str(out_tif)}
        assert completed == [str(out_tif)]
        assert "develop_and_export" in win.agent_history_view.toPlainText()
    finally:
        win.close()


def test_knowledge_auth_dialog_ui(tmp_path: Path) -> None:
    app = _get_app()
    calls: list[dict[str, Any]] = []

    def _http(
        method: str,
        url: str,
        params: dict[str, Any] | None,
        json_body: dict[str, Any] | None,
        headers: dict[str, str] | None,
        timeout_seconds: float,
    ) -> HttpResponseData:
        calls.append({"method": method, "url": url})
        if url.endswith("/v1/auth/login"):
            return HttpResponseData(
                status_code=200,
                body_text="{}",
                json_data={
                    "access_token": "tok_dialog_abcdef123456",
                    "role": "reader",
                    "client_id": "raw_machine",
                    "default_env": "production",
                },
            )
        return HttpResponseData(status_code=200, body_text="{}", json_data={"status": "ok"})

    mgr = KnowledgeAuthManager(
        store_path=tmp_path / "dlg_auth.json", auto_load=False, http_request_fn=_http
    )
    dlg = KnowledgeAuthDialog(mgr)
    try:
        assert "Not signed in." in dlg.status_label.text()
        assert not dlg.verify_btn.isEnabled()

        # Simulate synchronous login snapshot update
        snap = mgr.login("alice", "pw", persist_token=False, local_ttl_hours=48.0)
        dlg._load_snapshot(snap)
        app.processEvents()
        assert "Signed in as 'alice'" in dlg.status_label.text()
        assert dlg.verify_btn.isEnabled()
        assert dlg.selected_local_ttl_hours() == pytest.approx(48.0)

        dlg._on_logout()
        assert "Not signed in." in dlg.status_label.text()
    finally:
        dlg.close()


def test_cli_mcp_config_prints_valid_json(capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli_main(["mcp", "config", "--port", "8766"])
    assert rc == 0
    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert (
        parsed["streamable_http"]["mcpServers"]["scientific-raw"]["url"]
        == "http://127.0.0.1:8766/mcp"
    )
    assert "--port" in parsed["stdio_bridge"]["mcpServers"]["scientific-raw"]["args"]


def test_qt_dispatcher_cancels_queued_call_on_timeout_and_skips_execution() -> None:
    app = _get_app()
    dispatcher = QtMainThreadDispatcher()
    executed: list[str] = []

    def _call() -> str:
        executed.append("ran")
        return "ok"

    # Main thread is not pumping events yet, so the queued task expires in the queue.
    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(lambda: dispatcher.run_on_main_thread(_call, timeout=0.05))
        with pytest.raises(TimeoutError):
            fut.result(timeout=2.0)

    # Drain Qt event queue after timeout: the cancelled slot must not run _call().
    for _ in range(5):
        app.processEvents()
        time.sleep(0.01)
    assert executed == []

    # Same guarantee via McpProtocolHandler: timed-out tools/call must not mutate later.
    ctrl = ScientificRawAgentController()
    reg = build_default_registry(ctrl)
    proto = McpProtocolHandler(
        reg,
        McpServerConfig(),
        dispatch_wrapper=lambda fn: dispatcher.run_on_main_thread(fn, timeout=0.05),
    )
    assert ctrl.session.params.exposure_ev == 0.0
    with ThreadPoolExecutor(max_workers=1) as pool:
        rpc_fut = pool.submit(
            lambda: proto.handle_payload(
                {
                    "jsonrpc": "2.0",
                    "id": 99,
                    "method": "tools/call",
                    "params": {
                        "name": "update_parameters",
                        "arguments": {"exposure_ev": 2.5},
                    },
                }
            )
        )
        rpc_resp = rpc_fut.result(timeout=2.0)
    assert rpc_resp is not None
    assert rpc_resp["result"]["isError"] is True
    assert rpc_resp["result"]["structuredContent"]["error_code"] == "EXECUTION_ERROR"
    assert rpc_resp["result"]["structuredContent"]["exception_type"] == "TimeoutError"

    for _ in range(5):
        app.processEvents()
        time.sleep(0.01)
    assert ctrl.session.params.exposure_ev == 0.0


def test_qt_dispatcher_in_flight_timeout_does_not_corrupt_future_state() -> None:
    app = _get_app()
    dispatcher = QtMainThreadDispatcher()
    captured_futs: list[Future[Any]] = []
    orig_slot = dispatcher._execute_slot

    def _recording_slot(box: tuple[Callable[[], Any], Future[Any]]) -> None:
        captured_futs.append(box[1])
        orig_slot(box)

    dispatcher._invoke_signal.disconnect()
    dispatcher._invoke_signal.connect(_recording_slot)

    started = threading.Event()
    worker_timed_out = threading.Event()
    slot_errors: list[BaseException] = []

    def _slow_in_flight() -> str:
        started.set()
        worker_timed_out.wait(timeout=2.0)
        return "finished"

    def _worker() -> None:
        try:
            dispatcher.run_on_main_thread(_slow_in_flight, timeout=0.15)
        except TimeoutError:
            worker_timed_out.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        worker_fut = pool.submit(_worker)
        deadline = time.monotonic() + 2.0
        while not started.is_set() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.002)
        try:
            # _slow_in_flight has finished once processEvents returns above.
            worker_fut.result(timeout=2.0)
        except BaseException as exc:  # noqa: BLE001
            slot_errors.append(exc)

    assert slot_errors == []
    assert started.is_set()
    assert worker_timed_out.is_set()
    assert len(captured_futs) == 1
    assert captured_futs[0].done()
    assert not captured_futs[0].cancelled()
    assert captured_futs[0].result() == "finished"


def test_gui_mcp_bridge_attributes_concurrent_tool_activity_per_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scientific_raw import scratch

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    app = _get_app()
    cfg = McpServerConfig(port=0, discovery_path=str(tmp_path / "m32_bridge.json"))
    auth_mgr = KnowledgeAuthManager(store_path=tmp_path / "auth.json", auto_load=False)
    win = ScientificRawMainWindow(mcp_config=cfg, start_mcp=False, auth_manager=auth_mgr)
    try:
        emitted_tools: list[str] = []
        win.mcp_bridge.agent_activity.connect(emitted_tools.append)

        alpha_entered = threading.Event()
        beta_finished = threading.Event()

        def _alpha_call() -> str:
            alpha_entered.set()
            beta_finished.wait(timeout=2.0)
            return "alpha-ok"

        def _run_alpha() -> Any:
            win.mcp_bridge._handle_tool_started("tool_alpha", "color_wb")
            try:
                return win.mcp_bridge._dispatch_mcp_call(_alpha_call)
            finally:
                win.mcp_bridge._handle_tool_finished("tool_alpha", "color_wb", True)

        def _run_beta() -> None:
            win.mcp_bridge._handle_tool_started("tool_beta", "knowledge")
            try:
                win.mcp_bridge._on_background_tool_executed("tool_beta")
            finally:
                win.mcp_bridge._handle_tool_finished("tool_beta", "knowledge", True)
                beta_finished.set()

        with ThreadPoolExecutor(max_workers=2) as pool:
            alpha_fut = pool.submit(_run_alpha)
            beta_fut = pool.submit(lambda: (alpha_entered.wait(timeout=2.0), _run_beta())[1])

            deadline = time.monotonic() + 2.0
            while not alpha_fut.done() and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.002)
            assert alpha_entered.is_set()
            beta_fut.result(timeout=2.0)
            assert alpha_fut.result(timeout=2.0) == "alpha-ok"

        for _ in range(5):
            app.processEvents()
            time.sleep(0.005)
        assert emitted_tools == ["tool_beta", "tool_alpha"]
        assert win.mcp_bridge._last_tool_name in {"tool_alpha", "tool_beta"}

        # A resource/prompt dispatch without _handle_tool_started must not re-emit prior tool.
        emitted_tools.clear()
        res = _run_while_pumping_qt(
            app,
            lambda: win.mcp_bridge._dispatch_mcp_call(lambda: "resource-ok"),
        )
        assert res == "resource-ok"
        assert emitted_tools == []
    finally:
        win.close()


def test_gui_health_endpoint_succeeds_even_when_gui_thread_is_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scientific_raw import scratch

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    app = _get_app()
    cfg = McpServerConfig(port=0, discovery_path=str(tmp_path / "m33_bridge.json"))
    auth_mgr = KnowledgeAuthManager(store_path=tmp_path / "auth.json", auto_load=False)
    win = ScientificRawMainWindow(mcp_config=cfg, start_mcp=True, auth_manager=auth_mgr)
    try:
        win.state.raw_path = Path("sample_chart.raf")
        win.state.params.mode = "standard"

        client = BridgeHttpClient(cfg)
        live_health = _run_while_pumping_qt(app, client.check_health)
        assert live_health["status"] == "ok"
        assert live_health["gui_connected"] is True
        assert live_health["gui_responsive"] is True
        assert live_health["raw_loaded"] is True
        assert live_health["raw_name"] == "sample_chart.raf"
        assert live_health["mode"] == "standard"

        # Now call /health synchronously from the GUI main thread without pumping events
        # (simulating a blocked GUI thread or modal operation): /health must still respond 200 ok.
        blocked_health = client.check_health()
        assert blocked_health["status"] == "ok"
        assert blocked_health["gui_connected"] is True
        assert blocked_health["gui_responsive"] is False
        assert blocked_health["raw_loaded"] is True
        assert blocked_health["raw_name"] == "sample_chart.raf"
        assert blocked_health["mode"] == "standard"

        for _ in range(5):
            app.processEvents()
            time.sleep(0.005)
    finally:
        win.close()


def test_gui_mcp_sync_widgets_prevents_signal_cascades_and_syncs_tone_noise_backends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scientific_raw import scratch

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    _get_app()
    cfg = McpServerConfig(port=0, discovery_path=str(tmp_path / "m36_bridge.json"))
    auth_mgr = KnowledgeAuthManager(store_path=tmp_path / "auth.json", auto_load=False)
    win = ScientificRawMainWindow(mcp_config=cfg, start_mcp=False, auth_manager=auth_mgr)
    try:
        cascaded_signals: list[str] = []
        win.state.params_changed.connect(lambda: cascaded_signals.append("state.params_changed"))
        win.input_section.color_source_combo.currentIndexChanged.connect(
            lambda _i: cascaded_signals.append("input.color_source_combo")
        )
        win.tone_section.tone_source_combo.currentIndexChanged.connect(
            lambda _i: cascaded_signals.append("tone.tone_source_combo")
        )
        win.noise_section.source.currentIndexChanged.connect(
            lambda _i: cascaded_signals.append("noise.source")
        )

        # 1. Switch to calibrated/standard mode with profile tone curve, manual noise,
        #    manual LCA and JPEG export without firing widget cascades.
        p = win.state.params
        p.mode = "standard"
        p.apply_tone_curve = True
        p.denoise_source = "MANUAL"
        p.lca_enabled = True
        p.lca_method = "manual"
        p.output_format = "jpeg"
        p.color_space = "srgb"

        win.mcp_bridge._sync_widgets_from_params()

        assert cascaded_signals == []
        assert win.tone_section.tone_source_combo.currentData() == "profile"
        assert win._compute_actions["cpu"].isChecked()  # the test session computes on the CPU
        assert win.noise_section.source.isEnabled() is True
        assert win.noise_section.sigmas["R"].isEnabled() is True
        assert win.noise_section.signal_min.isEnabled() is True
        assert win.noise_section.mode_hint.isHidden() is True
        assert win.optics_section.lca.mode.currentData() == "manual"
        assert win.export_section.quality_spin.isEnabled() is True
        assert win.export_section.encoding_combo.isEnabled() is False

        # 2. Switch back to strict mode + off tone curve + TIFF:
        #    noise controls must disable (even when denoise_source == "MANUAL") and show mode_hint.
        p.mode = "strict"
        p.apply_tone_curve = False
        p.output_format = "tiff"

        win.mcp_bridge._sync_widgets_from_params()

        assert cascaded_signals == []
        assert win.tone_section.tone_source_combo.currentData() == "off"
        assert win.noise_section.source.isEnabled() is False
        assert win.noise_section.denoise_strength.isEnabled() is False
        assert win.noise_section.sigmas["R"].isEnabled() is False
        assert win.noise_section.signal_min.isEnabled() is False
        assert win.noise_section.mode_hint.isHidden() is False
        assert win.export_section.quality_spin.isEnabled() is False
        assert win.export_section.encoding_combo.isEnabled() is True
    finally:
        win.close()


def test_gui_close_stops_mcp_server_cancels_waiting_dispatch_and_guards_qobject(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from concurrent.futures import CancelledError

    import shiboken6

    from scientific_raw import scratch

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    app = _get_app()
    cfg = McpServerConfig(
        port=0,
        discovery_path=str(tmp_path / "m38_bridge.json"),
        request_timeout_seconds=120.0,
    )
    auth_mgr = KnowledgeAuthManager(store_path=tmp_path / "auth.json", auto_load=False)
    win = ScientificRawMainWindow(mcp_config=cfg, start_mcp=True, auth_manager=auth_mgr)
    executed: list[str] = []

    def _never_runs() -> str:
        executed.append("ran")
        return "unexpected"

    # Interactive toggle OFF -> ON must stop cleanly and remain reusable.
    win.mcp_toggle_action.setChecked(False)
    app.processEvents()
    assert not win.mcp_bridge.is_running
    win.mcp_toggle_action.setChecked(True)
    app.processEvents()
    assert win.mcp_bridge.is_running

    bridge = win.mcp_bridge
    dispatcher = bridge.dispatcher
    with ThreadPoolExecutor(max_workers=1) as pool:
        waiter_fut = pool.submit(lambda: bridge._dispatch_mcp_call(_never_runs))
        deadline = time.monotonic() + 2.0
        while not dispatcher._state.in_flight and time.monotonic() < deadline:
            time.sleep(0.002)
        assert dispatcher._state.in_flight

        t0 = time.monotonic()
        win.close()
        elapsed = time.monotonic() - t0
        assert elapsed < 3.0

        with pytest.raises((CancelledError, RuntimeError)):
            waiter_fut.result(timeout=2.0)

    assert not bridge.is_running
    for _ in range(5):
        app.processEvents()
        time.sleep(0.005)
    assert executed == []

    # Post-close callbacks and deleted QObjects must not crash or emit on destroyed C++ wrappers.
    bridge._handle_tool_started("post_close_tool", "export")
    bridge._handle_tool_finished("post_close_tool", "export", True)
    bridge._on_background_tool_executed("post_close_tool")
    bridge._sync_gui_from_controller("params_updated", {"refresh_preview": True})
    with pytest.raises(RuntimeError):
        dispatcher.run_on_main_thread(_never_runs, timeout=1.0)

    # Also simulate QObject destruction via shiboken6.delete with an active standalone dispatcher.
    from PySide6.QtCore import QObject

    parent_obj = QObject()
    stand_disp = QtMainThreadDispatcher(parent_obj)
    with ThreadPoolExecutor(max_workers=1) as pool:
        fut2 = pool.submit(lambda: stand_disp.run_on_main_thread(_never_runs, timeout=120.0))
        deadline = time.monotonic() + 2.0
        while not stand_disp._state.in_flight and time.monotonic() < deadline:
            time.sleep(0.002)
        assert stand_disp._state.in_flight
        shiboken6.delete(parent_obj)
        with pytest.raises((CancelledError, RuntimeError)):
            fut2.result(timeout=2.0)
    assert executed == []


def test_bridge_http_client_logs_warning_on_corrupt_discovery_and_falls_back(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    disc = tmp_path / "corrupt_bridge.json"
    disc.write_text("{not-valid-json", encoding="utf-8")
    cfg = McpServerConfig(port=8799, discovery_path=str(disc))
    client = BridgeHttpClient(cfg)

    with caplog.at_level(logging.WARNING, logger="scientific_raw.mcp.server"):
        endpoint = client.resolve_endpoint()

    assert endpoint == cfg.http_url
    assert any("MCP discovery" in rec.message for rec in caplog.records)
