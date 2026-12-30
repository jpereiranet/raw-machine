"""Authorized tonal operators (H07, CAL-007, NUM-005)."""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.measurement.tone_curve import (
    apply_proportional_tail_curve,
    build_tone_candidate,
)
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


class ChartToneCurveOperator:
    """Explicit experimental chart curve on XYZ D50 (ADR-006)."""

    descriptor = OperatorDescriptor(
        operator_id="tone.chart_curve",
        version="1.0.0",
        category="tone",
        input_domains=(Domain.XYZ_D50,),
        output_domain=Domain.XYZ_D50,
        supported_layouts=(Layout.XYZ,),
        allowed_params=("input_y", "output_y", "authorized"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="chart_tone_curve",
        apply_once=True,
        inventory_ref="inventory/operators/tone.chart_curve.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        if context.mode != "standard" or params.get("authorized") is not True:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.CORRECTION_NOT_AUTHORIZED,
                        "The chart curve requires standard mode and explicit authorization",
                    ),
                ),
            )
        try:
            candidate = build_tone_candidate(params.get("input_y", []), params.get("output_y", []))
            if list(candidate.input_y) != list(params["input_y"]) or list(
                candidate.output_y
            ) != list(params["output_y"]):
                raise ValueError("Nodes are not sorted")
        except (ValueError, TypeError, KeyError) as exc:
            return ValidationReport(
                valid=False, errors=(ScientificRawError(ErrorCode.INVALID_PARAMETER, str(exc)),)
            )
        return report

    def plan(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "input_y": list(params["input_y"]),
                "output_y": list(params["output_y"]),
                "extrapolation": "proportional_endpoints",
                "authorized": True,
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=buffer.descriptor.dtype,
            estimated_memory_bytes=int(
                buffer.data.nbytes + min(buffer.data.shape[0], 256) * buffer.data.shape[1] * 8 * 12
            ),
        )

    def execute(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        curve = build_tone_candidate(params["input_y"], params["output_y"])
        out = np.empty_like(buffer.data)
        for start in range(0, buffer.data.shape[0], 256):
            end = min(start + 256, buffer.data.shape[0])
            out[start:end] = apply_proportional_tail_curve(curve, buffer.data[start:end])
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
            applied_operations=(*buffer.applied_operations, "tone.chart_curve@1.0.0"),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=result,
            diagnostics=plan.resolved_params,
            applied_correction_id=self.descriptor.correction_id,
        )


class ExposureGainOperator:
    """Apply scalar exposure gain k to XYZ_D50 only under explicit authorization."""

    descriptor = OperatorDescriptor(
        operator_id="tone.exposure_gain",
        version="1.0.0",
        category="tone",
        input_domains=(Domain.XYZ_D50,),
        output_domain=Domain.XYZ_D50,
        supported_layouts=(Layout.XYZ,),
        allowed_params=("gain", "authorized", "user_exposure"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="exposure_gain_residual",
        apply_once=True,
        inventory_ref="inventory/operators/tone.exposure_gain.yaml",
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

        explicitly_authorized = bool(params.get("authorized", False))
        ctx_authorized = (
            context.calibration is not None
            and "exposure_gain_residual" in context.calibration.authorized_corrections
        )
        # Exposure asked for by the user is valid in any mode; CAL-007 still guards
        # the manifest's residual gain.
        user_exposure = params.get("user_exposure") is True
        if not (
            explicitly_authorized
            and (user_exposure or ctx_authorized or context.mode == "standard")
        ):
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.CORRECTION_NOT_AUTHORIZED,
                        (
                            "exposure_gain_residual requires explicit authorization "
                            "(not applied by default, CAL-007)"
                        ),
                    ),
                ),
            )

        if "gain" not in params:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_PARAMETER,
                        "Parameter 'gain' is required",
                    ),
                ),
            )
        gain = float(params["gain"])
        if not np.isfinite(gain) or gain <= 0.0:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_NUMERICAL_DOMAIN,
                        f"Exposure gain must be finite and > 0, got {gain}",
                    ),
                ),
            )
        return report

    def plan(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "gain": float(params["gain"]),
                "authorized": True,
                **({"user_exposure": True} if params.get("user_exposure") is True else {}),
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=buffer.descriptor.dtype,
            estimated_memory_bytes=int(buffer.data.nbytes),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        gain = float(plan.resolved_params["gain"])
        out_data = (np.asarray(buffer.data, dtype=np.float64) * gain).astype(buffer.data.dtype)

        masks = (
            MaskSet(
                saturated=buffer.masks.saturated,
                negative=(out_data < 0.0).any(axis=-1),
                invalid=buffer.masks.invalid,
                near_saturated=buffer.masks.near_saturated,
            )
            if buffer.masks is not None
            else MaskSet(negative=(out_data < 0.0).any(axis=-1))
        )
        out_buf = ImageBuffer(
            data=out_data,
            descriptor=buffer.descriptor,
            masks=masks,
            applied_operations=(
                *buffer.applied_operations,
                f"{self.descriptor.operator_id}@{self.descriptor.version}",
            ),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=out_buf,
            diagnostics={"gain": gain},
            applied_correction_id=self.descriptor.correction_id,
        )
