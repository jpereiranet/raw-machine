"""Optics panel: choose a source, review the analysis, then apply."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from scientific_raw.gui.state import DevelopParameters, manual_lca_request
from scientific_raw.optics.lca_engine import Geometry, Profile
from scientific_raw.optics.selection import optics_selection

NOTHING = {"available": False, "components": []}
NO_SOURCES = {"auto": NOTHING, "cal": NOTHING, "catalog": NOTHING, "manual": NOTHING}
PROFILE = Profile(Geometry(96, 128, "RGGB"), (0.01,), (-0.01,)).to_dict()


def _found(**extra):
    return {
        "status": "CORRECTION_APPLIED",
        "applied": True,
        "profile": PROFILE,
        "statistics": {},
        "observations": [],
        "after": [],
        **extra,
    }


def test_nothing_is_selected_on_a_new_session():
    selection = optics_selection(DevelopParameters(), NO_SOURCES)
    assert selection["aberration"] == selection["distortion"] == "off"
    assert not selection["can_apply"] and not selection["applied"]
    # A switch left on without a source applies nothing.
    assert not optics_selection(DevelopParameters(optics_apply=True), NO_SOURCES)["applied"]


def test_the_selection_warns_about_neutral_values_and_the_demosaicing():
    params = DevelopParameters(
        lca_enabled=True, lca_method="manual", lens_source="manual", demosaicing="amaze"
    )
    assert optics_selection(params, NO_SOURCES)["warnings"] == [
        "MANUAL_ABERRATION_ALL_ZERO",
        "MANUAL_DISTORTION_ALL_ZERO",
        "ABERRATION_NEEDS_BILINEAR_OR_MALVAR",
    ]
    params.lca_red_1, params.lens_k1, params.demosaicing = 1.0, -0.05, "bilinear"
    assert optics_selection(params, NO_SOURCES)["warnings"] == []


@pytest.fixture
def panel():
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.optics import OpticsSection
    from scientific_raw.gui.state import GuiSessionState

    app = QApplication.instance() or QApplication([])
    state = GuiSessionState()
    section = OpticsSection(state)
    yield state, section
    section.close()
    assert app is not None


def _choose(combo, mode):
    combo.setCurrentIndex(combo.findData(mode))


def test_apply_needs_a_source_and_follows_it(panel):
    state, section = panel
    assert not section.apply.isEnabled() and section.apply.text() == "Nothing to apply"
    assert "No correction selected" in section.summary.text()

    _choose(section.lca_mode, "auto")
    assert section.apply.isEnabled() and not state.params.optics_apply
    assert "not applied yet" in section.summary.text()
    section.apply.click()
    assert state.params.optics_apply and "Automatic" in section.summary.text()

    _choose(section.lca_mode, "off")  # the last source: the switch goes off with it
    assert not state.params.optics_apply and not section.apply.isEnabled()

    _choose(section.distortion_source, "manual")
    assert section.apply.isEnabled() and "neutral" in section.summary.text()


def test_the_panel_reports_the_automatic_analysis(panel):
    state, section = panel
    state.raw_path = Path("synthetic.raw")
    lca = section.lca
    _choose(section.lca_mode, "auto")
    assert lca.result.text() == "Analyzing the image…"
    assert not lca.adjust.isEnabled() and not lca.view.isEnabled()

    lca.show_analysis(_found(in_image=False))
    assert "red +" in lca.result.text() and "Not applied yet." in lca.result.text()
    assert lca.adjust.isEnabled() and lca.view.isEnabled()

    reported = []
    lca.analysis_made.connect(lambda *args: reported.append(args))
    lca.adjust.click()  # the estimated values become the manual ones, with their analysis
    assert (state.params.lca_method, state.params.lca_red_1 > 0) == ("manual", True)
    assert reported[0][1] == manual_lca_request(state.params)
    assert "no before and after" in lca.result.text()

    lca.spins["lca_red_1"].setValue(0.5)  # the analysis belonged to other values
    assert "press Analyze values" in lca.result.text()


def test_the_manual_values_are_analyzed_on_request(panel, monkeypatch):
    from scientific_raw.gui import preview_service

    state, section = panel
    state.raw_path = Path("synthetic.raw")
    verification = {
        channel: {"before_projected_rms_px": 0.4, "after_projected_rms_px": 0.1} for channel in "RB"
    }
    asked = []
    monkeypatch.setattr(
        preview_service,
        "analyze_manual_lca",
        lambda path, request, device: (
            asked.append(request) or _found(statistics={"verification": verification})
        ),
    )
    _choose(section.lca_mode, "manual")
    lca = section.lca
    lca.spins["lca_red_1"].setValue(1.0)
    lca.analyze.click()
    assert lca.analyzing
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication

    QThreadPool.globalInstance().waitForDone(5000)
    QApplication.processEvents()
    assert not lca.analyzing and asked == [manual_lca_request(state.params)]
    assert "R 0.400 → 0.100 px" in lca.result.text()


def _service(monkeypatch):
    from scientific_raw.core import (
        Domain,
        Layout,
        RawFrame,
        SensorMetadata,
        SignalDescriptor,
        WhiteBalanceState,
    )
    from scientific_raw.core import Geometry as SensorGeometry
    from scientific_raw.core.buffers import ImageBuffer
    from scientific_raw.gui.preview_service import PreviewService
    from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS

    data = np.random.default_rng(3).random((96, 128)).astype(np.float32)
    descriptor = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        geometry=SensorGeometry(visible_size=(128, 96)),
        dtype="float32",
    )
    planes = ("R", "G1", "G2", "B")
    sensor = SensorMetadata(
        black_level_per_plane=dict.fromkeys(planes, 0.0),
        white_level_per_plane=dict.fromkeys(planes, 1.0),
    )
    frame = RawFrame(ImageBuffer(data, descriptor), sensor)
    service = PreviewService()
    monkeypatch.setattr(
        service,
        "_load_frame",
        lambda _: (frame, SimpleNamespace(camera_whitebalance=None), BAYER_PATTERNS["RGGB"]),
    )
    return service


def test_the_automatic_analysis_is_reported_applied_or_not_and_done_once(monkeypatch):
    from scientific_raw.optics import lca_adapter

    service = _service(monkeypatch)
    calls = []

    def analyze(buffer, pattern, **_):
        calls.append(1)
        corrected = type(buffer)(buffer.data * 0.5, buffer.descriptor)
        return corrected, SimpleNamespace(to_dict=_found)

    monkeypatch.setattr(lca_adapter, "analyze_lca", analyze)
    path = Path("synthetic.raw")
    off = service.render_fast_preview(path, lca_enabled=False)
    analyzed = service.render_fast_preview(path, lca_enabled=True, lca_apply=False)
    applied = service.render_fast_preview(path, lca_enabled=True, lca_apply=True)
    service.render_fast_preview(path, lca_enabled=True, lca_apply=False)
    assert off.lca_diagnostics is None
    np.testing.assert_array_equal(analyzed.linear_rgb, off.linear_rgb)
    assert analyzed.lca_diagnostics["in_image"] is False
    assert applied.lca_diagnostics["in_image"] is True
    np.testing.assert_allclose(applied.linear_rgb, off.linear_rgb * 0.5)
    assert len(calls) == 1


def test_a_manual_preview_reports_the_analysis_of_its_own_values(monkeypatch):
    service = _service(monkeypatch)
    path = Path("synthetic.raw")
    params = DevelopParameters(lca_enabled=True, lca_method="manual", lca_red_1=1.0)
    request = manual_lca_request(params)

    def render(apply):
        return service.render_fast_preview(
            path, lca_enabled=True, lca_options=request, lca_apply=apply
        )

    assert render(False).lca_diagnostics["status"] == "NOT_ANALYZED"
    assert render(True).lca_diagnostics["in_image"] is True
    service.remember_lca_analysis(path, request, _found())
    assert render(False).lca_diagnostics["observations"] == []
    assert render(False).lca_diagnostics["in_image"] is False
    assert render(True).lca_diagnostics["in_image"] is True
    params.lca_red_1 = 2.0
    request = manual_lca_request(params)
    assert "observations" not in render(True).lca_diagnostics


def test_mcp_reports_the_selection_and_analyzes_manual_values(monkeypatch):
    from scientific_raw.gui import preview_service
    from scientific_raw.mcp.controller import ScientificRawAgentController
    from scientific_raw.mcp.exceptions import McpPreconditionError
    from scientific_raw.mcp.session_state import HeadlessSessionState

    controller = ScientificRawAgentController(
        session=HeadlessSessionState(raw_path=Path("synthetic.raw"))
    )
    selection = controller.get_parameters()["data"]["optics_selection"]
    assert not selection["can_apply"]
    with pytest.raises(McpPreconditionError):
        controller.analyze_manual_lca()
    controller.update_parameters(lca_enabled=True, lca_method="manual", lca_red_1=1.0)
    assert controller.get_parameters()["data"]["optics_selection"]["aberration"] == "manual"
    monkeypatch.setattr(preview_service, "analyze_manual_lca", lambda *a: _found())
    assert controller.analyze_manual_lca()["data"]["status"] == "completed"
