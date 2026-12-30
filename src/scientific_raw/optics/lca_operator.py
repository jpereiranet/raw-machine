"""Experimental Bayer LCA operator; registration awaits downstream mask support."""

from __future__ import annotations

from typing import Any

from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.optics.lca_adapter import analyze_lca
from scientific_raw.optics.lca_engine import Config, Profile
from scientific_raw.reconstruction.demosaicing.patterns import resolve_bayer_pattern
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


class LcaCfaOperator:
    """Estimate or apply an explicit profile on normalized, full-area Bayer data."""

    descriptor = OperatorDescriptor(
        operator_id="optics.lca_cfa",
        version="2.0.0",
        category="optics",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.NORMALIZED_LINEAR_CFA,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "mode", "roi", "profile", "config", "interpolation"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=True,
        correction_id="lateral_chromatic_aberration",
        apply_once=True,
        inventory_ref="inventory/algorithms/optics.lca_engine.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        try:
            resolve_bayer_pattern(params["visible_pattern"])
            mode = params.get("mode", "auto")
            if mode not in ("auto", "auto_roi", "manual", "profile"):
                raise ValueError("unsupported LCA mode")
            roi = params.get("roi")
            if (mode == "auto_roi") != (roi is not None):
                raise ValueError("ROI is required only for auto_roi")
            profile = params.get("profile")
            if (mode in ("manual", "profile")) != (profile is not None):
                raise ValueError("manual/profile modes require an explicit profile")
            if profile is not None:
                Profile.from_dict(profile)
            Config(**params.get("config", {}))
            if params.get("interpolation", "catmull_rom") not in (
                "bilinear",
                "catmull_rom",
                "lanczos3",
            ):
                raise ValueError("unsupported interpolation")
        except (KeyError, TypeError, ValueError) as exc:
            return ValidationReport(
                valid=False, errors=(ScientificRawError(ErrorCode.INVALID_PARAMETER, str(exc)),)
            )
        return report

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
            estimated_memory_bytes=buffer.data.nbytes * 16,
        )

    def execute(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> OperatorResult:
        self.plan(buffer, params, context)
        raw_profile = params.get("profile")
        out, result = analyze_lca(
            buffer,
            params["visible_pattern"],
            mode=params.get("mode", "auto"),
            roi=params.get("roi"),
            profile=Profile.from_dict(raw_profile) if raw_profile is not None else None,
            config=Config(**params.get("config", {})),
            interpolation=params.get("interpolation", "catmull_rom"),
            device=str(context.metadata.get("device", "cpu")),
        )
        if result.applied:
            out = ImageBuffer(
                out.data,
                out.descriptor,
                out.masks,
                (*out.applied_operations, "optics.lca_cfa@2.0.0"),
                out.warnings,
            )
        warnings = () if result.applied else (f"LCA: {result.status}; no correction applied",)
        if "LOW_RADIAL_COVERAGE" in result.statistics.get("coverage_warnings", []):
            warnings += ("LCA: limited radial coverage; global extrapolation with local evidence.",)
        return OperatorResult(
            buffer=out,
            diagnostics=result.to_dict(),
            warnings=warnings,
            applied_correction_id=self.descriptor.correction_id if result.applied else None,
        )
