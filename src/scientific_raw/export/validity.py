"""Summarize invalid samples without exporting their spatial mask."""

from __future__ import annotations

from scientific_raw.core.buffers import ImageBuffer


def invalidity_summary(buffer: ImageBuffer) -> dict:
    """Distinguish a missing mask from a mask with no invalid pixels."""
    present = buffer.masks is not None and buffer.masks.invalid is not None
    return {
        "invalid_fraction": buffer.masks.invalid_fraction() if present else None,
        "invalid_mask_exported": False,
    }


def invalidity_warnings(buffer: ImageBuffer) -> tuple[str, ...]:
    if buffer.masks is not None and buffer.masks.invalid_fraction() > 0:
        return ("La salida contiene muestras marcadas como inválidas; no se ha exportado su máscara espacial.",)
    return ()
