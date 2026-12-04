"""Operator registry and built-in H01 reference identity operator."""

from __future__ import annotations

from typing import Any

from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ProcessingOperator,
    ValidationReport,
    validate_operator_contract,
)


class OperatorRegistry:
    """In-memory registry of validated ProcessingOperator instances."""

    def __init__(self) -> None:
        self._operators: dict[tuple[str, str], ProcessingOperator] = {}

    def register(self, operator: ProcessingOperator) -> None:
        """Register an operator uniquely by (operator_id, version)."""
        desc = operator.describe()
        key = (desc.operator_id, desc.version)
        if key in self._operators:
            raise ScientificRawError(
                ErrorCode.DUPLICATE_OPERATOR,
                f"Operator {desc.operator_id!r} version {desc.version!r} is already registered",
                details={"operator_id": desc.operator_id, "version": desc.version},
            )
        self._operators[key] = operator

    def get(self, operator_id: str, version: str | None = None) -> ProcessingOperator:
        """Retrieve an operator by ID and optional version."""
        if version is not None:
            key = (operator_id, version)
            if key not in self._operators:
                raise ScientificRawError(
                    ErrorCode.OPERATOR_NOT_FOUND,
                    f"Operator {operator_id!r} version {version!r} is not registered",
                    details={"operator_id": operator_id, "version": version},
                )
            return self._operators[key]

        matches = [
            op for (op_id, _), op in self._operators.items() if op_id == operator_id
        ]
        if not matches:
            raise ScientificRawError(
                ErrorCode.OPERATOR_NOT_FOUND,
                f"Operator {operator_id!r} is not registered",
                details={"operator_id": operator_id},
            )
        if len(matches) > 1:
            versions = [op.describe().version for op in matches]
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                f"Multiple versions registered for {operator_id!r}: {versions}; specify version",
                details={"operator_id": operator_id, "versions": versions},
            )
        return matches[0]

    def list_descriptors(self) -> tuple[OperatorDescriptor, ...]:
        """Return all registered operator descriptors sorted by (id, version)."""
        return tuple(
            self._operators[k].describe() for k in sorted(self._operators.keys())
        )


class IdentityAuditOperator:
    """Reference H01 test operator that audits and passes through NORMALIZED_LINEAR_CFA."""

    descriptor = OperatorDescriptor(
        operator_id="core.identity_check",
        version="1.0.0",
        category="core",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.NORMALIZED_LINEAR_CFA,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("label",),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=False,
        correction_id=None,
        apply_once=False,
        inventory_ref="inventory/operators/core.identity_check.yaml",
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
        if "label" in params and not isinstance(params["label"], str):
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_PARAMETER,
                        "Parameter 'label' must be a string",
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
            resolved_params={"label": params.get("label", "audit")},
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
        out_buffer = ImageBuffer(
            data=buffer.data.copy(),
            descriptor=buffer.descriptor,
            masks=buffer.masks,
            applied_operations=(
                *buffer.applied_operations,
                f"{self.descriptor.operator_id}@{self.descriptor.version}",
            ),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=out_buffer,
            diagnostics={
                "label": plan.resolved_params["label"],
                "shape": list(buffer.data.shape),
                "dtype": buffer.descriptor.dtype,
            },
        )
