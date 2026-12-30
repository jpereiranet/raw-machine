"""Tests for M0-3: unique Malvar memmap paths, deterministic hash, and Windows handle cleanup."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile

from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.metadata import Geometry, SensorMetadata, SignalDescriptor
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer
from scientific_raw.reconstruction.demosaicing import operators as demosaic_ops
from scientific_raw.workflows import pipeline as pipeline_mod
from scientific_raw.workflows.pipeline import develop_frame_service


def _make_synthetic_frame(value_scale: float, *, shape: tuple[int, int] = (32, 32)) -> RawFrame:
    h, w = shape
    gt = np.zeros((h, w, 3), dtype=np.float64)
    gt[..., 0] = 0.25 * value_scale * 3827.0
    gt[..., 1] = 0.50 * value_scale * 3827.0
    gt[..., 2] = 0.75 * value_scale * 3827.0
    cfa = remosaic_rgb_to_bayer(gt, BAYER_PATTERNS["GBRG"])
    desc = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(w, h)),
        dtype="float64",
    )
    sensor = SensorMetadata(
        camera_make="NIKON CORPORATION",
        camera_model="NIKON D90",
        cfa_pattern="GBRG",
        cfa_planes=("R", "G1", "G2", "B"),
        black_level_per_plane={"R": 0.0, "G1": 0.0, "G2": 0.0, "B": 0.0},
        white_level_per_plane={"R": 3827.0, "G1": 3827.0, "G2": 3827.0, "B": 3827.0},
    )
    return RawFrame(
        buffer=ImageBuffer(data=cfa, descriptor=desc),
        sensor=sensor,
        source_sha256="acd70bbbabd0b109c03e01603058969f164ae962196af606d1867ce66dcb8053",
    )


def _leftover_mmaps(directory: Path) -> list[Path]:
    return list(directory.rglob("*.mmap"))


def test_parallel_same_stem_develop_uses_unique_mmaps_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    scratch_dir = tmp_path / "shared_scratch"
    out_a = tmp_path / "out_a" / "IMG_001.tif"
    out_b = tmp_path / "out_b" / "IMG_001.tif"
    frame_a = _make_synthetic_frame(0.4)
    frame_b = _make_synthetic_frame(0.8)

    # First capture deterministic recipe hash without memmap active for out_a.
    _, ref_report_a, _ = develop_frame_service(
        frame_a,
        "GBRG",
        output_path=out_a,
        manifest_path=fixture,
        demosaicing="malvar2004",
        target_dtype="float32",
        keep_output_buffer=False,
    )

    monkeypatch.setattr(pipeline_mod, "_MALVAR_MEMMAP_PIXEL_THRESHOLD", 100)
    orig_demosaic_tiled = demosaic_ops._demosaic_tiled
    observed_mmaps: dict[int, str] = {}
    barrier = threading.Barrier(2, timeout=10.0)
    lock = threading.Lock()

    def spy_demosaic_tiled(
        algorithm: Any,
        arr: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        target_dtype: str,
        memmap_path: str | None,
    ) -> tuple[np.ndarray, int]:
        assert memmap_path is not None
        with lock:
            observed_mmaps[threading.get_ident()] = memmap_path
        barrier.wait()
        return orig_demosaic_tiled(algorithm, arr, pattern, target_dtype, memmap_path)

    monkeypatch.setattr(demosaic_ops, "_demosaic_tiled", spy_demosaic_tiled)

    def _run(frame: RawFrame, out_path: Path) -> str:
        _, report, _ = develop_frame_service(
            frame,
            "GBRG",
            output_path=out_path,
            scratch_directory=scratch_dir,
            manifest_path=fixture,
            demosaicing="malvar2004",
            target_dtype="float32",
            keep_output_buffer=False,
        )
        return report.recipe_sha256

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_a = pool.submit(_run, frame_a, out_a)
        fut_b = pool.submit(_run, frame_b, out_b)
        hash_a = fut_a.result()
        fut_b.result()

    assert len(observed_mmaps) == 2
    assert len(set(observed_mmaps.values())) == 2
    assert hash_a == ref_report_a.recipe_sha256
    assert _leftover_mmaps(tmp_path) == []

    arr_a = tifffile.imread(str(out_a))
    arr_b = tifffile.imread(str(out_b))
    # Distinct captures must remain isolated (frame_b is 2x frame_a).
    np.testing.assert_allclose(arr_b[16, 16], arr_a[16, 16] * 2.0, atol=1e-5)


def test_memmap_cleaned_on_no_profile_and_downstream_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pipeline_mod, "_MALVAR_MEMMAP_PIXEL_THRESHOLD", 100)
    scratch_dir = tmp_path / "scratch"
    frame = _make_synthetic_frame(0.5)

    # Without profile, final output buffer comes straight from demosaic memmap.
    out_ok = tmp_path / "no_profile.tif"
    _, report, _ = develop_frame_service(
        frame,
        "GBRG",
        output_path=out_ok,
        scratch_directory=scratch_dir,
        color_source="none",
        demosaicing="malvar2004",
        target_dtype="float32",
        keep_output_buffer=False,
    )
    assert report.status == "success"
    assert out_ok.is_file()
    assert _leftover_mmaps(tmp_path) == []

    # Downstream failure during export must still close and unlink the memmap on Windows.
    def broken_imwrite(*_args: object, **_kwargs: object) -> None:
        raise OSError("Simulated export error")

    monkeypatch.setattr(tifffile, "imwrite", broken_imwrite)
    with pytest.raises(OSError, match="Simulated export error"):
        develop_frame_service(
            frame,
            "GBRG",
            output_path=tmp_path / "fail.tif",
            scratch_directory=scratch_dir,
            color_source="none",
            demosaicing="malvar2004",
            target_dtype="float32",
            keep_output_buffer=False,
        )
    assert _leftover_mmaps(tmp_path) == []
