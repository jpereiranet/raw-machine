"""optics_core against the published Adobe and Lensfun equations."""

import math

import numpy as np
import pytest

from optics_core import (
    Image,
    LensCorrection,
    UnsupportedProfileError,
    build,
    chromatic,
    distortion,
    select,
    vignetting,
)

IMAGE = Image(width=6000, height=4000, crop_factor=1.5)
ADOBE = {"source": "adobe_lcp", "sensor_crop_factor": 1.5}
LENSFUN = {"source": "lensfun", "sensor_crop_factor": 1.5, "aspect_ratio": 1.5}
REF = {"fx_norm": 0.78, "fy_norm": 0.79, "cx_norm": 0.496, "cy_norm": 0.52, "real_focal_mm": 18.7}
X = np.array([0.0, 500.0, 3000.0, 5999.5])
Y = np.array([0.0, 3500.0, 2000.0, 3999.5])


def adobe_entry(**terms):
    return {**REF, "native_model": "acm", "native_terms_json": terms}


def test_adobe_distortion_matches_specification():
    k1, k2, k3, k4, k5 = -0.19, 0.13, -0.018, 0.001, -0.002
    x = (X - 0.496 * 6000) / (0.78 * 6000)
    y = (Y - 0.52 * 4000) / (0.79 * 6000)
    r2 = x * x + y * y
    radial = 1 + k1 * r2 + k2 * r2**2 + k3 * r2**3
    xd = radial * x + 2 * (k4 * y + k5 * x) * x + k5 * r2
    yd = radial * y + 2 * (k4 * y + k5 * x) * y + k4 * r2
    got_x, got_y = distortion(ADOBE, IMAGE, adobe_entry(k1=k1, k2=k2, k3=k3, p1=k4, p2=k5))(X, Y)
    np.testing.assert_allclose(got_x, xd * 0.78 * 6000 + 0.496 * 6000, atol=1e-9)
    np.testing.assert_allclose(got_y, yd * 0.79 * 6000 + 0.52 * 4000, atol=1e-9)


def test_lensfun_ptlens_matches_library_equations():
    a, b, c = 0.0243, -0.065, 0.0015
    crop, aspect, real_focal = 1.5, 1.5, 18.7
    s = real_focal / (math.hypot(36, 24) / crop / math.hypot(aspect, 1) / 2)
    d = 1 - a - b - c
    a_, b_, c_ = a * s**3 / d**4, b * s**2 / d**3, c * s / d**2
    scale = math.hypot(36, 24) / crop / math.hypot(6000, 4000) / real_focal
    x, y = (X - 3000) * scale, (Y - 2000) * scale
    r = np.hypot(x, y)
    poly = a_ * r**3 + b_ * r**2 + c_ * r + 1
    entry = {
        "real_focal_mm": real_focal,
        "native_model": "ptlens",
        "native_terms_json": {"a_focal": a_, "b_focal": b_, "c_focal": c_},
    }
    got_x, got_y = distortion(LENSFUN, IMAGE, entry)(X, Y)
    np.testing.assert_allclose(got_x, x * poly / scale + 3000, atol=1e-9)
    np.testing.assert_allclose(got_y, y * poly / scale + 2000, atol=1e-9)


def test_tca_is_applied_to_the_distorted_position():
    dist = distortion(ADOBE, IMAGE, adobe_entry(k1=-0.1))
    entry = {
        "native_model": "poly3",
        "native_terms_json": {
            "vr": 1.0005,
            "cr": 3e-5,
            "br": -5e-5,
            "vb": 0.9996,
            "cb": 0.0,
            "bb": 2e-5,
        },
    }
    red, blue = chromatic(LENSFUN, IMAGE, entry, REF)
    correction = LensCorrection(distortion=dist, tca_red=red, tca_blue=blue)
    green = correction.source_coordinates(X, Y, "g")
    np.testing.assert_allclose(correction.source_coordinates(X, Y, "r"), red(*green))
    s = 18.7 / (math.hypot(36, 24) / 1.5 / math.hypot(1.5, 1) / 2)
    x, y = red.frame.normalise(*green)
    r = np.hypot(x, y)
    expected = red.frame.pixels(x * (1.0005 + 3e-5 * s * r - 5e-5 * (s * r) ** 2), y)[0]
    np.testing.assert_allclose(red(*green)[0], expected)


def test_lensfun_vignetting_is_rescaled_with_the_reference_focal_length():
    entry = {"native_model": "pa", "native_terms_json": {"k1": -1.0, "k2": 1.4, "k3": -0.9}}
    model = vignetting(LENSFUN, IMAGE, entry, REF)
    s = 18.7 / (math.hypot(36, 24) / 1.5 / 2)
    assert (model.a1, model.a2, model.a3) == pytest.approx((-(s**2), 1.4 * s**4, -0.9 * s**6))


def test_vignetting_gain_inverts_the_falloff():
    entry = {"native_model": "acm", "alpha1": -1.86, "alpha2": 7.04, "alpha3": -8.91}
    model = vignetting(ADOBE, IMAGE, entry, REF)
    cx, cy = 0.496 * 6000, 0.52 * 4000
    assert model.gain(cx, cy) == pytest.approx(1.0)
    r2 = (1000 / (0.78 * 6000)) ** 2
    assert model.gain(cx + 1000, cy) == pytest.approx(
        1 / (1 - 1.86 * r2 + 7.04 * r2**2 - 8.91 * r2**3)
    )


def test_fisheye_model():
    entry = {**REF, "native_model": "acm_fisheye", "native_terms_json": {"k1": -0.02, "k2": 0.003}}
    model = distortion(ADOBE, IMAGE, entry)
    cx, cy = 0.496 * 6000, 0.52 * 4000
    theta = math.atan(1000 / (0.78 * 6000))
    expected = cx + 0.78 * 6000 * (theta - 0.02 * theta**3 + 0.003 * theta**5)
    assert model(cx + 1000, cy)[0] == pytest.approx(expected)
    assert model(cx, cy)[0] == pytest.approx(cx)


def test_smaller_calibration_sensor_is_rejected():
    with pytest.raises(UnsupportedProfileError):
        distortion(ADOBE, Image(6000, 4000, crop_factor=1.0), adobe_entry(k1=-0.1))


def _profile(source, focals, **extra):
    rows = [
        {
            **REF,
            "focal_mm": f,
            "focus_distance_m": None,
            "aperture_fstop": None,
            "real_focal_mm": f,
            "native_model": "ptlens",
            "native_terms_json": {"a_focal": 0.0, "b_focal": -0.01 * f, "c_focal": 0.0},
        }
        for f in focals
    ]
    if source == "adobe_lcp":
        for row in rows:
            row.update(native_model="acm", native_terms_json={"k1": -0.001 * row["focal_mm"]})
    return {
        "id": source,
        "source": source,
        "sensor_crop_factor": 1.5,
        "aspect_ratio": 1.5,
        "distortion": rows,
        "chromatic": [],
        "vignetting": [],
        **extra,
    }


def test_select_prefers_adobe_and_interpolates_without_extrapolating():
    profiles = [_profile("lensfun", [18.0, 35.0]), _profile("adobe_lcp", [18.0, 35.0])]
    plan = select(profiles, IMAGE, focal_mm=24.0)
    part = plan["components"]["distortion"]
    assert part["profile"]["source"] == "adobe_lcp"
    assert [r["weight"] for r in part["rows"]] == pytest.approx([11 / 17, 6 / 17])
    assert "FOCAL_INTERPOLATED" in part["notes"]
    assert plan["unavailable"] == {"chromatic": "NO_DATA", "vignetting": "NO_DATA"}
    # The blend is the weighted mean of the two calibrated maps.
    ends = [
        build(select(profiles, IMAGE, focal_mm=f), 6000, 4000).source_coordinates(X, Y)[0]
        for f in (18.0, 35.0)
    ]
    mixed = build(plan, 6000, 4000).source_coordinates(X, Y)[0]
    np.testing.assert_allclose(mixed, 11 / 17 * ends[0] + 6 / 17 * ends[1])
    out = select(profiles, IMAGE, focal_mm=50.0, components=("distortion",))
    assert out["unavailable"] == {"distortion": "FOCAL_OUT_OF_RANGE"}


def test_select_falls_back_to_lensfun_when_adobe_does_not_reach_the_focal_length():
    profiles = [_profile("adobe_lcp", [18.0]), _profile("lensfun", [18.0, 105.0])]
    plan = select(profiles, IMAGE, focal_mm=105.0, components=("distortion",))
    assert plan["components"]["distortion"]["profile"]["source"] == "lensfun"
