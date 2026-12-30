"""The single tone source: none, the profile curve or the chart of the capture."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from scientific_raw.color import tone_source_status as tss
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.workflows import inputs

FIXTURE_CAL = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
NODES = ((0.1, 0.2, 0.3), (0.1, 0.2, 0.3))


def _profile_status(manifest=FIXTURE_CAL, source="auto"):
    tss._profile_reason.cache_clear()
    return tss.tone_source_status(manifest, None, None, source, "standard")["profile"]


def test_status_without_profile_and_without_curve():
    assert _profile_status(None, "none") == {"available": False, "reason": "NO_PROFILE"}
    assert _profile_status() == {"available": False, "reason": "NO_TONE_CURVE"}


@pytest.mark.parametrize(
    ("curve", "reason"), [((0.0, 0.0, 1.0, 1.0), None), (None, "CURVE_NOT_DELIVERED")]
)
def test_status_of_a_profile_with_a_curve(monkeypatch, curve, reason):
    profile = SimpleNamespace(has_non_identity_tone_curve=True, tone_curve=curve)
    monkeypatch.setattr(
        inputs, "_resolve_profile_inputs", lambda *_, **__: (None, None, profile, None)
    )
    assert _profile_status() == {"available": reason is None, "reason": reason}
    tss._profile_reason.cache_clear()


def test_active_source():
    assert tss.active_tone_source(False, None, None) == "off"
    assert tss.active_tone_source(True, None, None) == "profile"
    assert tss.active_tone_source(False, NODES, None) == "pchip"
    assert tss.active_tone_source(False, None, 1.1) == "scalar_gain"


def test_headless_profile_curve_replaces_the_chart_adjustment():
    controller = ScientificRawAgentController()
    controller.session.chart_tone_nodes = NODES
    controller.update_parameters(apply_tone_curve=True)
    assert controller.session.chart_tone_nodes is None
    state = controller.get_parameters()["data"]
    assert state["tone_source"] == "profile"
    assert state["tone_sources"]["profile"]["available"] is False


def test_gui_selector_drives_the_state_and_excludes_the_chart():
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    widgets.QApplication.instance() or widgets.QApplication([])
    window = ScientificRawMainWindow()
    section, state = window.tone_section, window.state
    assert section.source() == "off"
    assert section.fine_tuning.isHidden()

    section.set_source("scalar_gain")
    assert not section.fine_tuning.isHidden()
    assert state.params.apply_tone_curve is False

    state.params.mode = "standard"
    state.chart_exposure_gain = 1.1
    section.set_source("profile")
    assert state.params.apply_tone_curve is True
    assert state.chart_exposure_gain is None
    assert section.fine_tuning.isHidden()

    # A change from outside (MCP, recipe) is shown by the selector.
    state.params.apply_tone_curve = False
    state.notify_params_changed()
    assert section.source() == "off"
    window.close()


def test_chart_tone_buttons_reserve_height_after_font_and_source_changes():
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtGui import QFont

    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = widgets.QApplication.instance() or widgets.QApplication([])
    window = ScientificRawMainWindow()
    try:
        window.resize(900, 600)
        window.show()
        window._accordion_sections["tone"].toggle_btn.setChecked(True)
        section = window.tone_section
        for source in ("pchip", "scalar_gain"):
            section.set_source(source)
            for size in (10, 18):
                section.fine_tuning.setFont(QFont("Arial", size))
                app.processEvents()
                for button in (section.fine_tuning.action_button, section.fine_tuning.reset_button):
                    assert button.isVisible()
                    assert button.height() >= button.fontMetrics().height() + 16
                    assert button.height() >= button.sizeHint().height()
    finally:
        window.close()


def test_tone_buttons_keep_their_height_below_a_wrapped_status():
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from scientific_raw.gui.main_window import ScientificRawMainWindow
    from scientific_raw.gui.resources.theme import apply_dark_fusion_theme

    app = widgets.QApplication.instance() or widgets.QApplication([])
    previous = app.style().name(), app.palette(), app.styleSheet()
    apply_dark_fusion_theme(app)  # the clipping depends on the real style metrics
    window = ScientificRawMainWindow()
    try:
        window.resize(1400, 900)
        window.show()
        for name, other in window._accordion_sections.items():
            other.toggle_btn.setChecked(name == "tone")
        section = window.tone_section
        section.set_source("pchip")
        for _ in range(5):
            app.processEvents()
        section.source_status.setText("Profile curve not usable: it has no tone curve")
        section.source_status.setVisible(True)
        for _ in range(5):
            app.processEvents()
        assert section.fine_tuning.height() >= section.fine_tuning.sizeHint().height()
    finally:
        window.close()
        app.setStyle(previous[0])
        app.setPalette(previous[1])
        app.setStyleSheet(previous[2])
