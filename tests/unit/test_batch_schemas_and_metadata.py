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
                "output": {
                    "directory": str(tmp_path / "out"),
                    "format": "jpeg",
                    "color_space": "srgb",
                },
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
    assert report.proxy_steps is None


@pytest.mark.parametrize(
    ("on_mismatch", "expected_bad_decision", "expected_can_run"),
    [
        ("authorize_same_camera", "skip", True),
        ("abort", "abort", False),
    ],
)
def test_audit_batch_isolates_per_file_metadata_exceptions(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    on_mismatch: str,
    expected_bad_decision: str,
    expected_can_run: bool,
) -> None:
    from tests.unit.test_batch_cli_and_mcp import _default_recipe_parameters

    from scientific_raw.batch import BatchJobSpec, audit_batch
    from scientific_raw.core.domains import Layout
    from scientific_raw.core.metadata import CaptureMetadata, Geometry
    from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
    from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe

    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest_bytes = fixture.read_bytes()
    manifest_data = json.loads(manifest_bytes.decode("utf-8"))
    source_sha = manifest_data["source_capture"]["sha256"]

    in_dir = tmp_path / "raws"
    in_dir.mkdir()
    bad_key = in_dir / "01_key_err.nef"
    bad_attr = in_dir / "02_attr_err.nef"
    good_raw = in_dir / "03_ok.nef"
    bad_key.write_bytes(b"BAD_KEY")
    bad_attr.write_bytes(b"BAD_ATTR")
    good_raw.write_bytes(b"OK_RAW")

    recipe_path = tmp_path / "job.recipe"
    write_recipe(
        recipe_path,
        create_recipe(
            manifest_bytes,
            _default_recipe_parameters(),
            {
                "neutral": None,
                "tone_nodes": None,
                "exposure_gain": None,
                "wb_evidence": None,
                "tone_evidence": None,
            },
        ),
    )

    def faulty_inspect(path: Path) -> RawInspectionReport:
        if path.name == bad_key.name:
            raise KeyError("Model")
        if path.name == bad_attr.name:
            raise AttributeError("'NoneType' object has no attribute 'iso_speed'")
        return RawInspectionReport(
            file_name=path.name,
            file_sha256=source_sha,
            capture=CaptureMetadata(iso=200.0, exposure_time_s=0.01, aperture_f_number=5.6),
            capture_metadata_sources={"iso": "rawpy_libraw"},
            camera_make="NIKON CORPORATION",
            camera_model="NIKON D90",
            rawpy_version="0.28.0",
            libraw_version="0.21.0",
            raw_type="bayer",
            layout=Layout.BAYER,
            color_desc="RGBG",
            num_colors=3,
            cfa_pattern_visible=(("R", "G1"), ("G2", "B")),
            cfa_pattern_string="RGGB",
            geometry=Geometry(visible_size=(16, 16)),
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 100.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 4095.0),
            camera_whitebalance=(2.0, 1.0, 1.5, 1.0),
        )

    monkeypatch.setattr("scientific_raw.batch.runner.inspect_raw_service", faulty_inspect)

    spec = BatchJobSpec.model_validate(
        {
            "recipe_path": recipe_path,
            "input": {"directory": in_dir},
            "output": {"directory": tmp_path / "out", "format": "tiff", "color_space": "xyz_d50"},
            "policy": {"accept_capture_deviations": True, "on_mismatch": on_mismatch},
        }
    )
    report = audit_batch(spec)

    assert report.total_files == 3
    assert report.error_count == 2
    assert report.process_count == 1
    assert report.can_run is expected_can_run

    by_name = {item.relative_path: item for item in report.items}
    assert by_name[bad_key.name].audit_status == "error"
    assert by_name[bad_key.name].decision == expected_bad_decision
    assert "KeyError" in by_name[bad_key.name].reasons[0]

    assert by_name[bad_attr.name].audit_status == "error"
    assert by_name[bad_attr.name].decision == expected_bad_decision
    assert "AttributeError" in by_name[bad_attr.name].reasons[0]

    assert by_name[good_raw.name].audit_status != "error"
    assert by_name[good_raw.name].camera_match is True
    assert by_name[good_raw.name].decision == "process"
    assert len(report._inspections) == 1


@pytest.mark.parametrize("param_name", ["resample_options", "proxy_options"])
@pytest.mark.parametrize(
    "bad_value",
    [
        "not_a_dict",
        ["enabled"],
        {"enabled": "true"},
        {"enabled": 1},
        {"enabled": False, "unknown_key": 123},
    ],
)
def test_develop_frame_rejects_invalid_resample_and_proxy_options(
    tmp_path: Path, param_name: str, bad_value: object
) -> None:
    from tests.unit.test_execution_budget_cancel import _make_synthetic_cfa_frame

    from scientific_raw.core.errors import ErrorCode, ScientificRawError
    from scientific_raw.workflows.pipeline import develop_frame_service

    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    frame = _make_synthetic_cfa_frame((16, 16))
    with pytest.raises(ScientificRawError) as exc:
        develop_frame_service(
            frame,
            "GBRG",
            output_path=tmp_path / "out.tif",
            manifest_path=fixture,
            **{param_name: bad_value},  # type: ignore[arg-type]
        )
    assert exc.value.code == ErrorCode.INVALID_PARAMETER


def test_proxy_options_defaults_enabled_to_false_consistently(tmp_path: Path) -> None:
    from tests.unit.test_execution_budget_cancel import _make_synthetic_cfa_frame

    from scientific_raw.workflows.pipeline import develop_frame_service

    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    frame = _make_synthetic_cfa_frame((16, 16))
    proxy_path = tmp_path / "proxies" / "unused.jpg"
    _, report, _ = develop_frame_service(
        frame,
        "GBRG",
        output_path=tmp_path / "master.tif",
        manifest_path=fixture,
        resample_options={"mode": "factor", "value": 0.5},
        proxy_options={"output_path": str(proxy_path)},
        keep_output_buffer=False,
    )
    assert report.status == "success"
    assert not any(s.operator_id == "transform.downsample" for s in report.steps)
    assert report.proxy_steps is None
    assert not proxy_path.exists()
