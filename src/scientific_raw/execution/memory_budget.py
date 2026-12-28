"""Memory budget estimation and enforcement for medium-format and 400 MP images (H11)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import StrictModel

_ACTIVE_MEMORY_BUDGET: ContextVar[MemoryBudget | None] = ContextVar(
    "scientific_raw_active_memory_budget", default=None
)


def current_memory_budget() -> MemoryBudget | None:
    """Return the active MemoryBudget in the current execution context, if any."""
    return _ACTIVE_MEMORY_BUDGET.get()


@contextmanager
def active_memory_budget(budget: MemoryBudget | None) -> Iterator[None]:
    """Bind ``budget`` to the current context for nested tiled operators."""
    if budget is None:
        yield
        return
    token = _ACTIVE_MEMORY_BUDGET.set(budget)
    try:
        yield
    finally:
        _ACTIVE_MEMORY_BUDGET.reset(token)


class MemoryBudget(StrictModel):
    """Configurable RAM/VRAM execution limits."""

    max_ram_bytes: int = 8 * 1024 * 1024 * 1024  # 8 GiB default
    max_vram_bytes: int = 0
    prefer_tiled_above_bytes: int = 256 * 1024 * 1024  # 256 MiB


def estimate_array_bytes(shape: tuple[int, ...], dtype: str | np.dtype) -> int:
    """Compute exact byte footprint of an array with given shape and dtype."""
    itemsize = np.dtype(dtype).itemsize
    n_elems = 1
    for dim in shape:
        n_elems *= int(dim)
    return int(n_elems * itemsize)


def check_memory_budget(required_bytes: int, budget: MemoryBudget) -> None:
    """Raise INSUFFICIENT_MEMORY if required_bytes exceeds max_ram_bytes."""
    if required_bytes > budget.max_ram_bytes:
        raise ScientificRawError(
            ErrorCode.INSUFFICIENT_MEMORY,
            (
                f"Operation requires {required_bytes / (1024**2):.1f} MiB, "
                f"exceeding max_ram_bytes ({budget.max_ram_bytes / (1024**2):.1f} MiB)"
            ),
            details={
                "required_bytes": required_bytes,
                "max_ram_bytes": budget.max_ram_bytes,
            },
        )
