"""Mild multiscale sharpening of the luminance with noise and halo protection.

``Y`` of XYZ D50 is encoded with the CIE lightness curve (reversible, never clipped) and
split into two fine à trous scales (B3 spline). A scale is reinforced only where its local
RMS exceeds ``noise_threshold`` times the noise, overshoot is limited to the local minimum
and maximum, the local mean of linear ``Y`` is kept, and XYZ is scaled by ``Y'/Y`` so
chromaticity does not change.

The noise is the smaller of two upper bounds: what the smooth areas of the image show
(texture inflates it) and, when the capture has a noise model, that model carried through
the same development (denoising makes it too high). Every filter is local, so a crop with
``MARGIN`` pixels around it gives the same values as the whole image when it is given the
noise estimate of the whole image.
"""

# The array module (NumPy or CuPy) is chosen at run time, so its results are untyped.
# mypy: disable-error-code="no-any-return"

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.execution.backend import array_modules
from scientific_raw.execution.parallel import run_tiles
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)

METHODS = ("multiscale",)
MAX_BAND_GAIN = 1.0  # a reinforced scale is at most (1 + amount * MAX_BAND_GAIN) times itself
LIMITS = {
    "amount": (0.0, 1.0),
    "radius": (0.5, 2.0),
    "noise_threshold": (0.0, 5.0),
    "halo_limit": (0.0, 1.0),
}
MARGIN = 16  # reach of every filter, in pixels, with room to spare
_STRIP = 256
_TILE = 32
_Y_FLOOR = 1e-4  # below this the ratio Y'/Y is meaningless
_PROTECTION = 9  # neighbourhood of clipped or invalid pixels left untouched
_KERNEL = np.array([1.0, 4.0, 6.0, 4.0, 1.0]) / 16.0


@dataclass(frozen=True)
class SharpenSettings:
    amount: float = 0.0
    method: str = "multiscale"
    radius: float = 1.0
    noise_threshold: float = 2.0
    halo_limit: float = 0.8

    def __post_init__(self) -> None:
        if self.method not in METHODS:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, f"Sharpening method must be one of {METHODS}"
            )
        for name, (low, high) in LIMITS.items():
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not np.isfinite(value)
                or not low <= value <= high
            ):
                raise ScientificRawError(
                    ErrorCode.INVALID_PARAMETER,
                    f"Sharpening {name} must be between {low} and {high}",
                )

    def band_weights(self) -> tuple[float, float]:
        """Share of the 1 px and 2 px scales; a larger radius moves towards the second."""
        if self.radius <= 1.0:
            return 1.0, self.radius - 0.5
        return 1.0 - 0.5 * (self.radius - 1.0), 0.5 + 0.5 * (self.radius - 1.0)


def perceptual(y: np.ndarray) -> np.ndarray:
    """CIE L*/100, extended linearly below black and by the cube root above white."""
    xp, _ = array_modules(y)
    return xp.where(
        y > 216 / 24389, 1.16 * xp.cbrt(xp.maximum(y, 216 / 24389)) - 0.16, y * (24389 / 2700)
    )


def linear(p: np.ndarray) -> np.ndarray:
    xp, _ = array_modules(p)
    return xp.where(p > 0.08, ((xp.maximum(p, 0.08) + 0.16) / 1.16) ** 3, p * (2700 / 24389))


def _blur(image: np.ndarray, step: int) -> np.ndarray:
    xp, ndi = array_modules(image)
    kernel = xp.zeros(4 * step + 1)
    kernel[::step] = xp.asarray(_KERNEL)
    return ndi.correlate1d(
        ndi.correlate1d(image, kernel, axis=0, mode="reflect"), kernel, axis=1, mode="reflect"
    )


def _bands(y: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Encoded luminance, its two finest scales and the remaining smooth image."""
    xp, _ = array_modules(y)
    finite = xp.nan_to_num(y.astype(xp.float64), posinf=0.0, neginf=0.0)
    p = perceptual(finite).astype(xp.float32)
    first = _blur(p, 1)
    second = _blur(first, 2)
    return p, p - first, first - second, second


@dataclass(frozen=True)
class NoiseEstimate:
    """Noise of each scale against the lightness level, measured on smooth tiles."""

    level: tuple[float, ...]
    sigma: tuple[tuple[float, float], ...]
    source: str = "smooth_tiles_of_the_image"

    def at(self, level: np.ndarray, scale: int) -> np.ndarray:
        xp, _ = array_modules(level)
        sigma = xp.asarray([s[scale] for s in self.sigma])
        return xp.interp(level, xp.asarray(self.level), sigma).astype(xp.float32)

    def bounded_by(self, floor: NoiseEstimate) -> NoiseEstimate:
        """Smaller of both at every level; ``floor`` comes from the camera noise model."""
        levels = np.array(sorted({*self.level, *floor.level}))
        sigma = np.stack(
            [np.minimum(self.at(levels, k), floor.at(levels, k)) for k in (0, 1)], axis=1
        )
        return NoiseEstimate(
            tuple(float(v) for v in levels),
            tuple((float(a), float(b)) for a, b in sigma),
            f"{floor.source}+smooth_tiles_of_the_image",
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "unit": "cie_lightness_over_100",
            "level": list(self.level),
            "sigma_per_scale": [list(s) for s in self.sigma],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NoiseEstimate:
        level = tuple(float(v) for v in data["level"])
        sigma = tuple((float(a), float(b)) for a, b in data["sigma_per_scale"])
        values = np.array([*level, *(v for pair in sigma for v in pair)])
        if (
            not level
            or len(level) != len(sigma)
            or not np.isfinite(values).all()
            or any(b < a for a, b in zip(level, level[1:], strict=False))
        ):
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Invalid noise estimate")
        return cls(level, sigma, str(data.get("source", "given")))


def _strips(height: int) -> list[tuple[int, int, int, int]]:
    """``(start, end, low, high)`` rows: the strip and the strip with its margin."""
    return [
        (
            start,
            min(start + _STRIP, height),
            max(0, start - MARGIN),
            min(height, start + _STRIP + MARGIN),
        )
        for start in range(0, height, _STRIP)
    ]


def _over_strips(work: Callable[..., None], count: int, device: str) -> None:
    """``work(index, xp, host)`` for every strip: CPU threads, or one after another on CUDA."""
    if device != "gpu":
        run_tiles(work, range(count))
        return
    from scientific_raw.execution import gpu_kernels

    with gpu_kernels.device() as cp:
        for index in range(count):
            work(index, cp, cp.asnumpy)


def estimate_noise(
    y: np.ndarray,
    protected: np.ndarray | None = None,
    cancelled: Callable[[], None] | None = None,
    device: str = "cpu",
) -> NoiseEstimate:
    """10th percentile, per lightness bin, of the robust deviation of each tile."""
    strips = _strips(y.shape[0])
    measured: list[tuple[np.ndarray, np.ndarray] | None] = [None] * len(strips)

    def measure(index: int, xp: Any = np, host: Callable[[Any], np.ndarray] = np.asarray) -> None:
        start, end, low, high = strips[index]
        if cancelled is not None:
            cancelled()
        rows, columns = (end - start) // _TILE, y.shape[1] // _TILE
        if not rows or not columns:
            return
        _, first, second, smooth = _bands(xp.asarray(y[low:high]))

        def tiles(image: np.ndarray) -> np.ndarray:
            part = image[start - low : start - low + rows * _TILE, : columns * _TILE]
            return (
                part.reshape(rows, _TILE, columns, _TILE)
                .swapaxes(1, 2)
                .reshape(rows * columns, _TILE * _TILE)
            )

        medians = [xp.median(xp.abs(tiles(band)), axis=1) for band in (first, second)]
        deviation = host(xp.stack(medians, axis=1)) / 0.6745
        smooth = host(smooth)  # its means stay on the CPU: they set the levels of the table
        usable = deviation[:, 0] > 0  # perfectly constant tiles are padding, not noise
        if protected is not None:
            usable &= ~tiles(protected[low:high]).any(axis=1)
        measured[index] = (tiles(smooth).mean(axis=1)[usable], deviation[usable])

    _over_strips(measure, len(strips), device)
    levels = [m[0] for m in measured if m is not None]
    sigmas = [m[1] for m in measured if m is not None]
    if not levels or not sum(len(v) for v in levels):
        return NoiseEstimate((0.5,), ((0.0, 0.0),))
    level = np.concatenate(levels)
    sigma = np.concatenate(sigmas)
    order = np.argsort(level, kind="stable")
    bins = np.array_split(order, max(1, min(8, len(order) // 32)))
    centres = [float(np.median(level[b])) for b in bins]
    values = [np.percentile(sigma[b], 10, axis=0) for b in bins]
    return NoiseEstimate(tuple(centres), tuple((float(a), float(b)) for a, b in values))


def _ratio(
    y: np.ndarray, settings: SharpenSettings, noise: NoiseEstimate, protected: np.ndarray | None
) -> np.ndarray:
    """``Y'/Y`` of one block; exactly 1 where nothing may or needs to change."""
    xp, ndi = array_modules(y)
    p, first, second, smooth = _bands(y)
    delta = xp.zeros_like(p)
    for scale, (band, weight) in enumerate(
        zip((first, second), settings.band_weights(), strict=True)
    ):
        if not weight:
            continue
        gate: Any = 1.0
        if settings.noise_threshold:
            threshold = settings.noise_threshold * noise.at(smooth, scale)
            rms = xp.sqrt(xp.maximum(ndi.uniform_filter(band * band, 5, mode="reflect"), 0.0))
            gate = xp.clip(rms / xp.maximum(threshold, 1e-9) - 1.0, 0.0, 1.0)
        delta += np.float32(settings.amount * MAX_BAND_GAIN * weight) * gate * band
    q = p + delta
    size = 3 if settings.radius <= 1.0 else 5
    halo = np.float32(settings.halo_limit)
    q = q - halo * xp.maximum(q - ndi.maximum_filter(p, size, mode="reflect"), 0.0)
    q = q + halo * xp.maximum(ndi.minimum_filter(p, size, mode="reflect") - q, 0.0)

    usable = xp.isfinite(y) & (y > _Y_FLOOR)
    if protected is not None:
        usable &= ~ndi.maximum_filter(protected, size=_PROTECTION, mode="reflect")
    before = linear(p)
    change = xp.where(usable, linear(q) - before, 0.0).astype(xp.float32)
    # Undoing the curve turns symmetric detail into a brighter mean; take that local bias out.
    change -= _blur(_blur(change, 1), 2)
    usable &= change != 0
    return xp.where(usable, xp.maximum(1.0 + change / xp.where(usable, before, 1.0), 0.0), 1.0)


def sharpen_xyz(
    xyz: np.ndarray,
    settings: SharpenSettings,
    *,
    protected: np.ndarray | None = None,
    noise: NoiseEstimate | None = None,
    cancelled: Callable[[], None] | None = None,
    device: str = "cpu",
) -> tuple[np.ndarray, dict[str, Any]]:
    """Sharpen an ``(H, W, 3)`` XYZ image; ``amount=0`` returns the input itself.

    ``protected`` marks clipped or invalid pixels. Pass ``noise`` to process a crop
    exactly as part of its image; otherwise it is estimated from ``xyz``.
    """
    if xyz.ndim != 3 or xyz.shape[2] != 3:
        raise ScientificRawError(ErrorCode.UNSUPPORTED_INPUT, "Sharpening needs an XYZ image")
    if protected is not None and protected.shape != xyz.shape[:2]:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, "The protection mask does not match the image"
        )
    if settings.amount == 0:
        return xyz, {**asdict(settings), "applied": False}
    y = xyz[..., 1]
    if noise is None:
        noise = estimate_noise(y, protected, cancelled, device)
    out = np.empty_like(xyz)
    strips = _strips(xyz.shape[0])
    counts, totals = [0] * len(strips), [0.0] * len(strips)

    def enhance(index: int, xp: Any = np, host: Callable[[Any], np.ndarray] = np.asarray) -> None:
        start, end, low, high = strips[index]
        if cancelled is not None:
            cancelled()
        mask = None if protected is None else xp.asarray(protected[low:high])
        ratio = _ratio(xp.asarray(y[low:high]), settings, noise, mask)
        # Only the gain comes back from the device: a third of the data of the image.
        ratio = host(ratio[start - low : end - low])
        out[start:end] = xyz[start:end] * ratio[..., None]
        counts[index] = int(np.count_nonzero(ratio != 1.0))
        totals[index] = float(np.abs(ratio - 1.0).sum(dtype=np.float64))

    _over_strips(enhance, len(strips), device)
    changed, total = sum(counts), sum(totals)
    pixels = xyz.shape[0] * xyz.shape[1]
    return out, {
        **asdict(settings),
        "applied": True,
        "noise_estimate": noise.as_dict(),
        "changed_fraction": changed / pixels,
        "mean_absolute_ratio_change": total / pixels,
    }


def _protected_mask(masks: MaskSet | None) -> np.ndarray | None:
    protected = None
    if masks is not None:
        for name in ("saturated", "near_saturated", "invalid"):
            mask = getattr(masks, name)
            if mask is None:
                continue
            flat = mask.any(axis=-1) if mask.ndim == 3 else mask
            protected = flat.copy() if protected is None else protected | flat
    return protected


class SharpenOperator:
    """Authorized sharpening of XYZ D50 luminance, after tone and before resampling."""

    descriptor = OperatorDescriptor(
        operator_id="detail.sharpen",
        version="1.0.0",
        category="detail",
        input_domains=(Domain.XYZ_D50,),
        output_domain=Domain.XYZ_D50,
        supported_layouts=(Layout.XYZ,),
        allowed_params=(
            "amount",
            "method",
            "radius",
            "noise_threshold",
            "halo_limit",
            "noise_model",
            "authorized",
        ),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="sharpen",
        apply_once=True,
        inventory_ref="inventory/operators/detail.sharpen.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    @staticmethod
    def _settings(params: dict[str, Any]) -> SharpenSettings:
        return SharpenSettings(
            **{k: v for k, v in params.items() if k not in ("authorized", "noise_model")}
        )

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        if params.get("authorized") is not True or context.mode != "standard":
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.CORRECTION_NOT_AUTHORIZED,
                        "Sharpening requires authorization and calibrated mode",
                    ),
                ),
            )
        try:
            self._settings(params)
            if params.get("noise_model") is not None:
                NoiseEstimate.from_dict(params["noise_model"])
        except (ScientificRawError, TypeError, KeyError, ValueError) as exc:
            error = (
                exc
                if isinstance(exc, ScientificRawError)
                else ScientificRawError(ErrorCode.INVALID_PARAMETER, str(exc))
            )
            return ValidationReport(valid=False, errors=(error,))
        return report

    def plan(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                **asdict(self._settings(params)),
                "noise_model": params.get("noise_model"),
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=buffer.descriptor.dtype,
            estimated_memory_bytes=int(buffer.data.nbytes),
        )

    def execute(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> OperatorResult:
        self.plan(buffer, params, context)
        token = context.metadata.get("cancellation_token")
        check = getattr(token, "check", None)
        settings = self._settings(params)
        protected = _protected_mask(buffer.masks)
        # Measured even with amount 0, so the loupe can ask for the estimate of the image.
        device = "gpu" if context.metadata.get("device") == "gpu" else "cpu"
        noise = estimate_noise(buffer.data[..., 1], protected, check, device)
        if params.get("noise_model") is not None:
            noise = noise.bounded_by(NoiseEstimate.from_dict(params["noise_model"]))
        out, diagnostics = sharpen_xyz(
            buffer.data,
            settings,
            protected=protected,
            noise=noise,
            cancelled=check,
            device=device,
        )
        diagnostics["noise_estimate"] = noise.as_dict()
        if device == "gpu":
            from scientific_raw.execution import gpu_kernels

            diagnostics |= gpu_kernels.gpu_diagnostics()
        masks = buffer.masks
        result = ImageBuffer(
            data=out,
            descriptor=buffer.descriptor,
            masks=MaskSet(
                saturated=masks.saturated if masks else None,
                invalid=masks.invalid if masks else None,
                near_saturated=masks.near_saturated if masks else None,
                negative=(out < 0).any(axis=-1),
            ),
            applied_operations=(*buffer.applied_operations, "detail.sharpen@1.0.0"),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=result,
            diagnostics=diagnostics,
            applied_correction_id=self.descriptor.correction_id,
        )
