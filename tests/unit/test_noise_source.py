"""Noise source selection: what Automatic consults and which sources a capture can use."""

import json
import os
import urllib.request
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from scientific_raw.catalog import client
from scientific_raw.catalog.snapshot import build_snapshot
from scientific_raw.gui.state import DevelopParameters, noise_options_from_parameters
from scientific_raw.noise import profile_catalog
from scientific_raw.noise.source_status import noise_source_status


def _report(sha: str = "a" * 64):
    levels = ("R", "G1", "G2", "B")
    return SimpleNamespace(
        file_sha256=sha,
        camera_make="Make",
        camera_model="Model",
        capture=SimpleNamespace(iso=200.0),
        geometry=SimpleNamespace(visible_size=(100, 80)),
        black_level_per_plane=dict.fromkeys(levels, 0.0),
        white_level_per_plane=dict.fromkeys(levels, 15311.0),
    )


def _no_network(*_args, **_kwargs):
    raise AssertionError("no connection is allowed here")


def test_automatic_consults_downloaded_data_without_asking():
    params = DevelopParameters(mode="standard")
    assert noise_options_from_parameters(params)["catalog"] == "downloaded"
    params.denoise_source = "MANIFEST"
    assert "catalog" not in noise_options_from_parameters(params)
    params.denoise_source = "EXTERNAL"
    assert noise_options_from_parameters(params)["catalog"] is True


def test_downloaded_only_never_connects(tmp_path, monkeypatch):
    monkeypatch.setenv("SCIENTIFIC_RAW_PROFILES_CACHE", str(tmp_path))
    monkeypatch.setattr(urllib.request, "urlopen", _no_network)
    frame = profile_catalog.frame_of_report(_report())
    assert profile_catalog.catalog_noise_profile(frame, "downloaded") == (None, None)


def test_a_recipe_pins_that_nothing_was_downloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", _no_network)
    snapshot = build_snapshot("Make", "Model", noise="downloaded", lens_id=None, cache_dir=tmp_path)
    assert snapshot["noise"] == {"unavailable": "CATALOG_NOT_DOWNLOADED"}


def test_sources_without_cal_or_data(tmp_path, monkeypatch):
    monkeypatch.setenv("SCIENTIFIC_RAW_PROFILES_CACHE", str(tmp_path))
    status = noise_source_status(None, _report())
    assert status["AUTO"]["available"] and status["MANUAL"]["available"]
    assert status["MANIFEST"] == {"available": False, "reason": "NO_CAL", "b_not_identified": False}
    assert status["EXTERNAL"] == {"available": False, "reason": "CATALOG_NOT_DOWNLOADED"}


@pytest.mark.parametrize("own_capture", [True, False])
def test_the_cal_is_offered_only_for_its_own_capture(tmp_path: Path, monkeypatch, own_capture):
    monkeypatch.setenv("SCIENTIFIC_RAW_PROFILES_CACHE", str(tmp_path))
    block = {
        "status": "spatial_usable",
        "model": {
            "measurement": {"source_capture_sha256": "a" * 64},
            "validation": {"warnings": ["NOISE_B_NOT_IDENTIFIED:R"]},
        },
    }
    path = tmp_path / "x.cal"
    path.write_text(json.dumps({"noise_statistics": block}), encoding="utf-8")
    monkeypatch.setattr(
        "scientific_raw.noise.source_status.load_manifest_json",
        lambda _path: (json.loads(path.read_text(encoding="utf-8")), ""),
    )
    monkeypatch.setattr(
        "scientific_raw.noise.source_status.validate_noise_block", lambda _block: None
    )
    status = noise_source_status(path, _report("a" * 64 if own_capture else "b" * 64))["MANIFEST"]
    assert status["available"] is own_capture
    assert status["reason"] == (None if own_capture else "CAPTURE_SHA256_MISMATCH")
    assert status["b_not_identified"] is own_capture


def test_offline_flag_is_not_needed_for_the_status(tmp_path):
    assert client.camera_status("Make", "Model", cache_dir=tmp_path)["cached"] is False


def test_the_panel_keeps_the_choice_and_disables_what_cannot_be_used(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.noise import NoiseSection
    from scientific_raw.gui.state import GuiSessionState

    monkeypatch.setenv("SCIENTIFIC_RAW_PROFILES_CACHE", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    section = NoiseSection(GuiSessionState())
    try:
        enabled = {
            section.source.itemData(i): section.source.model().item(i).isEnabled()
            for i in range(section.source.count())
        }
        assert enabled == {"AUTO": True, "MANIFEST": False, "EXTERNAL": False, "MANUAL": True}
        assert section.source.currentData() == "AUTO"
    finally:
        section.close()
        assert app is not None
