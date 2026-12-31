"""Derived display JPEG exporter and export.jpeg operator (ARCH-002)."""

from __future__ import annotations

import math
import re
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from PIL.TiffImagePlugin import IFDRational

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


def _to_ifd_rational(value: Any, *, max_denom: int = 1_000_000) -> IFDRational | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    fval = float(value)
    if not math.isfinite(fval) or fval <= 0.0:
        return None
    frac = Fraction(fval).limit_denominator(max_denom)
    return IFDRational(frac.numerator, frac.denominator)


def _format_exif_datetime(raw_ts: Any) -> str | None:
    if not isinstance(raw_ts, str) or not raw_ts.strip():
        return None
    text = raw_ts.strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.strftime("%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


def _build_basic_exif(exif_metadata: dict[str, Any] | None) -> Image.Exif | None:
    if not exif_metadata:
        return None
    exif = Image.Exif()
    has_any = False

    make = exif_metadata.get("camera_make")
    if isinstance(make, str) and make.strip():
        exif[271] = make.strip()
        has_any = True

    model = exif_metadata.get("camera_model")
    if isinstance(model, str) and model.strip():
        exif[272] = model.strip()
        has_any = True

    exif_ifd = exif.get_ifd(0x8769)

    exp_rat = _to_ifd_rational(exif_metadata.get("exposure_time_s"))
    if exp_rat is not None:
        exif_ifd[33434] = exp_rat
        has_any = True

    fnum_rat = _to_ifd_rational(exif_metadata.get("aperture_f_number"), max_denom=1000)
    if fnum_rat is not None:
        exif_ifd[33437] = fnum_rat
        has_any = True

    iso_val = exif_metadata.get("iso")
    if (
        not isinstance(iso_val, bool)
        and isinstance(iso_val, (int, float))
        and math.isfinite(float(iso_val))
        and float(iso_val) > 0.0
    ):
        exif_ifd[34855] = int(round(float(iso_val)))
        has_any = True

    # EXIF DateTimeOriginal is the camera clock; a UTC instant is used only if that is all there is.
    local = exif_metadata.get("timestamp_local")
    taken = local or exif_metadata.get("timestamp_utc")
    dt_str = _format_exif_datetime(taken)
    if dt_str is not None:
        exif_ifd[36867] = dt_str
        offset = (
            exif_metadata.get("utc_offset")
            if local
            else ("+00:00" if str(taken).endswith(("+00:00", "Z")) else None)
        )
        if offset:
            exif_ifd[36881] = offset
        decimals = re.search(r":\d{2}\.(\d+)", str(taken))
        if decimals:
            exif_ifd[37521] = decimals.group(1)
        has_any = True

    focal_rat = _to_ifd_rational(exif_metadata.get("focal_length_mm"), max_denom=1000)
    if focal_rat is not None:
        exif_ifd[37386] = focal_rat
        has_any = True

    lens = exif_metadata.get("lens_model")
    if isinstance(lens, str) and lens.strip():
        exif_ifd[42036] = lens.strip()
        has_any = True

    return exif if has_any else None


def export_derived_jpeg(
    buffer: ImageBuffer,
    output_path: Path,
    *,
    quality: int = 95,
    exif_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Export a 3-channel RGB ImageBuffer to 8-bit JPEG with explicit clipping metrics."""
    if not (1 <= int(quality) <= 100):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"JPEG quality must be in [1, 100], got {quality}",
        )

    arr = np.asarray(buffer.data)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"JPEG export expects (H, W, 3) RGB buffer, got shape {arr.shape}",
        )

    total = int(arr.size) if arr.size else 1
    u8 = np.empty(arr.shape, dtype=np.uint8)

    def _quantize(rows: slice) -> tuple[int, int, int, int, int]:
        quantized, block_counts = quantize_float_block(
            arr[rows],
            scale=255.0,
            max_int=255.0,
            out_dtype=np.dtype(np.uint8),
        )
        if quantized is not None:
            u8[rows] = quantized
        return block_counts

    counts = map_row_blocks(_quantize, arr.shape[0])
    below_zero_cnt, above_one_cnt, clipped_low_cnt, clipped_high_cnt, non_finite_cnt = (
        int(sum(block[i] for block in counts)) for i in range(5)
    )
    ensure_all_finite(non_finite_cnt, int(arr.size), format_label="JPEG")
    below_zero, above_one, clipped_low, clipped_high = (
        float(cnt / total)
        for cnt in (below_zero_cnt, above_one_cnt, clipped_low_cnt, clipped_high_cnt)
    )

    img = Image.fromarray(u8, mode="RGB")
    exif = _build_basic_exif(exif_metadata)
    save_kwargs: dict[str, Any] = {
        "format": "JPEG",
        "quality": int(quality),
        "subsampling": 0,
    }
    if exif is not None:
        save_kwargs["exif"] = exif.tobytes()
    profile = profile_for_descriptor(buffer.descriptor)
    if profile is not None:
        save_kwargs["icc_profile"] = profile.data
    with atomic_write_target(output_path, suffix=f"{output_path.suffix or '.jpg'}.tmp") as tmp_path:
        img.save(str(tmp_path), **save_kwargs)

    return {
        "scientific_raw": True,
        "derived_display_export": True,
        "format": "jpeg",
        "quality": int(quality),
        "encoding": "uint8",
        "dimensions": [int(u8.shape[1]), int(u8.shape[0])],
        "exif_embedded": exif is not None,
        "icc_profile": not_embedded("NOT_A_STANDARD_COLOR_SPACE")
        if profile is None
        else profile.describe(),
        "domain": buffer.descriptor.domain.value,
        "color_encoding": buffer.descriptor.encoding,
        "out_of_range_below_zero_fraction": below_zero,
        "out_of_range_above_one_fraction": above_one,
        "clipped_low_fraction": clipped_low,
        "clipped_high_fraction": clipped_high,
        "non_finite_fraction": 0.0,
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
        allowed_params=("output_path", "quality", "exif_metadata"),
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
        resolved: dict[str, Any] = {
            "output_path": str(params["output_path"]),
            "quality": int(params.get("quality", 95)),
        }
        if params.get("exif_metadata") is not None:
            resolved["exif_metadata"] = dict(params["exif_metadata"])
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params=resolved,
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
        exif_metadata = plan.resolved_params.get("exif_metadata")
        meta = export_derived_jpeg(buffer, out_path, quality=quality, exif_metadata=exif_metadata)
        return OperatorResult(
            buffer=buffer,
            diagnostics=meta,
            warnings=invalidity_warnings(buffer),
            resolved_params=dict(plan.resolved_params),
        )
