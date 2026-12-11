"""Derived display JPEG exporter and export.jpeg operator (ARCH-002)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.export.validity import invalidity_summary, invalidity_warnings
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


def export_derived_jpeg(
    buffer: ImageBuffer,
    output_path: Path,
    *,
    quality: int = 95,
) -> dict[str, Any]:
    """Export a 3-channel RGB ImageBuffer to 8-bit JPEG with explicit clipping metrics."""
    if not (1 <= int(quality) <= 100):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"JPEG quality must be in [1, 100], got {quality}",
        )

    arr = np.asarray(buffer.data, dtype=np.float64)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"JPEG export expects (H, W, 3) RGB buffer, got shape {arr.shape}",
        )

    total = int(arr.size) if arr.size else 1
    below_zero = float(np.count_nonzero(arr < 0.0) / total)
    above_one = float(np.count_nonzero(arr > 1.0) / total)

    scaled = arr * 255.0
    clipped_low = float(np.count_nonzero(scaled < 0.0) / total)
    clipped_high = float(np.count_nonzero(scaled > 255.0) / total)
    u8 = np.clip(np.rint(scaled), 0.0, 255.0).astype(np.uint8)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.fromarray(u8, mode="RGB")
    img.save(str(output_path), format="JPEG", quality=int(quality), subsampling=0)

    return {
        "scientific_raw": True,
        "derived_display_export": True,
        "format": "jpeg",
        "quality": int(quality),
        "encoding": "uint8",
        "domain": buffer.descriptor.domain.value,
        "color_encoding": buffer.descriptor.encoding,
        "out_of_range_below_zero_fraction": below_zero,
        "out_of_range_above_one_fraction": above_one,
        "clipped_low_fraction": clipped_low,
        "clipped_high_fraction": clipped_high,
        "path": str(output_path),
        **invalidity_summary(buffer),
    }


class ExportJpegOperator:
    """Export derived display RGB buffer to 8-bit JPEG."""

    descriptor = OperatorDescriptor(
        operator_id="export.jpeg",
        version="1.0.0",
        category="export",
        input_domains=(Domain.WORKING_LINEAR_RGB, Domain.OUTPUT_ENCODED_RGB),
        output_domain=Domain.OUTPUT_ENCODED_RGB,
        supported_layouts=(Layout.RGB,),
        allowed_params=("output_path", "quality"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=True,
        modifies_samples=True,
        resamples=False,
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
        if "output_path" not in params:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_PARAMETER,
                        "Parameter 'output_path' is required for export.jpeg",
                    ),
                ),
            )
        quality = int(params.get("quality", 95))
        if not (1 <= quality <= 100):
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_PARAMETER,
                        f"JPEG quality must be in [1, 100], got {quality}",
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
                "output_path": str(params["output_path"]),
                "quality": int(params.get("quality", 95)),
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype="uint8",
            estimated_memory_bytes=int(buffer.data.size),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        out_path = Path(str(plan.resolved_params["output_path"]))
        quality = int(plan.resolved_params["quality"])
        meta = export_derived_jpeg(buffer, out_path, quality=quality)
        return OperatorResult(buffer=buffer, diagnostics=meta, warnings=invalidity_warnings(buffer))
