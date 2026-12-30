"""Tests for M0-1: atomic TIFF/JPEG/report exports and batch skip completeness."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from PIL import Image

from scientific_raw.batch import (
    BatchInputSpec,
    BatchJobSpec,
    BatchOutputSpec,
    BatchPolicySpec,
    BatchProxySpec,
    run_batch,
)
from scientific_raw.core.atomic_io import atomic_write_text
from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.metadata import CaptureMetadata, Geometry, SensorMetadata, SignalDescriptor
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
from scientific_raw.export.jpeg import export_derived_jpeg
from scientific_raw.export.tiff import export_scientific_tiff
from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe


def _rgb_buffer() -> ImageBuffer:
    data = np.linspace(0.0, 1.0, 8 * 8 * 3, dtype=np.float32).reshape(8, 8, 3)
    desc = SignalDescriptor(
        domain=Domain.WORKING_LINEAR_RGB,
        layout=Layout.RGB,
        channels=("R", "G", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.D50_ADAPTED,
        coordinate_system=CoordinateSystem.RECONSTRUCTED,
        geometry=Geometry(visible_size=(8, 8)),
        dtype="float32",
    )
    return ImageBuffer(data=data, descriptor=desc)


def _leftover_temps(directory: Path) -> list[Path]:
    return [p for p in directory.iterdir() if p.name.startswith(".") and p.name.endswith(".tmp")]


def test_export_scientific_tiff_is_atomic_on_write_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    buf = _rgb_buffer()
    out_new = tmp_path / "new_master.tif"

    def broken_imwrite(path: str, *_args: Any, **_kwargs: Any) -> None:
        Path(path).write_bytes(b"TRUNCATED_TIFF")
        raise OSError("Simulated disk full")

    monkeypatch.setattr(tifffile, "imwrite", broken_imwrite)
    with pytest.raises(OSError, match="Simulated disk full"):
        export_scientific_tiff(buf, out_new, encoding="float32")

    assert not out_new.exists()
    assert _leftover_temps(tmp_path) == []

    # Existing valid file must stay intact when overwrite fails mid-write.
    out_existing = tmp_path / "existing.tif"
    out_existing.write_bytes(b"ORIGINAL_VALID_BYTES")
    with pytest.raises(OSError, match="Simulated disk full"):
        export_scientific_tiff(buf, out_existing, encoding="float32")

    assert out_existing.read_bytes() == b"ORIGINAL_VALID_BYTES"
    assert _leftover_temps(tmp_path) == []


def test_export_derived_jpeg_is_atomic_on_write_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    buf = _rgb_buffer()
    out_new = tmp_path / "new_proxy.jpg"

    def broken_save(_self: Image.Image, fp: str, **_kwargs: Any) -> None:
        Path(fp).write_bytes(b"TRUNCATED_JPEG")
        raise OSError("Simulated JPEG write failure")

    monkeypatch.setattr(Image.Image, "save", broken_save)
    with pytest.raises(OSError, match="Simulated JPEG write failure"):
        export_derived_jpeg(buf, out_new, quality=90)

    assert not out_new.exists()
    assert _leftover_temps(tmp_path) == []

    out_existing = tmp_path / "existing.jpg"
    out_existing.write_bytes(b"ORIGINAL_JPEG_BYTES")
    with pytest.raises(OSError, match="Simulated JPEG write failure"):
        export_derived_jpeg(buf, out_existing, quality=90)

    assert out_existing.read_bytes() == b"ORIGINAL_JPEG_BYTES"
    assert _leftover_temps(tmp_path) == []


def test_atomic_write_text_preserves_existing_on_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = tmp_path / "sample.report.json"
    target.write_text('{"valid": true}\n', encoding="utf-8")

    def broken_replace(_src: Any, _dst: Any) -> None:
        raise OSError("Simulated replace failure")

    monkeypatch.setattr("scientific_raw.core.atomic_io.os.replace", broken_replace)
    with pytest.raises(OSError, match="Simulated replace failure"):
        atomic_write_text(target, '{"corrupt": ')

    assert target.read_text(encoding="utf-8") == '{"valid": true}\n'
    assert _leftover_temps(tmp_path) == []


def test_batch_skip_regenerates_incomplete_outputs_and_skips_complete(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    manifest_bytes = fixture.read_bytes()
    source_sha = json.loads(manifest_bytes.decode("utf-8"))["source_capture"]["sha256"]

    in_dir = tmp_path / "raws"
    in_dir.mkdir()
    raw1 = in_dir / "shot_01.nef"
    raw1.write_bytes(b"RAW1")

    cfa = np.full((16, 24), 1000, dtype=np.uint16)
    desc = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(24, 16)),
        dtype="uint16",
    )
    frame = RawFrame(
        buffer=ImageBuffer(data=cfa, descriptor=desc, applied_operations=("raw.decode@1.0.0",)),
        sensor=SensorMetadata(
            camera_make="NIKON CORPORATION",
            camera_model="NIKON D90",
            cfa_pattern="RGGB",
            cfa_planes=("R", "G1", "G2", "B"),
            black_level_per_plane={"R": 100.0, "G1": 100.0, "G2": 100.0, "B": 100.0},
            white_level_per_plane={"R": 4095.0, "G1": 4095.0, "G2": 4095.0, "B": 4095.0},
        ),
        capture=CaptureMetadata(iso=200.0, exposure_time_s=0.01, aperture_f_number=5.6),
        source_sha256=source_sha,
    )

    def fake_inspect(path: Path) -> RawInspectionReport:
        return RawInspectionReport(
            file_name=Path(path).name,
            file_sha256=source_sha,
            capture=frame.capture,
            capture_metadata_sources={"iso": "rawpy_libraw"},
            camera_make=frame.sensor.camera_make,
            camera_model=frame.sensor.camera_model,
            rawpy_version="0.28.0",
            libraw_version="0.21.0",
            raw_type="bayer",
            layout=Layout.BAYER,
            color_desc="RGBG",
            num_colors=3,
            cfa_pattern_visible=(("R", "G1"), ("G2", "B")),
            cfa_pattern_string="RGGB",
            geometry=frame.buffer.descriptor.geometry,
            black_level_per_plane=frame.sensor.black_level_per_plane,
            white_level_per_plane=frame.sensor.white_level_per_plane,
            camera_whitebalance=(2.0, 1.0, 1.5, 1.0),
        )

    class FakeDecoder:
        def decode(self, _path: Path, **_kwargs: object) -> RawFrame:
            return frame

    monkeypatch.setattr("scientific_raw.batch.runner.inspect_raw_service", fake_inspect)
    monkeypatch.setattr("scientific_raw.workflows.pipeline.inspect_raw_service", fake_inspect)
    monkeypatch.setattr("scientific_raw.workflows.pipeline.RawPyDecoder", FakeDecoder)

    recipe_path = tmp_path / "batch.recipe"
    params = {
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
    recipe = create_recipe(
        manifest_bytes,
        params,
        {
            "neutral": None,
            "tone_nodes": None,
            "exposure_gain": None,
            "wb_evidence": None,
            "tone_evidence": None,
        },
    )
    write_recipe(recipe_path, recipe)

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    # Orphan/truncated TIFF without committed sidecar JSON must NOT be skipped.
    orphan_tif = out_dir / "shot_01.tif"
    orphan_tif.write_bytes(b"TRUNCATED_ORPHAN")

    spec = BatchJobSpec(
        recipe_path=recipe_path,
        input=BatchInputSpec(directory=in_dir),
        output=BatchOutputSpec(
            directory=out_dir,
            format="tiff",
            color_space="xyz_d50",
            encoding="float32",
            collision_policy="skip",
        ),
        proxy=BatchProxySpec(enabled=True, resolution_mode="match_1to1"),
        policy=BatchPolicySpec(accept_capture_deviations=True, on_mismatch="authorize_same_camera"),
    )

    res1 = run_batch(spec)
    assert res1.counts["succeeded"] == 1
    assert res1.counts["skipped"] == 0
    assert (out_dir / "shot_01.json").is_file()
    assert (out_dir / "proxies" / "shot_01.jpg").is_file()
    arr = tifffile.imread(str(orphan_tif))
    assert arr.shape == (16, 24, 3)

    # Missing proxy when proxy is enabled must also trigger regeneration under skip.
    (out_dir / "proxies" / "shot_01.jpg").unlink()
    res2 = run_batch(spec)
    assert res2.counts["succeeded"] == 1
    assert (out_dir / "proxies" / "shot_01.jpg").is_file()

    # When master, proxy, and JSON sidecar all exist, skip avoids reprocessing.
    res3 = run_batch(spec)
    assert res3.counts["succeeded"] == 0
    assert res3.counts["skipped"] == 1
    assert res3.entries[0].warnings == ("OUTPUT_COLLISION_SKIPPED",)
