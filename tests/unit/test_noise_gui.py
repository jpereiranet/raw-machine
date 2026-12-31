"""E6 noise control, report display and MCP parameter checks."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication, QFileDialog

from scientific_raw.core.domains import Domain
from scientific_raw.gui.sections.export_output import ExportOutputSection
from scientific_raw.gui.sections.noise import NoiseSection
from scientific_raw.gui.sections.tone import ToneSection
from scientific_raw.gui.state import GuiSessionState, noise_options_from_parameters
from scientific_raw.gui.widgets.accordion import AccordionContainer, AccordionSection
from scientific_raw.gui.widgets.analysis_tabs import NoiseTab
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import McpParameterError
from scientific_raw.provenance.recipe import ProcessingReport, StepExecutionRecord


def app():
    return QApplication.instance() or QApplication([])


def test_noise_follows_the_mode():
    qt_app = app()
    state = GuiSessionState()
    section = NoiseSection(state)
    try:
        assert state.params.mode == "strict" and noise_options_from_parameters(state.params) is None
        assert not section.denoise_strength.isEnabled() and not section.evaluate_button.isEnabled()
        assert not section.mode_hint.isHidden()
        state.params.mode = "standard"
        state.notify_params_changed(refresh_preview=False)
        assert noise_options_from_parameters(state.params)["authorized"] is True
        assert section.denoise_strength.isEnabled() and section.evaluate_button.isEnabled()
        assert section.mode_hint.isHidden()
        assert not section.signal_min.isEnabled()  # manual values only with a manual source
    finally:
        section.close()
        assert qt_app is not None


def test_tone_and_noise_fit_sidebar_and_keep_manual_values():
    qt_app = app()
    state = GuiSessionState()
    state.params.mode = "standard"
    sidebar = AccordionContainer()
    sidebar.resize(340, 600)
    noise = NoiseSection(state)
    for title, content in (("Tono", ToneSection(state)), ("Ruido", noise)):
        section = AccordionSection(title, icon_name="sliders-horizontal")
        section.set_content_widget(content)
        sidebar.add_section(section)
    try:
        sidebar.show()
        qt_app.processEvents()
        assert sidebar.horizontalScrollBar().maximum() == 0
        noise.source.setCurrentIndex(noise.source.findData("MANUAL"))
        for index, spin in enumerate(noise.sigmas.values(), 1):
            spin.setValue(index / 1000)
        noise.signal_min.setValue(0.1)
        noise.signal_max.setValue(0.8)
        assert [
            state.params.denoise_sigma_r,
            state.params.denoise_sigma_g1,
            state.params.denoise_sigma_g2,
            state.params.denoise_sigma_b,
        ] == pytest.approx([0.001, 0.002, 0.003, 0.004])
        assert state.params.denoise_signal_min == pytest.approx(0.1)
        assert state.params.denoise_signal_max == pytest.approx(0.8)
    finally:
        sidebar.close()


def test_noise_gui_manual_settings_and_diagnostic_table():
    qt_app = app()
    state = GuiSessionState()
    section = NoiseSection(state)
    try:
        state.params.mode = "standard"
        state.notify_params_changed(refresh_preview=False)
        section.source.setCurrentIndex(section.source.findData("MANUAL"))
        for spin in section.sigmas.values():
            spin.setValue(0.02)
        opts = noise_options_from_parameters(state.params)
        assert opts["authorized"] is True and opts["source"] == "MANUAL"
        assert opts["manual_model"]["channels"]["G2"]["variance"] == pytest.approx(0.0004)
        calls = []
        section.evaluate_requested.connect(lambda: calls.append(True))
        section.evaluate_button.click()
        assert calls == [True]
        section.denoise_radius.setValue(3)
        with pytest.raises(ValueError, match="even integer"):
            noise_options_from_parameters(state.params)
    finally:
        section.close()
        assert qt_app is not None


def test_mcp_noise_options_validate_new_ranges():
    controller = ScientificRawAgentController()
    controller.update_parameters(
        denoise_source="MANUAL", denoise_radius=4, denoise_strength=0.25, denoise_sigma_r=0.02
    )
    assert controller.session.params.denoise_radius == 4
    assert controller.session.params.denoise_source == "MANUAL"
    with pytest.raises(McpParameterError):
        controller.update_parameters(denoise_radius=3)
    with pytest.raises(McpParameterError):
        controller.update_parameters(denoise_signal_min=2.0, denoise_signal_max=1.0)


def test_noise_tab_displays_neutral_phase_measurements():
    qt_app = app()
    tab = NoiseTab()
    try:
        tab.show_noise(
            {
                "status": "usable",
                "source": "manifest",
                "patches": [
                    {
                        "patch_id": "G1",
                        "channels": {
                            "R": {
                                "count": 100,
                                "mean_before": 0.3,
                                "mean_after": 0.3,
                                "variance_before": 0.0004,
                                "variance_after": 0.0001,
                                "delta_snr_db": 6.02,
                            }
                        },
                    }
                ],
            }
        )
        assert tab.table.rowCount() == 1
        assert tab.table.item(0, 0).text() == "G1"
        assert "Local trial" in tab.state_label.text()
        tab.clear_noise()
        assert tab.table.rowCount() == 0
    finally:
        tab.close()
        assert qt_app is not None


def test_export_diagnostics_do_not_survive_parameter_changes():
    qt_app = app()
    state = GuiSessionState()
    state.params.mode = "standard"
    section = NoiseSection(state)
    export = ExportOutputSection(state, QThreadPool.globalInstance())
    step = StepExecutionRecord(
        step_id="noise",
        operator_id="noise.cfa_nlm",
        version="1.0.0",
        input_domain=Domain.NORMALIZED_LINEAR_CFA,
        output_domain=Domain.NORMALIZED_LINEAR_CFA,
        shape=(8, 8),
        dtype="float64",
        duration_ms=0,
        resolved_params={},
        diagnostics={"status": "bypass"},
    )
    report = ProcessingReport(
        recipe_sha256="a" * 64, mode="strict", status="success", steps=(step,)
    )
    try:
        export._noise_run_revision = state.noise_revision
        export._export_capture_sha256 = "a" * 64
        export._on_export_done(("result.tif", report))
        assert state.last_export_report["status"] == "success"
        assert state.last_export_context["capture_sha256"] == "a" * 64
        assert section.evaluate_button.isEnabled()
        state.notify_params_changed(refresh_preview=False)
        assert section.evaluate_button.isEnabled()
        export._on_export_done(("old-result.tif", report))
        assert section.evaluate_button.isEnabled()
    finally:
        section.close()
        export.close()
        assert qt_app is not None


def test_noise_export_cancellation_remains_available_via_mcp():
    from scientific_raw.execution.cancellation import CancellationToken
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    qt_app = app()
    window = ScientificRawMainWindow(start_mcp=False)
    try:
        export = window.export_section
        assert not hasattr(export, "cancel_noise_btn")
        assert not hasattr(window.noise_section, "cancel_export_button")
        export._noise_cancel_token = CancellationToken()
        export.noise_cancellation_available.emit(True)
        controller = window.mcp_bridge.controller
        assert controller.get_export_status()["data"]["noise_cancellation_available"]
        assert controller.cancel_export_noise()["data"]["requested"]
        assert export._noise_cancel_token.is_cancelled()
        status = controller.get_export_status()["data"]
        assert status["noise_cancellation_requested"]
        assert not status["noise_cancellation_available"]
    finally:
        window.close()
        assert qt_app is not None


def test_gui_export_passes_current_noise_configuration_and_chart(monkeypatch, tmp_path):
    import scientific_raw.gui.sections.export_output as module
    from scientific_raw import scratch

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)

    qt_app = app()
    state = GuiSessionState()
    state.raw_path = Path("input.nef")
    state.params.export_report_json = False
    state.params.mode = "standard"
    state.params.denoise_source = "MANUAL"
    state.params.denoise_sigma_r = 0.02
    state.noise_chart_regions = ("test-region",)
    state.noise_chart_capture_sha256 = "a" * 64
    step = StepExecutionRecord(
        step_id="noise",
        operator_id="noise.cfa_nlm",
        version="1.0.0",
        input_domain=Domain.NORMALIZED_LINEAR_CFA,
        output_domain=Domain.NORMALIZED_LINEAR_CFA,
        shape=(8, 8),
        dtype="float64",
        duration_ms=0,
        resolved_params={},
        diagnostics={"status": "bypass"},
    )
    report = ProcessingReport(
        recipe_sha256="a" * 64, mode="strict", status="success", steps=(step,)
    )
    captured = {}

    def fake_develop(*args, **kwargs):
        captured.update(kwargs)
        return None, report, None

    class ImmediatePool:
        def start(self, worker):
            worker.run()

    monkeypatch.setattr(module, "develop_raw_service", fake_develop)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(tmp_path / "out.tif"), ""))
    export = ExportOutputSection(state, ImmediatePool())
    try:
        export._on_export_clicked()
        assert captured["noise_options"]["source"] == "MANUAL"
        assert captured["noise_chart_regions"] == ("test-region",)
        assert captured["noise_chart_capture_sha256"] == "a" * 64
        assert captured["noise_cancellation_token"] is not None
        # The sidecar is written even though the old recipe flag above is off.
        assert captured["collect_scientific_metrics"] is True
        assert (tmp_path / "out.json").is_file()

        # The sidecar shares the image name: it must never replace the CAL in use.
        state.manifest_path = tmp_path / "cal.json"
        state.manifest_path.write_text("calibration", encoding="utf-8")
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName", lambda *_: (str(tmp_path / "cal.tif"), "")
        )
        for name in ("warning", "critical"):
            monkeypatch.setattr(module.QMessageBox, name, lambda *_: None)
        captured.clear()
        export._on_export_clicked()
        assert not captured
        assert state.manifest_path.read_text(encoding="utf-8") == "calibration"
    finally:
        export.close()
        assert qt_app is not None
