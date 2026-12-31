"""geometry.framing: the last geometric step of a development."""

from __future__ import annotations

from typing import Any

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.framing import Framing
from scientific_raw.core.metadata import Geometry, ProcessingContext
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


def _framing(params: dict[str, Any]) -> Framing:
    crop = params.get("crop")
    try:
        return Framing(
            orientation=params.get("orientation", 0),
            angle_degrees=float(params.get("angle_degrees", 0.0)),
            crop=None
            if crop is None
            else (float(crop[0]), float(crop[1]), float(crop[2]), float(crop[3])),
        )
    except (IndexError, TypeError, ValueError) as exc:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, str(exc)) from exc


class FramingOperator:
    """Turn a demosaiced image and its masks to the orientation of the output."""

    descriptor = OperatorDescriptor(
        operator_id="geometry.framing",
        version="1.0.0",
        category="transform",
        input_domains=(Domain.LINEAR_CAMERA_RGB, Domain.XYZ_D50, Domain.WORKING_LINEAR_RGB),
        output_domain=Domain.WORKING_LINEAR_RGB,  # the input domain is preserved
        supported_layouts=(Layout.LINEAR_RGB, Layout.XYZ, Layout.RGB),
        allowed_params=("orientation", "angle_degrees", "crop"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=False,
        inventory_ref="inventory/operators/geometry.framing.yaml",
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
        try:
            framing = _framing(params)
            if framing.angle_degrees or framing.crop is not None:
                raise ScientificRawError(
                    ErrorCode.UNSUPPORTED_INPUT, "Free rotation and crop are not implemented yet"
                )
        except ScientificRawError as exc:
            return ValidationReport(valid=False, errors=(exc,))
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
            resolved_params={"orientation": _framing(params).orientation},
            input_domain=buffer.descriptor.domain,
            output_domain=buffer.descriptor.domain,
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
        framing = _framing(params)
        data = framing.apply(buffer.data)
        masks = buffer.masks
        if masks is not None:
            masks = MaskSet(
                **{
                    name: None
                    if getattr(masks, name) is None
                    else framing.apply(getattr(masks, name))
                    for name in ("saturated", "negative", "invalid", "near_saturated")
                }
            )
        height, width = data.shape[:2]
        descriptor = buffer.descriptor.model_copy(
            update={"geometry": Geometry(visible_size=(width, height), orientation=0)}
        )
        return OperatorResult(
            buffer=ImageBuffer(
                data=data,
                descriptor=descriptor,
                masks=masks,
                applied_operations=(
                    *buffer.applied_operations,
                    f"{self.descriptor.operator_id}@{self.descriptor.version}",
                ),
                warnings=buffer.warnings,
            ),
            diagnostics={**framing.describe(), "output_size": [width, height]},
            resolved_params=dict(plan.resolved_params),
        )
