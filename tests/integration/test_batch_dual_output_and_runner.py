"""Integration tests for dual-output develop and BatchRunner (B2)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from PIL import Image

from scientific_raw.batch import (
    BatchExecutionSpec,
    BatchInputSpec,
    BatchJobSpec,
    BatchOutputSpec,
    BatchPolicySpec,
    BatchProxySpec,
    BatchResampleSpec,
    audit_batch,
    run_batch,
)
from scientific_raw.calibration import load_manifest_json
from scientific_raw.color.icc import standard_profile
from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.metadata import CaptureMetadata, Geometry, SensorMetadata, SignalDescriptor
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
from scientific_raw.execution.backend import gpu_status
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe
from scientific_raw.workflows import develop_frame_service


def _default_recipe_parameters(**overrides: Any) -> dict[str, Any]:
    params: dict[str, Any] = {
        "mode": "strict",
        "wb_mode": "evaluator",
        "apply_hue_sat_map": False,
        "apply_look_table": False,
        "apply_tone_curve": False,
        "demosaicing": "bilinear",
        "demosaicing_params": {},
        "denoise_radius": 10,
        "denoise_strength": 0.3,
        "denoise_h": 0.8,
        "denoise_patch_size": 5,
        "denoise_source": "AUTO",
        "denoise_backend": "cpu",
        "denoise_sigma_r": 0.0,
        "denoise_sigma_g1": 0.0,
        "denoise_sigma_g2": 0.0,
        "denoise_sigma_b": 0.0,
        "denoise_signal_min": 0.0,
        "denoise_signal_max": 1.0,
        "lca_enabled": False,
        "lca_domain": "cfa",
        "exposure_ev": 0.0,
        "target_dtype": "float64",
        "output_format": "tiff",
        "color_space": "xyz_d50",
        "encoding": "float32",
        "jpeg_quality": 95,
        "export_report_json": True,
    }
    params.update(overrides)
    return params


def _make_synthetic_frame(
    *,
    shape: tuple[int, int] = (24, 32),
    source_sha256: str,
    make: str = "NIKON CORPORATION",
    model: str = "NIKON D90",
) -> RawFrame:
    h, w = shape
    cfa = np.full((h, w), 1000, dtype=np.uint16)
    cfa[0::2, 0::2] = 1200  # R
    cfa[1::2, 1::2] = 900  # B
    cfa[0, 0] = 4095  # saturated pixel
    desc = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(w, h)),
        dtype="uint16",
    )
    buf = ImageBuffer(data=cfa, descriptor=desc, applied_operations=("raw.decode@1.0.0",))
    sensor = SensorMetadata(
        camera_make=make,
        camera_model=model,
        cfa_pattern="RGGB",
        cfa_planes=("R", "G1", "G2", "B"),
        black_level_per_plane={"R": 100.0, "G1": 100.0, "G2": 100.0, "B": 100.0},
        white_level_per_plane={"R": 4095.0, "G1": 4095.0, "G2": 4095.0, "B": 4095.0},
    )
    capture = CaptureMetadata(
        iso=200.0,
        exposure_time_s=0.01,
        aperture_f_number=5.6,
        focal_length_mm=50.0,
        focal_length_35mm=75.0,
        lens_model="AF-S 50mm f/1.8G",
        timestamp_utc="2026-12-14T09:15:00+00:00",
    )
    return RawFrame(buffer=buf, sensor=sensor, capture=capture, source_sha256=source_sha256)


def test_develop_frame_single_decode_dual_output_and_exif(tmp_path: Path) -> None:
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    manifest, _ = load_manifest_json(fixture)
    source_sha = manifest["source_capture"]["sha256"]
    frame = _make_synthetic_frame(source_sha256=source_sha)

    master_path = tmp_path / "out" / "img_0001.tif"
    proxy_path = tmp_path / "out" / "proxies" / "img_0001.jpg"
    out_buf, report, _ = develop_frame_service(
        frame,
        "RGGB",
        output_path=master_path,
        manifest_path=fixture,
        demosaicing="bilinear",
        color_space="xyz_d50",
        encoding="float32",
        proxy_options={
            "enabled": True,
            "output_path": str(proxy_path),
            "resolution_mode": "match_1to1",
            "jpeg_quality": 85,
            "embed_basic_exif": True,
        },
        capture_metadata_sources={"iso": "rawpy_libraw", "lens_model": "tiff_exif"},
    )

    assert master_path.is_file()
    assert proxy_path.is_file()
    assert out_buf.data.shape == (24, 32, 3)

    with Image.open(proxy_path) as im:
        assert im.size == (32, 24)
        exif = im.getexif()
        assert exif[271] == "NIKON CORPORATION"
        assert exif[272] == "NIKON D90"
        sub = exif.get_ifd(0x8769)
        assert sub[34855] == 200
        assert abs(float(sub[33434]) - 0.01) < 1e-6
        assert abs(float(sub[33437]) - 5.6) < 1e-3
        assert abs(float(sub[37386]) - 50.0) < 1e-3
        assert sub[42036] == "AF-S 50mm f/1.8G"
        assert sub[36867] == "2026:12:14 09:15:00"

    assert report.capture is not None
    assert report.capture["camera_model"] == "NIKON D90"
    assert report.radiometry is not None
    assert report.radiometry["is_radiometrically_linear"] is True
    assert report.radiometry["raw_saturated_fraction"] == pytest.approx(1.0 / (24 * 32))
    assert report.radiometry["ev100"] is not None
    assert report.artifacts is not None
    assert report.artifacts["master"]["relative_path"] == "img_0001.tif"
    assert report.artifacts["proxy"]["relative_path"] == "proxies/img_0001.jpg"
    assert report.artifacts["proxy"]["coordinate_mapping"] == "pixel_exact_1to1"
    assert report.artifacts["proxy"]["scale_factor"] == 1.0
    # Both files declare their space with an embedded ICC profile.
    for role, space, transfer, path in (
        ("master", "xyz_d50", "linear", master_path),
        ("proxy", "srgb", "trc", proxy_path),
    ):
        expected = standard_profile(space, transfer)
        assert report.artifacts[role]["icc_profile"] == expected.describe()
        if path.suffix == ".tif":
            with tifffile.TiffFile(path) as tif:
                assert bytes(tif.pages[0].tags[34675].value) == expected.data
        else:
            with Image.open(path) as image:
                assert image.info["icc_profile"] == expected.data
    assert report.proxy_steps is not None
    assert [(s.step_id, s.operator_id) for s in report.proxy_steps] == [
        ("proxy_srgb", "color.xyz_to_working_rgb"),
        ("proxy_export", "export.jpeg"),
    ]
    assert report.proxy_steps[0].resolved_params["color_space"] == "srgb"
    assert report.proxy_steps[1].resolved_params["quality"] == 85


@pytest.mark.parametrize(
    "backend",
    [
        "cpu",
        pytest.param(
            "gpu", marks=pytest.mark.skipif(not gpu_status()["available"], reason="no CUDA GPU")
        ),
    ],
)
def test_batch_audit_and_run_end_to_end_with_transfer_and_collisions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, backend: str
) -> None:
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    manifest_bytes = fixture.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    source_sha = manifest["source_capture"]["sha256"]

    input_dir = tmp_path / "raws"
    input_dir.mkdir()
    raw_src = input_dir / "01_source.nef"
    raw_same_cam = input_dir / "02_same_cam.nef"
    raw_other_cam = input_dir / "03_other_cam.nef"
    raw_src.write_bytes(b"SRC")
    raw_same_cam.write_bytes(b"SAME_CAM")
    raw_other_cam.write_bytes(b"OTHER_CAM")

    sha_same = hashlib.sha256(b"SAME_CAM").hexdigest()
    sha_other = hashlib.sha256(b"OTHER_CAM").hexdigest()

    frames_by_path = {
        raw_src: _make_synthetic_frame(source_sha256=source_sha),
        raw_same_cam: _make_synthetic_frame(source_sha256=sha_same),
        raw_other_cam: _make_synthetic_frame(source_sha256=sha_other, make="OTHER", model="X1"),
    }

    def fake_inspect(path: Path) -> RawInspectionReport:
        fr = frames_by_path[Path(path)]
        return RawInspectionReport(
            file_name=Path(path).name,
            file_sha256=fr.source_sha256 or "",
            capture=fr.capture,
            capture_metadata_sources={"iso": "rawpy_libraw"},
            camera_make=fr.sensor.camera_make,
            camera_model=fr.sensor.camera_model,
            rawpy_version="0.28.0",
            libraw_version="0.21.0",
            raw_type="bayer",
            layout=Layout.BAYER,
            color_desc="RGBG",
            num_colors=3,
            cfa_pattern_visible=(("R", "G1"), ("G2", "B")),
            cfa_pattern_string="RGGB",
            geometry=fr.buffer.descriptor.geometry,
            black_level_per_plane=fr.sensor.black_level_per_plane,
            white_level_per_plane=fr.sensor.white_level_per_plane,
            camera_whitebalance=(2.0, 1.0, 1.5, 1.0),
        )

    class FakeDecoder:
        def decode(self, path: Path, **_kwargs: object) -> RawFrame:
            return frames_by_path[Path(path)]

    monkeypatch.setattr("scientific_raw.batch.runner.inspect_raw_service", fake_inspect)
    monkeypatch.setattr("scientific_raw.workflows.pipeline.inspect_raw_service", fake_inspect)
    monkeypatch.setattr("scientific_raw.workflows.pipeline.RawPyDecoder", FakeDecoder)

    recipe_path = tmp_path / "test.recipe"
    adjustments = {
        "neutral": None,
        "tone_nodes": None,
        "exposure_gain": None,
        "wb_evidence": None,
        "tone_evidence": None,
    }
    dtype = "float32" if backend == "gpu" else "float64"
    recipe = create_recipe(
        manifest_bytes, _default_recipe_parameters(target_dtype=dtype), adjustments
    )
    write_recipe(recipe_path, recipe)

    out_dir = tmp_path / "batch_out"

    # 1. Without accept_capture_deviations, non-source captures need authorization
    spec_no_auth = BatchJobSpec(
        recipe_path=recipe_path,
        input=BatchInputSpec(directory=input_dir),
        output=BatchOutputSpec(directory=out_dir, format="tiff", color_space="xyz_d50"),
        policy=BatchPolicySpec(
            accept_capture_deviations=False, on_mismatch="authorize_same_camera"
        ),
    )
    audit1 = audit_batch(spec_no_auth)
    assert audit1.total_files == 3
    assert audit1.process_count == 1
    assert audit1.requires_authorization_count == 1
    assert audit1.skip_count == 1

    # 2. With accept_capture_deviations=True + authorize_same_camera + proxy max_edge
    spec = BatchJobSpec(
        recipe_path=recipe_path,
        input=BatchInputSpec(directory=input_dir),
        output=BatchOutputSpec(
            directory=out_dir,
            format="tiff",
            color_space="xyz_d50",
            encoding="float32",
            collision_policy="suffix",
        ),
        resample=BatchResampleSpec(enabled=False),
        proxy=BatchProxySpec(
            enabled=True,
            resolution_mode="max_edge",
            max_edge=16,
            jpeg_quality=80,
        ),
        policy=BatchPolicySpec(
            accept_capture_deviations=True,
            on_mismatch="authorize_same_camera",
        ),
        execution=BatchExecutionSpec(backend=backend),
    )
    audit2 = audit_batch(spec)
    assert audit2.process_count == 2
    assert audit2.skip_count == 1
    assert audit2.can_run is True

    progress_events: list[str] = []
    manifest_res = run_batch(
        spec,
        on_progress=lambda snap: progress_events.append(
            f"{snap.status}:{snap.completed}/{snap.total}"
        ),
    )
    assert manifest_res.status == "completed"
    assert manifest_res.counts == {
        "total": 3,
        "completed": 3,
        "succeeded": 2,
        "skipped": 1,
        "failed": 0,
    }
    assert (out_dir / "batch_manifest.json").is_file()
    assert (out_dir / "01_source.tif").is_file()
    assert (out_dir / "01_source.json").is_file()
    assert (out_dir / "proxies" / "01_source.jpg").is_file()
    assert (out_dir / "02_same_cam.tif").is_file()
    assert (out_dir / "02_same_cam.json").is_file()
    assert (out_dir / "proxies" / "02_same_cam.jpg").is_file()
    assert progress_events[-1] == "completed:3/3"

    sidecar = json.loads((out_dir / "02_same_cam.json").read_text(encoding="utf-8"))
    assert sidecar["artifacts"]["master"]["relative_path"] == "02_same_cam.tif"
    assert sidecar["artifacts"]["proxy"]["relative_path"] == "proxies/02_same_cam.jpg"
    assert sidecar["artifacts"]["proxy"]["dimensions"] == [16, 12]
    assert sidecar["artifacts"]["proxy"]["coordinate_mapping"] == "scaled"
    assert sidecar["recipe_transfer"]["accepted_deviations"] is True
    used = {step["diagnostics"].get("backend") for step in sidecar["steps"]}
    assert ("gpu" in used) is (backend == "gpu")
    assert [step["operator_id"] for step in sidecar["proxy_steps"]] == [
        "transform.downsample",
        "color.xyz_to_working_rgb",
        "export.jpeg",
    ]
    assert tuple(sidecar["proxy_steps"][0]["shape"]) == (12, 16, 3)

    # 3. Run again with collision_policy="suffix" -> writes _1 suffixed outputs
    manifest_res_2 = run_batch(spec)
    assert manifest_res_2.counts["succeeded"] == 2
    assert (out_dir / "01_source_1.tif").is_file()
    assert (out_dir / "01_source_1.json").is_file()
    assert (out_dir / "proxies" / "01_source_1.jpg").is_file()

    # 4. Cancellation stops before processing all items
    tok = CancellationToken()
    tok.cancel()
    cancelled_manifest = run_batch(spec, cancel_token=tok)
    assert cancelled_manifest.status == "cancelled"
