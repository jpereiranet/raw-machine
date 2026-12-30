"""Float64 reference noise-aware CFA non-local means, no clipping."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from scipy.ndimage import median_filter, minimum_filter, uniform_filter

from sensor_noise_core.domain import PHASES, RawDomain
from sensor_noise_core.resolve import _validate_manual
from sensor_noise_core.types import RawNoiseInput


@dataclass(frozen=True)
class NlmConfig:
    patch_size_raw: int = 5
    search_radius_raw: int = 10
    h: float = 0.8
    strength: float = 0.3
    min_patch_support: float = 0.8
    max_pixels: int = 4_000_000
    max_search_offsets: int = 400
    max_patch_area: int = 961

    def __post_init__(self) -> None:
        if (
            type(self.patch_size_raw) is not int
            or self.patch_size_raw < 1
            or self.patch_size_raw % 2 != 1
        ):
            raise ValueError("patch_size_raw must be positive and odd")
        if (
            type(self.search_radius_raw) is not int
            or self.search_radius_raw < 0
            or self.search_radius_raw % 2
        ):
            raise ValueError("search_radius_raw must be non-negative and even")
        if type(self.max_pixels) is not int or self.max_pixels <= 0:
            raise ValueError("max_pixels must be a positive integer")
        if (
            type(self.max_search_offsets) is not int
            or self.max_search_offsets <= 0
            or type(self.max_patch_area) is not int
            or self.max_patch_area <= 0
        ):
            raise ValueError("NLM resource budgets must be positive integers")
        if (
            self.patch_size_raw**2 > self.max_patch_area
            or (self.search_radius_raw + 1) ** 2 - 1 > self.max_search_offsets
        ):
            raise ValueError("NLM neighborhood exceeds configured budget")
        for value, name in (
            (self.h, "h"),
            (self.strength, "strength"),
            (self.min_patch_support, "min_patch_support"),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ValueError(f"{name} must be finite")
        if (
            self.h <= 0
            or not math.isfinite(self.h * self.h)
            or self.h * self.h == 0
            or not 0 <= self.strength <= 1
            or not 0 < self.min_patch_support <= 1
        ):
            raise ValueError("invalid h, strength or support fraction")


def denoise_cfa(
    raw: RawNoiseInput,
    resolved: dict[str, Any],
    config: NlmConfig = NlmConfig(),
    *,
    cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Filter an explicitly resolved CFA model; caller still authorizes the correction.

    Uses real overlap at borders, only even CFA offsets and full cross-color
    patches. Unsupported, censored and zero-variance samples are unchanged.
    """
    if not isinstance(raw, RawNoiseInput) or not isinstance(config, NlmConfig):
        raise ValueError("validated raw input and NLM configuration required")
    if config.strength == 0 or config.search_radius_raw == 0:
        return {
            "status": "bypass",
            "reason": "DISABLED",
            "image": raw.mosaic,
            "configuration": asdict(config),
            "filtered_pixels": 0,
        }
    if not isinstance(resolved, dict) or resolved.get("status") != "usable":
        return {
            "status": "bypass",
            "reason": "NO_RELIABLE_NOISE_MODEL",
            "image": raw.mosaic,
            "configuration": asdict(config),
            "filtered_pixels": 0,
        }
    if raw.mosaic.size > config.max_pixels:
        raise ValueError("image exceeds configured NLM pixel budget")
    model = resolved.get("model")
    if not isinstance(model, dict) or model.get("model_type") not in (
        "gaussian_constant",
        "poisson_gaussian",
    ):
        raise ValueError("invalid resolved noise model")
    if resolved.get("source") in ("user_supplied", "external_adobe"):
        _validate_manual(model)
    elif (
        resolved.get("source") not in ("manifest", "manifest_mixed")
        or model.get("model_type") != "poisson_gaussian"
    ):
        raise ValueError("unsupported resolved model source")
    channels = model.get("channels")
    if not isinstance(channels, dict) or set(channels) != set(PHASES):
        raise ValueError("resolved model requires all four phases")

    mosaic = np.asarray(raw.mosaic, dtype=np.float64)
    valid = raw.valid_mask & ~raw.saturation_mask
    for mask in (raw.defect_mask, raw.near_saturation_mask, raw.black_clipped_mask):
        if mask is not None:
            valid &= ~mask
    variance = np.zeros(mosaic.shape, dtype=np.float64)
    support = np.zeros(mosaic.shape, dtype=bool)
    for row in range(2):
        for col in range(2):
            if cancelled is not None and cancelled():
                raise InterruptedError("CFA denoising cancelled")
            phase = raw.domain.layout.pattern[row][col]
            phase_data = mosaic[row::2, col::2]
            phase_valid = valid[row::2, col::2]
            if not phase_data.size:
                continue
            channel = channels[phase]
            if not isinstance(channel, dict):
                raise ValueError("invalid phase model")
            interval = channel.get("usable_range") or channel.get("observed_range")
            if (
                not isinstance(interval, list)
                or len(interval) != 2
                or any(
                    isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x)
                    for x in interval
                )
                or interval[0] < 0
                or interval[0] >= interval[1]
            ):
                raise ValueError("valid per-phase usable range required")
            pilot = median_filter(phase_data, size=3, mode="nearest")
            pilot_valid = minimum_filter(
                phase_valid.astype(np.uint8), size=3, mode="nearest"
            ).astype(bool)
            if model["model_type"] == "poisson_gaussian":
                a, b = channel.get("a"), channel.get("b")
                if any(
                    isinstance(v, bool)
                    or not isinstance(v, (int, float))
                    or not math.isfinite(v)
                    or v < 0
                    for v in (a, b)
                ):
                    raise ValueError("invalid noise coefficients")
                with np.errstate(over="ignore", invalid="ignore"):
                    v = a * np.maximum(pilot, 0) + b
            else:
                b = channel.get("variance")
                if (
                    isinstance(b, bool)
                    or not isinstance(b, (int, float))
                    or not math.isfinite(b)
                    or b < 0
                ):
                    raise ValueError("invalid constant variance")
                v = np.full(phase_data.shape, b, dtype=np.float64)
            phase_support = (
                phase_valid
                & pilot_valid
                & (pilot >= interval[0])
                & (pilot <= interval[1])
                & np.isfinite(v)
                & (v > 0)
            )
            variance[row::2, col::2] = np.where(phase_support, v, 0)
            support[row::2, col::2] = phase_support

    if not support.any():
        return {
            "status": "bypass",
            "reason": "NO_SUPPORTED_PIXELS",
            "image": raw.mosaic,
            "configuration": asdict(config),
            "filtered_pixels": 0,
        }
    numerator = mosaic.copy()
    weights = np.ones(mosaic.shape, dtype=np.float64)
    neighbor_count = np.zeros(mosaic.shape, dtype=np.int32)
    area = config.patch_size_raw**2
    required = math.ceil(area * config.min_patch_support)
    height, width = mosaic.shape
    for dy in range(-config.search_radius_raw, config.search_radius_raw + 1, 2):
        for dx in range(-config.search_radius_raw, config.search_radius_raw + 1, 2):
            if dy == 0 and dx == 0:
                continue
            if cancelled is not None and cancelled():
                raise InterruptedError("CFA denoising cancelled")
            y0, y1 = max(0, -dy), min(height, height - dy)
            x0, x1 = max(0, -dx), min(width, width - dx)
            if y0 >= y1 or x0 >= x1:
                continue
            current = np.s_[y0:y1, x0:x1]
            neighbor = np.s_[y0 + dy : y1 + dy, x0 + dx : x1 + dx]
            both = support[current] & support[neighbor]
            local = np.zeros(mosaic.shape, dtype=np.float64)
            count = np.zeros(mosaic.shape, dtype=np.float64)
            with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
                delta = mosaic[current] - mosaic[neighbor]
                denom = variance[current] + variance[neighbor]
                both &= np.isfinite(denom) & (denom > 0)
                ratio = np.divide(delta * delta, denom, out=np.zeros_like(delta), where=both)
            both &= np.isfinite(ratio)
            local[current] = np.where(both, ratio, 0)
            count[current] = both
            sums = uniform_filter(local, size=config.patch_size_raw, mode="constant", cval=0) * area
            counts = (
                uniform_filter(count, size=config.patch_size_raw, mode="constant", cval=0) * area
            )
            # Floating averaging can put an exact integer just below its value.
            eligible = both & (counts[current] >= required - 1e-9)
            distance = np.maximum(
                np.divide(
                    sums[current], counts[current], out=np.zeros_like(sums[current]), where=eligible
                )
                - 1.0,
                0.0,
            )
            weight = np.where(eligible, np.exp(-distance / (config.h * config.h)), 0.0)
            numerator[current] += weight * mosaic[neighbor]
            weights[current] += weight
            neighbor_count[current] += weight > 0
    filtered = numerator / weights
    output = mosaic.copy()
    changed = support & (neighbor_count > 0)
    output[changed] = mosaic[changed] + config.strength * (filtered[changed] - mosaic[changed])
    if not np.isfinite(output).all():
        raise ValueError("non-finite restoration result")
    return {
        "status": "applied" if changed.any() else "bypass",
        "reason": None if changed.any() else "NO_SUPPORTED_NEIGHBORS",
        "image": output,
        "configuration": asdict(config),
        "filtered_pixels": int(changed.sum()),
        "source": resolved.get("source"),
        "model_sha256": resolved.get("model_sha256"),
    }


def denoise_cfa_tiled(
    raw: RawNoiseInput,
    resolved: dict[str, Any],
    config: NlmConfig = NlmConfig(),
    *,
    tile_size_raw: tuple[int, int] = (1024, 1024),
    max_output_bytes: int = 1_073_741_824,
    backend: str = "cpu",
    max_vram_bytes: int = 536_870_912,
    cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Reference tiling with an explicit same-phase halo and bounded output allocation."""
    if not isinstance(raw, RawNoiseInput) or not isinstance(config, NlmConfig):
        raise ValueError("validated raw input and NLM configuration required")
    if (
        not isinstance(tile_size_raw, tuple)
        or len(tile_size_raw) != 2
        or any(type(v) is not int or v <= 0 or v % 2 for v in tile_size_raw)
    ):
        raise ValueError("tile dimensions must be positive even integers")
    if type(max_output_bytes) is not int or max_output_bytes <= 0:
        raise ValueError("max_output_bytes must be a positive integer")
    if backend not in ("cpu", "gpu"):
        raise ValueError("backend must be cpu or gpu")
    if type(max_vram_bytes) is not int or max_vram_bytes <= 0:
        raise ValueError("max_vram_bytes must be a positive integer")
    if (
        config.strength == 0
        or config.search_radius_raw == 0
        or not isinstance(resolved, dict)
        or resolved.get("status") != "usable"
    ):
        return denoise_cfa(raw, resolved, config, cancelled=cancelled)
    if cancelled is not None and cancelled():
        raise InterruptedError("CFA denoising cancelled")
    height, width = raw.mosaic.shape
    output_bytes = height * width * np.dtype(np.float64).itemsize
    if output_bytes > max_output_bytes:
        raise ValueError("output exceeds configured byte budget")
    halo = config.search_radius_raw + config.patch_size_raw // 2 + 2
    halo += halo % 2
    tile_h, tile_w = tile_size_raw
    max_height = min(height, tile_h + 2 * halo)
    max_width = min(width, tile_w + 2 * halo)
    if max_height * max_width > config.max_pixels:
        raise ValueError("expanded tile exceeds configured NLM pixel budget")
    output = np.empty((height, width), dtype=np.float64)
    changed = 0
    tile_count = 0
    gpu_pool_peak = 0
    for y in range(0, height, tile_h):
        for x in range(0, width, tile_w):
            if cancelled is not None and cancelled():
                raise InterruptedError("CFA denoising cancelled")
            y1, x1 = min(height, y + tile_h), min(width, x + tile_w)
            y0h, x0h = max(0, y - halo), max(0, x - halo)
            y1h, x1h = min(height, y1 + halo), min(width, x1 + halo)
            selection = np.s_[y0h:y1h, x0h:x1h]
            domain = RawDomain(
                raw.domain.domain_id,
                raw.domain.layout.cropped((x0h, y0h)),
                raw.domain.denominators,
                raw.domain.black_levels_dn,
                (raw.domain.visible_origin[0] + x0h, raw.domain.visible_origin[1] + y0h),
            )
            crop = RawNoiseInput(
                raw.mosaic[selection],
                domain,
                raw.acquisition,
                raw.valid_mask[selection],
                raw.saturation_mask[selection],
                raw.capture_sha256,
                defect_mask=None if raw.defect_mask is None else raw.defect_mask[selection],
                near_saturation_mask=None
                if raw.near_saturation_mask is None
                else raw.near_saturation_mask[selection],
                black_clipped_mask=None
                if raw.black_clipped_mask is None
                else raw.black_clipped_mask[selection],
            )
            if backend == "gpu":
                from sensor_noise_core.gpu import denoise_cfa_gpu

                tile = denoise_cfa_gpu(
                    crop, resolved, config, max_vram_bytes=max_vram_bytes, cancelled=cancelled
                )
            else:
                tile = denoise_cfa(crop, resolved, config, cancelled=cancelled)
            gpu_pool_peak = max(gpu_pool_peak, tile.get("gpu_pool_allocated_bytes", 0))
            interior = tile["image"][y - y0h : y1 - y0h, x - x0h : x1 - x0h]
            output[y:y1, x:x1] = interior
            changed += int(np.count_nonzero(interior != raw.mosaic[y:y1, x:x1]))
            tile_count += 1
    return {
        "status": "applied" if changed else "bypass",
        "reason": None if changed else "NO_CHANGED_PIXELS",
        "image": output,
        "configuration": asdict(config),
        "filtered_pixels": changed,
        "source": resolved.get("source"),
        "model_sha256": resolved.get("model_sha256"),
        "tiling": {
            "tile_size_raw": list(tile_size_raw),
            "halo_raw": halo,
            "tile_count": tile_count,
            "max_output_bytes": max_output_bytes,
            "backend": backend,
            "max_vram_bytes": max_vram_bytes if backend == "gpu" else None,
            "max_gpu_pool_allocated_bytes": gpu_pool_peak if backend == "gpu" else None,
        },
    }
