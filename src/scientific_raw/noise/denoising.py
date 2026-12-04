"""Optional noise-aware CFA/RGB denoising (disabled by default in strict scientific mode)."""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.decoders.cfa import CFA_PLANE_ORDER, bayer_plane_masks
from scientific_raw.noise.poisson_gaussian import PoissonGaussianModel
from scientific_raw.reconstruction.demosaicing.patterns import resolve_bayer_pattern
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


def denoise_cfa_same_phase_bilateral(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    model: PoissonGaussianModel,
    *,
    radius: int = 1,
    strength: float = 1.0,
    dtype: str = "float64",
) -> np.ndarray:
    """Apply same-phase bilateral filtering on 2D Bayer CFA guided by Poisson-Gaussian variance.

    Never mixes R, G1, G2, and B planes and preserves < 0 and > 1 without clipping.
    """
    arr = np.asarray(cfa, dtype=np.float64)
    if arr.ndim != 2:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected 2D CFA array, got shape {arr.shape}",
        )
    h, w = arr.shape
    masks = bayer_plane_masks((h, w), visible_pattern)
    out = arr.copy()

    # Step-2 offsets operate strictly within the same Bayer phase!
    step = 2
    p = np.pad(arr, radius * step, mode="reflect")
    c = arr
    var_c = np.maximum(model.variance(c), 1e-12) * (float(strength) ** 2)

    num = np.zeros_like(arr, dtype=np.float64)
    den = np.zeros_like(arr, dtype=np.float64)
    pad = radius * step

    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            oy = dy * step
            ox = dx * step
            nbr = p[pad + oy : pad + oy + h, pad + ox : pad + ox + w]
            diff = nbr - c
            spatial_w = np.exp(-0.5 * (dy * dy + dx * dx) / max(radius, 1))
            range_w = np.exp(-0.5 * (diff * diff) / var_c)
            w_tot = spatial_w * range_w
            num += w_tot * nbr
            den += w_tot

    filtered = num / np.maximum(den, 1e-12)
    for plane in CFA_PLANE_ORDER:
        m = masks[plane]
        out[m] = filtered[m]

    if dtype == "float32":
        return out.astype(np.float32)
    return out


class CfaNoiseAwareDenoiseOperator:
    """Optional CFA denoising operator (blocked in strict scientific mode unless authorized)."""

    descriptor = OperatorDescriptor(
        operator_id="noise.denoise_cfa",
        version="1.0.0",
        category="noise",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.NORMALIZED_LINEAR_CFA,
        supported_layouts=(Layout.BAYER,),
        allowed_params=(
            "visible_pattern",
            "noise_model",
            "radius",
            "strength",
            "authorized",
            "target_dtype",
        ),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="cfa_denoising",
        apply_once=True,
        inventory_ref="inventory/operators/noise.denoise_cfa.yaml",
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
        authorized = bool(params.get("authorized", False))
        if context.mode == "strict" and not authorized:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.CORRECTION_NOT_AUTHORIZED,
                        (
                            "Denoising is disabled by default in strict scientific mode; "
                            "pass authorized=True or use mode='experimental'"
                        ),
                    ),
                ),
            )
        if "visible_pattern" not in params or "noise_model" not in params:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.MISSING_CALIBRATION_CONTEXT,
                        "Parameters 'visible_pattern' and 'noise_model' are required",
                    ),
                ),
            )
        resolve_bayer_pattern(params["visible_pattern"])
        return report

    def plan(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "radius": int(params.get("radius", 1)),
                "strength": float(params.get("strength", 1.0)),
                "target_dtype": target_dtype,
            },
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(buffer.data.nbytes),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        pattern = resolve_bayer_pattern(params["visible_pattern"])
        nm = params["noise_model"]
        model = nm if isinstance(nm, PoissonGaussianModel) else PoissonGaussianModel(**nm)
        target_dtype = str(plan.resolved_params["target_dtype"])

        out_data = denoise_cfa_same_phase_bilateral(
            buffer.data,
            pattern,
            model,
            radius=int(plan.resolved_params["radius"]),
            strength=float(plan.resolved_params["strength"]),
            dtype=target_dtype,
        )
        masks = MaskSet(
            saturated=buffer.masks.saturated if buffer.masks is not None else None,
            negative=(out_data < 0.0),
            invalid=buffer.masks.invalid if buffer.masks is not None else None,
            near_saturated=buffer.masks.near_saturated if buffer.masks is not None else None,
        )
        out_desc = buffer.descriptor.model_copy(update={"dtype": target_dtype})
        out_buf = ImageBuffer(
            data=out_data,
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
                "a": model.a,
                "b": model.b,
                "radius": plan.resolved_params["radius"],
                "strength": plan.resolved_params["strength"],
            },
            applied_correction_id=self.descriptor.correction_id,
        )
