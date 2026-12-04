"""Execution engine: memory budgets, cancellation, tiled CPU execution, and metrics (H11)."""

from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.execution.cpu_executor import execute_tiled_bayer_to_rgb
from scientific_raw.execution.memory_budget import (
    MemoryBudget,
    check_memory_budget,
    estimate_array_bytes,
)
from scientific_raw.execution.resource_monitor import ExecutionMetrics, monitor_execution
from scientific_raw.execution.tile_scheduler import TileSpec, compute_bayer_tiles

__all__ = [
    "CancellationToken",
    "ExecutionMetrics",
    "MemoryBudget",
    "TileSpec",
    "check_memory_budget",
    "compute_bayer_tiles",
    "estimate_array_bytes",
    "execute_tiled_bayer_to_rgb",
    "monitor_execution",
]
