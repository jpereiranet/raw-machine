"""Cache-first access, offline mode and the data a recipe keeps (synthetic service, no network)."""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from scientific_raw.catalog import client
from scientific_raw.catalog.snapshot import (
    build_snapshot,
    lens_section,
    noise_section,
    validate_snapshot,
)
from scientific_raw.noise import profile_catalog
from scientific_raw.provenance.develop_recipe import (
    create_recipe,
    read_recipe,
    recipe_catalog_snapshot,
    write_recipe,
)

LENS = "11111111-1111-1111-1111-111111111111"
CAMERA = {
    "contract": client.CONTRACT,
    "device": {
        "crop_factor": 1.5,
        "sensor_modes": [{"id": 2, "mode_key": "w100_h80_cfaRGGB_bps14_spp1"}],
        "raw_domains": [{"id": 20, "denominator": [15520.0]}],
    },
    "noise": {
        "profiles": [
            {
                "id": f"iso{iso}",
                "sensor_mode_id": 2,
                "raw_domain_id": 20,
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
            for iso in (200.0, 400.0)
        ]
    },
    "lens": {"lenses": [{"id": LENS}, {"id": "22222222-2222-2222-2222-222222222222"}]},
}
DETAIL = {
    "contract": client.LENS_CONTRACT,
    "lens": {"id": LENS, "manufacturer": "M", "model": "50mm"},
    "optical_profiles": [{"id": "o1"}],
}


@pytest.fixture
def service(monkeypatch):
    """Records every request; ``online`` turns the connection off."""
    state = SimpleNamespace(urls=[], online=True)

    def urlopen(request, timeout=None):
        state.urls.append(request.full_url)
        if not state.online:
            raise urllib.error.URLError("offline")
        return io.BytesIO(json.dumps(DETAIL if "/lenses/" in request.full_url else CAMERA).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.delenv(client.OFFLINE_VARIABLE, raising=False)
    client.set_offline(None)
    yield state
    client.set_offline(None)


def _fetch(tmp_path, **options):
    return client.fetch(
        client.CAMERA_PATH,
        client.camera_query("Make", "Model"),
        client.CONTRACT,
        cache_dir=tmp_path,
        **options,
    )


def test_second_read_is_cached_refresh_asks_again_and_corruption_is_repaired(tmp_path, service):
    assert _fetch(tmp_path).origin == "network"
    assert _fetch(tmp_path).origin == "cache" and len(service.urls) == 1
    assert _fetch(tmp_path, refresh=True).origin == "network" and len(service.urls) == 2
    next(tmp_path.iterdir()).write_text("{broken", encoding="utf-8")
    assert _fetch(tmp_path).origin == "network" and len(service.urls) == 3


def test_a_failed_update_is_reported_and_keeps_the_cached_copy(tmp_path, service):
    _fetch(tmp_path)
    service.online = False
    with pytest.raises(client.CatalogUnavailable, match="CATALOG_UNREACHABLE"):
        _fetch(tmp_path, refresh=True)
    assert _fetch(tmp_path).origin == "cache"


def test_offline_mode_never_connects(tmp_path, service, monkeypatch):
    monkeypatch.setenv(client.OFFLINE_VARIABLE, "1")
    with pytest.raises(client.CatalogUnavailable, match="CATALOG_OFFLINE_NOT_CACHED"):
        _fetch(tmp_path)
    with pytest.raises(client.CatalogUnavailable, match="CATALOG_OFFLINE"):
        _fetch(tmp_path, refresh=True)
    assert service.urls == []
    client.set_offline(False)  # the explicit choice wins over the environment
    assert _fetch(tmp_path).origin == "network"


def test_update_refreshes_the_camera_and_only_the_lenses_in_use(tmp_path, service):
    assert client.camera_status("Make", "Model", cache_dir=tmp_path)["cached"] is False
    assert (
        client.update_camera("Make", "Model", lens_id=LENS, cache_dir=tmp_path)["lenses_updated"]
        == 1
    )
    assert client.update_camera("Make", "Model", cache_dir=tmp_path)["lenses_updated"] == 1
    status = client.camera_status("Make", "Model", cache_dir=tmp_path)
    assert status["cached"] and status["downloaded_at"]


def test_snapshot_keeps_every_iso_and_replays_without_cache_or_network(tmp_path, service):
    snapshot = build_snapshot("Make", "Model", noise=True, lens_id=LENS, cache_dir=tmp_path)
    validate_snapshot(snapshot)
    assert lens_section(snapshot, "MAKE", "model", LENS)["optical_profiles"] == [{"id": "o1"}]
    assert lens_section(snapshot, "Make", "Model", "other") is None
    assert noise_section(snapshot, "Make", "Another") is None
    service.urls.clear()
    service.online = False
    levels = dict.fromkeys(("R", "G1", "G2", "B"), 15311.0)
    frame = SimpleNamespace(
        sensor=SimpleNamespace(
            camera_make="Make",
            camera_model="Model",
            bit_depth=14,
            white_level_per_plane=levels,
            black_level_per_plane=dict.fromkeys(levels, 0.0),
        ),
        capture=SimpleNamespace(iso=400.0),
        buffer=SimpleNamespace(
            descriptor=SimpleNamespace(geometry=SimpleNamespace(visible_size=(100, 80)))
        ),
    )
    profile, status = profile_catalog.lookup_noise_profile(
        frame, snapshot=snapshot, cache_dir=tmp_path / "empty"
    )
    assert (profile["source_id"], status["origin"]) == ("iso400.0", "recipe")
    assert service.urls == []
    assert (
        build_snapshot(
            "Make",
            "Model",
            noise=True,
            lens_id=LENS,
            previous=snapshot,
            cache_dir=tmp_path / "empty",
        )
        == snapshot
    )


def test_unknown_camera_stays_unknown_and_unreachable_catalogue_is_an_error(
    tmp_path, service, monkeypatch
):
    service.online = False
    with pytest.raises(client.CatalogUnavailable):
        build_snapshot("Make", "Model", noise=True, lens_id=None, cache_dir=tmp_path)

    def missing(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 404, "not found", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", missing)
    snapshot = build_snapshot("Make", "Model", noise=True, lens_id=None, cache_dir=tmp_path)
    assert snapshot["noise"] == {"unavailable": "CATALOG_CAMERA_NOT_FOUND"}
    assert build_snapshot("Make", "Model", noise=False, lens_id=None) is None


def test_recipe_carries_the_snapshot_and_protects_it(tmp_path, service):
    manifest = (
        Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    ).read_bytes()
    snapshot = build_snapshot("Make", "Model", noise=True, lens_id=LENS, cache_dir=tmp_path)
    path = tmp_path / "with-data.recipe"
    write_recipe(path, create_recipe(manifest, {}, {}, catalog_snapshot=snapshot))
    assert read_recipe(path)[0].catalog_snapshot == snapshot == recipe_catalog_snapshot(path)
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored["catalog_snapshot"]["lens"]["crop_factor"] = 2.0
    path.write_text(json.dumps(stored), encoding="utf-8")
    with pytest.raises(ValueError, match="hash"):
        read_recipe(path)
    with pytest.raises(ValueError, match="catalog data"):
        create_recipe(manifest, {}, {}, catalog_snapshot={"camera": {}})
