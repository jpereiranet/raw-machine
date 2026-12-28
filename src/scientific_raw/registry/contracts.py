"""Operator contracts, descriptors, plans, and validation helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from pydantic import Field

from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext, StrictModel


class OperatorDescriptor(StrictModel):
    """Immutable metadata and scientific contract of a ProcessingOperator."""

    operator_id: str
    version: str
    category: str
    input_domains: tuple[Domain, ...]
    output_domain: Domain
    supported_layouts: tuple[Layout, ...]
    allowed_params: tuple[str, ...] = ()
    linear_operator: bool = True
    deterministic: bool = True
    internal_clipping: bool = False
    modifies_samples: bool = False
    resamples: bool = False
    correction_id: str | None = None
    apply_once: bool = False
    inventory_ref: str | None = None


@dataclass(frozen=True)
class ValidationReport:
    """Result of validating an operator against an ImageBuffer, params, and context."""

    valid: bool
    errors: tuple[ScientificRawError, ...] = ()
    warnings: tuple[str, ...] = ()

    def raise_if_invalid(self) -> None:
        """Raise the first blocking error if validation failed."""
        if not self.valid:
            if self.errors:
                raise self.errors[0]
            raise ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                "Operator validation failed without a specific error",
            )


class ExecutionPlan(StrictModel):
    """Materialized execution plan produced before running an operator."""

    operator_id: str
    version: str
    resolved_params: dict[str, Any] = Field(default_factory=dict)
    input_domain: Domain
    output_domain: Domain
    target_dtype: str
    estimated_memory_bytes: int = 0


@dataclass(frozen=True)
class OperatorResult:
    """Result returned by executing a ProcessingOperator."""

    buffer: ImageBuffer
    diagnostics: dict[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    applied_correction_id: str | None = None
    resolved_params: dict[str, Any] | None = None


@runtime_checkable
class ProcessingOperator(Protocol):
    """Common interface implemented by all scientific operators."""

    descriptor: OperatorDescriptor

    def validate(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ValidationReport: ...

    def plan(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ExecutionPlan: ...

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult: ...

    def describe(self) -> OperatorDescriptor: ...


def validate_operator_contract(
    descriptor: OperatorDescriptor,
    buffer: ImageBuffer,
    params: dict[str, Any],
    context: ProcessingContext,
) -> ValidationReport:
    """Validate domain, layout, unknown parameters, and apply_once rules."""
    errors: list[ScientificRawError] = []

    if buffer.descriptor.domain not in descriptor.input_domains:
        expected = ", ".join(d.value for d in descriptor.input_domains)
        errors.append(
            ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                (
                    f"Operator {descriptor.operator_id!r} expects domain in [{expected}], "
                    f"got {buffer.descriptor.domain.value!r}"
                ),
                details={
                    "operator_id": descriptor.operator_id,
                    "expected_domains": [d.value for d in descriptor.input_domains],
                    "actual_domain": buffer.descriptor.domain.value,
                },
            )
        )

    if buffer.descriptor.layout not in descriptor.supported_layouts:
        expected_layouts = ", ".join(layout.value for layout in descriptor.supported_layouts)
        errors.append(
            ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                (
                    f"Operator {descriptor.operator_id!r} expects layout in [{expected_layouts}], "
                    f"got {buffer.descriptor.layout.value!r}"
                ),
                details={
                    "operator_id": descriptor.operator_id,
                    "expected_layouts": [layout.value for layout in descriptor.supported_layouts],
                    "actual_layout": buffer.descriptor.layout.value,
                },
            )
        )

    unknown_params = sorted(set(params.keys()) - set(descriptor.allowed_params))
    if unknown_params:
        errors.append(
            ScientificRawError(
                ErrorCode.UNKNOWN_PARAMETER,
                f"Unknown parameters for {descriptor.operator_id!r}: {unknown_params}",
                details={"operator_id": descriptor.operator_id, "unknown_params": unknown_params},
            )
        )

    if descriptor.apply_once and descriptor.correction_id is not None:
        if descriptor.correction_id in context.applied_corrections:
            errors.append(
                ScientificRawError(
                    ErrorCode.DUPLICATE_CORRECTION,
                    (
                        f"Correction {descriptor.correction_id!r} has already been applied "
                        f"and cannot be repeated by {descriptor.operator_id!r}"
                    ),
                    details={
                        "operator_id": descriptor.operator_id,
                        "correction_id": descriptor.correction_id,
                    },
                )
            )

    return ValidationReport(valid=len(errors) == 0, errors=tuple(errors))
