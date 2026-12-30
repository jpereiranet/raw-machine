"""Recipe adapter for the shared float64 CFA-NLM reference implementation."""

from __future__ import annotations

from contextlib import nullcontext
from typing import Any

from scientific_raw.core.buffers import ImageBuffer, MaskSet, RawFrame
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.execution.backend import GPU_LOCK, prepare_cupy_environment
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)


class CfaNlmOperator:
    """Optional correction; runtime inputs are capture-bound and never JSON code."""

    descriptor = OperatorDescriptor(
        operator_id="noise.cfa_nlm",
        version="1.0.0",
        category="noise",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.NORMALIZED_LINEAR_CFA,
        supported_layouts=(Layout.BAYER,),
        allowed_params=(
            "visible_pattern",
            "denominators_dn",
            "source",
            "strength",
            "h",
            "patch_size_raw",
            "search_radius_raw",
            "max_pixels",
            "manual_model",
            "authorized",
            "tile_size_raw",
            "max_output_bytes",
            "force_tiles",
            "chart_roi_sha256",
            "backend",
            "max_vram_bytes",
            "external_profile",
        ),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=False,
        correction_id="cfa_denoising",
        apply_once=True,
        inventory_ref="inventory/operators/noise.cfa_nlm.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        if context.reference_dtype != "float64":
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_PARAMETER, "CFA-NLM reference requires float64"
                    ),
                ),
            )
        if params.get("authorized") is not True:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.CORRECTION_NOT_AUTHORIZED,
                        "CFA-NLM requires explicit authorization",
                    ),
                ),
            )
        if "visible_pattern" not in params or "denominators_dn" not in params:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.MISSING_CALIBRATION_CONTEXT,
                        "CFA pattern and denominators are required",
                    ),
                ),
            )
        try:
            from sensor_noise_core import NlmConfig, ResolveOptions

            NlmConfig(
                strength=params.get("strength", 0.3),
                h=params.get("h", 0.8),
                patch_size_raw=params.get("patch_size_raw", 5),
                search_radius_raw=params.get("search_radius_raw", 10),
                max_pixels=params.get("max_pixels", 4_000_000),
            )
            ResolveOptions(
                source=params.get("source", "AUTO"), strength=params.get("strength", 0.3)
            )
            tile = params.get("tile_size_raw", (1024, 1024))
            if (
                not isinstance(tile, (tuple, list))
                or len(tile) != 2
                or any(type(v) is not int or v <= 0 or v % 2 for v in tile)
            ):
                raise ValueError("tile dimensions must be positive even integers")
            if (
                type(params.get("max_output_bytes", 1_073_741_824)) is not int
                or params.get("max_output_bytes", 1_073_741_824) <= 0
                or type(params.get("max_vram_bytes", 536_870_912)) is not int
                or params.get("max_vram_bytes", 536_870_912) <= 0
                or params.get("backend", "cpu") not in ("cpu", "gpu")
                or type(params.get("force_tiles", False)) is not bool
            ):
                raise ValueError("invalid tile resource configuration")
        except (ImportError, ValueError, TypeError, OverflowError) as exc:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.INVALID_PARAMETER, f"Invalid CFA-NLM configuration: {exc}"
                    ),
                ),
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
            target_dtype="float64",
            estimated_memory_bytes=int(buffer.data.size * 160),
        )

    def execute(
        self, buffer: ImageBuffer, params: dict[str, Any], context: ProcessingContext
    ) -> OperatorResult:
        self.plan(buffer, params, context)
        from sensor_noise_core import (
            NlmConfig,
            ResolveOptions,
            compare_noise,
            denoise_cfa,
            denoise_cfa_tiled,
            resolve_noise_model,
        )

        from scientific_raw.noise.adapters import adapt_current_chart_regions, adapt_noise_input

        frame = context.metadata.get("noise_frame")
        if not isinstance(frame, RawFrame):
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT, "Noise capture context is required"
            )
        try:
            raw = adapt_noise_input(
                buffer,
                frame,
                tuple(tuple(row) for row in params["visible_pattern"]),
                denominators_dn=params["denominators_dn"],
            )
        except ValueError as exc:
            return OperatorResult(
                buffer=buffer,
                diagnostics={"status": "bypass", "reason": str(exc)},
                warnings=("NOISE_INPUT_UNVERIFIED",),
            )
        config = NlmConfig(
            strength=params.get("strength", 0.3),
            h=params.get("h", 0.8),
            patch_size_raw=params.get("patch_size_raw", 5),
            search_radius_raw=params.get("search_radius_raw", 10),
            max_pixels=params.get("max_pixels", 4_000_000),
        )
        options = ResolveOptions(source=params.get("source", "AUTO"), strength=config.strength)
        regions = context.metadata.get("noise_chart_regions")
        rois = None
        chart_error = None
        if regions:
            try:
                rois = adapt_current_chart_regions(
                    regions,
                    raw,
                    detection_capture_sha256=context.metadata.get("noise_chart_capture_sha256"),
                )
            except ValueError:
                chart_error = "CHART_INPUT_UNVERIFIED"
        token = context.metadata.get("noise_cancellation_token")
        cancelled = token.is_cancelled if token is not None else None
        # Only forwarded when supplied, so a core older than 0.7 keeps working until it is reinstalled.
        external_kwargs = (
            {"external_profile": params["external_profile"]}
            if params.get("external_profile") is not None
            else {}
        )
        if params.get("backend", "cpu") == "gpu":
            prepare_cupy_environment()
        try:
            if cancelled is not None and cancelled():
                raise InterruptedError("CFA denoising cancelled")
            selected = resolve_noise_model(
                raw,
                manifest=context.metadata.get("noise_manifest"),
                current_rois=rois,
                manual_model=params.get("manual_model"),
                options=options,
                cancelled=cancelled,
                **external_kwargs,
            )
            requested_strength = config.strength
            device_lock = GPU_LOCK if params.get("backend", "cpu") == "gpu" else nullcontext()
            with device_lock:
                needs_gpu_tiles = params.get(
                    "backend", "cpu"
                ) == "gpu" and buffer.data.size * 160 > params.get("max_vram_bytes", 536_870_912)
                if (
                    buffer.data.size > config.max_pixels
                    or params.get("force_tiles", False)
                    or needs_gpu_tiles
                ):
                    outcome = denoise_cfa_tiled(
                        raw,
                        selected,
                        config,
                        tile_size_raw=tuple(params.get("tile_size_raw", (1024, 1024))),
                        max_output_bytes=params.get("max_output_bytes", 1_073_741_824),
                        backend=params.get("backend", "cpu"),
                        max_vram_bytes=params.get("max_vram_bytes", 536_870_912),
                        cancelled=cancelled,
                    )
                elif params.get("backend", "cpu") == "gpu":
                    from sensor_noise_core.gpu import denoise_cfa_gpu

                    outcome = denoise_cfa_gpu(
                        raw,
                        selected,
                        config,
                        max_vram_bytes=params.get("max_vram_bytes", 536_870_912),
                        cancelled=cancelled,
                    )
                else:
                    outcome = denoise_cfa(raw, selected, config, cancelled=cancelled)
            if cancelled is not None and cancelled():
                raise InterruptedError("CFA denoising cancelled")
        except InterruptedError as exc:
            raise ScientificRawError(ErrorCode.CANCELLED, "CFA noise processing cancelled") from exc
        except MemoryError as exc:
            raise ScientificRawError(
                ErrorCode.INSUFFICIENT_MEMORY, "CFA noise processing exceeded memory"
            ) from exc
        except ValueError as exc:
            code = (
                ErrorCode.INSUFFICIENT_MEMORY
                if "budget" in str(exc)
                else ErrorCode.INVALID_PARAMETER
            )
            raise ScientificRawError(code, f"CFA noise processing failed: {exc}") from exc
        except RuntimeError as exc:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT, f"CFA GPU backend unavailable: {exc}"
            ) from exc
        attempts = []
        for attempt in selected["source_attempts"]:
            record = {k: attempt[k] for k in ("source", "status", "reasons")}
            diagnostic = attempt.get("diagnostic")
            if isinstance(diagnostic, dict):
                summary = {}
                for phase, channel in diagnostic.get("channels", {}).items():
                    entry = {
                        k: channel[k]
                        for k in (
                            "status",
                            "reason",
                            "a",
                            "b",
                            "variance",
                            "observed_range",
                            "levels",
                        )
                        if k in channel
                    }
                    if "points" in channel:
                        entry["points"] = [
                            {k: point[k] for k in ("patch_id", "mean", "variance")}
                            for point in channel["points"]
                        ]
                    summary[phase] = entry
                record["diagnostic"] = {
                    "channels": summary,
                    "warnings": diagnostic.get("warnings", []),
                }
            attempts.append(record)
        diagnostics = {
            "status": outcome["status"],
            "reason": outcome["reason"],
            "source": selected.get("source"),
            "source_attempts": attempts,
            "filtered_pixels": outcome["filtered_pixels"],
            "requested_strength": requested_strength,
            "effective_strength": config.strength,
            "backend": params.get("backend", "cpu"),
            "model_sha256": outcome.get("model_sha256"),
            "configuration": outcome["configuration"],
        }
        if selected.get("status") == "usable":
            selected_model = selected["model"]
            diagnostics["resolved_model"] = {
                "model_type": selected_model["model_type"],
                "channels": selected_model["channels"],
                "domain_id": raw.domain.domain_id,
                "capture_scope": (
                    "current_capture"
                    if selected["source"] == "user_supplied"
                    else "external_generic_profile"
                    if selected["source"] == "external_adobe"
                    else selected_model["applicability"]["transfer_scope"]
                ),
                "mixed_b_from_external": selected.get("mixed"),
            }
        if "gpu_pool_allocated_bytes" in outcome:
            diagnostics["gpu_pool_allocated_bytes"] = outcome["gpu_pool_allocated_bytes"]
        catalog = context.metadata.get("noise_catalog")
        if catalog is not None:
            diagnostics["catalog"] = catalog
        if chart_error:
            diagnostics["chart_input_error"] = chart_error
        if rois:
            diagnostics["chart_capture_sha256"] = raw.capture_sha256
            try:
                diagnostics["chart_comparison"] = compare_noise(
                    raw, outcome["image"], rois, cancelled=cancelled
                )
            except InterruptedError as exc:
                raise ScientificRawError(
                    ErrorCode.CANCELLED, "CFA noise comparison cancelled"
                ) from exc
            except ValueError:
                diagnostics["chart_comparison_error"] = "CHART_COMPARISON_UNAVAILABLE"
        if "tiling" in outcome:
            diagnostics["tiling"] = outcome["tiling"]
        warnings = []
        if raw.near_saturation_mask is None:
            warnings.append("NOISE_NEAR_SATURATION_MASK_UNAVAILABLE")
        if raw.black_clipped_mask is None:
            warnings.append("NOISE_BLACK_CLIPPING_UNVERIFIED")
        if catalog is not None and catalog["status"] != "found":
            warnings.append("NOISE_CATALOG_PROFILE_UNAVAILABLE")
        if selected.get("source") == "user_supplied":
            warnings.append("NOISE_USER_SUPPLIED_NOT_VALIDATED")
        if selected.get("source") == "external_adobe":
            warnings.append("NOISE_EXTERNAL_PROFILE_NOT_MEASURED_ON_CAPTURE")
        if selected.get("source") == "manifest_mixed":
            warnings.append("NOISE_MIXED_MODEL_B_FROM_EXTERNAL_PROFILE")
        if params.get("backend", "cpu") == "gpu":
            warnings.append("NOISE_GPU_FLOAT32_SYNTHETIC_VALIDATION_ONLY")
        if outcome["status"] != "applied":
            return OperatorResult(
                buffer=buffer, diagnostics=diagnostics, warnings=("NOISE_BYPASS", *warnings)
            )
        data = outcome["image"]
        masks = MaskSet(
            saturated=buffer.masks.saturated,
            negative=(data < 0),
            invalid=buffer.masks.invalid,
            near_saturated=buffer.masks.near_saturated,
        )
        result = ImageBuffer(
            data=data,
            descriptor=buffer.descriptor,
            masks=masks,
            applied_operations=(*buffer.applied_operations, "noise.cfa_nlm@1.0.0"),
            warnings=buffer.warnings,
        )
        return OperatorResult(
            buffer=result,
            diagnostics=diagnostics,
            warnings=tuple(warnings),
            applied_correction_id="cfa_denoising",
        )
