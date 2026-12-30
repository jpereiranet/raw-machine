import hashlib
from dataclasses import asdict
from pathlib import Path

import pytest

from scientific_raw.core.domains import Layout
from scientific_raw.core.metadata import Geometry
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import ScientificRawMcpError
from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe


def test_recipe_audit_checks_complete_parameters_without_changing_session(tmp_path):
    controller = ScientificRawAgentController()
    controller.session.inspection = RawInspectionReport(
        file_name="target.nef",
        file_sha256="a" * 64,
        rawpy_version="test",
        libraw_version="test",
        raw_type="test",
        layout=Layout.BAYER,
        color_desc="RGBG",
        num_colors=3,
        geometry=Geometry(visible_size=(2, 2)),
    )
    before = asdict(controller.session.params)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    adjustments = {
        "neutral": None,
        "tone_nodes": None,
        "exposure_gain": None,
        "wb_evidence": None,
        "tone_evidence": None,
    }
    path = tmp_path / "sample.recipe"
    write_recipe(path, create_recipe(fixture.read_bytes(), before, adjustments))
    result = controller.audit_develop_recipe(str(path))["data"]
    assert result["parameters_status"] == "validated"
    assert result["chart_adjustments_status"] == "validated"
    assert result["authorizes_application"] is False
    assert asdict(controller.session.params) == before
    invalid = {**before, "denoise_radius": 3}
    write_recipe(path, create_recipe(fixture.read_bytes(), invalid, adjustments))
    with pytest.raises(ScientificRawMcpError):
        controller.audit_develop_recipe(str(path))
    assert asdict(controller.session.params) == before


def test_load_recipe_requires_confirmation_and_preserves_session_on_rejection(tmp_path):
    controller = ScientificRawAgentController()
    raw = tmp_path / "target.nef"
    raw.write_bytes(b"synthetic metadata-only capture")
    capture_hash = hashlib.sha256(raw.read_bytes()).hexdigest()
    controller.session.raw_path = raw
    controller.session.inspection = RawInspectionReport(
        file_name=raw.name,
        file_sha256=capture_hash,
        rawpy_version="test",
        libraw_version="test",
        raw_type="test",
        layout=Layout.BAYER,
        color_desc="RGBG",
        num_colors=3,
        geometry=Geometry(visible_size=(2, 2)),
    )
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    params = asdict(controller.session.params)
    params["jpeg_quality"] = 83
    adjustments = {
        "neutral": None,
        "tone_nodes": None,
        "exposure_gain": None,
        "wb_evidence": None,
        "tone_evidence": None,
    }
    path = tmp_path / "sample.recipe"
    recipe = create_recipe(fixture.read_bytes(), params, adjustments)
    write_recipe(path, recipe)
    audit = controller.audit_develop_recipe(str(path))["data"]
    kwargs = {
        "accepted_recipe_sha256": audit["recipe_sha256"],
        "accepted_capture_sha256": capture_hash,
        "accepted_current_manifest_sha256": None,
    }
    before = asdict(controller.session.params)
    with pytest.raises(ScientificRawMcpError):
        controller.load_develop_recipe(str(path), **kwargs)
    assert asdict(controller.session.params) == before and controller.session.manifest_path is None
    controller._ui_sync_callback = lambda action, payload: (_ for _ in ()).throw(
        RuntimeError("sync")
    )
    with pytest.raises(ScientificRawMcpError):
        controller.load_develop_recipe(str(path), accept_deviations=True, **kwargs)
    assert asdict(controller.session.params) == before and controller.session.manifest_path is None
    controller._ui_sync_callback = None
    result = controller.load_develop_recipe(str(path), accept_deviations=True, **kwargs)
    assert result["data"]["authorization"]["target_capture_sha256"] == capture_hash
    assert controller.session.params.jpeg_quality == 83
    assert controller.session.manifest_path == path


def test_gui_recipe_confirmation_cancel_and_accept(tmp_path, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    try:
        raw = tmp_path / "target.nef"
        raw.write_bytes(b"synthetic metadata-only capture")
        capture_hash = hashlib.sha256(raw.read_bytes()).hexdigest()
        window.state.raw_path = raw
        window.state.inspection = RawInspectionReport(
            file_name=raw.name,
            file_sha256=capture_hash,
            rawpy_version="test",
            libraw_version="test",
            raw_type="test",
            layout=Layout.BAYER,
            color_desc="RGBG",
            num_colors=3,
            geometry=Geometry(visible_size=(2, 2)),
        )
        fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        params = asdict(window.state.params)
        params["jpeg_quality"] = 83
        adjustments = {
            "neutral": None,
            "tone_nodes": None,
            "exposure_gain": None,
            "wb_evidence": None,
            "tone_evidence": None,
        }
        path = tmp_path / "sample.recipe"
        write_recipe(path, create_recipe(fixture.read_bytes(), params, adjustments))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), ""))
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
        window._load_develop_recipe()
        assert window.state.manifest_path is None and window.state.params.jpeg_quality == 95
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: pytest.fail(str(a[2])))
        window._load_develop_recipe()
        assert window.state.manifest_path == path
        assert window.state.params.jpeg_quality == 83
        assert window.export_section.quality_spin.value() == 83
        assert window.state.recipe_authorization.target_capture_sha256 == capture_hash
    finally:
        window._preview_timer.stop()
        window.close()
        app.processEvents()


def test_gui_loaded_wb_survives_chart_reset(tmp_path, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

    from scientific_raw.calibration.manifest import load_manifest_json
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    try:
        raw = tmp_path / "target.nef"
        raw.write_bytes(b"synthetic metadata-only capture")
        capture_hash = hashlib.sha256(raw.read_bytes()).hexdigest()
        window.state.raw_path = raw
        window.state.inspection = RawInspectionReport(
            file_name=raw.name,
            file_sha256=capture_hash,
            rawpy_version="test",
            libraw_version="test",
            raw_type="test",
            layout=Layout.BAYER,
            color_desc="RGBG",
            num_colors=3,
            geometry=Geometry(visible_size=(2, 2)),
        )
        fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        manifest, manifest_hash = load_manifest_json(fixture)
        neutral = [0.4, 0.8, 0.7]
        evidence = {
            "capture_sha256": manifest["source_capture"]["sha256"],
            "manifest_sha256": manifest_hash,
            "profile_sha256": manifest["profile"]["sha256"],
            "neutral": neutral,
        }
        adjustments = {
            "neutral": neutral,
            "tone_nodes": None,
            "exposure_gain": None,
            "wb_evidence": evidence,
            "tone_evidence": None,
        }
        params = asdict(window.state.params)
        params["mode"] = "standard"
        path = tmp_path / "wb.recipe"
        write_recipe(path, create_recipe(fixture.read_bytes(), params, adjustments))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), ""))
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: pytest.fail(str(a[2])))
        window._load_develop_recipe()
        assert window.state.chart_neutral == tuple(neutral)
        assert window.color_section.fine_tuning.action_button.isChecked()
        window._clear_chart()
        assert window.state.chart_neutral == tuple(neutral)
        assert window.state.chart_wb_evidence == evidence
        monkeypatch.setattr(window.state.scratch, "rotate", lambda: None)
        window.state.set_raw_inspection(tmp_path / "another.nef", window.state.inspection)
        assert window.state.recipe_authorization is None
        assert window.state.manifest_path is None and window.state.chart_neutral is None
        assert window.state.params.mode == "strict"
    finally:
        window._preview_timer.stop()
        window.close()
        app.processEvents()
