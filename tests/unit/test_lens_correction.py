"""Lens operator, lens selection from the catalogue, and the recipe step."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("optics_core")

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.gui.state import DevelopParameters, lens_options_from_parameters
from scientific_raw.optics import lens_catalog
from scientific_raw.optics.lens_operator import correct_lens

PROFILE = {"id": "p", "source": "lensfun", "sensor_crop_factor": 1.5, "aspect_ratio": 1.5}


def plan(component, entry, **extra):
    row = {"weight": 1.0, "entry": entry, **extra}
    return {
        "crop_factor": 1.5,
        "unavailable": {},
        "components": {component: {"profile": PROFILE, "notes": [], "rows": [row]}},
    }


def ramp(height=80, width=120):
    y, x = np.mgrid[0:height, 0:width]
    return np.repeat((0.2 + 0.002 * x + 0.001 * y)[..., None], 3, axis=2)


def distortion_entry(k2):
    return {
        "real_focal_mm": 30.0,
        "native_model": "ptlens",
        "native_terms_json": {"a_focal": 0.0, "b_focal": k2, "c_focal": 0.0},
    }


def test_identity_distortion_leaves_the_image_unchanged():
    image = ramp()
    out, outside, _, _ = correct_lens(image, plan("distortion", distortion_entry(0.0)))
    np.testing.assert_allclose(out, image, atol=1e-9)
    assert not outside.any()


def test_distortion_samples_the_source_position_and_marks_what_falls_off():
    image = ramp()
    out, outside, sx, sy = correct_lens(image, plan("distortion", distortion_entry(0.4)))
    assert outside[0, 0] and out[0, 0, 0] == 0
    inside = ~outside[10:-10, 10:-10]
    expected = 0.2 + 0.002 * (sx - 0.5) + 0.001 * (sy - 0.5)
    np.testing.assert_allclose(
        out[10:-10, 10:-10, 1][inside], expected[10:-10, 10:-10][inside], atol=1e-3
    )


def test_vignetting_alone_does_not_resample():
    image = ramp()
    entry = {"native_model": "pa", "native_terms_json": {"k1": -0.3, "k2": 0.0, "k3": 0.0}}
    out, _, sx, _ = correct_lens(
        image, plan("vignetting", entry, reference={"real_focal_mm": 30.0})
    )
    assert sx is None
    assert out[40, 60, 0] == pytest.approx(image[40, 60, 0], rel=1e-3)
    assert out[0, 0, 0] > image[0, 0, 0]


def test_options_need_authorization_lens_and_component():
    assert lens_options_from_parameters(DevelopParameters()) is None
    assert lens_options_from_parameters(DevelopParameters(lens_id="x", lens_enabled=False)) is None
    params = DevelopParameters(
        lens_id="x", lens_enabled=True, aberration_apply=True, distortion_apply=True
    )
    assert lens_options_from_parameters(params)["components"] == [
        "distortion",
        "chromatic",
        "vignetting",
    ]
    params.lens_distortion = params.lens_tca = params.lens_vignetting = False
    assert lens_options_from_parameters(params) is None


def test_exif_name_orders_the_list_but_keeps_every_candidate(monkeypatch):
    lenses = [
        {"id": str(i), "manufacturer": maker, "model": model}
        for i, (maker, model) in enumerate(
            [
                ("Sigma", "17-70mm f/2.8"),
                ("Sigma", "105mm f/2.8 Macro"),
                ("Nikon", "AF Micro-Nikkor 105mm f/2.8D"),
            ]
        )
    ]
    monkeypatch.setattr(lens_catalog, "_fetch", lambda *a, **k: {"lens": {"lenses": lenses}})
    found = lens_catalog.list_lenses("NIKON CORPORATION", "NIKON D90", exif_lens="105.0 mm f/2.8")
    assert [item["id"] for item in found] == ["2", "1", "0"]
    assert [item["matches_exif"] for item in found] == [True, True, False]


def test_list_drops_lenses_without_data_cleans_names_and_flags_the_focal_length(monkeypatch):
    lenses = [
        {"id": "aaaa1", "manufacturer": "Zeiss", "model": "Carl Zeiss Planar 1.4/50"},
        {"id": "bbbb2", "manufacturer": "Nikon", "model": "Nikon 18-105mm f/3.5-5.6"},
        {"id": "cccc3", "manufacturer": "Sigma", "model": "30mm f/1.4"},
        {
            "id": "dddd4",
            "manufacturer": "Nikon",
            "model": "105mm f/2.8",
            "geometric_available": False,
            "chromatic_available": False,
            "vignetting_available": False,
        },
    ]
    monkeypatch.setattr(lens_catalog, "_fetch", lambda *a, **k: {"lens": {"lenses": lenses}})
    found = {
        item["name"]: item["covers_focal"]
        for item in lens_catalog.list_lenses("Nikon", "D90", focal_mm=105.0)
    }
    assert found == {
        "Carl Zeiss Planar 1.4/50": True,
        "Nikon 18-105mm f/3.5-5.6": True,
        "Sigma 30mm f/1.4": False,
    }


def test_lens_step_requires_authorization():
    from scientific_raw.workflows.pipeline import _lens_step

    with pytest.raises(ScientificRawError) as caught:
        _lens_step(None, {"lens_id": "x"})
    assert caught.value.code == ErrorCode.CORRECTION_NOT_AUTHORIZED
