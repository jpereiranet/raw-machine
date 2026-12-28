"""Execution engine: memory budgets, cancellation, tiled CPU execution, and metrics (H11)."""

from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.execution.cpu_executor import execute_tiled_bayer_to_rgb
from scientific_raw.execution.memory_budget import (
    MemoryBudget,
    active_memory_budget,
    check_memory_budget,
    current_memory_budget,
    estimate_array_bytes,
)
from scientific_raw.execution.parallel import limit_tile_threads, run_tiles, tile_threads
from scientific_raw.execution.resource_monitor import ExecutionMetrics, monitor_execution
from scientific_raw.execution.tile_scheduler import TileSpec, compute_bayer_tiles
from scientific_raw.execution.workers import available_ram_bytes, recommended_batch_workers

__all__ = [
    "CancellationToken",
    "ExecutionMetrics",
    "MemoryBudget",
    "TileSpec",
    "active_memory_budget",
    "available_ram_bytes",
    "recommended_batch_workers",
    "check_memory_budget",
    "compute_bayer_tiles",
    "current_memory_budget",
    "estimate_array_bytes",
    "execute_tiled_bayer_to_rgb",
    "limit_tile_threads",
    "monitor_execution",
    "run_tiles",
    "tile_threads",
]
