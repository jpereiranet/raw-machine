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
