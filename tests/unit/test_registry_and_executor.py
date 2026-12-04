"""Unit tests for OperatorRegistry, RecipeExecutor, and H01 acceptance criteria."""

from typing import Any

import numpy as np
import pytest

from scientific_raw.core import (
    CalibrationContext,
    CoordinateSystem,
    Domain,
    ErrorCode,
    Geometry,
    ImageBuffer,
    Layout,
    ProcessingContext,
    ScientificRawError,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.provenance import ProcessingRecipe, RecipeExecutor, RecipeStep
from scientific_raw.registry import (
    ExecutionPlan,
    IdentityAuditOperator,
    OperatorDescriptor,
    OperatorRegistry,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


def _cfa_buffer(domain: Domain = Domain.NORMALIZED_LINEAR_CFA) -> ImageBuffer:
    arr = np.array([[0.25, 0.5], [0.75, 0.98]], dtype=np.float64)
    desc = SignalDescriptor(
        domain=domain,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(2, 2)),
        dtype="float64",
    )
    return ImageBuffer(data=arr, descriptor=desc)


def test_registry_register_execute_and_audit() -> None:
    registry = OperatorRegistry()
    registry.register(IdentityAuditOperator())

    executor = RecipeExecutor(registry)
    recipe = ProcessingRecipe(
        steps=(
            RecipeStep(
                id="audit-1",
                operator="core.identity_check",
                version="1.0.0",
                params={"label": "h01-smoke"},
            ),
        )
    )
    ctx = ProcessingContext(
        calibration=CalibrationContext(
            profile_source="manifest",
            manifest_sha256="abc123",
        )
    )
    out_buf, report = executor.execute(recipe, _cfa_buffer(), ctx)

    assert np.array_equal(out_buf.data, _cfa_buffer().data)
    assert report.status == "success"
    assert len(report.steps) == 1
    assert report.steps[0].operator_id == "core.identity_check"
    assert report.steps[0].diagnostics["label"] == "h01-smoke"
    assert report.manifest_sha256 == "abc123"
    assert len(report.recipe_sha256) == 64


def test_incompatible_domain_rejected_automatically() -> None:
    registry = OperatorRegistry()
    registry.register(IdentityAuditOperator())
    executor = RecipeExecutor(registry)

    recipe = ProcessingRecipe(
        steps=(RecipeStep(id="bad", operator="core.identity_check", version="1.0.0"),)
    )
    bad_buf = _cfa_buffer(domain=Domain.DECODED_CFA_DN)

    with pytest.raises(ScientificRawError) as exc_info:
        executor.execute(recipe, bad_buf, ProcessingContext())
    assert exc_info.value.code == ErrorCode.DOMAIN_MISMATCH


def test_unknown_parameter_and_duplicate_operator_rejected() -> None:
    registry = OperatorRegistry()
    registry.register(IdentityAuditOperator())

    with pytest.raises(ScientificRawError) as exc_dup:
        registry.register(IdentityAuditOperator())
    assert exc_dup.value.code == ErrorCode.DUPLICATE_OPERATOR

    executor = RecipeExecutor(registry)
    recipe = ProcessingRecipe(
        steps=(
            RecipeStep(
                id="bad-param",
                operator="core.identity_check",
                params={"unexpected": 1},
            ),
        )
    )
    with pytest.raises(ScientificRawError) as exc_param:
        executor.execute(recipe, _cfa_buffer(), ProcessingContext())
    assert exc_param.value.code == ErrorCode.UNKNOWN_PARAMETER


class _OnceCorrectionOp:
    descriptor = OperatorDescriptor(
        operator_id="test.once_correction",
        version="1.0.0",
        category="test",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.NORMALIZED_LINEAR_CFA,
        supported_layouts=(Layout.BAYER,),
        correction_id="black_subtraction",
        apply_once=True,
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ValidationReport:
        return validate_operator_contract(self.descriptor, buffer, params, context)

    def plan(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=buffer.descriptor.dtype,
        )

    def execute(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> OperatorResult:
        self.plan(buffer, params, context)
        return OperatorResult(
            buffer=buffer,
            applied_correction_id=self.descriptor.correction_id,
        )


def test_apply_once_correction_cannot_be_duplicated() -> None:
    registry = OperatorRegistry()
    registry.register(_OnceCorrectionOp())
    executor = RecipeExecutor(registry)

    recipe = ProcessingRecipe(
        steps=(
            RecipeStep(id="step-1", operator="test.once_correction"),
            RecipeStep(id="step-2", operator="test.once_correction"),
        )
    )
    with pytest.raises(ScientificRawError) as exc_info:
        executor.execute(recipe, _cfa_buffer(), ProcessingContext())
    assert exc_info.value.code == ErrorCode.DUPLICATE_CORRECTION
