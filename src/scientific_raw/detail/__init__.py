"""Spatial detail analysis: local band energy, validity and false-color maps."""

from scientific_raw.detail.engine import (
    BAND_NAMES,
    BANDS,
    WINDOW_SIZES,
    DetailConfig,
    DetailResult,
    DetailState,
    analyze_channel,
)

__all__ = [
    "BANDS",
    "BAND_NAMES",
    "WINDOW_SIZES",
    "DetailConfig",
    "DetailResult",
    "DetailState",
    "analyze_channel",
]
