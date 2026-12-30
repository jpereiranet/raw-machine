"""Bayer phase and reference-precision noise-domain primitives."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

PHASES = ("R", "G1", "G2", "B")


@dataclass(frozen=True)
class CfaLayout:
    """Phase grid at its origin; offsets are (x, y) in that grid."""

    pattern: tuple[tuple[str, str], tuple[str, str]]

    def __post_init__(self) -> None:
        if (
            len(self.pattern) != 2
            or any(len(row) != 2 for row in self.pattern)
            or set(sum((tuple(row) for row in self.pattern), ())) != set(PHASES)
        ):
            raise ValueError("CFA must have exactly the phases R, G1, G2, B")
        if self.pattern[0][0] not in ("R", "B"):
            if self.pattern[0][1] not in ("R", "B") or self.pattern[1][0] not in ("R", "B"):
                raise ValueError("R and B must occupy opposite Bayer positions")
        elif self.pattern[1][1] not in ("R", "B"):
            raise ValueError("R and B must occupy opposite Bayer positions")

    def cropped(self, offset: tuple[int, int]) -> CfaLayout:
        x, y = _offset(offset)
        return CfaLayout(
            tuple(tuple(self.pattern[(r + y) % 2][(c + x) % 2] for c in range(2)) for r in range(2))
        )


def _offset(offset: tuple[int, int]) -> tuple[int, int]:
    if len(offset) != 2 or any(type(v) is not int or v < 0 for v in offset):
        raise ValueError("offset must contain non-negative integer x and y")
    return offset


def phase_masks(
    shape: tuple[int, int], layout: CfaLayout, offset: tuple[int, int] = (0, 0)
) -> dict[str, np.ndarray]:
    """Masks for a cropped CFA, preserving the original G1/G2 identities."""
    if len(shape) != 2 or any(type(v) is not int or v <= 0 for v in shape):
        raise ValueError("shape must contain positive integer height and width")
    grid = layout.cropped(offset).pattern
    result = {phase: np.zeros(shape, dtype=bool) for phase in PHASES}
    for y in range(2):
        for x in range(2):
            result[grid[y][x]][y::2, x::2] = True
    return result


@dataclass(frozen=True)
class NoiseCoefficients:
    """Variance v(x)=a*x+b; x is the non-negative pilot signal."""

    a: float
    b: float

    def __post_init__(self) -> None:
        for value in (self.a, self.b):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
            ):
                raise ValueError("noise coefficients must be finite and non-negative")

    def rescaled(self, gain: float) -> NoiseCoefficients:
        if (
            isinstance(gain, bool)
            or not isinstance(gain, (int, float))
            or not math.isfinite(gain)
            or gain <= 0
        ):
            raise ValueError("gain must be finite and positive")
        return NoiseCoefficients(self.a * gain, self.b * gain * gain)

    def variance(self, signal: np.ndarray) -> np.ndarray:
        values = np.asarray(signal, dtype=np.float64)
        if not np.isfinite(values).all():
            raise ValueError("signal must be finite")
        return self.a * np.maximum(values, 0.0) + self.b


@dataclass(frozen=True)
class RawDomain:
    """Explicit normalization of black-corrected linear CFA samples."""

    domain_id: str
    layout: CfaLayout
    denominators: tuple[float, float, float, float]
    black_levels_dn: tuple[float, float, float, float]
    visible_origin: tuple[int, int]

    def __post_init__(self) -> None:
        if not isinstance(self.domain_id, str) or not self.domain_id.strip():
            raise ValueError("domain_id is required")
        if not isinstance(self.layout, CfaLayout):
            raise ValueError("layout must be a CfaLayout")
        _offset(self.visible_origin)
        if len(self.black_levels_dn) != 4 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
            for v in self.black_levels_dn
        ):
            raise ValueError("four finite black levels are required in R/G1/G2/B order")
        if len(self.denominators) != 4 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0
            for v in self.denominators
        ):
            raise ValueError("four finite positive denominators are required in R/G1/G2/B order")

    def normalize_coefficients(self, phase: str, coeff: NoiseCoefficients) -> NoiseCoefficients:
        if phase not in PHASES:
            raise ValueError("unknown CFA phase")
        return coeff.rescaled(1.0 / self.denominators[PHASES.index(phase)])
