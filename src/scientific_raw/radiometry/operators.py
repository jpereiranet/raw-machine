"""Registered radiometric operators for H03 (linearize, subtract_black, normalize)."""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.radiometry.domain_id import compute_raw_domain_id
from scientific_raw.radiometry.normalization import (
    apply_linearization_lut,
    compute_effective_denominators,
)
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


def _validate_pattern_param(params: dict[str, Any]) -> tuple[tuple[str, str], tuple[str, str]]:
    pattern = params.get("visible_pattern")
    if pattern is None:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "Parameter 'visible_pattern' (2x2 R/G1/G2/B) is required",
        )
    return (
        (str(pattern[0][0]), str(pattern[0][1])),
        (str(pattern[1][0]), str(pattern[1][1])),
    )


class LinearizeTableOperator:
    """Apply pending DNG LinearizationTable once (DECODED_CFA_DN -> LINEAR_CFA_DN)."""

    descriptor = OperatorDescriptor(
        operator_id="raw.linearize_table",
        version="1.0.0",
        category="radiometry",
        input_domains=(Domain.DECODED_CFA_DN,),
        output_domain=Domain.LINEAR_CFA_DN,
        supported_layouts=(Layout.BAYER, Layout.MONOCHROME),
        allowed_params=("lut", "already_linear"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="linearization_lut",
        apply_once=True,
        inventory_ref="inventory/operators/raw.linearize_table.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        lut = params.get("lut")
        already_linear = bool(params.get("already_linear", False))
        if lut is None and not already_linear:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.DECODER_STATE_UNKNOWN,
                        "Either 'lut' or explicit 'already_linear=True' is required",
                    ),
                ),
            )
        return report

    def plan(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        target_dtype = "float64" if params.get("lut") is not None else buffer.descriptor.dtype
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={"already_linear": bool(params.get("already_linear", False))},
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(buffer.data.size * 8),
        )

    def execute(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> OperatorResult:
        self.plan(buffer, params, context)
        lut = params.get("lut")
        if lut is not None:
            out_data = apply_linearization_lut(buffer.data, np.asarray(lut))
            op_mode = "lut_applied"
        else:
            out_data = buffer.data
            op_mode = "noop_already_linear"

        out_desc = buffer.descriptor.model_copy(
            update={"domain": self.descriptor.output_domain, "dtype": out_data.dtype.name}
        )
        out_buf = ImageBuffer(
            data=out_data,
            descriptor=out_desc,
            masks=buffer.masks,
            applied_operations=(
                *buffer.applied_operations,
                f"{self.descriptor.operator_id}@{self.descriptor.version}",
            ),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=out_buf,
            diagnostics={"mode": op_mode, "dtype": out_data.dtype.name},
            applied_correction_id=self.descriptor.correction_id,
        )


class SubtractBlackOperator:
    """Subtract per-plane/spatial black level and compute DN saturation mask."""

    descriptor = OperatorDescriptor(
        operator_id="raw.subtract_black",
        version="1.0.0",
        category="radiometry",
        input_domains=(Domain.DECODED_CFA_DN, Domain.LINEAR_CFA_DN),
        output_domain=Domain.BLACK_CORRECTED_CFA_DN,
        supported_layouts=(Layout.BAYER,),
        allowed_params=(
            "visible_pattern",
            "black_per_plane",
            "white_per_plane",
            "delta_h",
            "delta_v",
            "phase_offset",
            "target_dtype",
        ),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="black_subtraction",
        apply_once=True,
        inventory_ref="inventory/operators/raw.subtract_black.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        if "visible_pattern" not in params or "black_per_plane" not in params:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.MISSING_CALIBRATION_CONTEXT,
                        "'visible_pattern' and 'black_per_plane' are required",
                    ),
                ),
            )
        return report

    def plan(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        bytes_per_sample = 8 if target_dtype == "float64" else 4
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "black_per_plane": dict(params["black_per_plane"]),
                "has_delta_h": params.get("delta_h") is not None,
                "has_delta_v": params.get("delta_v") is not None,
                "target_dtype": target_dtype,
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(buffer.data.size * bytes_per_sample),
        )

    def execute(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        pattern = _validate_pattern_param(params)
        phase_offset = tuple(params.get("phase_offset", (0, 0)))
        target_dtype = str(plan.resolved_params["target_dtype"])
        np_dtype = np.float64 if target_dtype == "float64" else np.float32

        saturated = buffer.masks.saturated if buffer.masks is not None else None
        white_per_plane = params.get("white_per_plane")
        if white_per_plane is not None:
            sat_dn = np.zeros(buffer.data.shape, dtype=np.bool_)
            for r0 in range(2):
                for c0 in range(2):
                    plane = pattern[(r0 + int(phase_offset[1])) % 2][
                        (c0 + int(phase_offset[0])) % 2
                    ]
                    sat_dn[r0::2, c0::2] = buffer.data[r0::2, c0::2] >= float(
                        white_per_plane[plane]
                    )
            saturated = sat_dn if saturated is None else (saturated | sat_dn)

        out_data = np.array(buffer.data, dtype=np_dtype, copy=True)
        black_per_plane = params["black_per_plane"]
        for r0 in range(2):
            for c0 in range(2):
                plane = pattern[(r0 + int(phase_offset[1])) % 2][(c0 + int(phase_offset[0])) % 2]
                out_data[r0::2, c0::2] -= np_dtype(black_per_plane[plane])

        delta_h = params.get("delta_h")
        delta_v = params.get("delta_v")
        if delta_h is not None:
            out_data -= np.asarray(delta_h, dtype=np_dtype)[None, :]
        if delta_v is not None:
            out_data -= np.asarray(delta_v, dtype=np_dtype)[:, None]

        # Compute b_max globally per plane without allocating a full (H, W) black map
        b_max: dict[str, float] = {}
        dh_arr = np.asarray(delta_h, dtype=np.float64) if delta_h is not None else None
        dv_arr = np.asarray(delta_v, dtype=np.float64) if delta_v is not None else None
        for r0 in range(2):
            for c0 in range(2):
                plane = pattern[(r0 + int(phase_offset[1])) % 2][(c0 + int(phase_offset[0])) % 2]
                b_val = float(black_per_plane[plane])
                if dh_arr is not None:
                    b_val += float(np.max(dh_arr[c0::2]))
                if dv_arr is not None:
                    b_val += float(np.max(dv_arr[r0::2]))
                b_max[plane] = b_val

        masks = MaskSet(
            saturated=saturated,
            negative=(out_data < 0.0),
            invalid=buffer.masks.invalid if buffer.masks is not None else None,
            near_saturated=buffer.masks.near_saturated if buffer.masks is not None else None,
        )
        out_desc = buffer.descriptor.model_copy(
            update={"domain": self.descriptor.output_domain, "dtype": target_dtype}
        )
        out_buf = ImageBuffer(
            data=out_data,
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
            diagnostics={"b_max_per_plane": b_max},
            applied_correction_id=self.descriptor.correction_id,
        )


class NormalizePerPlaneOperator:
    """Normalize BLACK_CORRECTED_CFA_DN to NORMALIZED_LINEAR_CFA using D_c = W_c - b_max(c)."""

    descriptor = OperatorDescriptor(
        operator_id="raw.normalize_per_plane",
        version="1.0.0",
        category="radiometry",
        input_domains=(Domain.BLACK_CORRECTED_CFA_DN,),
        output_domain=Domain.NORMALIZED_LINEAR_CFA,
        supported_layouts=(Layout.BAYER,),
        allowed_params=(
            "visible_pattern",
            "white_per_plane",
            "b_max_per_plane",
            "phase_offset",
            "target_dtype",
        ),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="radiometric_normalization",
        apply_once=True,
        inventory_ref="inventory/operators/raw.normalize_per_plane.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        for req in ("visible_pattern", "white_per_plane", "b_max_per_plane"):
            if req not in params:
                return ValidationReport(
                    valid=False,
                    errors=(
                        ScientificRawError(
                            ErrorCode.MISSING_CALIBRATION_CONTEXT,
                            f"Parameter {req!r} is required",
                        ),
                    ),
                )
        return report

    def plan(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        if target_dtype not in ("float64", "float32"):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                f"Unsupported target_dtype {target_dtype!r}",
            )
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "target_dtype": target_dtype,
                "white_per_plane": dict(params["white_per_plane"]),
                "b_max_per_plane": dict(params["b_max_per_plane"]),
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(buffer.data.size * (8 if target_dtype == "float64" else 4)),
        )

    def execute(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        pattern = _validate_pattern_param(params)
        phase_offset = tuple(params.get("phase_offset", (0, 0)))
        target_dtype = plan.resolved_params["target_dtype"]

        denominators, norm_type, common_denom = compute_effective_denominators(
            params["white_per_plane"], params["b_max_per_plane"]
        )
        np_dtype = np.float64 if target_dtype == "float64" else np.float32
        out_data = np.array(buffer.data, dtype=np_dtype, copy=True)
        for r0 in range(2):
            for c0 in range(2):
                plane = pattern[(r0 + int(phase_offset[1])) % 2][(c0 + int(phase_offset[0])) % 2]
                out_data[r0::2, c0::2] /= np_dtype(denominators[plane])

        raw_domain_id = compute_raw_domain_id(
            source_kind="RAW",
            channel_layout="CFA",
            normalization_type=norm_type,
            radiometric_mode="NORMALIZED_LINEAR",
        )
        masks = MaskSet(
            saturated=buffer.masks.saturated if buffer.masks is not None else None,
            negative=(out_data < 0.0),
            invalid=buffer.masks.invalid if buffer.masks is not None else None,
            near_saturated=buffer.masks.near_saturated if buffer.masks is not None else None,
        )
        out_desc = buffer.descriptor.model_copy(
            update={
                "domain": self.descriptor.output_domain,
                "unit": "dimensionless",
                "encoding": "linear",
                "normalization_id": raw_domain_id,
                "dtype": target_dtype,
            }
        )
        out_buf = ImageBuffer(
            data=out_data,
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
                "raw_domain_id": raw_domain_id,
                "normalization_type": norm_type,
                "common_denominator_dn": common_denom,
                "effective_denominator_per_plane_dn": denominators,
            },
            applied_correction_id=self.descriptor.correction_id,
        )
