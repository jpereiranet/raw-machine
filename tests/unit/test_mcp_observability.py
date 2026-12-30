"""MCP exposes the same numerical results as the local chart workflows."""

import base64
import json
import threading
import time
from types import SimpleNamespace

import numpy as np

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
from scientific_raw.mcp import (
    McpProtocolHandler,
    McpServerConfig,
    ScientificRawAgentController,
    build_default_registry,
)
from scientific_raw.measurement.chart_geometry import PatchRegion
from scientific_raw.measurement.reference_color import LabReference
from scientific_raw.measurement.regions import Region


def test_chart_regions_report_catalog_neutral_headless():
    controller = ScientificRawAgentController()
    controller._headless_chart_id = "classic"
    controller._headless_patches = tuple(
        PatchRegion(ident, Region(0, 0, 2, 2), Region(0, 0, 4, 4)) for ident in ("001", "019")
    )
    data = controller.get_chart_regions()["data"]
    assert data["chart_id"] == "classic"
    assert [region["catalog_neutral"] for region in data["regions"]] == [False, True]


def test_headless_noise_job_retains_full_result_and_invalidates(monkeypatch):
    controller = ScientificRawAgentController()
    rng = np.random.default_rng(42)
    pixels = (1400 + rng.normal(0, 40, (64, 64))).astype(np.float64)
    desc = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(64, 64)),
        dtype="float64",
    )
    sensor = SensorMetadata(
        black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
        white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 4000.0),
    )
    frame = RawFrame(
        ImageBuffer(pixels, desc, applied_operations=("raw.decode@1.0.0",)),
        sensor,
        source_sha256="a" * 64,
    )
    controller.preview_service._cached_frame = frame
    controller.preview_service._cached_pattern = (("R", "G1"), ("G2", "B"))
    controller._headless_preview = SimpleNamespace(
        linear_rgb=np.full((32, 32, 3), 0.35, np.float32), calibrated_rgb=False
    )
    controller._headless_chart_id = "test"
    controller._headless_neutral_ids = ("P1",)
    controller._headless_measurements = [("P1", {}, {})]
    controller._headless_patches = (
        PatchRegion(
            "P1",
            Region(8, 8, 24, 24),
            Region(16, 16, 48, 48),
            raw_selection=np.ones((32, 32), bool),
        ),
    )
    controller.session.params.mode = "standard"
    controller.update_parameters(
        denoise_source="MANUAL",
        denoise_radius=4,
        denoise_sigma_r=0.01,
        denoise_sigma_g1=0.01,
        denoise_sigma_g2=0.01,
        denoise_sigma_b=0.01,
    )
    registry = build_default_registry(controller)
    point = registry.call_tool("measure_preview_point", {"x": 3, "y": 4})["data"]
    assert point["raw_bounds"] == [6, 8, 8, 10]
    assert point["cfa_statistics"]["R"]["count_valid"] == 1
    json.dumps(point, allow_nan=False)
    region_data = registry.call_tool("get_chart_regions", {"include_masks": True})["data"][
        "regions"
    ][0]
    decoded = (
        np.unpackbits(
            np.frombuffer(base64.b64decode(region_data["mask_packed_base64"]), dtype=np.uint8),
            bitorder="big",
        )[: 32 * 32]
        .reshape(32, 32)
        .astype(bool)
    )
    np.testing.assert_array_equal(decoded, controller._headless_patches[0].raw_selection)
    started = registry.call_tool("evaluate_noise_chart", {})
    assert started["data"]["status"] in ("running", "completed")
    deadline = time.monotonic() + 10
    while controller.session.noise_analysis_status == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    data = registry.call_tool("get_noise_diagnostics", {})["data"]
    assert data["status"] == "completed", data
    assert data["context"]["capture_sha256"] == "a" * 64
    assert len(data["context"]["regions"][0]["mask_sha256"]) == 64
    phase = data["result"]["patches"][0]["channels"]["R"]
    assert phase["count"] == 256 and phase["variance_after"] < phase["variance_before"]
    assert data["result"]["patches"][0]["filter"]["status"] == "applied"
    json.dumps(data, allow_nan=False)
    protocol = McpProtocolHandler(registry, McpServerConfig())
    wire = protocol.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "get_noise_diagnostics", "arguments": {}},
        }
    )
    assert wire["result"]["structuredContent"]["data"]["result"]["patches"][0]["patch_id"] == "P1"
    json.dumps(wire, allow_nan=False)
    controller.update_parameters(denoise_strength=0.4)
    assert registry.call_tool("get_noise_diagnostics", {})["data"]["status"] == "stale"
    gate = threading.Event()
    import scientific_raw.noise.chart_evaluation as chart_evaluation

    def blocked(*args, **kwargs):
        gate.wait(2)
        return {"status": "usable", "patches": []}

    monkeypatch.setattr(chart_evaluation, "evaluate_chart_frame", blocked)
    registry.call_tool("evaluate_noise_chart", {})
    assert registry.call_tool("cancel_noise_chart", {})["data"]["cancelled"] is True
    gate.set()
    time.sleep(0.05)
    cancelled = registry.call_tool("get_noise_diagnostics", {})["data"]
    assert cancelled["status"] == "cancelled" and cancelled["result"] is None


def test_preview_and_chart_data_are_json_serializable():
    controller = ScientificRawAgentController()
    controller._headless_preview = SimpleNamespace(
        display_rgb_u8=np.zeros((20, 40, 3), dtype=np.uint8),
        below_zero_fraction=0.0,
        above_one_fraction=0.0,
        wb_applied=False,
        calibrated_rgb=False,
    )
    controller._headless_measurements = [
        (
            "P1",
            {"R": {"mean": 120.0, "std": 3.0, "count_total": 10, "count_valid": 8}},
            {
                "xyz_d50": np.array([0.5, 0.5, 0.5]),
                "lab": np.array([70.0, 1.0, 1.0]),
                "delta_e": 1.0,
            },
        )
    ]
    controller._headless_reference = LabReference(
        {"P1": np.array([70.0, 0.0, 0.0])}, np.ones(3), "synthetic"
    )
    controller._headless_neutral_ids = ("P1",)
    registry = build_default_registry(controller)
    preview = registry.call_tool("get_preview_data", {"include_image": True, "max_dimension": 10})[
        "data"
    ]
    assert preview["image"]["width"] == 10 and preview["image"]["height"] == 5
    assert preview["image"]["mime_type"] == "image/png"
    data = registry.call_tool("get_chart_analysis", {})["data"]
    assert data["oecf_current"][0]["id"] == "P1"
    assert data["wb_current"]["patch_ids"] == ("P1",)
    json.dumps(data, allow_nan=False)
    measurement = registry.call_tool("get_chart_measurements", {})["data"]["patches"][0]
    assert measurement["cfa_statistics"]["R"]["count_excluded"] == 2
    assert measurement["cfa_statistics"]["R"]["saturated_count"] is None


def test_gui_noise_job_exposes_same_result_and_view_controls():
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.main_window import ScientificRawMainWindow
    from scientific_raw.gui.preview_service import PreviewResult

    app = QApplication.instance() or QApplication([])
    win = ScientificRawMainWindow()
    try:
        rng = np.random.default_rng(42)
        pixels = (1400 + rng.normal(0, 40, (64, 64))).astype(np.float64)
        desc = SignalDescriptor(
            domain=Domain.DECODED_CFA_DN,
            layout=Layout.BAYER,
            channels=("R", "G1", "G2", "B"),
            unit="DN",
            encoding="raw_native",
            white_balance_state=WhiteBalanceState.UNBALANCED,
            coordinate_system=CoordinateSystem.RAW_VISIBLE,
            geometry=Geometry(visible_size=(64, 64)),
            dtype="float64",
        )
        sensor = SensorMetadata(
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 4000.0),
        )
        frame = RawFrame(
            ImageBuffer(pixels, desc, applied_operations=("raw.decode@1.0.0",)),
            sensor,
            source_sha256="a" * 64,
        )
        win.preview_service._cached_frame = frame
        win.preview_service._cached_pattern = (("R", "G1"), ("G2", "B"))
        win._chart_patches = (
            PatchRegion(
                "P1",
                Region(8, 8, 24, 24),
                Region(16, 16, 48, 48),
                raw_selection=np.ones((32, 32), bool),
            ),
        )
        win._noise_neutral_ids = ("P1",)
        win._has_chart_measurements = True
        win._latest_preview = PreviewResult(
            np.zeros((32, 32, 3), np.uint8), np.zeros((32, 32, 3), np.float32), 0.0, 0.0, False
        )
        win.histogram.update_from_rgb(np.full((32, 32, 3), 0.3, np.float32))
        p = win.state.params
        p.mode, p.denoise_source, p.denoise_radius = "standard", "MANUAL", 4
        p.denoise_sigma_r = p.denoise_sigma_g1 = p.denoise_sigma_g2 = p.denoise_sigma_b = 0.01
        registry = win.mcp_bridge.registry
        registry.call_tool("evaluate_noise_chart", {})
        deadline = time.monotonic() + 10
        while win.state.noise_analysis_status == "running" and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        data = registry.call_tool("get_noise_diagnostics", {})["data"]
        assert data["status"] == "completed", data
        assert data["result"]["patches"][0]["channels"]["R"]["count"] == 256
        assert win.noise_tab.table.rowCount() == 4
        view = registry.call_tool(
            "set_preview_view", {"histogram_channel": "r", "histogram_scale": "linear"}
        )
        assert view["data"]["histogram_channel"] == "r"
        preview = registry.call_tool("get_preview_data", {})["data"]
        assert preview["view"]["chart_hidden"] is False
        assert len(preview["histogram"]["curves"]["r"]["y"]) == 256
        win.state.notify_params_changed(refresh_preview=False)
        assert registry.call_tool("get_noise_diagnostics", {})["data"]["status"] == "stale"
    finally:
        win.close()
        app.processEvents()
