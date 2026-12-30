"""Catalogue noise profile lookup (synthetic bundle, no network)."""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from scientific_raw.gui.state import DevelopParameters, noise_options_from_parameters
from scientific_raw.noise import profile_catalog as catalog


def _bundle(*profiles):
    return {
        "contract": "camera-profile-bundle/0.2",
        "device": {
            "sensor_modes": [
                {"id": 1, "mode_key": "w100_h80_cfaRGGB_bps12_spp1"},
                {"id": 2, "mode_key": "w100_h80_cfaRGGB_bps14_spp1"},
            ],
            "raw_domains": [
                {"id": 10, "denominator": [3880.0]},
                {"id": 20, "denominator": [15520.0]},
            ],
        },
        "noise": {"profiles": list(profiles)},
    }


def _profile(mode, domain, iso, ident="p"):
    return {
        "id": ident,
        "sensor_mode_id": mode,
        "raw_domain_id": domain,
        "iso": iso,
        "is_skipped": False,
        "model_family": "affine_variance",
        "native_domain": "dng_reference_linear",
        "sampling_stage": "raw_cfa_pre_wb",
        "coefficients": [
            {"channel_name": c, "slope": 1e-5, "intercept": 1e-7, "is_channel_valid": True}
            for c in "RGB"
        ],
    }


def _select(bundle, **changes):
    request = {"width": 100, "height": 80, "bit_depth": 14, "iso": 200.0, "denominator_dn": 15311.0}
    return catalog.select_noise_profile(bundle, **{**request, **changes})


def test_selects_the_mode_of_the_capture_and_never_interpolates():
    bundle = _bundle(_profile(1, 10, 200.0, "a"), _profile(2, 20, 200.0, "b"))
    profile, mode = _select(bundle)
    assert (profile["source_id"], profile["dng_denominator_dn"], mode[-10:]) == (
        "b",
        15520.0,
        "bps14_spp1",
    )
    for changes, reason in (
        ({"iso": 250.0}, "CATALOG_NO_PROFILE_AT_ISO"),
        ({"width": 200}, "CATALOG_NO_SENSOR_MODE"),
        ({"denominator_dn": 3827.0}, "CATALOG_DOMAIN_SCALE_MISMATCH"),
    ):
        with pytest.raises(catalog.CatalogUnavailable, match=reason):
            _select(bundle, **changes)


def test_several_candidates_need_one_answer():
    same = _profile(2, 20, 200.0, "b")
    assert _select(_bundle(_profile(2, 20, 200.0, "c"), same))[0]["source_id"] == "b"
    other = _profile(2, 20, 200.0, "c")
    other["coefficients"][0]["slope"] = 2e-5
    with pytest.raises(catalog.CatalogUnavailable, match="CATALOG_AMBIGUOUS_PROFILE"):
        _select(_bundle(same, other))


def test_the_closest_size_and_a_compatible_domain_win():
    bundle = _bundle(
        _profile(2, 20, 200.0, "exact"),
        _profile(3, 20, 200.0, "near"),
        _profile(4, 10, 200.0, "other-scale"),
    )
    bundle["device"]["sensor_modes"] += [
        {"id": 3, "mode_key": "w101_h80_cfaRGGB_bps14_spp1"},
        {"id": 4, "mode_key": "w100_h80_cfaGBRG_bps14_spp1"},
    ]
    bundle["noise"]["profiles"][1]["coefficients"][0]["slope"] = 2e-5
    assert _select(bundle)[0]["source_id"] == "exact"
    assert _select(bundle, width=101)[0]["source_id"] == "near"


def test_a_cached_response_is_reused_without_a_connection(tmp_path, monkeypatch):
    payload = json.dumps(_bundle()).encode()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(payload))
    assert catalog.fetch_bundle("Make", "Model", cache_dir=tmp_path)[1] == "network"

    def offline(*args, **kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", offline)
    assert catalog.fetch_bundle("Make", "Model", cache_dir=tmp_path)[1] == "cache"
    with pytest.raises(catalog.CatalogUnavailable, match="CATALOG_UNREACHABLE"):
        catalog.fetch_bundle("Make", "Other", cache_dir=tmp_path)


def test_lookup_reports_the_reason_and_keeps_the_capture_identity(tmp_path, monkeypatch):
    frame = SimpleNamespace(
        sensor=SimpleNamespace(
            camera_make="NIKON CORPORATION",
            camera_model="NIKON X",
            bit_depth=None,
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 15311.0),
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
        ),
        capture=SimpleNamespace(iso=200.0),
        buffer=SimpleNamespace(
            descriptor=SimpleNamespace(geometry=SimpleNamespace(visible_size=(100, 80)))
        ),
    )
    payload = json.dumps(_bundle(_profile(2, 20, 200.0))).encode()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(payload))
    profile, status = catalog.lookup_noise_profile(frame, cache_dir=tmp_path)
    assert profile["camera_make"] == "NIKON CORPORATION"
    assert (status["status"], status["bit_depth"], status["bit_depth_source"]) == (
        "found",
        14,
        "inferred_from_white_level",
    )
    frame.capture.iso = 500.0
    profile, status = catalog.lookup_noise_profile(frame, cache_dir=tmp_path)
    assert profile is None and status["reason"] == "CATALOG_NO_PROFILE_AT_ISO"


def test_the_service_is_queried_only_on_request():
    params = DevelopParameters(mode="standard")
    assert noise_options_from_parameters(params)["catalog"] == "downloaded"
    params.denoise_catalog = True
    assert noise_options_from_parameters(params)["catalog"] is True
    params.denoise_catalog, params.denoise_source = False, "EXTERNAL"
    assert noise_options_from_parameters(params)["catalog"] is True
