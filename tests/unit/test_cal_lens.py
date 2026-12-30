"""The lens carried by a CAL: when it is used, and its priority over the catalogue."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.optics import cal_lens, lens_catalog
from scientific_raw.optics.lens_operator import correct_lens

W, H = 200, 160


def block(**changes):
    row = {
        "focal_mm": 35.0,
        "aperture_fstop": None,
        "focus_distance_m": None,
        "fx_norm": 1.2,
        "fy_norm": 1.2,
        "cx_norm": 0.5,
        "cy_norm": 0.5,
        "native_model": "acm",
        "native_terms_json": {"k1": -0.2, "k2": 0, "k3": 0, "p1": 0, "p2": 0},
    }
    value = {
        "schema_version": "1.0.0",
        "lens": {"model": "Test 35mm", "camera_model": "X100"},
        "capture_domain": {"width_px": W, "height_px": H, "orientation": "sensor_native"},
        "optical_profiles": [
            {
                "id": "own",
                "source": "user",
                "sensor_crop_factor": 1.5,
                "aspect_ratio": 1.25,
                "distortion": [row],
                "chromatic": [],
                "vignetting": [],
            }
        ],
        "application_policy": "allowed_if_compatible",
    }
    return value | changes


def frame(model="X100", size=(W, H), focal=35.0, lens="Test 35mm"):
    return SimpleNamespace(
        sensor=SimpleNamespace(camera_make="Maker", camera_model=model),
        capture=SimpleNamespace(
            focal_length_mm=focal, aperture_f_number=4.0, focus_distance_m=None, lens_model=lens
        ),
        buffer=SimpleNamespace(
            descriptor=SimpleNamespace(geometry=SimpleNamespace(visible_size=size))
        ),
    )


def manifest(**changes):
    return {"lens_calibration": block(**changes)}


def test_the_cal_lens_alone_corrects_without_any_request(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("no request may be made")

    monkeypatch.setattr(lens_catalog, "_fetch", forbidden)
    plan, status = lens_catalog.resolve_lens_plan(frame(), lens_id="cal", manifest=manifest())
    assert list(plan["components"]) == ["distortion"]
    assert plan["components"]["distortion"]["profile"]["source"] == "user"
    assert plan["components"]["distortion"]["notes"] == []
    assert set(plan["unavailable"]) == {"chromatic", "vignetting"}
    assert status["effect"]["max_shift_px"] > 1
    json.dumps(plan)  # it travels in the recipe
    image = np.random.default_rng(1).random((H, W, 3))
    corrected = correct_lens(image, plan)[0]
    assert not np.allclose(corrected, image)


@pytest.mark.parametrize(
    "capture, changes, reason",
    [
        ({"model": "Other"}, {}, "CAL_LENS_OTHER_CAMERA"),
        ({"size": (H, W)}, {}, "CAL_LENS_OTHER_SIZE"),
        ({"focal": 50.0}, {}, "CAL_LENS_OTHER_FOCAL"),
        ({"focal": None}, {}, "FOCAL_LENGTH_UNKNOWN"),
        ({}, {"application_policy": "forbidden"}, "CAL_LENS_NOT_FOR_RAW"),
        ({}, {"optical_profiles": []}, "CAL_LENS_INVALID"),
    ],
)
def test_an_incompatible_lens_is_refused_with_the_reason(capture, changes, reason):
    with pytest.raises(ScientificRawError, match=reason):
        lens_catalog.resolve_lens_plan(
            frame(**capture), lens_id="cal", manifest=manifest(**changes)
        )


def test_a_lens_name_that_differs_from_exif_is_noted():
    plan, _ = lens_catalog.resolve_lens_plan(
        frame(lens="35.0 mm f/1.4"), lens_id="cal", manifest=manifest()
    )
    assert plan["components"]["distortion"]["notes"] == [cal_lens.LENS_NAME_DIFFERS]


def test_the_cal_lens_wins_over_the_catalogue_and_survives_being_offline(monkeypatch):
    lens_id = "00000000-0000-0000-0000-000000000001"
    adobe = dict(block()["optical_profiles"][0], id="adobe", source="adobe_lcp")
    adobe["vignetting"] = [
        {
            "focal_mm": 35.0,
            "aperture_fstop": 4.0,
            "focus_distance_m": None,
            "native_model": "acm",
            "alpha1": -0.3,
            "alpha2": 0,
            "alpha3": 0,
        }
    ]
    document = {
        "lens": {"id": lens_id, "manufacturer": "Maker", "model": "35mm"},
        "optical_profiles": [adobe],
    }
    monkeypatch.setattr(lens_catalog.client, "camera_query", lambda make, model: {})
    monkeypatch.setattr(
        lens_catalog,
        "_fetch",
        lambda path, *a, **k: document if "/lenses/" in path else {"device": {"crop_factor": 1.5}},
    )
    plan, _ = lens_catalog.resolve_lens_plan(frame(), lens_id=lens_id, manifest=manifest())
    sources = {name: part["profile"]["source"] for name, part in plan["components"].items()}
    assert sources == {"distortion": "user", "vignetting": "adobe_lcp"}

    plan, _ = lens_catalog.resolve_lens_plan(
        frame(), lens_id=lens_id, manifest=manifest(application_policy="forbidden")
    )
    assert plan["components"]["distortion"]["profile"]["source"] == "adobe_lcp"
    assert "CAL_LENS_NOT_FOR_RAW" in plan["warnings"][0]

    def offline(*args, **kwargs):
        raise lens_catalog.LensCatalogUnavailable("OFFLINE")

    monkeypatch.setattr(lens_catalog, "_fetch", offline)
    plan, _ = lens_catalog.resolve_lens_plan(frame(), lens_id=lens_id, manifest=manifest())
    assert list(plan["components"]) == ["distortion"]
    assert plan["unavailable"] == {"chromatic": "OFFLINE", "vignetting": "OFFLINE"}


def test_reading_the_block_from_a_file_never_fails(tmp_path):
    assert cal_lens.lens_block_of_file(None) is None
    assert cal_lens.lens_block_of_file(tmp_path / "missing.cal") is None
