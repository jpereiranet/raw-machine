"""Execution timing, throughput (MP/s), and peak memory monitoring (H11)."""

from __future__ import annotations

import time
import tracemalloc
from contextlib import contextmanager
from dataclasses import dataclass

from scientific_raw.core.metadata import StrictModel


class ExecutionMetrics(StrictModel):
    """Benchmark and resource metrics recorded for an execution run."""

    duration_ms: float
    megapixels: float
    megapixels_per_sec: float
    peak_traced_mb: float
    tiled: bool
    tile_count: int
    backend: str = "cpu_numpy"


@dataclass
class _MonitorState:
    start_s: float = 0.0
    duration_ms: float = 0.0
    peak_bytes: int = 0


@contextmanager
def monitor_execution() -> _MonitorState:
    """Measure wall-clock time and peak Python/NumPy traced allocations."""
    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()
    else:
        tracemalloc.reset_peak()

    state = _MonitorState(start_s=time.perf_counter())
    try:
        yield state
    finally:
        state.duration_ms = (time.perf_counter() - state.start_s) * 1000.0
        _, peak = tracemalloc.get_traced_memory()
        state.peak_bytes = int(peak)
        if not was_tracing:
            tracemalloc.stop()
