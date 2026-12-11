"""E6 noise control, report display and MCP parameter checks."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QTableWidget

from scientific_raw.gui.sections.noise import NoiseSection
from scientific_raw.gui.state import GuiSessionState, noise_options_from_parameters
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import McpParameterError


def app():
    return QApplication.instance() or QApplication([])


def test_noise_gui_manual_settings_and_diagnostic_table():
    qt_app = app()
    state = GuiSessionState()
    section = NoiseSection(state)
    try:
        assert noise_options_from_parameters(state.params) is None
        section.denoise_check.setChecked(True)
        section.source.setCurrentIndex(section.source.findData("MANUAL"))
        for spin in section.sigmas.values():
            spin.setValue(0.02)
        opts = noise_options_from_parameters(state.params)
        assert opts["authorized"] is True and opts["source"] == "MANUAL"
        assert opts["manual_model"]["channels"]["G2"]["variance"] == pytest.approx(0.0004)
        state.noise_diagnostics_ready.emit({"status": "applied", "source": "user_supplied",
            "chart_comparison": {"patches": [{"patch_id": "P1", "channels": {
                "R": {"count": 100, "mean_before": 0.3, "mean_after": 0.3,
                      "variance_reduction": 0.5, "delta_snr_db": 3.0}}}]}})
        assert section.diagnostics_button.isEnabled()
        section._show_diagnostics()
        assert section._dialog.findChild(QTableWidget).rowCount() == 1
        section.denoise_radius.setValue(3)
        assert not section.diagnostics_button.isEnabled()
        assert section._dialog is None
        with pytest.raises(ValueError, match="entero par"):
            noise_options_from_parameters(state.params)
    finally:
        if section._dialog is not None:
            section._dialog.close()
        section.close()
        assert qt_app is not None


def test_mcp_noise_options_validate_new_ranges():
    controller = ScientificRawAgentController()
    controller.update_parameters(denoise_enabled=True, denoise_source="MANUAL", denoise_radius=4,
                                 denoise_strength=0.25, denoise_sigma_r=0.02)
    assert controller.session.params.denoise_radius == 4
    assert controller.session.params.denoise_source == "MANUAL"
    with pytest.raises(McpParameterError):
        controller.update_parameters(denoise_radius=3)
    with pytest.raises(McpParameterError):
        controller.update_parameters(denoise_signal_min=2.0, denoise_signal_max=1.0)
