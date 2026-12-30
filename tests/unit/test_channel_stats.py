"""Unit tests for memory-bounded streaming channel statistics (M1-5)."""

from __future__ import annotations

import math
import tracemalloc
from pathlib import Path

import numpy as np
import pytest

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
from scientific_raw.execution.cancellation import CancellationToken, active_cancellation_token
from scientific_raw.execution.memory_budget import MemoryBudget
from scientific_raw.workflows import statistics as statistics_mod
from scientific_raw.workflows.statistics import _compute_channel_stats


def _make_buf(
    data: np.ndarray,
    *,
    channels: tuple[str, ...] = ("R", "G", "B"),
    allow_non_finite: bool = False,
) -> ImageBuffer:
    init_data = np.zeros_like(data) if allow_non_finite else data
    buf = ImageBuffer(
        data=init_data,
        descriptor=SignalDescriptor(
            domain=Domain.WORKING_LINEAR_RGB,
            layout=Layout.RGB,
            channels=channels,
            unit="dimensionless",
            encoding="linear",
            white_balance_state=WhiteBalanceState.CAMERA_NEUTRAL_APPLIED,
            coordinate_system=CoordinateSystem.RECONSTRUCTED,
            dtype=str(data.dtype),
        ),
    )
    if allow_non_finite:
        buf.data[...] = data
    return buf


def _reference_stats(data: np.ndarray, channels: tuple[str, ...] = ("R", "G", "B")):
    arr = np.asarray(data, dtype=np.float64)
    out = {}
    for idx, name in enumerate(channels):
        ch = arr[:, :, idx]
        finite = ch[np.isfinite(ch)]
        if finite.size == 0:
            continue
        p01, p99 = np.percentile(finite, [1.0, 99.0])
        out[name] = {
            "min": float(np.min(finite)),
            "max": float(np.max(finite)),
            "p01": float(p01),
            "p99": float(p99),
        }
    return out or None


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_channel_stats_matches_reference_under_histogram_narrowing(
    monkeypatch: pytest.MonkeyPatch, dtype: type[np.floating]
) -> None:
    rng = np.random.default_rng(42)
    arr = rng.normal(0.5, 0.25, size=(160, 120, 3)).astype(dtype)
    # Inject NaNs, infinities, and extreme outliers in distinct channels
    arr[0, 0, 0] = np.nan
    arr[1, 1, 0] = np.inf
    arr[2, 2, 0] = -np.inf
    arr[3, 3, 1] = -1e30 if dtype is np.float32 else -1e307
    arr[4, 4, 1] = 1e30 if dtype is np.float32 else 1e307
    # Make channel 2 constant
    arr[:, :, 2] = 0.375

    # Force multi-pass histogram narrowing even on small test matrix
    monkeypatch.setattr(statistics_mod, "_STATS_EXACT_COLLECT_LIMIT", 128)
    monkeypatch.setattr(statistics_mod, "_STATS_CHUNK_TARGET_ELEMS", 4096)

    stats = _compute_channel_stats(_make_buf(arr, allow_non_finite=True))
    ref = _reference_stats(arr)
    assert stats is not None and ref is not None
    assert set(stats.keys()) == set(ref.keys())
    for ch in ref:
        for metric in ("min", "max", "p01", "p99"):
            assert stats[ch][metric] == pytest.approx(ref[ch][metric], rel=1e-12, abs=1e-12)


def test_channel_stats_handles_heavy_ties_and_adjacent_ulp_floats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a0 = 0.5
    a1 = math.nextafter(a0, math.inf)
    arr = np.full((120, 100, 3), a0, dtype=np.float64)
    # 50% a0, 50% a1 in ch0; all 0.0 except one hot outlier in ch1; all NaN in ch2
    arr[60:, :, 0] = a1
    arr[:, :, 1] = 0.0
    arr[0, 0, 1] = 100.0
    arr[:, :, 2] = np.nan

    monkeypatch.setattr(statistics_mod, "_STATS_EXACT_COLLECT_LIMIT", 64)
    monkeypatch.setattr(statistics_mod, "_STATS_CHUNK_TARGET_ELEMS", 2048)

    stats = _compute_channel_stats(_make_buf(arr, allow_non_finite=True))
    ref = _reference_stats(arr)
    assert stats is not None and ref is not None
    assert list(stats.keys()) == ["R", "G"]
    for ch in ("R", "G"):
        for metric in ("min", "max", "p01", "p99"):
            assert stats[ch][metric] == pytest.approx(ref[ch][metric], rel=0.0, abs=0.0)


def test_channel_stats_all_non_finite_or_empty_returns_none() -> None:
    arr_nan = np.full((16, 16, 3), np.nan, dtype=np.float32)
    assert _compute_channel_stats(_make_buf(arr_nan, allow_non_finite=True)) is None
    arr_empty = np.empty((0, 16, 3), dtype=np.float32)
    assert _compute_channel_stats(_make_buf(arr_empty)) is None


def test_channel_stats_wide_single_row_slices_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rng = np.random.default_rng(7)
    arr = rng.uniform(-0.2, 1.5, size=(1, 10_000, 3)).astype(np.float32)
    monkeypatch.setattr(statistics_mod, "_STATS_EXACT_COLLECT_LIMIT", 256)
    monkeypatch.setattr(statistics_mod, "_STATS_CHUNK_TARGET_ELEMS", 1024)

    stats = _compute_channel_stats(_make_buf(arr))
    ref = _reference_stats(arr)
    assert stats is not None and ref is not None
    for ch in ("R", "G", "B"):
        for metric in ("min", "max", "p01", "p99"):
            assert stats[ch][metric] == pytest.approx(ref[ch][metric], rel=1e-12, abs=1e-12)


def test_channel_stats_float32_memmap_avoids_full_float64_copy(tmp_path: Path) -> None:
    mm_path = tmp_path / "stats_large.mmap"
    shape = (1500, 1500, 3)  # 6.75M elems (~27 MB float32, ~54 MB if converted to float64)
    mm = np.memmap(mm_path, mode="w+", dtype=np.float32, shape=shape)
    try:
        rng = np.random.default_rng(123)
        for r0 in range(0, shape[0], 250):
            r1 = min(shape[0], r0 + 250)
            mm[r0:r1] = rng.uniform(0.0, 1.0, size=(r1 - r0, shape[1], 3)).astype(np.float32)
        mm.flush()

        ro_mm = np.memmap(mm_path, mode="r", dtype=np.float32, shape=shape)
        try:
            tracemalloc.start()
            try:
                stats = _compute_channel_stats(
                    _make_buf(ro_mm),
                    memory_budget=MemoryBudget(max_ram_bytes=16 * 1024 * 1024),
                )
                _, peak_bytes = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
        finally:
            if ro_mm._mmap is not None:
                ro_mm._mmap.close()
    finally:
        if mm._mmap is not None:
            mm._mmap.close()

    assert stats is not None
    # A full float64 copy of (1500, 1500, 3) alone is 54 MB; streaming peak stays tiny (< 16 MB).
    assert peak_bytes < 16 * 1024 * 1024
    for ch in ("R", "G", "B"):
        s = stats[ch]
        assert 0.0 <= s["min"] <= s["p01"] <= s["p99"] <= s["max"] <= 1.0
        assert s["p01"] == pytest.approx(0.01, abs=0.003)
        assert s["p99"] == pytest.approx(0.99, abs=0.003)


def test_channel_stats_rejects_insufficient_memory_budget() -> None:
    arr = np.zeros((32, 32, 3), dtype=np.float32)
    with pytest.raises(ScientificRawError) as exc:
        _compute_channel_stats(
            _make_buf(arr),
            memory_budget=MemoryBudget(max_ram_bytes=1024),
        )
    assert exc.value.code == ErrorCode.INSUFFICIENT_MEMORY


def test_channel_stats_honors_cancellation_token() -> None:
    arr = np.ones((64, 64, 3), dtype=np.float32)
    token = CancellationToken()
    token.cancel()
    with pytest.raises(ScientificRawError) as exc:
        with active_cancellation_token(token):
            _compute_channel_stats(_make_buf(arr))
    assert exc.value.code == ErrorCode.CANCELLED
