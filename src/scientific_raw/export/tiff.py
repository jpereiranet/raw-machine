"""Scientific TIFF/BigTIFF exporter and export.tiff operator (ARCH-002, H07)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import tifffile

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

_BIGTIFF_THRESHOLD_BYTES = int(3.5 * 1024 * 1024 * 1024)


def export_scientific_tiff(
    buffer: ImageBuffer,
    output_path: Path,
    *,
    encoding: str = "float32",
    uint16_scale: float = 65535.0,
    bigtiff: bool | None = None,
) -> dict[str, Any]:
    """Export an ImageBuffer to scientific TIFF without fake sRGB tagging (ARCH-002)."""
    if encoding not in ("float32", "uint16"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported TIFF encoding {encoding!r}; expected 'float32' or 'uint16'",
        )

    raw_arr = np.asarray(buffer.data)
    total = int(raw_arr.size)
    height = raw_arr.shape[0] if raw_arr.ndim >= 1 else 1
    chunk_rows = 512

    below_zero_cnt = 0
    above_one_cnt = 0
    clipped_low_cnt = 0
    clipped_high_cnt = 0

    if encoding == "float32":
        out_arr = raw_arr.astype(np.float32, copy=False)
        for y0 in range(0, height, chunk_rows):
            chunk = raw_arr[y0 : y0 + chunk_rows]
            below_zero_cnt += int(np.count_nonzero(chunk < 0.0))
            above_one_cnt += int(np.count_nonzero(chunk > 1.0))
    else:
        out_arr = np.empty(raw_arr.shape, dtype=np.uint16)
        scale = float(uint16_scale)
        for y0 in range(0, height, chunk_rows):
            y1 = min(y0 + chunk_rows, height)
            chunk = np.asarray(raw_arr[y0:y1], dtype=np.float64)
            below_zero_cnt += int(np.count_nonzero(chunk < 0.0))
            above_one_cnt += int(np.count_nonzero(chunk > 1.0))
            scaled = chunk * scale
            clipped_low_cnt += int(np.count_nonzero(scaled < 0.0))
            clipped_high_cnt += int(np.count_nonzero(scaled > 65535.0))
            out_arr[y0:y1] = np.clip(np.rint(scaled), 0.0, 65535.0).astype(np.uint16)

    below_zero = float(below_zero_cnt / total) if total else 0.0
    above_one = float(above_one_cnt / total) if total else 0.0
    clipped_low = float(clipped_low_cnt / total) if total else 0.0
    clipped_high = float(clipped_high_cnt / total) if total else 0.0

    use_bigtiff = (
        bool(bigtiff)
        if bigtiff is not None
        else (out_arr.nbytes >= _BIGTIFF_THRESHOLD_BYTES)
    )
    metadata = {
        "scientific_raw": True,
        "domain": buffer.descriptor.domain.value,
        "layout": buffer.descriptor.layout.value,
        "channels": list(buffer.descriptor.channels),
        "white_balance_state": buffer.descriptor.white_balance_state.value,
        "encoding": encoding,
        "bigtiff": use_bigtiff,
        "uint16_scale": float(uint16_scale) if encoding == "uint16" else None,
        "out_of_range_below_zero_fraction": below_zero,
        "out_of_range_above_one_fraction": above_one,
        "clipped_low_fraction": clipped_low,
        "clipped_high_fraction": clipped_high,
        "applied_operations": list(buffer.applied_operations),
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    metadata.update(invalidity_summary(buffer))
    photometric = "rgb" if out_arr.ndim == 3 and out_arr.shape[2] == 3 else "minisblack"
    tifffile.imwrite(
        str(output_path),
        out_arr,
        bigtiff=use_bigtiff,
        photometric=photometric,
        description=json.dumps(metadata, ensure_ascii=False),
    )
    return metadata


class ExportTiffOperator:
    """Export linear scientific image buffer to TIFF."""

    descriptor = OperatorDescriptor(
        operator_id="export.tiff",
        version="1.0.0",
        category="export",
        input_domains=(
            Domain.LINEAR_CAMERA_RGB,
            Domain.XYZ_D50,
            Domain.WORKING_LINEAR_RGB,
            Domain.NORMALIZED_LINEAR_CFA,
        ),
        output_domain=Domain.OUTPUT_ENCODED_RGB,
        supported_layouts=(Layout.LINEAR_RGB, Layout.XYZ, Layout.RGB, Layout.BAYER),
        allowed_params=("output_path", "encoding", "uint16_scale"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=False,
        inventory_ref="inventory/operators/export.tiff.yaml",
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
                        "Parameter 'output_path' is required for export.tiff",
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
        encoding = str(params.get("encoding", "float32"))
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "output_path": str(params["output_path"]),
                "encoding": encoding,
                "uint16_scale": float(params.get("uint16_scale", 65535.0)),
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=encoding,
            estimated_memory_bytes=int(buffer.data.nbytes),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        out_path = Path(plan.resolved_params["output_path"])
        encoding = plan.resolved_params["encoding"]
        uint16_scale = float(plan.resolved_params["uint16_scale"])

        meta = export_scientific_tiff(
            buffer, out_path, encoding=encoding, uint16_scale=uint16_scale
        )
        out_desc = buffer.descriptor.model_copy(
            update={
                "domain": Domain.OUTPUT_ENCODED_RGB,
                "encoding": f"tiff_{encoding}",
            }
        )
        out_buf = ImageBuffer(
            data=buffer.data,
            descriptor=out_desc,
            masks=buffer.masks,
            applied_operations=(
                *buffer.applied_operations,
                f"{self.descriptor.operator_id}@{self.descriptor.version}",
            ),
            warnings=buffer.warnings,
        )
        return OperatorResult(buffer=out_buf, diagnostics=meta, warnings=invalidity_warnings(buffer))
