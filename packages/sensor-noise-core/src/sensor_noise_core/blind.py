"""Experimental blind CFA noise estimates, never automatically authorized."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass

import numpy as np

from sensor_noise_core.chart import _fit
from sensor_noise_core.domain import PHASES
from sensor_noise_core.types import RawNoiseInput


@dataclass(frozen=True)
class BlindConfig:
    block_size_plane: int = 16
    max_blocks_per_phase: int = 2048
    min_blocks_per_phase: int = 16
    intensity_bins: int = 8
    min_blocks_per_bin: int = 3
    min_signal_span: float = 0.1

    def __post_init__(self) -> None:
        for name in (
            "block_size_plane",
            "max_blocks_per_phase",
            "min_blocks_per_phase",
            "intensity_bins",
            "min_blocks_per_bin",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"invalid {name}")
        if self.block_size_plane < 4 or self.block_size_plane % 2:
            raise ValueError("block size must be an even integer >= 4")
        if self.max_blocks_per_phase < self.min_blocks_per_phase:
            raise ValueError("max_blocks_per_phase must cover minimum")
        if (
            isinstance(self.min_signal_span, bool)
            or not isinstance(self.min_signal_span, (int, float))
            or not math.isfinite(self.min_signal_span)
            or self.min_signal_span <= 0
        ):
            raise ValueError("invalid min_signal_span")


def estimate_blind(
    raw: RawNoiseInput,
    config: BlindConfig = BlindConfig(),
    *,
    cancelled: Callable[[], bool] | None = None,
) -> dict:
    """Estimate per-phase spatial noise on native samples for diagnostics only.

    No structure screen is sufficiently validated for automatic application.
    The constant and NLF candidates are restricted to their observed range.
    """
    if not isinstance(raw, RawNoiseInput) or not isinstance(config, BlindConfig):
        raise ValueError("validated raw input and blind configuration required")
    result: dict = {
        "status": "insufficient_data",
        "application_policy": "diagnostic_only",
        "method": "BLIND_NLF_01_EXPERIMENTAL",
        "configuration": asdict(config),
        "capture_sha256": raw.capture_sha256,
        "warnings": ["STRUCTURE_SCREENING_UNVALIDATED", "TEMPORAL_NOISE_NOT_ISOLATED"],
        "channels": {},
    }
    if raw.black_clipped_mask is None:
        result["warnings"].append("BLACK_CLIPPING_UNVERIFIED")
    if raw.near_saturation_mask is None:
        result["warnings"].append("NEAR_SATURATION_MASK_UNAVAILABLE")
    size = config.block_size_plane
    for row in range(2):
        for col in range(2):
            phase = raw.domain.layout.pattern[row][col]
            plane = raw.mosaic[row::2, col::2]
            valid = raw.valid_mask[row::2, col::2] & ~raw.saturation_mask[row::2, col::2]
            for mask in (raw.defect_mask, raw.near_saturation_mask, raw.black_clipped_mask):
                if mask is not None:
                    valid &= ~mask[row::2, col::2]
            rows, cols = plane.shape[0] // size, plane.shape[1] // size
            total = rows * cols
            count = min(total, config.max_blocks_per_phase)
            indices = np.linspace(0, total - 1, count, dtype=np.int64) if count else []
            observations: list[dict] = []
            rejected = 0
            for index in indices:
                if cancelled is not None and cancelled():
                    raise InterruptedError("blind noise estimation cancelled")
                y, x = (int(index) // cols) * size, (int(index) % cols) * size
                block = plane[y : y + size, x : x + size]
                if not valid[y : y + size, x : x + size].all():
                    rejected += 1
                    continue
                with np.errstate(over="ignore", invalid="ignore"):
                    mean = float(np.mean(block, dtype=np.float64))
                    haar = (
                        block[::2, ::2] - block[::2, 1::2] - block[1::2, ::2] + block[1::2, 1::2]
                    ) / 2
                    center = np.median(haar)
                    sigma = float(np.median(np.abs(haar - center)) / 0.67448975)
                    variance = sigma * sigma
                if not math.isfinite(mean) or mean <= 0 or not math.isfinite(variance):
                    rejected += 1
                    continue
                observations.append(
                    {
                        "mean": mean,
                        "variance": variance,
                        "origin_raw_yx": [row + 2 * y, col + 2 * x],
                    }
                )
            entry: dict = {
                "status": "insufficient_data",
                "blocks_considered": len(indices),
                "blocks_rejected": rejected,
                "observations": observations,
            }
            result["channels"][phase] = entry
            if len(observations) < config.min_blocks_per_phase:
                entry["reason"] = "INSUFFICIENT_BLOCKS"
                continue
            mu = np.array([v["mean"] for v in observations], dtype=np.float64)
            var = np.array([v["variance"] for v in observations], dtype=np.float64)
            observed = [float(mu.min()), float(mu.max())]
            entry.update(
                {
                    "status": "estimated",
                    "model_type": "gaussian_constant",
                    "variance": float(np.median(var)),
                    "observed_range": observed,
                }
            )
            if np.ptp(mu) < config.min_signal_span:
                entry["reason"] = "SIGNAL_SPAN_TOO_NARROW_FOR_NLF"
                continue
            # Quantile bins balance signal groups; no blocks selected by noise magnitude.
            groups = np.array_split(np.argsort(mu), min(config.intensity_bins, len(mu)))
            groups = [g for g in groups if len(g) >= config.min_blocks_per_bin]
            if len(groups) < 5:
                entry["reason"] = "INSUFFICIENT_SIGNAL_GROUPS"
                continue
            means = np.array([np.mean(mu[g]) for g in groups])
            variances = np.array([np.mean(var[g]) for g in groups])
            dof = np.array([len(g) * (size // 2) ** 2 for g in groups], dtype=np.float64)
            try:
                a, b = _fit(means, variances, dof)
            except (ValueError, RuntimeError):
                entry["reason"] = "FIT_FAILED_USING_CONSTANT"
                continue
            entry.update(
                {"model_type": "poisson_gaussian", "a": a, "b": b, "signal_groups": len(groups)}
            )
    if all(result["channels"][p]["status"] == "estimated" for p in PHASES):
        result["status"] = "estimated"
    return result
