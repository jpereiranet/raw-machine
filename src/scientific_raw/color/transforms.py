"""Working RGB conversions from XYZ_D50 (sRGB, ProPhoto RGB) and color.xyz_to_working_rgb."""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.color.evaluator import D50_WHITE_XYZ, _bradford_adaptation_matrix
from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.execution.parallel import map_row_blocks, negative_mask, run_tiles
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)

# CIE D65 white point (Y=1.0)
D65_WHITE_XYZ = np.array([0.95047, 1.0, 1.08883], dtype=np.float64)

# IEC 61966-2-1 XYZ_D65 -> Linear sRGB
_XYZ_D65_TO_SRGB = np.array(
    [
        [3.2404542, -1.5371385, -0.4985314],
        [-0.9692660, 1.8760108, 0.0415560],
        [0.0556434, -0.2040259, 1.0572252],
    ],
    dtype=np.float64,
)

# ISO 22028-2 / ROMM RGB (ProPhoto RGB, native D50 white point)
_XYZ_D50_TO_PROPHOTO = np.array(
    [
        [1.3459433, -0.2556075, -0.0511118],
        [-0.5445989, 1.5081673, 0.0205351],
        [0.0000000, 0.0000000, 1.2118128],
    ],
    dtype=np.float64,
)

# Adobe RGB (1998) XYZ_D65 -> Linear Adobe RGB
_XYZ_D65_TO_ADOBE_RGB = np.array(
    [
        [2.0413690, -0.5649464, -0.3446944],
        [-0.9692660, 1.8760108, 0.0415560],
        [0.0134474, -0.1183897, 1.0154096],
    ],
    dtype=np.float64,
)


def apply_working_trc(rgb: np.ndarray, color_space: str) -> np.ndarray:
    """Apply the tone response curve (TRC) for sRGB, Adobe RGB, ProPhoto RGB, or Gamma 2.2."""
    values = np.asarray(rgb)
    if values.ndim < 2 or values.size <= _TRC_PARALLEL_SAMPLES:
        return _apply_trc_block(values, color_space)
    out = np.empty_like(values)

    def _process(y0: int) -> None:
        out[y0 : y0 + _TRC_ROWS] = _apply_trc_block(values[y0 : y0 + _TRC_ROWS], color_space)

    run_tiles(_process, range(0, values.shape[0], _TRC_ROWS))
    return out


_TRC_ROWS = 256
_TRC_PARALLEL_SAMPLES = 1_000_000


def _apply_trc_block(rgb: np.ndarray, color_space: str) -> np.ndarray:
    clipped = np.clip(rgb, 0.0, None)
    if color_space == "srgb":
        out = np.where(
            clipped <= 0.0031308,
            12.92 * clipped,
            1.055 * np.power(np.maximum(clipped, 0.0031308), 1.0 / 2.4) - 0.055,
        )
        return np.asarray(out, dtype=rgb.dtype)
    if color_space == "adobe_rgb":
        return np.asarray(np.power(clipped, 256.0 / 563.0), dtype=rgb.dtype)
    if color_space == "prophoto":
        # ROMM / ProPhoto RGB TRC (gamma 1.8 with linear toe below 1/512)
        et = 1.0 / 512.0
        out = np.where(
            clipped < et,
            16.0 * clipped,
            np.power(np.maximum(clipped, et), 1.0 / 1.8),
        )
        return np.asarray(out, dtype=rgb.dtype)
    if color_space == "gamma_2_2":
        return np.asarray(np.power(clipped, 1.0 / 2.2), dtype=rgb.dtype)
    raise ScientificRawError(
        ErrorCode.INVALID_PARAMETER,
        (
            f"Unsupported TRC color_space {color_space!r}; "
            "expected 'srgb', 'adobe_rgb', 'prophoto', or 'gamma_2_2'"
        ),
    )


def xyz_d50_to_working_matrix(color_space: str) -> np.ndarray:
    """3x3 matrix from XYZ D50 to linear sRGB, Adobe RGB or ProPhoto."""
    if color_space == "prophoto":
        return _XYZ_D50_TO_PROPHOTO
    cat = _bradford_adaptation_matrix(D50_WHITE_XYZ, D65_WHITE_XYZ)
    if color_space == "srgb":
        return _XYZ_D65_TO_SRGB @ cat
    if color_space == "adobe_rgb":
        return _XYZ_D65_TO_ADOBE_RGB @ cat
    raise ScientificRawError(
        ErrorCode.INVALID_PARAMETER, f"Unsupported working color_space {color_space!r}"
    )


def xyz_d50_to_working_rgb(
    xyz_d50: np.ndarray,
    *,
    color_space: str = "srgb",
    apply_srgb_trc: bool = False,
    apply_trc: bool = False,
    dtype: str = "float64",
) -> np.ndarray:
    """Convert CIE XYZ_D50 (..., 3) to sRGB, Adobe RGB, or ProPhoto RGB (linear or with TRC)."""
    if color_space not in ("srgb", "adobe_rgb", "prophoto"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            (
                f"Unsupported working color_space {color_space!r}; "
                "expected 'srgb', 'adobe_rgb', or 'prophoto'"
            ),
        )
    use_trc = bool(apply_trc or apply_srgb_trc)
    if apply_srgb_trc and color_space != "srgb":
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "apply_srgb_trc=True is only valid for color_space='srgb'",
        )
    if dtype not in ("float64", "float32"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported dtype {dtype!r}",
        )

    arr = np.asarray(xyz_d50)
    if arr.ndim != 3:
        arr = arr.astype(np.float64, copy=False)
    if arr.shape[-1] != 3:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected last dimension 3 for XYZ_D50 input, got {arr.shape}",
        )

    mat = xyz_d50_to_working_matrix(color_space)
    if arr.ndim == 3:
        source = np.asarray(xyz_d50)  # converted per block, to avoid a full float64 copy
        out = np.empty(source.shape, dtype=dtype)

        def _block(rows: slice) -> None:
            block = np.asarray(source[rows], dtype=np.float64) @ mat.T
            out[rows] = _apply_trc_block(block, color_space) if use_trc else block

        map_row_blocks(_block, source.shape[0])
        return out
    rgb = arr @ mat.T

    if use_trc:
        rgb = apply_working_trc(rgb, color_space)

    if dtype == "float32":
        return rgb.astype(np.float32)
    return rgb


class XyzToWorkingRgbOperator:
    """Convert XYZ_D50 to WORKING_LINEAR_RGB (or display-encoded sRGB preview)."""

    descriptor = OperatorDescriptor(
        operator_id="color.xyz_to_working_rgb",
        version="1.0.0",
        category="color",
        input_domains=(Domain.XYZ_D50,),
        output_domain=Domain.WORKING_LINEAR_RGB,
        supported_layouts=(Layout.XYZ,),
        allowed_params=("color_space", "apply_srgb_trc", "apply_trc", "target_dtype"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        inventory_ref="inventory/operators/color.xyz_to_working_rgb.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        cs = str(params.get("color_space", "srgb"))
        trc_srgb = bool(params.get("apply_srgb_trc", False))
        trc_any = bool(params.get("apply_trc", False))
        if cs not in ("srgb", "adobe_rgb", "prophoto"):
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_PARAMETER,
                        f"Unsupported color_space {cs!r}",
                    ),
                ),
            )
        if trc_srgb and cs != "srgb":
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_PARAMETER,
                        "apply_srgb_trc=True is only valid for color_space='srgb'",
                    ),
                ),
            )
        _ = trc_any
        return report

    def plan(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        cs = str(params.get("color_space", "srgb"))
        trc_srgb = bool(params.get("apply_srgb_trc", False))
        trc_any = bool(params.get("apply_trc", False))
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        bytes_per_sample = 8 if target_dtype == "float64" else 4
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "color_space": cs,
                "apply_srgb_trc": trc_srgb,
                "apply_trc": bool(trc_any or trc_srgb),
                "target_dtype": target_dtype,
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(buffer.data.size * bytes_per_sample),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        cs = str(plan.resolved_params["color_space"])
        trc_srgb = bool(plan.resolved_params["apply_srgb_trc"])
        trc_any = bool(plan.resolved_params["apply_trc"])
        target_dtype = str(plan.resolved_params["target_dtype"])

        diagnostics: dict[str, Any] = {}
        if context.metadata.get("backend") == "gpu":
            from scientific_raw.execution import gpu_kernels

            rgb = gpu_kernels.transform_pixels(
                buffer.data,
                xyz_d50_to_working_matrix(cs),
                trc=cs if (trc_any or trc_srgb) else None,
            )
            diagnostics = gpu_kernels.gpu_diagnostics()
        else:
            rgb = xyz_d50_to_working_rgb(
                buffer.data,
                color_space=cs,
                apply_srgb_trc=trc_srgb,
                apply_trc=trc_any,
                dtype=target_dtype,
            )
        masks = (
            MaskSet(
                saturated=buffer.masks.saturated,
                negative=negative_mask(rgb),
                invalid=buffer.masks.invalid,
                near_saturated=buffer.masks.near_saturated,
            )
            if buffer.masks is not None
            else MaskSet(negative=negative_mask(rgb))
        )
        out_desc = buffer.descriptor.model_copy(
            update={
                "domain": Domain.WORKING_LINEAR_RGB,
                "layout": Layout.RGB,
                "channels": ("R", "G", "B"),
                "encoding": f"{cs}_trc" if trc_any else f"{cs}_linear",
                "dtype": target_dtype,
            }
        )
        out_buf = ImageBuffer(
            data=rgb,
            descriptor=out_desc,
            masks=masks,
            applied_operations=(
                *buffer.applied_operations,
                f"{self.descriptor.operator_id}@{self.descriptor.version}",
            ),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=out_buf,
            diagnostics={
                "color_space": cs,
                "apply_srgb_trc": trc_srgb,
                "apply_trc": trc_any,
                **diagnostics,
            },
            resolved_params=dict(plan.resolved_params),
        )
