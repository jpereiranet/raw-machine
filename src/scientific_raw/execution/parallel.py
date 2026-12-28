"""Thread pool for independent CPU tiles and row blocks.

NumPy and SciPy release the GIL inside their kernels, so tiles writing to disjoint
output regions scale across cores without changing any computed value.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import numpy as np

from scientific_raw.execution.cancellation import current_cancellation_token

# Each thread holds its own tile buffers: beyond 8 the speed gain is small and the
# memory peak keeps growing.
MAX_TILE_THREADS = 8

_LIMIT: ContextVar[int | None] = ContextVar("scientific_raw_tile_threads", default=None)


def tile_threads() -> int:
    """Threads available to tiled work in the calling context."""
    limit = _LIMIT.get()
    if limit is None:
        limit = min(MAX_TILE_THREADS, os.cpu_count() or 1)
    return max(1, limit)


@contextmanager
def limit_tile_threads(threads: int) -> Iterator[None]:
    """Cap tile threads for the calling thread, e.g. when several files run at once."""
    token = _LIMIT.set(max(1, int(threads)))
    try:
        yield
    finally:
        _LIMIT.reset(token)


def run_tiles(fn: Callable[[Any], None], items: Iterable[Any]) -> None:
    """Call fn on every item, in parallel when useful; the first error is re-raised."""
    work = list(items)
    token = current_cancellation_token()

    def _call(item: Any) -> None:
        if token is not None and hasattr(token, "check"):
            token.check()
        fn(item)

    threads = min(tile_threads(), len(work))
    if threads <= 1:
        for item in work:
            _call(item)
        return
    with ThreadPoolExecutor(max_workers=threads) as pool:
        futures = [pool.submit(_call, item) for item in work]
        for fut in futures:
            try:
                fut.result()
            except BaseException:
                for pending in futures:
                    pending.cancel()
                raise


BLOCK_ROWS = 128


def map_row_blocks(fn: Callable[[slice], Any], rows: int) -> list[Any]:
    """Call fn on consecutive row slices in parallel and return the results in order."""
    starts = range(0, rows, BLOCK_ROWS)
    results: list[Any] = [None] * len(starts)

    def _call(index: int) -> None:
        results[index] = fn(slice(starts[index], starts[index] + BLOCK_ROWS))

    run_tiles(_call, range(len(starts)))
    return results


def negative_mask(data: np.ndarray) -> np.ndarray:
    """``(data < 0).any(axis=-1)`` of an (H, W, C) image, computed by row blocks."""
    out = np.empty(data.shape[:-1], dtype=bool)

    def _block(rows: slice) -> None:
        block = data[rows]
        mask = block[..., 0] < 0.0
        for channel in range(1, block.shape[-1]):
            mask |= block[..., channel] < 0.0
        out[rows] = mask

    map_row_blocks(_block, data.shape[0])
    return out
