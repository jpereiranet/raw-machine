from pathlib import Path
from types import SimpleNamespace

import pytest

from scientific_raw.calibration.capture_audit import audit_capture
from scientific_raw.core.domains import Layout
from scientific_raw.core.metadata import Geometry
from scientific_raw.decoders.capture_metadata import read_capture_metadata
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport


def test_capture_exif_fallback_and_libraw_precedence(monkeypatch, tmp_path):
    class Tag:
        def __init__(self, value):
            self.value = value

    class Tiff:
        def __init__(self, path):
            self.pages = [SimpleNamespace(tags={
                "Make": Tag("Example"), "Model": Tag("Model"),
                "ExifTag": Tag({"PhotographicSensitivity": 400,
                                "ExposureTime": (1, 125), "FNumber": (8, 1)}),
            })]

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
    assert device == {"camera_make": "Example", "camera_model": "Model"}


def test_audit_distinguishes_mismatch_and_unknown():
    capture, sources, device = read_capture_metadata(Path("missing.nef"), SimpleNamespace())
    report = RawInspectionReport(file_name="sample", file_sha256="0" * 64,
        rawpy_version="test", libraw_version="test", raw_type="test", layout=Layout.BAYER,
        color_desc="RGBG", num_colors=3, geometry=Geometry(visible_size=(2, 2)),
        capture=capture.model_copy(update={"iso": 400.0, "exposure_time_s": 0.008}),
        capture_metadata_sources=sources, **device)
    manifest = {"device": {"manufacturer": "Example", "model": "Model"},
                "acquisition": {"iso": 200, "exposure_time_s": 0.00800000038,
                                "aperture_f_number": 8}}
    result = audit_capture(manifest, report)
    checks = {item["field"]: item["status"] for item in result["checks"]}
    assert checks["iso"] == "mismatch"
    assert checks["exposure_time_s"] == "match"
    assert checks["aperture_f_number"] == "unverified"
    assert result["requires_confirmation"] and not result["illumination_verified"]
    with pytest.raises(ValueError):
        audit_capture({}, report)
