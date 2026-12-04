"""Optical corrections: lateral chromatic aberration on CFA and RGB (H09.1)."""

from scientific_raw.optics.lca import (
    ChannelCaModel,
    LateralCaParameters,
    correct_lca_cfa,
    correct_lca_rgb,
)
from scientific_raw.optics.operators import LateralCaCfaOperator, LateralCaRgbOperator

__all__ = [
    "ChannelCaModel",
    "LateralCaCfaOperator",
    "LateralCaParameters",
    "LateralCaRgbOperator",
    "correct_lca_cfa",
    "correct_lca_rgb",
]
