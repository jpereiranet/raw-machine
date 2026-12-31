"""Distortion, TCA and vignetting from a catalogue profile, with a single resampling."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import fields
from typing import Any

import numpy as np
from scipy import ndimage

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)

_ROWS = 256


def correct_lens(
    data: np.ndarray, plan: dict[str, Any], *, order: int = 3, device: str = "cpu"
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None]:
    """``(corrected, outside, source_x, source_y)`` for an H×W×3 linear camera RGB image.

    ``outside`` marks output pixels whose source falls off the captured image; they are zero.
    The source coordinates are those of green, or ``None`` when geometry is not changed.
    ``device="gpu"`` computes on CUDA in the same precision; the arrays stay on the host.
    """
    if device != "gpu":
        return _correct_lens(np, ndimage, np.asarray, data, plan, order)
    from scientific_raw.execution import gpu_kernels

    with gpu_kernels.device() as cp:
        from cupyx.scipy import ndimage as gpu_ndimage

        return _correct_lens(cp, gpu_ndimage, cp.asnumpy, data, plan, order)


def _correct_lens(
    xp: Any,
    filters: Any,
    host: Callable[[Any], np.ndarray],
    data: np.ndarray,
    plan: dict[str, Any],
    order: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None]:
    """``correct_lens`` with the array module ``xp`` and its ndimage; one plane at a time."""
    from optics_core import build

    height, width = data.shape[:2]
    correction = build(plan, width, height)
    geometry = any(
        m is not None for m in (correction.distortion, correction.tca_red, correction.tca_blue)
    )
    out = np.empty_like(data)
    outside = np.zeros((height, width), dtype=bool)
    source_x = np.empty((height, width), np.float32) if geometry else None
    source_y = np.empty((height, width), np.float32) if geometry else None
    x = xp.arange(width) + 0.5
    for channel, name in enumerate("rgb"):
        plane = xp.asarray(data[..., channel])
        coefficients = (
            (
                filters.spline_filter(plane.astype(xp.float64), order=order, mode="nearest")
                if order > 1
                else plane
            )
            if geometry
            else None
        )
        for y0 in range(0, height, _ROWS):
            rows = slice(y0, min(y0 + _ROWS, height))
            gx, gy = xp.meshgrid(x, xp.arange(rows.start, rows.stop) + 0.5)
            if geometry:
                sx, sy = correction.source_coordinates(gx, gy, name)
                values = filters.map_coordinates(
                    coefficients,
                    xp.stack((sy - 0.5, sx - 0.5)),
                    order=order,
                    mode="nearest",
                    prefilter=False,
                )
                off = (sx < 0) | (sx > width) | (sy < 0) | (sy > height)
                outside[rows] |= host(off)
                if name == "g":
                    source_x[rows], source_y[rows] = host(sx), host(sy)
            else:
                sx, sy, values = gx, gy, plane[rows].astype(xp.float64)
            if correction.vignetting is not None:
                # Pixels read from outside are zeroed below; do not extrapolate the falloff to them.
                values = values * correction.vignetting.gain(
                    xp.clip(sx, 0, width), xp.clip(sy, 0, height)
                )
            out[rows, :, channel] = host(values)
    out[outside] = 0
    return out, outside, source_x, source_y


class LensProfileOperator:
    """Apply a ``optics_core.select`` document to demosaiced camera RGB."""

    descriptor = OperatorDescriptor(
        operator_id="optics.lens_profile",
        version="1.0.0",
        category="optics",
        input_domains=(Domain.LINEAR_CAMERA_RGB,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.LINEAR_RGB, Layout.RGB),
        allowed_params=("plan", "authorized"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=True,
        correction_id="lens_profile",
        apply_once=True,
        inventory_ref="inventory/algorithms/optics.lens_profile.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        error = None
        plan = params.get("plan")
        if params.get("authorized") is not True:
            error = ScientificRawError(
                ErrorCode.CORRECTION_NOT_AUTHORIZED,
                "Lens correction requires explicit authorization",
            )
        elif not isinstance(plan, dict) or not plan.get("components"):
            error = ScientificRawError(
                ErrorCode.INVALID_PARAMETER, "Lens correction requires a resolved plan"
            )
        elif (
            "chromatic" in plan["components"]
            and "lateral_chromatic_aberration" in context.applied_corrections
        ):
            error = ScientificRawError(
                ErrorCode.DUPLICATE_CORRECTION, "Lateral chromatic aberration was already corrected"
            )
        if error is None:
            return report
        return ValidationReport(valid=False, errors=(error,))

    def plan(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params=dict(params),
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=context.reference_dtype,
            estimated_memory_bytes=buffer.data.nbytes * 3,
        )

    def execute(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> OperatorResult:
        self.plan(buffer, params, context)
        plan = params["plan"]
        device = "gpu" if context.metadata.get("device") == "gpu" else "cpu"
        out, outside, sx, sy = correct_lens(buffer.data, plan, device=device)
        masks = buffer.masks
        if sx is not None:
            row = np.clip(np.floor(sy).astype(np.intp), 0, out.shape[0] - 1)
            column = np.clip(np.floor(sx).astype(np.intp), 0, out.shape[1] - 1)
            moved = (
                {
                    f.name: None if (m := getattr(masks, f.name)) is None else m[row, column]
                    for f in fields(MaskSet)
                }
                if masks is not None
                else {}
            )
            previous = moved.get("invalid")
            empty = outside if previous is None or previous.ndim == 2 else outside[..., None]
            moved["invalid"] = empty.copy() if previous is None else previous | empty
            masks = MaskSet(**moved)
        parts = plan["components"]
        diagnostics = {
            "lens": plan.get("lens"),
            "applied": {
                name: {
                    "source": part["profile"]["source"],
                    "profile_id": part["profile"]["id"],
                    "notes": part["notes"],
                }
                for name, part in parts.items()
            },
            "unavailable": plan.get("unavailable", {}),
            "outside_fraction": float(np.count_nonzero(outside) / outside.size),
        }
        if device == "gpu":
            from scientific_raw.execution import gpu_kernels

            diagnostics |= {**gpu_kernels.gpu_diagnostics(), "compute_dtype": "float64"}
        warnings = tuple(
            f"Lens {name}: not corrected ({reason})"
            for name, reason in plan.get("unavailable", {}).items()
        )
        warnings += tuple(plan.get("warnings", ()))
        result = ImageBuffer(
            out,
            buffer.descriptor,
            masks,
            (*buffer.applied_operations, "optics.lens_profile@1.0.0"),
            buffer.warnings,
        )
        return OperatorResult(
            buffer=result,
            diagnostics=diagnostics,
            warnings=warnings,
            applied_correction_id=self.descriptor.correction_id,
        )
