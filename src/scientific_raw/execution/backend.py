"""Optional CUDA backend through CuPy. Selected explicitly; there is no silent fallback."""

from __future__ import annotations

import os
import threading
import warnings
from functools import lru_cache
from importlib import metadata
from typing import Any

from scientific_raw.core.errors import ErrorCode, ScientificRawError

PROCESSING_BACKENDS = ("cpu", "gpu")

# One consumer at a time: parallel batch files must not compete for video memory.
GPU_LOCK = threading.Lock()


def prepare_cupy_environment() -> None:
    """Keep a system CUDA toolkit from overriding the runtime installed with pip.

    CuPy compiles kernels against the headers found through CUDA_PATH. A toolkit newer
    than the driver makes that compilation fail even though the pip runtime works.
    Call before importing CuPy; only this process is affected.
    """
    try:
        metadata.version("nvidia-cuda-nvrtc-cu12")
    except metadata.PackageNotFoundError:
        return
    os.environ.pop("CUDA_PATH", None)


@lru_cache(maxsize=1)
def _probe() -> tuple[Any | None, dict[str, Any]]:
    try:
        prepare_cupy_environment()
        with warnings.catch_warnings():
            # Expected after dropping CUDA_PATH: the pip runtime is found without it.
            warnings.filterwarnings("ignore", message="CUDA path could not be detected")
            import cupy

        # Compiles a kernel: import alone succeeds on setups that cannot compute.
        int((cupy.arange(3) * 2).sum())
        properties = cupy.cuda.runtime.getDeviceProperties(0)
        name = properties["name"]
        status = {
            "available": True,
            "device": name.decode() if isinstance(name, bytes) else str(name),
            "cupy": cupy.__version__,
            "cuda_driver": int(cupy.cuda.runtime.driverGetVersion()),
            "vram_bytes": int(properties["totalGlobalMem"]),
            "reason": None,
        }
        return cupy, status
    except Exception as exc:  # noqa: BLE001 - any failure means "not usable here"
        return None, {
            "available": False,
            "device": None,
            "cupy": None,
            "cuda_driver": None,
            "vram_bytes": None,
            "reason": f"{type(exc).__name__}: {exc}"[:300],
        }


def gpu_status() -> dict[str, Any]:
    """Whether the GPU backend works here, and on what device."""
    return dict(_probe()[1])


def load_cupy() -> Any:
    """Return the CuPy module, or fail explicitly when the GPU cannot be used."""
    module, status = _probe()
    if module is None:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT, f"GPU backend unavailable: {status['reason']}"
        )
    return module


def array_modules(array: Any) -> tuple[Any, Any]:
    """``(array module, ndimage module)`` that work on ``array``: NumPy/SciPy or CuPy."""
    if type(array).__module__.split(".")[0] == "cupy":
        import cupy
        from cupyx.scipy import ndimage as gpu_ndimage

        return cupy, gpu_ndimage
    import numpy as np
    from scipy import ndimage

    return np, ndimage
