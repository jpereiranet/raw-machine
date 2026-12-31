from pathlib import Path
from types import SimpleNamespace

import pytest

from scientific_raw.calibration import load_manifest_json
from scientific_raw.calibration.capture_audit import audit_capture
from scientific_raw.core.domains import Layout
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.core.metadata import Geometry
from scientific_raw.decoders.capture_metadata import read_capture_metadata
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
from scientific_raw.workflows.pipeline import validate_calibration_service


def test_capture_exif_fallback_and_libraw_precedence(monkeypatch, tmp_path):
    class Tag:
        def __init__(self, value):
            self.value = value

    class Tiff:
        def __init__(self, path):
            self.pages = [
                SimpleNamespace(
                    tags={
                        "Make": Tag("Example"),
                        "Model": Tag("Model"),
                        "ExifTag": Tag(
                            {
                                "PhotographicSensitivity": 400,
                                "ExposureTime": (1, 125),
                                "FNumber": (8, 1),
                            }
                        ),
                    }
                )
            ]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr("tifffile.TiffFile", Tiff)
    raw = SimpleNamespace(other=SimpleNamespace(iso_speed=200), metadata=None)
    capture, sources, device = read_capture_metadata(tmp_path / "sample.nef", raw)
    assert (capture.iso, capture.exposure_time_s, capture.aperture_f_number) == (200, 0.008, 8)
    assert sources["iso"] == "rawpy_libraw"
    assert sources["exposure_time_s"] == "tiff_exif"
    assert device == {
        "camera_make": "Example",
        "camera_model": "Model",
        "camera_model_exif": device["camera_model_exif"],
    }


def test_audit_distinguishes_mismatch_and_unknown():
    capture, sources, device = read_capture_metadata(Path("missing.nef"), SimpleNamespace())
    report = RawInspectionReport(
        file_name="sample",
        file_sha256="0" * 64,
        rawpy_version="test",
        libraw_version="test",
        raw_type="test",
        layout=Layout.BAYER,
        color_desc="RGBG",
        num_colors=3,
        geometry=Geometry(visible_size=(2, 2)),
        capture=capture.model_copy(update={"iso": 400.0, "exposure_time_s": 0.008}),
        capture_metadata_sources=sources,
        **device,
    )
    manifest = {
        "device": {"manufacturer": "Example", "model": "Model"},
        "acquisition": {"iso": 200, "exposure_time_s": 0.00800000038, "aperture_f_number": 8},
    }
    result = audit_capture(manifest, report)
    checks = {item["field"]: item["status"] for item in result["checks"]}
    assert checks["iso"] == "mismatch"
    assert checks["exposure_time_s"] == "match"
    assert checks["aperture_f_number"] == "unverified"
    assert result["requires_confirmation"] and not result["illumination_verified"]
    with pytest.raises(ValueError):
        audit_capture({}, report)


def test_validate_calibration_reports_capture_identity_and_metadata(monkeypatch):
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.input_calibration import InputCalibrationSection
    from scientific_raw.gui.state import GuiSessionState

    _app = QApplication.instance() or QApplication([])
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    manifest, _ = load_manifest_json(fixture)
    report = RawInspectionReport(
        file_name="synthetic",
        file_sha256=manifest["source_capture"]["sha256"],
        rawpy_version="test",
        libraw_version="test",
        raw_type="test",
        layout=Layout.BAYER,
        color_desc="RGBG",
        num_colors=3,
        geometry=Geometry(visible_size=(2, 2)),
        camera_make="NIKON CORPORATION",
        camera_model="NIKON D90",
    )
    monkeypatch.setattr(
        "scientific_raw.workflows.pipeline.inspect_raw_service", lambda _path: report
    )
    result = validate_calibration_service(manifest_path=fixture, raw_path=Path("synthetic.nef"))
    checks = {c.id: c.status for c in result.checks}
    assert result.binding_status == "conditional"
    assert checks["source_capture_sha256"] == "compatible"
    assert checks["capture_metadata.camera_model"] == "compatible"
    assert checks["capture_metadata.iso"] == "unverified"
    assert not result.claims["domain_equivalence"]
    state = GuiSessionState()
    state.inspection = report
    state.manifest_path = fixture
    panel = InputCalibrationSection(state, QThreadPool())
    state.set_calibration(result)
    assert "CAL from this capture (SHA-256)" in panel.info_label.text()
    assert "Metadata: 2 match · 0 differ · 3 unverified" in panel.info_label.text()
    assert "matching model (conditional)" in panel.info_label.text()
    panel.close()
    report = report.model_copy(update={"file_sha256": "f" * 64})
    with pytest.raises(ScientificRawError, match="SHA-256"):
        validate_calibration_service(manifest_path=fixture, raw_path=Path("other.nef"))
