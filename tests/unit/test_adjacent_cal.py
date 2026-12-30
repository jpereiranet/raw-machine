"""Automatic CAL selection uses the same validation for GUI and MCP."""

from pathlib import Path

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from scientific_raw.calibration import load_manifest_json
from scientific_raw.core.domains import Layout
from scientific_raw.core.metadata import Geometry
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
from scientific_raw.gui.sections.input_calibration import InputCalibrationSection
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.workflows.pipeline import discover_adjacent_cal

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"


def _report():
    manifest, _ = load_manifest_json(FIXTURE)
    return RawInspectionReport(
        file_name="synthetic",
        file_sha256=manifest["source_capture"]["sha256"],
        rawpy_version="test",
        libraw_version="test",
        raw_type="test",
        layout=Layout.BAYER,
        color_desc="RGBG",
        num_colors=3,
        geometry=Geometry(visible_size=(2, 2)),
        camera_make="NIKON CORPORATION",
        camera_model="NIKON D90",
    )


def test_discovery_only_uses_same_stem(tmp_path):
    raw = tmp_path / "sample.v1.NEF"
    assert discover_adjacent_cal(raw)["status"] == "not_found"
    cal = raw.with_suffix(".cal")
    cal.write_text("{}")
    assert discover_adjacent_cal(raw)["path"] == str(cal)


def test_discovery_reports_access_failure(tmp_path, monkeypatch):
    def denied(_path):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "stat", denied)
    result = discover_adjacent_cal(tmp_path / "sample.nef")
    assert result["status"] == "error"
    assert "denied" in result["error"]


def test_gui_selects_and_validates_adjacent_cal(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    raw = tmp_path / "sample.nef"
    cal = raw.with_suffix(".cal")
    cal.write_bytes(FIXTURE.read_bytes())
    monkeypatch.setattr(
        "scientific_raw.workflows.pipeline.inspect_raw_service", lambda _path: _report()
    )
    state = GuiSessionState()
    pool = QThreadPool()
    panel = InputCalibrationSection(state, pool)
    panel._on_raw_inspected(raw, _report())
    assert pool.waitForDone(10000)
    app.processEvents()
    assert panel.manifest_edit.text() == str(cal)
    assert state.cal_discovery["validation"] == "validated"
    assert state.calibration is not None
    cal.write_text("invalid json")
    panel._on_raw_inspected(raw, _report())
    assert pool.waitForDone(10000)
    app.processEvents()
    assert state.cal_discovery["validation"] == "error"
    assert state.calibration is None
    assert state.calibration_validation_pending
    panel._on_raw_inspected(tmp_path / "other.nef", _report())
    assert state.manifest_path is None
    assert panel.manifest_edit.text() == ""
    assert state.cal_discovery["status"] == "not_found"
    panel.close()


def test_mcp_reports_valid_invalid_and_absent_sidecar(tmp_path, monkeypatch):
    from scientific_raw import scratch

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(
        "scientific_raw.mcp.controller_inputs.inspect_raw_service", lambda _path: _report()
    )
    monkeypatch.setattr(
        "scientific_raw.workflows.pipeline.inspect_raw_service", lambda _path: _report()
    )
    monkeypatch.setattr(
        "scientific_raw.gui.sections.input_calibration.inspect_raw_service", lambda _path: _report()
    )
    raw = tmp_path / "sample.nef"
    raw.write_bytes(b"synthetic")
    cal = raw.with_suffix(".cal")
    cal.write_bytes(FIXTURE.read_bytes())
    controller = ScientificRawAgentController()
    data = controller.load_raw_file(str(raw), render_preview=False)["data"]
    assert data["cal_discovery"]["validation"] == "validated"
    assert controller.get_session_overview()["data"]["manifest_path"] == str(cal)
    cal.write_text("not json")
    data = controller.load_raw_file(str(raw), render_preview=False)["data"]
    assert data["cal_discovery"]["validation"] == "error"
    assert data["calibration"] is None
    cal.unlink()
    data = controller.load_raw_file(str(raw), render_preview=False)["data"]
    assert data["cal_discovery"]["status"] == "not_found"
    assert controller.session.manifest_path is None


def test_mcp_load_updates_gui_cal_control(tmp_path, monkeypatch):
    from scientific_raw import scratch
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(
        "scientific_raw.mcp.controller_inputs.inspect_raw_service", lambda _path: _report()
    )
    monkeypatch.setattr(
        "scientific_raw.workflows.pipeline.inspect_raw_service", lambda _path: _report()
    )
    monkeypatch.setattr(
        "scientific_raw.gui.sections.input_calibration.inspect_raw_service", lambda _path: _report()
    )
    raw = tmp_path / "sample.nef"
    raw.write_bytes(b"synthetic")
    cal = raw.with_suffix(".cal")
    cal.write_bytes(FIXTURE.read_bytes())
    window = ScientificRawMainWindow(start_mcp=False)
    try:
        result = window.mcp_bridge.controller.load_raw_file(str(raw), render_preview=False)
        assert result["data"]["status"] == "running"
        import time

        deadline = time.monotonic() + 10
        while window.state.tasks.snapshot()["active"] is not None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        app.processEvents()
        assert window.state.cal_discovery["validation"] == "validated"
        assert window.input_section.manifest_edit.text() == str(cal)
        assert window.state.calibration is not None
        assert not window._preview_timer.isActive()
        assert window._latest_preview is None
    finally:
        window.close()
