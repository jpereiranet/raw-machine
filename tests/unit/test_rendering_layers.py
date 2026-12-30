"""Optional layers (LookTable, tone curve, BaselineExposure) and the encrypted catalogue cache."""

import json

import numpy as np
import pytest
from test_batch_cli_and_mcp import _setup_synthetic_batch
from test_catalog_color import _dcp, _row

from scientific_raw.catalog import client, protection
from scientific_raw.catalog.snapshot import catalog_baseline_exposure, validate_snapshot
from scientific_raw.color.catalog_profile import catalog_profile_definition
from scientific_raw.color.dcp_parser import BinaryDcpAdapter
from scientific_raw.color.hue_sat_map import XYZ_D50_TO_PROPHOTO, make_table
from scientific_raw.color.rendering import (
    apply_profile_tone_curve,
    apply_rendering_layers,
    require_rendering_layers,
    spline_curve,
)
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.workflows.pipeline import develop_raw_service

XYZ = np.array([[[0.2, 0.18, 0.1], [0.5, 0.52, 0.4], [1.4, 1.5, 1.3], [0.0, 0.0, 0.0]]])
IDENTITY = (0.0, 0.0, 1.0, 1.0)
BRIGHTER = (0.0, 0.0, 0.25, 0.4, 0.75, 0.85, 1.0, 1.0)


def test_tone_curve_keeps_hue_highlights_and_the_identity():
    np.testing.assert_allclose(apply_profile_tone_curve(XYZ, IDENTITY), XYZ, atol=1e-12)
    out = apply_profile_tone_curve(XYZ, BRIGHTER)
    before, after = XYZ @ XYZ_D50_TO_PROPHOTO.T, out @ XYZ_D50_TO_PROPHOTO.T
    assert after[0, 0, 0] > before[0, 0, 0]
    np.testing.assert_allclose(after[0, 2], before[0, 2])  # above 1 with a curve ending at 1
    for a, b in zip(before[0, :2], after[0, :2], strict=True):
        np.testing.assert_allclose(
            (np.sort(b)[1] - b.min()) / np.ptp(b), (np.sort(a)[1] - a.min()) / np.ptp(a)
        )
    np.testing.assert_allclose(spline_curve(BRIGHTER, np.array([0.25, 0.75])), [0.4, 0.85])


def _profile(**update):
    return BinaryDcpAdapter.to_profile_definition(_dcp()).model_copy(update=update)


def test_look_table_applies_and_a_source_without_its_data_is_refused():
    half = make_table((1, 2, 1), [0.0, 1.0, 0.5] * 2)
    out = apply_rendering_layers(XYZ, _profile(has_look_table=True, look_table=half), True, False)
    np.testing.assert_allclose(out, XYZ * 0.5, atol=1e-6)
    row = {**_row(), "look_table_sha256": "a" * 64}
    catalog = catalog_profile_definition(row)[0]
    require_rendering_layers(catalog, False, False)
    with pytest.raises(ScientificRawError, match="LookTable"):
        require_rendering_layers(catalog, True, False)


def test_baseline_exposure_scales_the_export_only_in_calibrated_mode(monkeypatch, tmp_path):
    recipe, in_dir, _ = _setup_synthetic_batch(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "scientific_raw.workflows.pipeline.camera_baseline_exposure", lambda *a, **k: (1.0, "test")
    )
    import tifffile

    dcp = tmp_path / "p.dcp"
    dcp.write_bytes(_dcp())
    options = {
        "profile_path": dcp,
        "color_source": "dcp",
        "wb_mode": "camera",
        "demosaicing": "bilinear",
        "scratch_directory": tmp_path,
    }
    raw = in_dir / "img_01.nef"
    develop_raw_service(raw, output_path=tmp_path / "off.tif", mode="standard", **options)
    _, report, _ = develop_raw_service(
        raw,
        output_path=tmp_path / "on.tif",
        mode="standard",
        apply_baseline_exposure=True,
        collect_scientific_metrics=True,
        **options,
    )
    np.testing.assert_allclose(
        tifffile.imread(tmp_path / "on.tif"), 2.0 * tifffile.imread(tmp_path / "off.tif"), rtol=1e-6
    )
    assert any("BASELINE_EXPOSURE_APPLIED_EV=+1.0000" in w for w in report.warnings)
    with pytest.raises(ScientificRawError, match="standard"):
        develop_raw_service(
            raw, output_path=tmp_path / "no.tif", apply_baseline_exposure=True, **options
        )


def _download(tmp_path, monkeypatch, values):
    monkeypatch.setenv(client.CACHE_VARIABLE, str(tmp_path / "cache"))
    monkeypatch.setenv(client.OFFLINE_VARIABLE, "1")
    document = {
        "contract": client.CONTRACT,
        "development": {"rendering_hints": [{"baseline_exposure": v} for v in values]},
    }
    url = client._url(client.CAMERA_PATH, client.camera_query("Make", "Model"), None)
    client._store(client._cache_path(url, None), json.dumps(document).encode())
    return client._cache_path(url, None)


def test_database_baseline_needs_one_value_and_travels_in_the_recipe(tmp_path, monkeypatch):
    _download(tmp_path, monkeypatch, [0.35, 0.35])
    section, origin = catalog_baseline_exposure("Make", "Model")
    assert section["baseline_exposure"] == 0.35 and origin == "catalog"
    snapshot = {"camera": {"manufacturer": "Make", "model": "Model"}, "exposure": section}
    validate_snapshot(snapshot)
    monkeypatch.setenv(client.CACHE_VARIABLE, str(tmp_path / "empty"))
    assert catalog_baseline_exposure("Make", "Model", snapshot=snapshot)[1] == "recipe"
    _download(tmp_path, monkeypatch, [0.35, 0.5])
    with pytest.raises(ScientificRawError, match="no single"):
        catalog_baseline_exposure("Make", "Model")


def test_ambiguous_baseline_rejected_without_using_cache(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(client, "camera_status", lambda *a, **k: {"cached": True})
    monkeypatch.setattr(
        client,
        "fetch",
        lambda *a, **k: SimpleNamespace(
            document={
                "development": {
                    "rendering_hints": [{"baseline_exposure": 0.35}, {"baseline_exposure": 0.5}]
                }
            },
            downloaded_at="2026-01-01T00:00:00Z",
        ),
    )
    with pytest.raises(ScientificRawError, match="CATALOG_BASELINE_EXPOSURE_UNAVAILABLE"):
        catalog_baseline_exposure("Make", "Model")


@pytest.mark.skipif(not protection.available(), reason="DPAPI is a Windows service")
def test_cache_is_encrypted_and_plain_files_are_still_read(tmp_path, monkeypatch):
    path = _download(tmp_path, monkeypatch, [0.35])
    stored = path.read_bytes()
    assert stored.startswith(b"SRDPAPI1") and b"baseline_exposure" not in stored
    assert client.camera_status("Make", "Model")["cached"]
    path.write_bytes(stored[:20])
    assert not client.camera_status("Make", "Model")["cached"]
    path.write_text(json.dumps({"contract": client.CONTRACT}), encoding="utf-8")
    assert client.camera_status("Make", "Model")["cached"]
