"""Calibration illuminants of dual-illuminant profiles and their interpolation (DCP-005).

A DNG profile may carry two matrix sets, each tagged with the light it was measured under.
The set used for a shot is a mix of both, linear in the inverse of the colour temperature of the
shot's white (DNG 1.7.1.0, pp. 100-103). That temperature is not known in advance: it is inferred
from the camera neutral by iterating on the mixed ColorMatrix.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError

# EXIF LightSource codes, as used by the DNG CalibrationIlluminant tags.
DNG_ILLUMINANT_NAMES: dict[int, str] = {
    17: "A",
    18: "B",
    19: "C",
    20: "D55",
    21: "D65",
    22: "D75",
    23: "D50",
}

# Nominal temperatures, the same the producer (camera-calibrations) interpolates with.
ILLUMINANT_CCT_K: dict[str, float] = {
    "A": 2856.0,
    "B": 4874.0,
    "C": 6774.0,
    "D50": 5003.0,
    "D55": 5503.0,
    "D65": 6504.0,
    "D75": 7504.0,
}


@dataclass(frozen=True, slots=True)
class IlluminantMix:
    """Weight of the first matrix set and the temperature it was derived from."""

    weight_first: float
    cct_k: float
    source: str  # "camera_neutral" or "target_cct"


def illuminant_cct(illuminant: int | str | None) -> float:
    """Temperature of a calibration illuminant given as DNG code or name."""
    name = (
        DNG_ILLUMINANT_NAMES.get(illuminant)
        if isinstance(illuminant, int)
        else str(illuminant).strip().upper()
    )
    if name not in ILLUMINANT_CCT_K:
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            f"Dual-illuminant profile with unsupported calibration illuminant {illuminant!r}",
        )
    return ILLUMINANT_CCT_K[name]


def weight_of_first(cct_1: float, cct_2: float, cct: float) -> float:
    """Weight of set 1, linear in inverse temperature and clamped to the calibrated interval."""
    if abs(cct_1 - cct_2) <= 1e-9:
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            "Dual-illuminant profile declares the same temperature twice",
        )
    clamped = min(max(cct, min(cct_1, cct_2)), max(cct_1, cct_2))
    return float((1.0 / clamped - 1.0 / cct_2) / (1.0 / cct_1 - 1.0 / cct_2))


def mccamy_cct(xyz: np.ndarray) -> float:
    """Correlated colour temperature of a tristimulus value (McCamy 1992)."""
    total = float(np.sum(xyz))
    if not total > 0.0:
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "Camera neutral maps to a non-physical white point",
        )
    x, y = float(xyz[0]) / total, float(xyz[1]) / total
    n = (x - 0.3320) / (0.1858 - y)
    return 449.0 * n**3 + 3525.0 * n**2 + 6823.3 * n + 5520.33


def estimate_mix(
    camera_neutral: np.ndarray,
    color_matrix_1: np.ndarray,
    color_matrix_2: np.ndarray,
    cct_1: float,
    cct_2: float,
    *,
    camera_from_reference: np.ndarray,
) -> IlluminantMix:
    """Find the temperature whose own mixed ColorMatrix explains the camera neutral."""
    cct = 0.5 * (cct_1 + cct_2)
    for _ in range(60):
        weight = weight_of_first(cct_1, cct_2, cct)
        mixed = weight * color_matrix_1 + (1.0 - weight) * color_matrix_2
        xyz = np.linalg.solve(camera_from_reference @ mixed, camera_neutral)
        cct = 0.5 * (cct + mccamy_cct(xyz))
    return IlluminantMix(weight_of_first(cct_1, cct_2, cct), float(cct), "camera_neutral")
