"""Optional CuPy float32 CFA-NLM backend; explicit budgets and no fallback."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

import numpy as np

from sensor_noise_core.domain import PHASES
from sensor_noise_core.resolve import _validate_manual
from sensor_noise_core.restoration import NlmConfig
from sensor_noise_core.types import RawNoiseInput


def denoise_cfa_gpu(
    raw: RawNoiseInput,
    resolved: dict[str, Any],
    config: NlmConfig = NlmConfig(),  # noqa: B008 - frozen dataclass
    *,
    max_vram_bytes: int = 536_870_912,
    cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Use a per-call CuPy allocator with a hard allocation-pool limit."""
    if (
        not isinstance(raw, RawNoiseInput)
        or not isinstance(config, NlmConfig)
        or config.strength == 0
        or config.search_radius_raw == 0
        or not isinstance(resolved, dict)
        or resolved.get("status") != "usable"
    ):
        return _denoise_cfa_gpu_impl(
            raw, resolved, config, max_vram_bytes=max_vram_bytes, cancelled=cancelled
        )
    if type(max_vram_bytes) is not int or max_vram_bytes <= 0:
        raise ValueError("max_vram_bytes must be a positive integer")
    try:
        import cupy as cp
    except ImportError as exc:
        raise RuntimeError("CuPy CUDA backend is unavailable") from exc
    pool = cp.cuda.MemoryPool()
    pool.set_limit(size=max_vram_bytes)
    with cp.cuda.using_allocator(pool.malloc):
        try:
            result = _denoise_cfa_gpu_impl(
                raw, resolved, config, max_vram_bytes=max_vram_bytes, cancelled=cancelled
            )
            result["gpu_pool_allocated_bytes"] = int(pool.total_bytes())
            return result
        finally:
            cp.cuda.get_current_stream().synchronize()
            pool.free_all_blocks()


def _denoise_cfa_gpu_impl(
    raw: RawNoiseInput,
    resolved: dict[str, Any],
    config: NlmConfig = NlmConfig(),  # noqa: B008 - frozen dataclass
    *,
    max_vram_bytes: int = 536_870_912,
    cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Compute on CUDA float32; fails explicitly if CUDA, budget or output is invalid."""
    if not isinstance(raw, RawNoiseInput) or not isinstance(config, NlmConfig):
        raise ValueError("validated raw input and NLM configuration required")
    if config.strength == 0 or config.search_radius_raw == 0:
        return {
            "status": "bypass",
            "reason": "DISABLED",
            "image": raw.mosaic,
            "configuration": asdict(config),
            "filtered_pixels": 0,
            "backend": "gpu_float32",
        }
    if not isinstance(resolved, dict) or resolved.get("status") != "usable":
        return {
            "status": "bypass",
            "reason": "NO_RELIABLE_NOISE_MODEL",
            "image": raw.mosaic,
            "configuration": asdict(config),
            "filtered_pixels": 0,
            "backend": "gpu_float32",
        }
    if raw.mosaic.size > config.max_pixels:
        raise ValueError("image exceeds configured NLM pixel budget")
    if type(max_vram_bytes) is not int or max_vram_bytes <= 0:
        raise ValueError("max_vram_bytes must be a positive integer")
    try:
        import cupy as cp
        from cupyx.scipy.ndimage import median_filter, minimum_filter, uniform_filter
    except ImportError as exc:
        raise RuntimeError("CuPy CUDA backend is unavailable") from exc
    free_bytes, _ = cp.cuda.runtime.memGetInfo()
    # Conservative planning estimate; the actual allocator may still reject a request.
    estimated = int(raw.mosaic.size * 160)
    if estimated > max_vram_bytes or estimated > free_bytes:
        raise ValueError("GPU working set exceeds configured VRAM budget")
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
    if cancelled is not None and cancelled():
        raise InterruptedError("CFA denoising cancelled")
    image = cp.asarray(raw.mosaic, dtype=cp.float32)
    image64 = cp.asarray(raw.mosaic, dtype=cp.float64)
    if not bool(cp.isfinite(image).all().item()):
        raise ValueError("CFA is outside finite float32 range")
    valid = cp.asarray(raw.valid_mask) & ~cp.asarray(raw.saturation_mask)
    for mask in (raw.defect_mask, raw.near_saturation_mask, raw.black_clipped_mask):
        if mask is not None:
            valid &= ~cp.asarray(mask)
    variance = cp.zeros(image.shape, dtype=cp.float32)
    support = cp.zeros(image.shape, dtype=cp.bool_)
    for row in range(2):
        for col in range(2):
            if cancelled is not None and cancelled():
                raise InterruptedError("CFA denoising cancelled")
            phase = raw.domain.layout.pattern[row][col]
            values = image[row::2, col::2]
            if not values.size:
                continue
            channel = channels[phase]
            interval = (
                (channel.get("usable_range") or channel.get("observed_range"))
                if isinstance(channel, dict)
                else None
            )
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
            # Evaluate range membership in reference precision: float32 rounding
            # must never expand a model's authorized signal interval.
            pilot = median_filter(image64[row::2, col::2], size=3, mode="nearest")
            pilot_valid = minimum_filter(
                valid[row::2, col::2].astype(cp.uint8), size=3, mode="nearest"
            ).astype(cp.bool_)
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
                v = a * cp.maximum(pilot, 0) + b
            else:
                b = channel.get("variance")
                if (
                    isinstance(b, bool)
                    or not isinstance(b, (int, float))
                    or not math.isfinite(b)
                    or b < 0
                ):
                    raise ValueError("invalid constant variance")
                v = cp.full(values.shape, b, dtype=cp.float64)
            v32 = v.astype(cp.float32)
            usable = (
                valid[row::2, col::2]
                & pilot_valid
                & (pilot >= interval[0])
                & (pilot <= interval[1])
                & cp.isfinite(v)
                & (v > 0)
                & cp.isfinite(v32)
                & (v32 > 0)
            )
            variance[row::2, col::2] = cp.where(usable, v32, 0)
            support[row::2, col::2] = usable
    if not bool(cp.any(support).item()):
        return {
            "status": "bypass",
            "reason": "NO_SUPPORTED_PIXELS",
            "image": raw.mosaic,
            "configuration": asdict(config),
            "filtered_pixels": 0,
            "backend": "gpu_float32",
        }
    numerator = image.copy()
    weights = cp.ones(image.shape, dtype=cp.float32)
    neighbors = cp.zeros(image.shape, dtype=cp.int32)
    area = config.patch_size_raw**2
    required = math.ceil(area * config.min_patch_support)
    height, width = image.shape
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
            here = np.s_[y0:y1, x0:x1]
            there = np.s_[y0 + dy : y1 + dy, x0 + dx : x1 + dx]
            both = support[here] & support[there]
            delta = image[here] - image[there]
            denom = variance[here] + variance[there]
            both &= cp.isfinite(denom) & (denom > 0)
            safe_denom = cp.where(both, denom, 1)
            ratio = delta * delta / safe_denom
            both &= cp.isfinite(ratio)
            local = cp.zeros(image.shape, dtype=cp.float32)
            count = cp.zeros(image.shape, dtype=cp.float32)
            local[here] = cp.where(both, ratio, 0)
            count[here] = both
            sums = uniform_filter(local, size=config.patch_size_raw, mode="constant", cval=0) * area
            counts = (
                uniform_filter(count, size=config.patch_size_raw, mode="constant", cval=0) * area
            )
            eligible = both & (counts[here] >= required - 1e-5)
            distance = cp.maximum(
                cp.where(eligible, sums[here] / cp.maximum(counts[here], 1), 0) - 1, 0
            )
            weight = cp.where(eligible, cp.exp(-distance / (config.h * config.h)), 0)
            numerator[here] += weight * image[there]
            weights[here] += weight
            neighbors[here] += weight > 0
    filtered = numerator / weights
    changed = support & (neighbors > 0)
    output = cp.where(changed, image + config.strength * (filtered - image), image)
    if not bool(cp.isfinite(output).all().item()):
        raise ValueError("non-finite GPU restoration result")
    count_changed = int(cp.count_nonzero(changed).item())
    if not count_changed:
        return {
            "status": "bypass",
            "reason": "NO_SUPPORTED_NEIGHBORS",
            "image": raw.mosaic,
            "configuration": asdict(config),
            "filtered_pixels": 0,
            "backend": "gpu_float32",
        }
    # Preserve unsupported and censored samples exactly, including values that
    # would round during the float32 device transfer.
    host_changed = cp.asnumpy(changed)
    host_computed = cp.asnumpy(output)
    host_output = np.array(raw.mosaic, dtype=np.float64, copy=True)
    host_output[host_changed] = host_computed[host_changed]
    return {
        "status": "applied",
        "reason": None,
        "image": host_output,
        "configuration": asdict(config),
        "filtered_pixels": count_changed,
        "source": resolved.get("source"),
        "model_sha256": resolved.get("model_sha256"),
        "backend": "gpu_float32",
        "estimated_vram_bytes": estimated,
    }
