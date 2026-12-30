"""Unit tests for H11 MemoryBudget, CancellationToken, tile scheduler, and BigTIFF."""

from pathlib import Path

import numpy as np
import pytest
import tifffile

from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    ErrorCode,
    ImageBuffer,
    Layout,
    ScientificRawError,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.execution import (
    CancellationToken,
    compute_bayer_tiles,
    execute_tiled_bayer_to_rgb,
)
from scientific_raw.export import export_scientific_tiff
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, demosaic_malvar2004


def test_tile_scheduler_rejects_odd_tile_or_odd_halo() -> None:
    with pytest.raises(ScientificRawError) as exc_tile:
        compute_bayer_tiles(100, 100, tile_size=(63, 64), halo=4)
    assert exc_tile.value.code == ErrorCode.INVALID_PARAMETER

    with pytest.raises(ScientificRawError) as exc_halo:
        compute_bayer_tiles(100, 100, tile_size=(64, 64), halo=3)
    assert exc_halo.value.code == ErrorCode.INVALID_PARAMETER


def test_cancellation_token_stops_execution_and_cleans_temp(tmp_path: Path) -> None:
    pattern = BAYER_PATTERNS["GBRG"]
    cfa = np.full((64, 64), 0.3, dtype=np.float64)
    token = CancellationToken()
    mmap_path = tmp_path / "cancelled.mmap"

    call_count = 0

    def _demosaic_and_cancel(sub: np.ndarray) -> np.ndarray:
        nonlocal call_count
        call_count += 1
        if call_count == 2:
            token.cancel()
        return demosaic_malvar2004(sub, pattern)

    with pytest.raises(ScientificRawError) as exc_cancel:
        execute_tiled_bayer_to_rgb(
            cfa,
            _demosaic_and_cancel,
            tile_size=(32, 32),
            halo=4,
            cancel_token=token,
            memmap_output_path=mmap_path,
        )
    assert exc_cancel.value.code == ErrorCode.CANCELLED
    assert not mmap_path.exists()


def test_export_scientific_tiff_bigtiff_flag(tmp_path: Path) -> None:
    arr = np.ones((8, 8, 3), dtype=np.float32) * 0.25
    buf = ImageBuffer(
        data=arr,
        descriptor=SignalDescriptor(
            domain=Domain.XYZ_D50,
            layout=Layout.XYZ,
            channels=("X", "Y", "Z"),
            unit="dimensionless",
            encoding="linear",
            white_balance_state=WhiteBalanceState.D50_ADAPTED,
            coordinate_system=CoordinateSystem.RECONSTRUCTED,
            dtype="float32",
        ),
    )
    out_path = tmp_path / "explicit_bigtiff.tiff"
    meta = export_scientific_tiff(buf, out_path, encoding="float32", bigtiff=True)
    assert meta["bigtiff"] is True
    with tifffile.TiffFile(str(out_path)) as tf:
        assert tf.is_bigtiff is True


def _make_synthetic_cfa_frame(shape: tuple[int, int] = (64, 64)):
    from scientific_raw.core.buffers import RawFrame
    from scientific_raw.core.metadata import Geometry, SensorMetadata

    h, w = shape
    cfa = np.full((h, w), 1000.0, dtype=np.float64)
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
        black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
        white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 3827.0),
    )
    return RawFrame(
        buffer=ImageBuffer(data=cfa, descriptor=desc),
        sensor=sensor,
        source_sha256="acd70bbbabd0b109c03e01603058969f164ae962196af606d1867ce66dcb8053",
    )


def test_develop_frame_checks_budget_before_demosaic_and_nlm(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scientific_raw.execution.memory_budget import MemoryBudget
    from scientific_raw.reconstruction.demosaicing import operators as demosaic_ops
    from scientific_raw.workflows import pipeline as pipeline_mod
    from scientific_raw.workflows.pipeline import develop_frame_service

    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    frame = _make_synthetic_cfa_frame((64, 64))
    called = False

    def spy_tiled(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("_demosaic_tiled should not run when MemoryBudget is exceeded")

    monkeypatch.setattr(demosaic_ops, "_demosaic_tiled", spy_tiled)
    monkeypatch.setattr(pipeline_mod, "_MALVAR_MEMMAP_PIXEL_THRESHOLD", 100)

    scratch = tmp_path / "scratch"
    out = tmp_path / "over_demosaic.tif"
    with pytest.raises(ScientificRawError) as exc_demosaic:
        develop_frame_service(
            frame,
            "GBRG",
            output_path=out,
            scratch_directory=scratch,
            manifest_path=fixture,
            demosaicing="malvar2004",
            memory_budget=MemoryBudget(max_ram_bytes=64 * 1024),
        )
    assert exc_demosaic.value.code == ErrorCode.INSUFFICIENT_MEMORY
    assert not called
    assert not out.exists()
    assert not scratch.exists() or list(scratch.rglob("*.mmap")) == []


def test_develop_frame_rejects_oversized_nlm_before_running(tmp_path: Path) -> None:
    from scientific_raw.execution.memory_budget import MemoryBudget
    from scientific_raw.workflows.pipeline import develop_frame_service

    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    frame = _make_synthetic_cfa_frame((64, 64))
    manual_noise = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.0004, "usable_range": [0.01, 0.9]} for p in ("R", "G1", "G2", "B")
        },
    }
    tight_budget = MemoryBudget(max_ram_bytes=300_000)

    # Without NLM, 64x64 float64 peak (~229 KB) fits inside 300 KB.
    out_ok = tmp_path / "ok_no_nlm.tif"
    develop_frame_service(
        frame,
        "GBRG",
        output_path=out_ok,
        manifest_path=fixture,
        demosaicing="bilinear",
        memory_budget=tight_budget,
        keep_output_buffer=False,
    )
    assert out_ok.is_file()

    # Enabling full-frame NLM raises estimated peak above 300 KB (~688 KB) and fails upfront.
    out_nlm = tmp_path / "over_nlm.tif"
    with pytest.raises(ScientificRawError) as exc_nlm:
        develop_frame_service(
            frame,
            "GBRG",
            output_path=out_nlm,
            manifest_path=fixture,
            demosaicing="bilinear",
            mode="standard",
            noise_options={
                "enabled": True,
                "authorized": True,
                "source": "MANUAL",
                "manual_model": manual_noise,
                "strength": 0.5,
            },
            memory_budget=tight_budget,
        )
    assert exc_nlm.value.code == ErrorCode.INSUFFICIENT_MEMORY
    assert not out_nlm.exists()


def test_develop_frame_malvar_memmap_fits_tighter_budget_than_in_memory_bilinear(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scientific_raw.execution.memory_budget import MemoryBudget
    from scientific_raw.workflows import pipeline as pipeline_mod
    from scientific_raw.workflows.pipeline import develop_frame_service

    # 2048x2048 float32 without DCP: CFA=16 MB, RGB=48 MB (in-memory total ~64 MB vs memmap ~26 MB).
    frame = _make_synthetic_cfa_frame((2048, 2048))
    monkeypatch.setattr(pipeline_mod, "_MALVAR_MEMMAP_PIXEL_THRESHOLD", 1_000_000)
    budget = MemoryBudget(max_ram_bytes=45 * 1024 * 1024)

    out_bilin = tmp_path / "bilin.tif"
    with pytest.raises(ScientificRawError) as exc_bilin:
        develop_frame_service(
            frame,
            "GBRG",
            output_path=out_bilin,
            manifest_path=None,
            demosaicing="bilinear",
            target_dtype="float32",
            memory_budget=budget,
            keep_output_buffer=False,
        )
    assert exc_bilin.value.code == ErrorCode.INSUFFICIENT_MEMORY

    out_malvar = tmp_path / "malvar.tif"
    _, report, _ = develop_frame_service(
        frame,
        "GBRG",
        output_path=out_malvar,
        scratch_directory=tmp_path / "scratch",
        manifest_path=None,
        demosaicing="malvar2004",
        target_dtype="float32",
        memory_budget=budget,
        keep_output_buffer=False,
    )
    assert report.status == "success"
    assert out_malvar.is_file()


def test_batch_runner_forwards_memory_budget_mb_per_concurrent_worker(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tests.unit.test_batch_cli_and_mcp import _setup_synthetic_batch

    from scientific_raw.batch import BatchJobSpec, run_batch
    from scientific_raw.execution.memory_budget import MemoryBudget

    recipe_path, in_dir, out_dir = _setup_synthetic_batch(monkeypatch, tmp_path)
    seen_budgets: list[MemoryBudget | None] = []
    orig_develop = __import__(
        "scientific_raw.workflows.pipeline", fromlist=["develop_raw_service"]
    )
    orig_fn = orig_develop.develop_raw_service

    def spy_develop_raw(*args, **kwargs):
        seen_budgets.append(kwargs.get("memory_budget"))
        return orig_fn(*args, **kwargs)

    monkeypatch.setattr("scientific_raw.batch.runner.develop_raw_service", spy_develop_raw)

    spec = BatchJobSpec.model_validate(
        {
            "recipe_path": recipe_path,
            "input": {"directory": in_dir},
            "output": {"directory": out_dir, "format": "tiff", "color_space": "xyz_d50"},
            "policy": {"accept_capture_deviations": True, "on_mismatch": "authorize_same_camera"},
            "execution": {"max_workers": 2, "memory_budget_mb": 128},
        }
    )
    manifest = run_batch(spec)
    assert manifest.counts["succeeded"] == 2
    assert len(seen_budgets) == 2
    assert all(b is not None and b.max_ram_bytes == 64 * 1024 * 1024 for b in seen_budgets)
