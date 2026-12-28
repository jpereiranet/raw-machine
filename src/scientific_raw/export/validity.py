"""Summarize invalid samples and guard integer quantization against non-finite values."""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.errors import ErrorCode, ScientificRawError


def invalidity_summary(buffer: ImageBuffer) -> dict[str, Any]:
    """Distinguish a missing mask from a mask with no invalid pixels."""
    masks = buffer.masks
    present = masks is not None and masks.invalid is not None
    return {
        "invalid_fraction": masks.invalid_fraction() if masks is not None and present else None,
        "invalid_mask_exported": False,
    }


def invalidity_warnings(buffer: ImageBuffer) -> tuple[str, ...]:
    if buffer.masks is not None and buffer.masks.invalid_fraction() > 0:
        return (
            "La salida contiene muestras marcadas como inválidas; "
            "no se ha exportado su máscara espacial.",
        )
    return ()


def quantize_float_block(
    block: np.ndarray,
    *,
    scale: float,
    max_int: float,
    out_dtype: np.dtype[Any],
) -> tuple[np.ndarray | None, tuple[int, int, int, int, int]]:
    """Quantize a float block to unsigned integer, flagging non-finite samples without casting."""
    arr = np.asarray(block, dtype=np.float64)
    non_finite = int(arr.size - np.count_nonzero(np.isfinite(arr)))
    if non_finite > 0:
        return None, (0, 0, 0, 0, non_finite)
    scaled = arr * scale
    quantized = np.clip(np.rint(scaled), 0.0, max_int).astype(out_dtype)
    return quantized, (
        int(np.count_nonzero(arr < 0.0)),
        int(np.count_nonzero(arr > 1.0)),
        int(np.count_nonzero(scaled < 0.0)),
        int(np.count_nonzero(scaled > max_int)),
        0,
    )


def ensure_all_finite(
    non_finite_count: int,
    total_samples: int,
    *,
    format_label: str,
) -> None:
    """Reject export when any sample is NaN or Inf (NUM-003/NUM-004)."""
    if non_finite_count <= 0:
        return
    raise ScientificRawError(
        ErrorCode.INVALID_NUMERICAL_DOMAIN,
        f"Cannot export {format_label} with {non_finite_count} non-finite (NaN/Inf) samples",
        details={
            "format": format_label,
            "non_finite_count": int(non_finite_count),
            "non_finite_fraction": (
                float(non_finite_count / total_samples) if total_samples else 0.0
            ),
        },
    )
