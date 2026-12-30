"""How many RAW files can be developed side by side on this machine."""

from __future__ import annotations

import ctypes
import os

# Peak of one develop with proxy and metrics, measured on a 24 MP Bayer capture.
BYTES_PER_PIXEL = 160
MAX_AUTO_WORKERS = 4


def available_ram_bytes() -> int | None:
    """Physical RAM currently free, or None when the platform does not report it."""
    if os.name == "nt":

        class _MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
                (name, ctypes.c_uint64)
                for name in (
                    "total",
                    "available",
                    "total_page",
                    "available_page",
                    "total_virtual",
                    "available_virtual",
                    "extended",
                )
            ]

        status = _MemoryStatus()
        status.length = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return int(status.available)
    try:
        return int(os.sysconf("SC_AVPHYS_PAGES")) * int(os.sysconf("SC_PAGE_SIZE"))
    except (AttributeError, OSError, ValueError):
        return None


def recommended_batch_workers(
    pixels: int, *, available: int | None = None, cpus: int | None = None
) -> int:
    """Files to run in parallel for captures of this size; 1 when memory is unknown."""
    free = available_ram_bytes() if available is None else available
    if free is None or pixels <= 0:
        return 1
    by_memory = int(free * 0.8) // (pixels * BYTES_PER_PIXEL)
    by_cpu = (cpus or os.cpu_count() or 1) // 2
    return max(1, min(MAX_AUTO_WORKERS, by_memory, by_cpu))
