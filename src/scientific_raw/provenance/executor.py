"""Sequential recipe validator and executor for H01."""

from __future__ import annotations

import time

from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.provenance.hashing import canonical_sha256
from scientific_raw.provenance.recipe import (
    ProcessingRecipe,
    ProcessingReport,
    StepExecutionRecord,
)
from scientific_raw.registry.contracts import ExecutionPlan, ProcessingOperator
from scientific_raw.registry.registry import OperatorRegistry


class RecipeExecutor:
    """Validates a full recipe before execution and records a ProcessingReport."""

    def __init__(self, registry: OperatorRegistry) -> None:
        self._registry = registry

    def validate_and_plan(
        self,
        recipe: ProcessingRecipe,
        initial_buffer: ImageBuffer,
        context: ProcessingContext,
    ) -> list[tuple[str, ProcessingOperator, ExecutionPlan]]:
        """Validate all steps sequentially against predicted output domains before running."""
        if not recipe.steps:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "ProcessingRecipe must contain at least one step",
            )

        planned: list[tuple[str, ProcessingOperator, ExecutionPlan]] = []
        current_domain: Domain = initial_buffer.descriptor.domain
        current_layout: Layout = initial_buffer.descriptor.layout
        simulated_corrections = list(context.applied_corrections)

        for step in recipe.steps:
            op = self._registry.get(step.operator, step.version)
            desc = op.describe()

            step_descriptor = initial_buffer.descriptor.model_copy(
                update={"domain": current_domain, "layout": current_layout}
            )
            step_buffer = ImageBuffer(
                data=initial_buffer.data,
                descriptor=step_descriptor,
                masks=None,
            )
            step_context = context.model_copy(
                update={"applied_corrections": tuple(simulated_corrections)}
            )
            plan = op.plan(step_buffer, step.params, step_context)

            if desc.apply_once and desc.correction_id is not None:
                simulated_corrections.append(desc.correction_id)

            planned.append((step.id, op, plan))
            current_domain = desc.output_domain
            if current_domain == Domain.LINEAR_CAMERA_RGB:
                current_layout = Layout.LINEAR_RGB
            elif current_domain in (Domain.XYZ_D50, Domain.XYZ_SCENE_REFERRED):
                current_layout = Layout.XYZ
            elif current_domain in (Domain.WORKING_LINEAR_RGB, Domain.OUTPUT_ENCODED_RGB):
                current_layout = Layout.RGB

        return planned

    def execute(
        self,
        recipe: ProcessingRecipe,
        initial_buffer: ImageBuffer,
        context: ProcessingContext,
    ) -> tuple[ImageBuffer, ProcessingReport]:
        """Validate the full recipe, execute all steps, and return buffer + report."""
        planned = self.validate_and_plan(recipe, initial_buffer, context)

        current_buffer = initial_buffer
        current_context = context
        records: list[StepExecutionRecord] = []
        applied_corrections = list(context.applied_corrections)
        all_warnings: list[str] = []

        for step, (_, op, plan) in zip(recipe.steps, planned, strict=True):
            t0 = time.perf_counter()
            result = op.execute(current_buffer, step.params, current_context)
            duration_ms = (time.perf_counter() - t0) * 1000.0

            if result.applied_correction_id is not None:
                applied_corrections.append(result.applied_correction_id)
                current_context = current_context.model_copy(
                    update={"applied_corrections": tuple(applied_corrections)}
                )

            invalid_frac = (
                result.buffer.masks.invalid_fraction()
                if result.buffer.masks is not None
                else 0.0
            )
            all_warnings.extend(result.warnings)

            records.append(
                StepExecutionRecord(
                    step_id=step.id,
                    operator_id=op.describe().operator_id,
                    version=op.describe().version,
                    input_domain=current_buffer.descriptor.domain,
                    output_domain=result.buffer.descriptor.domain,
                    shape=tuple(result.buffer.data.shape),
                    dtype=result.buffer.descriptor.dtype,
                    duration_ms=duration_ms,
                    resolved_params=plan.resolved_params,
                    diagnostics=result.diagnostics,
                    warnings=result.warnings,
                    invalid_fraction=invalid_frac,
                    applied_correction_id=result.applied_correction_id,
                )
            )
            current_buffer = result.buffer

        recipe_hash = canonical_sha256(recipe.model_dump(mode="json"))
        cal = context.calibration
        report = ProcessingReport(
            recipe_sha256=recipe_hash,
            mode=recipe.mode,
            status="success",
            steps=tuple(records),
            applied_corrections=tuple(applied_corrections),
            manifest_sha256=cal.manifest_sha256 if cal else None,
            profile_sha256=cal.profile_sha256 if cal else None,
            warnings=tuple(all_warnings),
        )
        return current_buffer, report
