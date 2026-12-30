"""Synthetic HFP integration and display lifecycle tests."""

import gc
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from scientific_raw import scratch
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.gui.hfp_service import capture_hfp_request, render_hfp
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.mcp.controller import ScientificRawAgentController


def _fake_develop(raw: Path, **kwargs: object) -> tuple[object, object, None]:
    assert kwargs["output_format"] == "tiff"
    assert kwargs["encoding"] == "float32"
    assert kwargs["color_space"] == "srgb"
    pixels = np.full((16, 20, 3), 0.5, dtype=np.float32)
    return SimpleNamespace(data=pixels), SimpleNamespace(warnings=()), None


def _prepare(state: object, tmp_path: Path) -> None:
    state.raw_path = tmp_path / "input.raw"
    state.profile_path = tmp_path / "profile.dcp"
    state.params.color_space = "srgb"


def test_hfp_incompatible_binding_falls_back_with_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scientific_raw.gui.hfp_service as service

    checks = [{"id": "camera_model", "status": "incompatible", "reason": "CAMERA_MODEL_MISMATCH"}]

    def fail(*args: object, **kwargs: object) -> object:
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            "Calibration binding is incompatible in strict mode",
            details={"checks": checks},
        )

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(service, "develop_raw_service", fail)
    controller = ScientificRawAgentController()
    _prepare(controller.session, tmp_path)
    data = controller.render_high_fidelity_preview()["data"]
    assert data["status"] == "error"
    assert data["diagnostic"]["checks"] == checks
    assert data["diagnostic"]["fallback"] == "preview_existente"
    assert controller.get_high_fidelity_preview()["data"]["diagnostic"] == data["diagnostic"]

    _app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    try:
        window._hfp_running = True
        window._hfp_ready(0, data["diagnostic"])
        assert not window._hfp_running
        assert window.preview_tabs.currentIndex() == 0
        assert window._hfp_diagnostic["checks"] == checks
    finally:
        window.close()


def test_hfp_fallback_does_not_hide_other_profile_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scientific_raw.gui.hfp_service as service

    def fail(*args: object, **kwargs: object) -> object:
        raise ScientificRawError(ErrorCode.PROFILE_SEMANTIC_MISMATCH, "DCP differs from JSON")

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(service, "develop_raw_service", fail)
    controller = ScientificRawAgentController()
    _prepare(controller.session, tmp_path)
    with pytest.raises(ScientificRawError, match="DCP differs"):
        service.render_hfp_with_fallback(
            capture_hfp_request(controller.session), controller.session.scratch
        )


def test_hfp_service_and_headless_mcp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import scientific_raw.gui.hfp_service as service

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(service, "develop_raw_service", _fake_develop)
    controller = ScientificRawAgentController()
    _prepare(controller.session, tmp_path)
    envelope = controller.render_high_fidelity_preview()
    assert envelope["data"]["status"] == "ready"
    assert envelope["action"] == "render_high_fidelity_preview"
    assert envelope["data"]["display_space"] == "srgb_assumed"
    histogram = envelope["data"]["histogram"]
    assert histogram["space"] == "srgb"
    assert histogram["pixels"] == 320
    assert histogram["counts"]["r"][128] == 320
    image = controller.get_high_fidelity_preview(include_image=True, max_dimension=10)["data"][
        "image"
    ]
    assert image["width"] == 10
    controller.session.noise_revision += 1
    assert controller.get_high_fidelity_preview()["data"]["status"] == "stale"
    controller._headless_hfp = None
    gc.collect()
    controller.session.scratch.close()


def test_hfp_histogram_uses_encoded_export_space_before_display_conversion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scientific_raw.gui.hfp_service as service

    pixels = np.array([[[0.25, 0.5, 1.2], [-0.1, 0.5, 0.75]]], dtype=np.float32)
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(
        service,
        "develop_raw_service",
        lambda *a, **k: (SimpleNamespace(data=pixels), SimpleNamespace(warnings=()), None),
    )
    controller = ScientificRawAgentController()
    _prepare(controller.session, tmp_path)
    controller.session.params.color_space = "adobe_rgb"
    try:
        result = controller.render_high_fidelity_preview()["data"]
        hist = result["histogram"]
        assert hist["space"] == "adobe_rgb"
        assert hist["representation"] == "encoded_working_rgb"
        assert hist["counts"]["r"][64] == 1
        assert hist["counts"]["r"][0] == 1
        assert hist["counts"]["b"][255] == 1
        assert hist["below_zero_fraction"] == pytest.approx(1 / 6)
        assert hist["above_one_fraction"] == pytest.approx(1 / 6)
    finally:
        controller._headless_hfp = None
        gc.collect()
        controller.session.scratch.close()


def test_hfp_tab_is_independent_and_becomes_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scientific_raw.gui.hfp_service as service

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(service, "develop_raw_service", _fake_develop)
    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    try:
        _prepare(window.state, tmp_path)
        from scientific_raw.gui.preview_service import PreviewResult

        fast = PreviewResult(
            np.zeros((8, 8, 3), np.uint8), np.ones((8, 8, 3), np.float32), 0, 0, False
        )
        window._latest_preview = fast
        window.histogram.update_from_rgb(fast.linear_rgb)
        started = window.mcp_bridge.registry.call_tool("render_high_fidelity_preview", {})
        assert started["data"]["status"] == "running"
        deadline = time.monotonic() + 10
        while window._hfp_running and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert not window._hfp_running
        assert window._hfp_result is not None
        assert window._latest_preview is fast
        assert window.histogram._last_rgb is fast.linear_rgb
        assert window.histogram.hfp_button.isChecked()
        assert window.histogram.scale_combo.currentData() == "srgb"
        assert not window.histogram.scale_combo.isEnabled()
        view = window.mcp_bridge.registry.call_tool(
            "set_preview_view", {"histogram_scope": "full", "histogram_scale": "linear"}
        )
        assert view["data"]["histogram_scope"] == "full"
        assert window.histogram.scale_combo.isEnabled()
        view = window.mcp_bridge.registry.call_tool("set_preview_view", {"histogram_scope": "hfp"})
        assert view["data"]["histogram_scope"] == "hfp"
        assert view["data"]["histogram_scale"] == "srgb"
        assert (
            window.mcp_bridge.registry.call_tool("get_preview_data", {})["data"]["histogram"][
                "scope"
            ]
            == "hfp"
        )
        assert window.hfp_canvas.plot_widget.getViewBox().getMenu(None) is None
        assert window.preview_canvas.plot_widget.getViewBox().getMenu(None) is not None
        assert window.preview_tabs.indexOf(window.hfp_tab) == 1
        assert not window.chart_controls.place_button.isEnabled()
        assert not window.chart_controls.auto_button.isEnabled()
        assert not window.chart_controls.sample_button.isEnabled()
        assert not window.chart_controls.measure_button.isEnabled()
        window.state.notify_params_changed(refresh_preview=False)
        assert window._hfp_stale
        assert "stale" in window.histogram.hfp_button.text()
        assert (
            window.mcp_bridge.registry.call_tool("get_high_fidelity_preview", {})["data"]["status"]
            == "stale"
        )
        assert "Stale preview" in window.hfp_canvas.sample_label.text()
        window.preview_tabs.setCurrentIndex(0)
        assert window.chart_controls.place_button.isEnabled()
    finally:
        window.close()


def test_hfp_rejects_non_display_color_space(tmp_path: Path) -> None:
    controller = ScientificRawAgentController()
    _prepare(controller.session, tmp_path)
    controller.session.params.color_space = "xyz_d50"
    with pytest.raises(ValueError, match="sRGB"):
        capture_hfp_request(controller.session)


def test_hfp_button_is_in_separate_column_aligned_with_chart_selector() -> None:
    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    try:
        window.show()
        app.processEvents()
        chart = window.chart_controls
        assert abs(window.histogram.width() - chart.width()) <= 1
        chart_area = chart.layout().itemAt(0).geometry()
        functions_area = chart.layout().itemAt(1).geometry()
        assert functions_area.left() > chart_area.right()
        assert chart.hfp_button.mapTo(chart, chart.hfp_button.rect().topLeft()).y() == (
            chart.chart_combo.mapTo(chart, chart.chart_combo.rect().topLeft()).y()
        )
        assert chart.function_buttons_layout.itemAt(0).widget() is chart.hfp_button
    finally:
        window.close()


def test_hfp_rejects_superpixel(tmp_path: Path) -> None:
    controller = ScientificRawAgentController()
    _prepare(controller.session, tmp_path)
    controller.session.params.demosaicing = "superpixel"
    with pytest.raises(ValueError, match="full-resolution"):
        capture_hfp_request(controller.session)


def test_hfp_rejects_changed_capture(tmp_path: Path) -> None:
    controller = ScientificRawAgentController()
    _prepare(controller.session, tmp_path)
    controller.session.raw_path.write_bytes(b"modified")
    controller.session.inspection = SimpleNamespace(file_sha256="0" * 64)
    request = capture_hfp_request(controller.session)
    with pytest.raises(ValueError, match="RAW file changed"):
        render_hfp(request, controller.session.scratch)


def test_changes_during_hfp_render_mark_result_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scientific_raw.gui.hfp_service as service

    entered, finish = threading.Event(), threading.Event()

    def blocked_develop(raw: Path, **kwargs: object) -> tuple[object, object, None]:
        entered.set()
        assert finish.wait(10)
        return _fake_develop(raw, **kwargs)

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(service, "develop_raw_service", blocked_develop)
    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    try:
        _prepare(window.state, tmp_path)
        window._start_hfp()
        assert entered.wait(10)
        window.state.notify_params_changed(refresh_preview=False)
        finish.set()
        deadline = time.monotonic() + 10
        while window._hfp_running and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert window._hfp_result is not None
        assert window._hfp_stale
    finally:
        finish.set()
        window.close()


def test_hfp_uses_real_scientific_pipeline_with_synthetic_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import runpy

    import scientific_raw.gui.hfp_service as service
    from scientific_raw.workflows import develop_frame_service

    helpers = runpy.run_path(
        str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py")
    )
    frame = helpers["_synthetic_d90_raw_frame"]()
    manifest = helpers["FIXTURE_PATH"]
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(
        service,
        "develop_raw_service",
        lambda _path, **kwargs: develop_frame_service(frame, "GBRG", **kwargs),
    )
    controller = ScientificRawAgentController()
    controller.session.raw_path = tmp_path / "synthetic.raw"
    controller.session.manifest_path = manifest
    controller.session.params.color_space = "srgb"
    result = render_hfp(capture_hfp_request(controller.session), controller.session.scratch)
    assert result.image.shape == (16, 16, 3)
    assert result.metadata["demosaicing"] == "malvar2004"
    assert result.image.min() < result.image.max()
    del result
    gc.collect()
    controller.session.scratch.close()
