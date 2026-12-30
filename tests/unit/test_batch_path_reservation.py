"""Tests for M0-4: exclusive batch output path reservation across parallel workers."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from scientific_raw.batch import (
    BatchExecutionSpec,
    BatchInputSpec,
    BatchJobSpec,
    BatchOutputSpec,
    BatchPolicySpec,
    BatchProxySpec,
    audit_batch,
    run_batch,
)
from scientific_raw.batch.runner import _renamed_outputs
from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.metadata import CaptureMetadata, Geometry, SensorMetadata, SignalDescriptor
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe
from scientific_raw.workflows import pipeline as pipeline_mod


def _setup_same_stem_batch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    names: tuple[str, str] = ("IMG_0001.nef", "IMG_0001.dng"),
) -> tuple[Path, Path, Path]:
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    manifest_bytes = fixture.read_bytes()
    source_sha = json.loads(manifest_bytes.decode("utf-8"))["source_capture"]["sha256"]

    in_dir = tmp_path / "raws"
    in_dir.mkdir()
    raw1 = in_dir / names[0]
    raw2 = in_dir / names[1]
    raw1.write_bytes(b"RAW_ONE")
    raw2.write_bytes(b"RAW_TWO")

    def _frame(sha: str, val: int) -> RawFrame:
        cfa = np.full((16, 24), val, dtype=np.uint16)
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
        return RawFrame(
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
            source_sha256=sha,
        )

    frames = {
        raw1: _frame(source_sha, 1000),
        raw2: _frame(hashlib.sha256(b"RAW_TWO").hexdigest(), 1800),
    }

    def fake_inspect(path: Path) -> RawInspectionReport:
        fr = frames[Path(path)]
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
            return frames[Path(path)]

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
    return recipe_path, in_dir, tmp_path / "out"


def test_parallel_suffix_reserves_distinct_paths_before_disk_write(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    recipe_path, in_dir, out_dir = _setup_same_stem_batch(
        monkeypatch, tmp_path, names=("img_0001.nef", "IMG_0001.dng")
    )

    orig_develop = pipeline_mod.develop_raw_service
    barrier = threading.Barrier(2, timeout=10.0)

    def barrier_develop(*args: Any, **kwargs: Any) -> Any:
        # Both workers must resolve and reserve targets BEFORE either writes to disk.
        barrier.wait()
        return orig_develop(*args, **kwargs)

    monkeypatch.setattr("scientific_raw.batch.runner.develop_raw_service", barrier_develop)

    spec = BatchJobSpec(
        recipe_path=recipe_path,
        input=BatchInputSpec(directory=in_dir),
        output=BatchOutputSpec(
            directory=out_dir,
            format="tiff",
            color_space="xyz_d50",
            encoding="float32",
            collision_policy="suffix",
        ),
        proxy=BatchProxySpec(enabled=True, resolution_mode="match_1to1"),
        policy=BatchPolicySpec(accept_capture_deviations=True, on_mismatch="authorize_same_camera"),
        execution=BatchExecutionSpec(max_workers=2),
    )

    manifest = run_batch(spec)
    assert manifest.status == "completed"
    assert manifest.counts["succeeded"] == 2
    masters = {e.master_relative_path for e in manifest.entries}
    reports = {e.report_relative_path for e in manifest.entries}
    proxies = {e.proxy_relative_path for e in manifest.entries}
    assert len(masters) == 2
    assert len(reports) == 2
    assert len(proxies) == 2
    assert any(m is not None and m.endswith("_1.tif") for m in masters)
    for rel_master in masters:
        assert rel_master is not None
        assert (out_dir / rel_master).is_file()


@pytest.mark.parametrize("policy", ["skip", "overwrite"])
def test_captures_sharing_a_name_keep_their_own_outputs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, policy: str
) -> None:
    recipe_path, in_dir, out_dir = _setup_same_stem_batch(monkeypatch, tmp_path)

    spec = BatchJobSpec(
        recipe_path=recipe_path,
        input=BatchInputSpec(directory=in_dir),
        output=BatchOutputSpec(
            directory=out_dir,
            format="tiff",
            color_space="xyz_d50",
            encoding="float32",
            collision_policy=policy,
        ),
        proxy=BatchProxySpec(enabled=True, resolution_mode="match_1to1"),
        policy=BatchPolicySpec(accept_capture_deviations=True, on_mismatch="authorize_same_camera"),
        execution=BatchExecutionSpec(max_workers=2),
    )

    assert any("share a file name" in warning for warning in audit_batch(spec).warnings)
    manifest = run_batch(spec)
    assert manifest.status == "completed"
    assert manifest.counts["succeeded"] == 2
    expected = {"IMG_0001_dng", "IMG_0001_nef"}
    assert {e.master_relative_path for e in manifest.entries} == {f"{n}.tif" for n in expected}
    assert {e.report_relative_path for e in manifest.entries} == {f"{n}.json" for n in expected}
    assert {e.proxy_relative_path for e in manifest.entries} == {
        f"proxies/{n}.jpg" for n in expected
    }
    for entry in manifest.entries:
        assert any(w.startswith("OUTPUT_NAME_SHARED_RENAMED") for w in entry.warnings)

    # The names depend only on the files, so a second run finds its own outputs again.
    again = run_batch(spec)
    assert again.counts["skipped" if policy == "skip" else "succeeded"] == 2


def test_parallel_overwrite_never_shares_a_target(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    recipe_path, in_dir, out_dir = _setup_same_stem_batch(monkeypatch, tmp_path)
    orig_develop = pipeline_mod.develop_raw_service
    active_lock = threading.Lock()
    active_targets: dict[str, int] = {}
    max_overlap = 0

    def tracked_develop(*args: Any, **kwargs: Any) -> Any:
        nonlocal max_overlap
        key = str(Path(kwargs["output_path"]).resolve()).lower()
        with active_lock:
            active_targets[key] = active_targets.get(key, 0) + 1
            max_overlap = max(max_overlap, active_targets[key])
        try:
            return orig_develop(*args, **kwargs)
        finally:
            with active_lock:
                active_targets[key] -= 1

    monkeypatch.setattr("scientific_raw.batch.runner.develop_raw_service", tracked_develop)

    spec = BatchJobSpec(
        recipe_path=recipe_path,
        input=BatchInputSpec(directory=in_dir),
        output=BatchOutputSpec(
            directory=out_dir,
            format="tiff",
            color_space="xyz_d50",
            encoding="float32",
            collision_policy="overwrite",
        ),
        policy=BatchPolicySpec(accept_capture_deviations=True, on_mismatch="authorize_same_camera"),
        execution=BatchExecutionSpec(max_workers=2),
    )

    manifest = run_batch(spec)
    assert manifest.status == "completed"
    assert manifest.counts["succeeded"] == 2
    assert max_overlap == 1
    assert set(active_targets) == {
        str((out_dir / f"IMG_0001_{ext}.tif").resolve()).lower() for ext in ("dng", "nef")
    }


def test_renaming_never_takes_the_name_of_another_capture(tmp_path: Path) -> None:
    files = [tmp_path / name for name in ("a.dng", "a.nef", "a_dng.raf", "sub/a.dng")]
    spec = BatchJobSpec(
        recipe_path=tmp_path / "x.recipe",
        input=BatchInputSpec(directory=tmp_path),
        output=BatchOutputSpec(directory=tmp_path / "out", collision_policy="overwrite"),
    )
    renamed = _renamed_outputs(files, spec)
    assert sorted(renamed.values()) == ["a_dng_2", "a_nef"]
