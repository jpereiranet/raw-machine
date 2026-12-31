"""GPU counterparts of the export kernels, processed in bounded blocks.

Every function takes and returns host arrays. The array module and ndimage are passed
in by the private helpers so that the maths is also tested with NumPy/SciPy.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.backend import GPU_LOCK, gpu_status, load_cupy
from scientific_raw.execution.tile_scheduler import compute_bayer_tiles

GPU_DEMOSAICING = ("reconstruction.bilinear", "reconstruction.malvar2004")
_TILE = (1024, 2048)
_HALO = 8
_ROWS = 512


def gpu_diagnostics() -> dict[str, Any]:
    status = gpu_status()
    return {
        "backend": "gpu",
        "device": status["device"],
        "cupy": status["cupy"],
        "compute_dtype": "float32",
    }


@contextmanager
def device() -> Iterator[Any]:
    """CuPy, one consumer at a time; out of memory is a typed error and the pool is freed."""
    cp = load_cupy()
    with GPU_LOCK:
        try:
            yield cp
        except cp.cuda.memory.OutOfMemoryError as exc:
            raise ScientificRawError(
                ErrorCode.INSUFFICIENT_MEMORY, f"GPU out of memory: {exc}"
            ) from exc
        finally:
            cp.get_default_memory_pool().free_all_blocks()


def _sites(pattern: tuple) -> dict[str, tuple[slice, slice]]:
    return {
        pattern[r][c]: (slice(r, None, 2), slice(c, None, 2)) for r in range(2) for c in range(2)
    }


def _malvar_block(xp: Any, ndimage: Any, cfa: Any, pattern: tuple) -> Any:
    from scientific_raw.reconstruction.demosaicing.algorithms import malvar2004

    kernels = (
        malvar2004._K_G_AT_RB,
        malvar2004._K_RB_AT_G_SAME_ROW,
        malvar2004._K_RB_AT_G_SAME_COL,
        malvar2004._K_RB_AT_OPPOSITE,
    )
    g_at_rb, rb_h, rb_v, rb_opp = (
        ndimage.convolve(cfa, xp.asarray(k, dtype=xp.float32), mode="mirror") for k in kernels
    )
    site = _sites(pattern)
    r, b = site["R"], site["B"]
    in_r_row = next(s for name, s in site.items() if name[0] == "G" and s[0] == r[0])
    in_b_row = next(s for name, s in site.items() if name[0] == "G" and s[0] == b[0])
    out = xp.empty((*cfa.shape, 3), dtype=xp.float32)
    for channel, own, other, same_row, same_col in (
        (0, r, b, in_r_row, in_b_row),
        (2, b, r, in_b_row, in_r_row),
    ):
        plane = out[..., channel]
        plane[own] = cfa[own]
        plane[other] = rb_opp[other]
        plane[same_row] = rb_h[same_row]
        plane[same_col] = rb_v[same_col]
    green = out[..., 1]
    green[...] = cfa
    green[r] = g_at_rb[r]
    green[b] = g_at_rb[b]
    return out


def _bilinear_block(xp: Any, ndimage: Any, cfa: Any, pattern: tuple) -> Any:
    from scientific_raw.reconstruction.demosaicing.algorithms import bilinear

    site = _sites(pattern)
    out = xp.empty((*cfa.shape, 3), dtype=xp.float32)
    for channel, names, kernel in (
        (0, ("R",), bilinear._K_RB),
        (1, ("G1", "G2"), bilinear._K_G),
        (2, ("B",), bilinear._K_RB),
    ):
        mask = xp.zeros(cfa.shape, dtype=xp.float32)
        for name in names:
            mask[site[name]] = 1.0
        k = xp.asarray(kernel, dtype=xp.float32)
        num = ndimage.convolve(cfa * mask, k, mode="constant", cval=0.0)
        den = ndimage.convolve(mask, k, mode="constant", cval=0.0)
        plane = xp.where(den > 0.0, num / xp.where(den > 0.0, den, 1.0), 0.0)
        out[..., channel] = xp.where(mask > 0.0, cfa, plane)
    return out


_BLOCKS: dict[str, Callable[..., Any]] = {
    "reconstruction.bilinear": _bilinear_block,
    "reconstruction.malvar2004": _malvar_block,
}


def _demosaic(
    xp: Any,
    ndimage: Any,
    host: Callable[[Any], np.ndarray],
    operator_id: str,
    cfa: np.ndarray,
    pattern: tuple,
    tile: tuple[int, int] = _TILE,
) -> np.ndarray:
    out = np.empty((*cfa.shape, 3), dtype=np.float32)
    for t in compute_bayer_tiles(*cfa.shape, tile_size=tile, halo=_HALO):
        block = xp.asarray(cfa[t.halo_y0 : t.halo_y1, t.halo_x0 : t.halo_x1], dtype=xp.float32)
        rgb = _BLOCKS[operator_id](xp, ndimage, block, pattern)
        out[t.core_y0 : t.core_y1, t.core_x0 : t.core_x1] = host(
            rgb[t.local_core_y0 : t.local_core_y1, t.local_core_x0 : t.local_core_x1]
        )
    return out


def demosaic(operator_id: str, cfa: np.ndarray, pattern: tuple) -> np.ndarray:
    from cupyx.scipy import ndimage

    with device() as cp:
        return _demosaic(cp, ndimage, cp.asnumpy, operator_id, cfa, pattern)


def _tiled(
    xp: Any,
    host: Callable[[Any], np.ndarray],
    algorithm: Callable[[Any], Any],
    cfa: np.ndarray,
    halo: int,
    dtype: str,
    tile: tuple[int, int] = (1024, 1024),
    check: Callable[[], None] | None = None,
    channels: int = 3,
) -> np.ndarray:
    """Run a demosaicer that accepts arrays of ``xp`` over overlapping blocks of ``cfa``."""
    out = np.empty((*cfa.shape, channels), dtype=dtype)
    for t in compute_bayer_tiles(*cfa.shape, tile_size=tile, halo=halo):
        if check is not None:
            check()
        rgb = algorithm(xp.asarray(cfa[t.halo_y0 : t.halo_y1, t.halo_x0 : t.halo_x1]))
        out[t.core_y0 : t.core_y1, t.core_x0 : t.core_x1] = host(
            rgb[t.local_core_y0 : t.local_core_y1, t.local_core_x0 : t.local_core_x1]
        )
    return out


def demosaic_tiles(
    algorithm: Callable[[Any], Any],
    cfa: np.ndarray,
    *,
    halo: int,
    dtype: str,
    check: Callable[[], None] | None = None,
    channels: int = 3,
) -> np.ndarray:
    """GPU run of a demosaicer written for NumPy or CuPy; it keeps its own precision.

    ``halo`` must cover the reach of every filter of the algorithm.
    """
    with device() as cp:
        return _tiled(cp, cp.asnumpy, algorithm, cfa, halo, dtype, check=check, channels=channels)


def _pixelwise(
    xp: Any,
    host: Callable[[Any], np.ndarray],
    rgb: np.ndarray,
    matrix: np.ndarray,
    trc: str | None,
    rows: int = _ROWS,
    stage: Callable[[Any, Any], Any] | None = None,
) -> np.ndarray:
    m = np.asarray(matrix, dtype=np.float32)
    out = np.empty(rgb.shape, dtype=np.float32)
    for y0 in range(0, rgb.shape[0], rows):
        block = xp.asarray(rgb[y0 : y0 + rows], dtype=xp.float32)
        c0, c1, c2 = block[..., 0], block[..., 1], block[..., 2]
        result = xp.empty_like(block)
        for row in range(3):
            result[..., row] = c0 * m[row, 0] + c1 * m[row, 1] + c2 * m[row, 2]
        if stage is not None:
            result = stage(xp, result)
        if trc is not None:
            result = _curve(xp, result, trc)
        out[y0 : y0 + rows] = host(result)
    return out


def _curve(xp: Any, rgb: Any, color_space: str) -> Any:
    """Same curves as color.transforms.apply_working_trc."""
    v = xp.clip(rgb, 0.0, None)
    if color_space == "srgb":
        return xp.where(
            v <= 0.0031308, 12.92 * v, 1.055 * xp.power(xp.maximum(v, 0.0031308), 1.0 / 2.4) - 0.055
        )
    if color_space == "adobe_rgb":
        return xp.power(v, 256.0 / 563.0)
    if color_space == "prophoto":
        toe = 1.0 / 512.0
        return xp.where(v < toe, 16.0 * v, xp.power(xp.maximum(v, toe), 1.0 / 1.8))
    raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Unsupported TRC {color_space!r}")


def transform_pixels(
    rgb: np.ndarray,
    matrix: np.ndarray,
    *,
    trc: str | None = None,
    stage: Callable[[Any, Any], Any] | None = None,
) -> np.ndarray:
    """3x3 matrix per pixel, optionally followed by a per-block stage and an output curve."""
    with device() as cp:
        return _pixelwise(cp, cp.asnumpy, rgb, matrix, trc, stage=stage)
