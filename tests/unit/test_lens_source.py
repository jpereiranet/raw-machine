"""Lens source selection: what each source applies and which ones a capture can use."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from scientific_raw.gui.state import DevelopParameters, lens_options_from_parameters
from scientific_raw.optics.lens_catalog import lens_target
from scientific_raw.optics.source_status import lens_source_status
from scientific_raw.workflows.pipeline import _lens_step

W, H = 200, 160
LENS = "00000000-0000-0000-0000-000000000001"


def _block(**changes):
    row = {
        "focal_mm": 35.0,
        "aperture_fstop": None,
        "focus_distance_m": None,
        "fx_norm": 1.2,
        "fy_norm": 1.2,
        "cx_norm": 0.5,
        "cy_norm": 0.5,
        "native_model": "acm",
        "native_terms_json": {"k1": -0.2},
    }
    return {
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
    } | changes


def _cal(tmp_path: Path, monkeypatch, **changes) -> Path:
    path = tmp_path / "x.cal"
    path.write_text(json.dumps({"lens_calibration": _block(**changes)}), encoding="utf-8")
    monkeypatch.setattr(
        "scientific_raw.calibration.manifest.load_manifest_json",
        lambda source: (json.loads(Path(source).read_text(encoding="utf-8")), ""),
    )
    return path


def _report():
    return SimpleNamespace(
        camera_make="Maker",
        camera_model="X100",
        black_level_per_plane=None,
        white_level_per_plane=None,
        capture=SimpleNamespace(
            focal_length_mm=35.0,
            aperture_f_number=4.0,
            focus_distance_m=None,
            lens_model="Test 35mm",
            iso=100.0,
        ),
        geometry=SimpleNamespace(visible_size=(W, H)),
    )


def test_nothing_is_applied_until_it_is_switched_on():
    assert DevelopParameters().lens_enabled is False
    assert lens_options_from_parameters(DevelopParameters(lens_id=LENS)) is None


def test_each_source_asks_the_engine_for_its_own_data():
    params = DevelopParameters(
        lens_enabled=True, aberration_apply=True, distortion_apply=True, lens_id=LENS
    )
    assert lens_options_from_parameters(params)["lens_id"] == LENS
    assert "use_cal" not in lens_options_from_parameters(params)
    params.lens_source = "cal"
    assert lens_options_from_parameters(params)["lens_id"] == "cal"
    params.lens_source = "catalog"
    assert lens_options_from_parameters(params)["use_cal"] is False
    params.lens_id = ""
    assert lens_options_from_parameters(params) is None
    params.lens_source, params.lens_id = "auto", ""
    assert lens_options_from_parameters(params)["lens_id"] == ""


def test_without_a_chosen_lens_automatic_takes_the_cal_or_nothing():
    frame = SimpleNamespace(
        sensor=SimpleNamespace(camera_make="Maker", camera_model="X100"),
        capture=SimpleNamespace(focal_length_mm=35.0),
        buffer=SimpleNamespace(
            descriptor=SimpleNamespace(geometry=SimpleNamespace(visible_size=(W, H)))
        ),
    )
    options = {"lens_id": "", "components": ["distortion"], "authorized": True}
    assert lens_target(options, {"lens_calibration": _block()}, frame)[0] == "cal"
    refused = {"lens_calibration": _block(application_policy="forbidden")}
    assert lens_target(options, refused, frame)[0] is None
    assert lens_target(options, None, frame)[0] is None
    assert _lens_step(frame, options, manifest=refused) is None
    database = {**options, "lens_id": LENS, "use_cal": False}
    assert lens_target(database, {"lens_calibration": _block()}, frame) == (LENS, None)


@pytest.mark.parametrize(
    "changes, reason", [({}, None), ({"application_policy": "forbidden"}, "CAL_LENS_NOT_FOR_RAW")]
)
def test_the_cal_is_offered_only_where_it_applies(tmp_path, monkeypatch, changes, reason):
    monkeypatch.setenv("SCIENTIFIC_RAW_PROFILES_CACHE", str(tmp_path / "cache"))
    status = lens_source_status(_cal(tmp_path, monkeypatch, **changes), _report())
    assert status["cal"]["available"] is (reason is None)
    assert status["cal"]["reason"] == reason
    assert status["cal"]["components"] == (["distortion"] if reason is None else [])
    assert status["auto"]["components"] == status["cal"]["components"]
    assert status["catalog"] == {
        "available": False,
        "reason": "CATALOG_NOT_DOWNLOADED",
        "components": [],
    }


def test_the_database_lists_what_the_chosen_lens_corrects(tmp_path, monkeypatch):
    monkeypatch.setenv("SCIENTIFIC_RAW_PROFILES_CACHE", str(tmp_path))
    lenses = [{"id": LENS, "components": ["vignetting"]}]
    monkeypatch.setattr(
        "scientific_raw.catalog.client.camera_status", lambda *a, **k: {"cached": True}
    )
    status = lens_source_status(_cal(tmp_path, monkeypatch), _report(), LENS, lenses=lenses)
    assert status["catalog"]["components"] == ["vignetting"]
    assert status["auto"]["components"] == ["distortion", "vignetting"]
    assert status["cal"]["components"] == ["distortion"]


def test_the_panel_offers_the_sources_and_components(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.optics import OpticsSection
    from scientific_raw.gui.state import GuiSessionState

    monkeypatch.setenv("SCIENTIFIC_RAW_PROFILES_CACHE", str(tmp_path / "cache"))
    app = QApplication.instance() or QApplication([])
    state = GuiSessionState()
    state.inspection, state.manifest_path = _report(), _cal(tmp_path, monkeypatch)
    section = OpticsSection(state)
    try:

        def offered(combo):
            return {
                combo.itemData(i): combo.model().item(i).isEnabled() for i in range(combo.count())
            }

        # No lens chosen: only the CAL (distortion alone) and the ways that need no profile.
        assert offered(section.distortion_source) == {
            "off": True,
            "profile": False,
            "cal": True,
            "manual": True,
        }
        assert offered(section.lca_mode) == {
            "off": True,
            "auto": True,
            "profile": False,
            "cal": False,
            "manual": True,
        }
        assert section.distortion_source.currentData() == "cal"
        assert not section.distortion_action.isChecked()
        assert lens_options_from_parameters(state.params) is None
        section.distortion_action.click()
        assert section.lens_distortion.isEnabled() and not section.lens_vignetting.isEnabled()
        assert lens_options_from_parameters(state.params)["components"]
        section.distortion_source.setCurrentIndex(section.distortion_source.findData("off"))
        assert not state.params.lens_distortion and not state.params.lens_vignetting
        section.distortion_source.setCurrentIndex(section.distortion_source.findData("cal"))
        assert state.params.lens_source == "cal" and not section.lens_combo.isHidden()
    finally:
        section.close()
        assert app is not None
