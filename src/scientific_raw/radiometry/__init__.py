"""Radiometric preprocessing, domain IDs, and DNG per-plane normalization (H03)."""

from scientific_raw.radiometry.domain_id import compute_raw_domain_id
from scientific_raw.radiometry.normalization import (
    apply_linearization_lut,
    build_black_level_map,
    compute_effective_denominators,
    normalize_cfa_dng_per_plane,
    normalize_raw_vector_4plane,
)
from scientific_raw.radiometry.operators import (
    LinearizeTableOperator,
    NormalizePerPlaneOperator,
    SubtractBlackOperator,
)

__all__ = [
    "LinearizeTableOperator",
    "NormalizePerPlaneOperator",
    "SubtractBlackOperator",
    "apply_linearization_lut",
    "build_black_level_map",
    "compute_effective_denominators",
    "compute_raw_domain_id",
    "normalize_cfa_dng_per_plane",
    "normalize_raw_vector_4plane",
]
