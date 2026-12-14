"""Unit tests for BatchJobSpec validation and extended CaptureMetadata (B1)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from scientific_raw.batch.schemas import BatchJobSpec, parse_batch_job_spec_json
from scientific_raw.decoders.capture_metadata import read_capture_metadata
from scientific_raw.provenance.recipe import ProcessingReport


def test_batch_job_spec_validates_strictly_and_rejects_nan_and_traversal(tmp_path: Path) -> None:
    base_payload = {
        "recipe_path": str(tmp_path / "session.recipe"),
        "input": {"directory": str(tmp_path / "raws"), "extensions": ["raf", ".DNG"]},
        "output": {"directory": str(tmp_path / "out"), "format": "tiff", "color_space": "xyz_d50"},
        "proxy": {"enabled": True, "resolution_mode": "match_1to1", "jpeg_quality": 85},
    }
    spec = BatchJobSpec.model_validate(base_payload)
    assert spec.input.extensions == (".raf", ".dng")
    assert spec.proxy.subfolder == "proxies"

    nan_json = json.dumps(base_payload).replace("85", "NaN")
    with pytest.raises(ValueError, match="NaN|numeric"):
        parse_batch_job_spec_json(nan_json)

    with pytest.raises(ValidationError):
        BatchJobSpec.model_validate({**base_payload, "unknown_field": 1})

    with pytest.raises(ValidationError):
        BatchJobSpec.model_validate(
            {
                **base_payload,
                "proxy": {"enabled": True, "subfolder": "../escape"},
            }
        )

    with pytest.raises(ValidationError):
        BatchJobSpec.model_validate(
            {
                **base_payload,
                "output": {"directory": str(tmp_path / "out"), "format": "jpeg", "color_space": "srgb"},
                "proxy": {"enabled": True},
            }
        )

    with pytest.raises(ValidationError):
        BatchJobSpec.model_validate(
            {
                **base_payload,
                "proxy": {"enabled": True, "resolution_mode": "max_edge", "max_edge": None},
            }
        )


def test_extended_capture_metadata_and_processing_report_backwards_compat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    class Tag:
        def __init__(self, value: object) -> None:
            self.value = value

    class Tiff:
        def __init__(self, _path: Path) -> None:
            self.pages = [
                SimpleNamespace(
                    tags={
                        "Make": Tag("FUJIFILM"),
                        "Model": Tag("GFX100"),
                        "ExifTag": Tag(
                            {
                                "FocalLength": (80, 1),
                                "FocalLengthIn35mmFilm": 63,
                                "SubjectDistance": (25, 10),
                                "DateTimeOriginal": "2026:12:14 08:30:00",
                                "OffsetTimeOriginal": "+01:00",
                            }
                        ),
                    }
                )
            ]

        def __enter__(self) -> Tiff:
            return self

        def __exit__(self, *args: object) -> None:
            pass

    monkeypatch.setattr("tifffile.TiffFile", Tiff)
    raw = SimpleNamespace(other=SimpleNamespace(timestamp=None), metadata=None)
    capture, sources, _ = read_capture_metadata(tmp_path / "sample.raf", raw)
    assert capture.focal_length_mm == 80.0
    assert capture.focal_length_35mm == 63.0
    assert capture.focus_distance_m == 2.5
    assert capture.timestamp_utc == datetime(2026, 12, 14, 7, 30, 0, tzinfo=UTC).isoformat()
    assert sources["focal_length_35mm"] == "tiff_exif"
    assert sources["focus_distance_m"] == "tiff_exif"
    assert sources["timestamp_utc"] == "tiff_exif"

    report = ProcessingReport(recipe_sha256="a" * 64, mode="strict", status="success", steps=())
    assert report.capture is None
    assert report.radiometry is None
    assert report.artifacts is None
