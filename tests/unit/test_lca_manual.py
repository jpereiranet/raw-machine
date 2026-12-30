"""Manual lateral chromatic aberration: coefficients in corner pixels."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.gui.state import DevelopParameters, lca_options_from_parameters
from scientific_raw.optics.lca_engine import Geometry
from scientific_raw.optics.lca_manual import (
    coefficients_from_maps,
    corner_pixels,
    corner_profile,
    corrected_mosaic,
    resolve_lca_options,
)

PATTERN = (("R", "G1"), ("G2", "B"))


def _mosaic(size=(96, 128)):
    y, x = np.mgrid[0 : size[0], 0 : size[1]]
    return (0.5 + 0.4 * np.sin(x / 7) * np.cos(y / 5)).astype(np.float64)


def test_the_settings_ask_for_manual_only_when_chosen():
    params = DevelopParameters(lca_red_1=1.5, lca_blue_3=-0.5)
    assert lca_options_from_parameters(params) is None
    params.lca_enabled = True
    assert lca_options_from_parameters(params) is None  # optics not applied yet
    params.aberration_apply = True
    assert lca_options_from_parameters(params) is None  # automatic
    params.lca_method = "manual"
    options = lca_options_from_parameters(params)
    assert options["mode"] == "manual"
    assert options["corner_px"] == {"red": [1.5, 0.0, 0.0], "blue": [0.0, -0.5, 0.0]}


def test_pixels_round_trip_and_give_the_corner_displacement():
    geometry = Geometry(96, 128, "RGGB")
    profile = corner_profile(geometry, (1.0, 0.5, -0.25), (-2.0, 0.0, 0.0))
    red, blue = corner_pixels(profile)
    assert red == pytest.approx((1.0, 0.5, -0.25)) and blue == pytest.approx((-2.0, 0.0, 0.0))
    x, y = np.array(127.0), np.array(95.0)  # the far corner
    moved = profile.map("R", x, y)
    assert np.hypot(moved[0] - x, moved[1] - y) == pytest.approx(1.25)


def test_zero_coefficients_leave_the_mosaic_alone():
    data = _mosaic()
    options = {"mode": "manual", "corner_px": {"red": [0, 0, 0], "blue": [0, 0, 0]}}
    out, _, diagnostics = corrected_mosaic(data, PATTERN, None, options)
    assert np.array_equal(out, data) and diagnostics["applied"] is False


def test_the_engine_options_become_a_profile_of_this_capture():
    options = {"mode": "manual", "corner_px": {"red": [1.0, 0, 0], "blue": [0, 0, 0]}}
    resolved = resolve_lca_options(options, (128, 96), PATTERN)
    assert "corner_px" not in resolved
    assert resolved["profile"]["geometry"] == {"height": 96, "width": 128, "cfa": "RGGB"}
    with pytest.raises(ScientificRawError):
        resolve_lca_options(
            {**options, "corner_px": {"red": [-500, 0, 0], "blue": [0, 0, 0]}}, (128, 96), PATTERN
        )


def test_a_profile_map_becomes_coefficients_with_the_same_sign_and_size():
    geometry = Geometry(96, 128, "RGGB")
    centre = np.array([64.0, 48.0])

    def scaled(factor):
        return lambda x, y: (
            centre[0] + factor * (x - centre[0]),
            centre[1] + factor * (y - centre[1]),
        )

    values = coefficients_from_maps(scaled(1.01), scaled(0.99), geometry)
    corner = np.hypot(63.5, 47.5)
    assert values["lca_red_1"] == pytest.approx(0.01 * corner, abs=1e-3)
    assert values["lca_blue_1"] == pytest.approx(-0.01 * corner, abs=1e-3)
    assert values["lca_red_3"] == pytest.approx(0, abs=1e-3)


def test_the_panel_sets_the_mode_and_the_coefficients():
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.optics import OpticsSection
    from scientific_raw.gui.state import GuiSessionState

    app = QApplication.instance() or QApplication([])
    state = GuiSessionState()
    section = OpticsSection(state)
    try:
        assert section.lca_mode.currentData() == "off"  # no lens profile and no CAL yet
        assert not state.params.aberration_apply
        section.lca_mode.setCurrentIndex(section.lca_mode.findData("manual"))
        section.lca.spins["lca_red_1"].setValue(1.25)
        section.lca.action.click()
        assert state.params.aberration_apply and state.params.lens_enabled
        section.lca.spins["lca_blue_5"].setValue(-0.5)
        assert (state.params.lca_enabled, state.params.lca_method, state.params.lens_tca) == (
            True,
            "manual",
            False,
        )
        assert (state.params.lca_red_1, state.params.lca_blue_5) == (1.25, -0.5)
        section.lca.reset.click()
        assert state.params.lca_red_1 == 0 and section.lca.spins["lca_red_1"].value() == 0
    finally:
        section.close()
        assert app is not None
