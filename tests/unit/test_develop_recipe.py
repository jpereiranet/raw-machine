import base64
import hashlib
import json
from pathlib import Path

import pytest

from scientific_raw.provenance.develop_recipe import create_recipe, read_recipe, write_recipe


def _rehash(data):
    payload = {key: value for key, value in data.items() if key != "payload_sha256"}
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    data["payload_sha256"] = hashlib.sha256(encoded).hexdigest()


def test_recipe_round_trip_and_tampering(tmp_path):
    manifest = (
        Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    ).read_bytes()
    params = {"wb_mode": "evaluator", "color_space": "srgb", "output_format": "tiff"}
    adjustments = {"neutral": [1.0, 0.8, 0.7], "tone_nodes": None}
    recipe = create_recipe(manifest, params, adjustments)
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    loaded, original, dcp = read_recipe(path)
    assert original == manifest and dcp is None
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["schema_version"] == "1.5.0"
    assert stored["manifest"] == json.loads(manifest)
    assert stored["manifest_original_json"].encode("utf-8") == manifest
    assert "base64" not in stored["manifest"]
    assert loaded.parameters == params and loaded.chart_adjustments == adjustments
    data = json.loads(path.read_text(encoding="utf-8"))
    data["parameters"]["color_space"] = "prophoto"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="recipe hash"):
        read_recipe(path)


def test_recipe_rejects_nonfinite_and_wrong_extension(tmp_path):
    manifest = (
        Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    ).read_bytes()
    with pytest.raises(ValueError):
        create_recipe(manifest, {"value": float("nan")}, {})
    recipe = create_recipe(manifest, {}, {})
    with pytest.raises(ValueError, match="extension"):
        write_recipe(tmp_path / "recipe.json", recipe)


def test_manifest_object_and_original_must_agree(tmp_path):
    manifest = (
        Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    ).read_bytes()
    path = tmp_path / "sample.recipe"
    write_recipe(path, create_recipe(manifest, {}, {}))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["manifest"]["acquisition"]["iso"] = 999
    _rehash(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="does not match"):
        read_recipe(path)


def test_legacy_recipe_remains_readable(tmp_path):
    manifest = (
        Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    ).read_bytes()
    data = {
        "document_type": "scientific_raw.develop_recipe",
        "schema_version": "1.0.0",
        "created_utc": "2026-01-01T00:00:00Z",
        "producer": "scientific-raw",
        "manifest": {
            "sha256": hashlib.sha256(manifest).hexdigest(),
            "base64": base64.b64encode(manifest).decode("ascii"),
        },
        "external_dcp": None,
        "parameters": {},
        "chart_adjustments": {},
    }
    _rehash(data)
    path = tmp_path / "legacy.recipe"
    path.write_text(json.dumps(data), encoding="utf-8")
    _, restored, _ = read_recipe(path)
    assert restored == manifest
