"""Optional rendering layers of a profile (LookTable, tone curve) and baseline exposure.

DNG order: matrix and HueSatMap, then exposure, then LookTable, then tone curve. Every layer is off
by default and needs calibrated mode, because it changes the colorimetry on purpose.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from scientific_raw.color.hue_sat_map import (
    PROPHOTO_TO_XYZ_D50,
    XYZ_D50_TO_PROPHOTO,
    apply_hue_sat_table,
)
from scientific_raw.color.profile import ProfileDefinition
from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.parallel import negative_mask
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)

_TAG_BASELINE_EXPOSURE = 50730
_ROWS = 256


def require_rendering_layers(
    profile: ProfileDefinition, look_table: bool, tone_curve: bool
) -> None:
    """Refuse a requested layer whose data the profile source does not deliver."""
    missing = []
    if look_table and profile.has_look_table and profile.look_table is None:
        missing.append("LookTable")
    if tone_curve and profile.has_non_identity_tone_curve and profile.tone_curve is None:
        missing.append("ToneCurve")
    if missing:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_PROFILE_TAG,
            f"The color source does not provide the data of {' and '.join(missing)}; use a DCP or disable it",
        )


def active_layers(
    profile: ProfileDefinition | None, look_table: bool, tone_curve: bool
) -> tuple[bool, bool]:
    """Which of the requested layers the profile actually has."""
    if profile is None:
        return False, False
    require_rendering_layers(profile, look_table, tone_curve)
    return bool(look_table and profile.look_table), bool(tone_curve and profile.tone_curve)


def spline_curve(points: tuple[float, ...], x: np.ndarray) -> np.ndarray:
    """Natural cubic spline through the DNG (input, output) pairs."""
    xs = np.asarray(points[0::2], dtype=np.float64)
    ys = np.asarray(points[1::2], dtype=np.float64)
    if (
        len(points) % 2
        or len(xs) < 2
        or not np.all(np.isfinite(points))
        or np.any(np.diff(xs) <= 0)
    ):
        raise ScientificRawError(ErrorCode.INCOMPLETE_PROFILE_PAYLOAD, "Invalid profile tone curve")
    n = len(xs)
    h = np.diff(xs)
    system = np.eye(n)
    rhs = np.zeros(n)
    for i in range(1, n - 1):
        system[i, i - 1 : i + 2] = h[i - 1], 2.0 * (h[i - 1] + h[i]), h[i]
        rhs[i] = 6.0 * ((ys[i + 1] - ys[i]) / h[i] - (ys[i] - ys[i - 1]) / h[i - 1])
    second = np.linalg.solve(system, rhs)
    index = np.clip(np.searchsorted(xs, x, side="right") - 1, 0, n - 2)
    step = h[index]
    a = (xs[index + 1] - x) / step
    b = 1.0 - a
    return (
        a * ys[index]
        + b * ys[index + 1]
        + ((a**3 - a) * second[index] + (b**3 - b) * second[index + 1]) * step**2 / 6.0
    )


def apply_profile_tone_curve(xyz: np.ndarray, points: tuple[float, ...]) -> np.ndarray:
    """Hue-preserving DNG tone curve in linear ProPhoto RGB.

    The curve shapes the largest and smallest channel and the middle one keeps its relative place.
    Above 1 the response continues in proportion to the curve's end, so highlights are not clipped.
    """
    rgb = np.asarray(xyz, dtype=np.float64) @ XYZ_D50_TO_PROPHOTO.T
    low = rgb.min(axis=-1)
    high = rgb.max(axis=-1)

    def curve(value: np.ndarray) -> np.ndarray:
        inside = spline_curve(points, np.clip(value, 0.0, 1.0))
        end = float(spline_curve(points, np.float64(1.0)))
        return np.where(value > 1.0, value * end, np.where(value < 0.0, value, inside))

    new_low, new_high = curve(low), curve(high)
    spread = high - low
    scale = np.where(
        spread > 1e-12, (new_high - new_low) / np.where(spread > 1e-12, spread, 1.0), 0.0
    )
    out = new_low[..., None] + (rgb - low[..., None]) * scale[..., None]
    return (out @ PROPHOTO_TO_XYZ_D50.T).astype(xyz.dtype)


def apply_rendering_layers(
    xyz: np.ndarray, profile: ProfileDefinition, look_table: bool, tone_curve: bool
) -> np.ndarray:
    """LookTable and then tone curve on XYZ D50 pixels of shape (rows, columns, 3)."""
    out = np.empty_like(xyz)
    for start in range(0, xyz.shape[0], _ROWS):
        block = xyz[start : start + _ROWS]
        if look_table:
            block = apply_hue_sat_table(block, profile.look_table)
        if tone_curve:
            block = apply_profile_tone_curve(block, profile.tone_curve)
        out[start : start + _ROWS] = block
    return out


def _dng_baseline_exposure(raw_path: Path) -> float | None:
    if raw_path.suffix.lower() != ".dng":
        return None
    import tifffile

    try:
        with tifffile.TiffFile(raw_path) as tiff:
            tag = tiff.pages[0].tags.get(_TAG_BASELINE_EXPOSURE)
            if tag is None:
                return None
            value: Any = tag.value
            number = value[0] / value[1] if isinstance(value, tuple) else float(value)
    except (OSError, ValueError, ZeroDivisionError, tifffile.TiffFileError):
        return None
    return float(number) if np.isfinite(number) else None


def camera_baseline_exposure(
    raw_path: Path | None, make: str | None, model: str | None, snapshot: dict[str, Any] | None
) -> tuple[float, str]:
    """BaselineExposure of the capture: the DNG's own tag, else the database value of the camera."""
    from scientific_raw.catalog.snapshot import catalog_baseline_exposure

    if raw_path is not None:
        value = _dng_baseline_exposure(raw_path)
        if value is not None:
            return value, "dng"
    if not make or not model:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "BaselineExposure requires a RAW that identifies the camera",
        )
    section, origin = catalog_baseline_exposure(make, model, snapshot=snapshot)
    return float(section["baseline_exposure"]), origin


class ProfileLookOperator:
    """LookTable and tone curve of the resolved profile, on XYZ D50."""

    descriptor = OperatorDescriptor(
        operator_id="color.profile_look",
        version="1.0.0",
        category="color",
        input_domains=(Domain.XYZ_D50,),
        output_domain=Domain.XYZ_D50,
        supported_layouts=(Layout.XYZ,),
        allowed_params=("profile", "look_table", "tone_curve", "authorized"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="profile_look",
        apply_once=True,
        inventory_ref="inventory/operators/color.profile_look.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: Any
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        if not params.get("authorized") or context.mode != "standard":
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.CORRECTION_NOT_AUTHORIZED,
                        "LookTable and tone curve require standard (Fine Tuning) mode",
                    ),
                ),
            )
        if not isinstance(params.get("profile"), ProfileDefinition):
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.MISSING_CALIBRATION_CONTEXT, "The resolved profile is missing"
                    ),
                ),
            )
        return report

    def plan(self, buffer: ImageBuffer, params: dict[str, Any], context: Any) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "look_table": bool(params.get("look_table")),
                "tone_curve": bool(params.get("tone_curve")),
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=buffer.descriptor.dtype,
            estimated_memory_bytes=int(buffer.data.nbytes),
        )

    def execute(self, buffer: ImageBuffer, params: dict[str, Any], context: Any) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        out = apply_rendering_layers(buffer.data, params["profile"], **plan.resolved_params)
        masks = buffer.masks
        result = ImageBuffer(
            data=out,
            descriptor=buffer.descriptor,
            masks=MaskSet(
                saturated=masks.saturated if masks else None,
                invalid=masks.invalid if masks else None,
                near_saturated=masks.near_saturated if masks else None,
                negative=negative_mask(out),
            ),
            applied_operations=(*buffer.applied_operations, "color.profile_look@1.0.0"),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=result,
            diagnostics=plan.resolved_params,
            applied_correction_id=self.descriptor.correction_id,
        )
