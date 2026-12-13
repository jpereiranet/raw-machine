"""Unit and GUI integration tests for Scientific RAW MCP server and Knowledge Auth dialog."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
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
        domain=Domain.NORMALIZED_LINEAR_CFA, layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"), unit="dimensionless", encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=Geometry(visible_size=(64, 64)), dtype="float64",
    )
    monkeypatch.setattr(PreviewService, "_load_frame", lambda self, path: (object(), None, BAYER_PATTERNS["RGGB"]))
    monkeypatch.setattr(PreviewService, "normalized_cfa", staticmethod(lambda frame, pattern, **kw: ImageBuffer(data, desc)))
    registry = build_default_registry(controller)
    assert registry.get_tool("analyze_lca").read_only
    result = registry.call_tool("analyze_lca", {"mode": "auto", "dtype": "float64"})
    assert result["data"]["diagnostics"]["status"] == "INSUFFICIENT_FEATURES"
    assert result["data"]["session_modified"] is False
    controller._headless_preview = SimpleNamespace(lca_diagnostics={"status": "IDENTITY", "statistics": {}})
    assert registry.call_tool("get_lca_diagnostics", {})["data"]["diagnostics"]["status"] == "IDENTITY"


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

    in_lines = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}),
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
    ) + "\n"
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
    manifest = Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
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
        assert res["result"]["structuredContent"]["data"]["calibration"]["profile_source"] == "manifest"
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
        assert (
            hl is not None
            and hl["result"]["structuredContent"]["data"]["highlighted"] == ["export.export_btn"]
        )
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
            "scientific_raw.mcp.controller.develop_raw_service",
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

    mgr = KnowledgeAuthManager(store_path=tmp_path / "dlg_auth.json", auto_load=False, http_request_fn=_http)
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
    assert parsed["streamable_http"]["mcpServers"]["scientific-raw"]["url"] == "http://127.0.0.1:8766/mcp"
    assert "--port" in parsed["stdio_bridge"]["mcpServers"]["scientific-raw"]["args"]
