"""Sequential recipe validator and executor for H01."""

from __future__ import annotations

import time

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, close_array_memmap, find_memmap_root
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.execution.cancellation import active_cancellation_token
from scientific_raw.execution.memory_budget import active_memory_budget
from scientific_raw.provenance.hashing import canonical_sha256
from scientific_raw.provenance.recipe import (
    ProcessingRecipe,
    ProcessingReport,
    StepExecutionRecord,
)
from scientific_raw.registry.contracts import ExecutionPlan, ProcessingOperator
from scientific_raw.registry.registry import OperatorRegistry

_THREE_CHANNEL_LAYOUTS = (Layout.LINEAR_RGB, Layout.XYZ, Layout.RGB)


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
            data = initial_buffer.data
            if data.ndim == 2 and current_layout in _THREE_CHANNEL_LAYOUTS:
                # No pixel exists yet: give the step the channels it will receive, as a zero
                # view that allocates nothing. Its real size is checked again on execution.
                data = np.broadcast_to(np.zeros((), data.dtype), (*data.shape, 3))
            step_buffer = ImageBuffer(
                data=data,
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
            current_domain = plan.output_domain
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

        initial_mm = find_memmap_root(initial_buffer.data)
        current_buffer = initial_buffer
        current_context = context
        records: list[StepExecutionRecord] = []
        applied_corrections = list(context.applied_corrections)
        all_warnings: list[str] = []
        cancel_token = context.metadata.get("cancellation_token") or context.metadata.get(
            "noise_cancellation_token"
        )

        try:
            with (
                active_cancellation_token(cancel_token),
                active_memory_budget(context.metadata.get("memory_budget")),
            ):
                for step, (_, op, plan) in zip(recipe.steps, planned, strict=True):
                    if cancel_token is not None and hasattr(cancel_token, "check"):
                        cancel_token.check()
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
                    prev_buffer = current_buffer
                    current_buffer = result.buffer
                    prev_mm = find_memmap_root(prev_buffer.data)
                    if (
                        prev_mm is not None
                        and prev_mm is not initial_mm
                        and prev_mm is not find_memmap_root(current_buffer.data)
                    ):
                        close_array_memmap(prev_mm)
        except BaseException:
            cur_mm = find_memmap_root(current_buffer.data)
            if cur_mm is not None and cur_mm is not initial_mm:
                close_array_memmap(cur_mm)
            raise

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
