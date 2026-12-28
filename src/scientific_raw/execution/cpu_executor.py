"""Tiled CPU executor with memmap support and resource monitoring (H11)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np

from scientific_raw.core.buffers import close_array_memmap
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.execution.memory_budget import (
    MemoryBudget,
    check_memory_budget,
    estimate_array_bytes,
)
from scientific_raw.execution.parallel import run_tiles
from scientific_raw.execution.resource_monitor import ExecutionMetrics, monitor_execution
from scientific_raw.execution.tile_scheduler import TileSpec, compute_bayer_tiles


def execute_tiled_bayer_to_rgb(
    cfa: np.ndarray,
    demosaic_fn: Callable[[np.ndarray], np.ndarray],
    *,
    tile_size: tuple[int, int] = (1024, 1024),
    halo: int = 8,
    dtype: str = "float64",
    budget: MemoryBudget | None = None,
    cancel_token: CancellationToken | None = None,
    memmap_output_path: Path | None = None,
    pixel_transform_fn: Callable[[np.ndarray], np.ndarray] | None = None,
) -> tuple[np.ndarray, ExecutionMetrics]:
    """Execute a Bayer->RGB function (and optional pixelwise color transform) over tiles.

    Supports in-memory arrays or disk-backed np.memmap output for 150-400 MP images,
    cooperative cancellation between tiles, and strict memory budget checks.
    """
    arr = np.asarray(cfa)
    if arr.ndim != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"execute_tiled_bayer_to_rgb expects 2D CFA array, got shape {arr.shape}",
        )
    if dtype not in ("float64", "float32"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported target dtype {dtype!r}",
        )

    h, w = arr.shape
    out_shape = (h, w, 3)

    if budget is not None:
        # In memmap mode, only one tile buffer needs to fit in RAM; otherwise full output must fit.
        if memmap_output_path is None:
            req_bytes = estimate_array_bytes(out_shape, dtype)
        else:
            th = min(h, tile_size[0] + 2 * halo)
            tw = min(w, tile_size[1] + 2 * halo)
            req_bytes = estimate_array_bytes((th, tw, 3), dtype) * 3
        check_memory_budget(req_bytes, budget)

    tiles = compute_bayer_tiles(h, w, tile_size=tile_size, halo=halo)

    if memmap_output_path is not None:
        memmap_output_path.parent.mkdir(parents=True, exist_ok=True)
        if cancel_token is not None:
            cancel_token.register_temp_path(memmap_output_path)
        out: np.ndarray = np.memmap(
            str(memmap_output_path),
            dtype=dtype,
            mode="w+",
            shape=out_shape,
        )
    else:
        out = np.empty(out_shape, dtype=dtype)

    def _process(tile: TileSpec) -> None:
        if cancel_token is not None:
            cancel_token.check()

        sub_cfa = arr[tile.halo_y0 : tile.halo_y1, tile.halo_x0 : tile.halo_x1]
        sub_rgb = demosaic_fn(sub_cfa)
        core_rgb = sub_rgb[
            tile.local_core_y0 : tile.local_core_y1,
            tile.local_core_x0 : tile.local_core_x1,
        ]
        if pixel_transform_fn is not None:
            core_rgb = pixel_transform_fn(core_rgb)

        out[tile.core_y0 : tile.core_y1, tile.core_x0 : tile.core_x1] = core_rgb.astype(
            dtype, copy=False
        )

    try:
        with monitor_execution() as mon:
            run_tiles(_process, tiles)

            if isinstance(out, np.memmap):
                out.flush()
    except BaseException:
        if isinstance(out, np.memmap):
            close_array_memmap(out)
        if memmap_output_path is not None and memmap_output_path.exists():
            try:
                memmap_output_path.unlink()
            except OSError:
                pass
        raise

    mp = (h * w) / 1_000_000.0
    mp_per_s = mp / max(mon.duration_ms / 1000.0, 1e-9)
    metrics = ExecutionMetrics(
        duration_ms=mon.duration_ms,
        megapixels=mp,
        megapixels_per_sec=mp_per_s,
        peak_traced_mb=mon.peak_bytes / (1024.0 * 1024.0),
        tiled=len(tiles) > 1,
        tile_count=len(tiles),
        backend="cpu_numpy_memmap" if memmap_output_path is not None else "cpu_numpy_tiled",
    )
    return out, metrics
