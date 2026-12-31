"""Every parameter, control and diagnostic of the panels is reachable over MCP."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import fields

import numpy as np
import pytest

from scientific_raw.gui.state import DevelopParameters
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import McpParameterError
from scientific_raw.mcp.server import build_default_registry
from scientific_raw.mcp.session_state import HeadlessSessionState
from scientific_raw.mcp.tools import _UpdateParametersArgs
from scientific_raw.reconstruction.demosaicing.options import DEMOSAIC_OPTIONS

# What reaches each control of the sidebar that has a ui_id. A new control must be added
# here with the tools that do what it does, or with the reason it only changes the view.
UPDATE = ("update_parameters",)
MCP_ACCESS = {
    "input.raw_edit": ("load_raw_file",),
    "input.raw_btn": ("load_raw_file",),
    "input.manifest_edit": ("load_calibration_manifest",),
    "input.manifest_btn": ("load_calibration_manifest",),
    "input.dcp_edit": ("load_dcp_profile",),
    "input.dcp_btn": ("load_dcp_profile",),
    "input.catalog_status": ("get_camera_data_status",),
    "input.catalog_update": ("update_camera_data",),
    "input.catalog_offline": ("set_catalog_offline",),
    "input.mode_combo": UPDATE,
    "input.color_source_combo": UPDATE,
    "color_wb.wb_combo": UPDATE,
    "color_wb.hsm_check": UPDATE,
    "color_wb.look_check": UPDATE,
    "color_wb.baseline_check": UPDATE,
    "color_wb.fine_tuning_btn": ("diagnose_chart_wb", "apply_chart_wb"),
    "color_wb.reset_btn": ("apply_chart_wb",),
    "tone.ev_spin": UPDATE,
    "tone.tone_source_combo": ("update_parameters", "diagnose_chart_tone", "apply_chart_tone"),
    "tone.fine_tuning_btn": ("diagnose_chart_tone", "apply_chart_tone"),
    "tone.reset_btn": ("apply_chart_tone",),
    "demosaicing.algo_combo": UPDATE,
    "optics.lens_combo": ("list_lens_profiles", "update_parameters"),
    "optics.lens_load": ("list_lens_profiles",),
    "optics.distortion_source": UPDATE,
    "optics.lens_distortion": UPDATE,
    "optics.lens_vignetting": UPDATE,
    "optics.distortion_reset": UPDATE,  # "defaults" of get_parameters
    "optics.manual_copy_catalog": ("copy_manual_lens",),
    "optics.manual_copy_cal": ("copy_manual_lens",),
    "optics.lca_mode": UPDATE,
    "optics.aberration_apply": ("update_parameters", "estimate_manual_lca"),
    "optics.lca_analyze": ("analyze_manual_lca",),
    "optics.lca_copy_profile": ("copy_manual_lens",),
    "optics.lca_copy_cal": ("copy_manual_lens",),
    "optics.aberration_reset": UPDATE,
    "optics.lca_view": ("select_gui_tab", "get_lca_diagnostics"),
    "optics.distortion_apply": UPDATE,
    "noise.source": UPDATE,
    "noise.denoise_radius": UPDATE,
    "noise.denoise_strength": UPDATE,
    "noise.selectivity": UPDATE,
    "noise.patch_size": UPDATE,
    "noise.sigma_r": UPDATE,
    "noise.sigma_g1": UPDATE,
    "noise.sigma_g2": UPDATE,
    "noise.sigma_b": UPDATE,
    "noise.signal_min": UPDATE,
    "noise.signal_max": UPDATE,
    "noise.evaluate_button": ("evaluate_noise_chart", "get_noise_diagnostics"),
    "sharpen.amount": UPDATE,
    "sharpen.radius": UPDATE,
    "sharpen.noise_threshold": UPDATE,
    "sharpen.halo_limit": UPDATE,
    "sharpen.loupe_button": ("render_sharpness_loupe",),
    "framing.rotate_left": UPDATE,
    "framing.rotate_right": UPDATE,
    "framing.edit_crop": UPDATE,  # crop_left/top/width/height give the same rectangle
    "framing.aspect_combo": UPDATE,
    "framing.swap": UPDATE,
    "framing.remove_crop": UPDATE,
    "precision.precision_combo": UPDATE,
    "export.format_combo": UPDATE,
    "export.cs_combo": UPDATE,
    "export.encoding_combo": UPDATE,
    "export.quality_spin": UPDATE,
    "export.export_btn": ("develop_and_export",),
    "export.batch_btn": ("start_batch_job", "get_batch_status"),
}
VIEW_ONLY = {
    "optics.tabs": "which of the two optics tabs is shown",
    "optics.lens_focal": "filter of the lens list; list_lens_profiles filters by focal length",
    "optics.lca_advanced": "shows the higher order terms",
    "optics.manual_grid": "reference grid drawn over the preview",
}


def _headless() -> ScientificRawAgentController:
    return ScientificRawAgentController(session=HeadlessSessionState())


def test_every_session_parameter_can_be_written():
    names = {field.name for field in fields(DevelopParameters)}
    assert names <= set(_UpdateParametersArgs.model_fields)


def test_every_control_of_the_sidebar_has_an_mcp_access():
    from PySide6.QtWidgets import (
        QAbstractButton,
        QAbstractSlider,
        QAbstractSpinBox,
        QApplication,
        QComboBox,
        QLineEdit,
        QTabWidget,
    )

    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    kinds = (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QTabWidget)
    found = set()
    for section in window._accordion_sections.values():
        for kind in kinds:
            found |= {
                str(widget.property("ui_id"))
                for widget in section.body_frame.findChildren(kind)
                if widget.property("ui_id")
            }
    window.close()
    assert app is not None
    assert found - set(MCP_ACCESS) - set(VIEW_ONLY) == set()
    registry = build_default_registry(_headless())
    tools = {tool["name"] for tool in registry.list_tools()}
    assert {name for names in MCP_ACCESS.values() for name in names} <= tools


def test_the_panel_offers_exactly_the_demosaicing_options_it_declares():
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.demosaicing import DemosaicingSection
    from scientific_raw.gui.state import GuiSessionState

    app = QApplication.instance() or QApplication([])
    state = GuiSessionState()
    section = DemosaicingSection(state)
    combo = section.algo_combo
    for index in range(combo.count()):
        combo.setCurrentIndex(index)
        algorithm = combo.itemData(index)
        written = state.params.demosaicing_params
        if algorithm == "malvar2004" and not written:  # the initial item sends no signal
            continue
        expected = {
            name: option.default
            for name, option in DEMOSAIC_OPTIONS[algorithm].items()
            if option.default is not None  # left out: the engine works it out
        }
        assert written == pytest.approx(expected, rel=1e-9, abs=0), algorithm
    section.close()
    assert app is not None


def test_demosaicing_options_are_checked_and_never_cross_methods():
    controller = _headless()
    params = controller.session.params

    def update(**values):
        controller.update_parameters(**values)
        return params.demosaicing_params

    assert update(demosaicing="vng4", demosaicing_params={"k1": 3.0}) == {"k1": 3.0}
    assert update(demosaicing="mlri") == {}
    assert update(demosaicing_params={"radius": 5}) == {"radius": 5}
    assert update(demosaicing_params={"regularization": 0.01}) == {
        "radius": 5,
        "regularization": 0.01,
    }
    for rejected in ({"k1": 2.0}, {"radius": 500}, {"radius": 2.5}, {"regularization": None}):
        with pytest.raises(McpParameterError):
            controller.update_parameters(demosaicing_params=rejected)
    assert params.demosaicing_params == {"radius": 5, "regularization": 0.01}
    update(demosaicing="dlmmse2005", demosaicing_params={"sigma": 3, "noise_variance": None})
    assert params.demosaicing_params == {"sigma": 3}
    data = controller.get_parameters()["data"]
    assert data["effective_demosaicing_options"] == {"sigma": 3, "noise_variance": None}
    assert set(data["demosaicing_options"]) == set(data["allowed_domains"]["demosaicing"])


def test_the_engine_accepts_every_declared_option():
    import inspect

    from scientific_raw.reconstruction import demosaicing

    for algorithm, options in DEMOSAIC_OPTIONS.items():
        accepted = inspect.signature(getattr(demosaicing, f"demosaic_{algorithm}")).parameters
        for name, option in options.items():
            assert name in accepted, (algorithm, name)
            if option.kind != "array":
                assert accepted[name].default == option.default, (algorithm, name)


def test_optics_sources_are_chosen_as_in_the_panel():
    controller = _headless()
    params = controller.session.params

    result = controller.update_parameters(aberration_source="auto")
    assert (params.lca_enabled, params.lca_method, params.aberration_apply) == (True, "auto", False)
    assert result["data"]["optics_selection"]["can_apply"]
    controller.update_parameters(optics_apply=True)
    assert params.aberration_apply and params.distortion_apply and params.lens_enabled
    controller.update_parameters(distortion_source="manual", lens_k1=-0.1)
    assert (params.lens_source, params.lens_distortion) == ("manual", True)
    missing = controller.update_parameters(aberration_source="profile")
    assert missing["warnings"] == ["SOURCE_NOT_AVAILABLE:aberration_source=profile"]
    controller.update_parameters(aberration_source="off", distortion_source="off")
    assert not params.aberration_apply and not params.distortion_apply
    assert not params.lens_enabled
    with pytest.raises(McpParameterError, match="not both"):
        controller.update_parameters(aberration_source="auto", lca_enabled=True)


def test_source_availability_and_a_lens_that_was_not_applied_are_visible():
    from scientific_raw.gui.preview_service import PreviewResult

    controller = _headless()
    sources = controller.get_parameters()["data"]["color_sources"]
    assert sources["cal"] == {"available": False, "reason": "NO_CAL"}
    assert sources["dcp"] == {"available": False, "reason": "NO_DCP"}
    controller._headless_preview = PreviewResult(
        np.zeros((2, 2, 3), np.uint8),
        np.zeros((2, 2, 3), np.float32),
        0.0,
        0.0,
        False,
        lens_diagnostics={"error": "not for this focal length"},
    )
    preview = controller.get_preview_data()
    assert preview["warnings"] == ["LENS_NOT_CORRECTED"]
    assert preview["data"]["lens_diagnostics"]["error"] == "not for this focal length"
    overview = controller.get_session_overview()["data"]["preview"]
    assert overview["lens_diagnostics"] == preview["data"]["lens_diagnostics"]


def test_the_demosaicing_panel_shows_what_an_agent_sets():
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.demosaicing import DemosaicingSection
    from scientific_raw.gui.state import GuiSessionState

    app = QApplication.instance() or QApplication([])
    state = GuiSessionState()
    section = DemosaicingSection(state)
    params = state.params

    def show(algorithm, **options):
        params.demosaicing, params.demosaicing_params = algorithm, options
        section.sync_from_state()

    show("mlri", radius=5, regularization=0.01)
    assert (section.mlri_radius.value(), section.mlri_reg.value()) == (5, 0.01)
    show("mlri")  # no options: the engine defaults, not what was there before
    assert (section.mlri_radius.value(), section.mlri_reg.value()) == (2, 1e-10)
    show("dlmmse2005", noise_variance=0.0)
    assert not section.dl_noise_auto.isChecked() and section.dl_noise_var.isEnabled()
    assert section.dl_noise_var.value() == 0.0
    show("dlmmse2005")
    assert section.dl_noise_auto.isChecked() and not section.dl_noise_var.isEnabled()
    section.dl_noise_auto.setChecked(False)
    assert params.demosaicing_params == {"sigma": 2.0, "noise_variance": 0.0}
    section.dl_noise_auto.setChecked(True)
    assert params.demosaicing_params == {"sigma": 2.0}
    section.close()
    assert app is not None
