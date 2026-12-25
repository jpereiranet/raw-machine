"""Application service layer for inspect, validate, and develop workflows (H07)."""

from __future__ import annotations

from pathlib import Path
import hashlib
import json
import math
import stat
from typing import Any, Literal


import numpy as np

from scientific_raw.catalog.snapshot import (
    catalog_color_profile,
    catalog_color_status,
    color_section,
)
from scientific_raw.color.evaluator import without_hue_sat_map
from scientific_raw.color.rendering import ProfileLookOperator, active_layers, camera_baseline_exposure
from scientific_raw.calibration import (
    CalibrationResolution,
    CompatibilityCheck,
    ManifestProfileAdapter,
    load_manifest_json,
    resolve_calibration,
)
from scientific_raw.color import (
    BinaryDcpAdapter,
    DcpTransformOperator,
    ProfileDefinition,
    XyzToWorkingRgbOperator,
)
from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import CalibrationContext, ProcessingContext, SensorMetadata
from scientific_raw.execution.backend import PROCESSING_BACKENDS, load_cupy
from scientific_raw.execution.parallel import run_tiles
from scientific_raw.decoders import RawInspectionReport, RawPyDecoder
from scientific_raw.decoders.cfa import classify_bayer_pattern
from scientific_raw.export import DownsampleOperator, ExportJpegOperator, ExportTiffOperator
from scientific_raw.noise.nlm_operator import CfaNlmOperator
from scientific_raw.noise.profile_catalog import catalog_noise_profile
from scientific_raw.optics.lca_manual import resolve_lca_options
from scientific_raw.optics.lca_operator import LcaCfaOperator
from scientific_raw.optics.lens_catalog import resolve_lens_request
from scientific_raw.optics.lens_operator import LensProfileOperator
from scientific_raw.provenance import (
    ProcessingRecipe,
    ProcessingReport,
    RecipeCalibration,
    RecipeExecutor,
    RecipeInput,
    RecipeStep,
)
from scientific_raw.radiometry import (
    LinearizeTableOperator,
    NormalizePerPlaneOperator,
    SubtractBlackOperator,
)
from scientific_raw.reconstruction import PixelShiftOperator
from scientific_raw.reconstruction.demosaicing import (
    BAYER_PATTERNS,
    register_all_demosaicing,
    resolve_bayer_pattern,
)
from scientific_raw.registry import IdentityAuditOperator, OperatorRegistry
from scientific_raw.tone import ChartToneCurveOperator, ExposureGainOperator


def discover_adjacent_cal(raw_path: Path) -> dict[str, Any]:
    """Find the literal same-stem .cal, without opening or trusting it."""
    candidate = raw_path.with_suffix(".cal")
    try:
        info = candidate.stat()
    except FileNotFoundError:
        return {"status": "not_found", "path": None, "error": None, "validation": "not_applicable"}
    except OSError as exc:
        return {"status": "error", "path": None, "error": str(exc), "validation": "not_applicable"}
    if not stat.S_ISREG(info.st_mode):
        return {"status": "not_found", "path": None, "error": None, "validation": "not_applicable"}
    return {"status": "found", "path": str(candidate), "error": None, "validation": "pending"}


def build_default_registry() -> OperatorRegistry:
    """Create an OperatorRegistry populated with all H01-H07 operators."""
    registry = OperatorRegistry()
    registry.register(IdentityAuditOperator())
    registry.register(LinearizeTableOperator())
    registry.register(SubtractBlackOperator())
    registry.register(NormalizePerPlaneOperator())
    registry.register(LcaCfaOperator())
    registry.register(CfaNlmOperator())
    registry.register(LensProfileOperator())
    register_all_demosaicing(registry)
    registry.register(PixelShiftOperator())
    registry.register(DcpTransformOperator())
    registry.register(XyzToWorkingRgbOperator())
    registry.register(ExposureGainOperator())
    registry.register(ProfileLookOperator())
    registry.register(ChartToneCurveOperator())
    registry.register(DownsampleOperator())
    registry.register(ExportTiffOperator())
    registry.register(ExportJpegOperator())
    return registry


def inspect_raw_service(raw_path: Path) -> RawInspectionReport:
    """Inspect a RAW file without running postprocess()."""
    return RawPyDecoder().inspect(raw_path)


def require_manifest_capture(manifest: dict[str, Any] | None, capture_sha256: str | None, *,
                             authorization: Any | None = None,
                             manifest_sha256: str | None = None,
                             recipe_sha256: str | None = None) -> None:
    """A calibration manifest applies solely to its source RAW capture."""
    if manifest is None:
        return
    source = manifest.get("source_capture")
    expected = source.get("sha256") if isinstance(source, dict) else None
    if expected and capture_sha256 and expected == capture_sha256:
        return
    if authorization is not None:
        from scientific_raw.provenance.develop_recipe import RecipeCaptureAuthorization

        if (isinstance(authorization, RecipeCaptureAuthorization)
                and authorization.accepted_deviations is True
                and expected and capture_sha256 and manifest_sha256 and recipe_sha256
                and authorization.source_capture_sha256 == expected
                and authorization.target_capture_sha256 == capture_sha256
                and authorization.manifest_sha256 == manifest_sha256
                and authorization.recipe_sha256 == recipe_sha256):
            return
    if not expected or not capture_sha256 or expected != capture_sha256:
        raise ScientificRawError(ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                                 "El manifiesto no está vinculado a esta captura RAW por SHA-256")


def require_capture(manifest_path: Path | None, manifest: dict[str, Any] | None,
                    capture_sha256: str | None) -> None:
    """Without authorization, a CAL or a recipe applies only to the capture it was made on."""
    if manifest is None and manifest_path is not None and manifest_path.suffix.lower() == ".recipe":
        from scientific_raw.provenance.develop_recipe import read_recipe

        source = read_recipe(manifest_path)[0].source_capture
        if not capture_sha256 or source["sha256"] != capture_sha256:
            raise ScientificRawError(ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                                     "La receta es de otra captura y requiere autorización")
        return
    require_manifest_capture(manifest, capture_sha256)


def session_color_source(
    requested: str,
    *,
    manifest_path: Path | None,
    profile_path: Path | None,
    make: str | None,
    model: str | None,
    mode: str,
) -> str:
    """The source a session asks the engine for.

    ``auto`` follows the files loaded (CAL, then DCP). With neither, the downloaded database
    profile is used only outside strict mode, where it has to be chosen (ADR-008, D3 and D5).
    """
    if requested != "auto" or manifest_path is not None or profile_path is not None:
        return requested
    if mode != "strict" and catalog_color_status(make, model)["available"]:
        return "catalog"
    return "none"


def _cal_profile(manifest: dict[str, Any], dcp_bytes: bytes | None) -> ProfileDefinition:
    """The CAL's own profile; a loaded DCP is used only when it is the CAL's companion."""
    if dcp_bytes is not None:
        try:
            return ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=dcp_bytes)
        except ScientificRawError as exc:
            if exc.code not in (ErrorCode.PROFILE_HASH_MISMATCH, ErrorCode.PROFILE_SEMANTIC_MISMATCH):
                raise
    return ManifestProfileAdapter.from_manifest(manifest)


def _resolve_profile_inputs(
    manifest_path: Path | None,
    profile_path: Path | None,
    *,
    sensor: SensorMetadata | None = None,
    mode: Literal["strict", "standard"] = "strict",
    color_source: str = "auto",
) -> tuple[dict[str, Any] | None, str | None, ProfileDefinition | None, CalibrationResolution]:
    """The one place where the color profile of a development is chosen."""
    manifest: dict[str, Any] | None = None
    manifest_sha: str | None = None
    ext_bytes: bytes | None = None
    snapshot: dict[str, Any] | None = None
    replayed_catalog = False
    if color_source not in ("auto", "cal", "dcp", "catalog", "none"):
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Unknown color source {color_source!r}")

    if profile_path is not None:
        if not profile_path.is_file():
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"DCP profile file does not exist: {profile_path}",
            )
        ext_bytes = profile_path.read_bytes()

    if manifest_path is not None:
        if manifest_path.suffix.lower() == ".recipe":
            from scientific_raw.provenance.develop_recipe import (
                read_recipe,
                recipe_accepts_camera,
                recipe_color_source,
            )

            recipe, manifest_bytes, recipe_dcp = read_recipe(manifest_path)
            if manifest_bytes is None and sensor is not None and not recipe_accepts_camera(
                    recipe, sensor.camera_make, sensor.camera_model):
                raise ScientificRawError(ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                                         "La receta es de otro modelo de cámara")
            snapshot = recipe.catalog_snapshot
            stored = recipe_color_source(recipe)
            replayed_catalog = stored == "catalog" and color_source in ("auto", "catalog")
            if color_source == "auto":
                color_source = stored
            if recipe_dcp is not None:
                if color_source == "auto" and ext_bytes is not None and ext_bytes != recipe_dcp:
                    raise ScientificRawError(ErrorCode.PROFILE_HASH_MISMATCH, "DCP externo distinto al de la receta")
                if color_source != "dcp" or ext_bytes is None:
                    ext_bytes = recipe_dcp
            if manifest_bytes is not None:
                manifest, manifest_sha = load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
        else:
            manifest, manifest_sha = load_manifest_json(manifest_path)

    make = sensor.camera_make if sensor is not None else None
    model = sensor.camera_model if sensor is not None else None
    if color_source == "auto" and manifest is None and ext_bytes is None:
        if mode != "strict" and catalog_color_status(make, model)["available"]:
            color_source = "catalog"

    profile: ProfileDefinition | None = None
    warnings: tuple[str, ...] = ()
    if color_source == "cal":
        if manifest is None:
            raise ScientificRawError(ErrorCode.MISSING_CALIBRATION_CONTEXT, "El origen CAL requiere un CAL cargado")
        profile = _cal_profile(manifest, ext_bytes)
    elif color_source == "dcp":
        if ext_bytes is None:
            raise ScientificRawError(ErrorCode.MISSING_CALIBRATION_CONTEXT, "El origen DCP requiere un DCP cargado")
        profile = BinaryDcpAdapter.to_profile_definition(ext_bytes)
    elif color_source == "catalog":
        if not make or not model:
            raise ScientificRawError(ErrorCode.MISSING_CALIBRATION_CONTEXT,
                                     "El color de la base de datos requiere un RAW que identifique la cámara")
        if replayed_catalog and color_section(snapshot, make, model) is None:
            raise ScientificRawError(ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                                     "El color guardado en la receta es de otra cámara")
        profile, info = catalog_color_profile(make, model, snapshot=snapshot, cached_only=True)
        warnings = info["warnings"]
    elif color_source == "auto":
        if manifest is not None:
            profile = ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=ext_bytes)
        elif ext_bytes is not None:
            profile = BinaryDcpAdapter.to_profile_definition(ext_bytes)

    own = manifest is not None and color_source in ("auto", "cal")
    resolution = resolve_calibration(
        manifest if own else None,
        manifest_sha if own else None,
        profile=profile,
        sensor=sensor,
        mode=mode,
    )
    if not own and manifest is not None:
        # The CAL stays bound to the capture and to the chart evidence; only the color is another.
        resolution = resolution.model_copy(update={
            "manifest_sha256": manifest_sha, "manifest_id": manifest.get("manifest_id")})
    if warnings:
        resolution = resolution.model_copy(update={"checks": resolution.checks + tuple(
            CompatibilityCheck(id="catalog_color", status="conditional", reason=reason) for reason in warnings)})
    return manifest, manifest_sha, profile, resolution


def resolve_recipe_profile_inputs(
    recipe_path: Path,
    *,
    sensor: SensorMetadata | None = None,
    mode: Literal["strict", "standard"] = "strict",
) -> tuple[dict[str, Any] | None, str | None, ProfileDefinition, CalibrationResolution, str]:
    """Resolve verified recipe resources in memory without applying its settings.

    The returned recipe hash and original manifest hash allow callers to bind a
    separate transfer authorization to the exact resources that were verified.
    """
    from scientific_raw.provenance.develop_recipe import read_recipe

    recipe = read_recipe(recipe_path)[0]
    manifest, manifest_sha, profile, resolution = _resolve_profile_inputs(
        recipe_path, None, sensor=sensor, mode=mode)
    return manifest, manifest_sha, profile, resolution, recipe.payload_sha256


def resolve_authorized_recipe_inputs(
    recipe_path: Path,
    target_capture_sha256: str,
    authorization: Any,
    *,
    sensor: SensorMetadata | None = None,
    mode: Literal["strict", "standard"] = "strict",
) -> tuple[dict[str, Any] | None, str | None, ProfileDefinition, CalibrationResolution, str]:
    """Verify recipe resources and authorize them for one specific capture.

    This does not apply the recipe's processing parameters. Callers must still
    validate and restore them before using the returned profile for processing.
    """
    resolved = resolve_recipe_profile_inputs(recipe_path, sensor=sensor, mode=mode)
    manifest, manifest_sha, _profile, _resolution, recipe_sha = resolved
    # Even for the source capture, an authorization supplied for a different
    # recipe must not be silently accepted by this recipe-specific entry point.
    from scientific_raw.provenance.develop_recipe import (
        RecipeCaptureAuthorization,
        read_recipe,
        recipe_binding,
    )

    if manifest is None and sensor is None:
        raise ScientificRawError(ErrorCode.MISSING_CALIBRATION_CONTEXT,
                                 "Una receta sin CAL necesita identificar la cámara del RAW")
    source_sha = recipe_binding(read_recipe(recipe_path)[0], manifest).get("sha256")
    if (not isinstance(authorization, RecipeCaptureAuthorization)
            or not authorization.accepted_deviations
            or not source_sha or not target_capture_sha256
            or authorization.recipe_sha256 != recipe_sha
            or authorization.manifest_sha256 != manifest_sha
            or authorization.source_capture_sha256 != source_sha
            or authorization.target_capture_sha256 != target_capture_sha256):
        raise ScientificRawError(ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                                 "La autorización no corresponde a esta receta y captura")
    require_manifest_capture(manifest, target_capture_sha256, authorization=authorization,
                             manifest_sha256=manifest_sha, recipe_sha256=recipe_sha)
    return resolved


def validate_calibration_service(
    *,
    manifest_path: Path | None = None,
    profile_path: Path | None = None,
    raw_path: Path | None = None,
    mode: Literal["strict", "standard"] = "strict",
    recipe_authorization: Any | None = None,
    color_source: str = "auto",
) -> CalibrationResolution:
    """Validate calibration manifest/DCP compatibility (optionally against a RAW file)."""
    sensor: SensorMetadata | None = None
    if raw_path is not None:
        insp = inspect_raw_service(raw_path)
        sensor = SensorMetadata(
            camera_make=insp.camera_make,
            camera_model=insp.camera_model,
            cfa_pattern=insp.cfa_pattern_string,
            black_level_per_plane=insp.black_level_per_plane,
            white_level_per_plane=insp.white_level_per_plane,
        )
    manifest, _, _, resolution = _resolve_profile_inputs(
        manifest_path, profile_path, sensor=sensor, mode=mode, color_source=color_source
    )
    if raw_path is not None:
        if recipe_authorization is not None:
            if manifest_path is None:
                raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Falta la receta autorizada")
            resolve_authorized_recipe_inputs(manifest_path, insp.file_sha256, recipe_authorization,
                                             sensor=sensor, mode=mode)
        else:
            require_capture(manifest_path, manifest, insp.file_sha256)
        if manifest is not None:
            from scientific_raw.calibration.capture_audit import audit_capture

            source = manifest.get("source_capture")
            expected = source.get("sha256") if isinstance(source, dict) else None
            same_capture = bool(expected and insp.file_sha256 and expected == insp.file_sha256)
            extra = [CompatibilityCheck(
                id="source_capture_sha256",
                status="compatible" if same_capture else "incompatible" if expected and insp.file_sha256 else "unverified",
                reason="SOURCE_CAPTURE_SHA256_MATCH" if same_capture else
                       "SOURCE_CAPTURE_SHA256_MISMATCH" if expected and insp.file_sha256 else "SOURCE_CAPTURE_SHA256_UNAVAILABLE",
            )]
            try:
                audit = audit_capture(manifest, insp)
            except ValueError:
                extra.append(CompatibilityCheck(id="capture_metadata", status="unverified",
                                                reason="CAPTURE_METADATA_UNAVAILABLE"))
            else:
                for check in audit["checks"]:
                    status = {"match": "compatible", "mismatch": "incompatible", "unverified": "unverified"}[check["status"]]
                    extra.append(CompatibilityCheck(id=f"capture_metadata.{check['field']}",
                                                    status=status, reason=f"METADATA_{check['status'].upper()}"))
            resolution = resolution.model_copy(update={"checks": resolution.checks + tuple(extra)})
    return resolution


def _resolve_wb_neutral(
    wb_mode: Literal["evaluator", "measured", "camera"],
    *,
    manifest: dict[str, Any] | None,
    profile: ProfileDefinition | None,
    camera_whitebalance: tuple[float, ...] | None = None,
) -> tuple[float, float, float] | None:
    if wb_mode == "evaluator":
        return None

    anchor_g = (
        float(profile.effective_camera_neutral[1])
        if profile is not None and profile.effective_camera_neutral is not None
        else 1.0
    )

    if wb_mode == "measured":
        if manifest is None or not isinstance(manifest.get("white_balance"), dict):
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "wb='measured' requires a manifest with white_balance.measured_neutral",
            )
        mn = manifest["white_balance"].get("measured_neutral")
        if not isinstance(mn, list) or len(mn) != 3:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "Manifest white_balance.measured_neutral is missing or invalid",
            )
        g_val = float(mn[1]) if float(mn[1]) != 0.0 else 1.0
        scale = anchor_g / g_val
        return (float(mn[0]) * scale, float(mn[1]) * scale, float(mn[2]) * scale)

    if wb_mode == "camera":
        if camera_whitebalance is None or len(camera_whitebalance) < 3:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "wb='camera' requires camera_whitebalance from the RAW file",
            )
        r_gain = float(camera_whitebalance[0])
        g_gain = float(camera_whitebalance[1])
        b_gain = float(camera_whitebalance[2])
        if r_gain <= 0.0 or g_gain <= 0.0 or b_gain <= 0.0:
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                f"Invalid camera_whitebalance gains: {camera_whitebalance}",
            )
        # Convert camera gains (R, G, B) -> neutral (1/R, 1/G, 1/B) anchored to G
        r_n = (g_gain / r_gain) * anchor_g
        b_n = (g_gain / b_gain) * anchor_g
        return (r_n, anchor_g, b_n)

    raise ScientificRawError(
        ErrorCode.INVALID_PARAMETER,
        f"Unsupported wb_mode {wb_mode!r}",
    )


def _compute_raw_saturated_fraction(
    frame: RawFrame,
    pattern: tuple[tuple[str, str], tuple[str, str]],
) -> float | None:
    white = frame.sensor.white_level_per_plane
    data = frame.buffer.data
    if white is None or data.ndim != 2 or data.size == 0:
        return None
    sat_count = 0
    for r0 in range(2):
        for c0 in range(2):
            plane = pattern[r0][c0]
            if plane not in white:
                return None
            sat_count += int(np.count_nonzero(data[r0::2, c0::2] >= float(white[plane])))
    return float(sat_count / data.size)


def _compute_ev100(frame: RawFrame) -> float | None:
    cap = frame.capture
    if (
        cap.aperture_f_number is None
        or cap.exposure_time_s is None
        or cap.iso is None
        or cap.aperture_f_number <= 0
        or cap.exposure_time_s <= 0
        or cap.iso <= 0
    ):
        return None
    val = math.log2((cap.aperture_f_number ** 2) / cap.exposure_time_s) - math.log2(cap.iso / 100.0)
    return float(val) if math.isfinite(val) else None


def _compute_channel_stats(buf: ImageBuffer) -> dict[str, dict[str, float]] | None:
    arr = np.asarray(buf.data, dtype=np.float64)
    if arr.ndim != 3 or arr.size == 0:
        return None
    channels = buf.descriptor.channels
    results: list[dict[str, float] | None] = [None] * arr.shape[2]

    def _channel(idx: int) -> None:
        ch = arr[:, :, idx]
        finite = ch[np.isfinite(ch)]
        if finite.size == 0:
            return
        p01, p99 = np.percentile(finite, [1.0, 99.0])
        results[idx] = {
            "min": float(np.min(finite)),
            "max": float(np.max(finite)),
            "p01": float(p01),
            "p99": float(p99),
        }

    run_tiles(_channel, range(arr.shape[2]))
    stats = {
        (channels[idx] if idx < len(channels) else f"ch{idx}"): result
        for idx, result in enumerate(results)
        if result is not None
    }
    return stats or None


def _build_capture_metadata_block(
    frame: RawFrame,
    capture_metadata_sources: dict[str, str] | None = None,
) -> dict[str, Any]:
    cap = frame.capture
    return {
        "camera_make": frame.sensor.camera_make,
        "camera_model": frame.sensor.camera_model,
        "lens_model": cap.lens_model,
        "focal_length_mm": cap.focal_length_mm,
        "focal_length_35mm": cap.focal_length_35mm,
        "aperture_f_number": cap.aperture_f_number,
        "exposure_time_s": cap.exposure_time_s,
        "iso": cap.iso,
        "focus_distance_m": cap.focus_distance_m,
        "timestamp_utc": cap.timestamp_utc,
        "sources": dict(capture_metadata_sources or {}),
    }


def _execute_step_tail(
    executor: RecipeExecutor,
    registry: OperatorRegistry,
    start_buffer: ImageBuffer,
    steps: list[RecipeStep],
    context: ProcessingContext,
) -> tuple[ImageBuffer, list[Any], list[str]]:
    from scientific_raw.provenance.recipe import StepExecutionRecord
    import time

    current_buffer = start_buffer
    current_context = context
    records: list[StepExecutionRecord] = []
    warnings: list[str] = []
    applied_corrections = list(context.applied_corrections)

    for step in steps:
        op = registry.get(step.operator, step.version)
        plan = op.plan(current_buffer, step.params, current_context)
        t0 = time.perf_counter()
        result = op.execute(current_buffer, step.params, current_context)
        duration_ms = (time.perf_counter() - t0) * 1000.0
        if result.applied_correction_id is not None:
            applied_corrections.append(result.applied_correction_id)
            current_context = current_context.model_copy(
                update={"applied_corrections": tuple(applied_corrections)}
            )
        invalid_frac = (
            result.buffer.masks.invalid_fraction()
            if result.buffer.masks is not None
            else 0.0
        )
        warnings.extend(result.warnings)
        records.append(
            StepExecutionRecord(
                step_id=step.id,
                operator_id=op.describe().operator_id,
                version=op.describe().version,
                input_domain=current_buffer.descriptor.domain,
                output_domain=result.buffer.descriptor.domain,
                shape=tuple(result.buffer.data.shape),
                dtype=result.buffer.descriptor.dtype,
                duration_ms=duration_ms,
                resolved_params=plan.resolved_params,
                diagnostics=result.diagnostics,
                warnings=result.warnings,
                invalid_fraction=invalid_frac,
                applied_correction_id=result.applied_correction_id,
            )
        )
        current_buffer = result.buffer
    return current_buffer, records, warnings


def _lens_step(frame: RawFrame, lens_options: dict[str, Any],
               snapshot: dict[str, Any] | None = None,
               manifest: dict[str, Any] | None = None) -> RecipeStep | None:
    """Resolve the chosen catalogue or CAL lens into a self-contained recipe step."""
    if lens_options.keys() - {"lens_id", "components", "authorized", "plan", "use_cal", "manual", "tca"}:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Unsupported lens options")
    if lens_options.get("authorized") is not True:
        raise ScientificRawError(ErrorCode.CORRECTION_NOT_AUTHORIZED,
                                 "Lens correction requires explicit authorization")
    plan = lens_options.get("plan")
    if plan is None:
        if "lens_id" not in lens_options:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "lens_options requires lens_id")
        resolved = resolve_lens_request(frame, lens_options, snapshot, manifest)
        if resolved is None:
            return None
        plan = resolved[0]
    return RecipeStep(id="lens", operator="optics.lens_profile", version="1.0.0",
                      params={"plan": plan, "authorized": True})


def require_export_backend(backend: str, target_dtype: str) -> None:
    """Reject an unusable export engine before any work; there is no silent fallback."""
    if backend not in PROCESSING_BACKENDS:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Unknown backend {backend!r}")
    if backend == "gpu":
        if target_dtype != "float32":
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "GPU export requires float32 precision; select float32 or use the CPU",
            )
        load_cupy()


def develop_frame_service(
    frame: RawFrame,
    visible_pattern: str | tuple[tuple[str, str], tuple[str, str]],
    *,
    output_path: Path,
    scratch_directory: Path | None = None,
    manifest_path: Path | None = None,
    profile_path: Path | None = None,
    color_source: str = "auto",
    recipe_authorization: Any | None = None,
    demosaicing: str = "malvar2004",
    demosaicing_params: dict[str, Any] | None = None,
    lca_enabled: bool = False,
    lca_options: dict[str, Any] | None = None,
    lens_options: dict[str, Any] | None = None,
    noise_options: dict[str, Any] | None = None,
    noise_chart_regions: tuple[Any, ...] | None = None,
    noise_chart_capture_sha256: str | None = None,
    noise_cancellation_token: Any | None = None,
    encoding: str = "float32",
    mode: Literal["strict", "standard"] = "strict",
    target_dtype: Literal["float64", "float32"] = "float64",
    wb_mode: Literal["evaluator", "measured", "camera"] = "evaluator",
    apply_hue_sat_map: bool = True,
    apply_look_table: bool = False,
    apply_tone_curve: bool = False,
    apply_baseline_exposure: bool = False,
    camera_baseline: tuple[float, str] | None = None,
    exposure_ev: float = 0.0,
    camera_neutral_override: tuple[float, float, float] | None = None,
    chart_tone_nodes: tuple[tuple[float, ...], tuple[float, ...]] | None = None,
    chart_exposure_gain: float | None = None,
    chart_evidence: dict[str, Any] | None = None,
    color_space: Literal[
        "xyz_d50",
        "srgb_linear",
        "srgb",
        "adobe_rgb_linear",
        "adobe_rgb",
        "prophoto_linear",
        "prophoto",
    ] = "xyz_d50",
    output_format: Literal["tiff", "jpeg"] = "tiff",
    jpeg_quality: int = 95,
    camera_whitebalance: tuple[float, ...] | None = None,
    input_label: str = "in_memory_frame",
    resample_options: dict[str, Any] | None = None,
    proxy_options: dict[str, Any] | None = None,
    collect_scientific_metrics: bool = False,
    capture_metadata_sources: dict[str, str] | None = None,
    backend: str = "cpu",
) -> tuple[ImageBuffer, ProcessingReport, CalibrationResolution]:
    """Run the full H07 scientific pipeline on a RawFrame and export TIFF.

    ``backend="gpu"`` runs demosaicing (bilinear, Malvar) and the colour matrices and
    curves on CUDA in float32. It is an execution choice and is not part of the recipe.
    """
    require_export_backend(backend, target_dtype)
    pattern = resolve_bayer_pattern(visible_pattern)
    black = frame.sensor.black_level_per_plane
    white = frame.sensor.white_level_per_plane
    if black is None or white is None:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "RawFrame must provide black_level_per_plane and white_level_per_plane",
        )

    b_max = {p: float(black[p]) for p in black}
    manifest, manifest_sha, profile, resolution = _resolve_profile_inputs(
        manifest_path, profile_path, sensor=frame.sensor, mode=mode, color_source=color_source
    )
    catalog_snapshot = None
    if manifest_path is not None and manifest_path.suffix.lower() == ".recipe":
        from scientific_raw.provenance.develop_recipe import recipe_catalog_snapshot

        catalog_snapshot = recipe_catalog_snapshot(manifest_path)
    evidence_capture_sha = frame.source_sha256
    if recipe_authorization is not None:
        if manifest_path is None or manifest_path.suffix.lower() != ".recipe" or frame.source_sha256 is None:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "La autorización requiere receta y RAW identificados")
        authorized = resolve_authorized_recipe_inputs(manifest_path, frame.source_sha256,
                                                       recipe_authorization, sensor=frame.sensor, mode=mode)
        if authorized[1] != manifest_sha:
            raise ScientificRawError(ErrorCode.PROFILE_HASH_MISMATCH, "La receta ha cambiado durante su lectura")
        evidence_capture_sha = recipe_authorization.source_capture_sha256
    else:
        require_capture(manifest_path, manifest, frame.source_sha256)
    if chart_tone_nodes is not None and chart_exposure_gain is not None:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "No se puede combinar curva tonal y ganancia escalar de carta",
        )
    if not np.isfinite(exposure_ev) or not -4.0 <= exposure_ev <= 4.0:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Exposición fuera de rango")
    if exposure_ev != 0 and (chart_tone_nodes is not None or chart_exposure_gain is not None):
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "La exposición no se puede combinar con el ajuste tonal de carta")
    if chart_evidence is not None:
        for key in ("wb", "tone"):
            evidence = chart_evidence.get(key)
            if evidence is None:
                continue
            if evidence.get("capture_sha256") != evidence_capture_sha or evidence_capture_sha is None:
                raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "La captura ha cambiado desde la calibración de carta")
            if profile is None or evidence.get("profile_sha256") != profile.profile_sha256:
                raise ScientificRawError(ErrorCode.PROFILE_HASH_MISMATCH, "El perfil ha cambiado desde la calibración de carta")
            if evidence.get("manifest_sha256") != resolution.manifest_sha256:
                raise ScientificRawError(ErrorCode.PROFILE_HASH_MISMATCH, "El manifiesto ha cambiado desde la calibración de carta")
            if key == "wb" and (camera_neutral_override is None or tuple(evidence.get("neutral", ())) != tuple(camera_neutral_override)):
                raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "El neutral no coincide con la evidencia de carta")
            if key == "tone":
                if evidence.get("model") == "scalar_gain":
                    if chart_exposure_gain is None or abs(float(evidence.get("gain", -1.0)) - float(chart_exposure_gain)) > 1e-12:
                        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "La ganancia tonal no coincide con la evidencia de carta")
                elif chart_tone_nodes is None or evidence.get("nodes") != [list(chart_tone_nodes[0]), list(chart_tone_nodes[1])]:
                    raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "La curva no coincide con la evidencia de carta")
                if "wb_mode" in evidence:
                    current_override = list(camera_neutral_override) if camera_neutral_override is not None else None
                    if evidence["wb_mode"] != wb_mode or evidence.get("camera_neutral_override") != current_override:
                        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "El balance ha cambiado desde el ajuste tonal")
    look_on, tone_on = active_layers(profile, apply_look_table, apply_tone_curve)
    baseline_ev, baseline_source = 0.0, None
    if apply_baseline_exposure:
        if profile is None:
            raise ScientificRawError(ErrorCode.MISSING_CALIBRATION_CONTEXT, "BaselineExposure requiere un perfil")
        camera_ev, baseline_source = camera_baseline or camera_baseline_exposure(
            None, frame.sensor.camera_make, frame.sensor.camera_model, catalog_snapshot)
        baseline_ev = camera_ev + profile.baseline_exposure_offset_ev
    if (look_on or tone_on or apply_baseline_exposure) and mode != "standard":
        raise ScientificRawError(ErrorCode.CORRECTION_NOT_AUTHORIZED,
                                 "BaselineExposure, LookTable y curva tonal requieren modo calibrated")
    if (tone_on or apply_baseline_exposure) and (chart_tone_nodes is not None or chart_exposure_gain is not None):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "La curva del perfil y BaselineExposure no se combinan con el ajuste tonal de carta")
    if mode == "strict" and resolution.binding_status == "incompatible":
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            "Calibration binding is incompatible in strict mode",
            details={"checks": [c.model_dump() for c in resolution.checks]},
        )

    demosaic_op = (
        demosaicing
        if demosaicing.startswith("reconstruction.")
        else f"reconstruction.{demosaicing}"
    )
    if lca_enabled and demosaic_op not in ("reconstruction.bilinear", "reconstruction.malvar2004"):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            "LCA requires bilinear or Malvar demosaicing until invalid-mask support is verified for other methods",
        )

    demosaic_params: dict[str, Any] = {
        "visible_pattern": pattern,
        "target_dtype": target_dtype,
    }
    extra_demosaicing = dict(demosaicing_params or {})
    if {"visible_pattern", "target_dtype", "memmap_path"} & extra_demosaicing.keys():
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Los parámetros de demosaicing no pueden sustituir fase, precisión o ruta temporal")
    demosaic_params.update(extra_demosaicing)
    mmap_temp: Path | None = None
    if demosaic_op == "reconstruction.malvar2004" and frame.buffer.data.size >= 25_000_000:
        mmap_temp = (scratch_directory or output_path.parent) / f".{output_path.stem}_demosaic.mmap"
        demosaic_params["memmap_path"] = str(mmap_temp)

    steps: list[RecipeStep] = [
        RecipeStep(id="linearize", operator="raw.linearize_table", params={"already_linear": True}),
        RecipeStep(
            id="subtract_black",
            operator="raw.subtract_black",
            params={
                "visible_pattern": pattern,
                "black_per_plane": black,
                "white_per_plane": white,
                "target_dtype": target_dtype,
            },
        ),
        RecipeStep(
            id="normalize",
            operator="raw.normalize_per_plane",
            params={
                "visible_pattern": pattern,
                "white_per_plane": white,
                "b_max_per_plane": b_max,
                "target_dtype": target_dtype,
            },
        ),
        RecipeStep(
            id="demosaic",
            operator=demosaic_op,
            params=demosaic_params,
        ),
    ]
    noise_catalog: dict[str, Any] | None = None
    if noise_options is not None:
        noise_params = dict(noise_options)
        enabled = noise_params.pop("enabled", False)
        use_catalog = noise_params.pop("catalog", False)
        if type(use_catalog) is not bool and use_catalog != "downloaded":
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "noise catalog must be boolean or 'downloaded'")
        if type(enabled) is not bool:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "noise enabled must be boolean")
        allowed = {"source", "strength", "h", "patch_size_raw", "search_radius_raw", "max_pixels",
                   "manual_model", "authorized", "tile_size_raw",
                   "max_output_bytes", "force_tiles", "backend", "max_vram_bytes"}
        if noise_params.keys() - allowed:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Unsupported noise options")
        strength = noise_params.get("strength", 0.3)
        if enabled and (isinstance(strength, bool) or not isinstance(strength, (int, float))
                        or not np.isfinite(strength) or not 0 <= strength <= 1):
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Noise strength must be finite and between 0 and 1")
        if enabled and strength != 0:
            if noise_params.get("authorized") is not True:
                raise ScientificRawError(ErrorCode.CORRECTION_NOT_AUTHORIZED, "CFA denoising requires explicit authorization")
            noise_params["visible_pattern"] = pattern
            noise_params["denominators_dn"] = {p: float(white[p]) - float(black[p]) for p in ("R", "G1", "G2", "B")}
            if noise_chart_regions:
                payload = []
                for patch in noise_chart_regions:
                    region = patch.raw
                    selection = patch.raw_selection
                    payload.append({"patch_id": patch.patch_id, "region": [region.x0, region.y0, region.x1, region.y1],
                                    "mask_sha256": None if selection is None else hashlib.sha256(
                                        np.ascontiguousarray(selection).tobytes()).hexdigest()})
                encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
                noise_params["chart_roi_sha256"] = hashlib.sha256(encoded).hexdigest()
            # Opt-in: the profile is resolved here and stored in the recipe; the operator stays offline.
            source = noise_params.get("source", "AUTO")
            if (use_catalog and source == "AUTO") or source == "EXTERNAL":
                external, noise_catalog = catalog_noise_profile(
                    frame, True if source == "EXTERNAL" else use_catalog, snapshot=catalog_snapshot)
                if external is not None:
                    noise_params["external_profile"] = external
            steps.insert(-1, RecipeStep(id="noise", operator="noise.cfa_nlm", version="1.0.0", params=noise_params))
    if lca_enabled:
        options = dict(lca_options or {})
        if "visible_pattern" in options:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "La fase CFA se obtiene de la captura")
        options = resolve_lca_options(options, frame.buffer.descriptor.geometry.visible_size, pattern)
        options.setdefault("mode", "auto")
        steps.insert(-1, RecipeStep(
            id="lca", operator="optics.lca_cfa", version="2.0.0",
            params={"visible_pattern": pattern, **options},
        ))
    elif lca_options is not None:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "lca_options requiere lca_enabled=True")
    if lens_options is not None:
        lens_step = _lens_step(frame, lens_options, catalog_snapshot, manifest)
        if lens_step is not None:
            steps.append(lens_step)

    if profile is not None:
        if not apply_hue_sat_map:
            profile = without_hue_sat_map(profile)
        resolved_neutral = None if camera_neutral_override is not None else _resolve_wb_neutral(
            wb_mode, manifest=manifest, profile=profile, camera_whitebalance=camera_whitebalance,
        )
        if camera_neutral_override is not None:
            neutral = np.asarray(camera_neutral_override, dtype=np.float64)
            if neutral.shape != (3,) or not np.isfinite(neutral).all() or np.any(neutral <= 0):
                raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "El neutral de cámara debe contener tres valores finitos positivos")
            resolved_neutral = tuple(float(v) for v in neutral)
        dcp_params: dict[str, Any] = {
            "profile": profile,
            "mode": "colorimetric",
            "target_dtype": target_dtype,
        }
        if resolved_neutral is not None:
            dcp_params["camera_neutral"] = resolved_neutral
        steps.append(RecipeStep(id="dcp", operator="color.dcp_transform", params=dcp_params))

        if chart_tone_nodes is not None:
            steps.append(RecipeStep(id="chart_tone", operator="tone.chart_curve", params={
                "input_y": chart_tone_nodes[0], "output_y": chart_tone_nodes[1], "authorized": True,
            }))
        elif chart_exposure_gain is not None:
            steps.append(RecipeStep(id="chart_tone", operator="tone.exposure_gain", params={
                "gain": float(chart_exposure_gain), "authorized": True,
            }))
        elif exposure_ev + baseline_ev != 0:
            # One step: baseline and manual exposure are the same correction on linear data.
            steps.append(RecipeStep(id="manual_exposure", operator="tone.exposure_gain", params={
                "gain": float(2.0 ** (exposure_ev + baseline_ev)), "authorized": True,
                "user_exposure": True,
            }))
        if look_on or tone_on:
            steps.append(RecipeStep(id="profile_look", operator="color.profile_look", params={
                "profile": profile, "look_table": look_on, "tone_curve": tone_on, "authorized": True,
            }))
    elif camera_neutral_override is not None or chart_tone_nodes is not None or chart_exposure_gain is not None or exposure_ev != 0:
        raise ScientificRawError(ErrorCode.MISSING_CALIBRATION_CONTEXT, "El ajuste de carta requiere un perfil")
    elif color_space != "xyz_d50":
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            f"color_space={color_space!r} requires a calibration profile to reach XYZ_D50",
        )

    pre_branch_count = len(steps)

    if resample_options is not None and resample_options.get("enabled", False):
        if not isinstance(resample_options, dict):
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "resample_options must be a dict")
        unknown_resample = set(resample_options.keys()) - {"enabled", "mode", "value", "method"}
        if unknown_resample:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                f"Unsupported resample_options keys: {sorted(unknown_resample)}",
            )
        steps.append(
            RecipeStep(
                id="resample",
                operator="transform.downsample",
                params={
                    "mode": str(resample_options.get("mode", "factor")),
                    "value": resample_options.get("value", 1.0),
                    "method": str(resample_options.get("method", "area")),
                    "target_dtype": target_dtype,
                },
            )
        )

    if profile is not None and color_space != "xyz_d50":
        if color_space in ("prophoto", "prophoto_linear"):
            cs_name = "prophoto"
        elif color_space in ("adobe_rgb", "adobe_rgb_linear"):
            cs_name = "adobe_rgb"
        else:
            cs_name = "srgb"
        apply_trc = color_space in ("srgb", "adobe_rgb", "prophoto")
        steps.append(
            RecipeStep(
                id="working_rgb",
                operator="color.xyz_to_working_rgb",
                params={
                    "color_space": cs_name,
                    "apply_srgb_trc": color_space == "srgb",
                    "apply_trc": apply_trc,
                    "target_dtype": target_dtype,
                },
            )
        )

    proxy_enabled = proxy_options is not None and bool(proxy_options.get("enabled", True))
    if proxy_enabled:
        assert proxy_options is not None
        if output_format != "tiff":
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "Proxy JPEG generation requires output_format='tiff'",
            )
        if profile is None:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "Proxy JPEG generation requires a calibration profile to reach XYZ_D50",
            )
        if not proxy_options.get("output_path"):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "proxy_options requires 'output_path'",
            )
        res_mode = str(proxy_options.get("resolution_mode", "match_1to1"))
        if res_mode not in ("match_1to1", "max_edge", "factor"):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                f"Unsupported proxy resolution_mode {res_mode!r}",
            )
        if res_mode == "max_edge" and proxy_options.get("max_edge") is None:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "proxy_options.max_edge is required when resolution_mode='max_edge'",
            )
        if res_mode == "factor" and proxy_options.get("scale_factor") is None:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "proxy_options.scale_factor is required when resolution_mode='factor'",
            )
        proxy_quality = int(proxy_options.get("jpeg_quality", 85))
        if not (1 <= proxy_quality <= 100):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                f"Proxy JPEG quality must be in [1, 100], got {proxy_quality}",
            )

    if output_format == "jpeg":
        if color_space == "xyz_d50":
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "JPEG export requires a working RGB color space (not 'xyz_d50')",
            )
        steps.append(
            RecipeStep(
                id="export",
                operator="export.jpeg",
                params={"output_path": str(output_path), "quality": int(jpeg_quality)},
            )
        )
    else:
        steps.append(
            RecipeStep(
                id="export",
                operator="export.tiff",
                params={"output_path": str(output_path), "encoding": encoding},
            )
        )

    recipe_steps_for_hash = [
        RecipeStep(id=s.id, operator=s.operator,
                   params={key: value for key, value in s.params.items() if key != "profile"})
        if s.operator == "color.profile_look" else
        s
        if s.operator != "color.dcp_transform"
        else RecipeStep(
            id=s.id,
            operator=s.operator,
            params={"mode": "colorimetric", "target_dtype": target_dtype,
                    "camera_neutral": s.params.get("camera_neutral")},
        )
        for s in steps
    ]

    recipe_for_exec = ProcessingRecipe(
        mode="strict" if mode != "standard" else "standard",
        inputs=(RecipeInput(id="capture", path=input_label, sha256=frame.source_sha256),),
        calibration=RecipeCalibration(
            profile_source=resolution.profile_source,  # type: ignore[arg-type]
            manifest=manifest_path.name if manifest_path else None,
            profile=profile_path.name if profile_path else None,
            manifest_sha256=resolution.manifest_sha256,
            profile_sha256=profile.profile_sha256 if profile else None,
        ),
        steps=tuple(steps),
    )

    registry = build_default_registry()
    executor = RecipeExecutor(registry)
    ctx = ProcessingContext(
        mode="strict" if mode != "standard" else "standard",
        reference_dtype=target_dtype,
        calibration=CalibrationContext(
            profile_source=resolution.profile_source,  # type: ignore[arg-type]
            manifest_sha256=resolution.manifest_sha256,
            profile_sha256=profile.profile_sha256 if profile else None,
            authorized_corrections=resolution.authorized_corrections,
        ),
        metadata={"noise_frame": frame, "noise_manifest": manifest, "noise_catalog": noise_catalog,
                  "noise_chart_regions": noise_chart_regions,
                  "noise_chart_capture_sha256": noise_chart_capture_sha256,
                  "noise_cancellation_token": noise_cancellation_token,
                  "backend": backend},
    )

    proxy_diag: dict[str, Any] | None = None
    proxy_path_obj: Path | None = None
    proxy_quality_val: int | None = None

    # Note: execute() validates full recipe; compute recipe hash without non-JSON ProfileDefinition
    try:
        if not proxy_enabled:
            out_buf, report = executor.execute(recipe_for_exec, frame.buffer, ctx)
        else:
            assert proxy_options is not None
            executor.validate_and_plan(recipe_for_exec, frame.buffer, ctx)
            pre_recipe = recipe_for_exec.model_copy(update={"steps": tuple(steps[:pre_branch_count])})
            branch_xyz_buf, pre_report = executor.execute(pre_recipe, frame.buffer, ctx)
            tail_ctx = ctx.model_copy(update={"applied_corrections": pre_report.applied_corrections})

            tail_steps = list(steps[pre_branch_count:])
            master_xyz_buf = branch_xyz_buf
            tail_records: list[Any] = []
            tail_warnings: list[str] = []

            if tail_steps and tail_steps[0].operator == "transform.downsample":
                master_xyz_buf, ds_recs, ds_warns = _execute_step_tail(
                    executor, registry, branch_xyz_buf, [tail_steps[0]], tail_ctx
                )
                tail_records.extend(ds_recs)
                tail_warnings.extend(ds_warns)
                remaining_tail = tail_steps[1:]
                cur_buf = master_xyz_buf
            else:
                remaining_tail = tail_steps
                cur_buf = branch_xyz_buf

            out_buf, rem_recs, rem_warns = _execute_step_tail(
                executor, registry, cur_buf, remaining_tail, tail_ctx
            )
            tail_records.extend(rem_recs)
            tail_warnings.extend(rem_warns)

            # Branch 2: Proxy JPEG from linear XYZ_D50
            proxy_path_obj = Path(str(proxy_options["output_path"]))
            res_mode = str(proxy_options.get("resolution_mode", "match_1to1"))
            proxy_quality_val = int(proxy_options.get("jpeg_quality", 85))
            proxy_method = str(proxy_options.get("method", "area"))
            proxy_steps: list[RecipeStep] = []
            if res_mode == "match_1to1":
                proxy_src_buf = master_xyz_buf
            else:
                proxy_src_buf = branch_xyz_buf
                ds_val = (
                    int(proxy_options["max_edge"])
                    if res_mode == "max_edge"
                    else float(proxy_options["scale_factor"])
                )
                proxy_steps.append(
                    RecipeStep(
                        id="proxy_downsample",
                        operator="transform.downsample",
                        params={
                            "mode": res_mode,
                            "value": ds_val,
                            "method": proxy_method,
                            "target_dtype": target_dtype,
                        },
                    )
                )
            proxy_steps.append(
                RecipeStep(
                    id="proxy_srgb",
                    operator="color.xyz_to_working_rgb",
                    params={
                        "color_space": "srgb",
                        "apply_srgb_trc": True,
                        "apply_trc": True,
                        "target_dtype": target_dtype,
                    },
                )
            )
            exif_meta = (
                _build_capture_metadata_block(frame, capture_metadata_sources)
                if bool(proxy_options.get("embed_basic_exif", True))
                else None
            )
            proxy_export_params: dict[str, Any] = {
                "output_path": str(proxy_path_obj),
                "quality": proxy_quality_val,
            }
            if exif_meta is not None:
                proxy_export_params["exif_metadata"] = exif_meta
            proxy_steps.append(
                RecipeStep(
                    id="proxy_export",
                    operator="export.jpeg",
                    params=proxy_export_params,
                )
            )
            _, proxy_records, proxy_warnings = _execute_step_tail(
                executor, registry, proxy_src_buf, proxy_steps, tail_ctx
            )
            proxy_diag = proxy_records[-1].diagnostics
            combined_warnings = (*pre_report.warnings, *tail_warnings, *proxy_warnings)
            report = pre_report.model_copy(
                update={
                    "steps": (*pre_report.steps, *tail_records),
                    "warnings": combined_warnings,
                }
            )
    finally:
        if mmap_temp is not None:
            try:
                if mmap_temp.exists():
                    mmap_temp.unlink()
            except OSError:
                pass
    from scientific_raw.provenance.hashing import canonical_sha256, sha256_file

    clean_recipe = recipe_for_exec.model_copy(update={"steps": tuple(recipe_steps_for_hash)})
    update_fields: dict[str, Any] = {
        "recipe_sha256": canonical_sha256(clean_recipe.model_dump(mode="json")),
        "chart_calibration": chart_evidence,
        "recipe_transfer": (
            recipe_authorization.model_dump(mode="json")
            if recipe_authorization is not None
            else None
        ),
    }
    color_warnings = [check.reason for check in resolution.checks if check.id == "catalog_color"]
    if (wb_mode == "measured" and camera_neutral_override is None and manifest is not None
            and resolution.profile_source in ("dcp_only", "catalog")):
        color_warnings.append("WB_MEASURED_FROM_CAL_WITH_OTHER_COLOR_SOURCE")
    if apply_baseline_exposure:
        color_warnings.append(f"BASELINE_EXPOSURE_APPLIED_EV={baseline_ev:+.4f} ({baseline_source or 'database'})")
    if color_warnings:
        update_fields["warnings"] = (*report.warnings, *color_warnings)

    if collect_scientific_metrics or proxy_enabled:
        import os

        export_diag = report.steps[-1].diagnostics if report.steps else {}
        dcp_step = next((s for s in report.steps if s.operator_id == "color.dcp_transform"), None)
        effective_neutral = (
            dcp_step.resolved_params.get("camera_neutral")
            if dcp_step is not None
            else None
        )
        if effective_neutral is None and profile is not None and profile.effective_camera_neutral is not None:
            effective_neutral = list(profile.effective_camera_neutral)
        is_linear = (
            color_space in ("xyz_d50", "srgb_linear", "adobe_rgb_linear", "prophoto_linear")
            and chart_tone_nodes is None
        )
        update_fields["capture"] = _build_capture_metadata_block(frame, capture_metadata_sources)
        update_fields["radiometry"] = {
            "ev100": _compute_ev100(frame),
            "is_radiometrically_linear": is_linear,
            "camera_neutral_effective": effective_neutral,
            "raw_saturated_fraction": _compute_raw_saturated_fraction(frame, pattern),
            "out_of_range_below_zero_fraction": export_diag.get("out_of_range_below_zero_fraction"),
            "out_of_range_above_one_fraction": export_diag.get("out_of_range_above_one_fraction"),
            "channel_stats": _compute_channel_stats(out_buf),
        }
        master_h, master_w = out_buf.data.shape[:2]
        artifacts: dict[str, Any] = {
            "master": {
                "relative_path": output_path.name,
                "sha256": sha256_file(output_path) if output_path.is_file() else None,
                "dimensions": [int(master_w), int(master_h)],
                "color_space": color_space,
                "encoding": encoding if output_format == "tiff" else "uint8",
                "clipped_low_fraction": export_diag.get("clipped_low_fraction"),
                "clipped_high_fraction": export_diag.get("clipped_high_fraction"),
            }
        }
        if proxy_diag is not None and proxy_path_obj is not None:
            proxy_dims = proxy_diag.get("dimensions") or [int(master_w), int(master_h)]
            p_w, p_h = int(proxy_dims[0]), int(proxy_dims[1])
            exact_1to1 = p_w == int(master_w) and p_h == int(master_h)
            artifacts["proxy"] = {
                "relative_path": os.path.relpath(proxy_path_obj, output_path.parent).replace("\\", "/"),
                "sha256": sha256_file(proxy_path_obj) if proxy_path_obj.is_file() else None,
                "dimensions": [p_w, p_h],
                "scale_factor": 1.0 if exact_1to1 else (float(p_w) / float(master_w) if master_w else None),
                "coordinate_mapping": "pixel_exact_1to1" if exact_1to1 else "scaled",
                "color_space": "srgb",
                "jpeg_quality": proxy_quality_val,
                "clipped_low_fraction": proxy_diag.get("clipped_low_fraction"),
                "clipped_high_fraction": proxy_diag.get("clipped_high_fraction"),
            }
        update_fields["artifacts"] = artifacts

    report = report.model_copy(update=update_fields)
    return out_buf, report, resolution


def develop_raw_service(
    raw_path: Path,
    *,
    output_path: Path,
    scratch_directory: Path | None = None,
    manifest_path: Path | None = None,
    profile_path: Path | None = None,
    color_source: str = "auto",
    recipe_authorization: Any | None = None,
    demosaicing: str = "malvar2004",
    demosaicing_params: dict[str, Any] | None = None,
    lca_enabled: bool = False,
    lca_options: dict[str, Any] | None = None,
    lens_options: dict[str, Any] | None = None,
    noise_options: dict[str, Any] | None = None,
    noise_chart_regions: tuple[Any, ...] | None = None,
    noise_chart_capture_sha256: str | None = None,
    noise_cancellation_token: Any | None = None,
    encoding: str = "float32",
    mode: Literal["strict", "standard"] = "strict",
    wb_mode: Literal["evaluator", "measured", "camera"] = "evaluator",
    apply_hue_sat_map: bool = True,
    apply_look_table: bool = False,
    apply_tone_curve: bool = False,
    apply_baseline_exposure: bool = False,
    exposure_ev: float = 0.0,
    camera_neutral_override: tuple[float, float, float] | None = None,
    chart_tone_nodes: tuple[tuple[float, ...], tuple[float, ...]] | None = None,
    chart_exposure_gain: float | None = None,
    chart_evidence: dict[str, Any] | None = None,
    color_space: Literal[
        "xyz_d50",
        "srgb_linear",
        "srgb",
        "adobe_rgb_linear",
        "adobe_rgb",
        "prophoto_linear",
        "prophoto",
    ] = "xyz_d50",
    output_format: Literal["tiff", "jpeg"] = "tiff",
    jpeg_quality: int = 95,
    target_dtype: Literal["float64", "float32"] = "float64",
    resample_options: dict[str, Any] | None = None,
    proxy_options: dict[str, Any] | None = None,
    collect_scientific_metrics: bool = False,
    inspection: RawInspectionReport | None = None,
    backend: str = "cpu",
) -> tuple[ImageBuffer, ProcessingReport, CalibrationResolution]:
    """Decode a real RAW file and execute the full H07 pipeline."""
    require_export_backend(backend, target_dtype)
    insp = inspection if inspection is not None else inspect_raw_service(raw_path)
    if insp.cfa_pattern_string not in BAYER_PATTERNS and insp.cfa_pattern_visible is None:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Unsupported RAW layout {insp.layout.value} for H07 Bayer pipeline",
        )
    camera_baseline = None
    if apply_baseline_exposure:
        snapshot = None
        if manifest_path is not None and manifest_path.suffix.lower() == ".recipe":
            from scientific_raw.provenance.develop_recipe import recipe_catalog_snapshot

            snapshot = recipe_catalog_snapshot(manifest_path)
        camera_baseline = camera_baseline_exposure(raw_path, insp.camera_make, insp.camera_model, snapshot)
    frame = RawPyDecoder().decode(raw_path, report=insp)
    pattern = (
        insp.cfa_pattern_visible
        if insp.cfa_pattern_visible is not None
        else classify_bayer_pattern(
            [[0, 1], [1, 2]],  # pragma: no cover - unreachable when cfa_pattern_visible set
            b"RGBG",
        )
    )
    return develop_frame_service(
        frame,
        pattern,
        output_path=output_path,
        scratch_directory=scratch_directory,
        manifest_path=manifest_path,
        profile_path=profile_path,
        color_source=color_source,
        recipe_authorization=recipe_authorization,
        demosaicing=demosaicing,
        demosaicing_params=demosaicing_params,
        lca_enabled=lca_enabled,
        lca_options=lca_options,
        lens_options=lens_options,
        noise_options=noise_options,
        noise_chart_regions=noise_chart_regions,
        noise_chart_capture_sha256=noise_chart_capture_sha256,
        noise_cancellation_token=noise_cancellation_token,
        encoding=encoding,
        mode=mode,
        target_dtype=target_dtype,
        wb_mode=wb_mode,
        apply_hue_sat_map=apply_hue_sat_map,
        apply_look_table=apply_look_table,
        apply_tone_curve=apply_tone_curve,
        apply_baseline_exposure=apply_baseline_exposure,
        camera_baseline=camera_baseline,
        exposure_ev=exposure_ev,
        camera_neutral_override=camera_neutral_override,
        chart_tone_nodes=chart_tone_nodes,
        chart_exposure_gain=chart_exposure_gain,
        chart_evidence=chart_evidence,
        color_space=color_space,
        output_format=output_format,
        jpeg_quality=jpeg_quality,
        camera_whitebalance=insp.camera_whitebalance,
        input_label=raw_path.name,
        backend=backend,
        resample_options=resample_options,
        proxy_options=proxy_options,
        collect_scientific_metrics=collect_scientific_metrics,
        capture_metadata_sources=insp.capture_metadata_sources,
    )
