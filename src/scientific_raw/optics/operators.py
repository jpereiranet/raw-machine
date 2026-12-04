"""Registered optical correction operators (H09.1)."""

from __future__ import annotations

from typing import Any

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.optics.lca import (
    LateralCaParameters,
    correct_lca_cfa,
    correct_lca_rgb,
)
from scientific_raw.reconstruction.demosaicing.patterns import resolve_bayer_pattern
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


def _parse_lca_params(params: dict[str, Any]) -> LateralCaParameters:
    raw = params.get("lca_params")
    if isinstance(raw, LateralCaParameters):
        return raw
    if isinstance(raw, dict):
        return LateralCaParameters(**raw)
    raise ScientificRawError(
        ErrorCode.MISSING_CALIBRATION_CONTEXT,
        "Parameter 'lca_params' (LateralCaParameters or dict) is required",
    )


class LateralCaCfaOperator:
    """Apply lateral chromatic aberration correction directly on NORMALIZED_LINEAR_CFA."""

    descriptor = OperatorDescriptor(
        operator_id="optics.lca_cfa",
        version="1.0.0",
        category="optics",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.NORMALIZED_LINEAR_CFA,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "lca_params", "target_dtype"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=True,
        correction_id="lateral_chromatic_aberration",
        apply_once=True,
        inventory_ref="inventory/operators/optics.lca_cfa.yaml",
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
        if "visible_pattern" not in params:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.MISSING_CALIBRATION_CONTEXT,
                        "Parameter 'visible_pattern' is required for optics.lca_cfa",
                    ),
                ),
            )
        resolve_bayer_pattern(params["visible_pattern"])
        _parse_lca_params(params)
        return report

    def plan(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        lca = _parse_lca_params(params)
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "lca_params": lca.model_dump(mode="json"),
                "target_dtype": target_dtype,
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(buffer.data.nbytes),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        pattern = resolve_bayer_pattern(params["visible_pattern"])
        lca = _parse_lca_params(params)
        target_dtype = str(plan.resolved_params["target_dtype"])

        out_data, oob_mask = correct_lca_cfa(buffer.data, pattern, lca, dtype=target_dtype)
        prev_inv = buffer.masks.invalid if buffer.masks is not None else None
        invalid = oob_mask if prev_inv is None else (prev_inv | oob_mask)
        masks = MaskSet(
            saturated=buffer.masks.saturated if buffer.masks is not None else None,
            negative=(out_data < 0.0),
            invalid=invalid,
            near_saturated=buffer.masks.near_saturated if buffer.masks is not None else None,
        )
        out_desc = buffer.descriptor.model_copy(update={"dtype": target_dtype})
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
            diagnostics={"oob_fraction": float(oob_mask.mean())},
            applied_correction_id=self.descriptor.correction_id,
        )


class LateralCaRgbOperator:
    """Apply lateral chromatic aberration correction on LINEAR_CAMERA_RGB."""

    descriptor = OperatorDescriptor(
        operator_id="optics.lca_rgb",
        version="1.0.0",
        category="optics",
        input_domains=(Domain.LINEAR_CAMERA_RGB,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.LINEAR_RGB,),
        allowed_params=("lca_params", "target_dtype"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=True,
        correction_id="lateral_chromatic_aberration",
        apply_once=True,
        inventory_ref="inventory/operators/optics.lca_rgb.yaml",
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
        _parse_lca_params(params)
        return report

    def plan(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        lca = _parse_lca_params(params)
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "lca_params": lca.model_dump(mode="json"),
                "target_dtype": target_dtype,
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(buffer.data.nbytes),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        lca = _parse_lca_params(params)
        target_dtype = str(plan.resolved_params["target_dtype"])

        out_data, oob_mask = correct_lca_rgb(buffer.data, lca, dtype=target_dtype)
        prev_inv = buffer.masks.invalid if buffer.masks is not None else None
        invalid = oob_mask if prev_inv is None else (prev_inv | oob_mask)
        masks = MaskSet(
            saturated=buffer.masks.saturated if buffer.masks is not None else None,
            negative=(out_data < 0.0).any(axis=-1),
            invalid=invalid,
            near_saturated=buffer.masks.near_saturated if buffer.masks is not None else None,
        )
        out_desc = buffer.descriptor.model_copy(update={"dtype": target_dtype})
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
            diagnostics={"oob_fraction": float(oob_mask.mean())},
            applied_correction_id=self.descriptor.correction_id,
        )
