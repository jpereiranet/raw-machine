"""Scientific TIFF/BigTIFF exporter and export.tiff operator (ARCH-002, H07)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import tifffile

from scientific_raw.color.icc import not_embedded, profile_for_descriptor
from scientific_raw.core.atomic_io import atomic_write_target
from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.execution.parallel import map_row_blocks
from scientific_raw.export.validity import (
    ensure_all_finite,
    invalidity_summary,
    invalidity_warnings,
    quantize_float_block,
)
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
    """Export an ImageBuffer to scientific TIFF (ARCH-002).

    A buffer in a standard space carries its ICC profile. Camera RGB and CFA data carry none:
    tagging them would declare a space they are not in.
    """
    if encoding not in ("float32", "uint16"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported TIFF encoding {encoding!r}; expected 'float32' or 'uint16'",
        )
    if (
        isinstance(uint16_scale, bool)
        or not np.isfinite(float(uint16_scale))
        or float(uint16_scale) <= 0.0
    ):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"uint16_scale must be finite and > 0, got {uint16_scale!r}",
        )

    raw_arr = np.asarray(buffer.data)
    total = int(raw_arr.size)
    scale = float(uint16_scale)
    if encoding == "float32":
        out_arr = raw_arr.astype(np.float32, copy=False)
    else:
        out_arr = np.empty(raw_arr.shape, dtype=np.uint16)

    def _process(rows: slice) -> tuple[int, int, int, int, int]:
        if encoding == "float32":
            chunk_in = raw_arr[rows]
            chunk_out = out_arr[rows]
            non_finite = int(chunk_out.size - np.count_nonzero(np.isfinite(chunk_out)))
            if np.issubdtype(raw_arr.dtype, np.floating):
                non_finite = max(
                    non_finite,
                    int(chunk_in.size - np.count_nonzero(np.isfinite(chunk_in))),
                )
            if non_finite > 0:
                return (0, 0, 0, 0, non_finite)
            return (
                int(np.count_nonzero(chunk_in < 0.0)),
                int(np.count_nonzero(chunk_in > 1.0)),
                0,
                0,
                0,
            )
        quantized, block_counts = quantize_float_block(
            raw_arr[rows],
            scale=scale,
            max_int=65535.0,
            out_dtype=np.dtype(np.uint16),
        )
        if quantized is not None:
            out_arr[rows] = quantized
        return block_counts

    counts = map_row_blocks(_process, raw_arr.shape[0])
    below_zero_cnt, above_one_cnt, clipped_low_cnt, clipped_high_cnt, non_finite_cnt = (
        int(sum(block[i] for block in counts)) for i in range(5)
    )
    ensure_all_finite(non_finite_cnt, total, format_label=f"TIFF ({encoding})")

    below_zero = float(below_zero_cnt / total) if total else 0.0
    above_one = float(above_one_cnt / total) if total else 0.0
    clipped_low = float(clipped_low_cnt / total) if total else 0.0
    clipped_high = float(clipped_high_cnt / total) if total else 0.0

    use_bigtiff = (
        bool(bigtiff) if bigtiff is not None else (out_arr.nbytes >= _BIGTIFF_THRESHOLD_BYTES)
    )
    metadata: dict[str, Any] = {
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
        "non_finite_fraction": 0.0,
        "applied_operations": list(buffer.applied_operations),
    }

    metadata.update(invalidity_summary(buffer))
    photometric = "rgb" if out_arr.ndim == 3 and out_arr.shape[2] == 3 else "minisblack"
    profile = profile_for_descriptor(buffer.descriptor) if photometric == "rgb" else None
    if profile is None:
        metadata["icc_profile"] = not_embedded("NOT_A_STANDARD_COLOR_SPACE")
    elif encoding == "uint16" and scale != 65535.0:
        # The profile reads 65535 as 1.0; with another scale it would misstate the values.
        profile = None
        metadata["icc_profile"] = not_embedded("NONSTANDARD_UINT16_SCALE")
    else:
        metadata["icc_profile"] = profile.describe()
    with atomic_write_target(output_path, suffix=f"{output_path.suffix or '.tif'}.tmp") as tmp_path:
        tifffile.imwrite(
            str(tmp_path),
            out_arr,
            bigtiff=use_bigtiff,
            photometric=photometric,
            description=json.dumps(metadata, ensure_ascii=False),
            iccprofile=None if profile is None else profile.data,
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
        return OperatorResult(
            buffer=out_buf,
            diagnostics=meta,
            warnings=invalidity_warnings(buffer),
            resolved_params=dict(plan.resolved_params),
        )
