"""Registered DCP color transformation operator (color.dcp_transform)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from scientific_raw.color.evaluator import (
    apply_profile_hue_sat_map,
    compute_camera_to_xyz_d50_matrix,
    evaluate_camera_rgb_to_xyz_d50,
    resolve_hue_sat_table,
    resolve_illuminant_mix,
)
from scientific_raw.color.hue_sat_map import apply_hue_sat_table
from scientific_raw.color.profile import ProfileDefinition
from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout, WhiteBalanceState
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.execution.parallel import negative_mask
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


class DcpTransformOperator:
    """Transform LINEAR_CAMERA_RGB to XYZ_D50 using a resolved ProfileDefinition."""

    descriptor = OperatorDescriptor(
        operator_id="color.dcp_transform",
        version="1.0.0",
        category="color",
        input_domains=(Domain.LINEAR_CAMERA_RGB, Domain.DCP_INPUT_CAMERA_RGB),
        output_domain=Domain.XYZ_D50,
        supported_layouts=(Layout.LINEAR_RGB,),
        allowed_params=("profile", "mode", "camera_neutral", "target_dtype"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="dcp_characterization",
        apply_once=True,
        inventory_ref="inventory/operators/color.dcp_transform.yaml",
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
        if buffer.descriptor.white_balance_state not in (
            WhiteBalanceState.UNBALANCED,
            WhiteBalanceState.NOT_APPLICABLE,
        ):
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.DUPLICATE_CORRECTION,
                        (
                            "Input buffer already has white balance applied "
                            f"({buffer.descriptor.white_balance_state.value}); "
                            "DCP evaluator applies neutral once"
                        ),
                    ),
                ),
            )
        profile = params.get("profile")
        if not isinstance(profile, ProfileDefinition):
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.MISSING_CALIBRATION_CONTEXT,
                        "Parameter 'profile' must be a resolved ProfileDefinition",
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
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        mode = str(params.get("mode", "colorimetric"))
        profile: ProfileDefinition = params["profile"]
        compute_camera_to_xyz_d50_matrix(
            profile,
            camera_neutral=params.get("camera_neutral"),
            mode=mode,
        )
        bytes_per_sample = 8 if target_dtype == "float64" else 4
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "mode": mode,
                "target_dtype": target_dtype,
                "camera_neutral": (
                    list(params["camera_neutral"])
                    if params.get("camera_neutral") is not None
                    else None
                ),
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(buffer.data.size * bytes_per_sample),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        profile: ProfileDefinition = params["profile"]
        mode = plan.resolved_params["mode"]
        target_dtype = plan.resolved_params["target_dtype"]

        mat = compute_camera_to_xyz_d50_matrix(
            profile,
            camera_neutral=params.get("camera_neutral"),
            mode=mode,
        )
        use_gpu = context.metadata.get("backend") == "gpu"
        neutral = params.get("camera_neutral")
        table = resolve_hue_sat_table(profile, camera_neutral=neutral, mode=mode)
        if use_gpu:
            from scientific_raw.execution import gpu_kernels

            stage = (
                None
                if table is None
                else (
                    lambda xp, block: apply_hue_sat_table(
                        block, table, xp=xp, clip_to_reference=mode == "evaluator_reproduction"
                    )
                )
            )
            xyz = gpu_kernels.transform_pixels(buffer.data, mat, stage=stage)
        else:
            xyz = evaluate_camera_rgb_to_xyz_d50(buffer.data, mat, dtype=target_dtype)
            xyz = apply_profile_hue_sat_map(xyz, profile, camera_neutral=neutral, mode=mode)

        masks = (
            MaskSet(
                saturated=buffer.masks.saturated,
                negative=negative_mask(xyz),
                invalid=buffer.masks.invalid,
                near_saturated=buffer.masks.near_saturated,
            )
            if buffer.masks is not None
            else MaskSet(negative=negative_mask(xyz))
        )
        mix = resolve_illuminant_mix(
            profile, camera_neutral=params.get("camera_neutral"), mode=mode
        )
        out_desc = buffer.descriptor.model_copy(
            update={
                "domain": Domain.XYZ_D50,
                "layout": Layout.XYZ,
                "channels": ("X", "Y", "Z"),
                "white_balance_state": WhiteBalanceState.D50_ADAPTED,
                "dtype": target_dtype,
            }
        )
        out_buf = ImageBuffer(
            data=xyz,
            descriptor=out_desc,
            masks=masks,
            applied_operations=(
                *buffer.applied_operations,
                f"{self.descriptor.operator_id}@{self.descriptor.version}",
            ),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=out_buf,
            diagnostics={
                "mode": mode,
                "profile_sha256": profile.profile_sha256,
                "payload_source": profile.payload_source,
                "binary_integrity": profile.binary_integrity,
                "camera_to_xyz_d50": mat.tolist(),
                "hue_sat_map_applied": table is not None,
                "illuminant_mix": None if mix is None else asdict(mix),
                **(gpu_kernels.gpu_diagnostics() if use_gpu else {}),
            },
            applied_correction_id=self.descriptor.correction_id,
        )
