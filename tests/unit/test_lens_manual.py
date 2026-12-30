"""Manual distortion and vignetting."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from optics_core import Image, build, manual_plan, manual_terms, select

from scientific_raw.gui.state import DevelopParameters, lens_options_from_parameters
from scientific_raw.optics.lens_manual import parameter_values
from scientific_raw.optics.lens_operator import correct_lens


def _scene(x, y):
    return 0.5 + 0.4 * np.sin(x / 11) * np.cos(y / 9)


def test_the_settings_ask_for_a_correction_only_when_something_changes():
    params = DevelopParameters(
        lens_enabled=True, aberration_apply=True, distortion_apply=True, lens_source="manual"
    )
    assert lens_options_from_parameters(params) is None
    params.lens_center_x = 0.05  # a centre alone moves nothing
    assert lens_options_from_parameters(params) is None
    params.lens_k1 = -0.05
    options = lens_options_from_parameters(params)
    assert options["lens_id"] == "manual" and options["components"] == ["distortion"]
    params.lens_enabled = False
    assert lens_options_from_parameters(params) is None


def test_a_known_barrel_distortion_is_undone():
    width, height = 240, 160
    plan = manual_plan({"k1": -0.08}, ("distortion",))
    mapping = build(plan, width, height).distortion
    y, x = np.mgrid[0:height, 0:width] + 0.5
    # The captured image holds, at q, the scene of the point p that the map sends to q.
    px, py = x.copy(), y.copy()
    for _ in range(30):
        qx, qy = mapping(px, py)
        px, py = px - (qx - x), py - (qy - y)
    captured = np.repeat(_scene(px, py)[..., None], 3, axis=2)
    out, outside, _, _ = correct_lens(captured, plan)
    inner = (slice(12, -12), slice(12, -12))
    assert not outside[inner].any()
    assert np.abs(out[inner + (1,)] - _scene(x, y)[inner]).max() < 2e-3
    assert np.abs(captured[inner + (1,)] - _scene(x, y)[inner]).max() > 0.05


def test_negative_falloff_brightens_the_corners_and_not_the_centre():
    out, *_ = correct_lens(np.full((101, 151, 3), 0.5), manual_plan({"v1": -0.3}, ("vignetting",)))
    assert out[50, 75, 1] == pytest.approx(0.5) and out[0, 0, 1] > 0.65


def test_an_adobe_profile_copied_to_manual_gives_the_same_correction():
    reference = {"fx_norm": 0.7, "fy_norm": 0.7, "cx_norm": 0.51, "cy_norm": 0.49}
    profile = {
        "id": "p",
        "source": "adobe_lcp",
        "sensor_crop_factor": 1.5,
        "distortion": [
            {
                **reference,
                "focal_mm": 30.0,
                "native_model": "acm",
                "native_terms_json": {"k1": -0.06, "k2": 0.01, "p1": 0.002},
            }
        ],
        "vignetting": [
            {
                "focal_mm": 30.0,
                "aperture_f": 4.0,
                "native_model": "acm",
                "alpha1": -0.2,
                "alpha2": 0.03,
                "alpha3": 0.0,
            }
        ],
    }
    source = select(
        [profile],
        Image(600, 400, 1.5),
        focal_mm=30,
        aperture=4.0,
        components=("distortion", "vignetting"),
    )
    terms, notes = manual_terms(source, 600, 400)
    assert not notes
    copy = manual_plan(terms, ("distortion", "vignetting"))
    y, x = np.mgrid[0:400:25j, 0:600:25j]
    first, second = build(source, 600, 400), build(copy, 600, 400)
    for a, b in zip(first.source_coordinates(x, y), second.source_coordinates(x, y), strict=True):
        assert np.abs(a - b).max() < 1e-6
    assert np.abs(first.vignetting.gain(x, y) - second.vignetting.gain(x, y)).max() < 1e-6
    assert parameter_values(terms)["lens_k1"] != 0
    with pytest.raises(ValueError):
        parameter_values({**terms, "k1": 2.0})


def test_the_recipe_step_carries_the_numbers_and_needs_no_catalogue():
    from types import SimpleNamespace

    from scientific_raw.workflows.pipeline import _lens_step

    frame = SimpleNamespace(
        sensor=SimpleNamespace(camera_make="", camera_model=""),
        capture=SimpleNamespace(focal_length_mm=None),
        buffer=SimpleNamespace(
            descriptor=SimpleNamespace(geometry=SimpleNamespace(visible_size=(600, 400)))
        ),
    )
    params = DevelopParameters(
        lens_enabled=True,
        aberration_apply=True,
        distortion_apply=True,
        lens_source="manual",
        lens_k1=-0.05,
        lens_vig_1=-0.2,
    )
    step = _lens_step(frame, lens_options_from_parameters(params))
    plan = step.params["plan"]
    assert set(plan["components"]) == {"distortion", "vignetting"}
    assert build(plan, 600, 400).distortion is not None


def test_the_panel_sets_the_terms_and_the_grid():
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.optics import OpticsSection
    from scientific_raw.gui.state import GuiSessionState
    from scientific_raw.gui.widgets.preview_canvas import PreviewCanvas

    app = QApplication.instance() or QApplication([])
    state = GuiSessionState()
    section = OpticsSection(state)
    canvas = PreviewCanvas()
    section.lens_manual.grid_toggled.connect(canvas.set_grid)
    try:
        canvas.set_image(np.zeros((80, 120, 3), np.uint8))
        source = section.distortion_source
        source.setCurrentIndex(source.findData("manual"))
        manual = section.lens_manual
        manual.sliders["lens_k1"].setValue(400)
        assert state.params.lens_k1 == pytest.approx(-0.1)
        assert manual.spins["lens_k1"].value() == pytest.approx(-0.1)
        manual.grid.setChecked(True)
        assert canvas._grid_lines
        section.distortion_reset.click()
        assert state.params.lens_k1 == 0 and manual.sliders["lens_k1"].value() == 500
        source.setCurrentIndex(source.findData("off"))
        assert not canvas._grid_lines
    finally:
        section.close()
        canvas.close()
        assert app is not None


def test_the_aberration_may_come_from_another_source_than_the_geometry():
    params = DevelopParameters(
        lens_enabled=True,
        aberration_apply=True,
        distortion_apply=True,
        lens_source="manual",
        lens_k1=-0.05,
        tca_source="cal",
    )
    options = lens_options_from_parameters(params)
    assert options["lens_id"] == "manual" and options["components"] == ["distortion"]
    assert options["tca"] == {"lens_id": "cal"}
    params.aberration_apply = params.distortion_apply = False
    assert lens_options_from_parameters(params) is None


def test_a_lensfun_profile_is_fitted_and_says_how_well():
    reference = {"focal_mm": 30.0, "real_focal_mm": 30.0}
    profile = {
        "id": "p",
        "source": "lensfun",
        "sensor_crop_factor": 1.5,
        "aspect_ratio": 1.5,
        "distortion": [
            {
                **reference,
                "native_model": "ptlens",
                "native_terms_json": {"a_focal": 0.004, "b_focal": -0.02, "c_focal": 0.006},
            }
        ],
    }
    source = select([profile], Image(600, 400, 1.5), focal_mm=30, components=("distortion",))
    terms, notes = manual_terms(source, 600, 400)
    error = float(notes[0].split("_")[-2])
    first = build(source, 600, 400)
    second = build(manual_plan(terms, ("distortion",)), 600, 400)
    y, x = np.mgrid[0:400:25j, 0:600:25j]
    for a, b in zip(first.source_coordinates(x, y), second.source_coordinates(x, y), strict=True):
        assert np.abs(a - b).max() <= error + 0.1
    assert error < 0.5 and terms["scale"] != 1
