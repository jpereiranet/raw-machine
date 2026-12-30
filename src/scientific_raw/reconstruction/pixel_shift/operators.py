"""Registered Pixel-Shift reconstruction operator (reconstruction.pixel_shift@1.0.0)."""

from __future__ import annotations

from typing import Any

from scientific_raw.core.buffers import ImageBuffer, MaskSet, RawSequence
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import Geometry, ProcessingContext
from scientific_raw.reconstruction.demosaicing.algorithms.malvar2004 import demosaic_malvar2004
from scientific_raw.reconstruction.demosaicing.patterns import resolve_bayer_pattern
from scientific_raw.reconstruction.multiframe.sequence_validator import (
    validate_pixel_shift_sequence,
)
from scientific_raw.reconstruction.pixel_shift.accumulator import (
    PixelShiftMode,
    reconstruct_pixel_shift,
)
from scientific_raw.reconstruction.pixel_shift.protocol import (
    GENERIC_BAYER_4PHASE_V1,
    CameraProtocol,
)
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


class PixelShiftOperator:
    """Reconstruct a RawSequence of Bayer frames into LINEAR_CAMERA_RGB."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.pixel_shift",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER, Layout.SEQUENCE),
        allowed_params=(
            "sequence",
            "visible_pattern",
            "protocol",
            "mode",
            "motion_std_threshold",
            "max_photometric_drift",
            "target_dtype",
        ),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=False,
        inventory_ref="inventory/algorithms/reconstruction.pixel_shift.yaml",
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
        seq = params.get("sequence")
        if not isinstance(seq, RawSequence):
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.UNSUPPORTED_INPUT,
                        "Parameter 'sequence' (RawSequence) is required for reconstruction.pixel_shift",
                    ),
                ),
            )
        if "visible_pattern" not in params:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.MISSING_CALIBRATION_CONTEXT,
                        "Parameter 'visible_pattern' is required for reconstruction.pixel_shift",
                    ),
                ),
            )
        resolve_bayer_pattern(params["visible_pattern"])
        protocol = params.get("protocol", GENERIC_BAYER_4PHASE_V1)
        if not isinstance(protocol, CameraProtocol):
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_PARAMETER,
                        "Parameter 'protocol' must be a CameraProtocol",
                    ),
                ),
            )
        validate_pixel_shift_sequence(seq, protocol)
        return report

    def plan(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        protocol: CameraProtocol = params.get("protocol", GENERIC_BAYER_4PHASE_V1)
        mode: PixelShiftMode = params.get("mode", "masked_scientific")
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        scale = protocol.output_scale
        bytes_per_sample = 8 if target_dtype == "float64" else 4
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "protocol_id": protocol.protocol_id,
                "mode": mode,
                "output_scale": scale,
                "target_dtype": target_dtype,
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(buffer.data.size * scale * scale * 3 * bytes_per_sample),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        seq: RawSequence = params["sequence"]
        pattern = resolve_bayer_pattern(params["visible_pattern"])
        protocol: CameraProtocol = params.get("protocol", GENERIC_BAYER_4PHASE_V1)
        mode: PixelShiftMode = plan.resolved_params["mode"]
        target_dtype = str(plan.resolved_params["target_dtype"])

        frames = tuple(f.buffer.data for f in seq.frames)
        valid_masks = tuple(
            ~(f.buffer.masks.invalid | f.buffer.masks.saturated)
            if f.buffer.masks is not None
            and f.buffer.masks.invalid is not None
            and f.buffer.masks.saturated is not None
            else (
                ~f.buffer.masks.invalid
                if f.buffer.masks is not None and f.buffer.masks.invalid is not None
                else (
                    ~f.buffer.masks.saturated
                    if f.buffer.masks is not None and f.buffer.masks.saturated is not None
                    else None
                )
            )
            for f in seq.frames
        )

        fb_fn = (
            (lambda cfa: demosaic_malvar2004(cfa, pattern, dtype=target_dtype))
            if mode == "hybrid"
            else None
        )
        ps_res = reconstruct_pixel_shift(
            frames,
            pattern,
            protocol=protocol,
            mode=mode,
            valid_masks=valid_masks,
            motion_std_threshold=float(params.get("motion_std_threshold", 0.02)),
            max_photometric_drift=float(params.get("max_photometric_drift", 0.02)),
            fallback_demosaic_fn=fb_fn,
            dtype=target_dtype,
        )

        h_out, w_out = ps_res.rgb.shape[:2]
        out_desc = buffer.descriptor.model_copy(
            update={
                "domain": Domain.LINEAR_CAMERA_RGB,
                "layout": Layout.LINEAR_RGB,
                "channels": ("R", "G", "B"),
                "coordinate_system": CoordinateSystem.RECONSTRUCTED,
                "geometry": Geometry(visible_size=(w_out, h_out)),
                "dtype": target_dtype,
            }
        )
        out_masks = MaskSet(
            invalid=~ps_res.valid_mask,
            negative=(ps_res.rgb < 0.0).any(axis=-1),
        )
        out_buf = ImageBuffer(
            data=ps_res.rgb,
            descriptor=out_desc,
            masks=out_masks,
            applied_operations=(
                *buffer.applied_operations,
                f"{self.descriptor.operator_id}@{self.descriptor.version}",
            ),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=out_buf,
            diagnostics={
                "protocol_id": protocol.protocol_id,
                "mode": mode,
                "output_scale": protocol.output_scale,
                "measured_fraction": ps_res.measured_fraction,
                "photometric_stable": ps_res.photometric_report.stable,
                "max_photometric_drift": ps_res.photometric_report.max_relative_drift,
                "interpolated_fraction": float(ps_res.interpolated_mask.mean()),
            },
        )
