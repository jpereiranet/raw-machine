"""Every route that develops the session must hand the engine the same parameters."""

import time
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from scientific_raw import scratch
from scientific_raw.detail.service import request_from_state
from scientific_raw.gui import hfp_service
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.gui.sections import export_output
from scientific_raw.gui.state import session_develop_arguments
from scientific_raw.mcp import controller_export
from scientific_raw.mcp.controller import ScientificRawAgentController


class _Captured(Exception):
    """Stops a route once its engine arguments are recorded."""


def _prepare(state: Any, tmp_path: Path) -> None:
    state.raw_path = tmp_path / "input.raw"
    state.profile_path = tmp_path / "profile.dcp"
    params = state.params
    params.color_space = "srgb"
    params.mode = "standard"  # sharpening and denoising only travel in this mode
    params.demosaicing = "mhc"
    params.exposure_ev = 0.75
    params.apply_tone_curve = True
    params.apply_look_table = True
    params.sharpen_amount = 0.6
    params.sharpen_radius = 1.4
    state.chart_neutral = [0.5, 1.0, 0.7]
    state.chart_exposure_gain = 1.25
    state.chart_wb_evidence = {"patch": "N5"}


def _recorder(seen: list[dict[str, Any]]) -> Any:
    def develop(raw: Path, **kwargs: Any) -> Any:
        seen.append(kwargs)
        raise _Captured

    return develop


def _assert_same_parameters(sent: dict[str, Any], expected: dict[str, Any]) -> None:
    assert {key: sent.get(key) for key in expected} == expected


def test_agent_export_and_hfp_send_the_session_arguments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    exported: list[dict[str, Any]] = []
    rendered: list[dict[str, Any]] = []
    monkeypatch.setattr(controller_export, "develop_raw_service", _recorder(exported))
    monkeypatch.setattr(hfp_service, "develop_raw_service", _recorder(rendered))
    controller = ScientificRawAgentController()
    _prepare(controller.session, tmp_path)
    expected = session_develop_arguments(controller.session)
    assert expected["sharpen_options"]["amount"] == 0.6
    assert expected["camera_neutral_override"] == [0.5, 1.0, 0.7]

    with pytest.raises(_Captured):
        controller.develop_and_export(output_path=str(tmp_path / "out.tif"))
    with pytest.raises(_Captured):
        hfp_service.render_hfp(
            hfp_service.capture_hfp_request(controller.session), controller.session.scratch
        )

    _assert_same_parameters(exported[0], expected)
    _assert_same_parameters(rendered[0], expected)


def test_window_export_sends_the_session_arguments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    exported: list[dict[str, Any]] = []
    monkeypatch.setattr(export_output, "develop_raw_service", _recorder(exported))
    monkeypatch.setattr(
        export_output.QFileDialog,
        "getSaveFileName",
        lambda *_, **__: (str(tmp_path / "out.tif"), ""),
    )
    for dialog in ("warning", "critical", "information"):
        monkeypatch.setattr(export_output.QMessageBox, dialog, lambda *_, **__: None)
    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    try:
        _prepare(window.state, tmp_path)
        expected = session_develop_arguments(window.state)
        window.export_section._on_export_clicked()
        deadline = time.monotonic() + 10
        while not exported and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        window.pool.waitForDone(10_000)
        app.processEvents()
        _assert_same_parameters(exported[0], expected)
    finally:
        window.close()


def test_developed_detail_request_uses_the_session_arguments(tmp_path: Path) -> None:
    controller = ScientificRawAgentController()
    _prepare(controller.session, tmp_path)
    expected = session_develop_arguments(controller.session)
    request = request_from_state(controller.session, stage="developed")
    sent = {**request.develop_options, "demosaicing": request.demosaicing}
    # Detail always develops to XYZ D50 and compares settings as JSON values.
    del expected["color_space"]
    expected["noise_chart_regions"] = expected["noise_chart_regions"] or None
    _assert_same_parameters(sent, expected)
