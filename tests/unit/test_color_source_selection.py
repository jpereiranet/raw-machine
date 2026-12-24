"""Choice of the color source between CAL, DCP and the camera database (ADR-008)."""

import hashlib
import json
from pathlib import Path

import pytest
from test_catalog_color import _dcp, _row

from scientific_raw.catalog import client
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.core.metadata import SensorMetadata
from scientific_raw.provenance.develop_recipe import create_recipe, read_recipe, write_recipe
from scientific_raw.workflows.pipeline import _resolve_profile_inputs, session_color_source

MANIFEST = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
SENSOR = SensorMetadata(camera_make="Make", camera_model="Model")


@pytest.fixture
def downloaded(tmp_path, monkeypatch):
    """Camera data already in the cache; nothing may connect."""
    monkeypatch.setenv(client.CACHE_VARIABLE, str(tmp_path / "cache"))
    monkeypatch.setenv(client.OFFLINE_VARIABLE, "1")
    document = {"contract": client.CONTRACT, "development": {"color_profiles": [_row()]}}
    url = client._url(client.CAMERA_PATH, client.camera_query("Make", "Model"), None)
    path = client._cache_path(url, None)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(document), encoding="utf-8")


def _resolve(**options):
    options.setdefault("sensor", SENSOR)
    return _resolve_profile_inputs(options.pop("manifest", None), options.pop("dcp", None), **options)


def test_database_color_without_files_needs_a_choice_in_strict_mode(downloaded):
    assert _resolve()[2] is None
    for options in ({"mode": "standard"}, {"mode": "strict", "color_source": "catalog"}):
        _, _, profile, resolution = _resolve(**options)
        assert profile.payload_source == "catalog" and resolution.profile_source == "catalog"
    session = {"manifest_path": None, "profile_path": None, "make": "Make", "model": "Model"}
    assert session_color_source("auto", mode="strict", **session) == "none"
    assert session_color_source("auto", mode="standard", **session) == "catalog"
    assert session_color_source("auto", mode="standard", **{**session, "model": "Other"}) == "none"


def test_each_source_can_be_chosen_while_the_cal_stays_loaded(downloaded, tmp_path):
    dcp = tmp_path / "other.dcp"
    dcp.write_bytes(_dcp())
    cal = _resolve(manifest=MANIFEST, color_source="cal", dcp=dcp)
    assert cal[3].profile_source == "manifest"
    for source, expected in (("dcp", "dcp_only"), ("catalog", "catalog")):
        manifest, sha, _, resolution = _resolve(manifest=MANIFEST, dcp=dcp, color_source=source)
        assert manifest is not None and resolution.profile_source == expected
        assert resolution.manifest_sha256 == sha
    for source in ("cal", "dcp"):
        with pytest.raises(ScientificRawError):
            _resolve(color_source=source)
    with pytest.raises(ScientificRawError, match="CATALOG_COLOR_NOT_DOWNLOADED"):
        _resolve(sensor=SensorMetadata(camera_make="Make", camera_model="Other"), color_source="catalog")


@pytest.mark.parametrize("source", ["dcp", "catalog"])
def test_recipe_replays_its_color_source_without_cache(downloaded, tmp_path, monkeypatch, source):
    manifest_bytes = MANIFEST.read_bytes()
    snapshot = ({"camera": {"manufacturer": "Make", "model": "Model"},
                 "color": {"contract": client.CONTRACT, "downloaded_at": "2026-12-24", "profile": _row()}}
                if source == "catalog" else None)
    recipe = create_recipe(manifest_bytes, {"color_source": source}, {}, catalog_snapshot=snapshot,
                           dcp_bytes=_dcp() if source == "dcp" else None)
    path = tmp_path / "x.recipe"
    write_recipe(path, recipe)
    assert read_recipe(path)[0].parameters["color_source"] == source

    monkeypatch.setenv(client.CACHE_VARIABLE, str(tmp_path / "empty"))
    _, sha, profile, resolution = _resolve(manifest=path)
    assert sha == hashlib.sha256(manifest_bytes).hexdigest()
    assert resolution.profile_source == {"dcp": "dcp_only", "catalog": "catalog"}[source]
    if source == "catalog":
        with pytest.raises(ScientificRawError, match="otra cámara"):
            _resolve(manifest=path, sensor=SensorMetadata(camera_make="Make", camera_model="Other"))


def test_recipe_without_the_color_it_names_is_refused():
    with pytest.raises(ValueError):
        create_recipe(MANIFEST.read_bytes(), {"color_source": "catalog"}, {})
