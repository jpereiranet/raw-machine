"""Application service layer for inspect, validate, and develop workflows (H07)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import stat
import tempfile
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from scientific_raw.calibration import (
    CalibrationResolution,
    CompatibilityCheck,
    ManifestProfileAdapter,
    load_manifest_json,
    resolve_calibration,
)
from scientific_raw.catalog.snapshot import (
    catalog_color_profile,
    catalog_color_status,
    color_section,
)
from scientific_raw.color import (
    BinaryDcpAdapter,
    DcpTransformOperator,
    ProfileDefinition,
    XyzToWorkingRgbOperator,
)
from scientific_raw.color.evaluator import without_hue_sat_map
from scientific_raw.color.rendering import (
    ProfileLookOperator,
    active_layers,
    camera_baseline_exposure,
)
from scientific_raw.core.atomic_io import atomic_write_text
from scientific_raw.core.buffers import (
    ImageBuffer,
    RawFrame,
    close_array_memmap,
    find_memmap_root,
)
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import CalibrationContext, ProcessingContext, SensorMetadata
from scientific_raw.core.output_guard import ensure_outputs_preserve_sources
from scientific_raw.decoders import RawInspectionReport, RawPyDecoder
from scientific_raw.detail.noise_model import (
    developed_noise_floor,
    normalized_cfa,
    resolve_capture_noise,
)
from scientific_raw.detail.sharpen import SharpenOperator
from scientific_raw.execution.backend import PROCESSING_BACKENDS, load_cupy
from scientific_raw.execution.cancellation import (
    active_cancellation_token,
    current_cancellation_token,
)
from scientific_raw.execution.memory_budget import (
    MemoryBudget,
    active_memory_budget,
    check_memory_budget,
    current_memory_budget,
)
from scientific_raw.execution.parallel import run_tiles, tile_threads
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
    register_all_demosaicing,
    resolve_bayer_pattern,
)
from scientific_raw.registry import IdentityAuditOperator, OperatorRegistry
from scientific_raw.tone import ChartToneCurveOperator, ExposureGainOperator

_MALVAR_MEMMAP_PIXEL_THRESHOLD = 25_000_000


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
    registry.register(SharpenOperator())
    registry.register(ExportTiffOperator())
    registry.register(ExportJpegOperator())
    return registry


def inspect_raw_service(raw_path: Path) -> RawInspectionReport:
    """Inspect a RAW file without running postprocess()."""
    return RawPyDecoder().inspect(raw_path)


def require_manifest_capture(
    manifest: dict[str, Any] | None,
    capture_sha256: str | None,
    *,
    authorization: Any | None = None,
    manifest_sha256: str | None = None,
    recipe_sha256: str | None = None,
) -> None:
    """A calibration manifest applies solely to its source RAW capture."""
    if manifest is None:
        return
    source = manifest.get("source_capture")
    expected = source.get("sha256") if isinstance(source, dict) else None
    if expected and capture_sha256 and expected == capture_sha256:
        return
    if authorization is not None:
        from scientific_raw.provenance.develop_recipe import RecipeCaptureAuthorization

        if (
            isinstance(authorization, RecipeCaptureAuthorization)
            and authorization.accepted_deviations is True
            and expected
            and capture_sha256
            and manifest_sha256
            and recipe_sha256
            and authorization.source_capture_sha256 == expected
            and authorization.target_capture_sha256 == capture_sha256
            and authorization.manifest_sha256 == manifest_sha256
            and authorization.recipe_sha256 == recipe_sha256
        ):
            return
    if not expected or not capture_sha256 or expected != capture_sha256:
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            "The manifest is not tied to this RAW capture by SHA-256",
        )


def require_capture(
    manifest_path: Path | None, manifest: dict[str, Any] | None, capture_sha256: str | None
) -> None:
    """Without authorization, a CAL or a recipe applies only to the capture it was made on."""
    if manifest is None and manifest_path is not None and manifest_path.suffix.lower() == ".recipe":
        from scientific_raw.provenance.develop_recipe import read_recipe

        source = read_recipe(manifest_path)[0].source_capture
        if not capture_sha256 or source["sha256"] != capture_sha256:
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                "The recipe belongs to another capture and requires authorization",
            )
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


def _cal_profile(
    manifest: dict[str, Any],
    dcp_bytes: bytes | None,
) -> tuple[ProfileDefinition, tuple[str, ...]]:
    """The CAL's own profile; a loaded DCP is used only when it is the CAL's companion."""
    if dcp_bytes is not None:
        try:
            return ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=dcp_bytes), ()
        except ScientificRawError as exc:
            if exc.code not in (
                ErrorCode.PROFILE_HASH_MISMATCH,
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            ):
                raise
            return (
                ManifestProfileAdapter.from_manifest(manifest),
                (f"EXTERNAL_DCP_IGNORED_NOT_CAL_COMPANION:{exc.code.value}",),
            )
    return ManifestProfileAdapter.from_manifest(manifest), ()


def _resolve_profile_inputs(
    manifest_path: Path | None,
    profile_path: Path | None,
    *,
    sensor: SensorMetadata | None = None,
    mode: Literal["strict", "standard"] = "strict",
    color_source: str = "auto",
    resolved_recipe: Any | None = None,
) -> tuple[dict[str, Any] | None, str | None, ProfileDefinition | None, CalibrationResolution]:
    """The one place where the color profile of a development is chosen."""
    from scientific_raw.provenance.develop_recipe import (
        read_recipe,
        recipe_accepts_camera,
        recipe_color_source,
    )

    manifest: dict[str, Any] | None = None
    manifest_sha: str | None = None
    ext_bytes: bytes | None = None
    snapshot: dict[str, Any] | None = None
    replayed_catalog = False
    preloaded_profile: ProfileDefinition | None = None
    stored_color_source: str | None = None
    if color_source not in ("auto", "cal", "dcp", "catalog", "none"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, f"Unknown color source {color_source!r}"
        )

    if profile_path is not None:
        if not profile_path.is_file():
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"DCP profile file does not exist: {profile_path}",
            )
        ext_bytes = profile_path.read_bytes()

    if resolved_recipe is not None:
        recipe = resolved_recipe.recipe
        if getattr(resolved_recipe, "manifest", None) is not None:
            manifest = resolved_recipe.manifest
            manifest_sha = resolved_recipe.manifest_sha256
        elif getattr(resolved_recipe, "manifest_bytes", None) is not None:
            manifest, manifest_sha = load_manifest_json(
                raw_text=resolved_recipe.manifest_bytes.decode("utf-8")
            )
        recipe_dcp = getattr(resolved_recipe, "dcp_bytes", None)
        if (
            manifest is None
            and sensor is not None
            and not recipe_accepts_camera(recipe, sensor.camera_make, sensor.camera_model)
        ):
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                "The recipe belongs to another camera model",
            )
        snapshot = recipe.catalog_snapshot
        stored = recipe_color_source(recipe)
        stored_color_source = stored
        replayed_catalog = stored == "catalog" and color_source in ("auto", "catalog")
        if color_source == "auto":
            color_source = stored
        if recipe_dcp is not None:
            if color_source == "auto" and ext_bytes is not None and ext_bytes != recipe_dcp:
                raise ScientificRawError(
                    ErrorCode.PROFILE_HASH_MISMATCH, "External DCP differs from the recipe one"
                )
            if color_source != "dcp" or ext_bytes is None:
                ext_bytes = recipe_dcp
        candidate_profile = getattr(resolved_recipe, "profile", None)
        if (
            candidate_profile is not None
            and profile_path is None
            and color_source == stored_color_source
            and color_source != "catalog"
            and not (color_source == "cal" and ext_bytes is not None)
        ):
            preloaded_profile = candidate_profile
    elif manifest_path is not None:
        if manifest_path.suffix.lower() == ".recipe":
            recipe, manifest_bytes, recipe_dcp = read_recipe(manifest_path)
            if (
                manifest_bytes is None
                and sensor is not None
                and not recipe_accepts_camera(recipe, sensor.camera_make, sensor.camera_model)
            ):
                raise ScientificRawError(
                    ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                    "The recipe belongs to another camera model",
                )
            snapshot = recipe.catalog_snapshot
            stored = recipe_color_source(recipe)
            replayed_catalog = stored == "catalog" and color_source in ("auto", "catalog")
            if color_source == "auto":
                color_source = stored
            if recipe_dcp is not None:
                if color_source == "auto" and ext_bytes is not None and ext_bytes != recipe_dcp:
                    raise ScientificRawError(
                        ErrorCode.PROFILE_HASH_MISMATCH, "External DCP differs from the recipe one"
                    )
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
    external_dcp_warnings: tuple[str, ...] = ()
    if preloaded_profile is not None:
        profile = preloaded_profile
    elif color_source == "cal":
        if manifest is None:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT, "The CAL source requires a loaded CAL"
            )
        profile, external_dcp_warnings = _cal_profile(manifest, ext_bytes)
    elif color_source == "dcp":
        if ext_bytes is None:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT, "The DCP source requires a loaded DCP"
            )
        profile = BinaryDcpAdapter.to_profile_definition(ext_bytes)
    elif color_source == "catalog":
        if not make or not model:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "The database color requires a RAW that identifies the camera",
            )
        if replayed_catalog and color_section(snapshot, make, model) is None:
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                "The color saved in the recipe belongs to another camera",
            )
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
        resolution = resolution.model_copy(
            update={"manifest_sha256": manifest_sha, "manifest_id": manifest.get("manifest_id")}
        )
    if warnings:
        resolution = resolution.model_copy(
            update={
                "checks": resolution.checks
                + tuple(
                    CompatibilityCheck(id="catalog_color", status="conditional", reason=reason)
                    for reason in warnings
                )
            }
        )
    if external_dcp_warnings:
        resolution = resolution.model_copy(
            update={
                "checks": resolution.checks
                + tuple(
                    CompatibilityCheck(
                        id="external_dcp_companion", status="conditional", reason=reason
                    )
                    for reason in external_dcp_warnings
                )
            }
        )
    return manifest, manifest_sha, profile, resolution


def resolve_recipe_profile_inputs(
    recipe_path: Path,
    *,
    sensor: SensorMetadata | None = None,
    mode: Literal["strict", "standard"] = "strict",
    resolved_recipe: Any | None = None,
) -> tuple[dict[str, Any] | None, str | None, ProfileDefinition, CalibrationResolution, str]:
    """Resolve verified recipe resources in memory without applying its settings.

    The returned recipe hash and original manifest hash allow callers to bind a
    separate transfer authorization to the exact resources that were verified.
    """
    from scientific_raw.provenance.develop_recipe import load_recipe_payload

    loaded = resolved_recipe if resolved_recipe is not None else load_recipe_payload(recipe_path)
    manifest, manifest_sha, profile, resolution = _resolve_profile_inputs(
        recipe_path, None, sensor=sensor, mode=mode, resolved_recipe=loaded
    )
    return manifest, manifest_sha, profile, resolution, loaded.recipe.payload_sha256


def resolve_authorized_recipe_inputs(
    recipe_path: Path,
    target_capture_sha256: str,
    authorization: Any,
    *,
    sensor: SensorMetadata | None = None,
    mode: Literal["strict", "standard"] = "strict",
    resolved_recipe: Any | None = None,
) -> tuple[dict[str, Any] | None, str | None, ProfileDefinition, CalibrationResolution, str]:
    """Verify recipe resources and authorize them for one specific capture.

    This does not apply the recipe's processing parameters. Callers must still
    validate and restore them before using the returned profile for processing.
    """
    from scientific_raw.provenance.develop_recipe import (
        RecipeCaptureAuthorization,
        load_recipe_payload,
        recipe_binding,
    )

    loaded = resolved_recipe if resolved_recipe is not None else load_recipe_payload(recipe_path)
    resolved = resolve_recipe_profile_inputs(
        recipe_path, sensor=sensor, mode=mode, resolved_recipe=loaded
    )
    manifest, manifest_sha, _profile, _resolution, recipe_sha = resolved
    # Even for the source capture, an authorization supplied for a different
    # recipe must not be silently accepted by this recipe-specific entry point.
    if manifest is None and sensor is None:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "A recipe without CAL must identify the camera of the RAW",
        )
    source_sha = recipe_binding(loaded.recipe, manifest).get("sha256")
    if (
        not isinstance(authorization, RecipeCaptureAuthorization)
        or not authorization.accepted_deviations
        or not source_sha
        or not target_capture_sha256
        or authorization.recipe_sha256 != recipe_sha
        or authorization.manifest_sha256 != manifest_sha
        or authorization.source_capture_sha256 != source_sha
        or authorization.target_capture_sha256 != target_capture_sha256
    ):
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            "The authorization does not correspond to this recipe and capture",
        )
    require_manifest_capture(
        manifest,
        target_capture_sha256,
        authorization=authorization,
        manifest_sha256=manifest_sha,
        recipe_sha256=recipe_sha,
    )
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
    preloaded_recipe = None
    if manifest_path is not None and manifest_path.suffix.lower() == ".recipe":
        from scientific_raw.provenance.develop_recipe import load_recipe_payload

        preloaded_recipe = load_recipe_payload(manifest_path)
    manifest, _, _, resolution = _resolve_profile_inputs(
        manifest_path,
        profile_path,
        sensor=sensor,
        mode=mode,
        color_source=color_source,
        resolved_recipe=preloaded_recipe,
    )
    if raw_path is not None:
        if recipe_authorization is not None:
            if manifest_path is None:
                raise ScientificRawError(
                    ErrorCode.INVALID_PARAMETER, "The authorized recipe is missing"
                )
            resolve_authorized_recipe_inputs(
                manifest_path,
                insp.file_sha256,
                recipe_authorization,
                sensor=sensor,
                mode=mode,
                resolved_recipe=preloaded_recipe,
            )
        else:
            require_capture(manifest_path, manifest, insp.file_sha256)
        if manifest is not None:
            from scientific_raw.calibration.capture_audit import audit_capture

            source = manifest.get("source_capture")
            expected = source.get("sha256") if isinstance(source, dict) else None
            same_capture = bool(expected and insp.file_sha256 and expected == insp.file_sha256)
            extra = [
                CompatibilityCheck(
                    id="source_capture_sha256",
                    status="compatible"
                    if same_capture
                    else "incompatible"
                    if expected and insp.file_sha256
                    else "unverified",
                    reason="SOURCE_CAPTURE_SHA256_MATCH"
                    if same_capture
                    else "SOURCE_CAPTURE_SHA256_MISMATCH"
                    if expected and insp.file_sha256
                    else "SOURCE_CAPTURE_SHA256_UNAVAILABLE",
                )
            ]
            try:
                audit = audit_capture(manifest, insp)
            except ValueError:
                extra.append(
                    CompatibilityCheck(
                        id="capture_metadata",
                        status="unverified",
                        reason="CAPTURE_METADATA_UNAVAILABLE",
                    )
                )
            else:
                for check in audit["checks"]:
                    status = {
                        "match": "compatible",
                        "mismatch": "incompatible",
                        "unverified": "unverified",
                    }[check["status"]]
                    extra.append(
                        CompatibilityCheck(
                            id=f"capture_metadata.{check['field']}",
                            status=status,
                            reason=f"METADATA_{check['status'].upper()}",
                        )
                    )
            resolution = resolution.model_copy(update={"checks": resolution.checks + tuple(extra)})
    return resolution


def _parse_positive_triple(values: Any, *, label: str) -> tuple[float, float, float]:
    """Parse 3 finite, strictly positive real numbers (rejecting bool, NaN, Inf, <=0)."""
    parsed: list[float] = []
    for item in values:
        if isinstance(item, bool) or not isinstance(item, (int, float, np.number)):
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                f"{label} must contain numeric values, got {item!r}",
            )
        val = float(item)
        if not math.isfinite(val) or val <= 0.0:
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                f"{label} must contain finite strictly positive values, got {list(values)!r}",
            )
        parsed.append(val)
    return (parsed[0], parsed[1], parsed[2])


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
    if not math.isfinite(anchor_g) or anchor_g <= 0.0:
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Profile effective_camera_neutral[1] must be finite and > 0, got {anchor_g!r}",
        )

    if wb_mode == "measured":
        if manifest is None or not isinstance(manifest.get("white_balance"), dict):
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "wb='measured' requires a manifest with white_balance.measured_neutral",
            )
        mn = manifest["white_balance"].get("measured_neutral")
        if not isinstance(mn, (list, tuple)) or len(mn) != 3:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "Manifest white_balance.measured_neutral is missing or invalid",
            )
        r_n, g_val, b_n = _parse_positive_triple(
            mn, label="Manifest white_balance.measured_neutral"
        )
        scale = anchor_g / g_val
        return (r_n * scale, anchor_g, b_n * scale)

    if wb_mode == "camera":
        if camera_whitebalance is None or len(camera_whitebalance) < 3:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "wb='camera' requires camera_whitebalance from the RAW file",
            )
        r_gain, g_gain, b_gain = _parse_positive_triple(
            camera_whitebalance[:3], label="camera_whitebalance gains"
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
    val = math.log2((cap.aperture_f_number**2) / cap.exposure_time_s) - math.log2(cap.iso / 100.0)
    return float(val) if math.isfinite(val) else None


_STATS_HISTOGRAM_BINS = 8192
_STATS_EXACT_COLLECT_LIMIT = 262_144
_STATS_CHUNK_TARGET_ELEMS = 262_144
_STATS_DISCRETE_ULP_SPAN = 256


@dataclass
class _RankTarget:
    channel: int
    rank: int
    lo: float
    hi: float
    mode: str = "histogram"
    value: float | None = None


def _row_worker_ranges(height: int, threads: int) -> list[tuple[int, int]]:
    n_workers = min(max(1, threads), max(1, height))
    step = (height + n_workers - 1) // n_workers
    return [(r, min(height, r + step)) for r in range(0, height, step)]


def _iter_array_blocks(
    arr: np.ndarray,
    row_start: int,
    row_end: int,
    chunk_elems: int,
    cancel_token: Any,
):
    _, width, channels = arr.shape
    row_elems = max(1, width * channels)
    if row_elems <= chunk_elems:
        step_rows = max(1, chunk_elems // row_elems)
        for r0 in range(row_start, row_end, step_rows):
            if cancel_token is not None and hasattr(cancel_token, "check"):
                cancel_token.check()
            yield np.asarray(arr[r0 : min(row_end, r0 + step_rows)], dtype=np.float64)
        return
    step_cols = max(1, chunk_elems // max(1, channels))
    for r0 in range(row_start, row_end):
        for c0 in range(0, width, step_cols):
            if cancel_token is not None and hasattr(cancel_token, "check"):
                cancel_token.check()
            yield np.asarray(arr[r0 : r0 + 1, c0 : min(width, c0 + step_cols)], dtype=np.float64)


def _finite_channel_values(block: np.ndarray, ch_idx: int) -> np.ndarray:
    ch = block[:, :, ch_idx]
    mask = np.isfinite(ch)
    if int(np.count_nonzero(mask)) == ch.size:
        return ch.ravel()
    return ch[mask]


def _is_discrete_ulp_span(lo: float, hi: float) -> bool:
    span = hi - lo
    if not math.isfinite(span):
        return False
    ulp = float(np.spacing(max(abs(lo), abs(hi), 1e-300)))
    return span <= _STATS_DISCRETE_ULP_SPAN * ulp


def _enumerate_discrete_floats(lo: float, hi: float) -> np.ndarray:
    vals = [lo]
    cur = lo
    while cur < hi and len(vals) <= _STATS_DISCRETE_ULP_SPAN + 2:
        nxt = math.nextafter(cur, math.inf)
        if nxt <= cur or nxt > hi:
            break
        vals.append(nxt)
        cur = nxt
    if vals[-1] < hi:
        vals.append(hi)
    return np.asarray(vals, dtype=np.float64)


def _scan_channel_extrema(
    arr: np.ndarray,
    ranges: list[tuple[int, int]],
    chunk_elems: int,
    cancel_token: Any,
) -> tuple[list[float], list[float], list[int]]:
    n_ch = arr.shape[2]
    worker_out: list[tuple[list[float], list[float], list[int]] | None] = [None] * len(ranges)

    def _run(worker_idx: int) -> None:
        r0, r1 = ranges[worker_idx]
        mins = [math.inf] * n_ch
        maxs = [-math.inf] * n_ch
        cnts = [0] * n_ch
        for block in _iter_array_blocks(arr, r0, r1, chunk_elems, cancel_token):
            for c in range(n_ch):
                vals = _finite_channel_values(block, c)
                if vals.size == 0:
                    continue
                cnts[c] += int(vals.size)
                vmin = float(np.min(vals))
                vmax = float(np.max(vals))
                if vmin < mins[c]:
                    mins[c] = vmin
                if vmax > maxs[c]:
                    maxs[c] = vmax
        worker_out[worker_idx] = (mins, maxs, cnts)

    run_tiles(_run, range(len(ranges)))
    g_mins = [math.inf] * n_ch
    g_maxs = [-math.inf] * n_ch
    g_cnts = [0] * n_ch
    for item in worker_out:
        assert item is not None
        mins, maxs, cnts = item
        for c in range(n_ch):
            g_cnts[c] += cnts[c]
            if mins[c] < g_mins[c]:
                g_mins[c] = mins[c]
            if maxs[c] > g_maxs[c]:
                g_maxs[c] = maxs[c]
    return g_mins, g_maxs, g_cnts


def _run_quantile_pass(
    arr: np.ndarray,
    targets: list[_RankTarget],
    ranges: list[tuple[int, int]],
    chunk_elems: int,
    collect_limit: int,
    cancel_token: Any,
) -> None:
    groups: dict[tuple[int, float, float, str], list[_RankTarget]] = {}
    for t in targets:
        if t.value is None:
            groups.setdefault((t.channel, t.lo, t.hi, t.mode), []).append(t)
    if not groups:
        return
    group_keys = list(groups.keys())
    discrete_grids: dict[int, np.ndarray] = {}
    for g_idx, (_, lo, hi, mode) in enumerate(group_keys):
        if mode == "discrete":
            discrete_grids[g_idx] = _enumerate_discrete_floats(lo, hi)

    worker_out: list[list[dict[str, Any]] | None] = [None] * len(ranges)

    def _run(worker_idx: int) -> None:
        r0, r1 = ranges[worker_idx]
        accum: list[dict[str, Any]] = []
        for g_idx, (_, _, _, mode) in enumerate(group_keys):
            if mode == "histogram":
                accum.append(
                    {
                        "below": 0,
                        "hist": np.zeros(_STATS_HISTOGRAM_BINS, dtype=np.int64),
                        "obs_min": math.inf,
                        "obs_max": -math.inf,
                    }
                )
            elif mode == "discrete":
                accum.append(
                    {
                        "below": 0,
                        "counts": np.zeros(discrete_grids[g_idx].size, dtype=np.int64),
                    }
                )
            else:
                accum.append(
                    {
                        "below": 0,
                        "chunks": [],
                        "collected": 0,
                        "overflowed": False,
                        "obs_min": math.inf,
                        "obs_max": -math.inf,
                    }
                )

        by_channel: dict[int, list[int]] = {}
        for g_idx, (ch_idx, _, _, _) in enumerate(group_keys):
            by_channel.setdefault(ch_idx, []).append(g_idx)

        for block in _iter_array_blocks(arr, r0, r1, chunk_elems, cancel_token):
            for ch_idx, g_indices in by_channel.items():
                vals = _finite_channel_values(block, ch_idx)
                if vals.size == 0:
                    continue
                for g_idx in g_indices:
                    _, lo, hi, mode = group_keys[g_idx]
                    st = accum[g_idx]
                    st["below"] += int(np.count_nonzero(vals < lo))
                    in_vals = vals[(vals >= lo) & (vals <= hi)]
                    if in_vals.size == 0:
                        continue
                    if mode == "histogram":
                        bmin = float(np.min(in_vals))
                        bmax = float(np.max(in_vals))
                        if bmin < st["obs_min"]:
                            st["obs_min"] = bmin
                        if bmax > st["obs_max"]:
                            st["obs_max"] = bmax
                        span = hi - lo
                        if not math.isfinite(span):
                            half_lo = 0.5 * lo
                            half_span = 0.5 * hi - half_lo
                            pos = ((0.5 * in_vals - half_lo) / half_span) * _STATS_HISTOGRAM_BINS
                        else:
                            inv_w = _STATS_HISTOGRAM_BINS / span
                            if math.isfinite(inv_w):
                                pos = (in_vals - lo) * inv_w
                            else:
                                pos = ((in_vals - lo) / span) * _STATS_HISTOGRAM_BINS
                        bins = np.clip(pos.astype(np.int64), 0, _STATS_HISTOGRAM_BINS - 1)
                        st["hist"] += np.bincount(bins, minlength=_STATS_HISTOGRAM_BINS)
                    elif mode == "discrete":
                        grid = discrete_grids[g_idx]
                        idx = np.clip(np.searchsorted(grid, in_vals, side="left"), 0, grid.size - 1)
                        st["counts"] += np.bincount(idx, minlength=grid.size)
                    else:
                        bmin = float(np.min(in_vals))
                        bmax = float(np.max(in_vals))
                        if bmin < st["obs_min"]:
                            st["obs_min"] = bmin
                        if bmax > st["obs_max"]:
                            st["obs_max"] = bmax
                        if not st["overflowed"]:
                            if st["collected"] + in_vals.size <= collect_limit:
                                st["chunks"].append(np.array(in_vals, dtype=np.float64, copy=True))
                                st["collected"] += int(in_vals.size)
                            else:
                                st["overflowed"] = True
                                st["chunks"].clear()
        worker_out[worker_idx] = accum

    run_tiles(_run, range(len(ranges)))

    for g_idx, g_key in enumerate(group_keys):
        _, lo, hi, mode = g_key
        g_targets = groups[g_key]
        total_below = sum(int(worker_out[w][g_idx]["below"]) for w in range(len(ranges)))  # type: ignore[index]

        if mode == "histogram":
            obs_min = min(float(worker_out[w][g_idx]["obs_min"]) for w in range(len(ranges)))  # type: ignore[index]
            obs_max = max(float(worker_out[w][g_idx]["obs_max"]) for w in range(len(ranges)))  # type: ignore[index]
            if obs_min >= obs_max:
                for t in g_targets:
                    t.lo = t.hi = obs_min
                    t.value = float(obs_min)
                continue
            total_hist = np.zeros(_STATS_HISTOGRAM_BINS, dtype=np.int64)
            for w in range(len(ranges)):
                total_hist += worker_out[w][g_idx]["hist"]  # type: ignore[index]
            cum = np.cumsum(total_hist)
            span = hi - lo
            use_halved = not math.isfinite(span)
            half_lo = 0.5 * lo
            half_span = (0.5 * hi - half_lo) if use_halved else 0.0
            ulp = float(np.spacing(max(abs(lo), abs(hi), 1e-300)))
            for t in g_targets:
                local_rank = max(0, min(int(cum[-1]) - 1, t.rank - total_below))
                b = int(np.searchsorted(cum, local_rank, side="right"))
                b_count = int(total_hist[b])
                f0 = b / _STATS_HISTOGRAM_BINS
                f1 = (b + 1) / _STATS_HISTOGRAM_BINS
                if use_halved:
                    raw_lo = 2.0 * (half_lo + f0 * half_span)
                    raw_hi = 2.0 * (half_lo + f1 * half_span)
                else:
                    raw_lo = lo + f0 * span
                    raw_hi = lo + f1 * span
                bin_w = max(0.0, raw_hi - raw_lo) if math.isfinite(raw_hi - raw_lo) else 0.0
                delta = 16.0 * ulp + 1e-12 * bin_w
                new_lo = max(lo, obs_min, raw_lo - delta)
                new_hi = min(hi, obs_max, raw_hi + delta)
                t.lo, t.hi = new_lo, new_hi
                if new_lo >= new_hi:
                    t.hi = new_lo
                    t.value = float(new_lo)
                elif _is_discrete_ulp_span(new_lo, new_hi):
                    t.mode = "discrete"
                elif b_count <= collect_limit // 2:
                    t.mode = "collect"
                else:
                    t.mode = "histogram"
        elif mode == "discrete":
            grid = discrete_grids[g_idx]
            total_counts = np.zeros(grid.size, dtype=np.int64)
            for w in range(len(ranges)):
                total_counts += worker_out[w][g_idx]["counts"]  # type: ignore[index]
            cum = np.cumsum(total_counts)
            for t in g_targets:
                local_rank = max(0, min(int(cum[-1]) - 1, t.rank - total_below))
                idx = int(np.searchsorted(cum, local_rank, side="right"))
                t.value = float(grid[idx])
        else:
            overflowed = any(
                bool(worker_out[w][g_idx]["overflowed"])
                for w in range(len(ranges))  # type: ignore[index]
            )
            total_collected = sum(
                int(worker_out[w][g_idx]["collected"]) for w in range(len(ranges))
            )  # type: ignore[index]
            if overflowed or total_collected > collect_limit:
                obs_min = min(float(worker_out[w][g_idx]["obs_min"]) for w in range(len(ranges)))  # type: ignore[index]
                obs_max = max(float(worker_out[w][g_idx]["obs_max"]) for w in range(len(ranges)))  # type: ignore[index]
                for t in g_targets:
                    t.lo, t.hi = obs_min, obs_max
                    if obs_min >= obs_max:
                        t.value = float(obs_min)
                    elif _is_discrete_ulp_span(obs_min, obs_max):
                        t.mode = "discrete"
                    else:
                        t.mode = "histogram"
                continue
            buf = (
                np.concatenate(
                    [c for w in range(len(ranges)) for c in worker_out[w][g_idx]["chunks"]]  # type: ignore[index]
                )
                if total_collected > 0
                else np.empty(0, dtype=np.float64)
            )
            if buf.size == 0:
                for t in g_targets:
                    t.value = float(lo)
                continue
            local_ranks = [max(0, min(buf.size - 1, t.rank - total_below)) for t in g_targets]
            partitioned = np.partition(buf, local_ranks)
            for t, lr in zip(g_targets, local_ranks, strict=True):
                t.value = float(partitioned[lr])


def _compute_channel_stats(
    buf: ImageBuffer,
    *,
    memory_budget: MemoryBudget | None = None,
) -> dict[str, dict[str, float]] | None:
    arr = np.asarray(buf.data)
    if arr.ndim != 3 or arr.size == 0:
        return None
    height, width, n_ch = arr.shape
    budget = memory_budget or MemoryBudget()
    threads = tile_threads()
    if budget.max_ram_bytes >= 64 * 1024 * 1024:
        chunk_elems = _STATS_CHUNK_TARGET_ELEMS
        collect_limit = _STATS_EXACT_COLLECT_LIMIT
        threads = min(threads, max(1, (height * width * n_ch) // chunk_elems))
    else:
        threads = 1
        chunk_elems = max(4096, min(_STATS_CHUNK_TARGET_ELEMS, budget.max_ram_bytes // 64))
        collect_limit = max(
            1024, min(_STATS_EXACT_COLLECT_LIMIT, budget.max_ram_bytes // (32 * max(1, n_ch)))
        )

    def _estimate_working_bytes(n_workers: int) -> int:
        # float64 block + finite mask + masked copy + per-target histogram/counts + collect buffer
        return (
            n_workers * (17 * chunk_elems + 2 * n_ch * _STATS_HISTOGRAM_BINS * 8)
            + n_ch * collect_limit * 8
        )

    if threads > 1 and _estimate_working_bytes(threads) > budget.max_ram_bytes:
        threads = 1
    check_memory_budget(_estimate_working_bytes(threads), budget)

    ranges = _row_worker_ranges(height, threads)
    cancel_token = current_cancellation_token()
    g_mins, g_maxs, g_cnts = _scan_channel_extrema(arr, ranges, chunk_elems, cancel_token)

    results: list[dict[str, float] | None] = [None] * n_ch
    targets: list[_RankTarget] = []
    channel_specs: dict[int, tuple[tuple[int, int, float], tuple[int, int, float]]] = {}

    for c in range(n_ch):
        cnt = g_cnts[c]
        if cnt == 0:
            continue
        c_min, c_max = g_mins[c], g_maxs[c]
        if cnt == 1 or c_min == c_max:
            results[c] = {"min": c_min, "max": c_max, "p01": c_min, "p99": c_min}
            continue
        pos01 = 0.01 * (cnt - 1)
        pos99 = 0.99 * (cnt - 1)
        k01_lo, k01_hi = int(math.floor(pos01)), int(math.ceil(pos01))
        k99_lo, k99_hi = int(math.floor(pos99)), int(math.ceil(pos99))
        channel_specs[c] = (
            (k01_lo, k01_hi, pos01 - k01_lo),
            (k99_lo, k99_hi, pos99 - k99_lo),
        )
        initial_mode = (
            "collect"
            if cnt <= collect_limit
            else ("discrete" if _is_discrete_ulp_span(c_min, c_max) else "histogram")
        )
        for rank in sorted({k01_lo, k01_hi, k99_lo, k99_hi}):
            targets.append(_RankTarget(channel=c, rank=rank, lo=c_min, hi=c_max, mode=initial_mode))

    while any(t.value is None for t in targets):
        _run_quantile_pass(arr, targets, ranges, chunk_elems, collect_limit, cancel_token)

    resolved = {(t.channel, t.rank): float(t.value) for t in targets if t.value is not None}
    for c, ((k01_lo, k01_hi, f01), (k99_lo, k99_hi, f99)) in channel_specs.items():
        v01_lo, v01_hi = resolved[(c, k01_lo)], resolved[(c, k01_hi)]
        v99_lo, v99_hi = resolved[(c, k99_lo)], resolved[(c, k99_hi)]
        results[c] = {
            "min": g_mins[c],
            "max": g_maxs[c],
            "p01": float(v01_lo + f01 * (v01_hi - v01_lo)),
            "p99": float(v99_lo + f99 * (v99_hi - v99_lo)),
        }

    channels = buf.descriptor.channels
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
        "timestamp_local": cap.timestamp_local,
        "utc_offset": cap.utc_offset,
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
    import time

    from scientific_raw.provenance.recipe import StepExecutionRecord

    start_mm = find_memmap_root(start_buffer.data)
    current_buffer = start_buffer
    current_context = context
    records: list[StepExecutionRecord] = []
    warnings: list[str] = []
    applied_corrections = list(context.applied_corrections)
    cancel_token = context.metadata.get("cancellation_token") or context.metadata.get(
        "noise_cancellation_token"
    )

    try:
        with (
            active_cancellation_token(cancel_token),
            active_memory_budget(context.metadata.get("memory_budget")),
        ):
            for step in steps:
                if cancel_token is not None and hasattr(cancel_token, "check"):
                    cancel_token.check()
                op = registry.get(step.operator, step.version)
                t0 = time.perf_counter()
                result = op.execute(current_buffer, step.params, current_context)
                duration_ms = (time.perf_counter() - t0) * 1000.0
                if cancel_token is not None and hasattr(cancel_token, "check"):
                    cancel_token.check()
                resolved_params = (
                    result.resolved_params
                    if result.resolved_params is not None
                    else op.plan(current_buffer, step.params, current_context).resolved_params
                )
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
                        resolved_params=resolved_params,
                        diagnostics=result.diagnostics,
                        warnings=result.warnings,
                        invalid_fraction=invalid_frac,
                        applied_correction_id=result.applied_correction_id,
                    )
                )
                prev_buffer = current_buffer
                current_buffer = result.buffer
                prev_mm = find_memmap_root(prev_buffer.data)
                if (
                    prev_mm is not None
                    and prev_mm is not start_mm
                    and prev_mm is not find_memmap_root(current_buffer.data)
                ):
                    close_array_memmap(prev_mm)
    except BaseException:
        cur_mm = find_memmap_root(current_buffer.data)
        if cur_mm is not None and cur_mm is not start_mm:
            close_array_memmap(cur_mm)
        raise
    return current_buffer, records, warnings


def _lens_step(
    frame: RawFrame,
    lens_options: dict[str, Any],
    snapshot: dict[str, Any] | None = None,
    manifest: dict[str, Any] | None = None,
) -> RecipeStep | None:
    """Resolve the chosen catalogue or CAL lens into a self-contained recipe step."""
    if lens_options.keys() - {
        "lens_id",
        "components",
        "authorized",
        "plan",
        "use_cal",
        "manual",
        "tca",
    }:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Unsupported lens options")
    if lens_options.get("authorized") is not True:
        raise ScientificRawError(
            ErrorCode.CORRECTION_NOT_AUTHORIZED, "Lens correction requires explicit authorization"
        )
    plan = lens_options.get("plan")
    if plan is None:
        if "lens_id" not in lens_options:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "lens_options requires lens_id")
        resolved = resolve_lens_request(frame, lens_options, snapshot, manifest)
        if resolved is None:
            return None
        plan = resolved[0]
    return RecipeStep(
        id="lens",
        operator="optics.lens_profile",
        version="1.0.0",
        params={"plan": plan, "authorized": True},
    )


def require_export_backend(backend: str) -> None:
    """Reject an unusable compute device before any work; there is no silent fallback."""
    if backend not in PROCESSING_BACKENDS:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Unknown backend {backend!r}")
    if backend == "gpu":
        load_cupy()


def _resolve_options_dict(
    options: Any,
    *,
    name: str,
    allowed_keys: set[str],
) -> bool:
    """Validate optional feature options dict and return strict boolean ``enabled`` flag."""
    if options is None:
        return False
    if not isinstance(options, dict):
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"{name} must be a dict")
    enabled = options.get("enabled", False)
    if type(enabled) is not bool:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"{name}.enabled must be a bool")
    unknown = set(options.keys()) - allowed_keys
    if unknown:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported {name} keys: {sorted(unknown)}",
        )
    return enabled


def _estimate_pipeline_peak_bytes(
    shape: tuple[int, ...],
    *,
    target_dtype: str,
    demosaic_op: str,
    use_malvar_memmap: bool,
    noise_params: dict[str, Any] | None,
    has_dcp: bool,
    has_working_rgb: bool,
    backend: str,
    has_sharpen: bool = False,
) -> int:
    """Estimate peak host RAM bytes before executing demosaicing/NLM and color transforms."""
    height, width = int(shape[0]), int(shape[1])
    n_pixels = height * width
    bytes_per_sample = 8 if target_dtype == "float64" else 4
    cfa_bytes = n_pixels * bytes_per_sample

    # Stage 1: radiometry (raw input + normalized CFA)
    peak_bytes = 2 * cfa_bytes

    # Stage 2: optional CFA-NLM (CPU path always allocates float64 output)
    if noise_params is not None:
        noise_backend = str(noise_params.get("backend", "cpu"))
        max_pixels = int(noise_params.get("max_pixels", 4_000_000))
        force_tiles = bool(noise_params.get("force_tiles", False))
        tile_h, tile_w = tuple(noise_params.get("tile_size_raw", (1024, 1024)))
        if noise_backend == "gpu":
            nlm_bytes = cfa_bytes + n_pixels * 8
        elif n_pixels > max_pixels or force_tiles:
            th, tw = min(height, int(tile_h)), min(width, int(tile_w))
            max_out = int(noise_params.get("max_output_bytes", 1_073_741_824))
            tile_scratch = min(max_out, th * tw * 160)
            nlm_bytes = cfa_bytes + n_pixels * 8 + tile_scratch
        else:
            nlm_bytes = cfa_bytes + n_pixels * 160
        peak_bytes = max(peak_bytes, nlm_bytes)

    # Stage 3: demosaicing + downstream full-res color stages
    rgb_scale = 0.25 if demosaic_op == "reconstruction.superpixel" else 1.0
    rgb_bytes = int(n_pixels * rgb_scale * 3 * bytes_per_sample)
    if use_malvar_memmap:
        th, tw = min(height, 512 + 16), min(width, 512 + 16)
        demosaic_bytes = cfa_bytes + th * tw * 3 * bytes_per_sample * 3
    else:
        demosaic_bytes = cfa_bytes + rgb_bytes
    peak_bytes = max(peak_bytes, demosaic_bytes)

    if has_dcp or has_working_rgb:
        gpu_color = backend == "gpu" and target_dtype == "float32"
        if has_dcp and not use_malvar_memmap and not gpu_color:
            downstream_bytes = 2 * rgb_bytes
        else:
            downstream_bytes = rgb_bytes
        peak_bytes = max(peak_bytes, downstream_bytes)

    if has_sharpen:  # input and output XYZ; the filters work in strips
        peak_bytes = max(peak_bytes, 2 * rgb_bytes)

    return int(peak_bytes)


def _sharpen_noise_floor(
    frame: RawFrame,
    pattern: Any,
    steps: list[RecipeStep],
    *,
    profile: Any,
    manifest: Any,
    noise_params: dict[str, Any] | None,
    noise_options: dict[str, Any] | None,
    catalog_snapshot: Any,
    mode: str,
    target_dtype: str,
    resolution: CalibrationResolution,
    input_label: str,
) -> tuple[Any, str | None]:
    """Camera noise after this development, or ``None`` and why it is unknown.

    The model is taken from the noise settings when noise reduction is on; otherwise
    from the CAL or the camera data already downloaded, without connecting.
    """
    requested = noise_params or noise_options or {}
    cfa = normalized_cfa(frame, pattern)
    channels, info = resolve_capture_noise(
        frame,
        cfa,
        pattern,
        manifest=manifest,
        source=requested.get("source", "AUTO"),
        manual_model=requested.get("manual_model"),
        snapshot=catalog_snapshot,
        external=requested.get("external_profile"),
    )
    if channels is None:
        return None, str(info.get("reason"))
    start = next(i for i, step in enumerate(steps) if step.id == "demosaic")
    patch_steps = [step for step in steps[start:] if step.id not in ("lens", "sharpen")]
    neutral = next((s.params.get("camera_neutral") for s in patch_steps if s.id == "dcp"), None)
    run_mode = "strict" if mode != "standard" else "standard"
    recipe = ProcessingRecipe(
        mode=run_mode,
        inputs=(RecipeInput(id="capture", path=input_label, sha256=frame.source_sha256),),
        calibration=RecipeCalibration(
            profile_source=resolution.profile_source,  # type: ignore[arg-type]
            manifest=None,
            profile=None,
            manifest_sha256=resolution.manifest_sha256,
            profile_sha256=profile.profile_sha256,
        ),
        steps=tuple(patch_steps),
    )
    context = ProcessingContext(
        mode=run_mode,
        reference_dtype=target_dtype,  # type: ignore[arg-type]
        calibration=CalibrationContext(
            profile_source=resolution.profile_source,  # type: ignore[arg-type]
            manifest_sha256=resolution.manifest_sha256,
            profile_sha256=profile.profile_sha256,
            authorized_corrections=resolution.authorized_corrections,
        ),
    )
    floor = developed_noise_floor(
        channels,
        pattern,
        patch_steps,
        descriptor=cfa.descriptor,
        context=context,
        recipe=recipe,
        neutral=neutral or profile.effective_camera_neutral,
        source=str(info.get("source")),
    )
    return floor, None


def write_report_sidecar(
    report: ProcessingReport, output_path: Path | str, report_path: Path | str
) -> ProcessingReport:
    """Write the report of ``output_path`` and return it as written.

    Artifact paths are relative to the sidecar's folder, which a custom path may change.
    """
    output, target = Path(output_path), Path(report_path)
    if target.resolve().parent != output.resolve().parent:
        master = (report.artifacts or {}).get("master")
        if master is not None:
            try:
                relative = os.path.relpath(output, target.parent).replace("\\", "/")
            except ValueError:  # another drive on Windows
                relative = str(output.resolve())
            report = report.model_copy(
                update={
                    "artifacts": {
                        **report.artifacts,
                        "master": {**master, "relative_path": relative},
                    }
                }
            )
    atomic_write_text(target, report.model_dump_json(indent=2))
    return report


def _proxy_output_path(proxy_options: Any) -> str | None:
    if isinstance(proxy_options, dict) and proxy_options.get("enabled") is True:
        return proxy_options.get("output_path") or None
    return None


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
    cancellation_token: Any | None = None,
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
    sharpen_options: dict[str, Any] | None = None,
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
    keep_output_buffer: bool = True,
    memory_budget: MemoryBudget | None = None,
    resolved_recipe: Any | None = None,
) -> tuple[ImageBuffer, ProcessingReport, CalibrationResolution]:
    """Run the full H07 scientific pipeline on a RawFrame and export TIFF.

    ``backend="gpu"`` is the compute device, not part of the recipe. Lateral chromatic
    aberration runs on CUDA at either precision; demosaicing (bilinear, Malvar) and the
    colour matrices and curves only with float32. CFA noise reduction takes its own
    ``noise_options["backend"]``. Everything else runs on the CPU.
    """
    effective_cancel_token = cancellation_token or noise_cancellation_token
    if effective_cancel_token is not None and hasattr(effective_cancel_token, "check"):
        effective_cancel_token.check()
    require_export_backend(backend)
    ensure_outputs_preserve_sources(
        (output_path, _proxy_output_path(proxy_options)), (manifest_path, profile_path)
    )
    pattern = resolve_bayer_pattern(visible_pattern)
    black = frame.sensor.black_level_per_plane
    white = frame.sensor.white_level_per_plane
    if black is None or white is None:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "RawFrame must provide black_level_per_plane and white_level_per_plane",
        )

    b_max = {p: float(black[p]) for p in black}
    active_recipe_bundle = resolved_recipe
    if (
        active_recipe_bundle is None
        and manifest_path is not None
        and manifest_path.suffix.lower() == ".recipe"
    ):
        from scientific_raw.provenance.develop_recipe import load_recipe_payload

        active_recipe_bundle = load_recipe_payload(manifest_path)

    manifest, manifest_sha, profile, resolution = _resolve_profile_inputs(
        manifest_path,
        profile_path,
        sensor=frame.sensor,
        mode=mode,
        color_source=color_source,
        resolved_recipe=active_recipe_bundle,
    )
    catalog_snapshot = (
        active_recipe_bundle.recipe.catalog_snapshot if active_recipe_bundle is not None else None
    )
    evidence_capture_sha = frame.source_sha256
    if recipe_authorization is not None:
        if (
            manifest_path is None
            or manifest_path.suffix.lower() != ".recipe"
            or frame.source_sha256 is None
        ):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "The authorization requires an identified recipe and RAW",
            )
        authorized = resolve_authorized_recipe_inputs(
            manifest_path,
            frame.source_sha256,
            recipe_authorization,
            sensor=frame.sensor,
            mode=mode,
            resolved_recipe=active_recipe_bundle,
        )
        if authorized[1] != manifest_sha or (
            active_recipe_bundle is not None
            and authorized[4] != active_recipe_bundle.recipe.payload_sha256
        ):
            raise ScientificRawError(
                ErrorCode.PROFILE_HASH_MISMATCH, "The recipe changed while it was being read"
            )
        evidence_capture_sha = recipe_authorization.source_capture_sha256
    else:
        require_capture(manifest_path, manifest, frame.source_sha256)
    if chart_tone_nodes is not None and chart_exposure_gain is not None:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "A tone curve cannot be combined with a chart scalar gain",
        )
    if not np.isfinite(exposure_ev) or not -4.0 <= exposure_ev <= 4.0:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Exposure out of range")
    if exposure_ev != 0 and (chart_tone_nodes is not None or chart_exposure_gain is not None):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "Exposure cannot be combined with the chart tone adjustment",
        )
    if chart_evidence is not None:
        for key in ("wb", "tone"):
            evidence = chart_evidence.get(key)
            if evidence is None:
                continue
            if (
                evidence.get("capture_sha256") != evidence_capture_sha
                or evidence_capture_sha is None
            ):
                raise ScientificRawError(
                    ErrorCode.INVALID_PARAMETER, "The capture changed since the chart calibration"
                )
            if profile is None or evidence.get("profile_sha256") != profile.profile_sha256:
                raise ScientificRawError(
                    ErrorCode.PROFILE_HASH_MISMATCH,
                    "The profile changed since the chart calibration",
                )
            if evidence.get("manifest_sha256") != resolution.manifest_sha256:
                raise ScientificRawError(
                    ErrorCode.PROFILE_HASH_MISMATCH,
                    "The manifest changed since the chart calibration",
                )
            if key == "wb" and (
                camera_neutral_override is None
                or tuple(evidence.get("neutral", ())) != tuple(camera_neutral_override)
            ):
                raise ScientificRawError(
                    ErrorCode.INVALID_PARAMETER, "The neutral does not match the chart evidence"
                )
            if key == "tone":
                if evidence.get("model") == "scalar_gain":
                    if (
                        chart_exposure_gain is None
                        or abs(float(evidence.get("gain", -1.0)) - float(chart_exposure_gain))
                        > 1e-12
                    ):
                        raise ScientificRawError(
                            ErrorCode.INVALID_PARAMETER,
                            "The tone gain does not match the chart evidence",
                        )
                elif chart_tone_nodes is None or evidence.get("nodes") != [
                    list(chart_tone_nodes[0]),
                    list(chart_tone_nodes[1]),
                ]:
                    raise ScientificRawError(
                        ErrorCode.INVALID_PARAMETER, "The curve does not match the chart evidence"
                    )
                if "wb_mode" in evidence:
                    current_override = (
                        list(camera_neutral_override)
                        if camera_neutral_override is not None
                        else None
                    )
                    if (
                        evidence["wb_mode"] != wb_mode
                        or evidence.get("camera_neutral_override") != current_override
                    ):
                        raise ScientificRawError(
                            ErrorCode.INVALID_PARAMETER,
                            "The balance changed since the tone adjustment",
                        )
    look_on, tone_on = active_layers(profile, apply_look_table, apply_tone_curve)
    baseline_ev, baseline_source = 0.0, None
    if apply_baseline_exposure:
        if profile is None:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT, "BaselineExposure requires a profile"
            )
        camera_ev, baseline_source = camera_baseline or camera_baseline_exposure(
            None, frame.sensor.camera_make, frame.sensor.camera_model, catalog_snapshot
        )
        baseline_ev = camera_ev + profile.baseline_exposure_offset_ev
    if (look_on or tone_on or apply_baseline_exposure) and mode != "standard":
        raise ScientificRawError(
            ErrorCode.CORRECTION_NOT_AUTHORIZED,
            "BaselineExposure, LookTable and tone curve require standard (Fine Tuning) mode",
        )
    if (tone_on or apply_baseline_exposure) and (
        chart_tone_nodes is not None or chart_exposure_gain is not None
    ):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "The profile curve and BaselineExposure cannot be combined with the chart tone adjustment",
        )
    if mode == "strict" and resolution.binding_status == "incompatible":
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            "Calibration binding is incompatible in strict mode",
            details={"checks": [c.model_dump() for c in resolution.checks]},
        )

    if (
        noise_options is not None
        and noise_options.get("enabled") is True
        and noise_options.get("strength", 0.3) != 0
        and mode != "standard"
    ):
        raise ScientificRawError(
            ErrorCode.CORRECTION_NOT_AUTHORIZED,
            "CFA denoising requires standard (Fine Tuning) mode",
        )

    if sharpen_options is not None:
        if set(sharpen_options) - {
            "amount",
            "method",
            "radius",
            "noise_threshold",
            "halo_limit",
            "authorized",
        }:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Unsupported sharpening options")
        if sharpen_options.get("authorized") is not True or mode != "standard":
            raise ScientificRawError(
                ErrorCode.CORRECTION_NOT_AUTHORIZED,
                "Sharpening requires authorization and calibrated mode",
            )
        if profile is None:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT, "Sharpening requires a calibration profile"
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
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "Demosaicing parameters cannot replace the phase, precision or temporary path",
        )
    demosaic_params.update(extra_demosaicing)
    mmap_temp: Path | None = None
    use_malvar_memmap = (
        demosaic_op == "reconstruction.malvar2004"
        and frame.buffer.data.size >= _MALVAR_MEMMAP_PIXEL_THRESHOLD
    )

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
    active_noise_params: dict[str, Any] | None = None
    if noise_options is not None:
        noise_params = dict(noise_options)
        enabled = noise_params.pop("enabled", False)
        use_catalog = noise_params.pop("catalog", False)
        if type(use_catalog) is not bool and use_catalog != "downloaded":
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, "noise catalog must be boolean or 'downloaded'"
            )
        if type(enabled) is not bool:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "noise enabled must be boolean")
        allowed = {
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
            "backend",
            "max_vram_bytes",
        }
        if noise_params.keys() - allowed:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Unsupported noise options")
        strength = noise_params.get("strength", 0.3)
        if enabled and (
            isinstance(strength, bool)
            or not isinstance(strength, (int, float))
            or not np.isfinite(strength)
            or not 0 <= strength <= 1
        ):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, "Noise strength must be finite and between 0 and 1"
            )
        if enabled and strength != 0:
            if noise_params.get("authorized") is not True:
                raise ScientificRawError(
                    ErrorCode.CORRECTION_NOT_AUTHORIZED,
                    "CFA denoising requires explicit authorization",
                )
            noise_params["visible_pattern"] = pattern
            noise_params["denominators_dn"] = {
                p: float(white[p]) - float(black[p]) for p in ("R", "G1", "G2", "B")
            }
            if noise_chart_regions:
                payload = []
                for patch in noise_chart_regions:
                    region = patch.raw
                    selection = patch.raw_selection
                    payload.append(
                        {
                            "patch_id": patch.patch_id,
                            "region": [region.x0, region.y0, region.x1, region.y1],
                            "mask_sha256": None
                            if selection is None
                            else hashlib.sha256(
                                np.ascontiguousarray(selection).tobytes()
                            ).hexdigest(),
                        }
                    )
                encoded = json.dumps(
                    payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                ).encode("utf-8")
                noise_params["chart_roi_sha256"] = hashlib.sha256(encoded).hexdigest()
            # Opt-in: the profile is resolved here and stored in the recipe; the operator stays offline.
            source = noise_params.get("source", "AUTO")
            if (use_catalog and source == "AUTO") or source == "EXTERNAL":
                external, noise_catalog = catalog_noise_profile(
                    frame, True if source == "EXTERNAL" else use_catalog, snapshot=catalog_snapshot
                )
                if external is not None:
                    noise_params["external_profile"] = external
            steps.insert(
                -1,
                RecipeStep(
                    id="noise", operator="noise.cfa_nlm", version="1.0.0", params=noise_params
                ),
            )
            active_noise_params = noise_params
    if lca_enabled:
        options = dict(lca_options or {})
        if "visible_pattern" in options:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, "The CFA phase comes from the capture"
            )
        options = resolve_lca_options(
            options, frame.buffer.descriptor.geometry.visible_size, pattern
        )
        options.setdefault("mode", "auto")
        steps.insert(
            -1,
            RecipeStep(
                id="lca",
                operator="optics.lca_cfa",
                version="2.0.0",
                params={"visible_pattern": pattern, **options},
            ),
        )
    elif lca_options is not None:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, "lca_options requires lca_enabled=True"
        )
    if lens_options is not None:
        lens_step = _lens_step(frame, lens_options, catalog_snapshot, manifest)
        if lens_step is not None:
            steps.append(lens_step)

    if profile is not None:
        if not apply_hue_sat_map:
            profile = without_hue_sat_map(profile)
        resolved_neutral = (
            None
            if camera_neutral_override is not None
            else _resolve_wb_neutral(
                wb_mode,
                manifest=manifest,
                profile=profile,
                camera_whitebalance=camera_whitebalance,
            )
        )
        if camera_neutral_override is not None:
            neutral = np.asarray(camera_neutral_override, dtype=np.float64)
            if neutral.shape != (3,) or not np.isfinite(neutral).all() or np.any(neutral <= 0):
                raise ScientificRawError(
                    ErrorCode.INVALID_PARAMETER,
                    "The camera neutral must contain three finite positive values",
                )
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
            steps.append(
                RecipeStep(
                    id="chart_tone",
                    operator="tone.chart_curve",
                    params={
                        "input_y": chart_tone_nodes[0],
                        "output_y": chart_tone_nodes[1],
                        "authorized": True,
                    },
                )
            )
        elif chart_exposure_gain is not None:
            steps.append(
                RecipeStep(
                    id="chart_tone",
                    operator="tone.exposure_gain",
                    params={
                        "gain": float(chart_exposure_gain),
                        "authorized": True,
                    },
                )
            )
        elif exposure_ev + baseline_ev != 0:
            # One step: baseline and manual exposure are the same correction on linear data.
            steps.append(
                RecipeStep(
                    id="manual_exposure",
                    operator="tone.exposure_gain",
                    params={
                        "gain": float(2.0 ** (exposure_ev + baseline_ev)),
                        "authorized": True,
                        "user_exposure": True,
                    },
                )
            )
        if look_on or tone_on:
            steps.append(
                RecipeStep(
                    id="profile_look",
                    operator="color.profile_look",
                    params={
                        "profile": profile,
                        "look_table": look_on,
                        "tone_curve": tone_on,
                        "authorized": True,
                    },
                )
            )
    elif (
        camera_neutral_override is not None
        or chart_tone_nodes is not None
        or chart_exposure_gain is not None
        or exposure_ev != 0
    ):
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT, "The chart adjustment requires a profile"
        )
    elif color_space != "xyz_d50":
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            f"color_space={color_space!r} requires a calibration profile to reach XYZ_D50",
        )

    sharpen_warnings: list[str] = []
    if sharpen_options is not None:
        floor, reason = _sharpen_noise_floor(
            frame,
            pattern,
            steps,
            profile=profile,
            manifest=manifest,
            noise_params=active_noise_params,
            noise_options=noise_options,
            catalog_snapshot=catalog_snapshot,
            mode=mode,
            target_dtype=target_dtype,
            resolution=resolution,
            input_label=input_label,
        )
        if floor is None:
            sharpen_warnings.append(f"SHARPEN_NOISE_FROM_IMAGE_ONLY: {reason}")
        steps.append(
            RecipeStep(
                id="sharpen",
                operator="detail.sharpen",
                params={
                    **sharpen_options,
                    "noise_model": None if floor is None else floor.as_dict(),
                },
            )
        )

    pre_branch_count = len(steps)

    if _resolve_options_dict(
        resample_options,
        name="resample_options",
        allowed_keys={"enabled", "mode", "value", "method"},
    ):
        assert isinstance(resample_options, dict)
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

    proxy_enabled = _resolve_options_dict(
        proxy_options,
        name="proxy_options",
        allowed_keys={
            "enabled",
            "output_path",
            "resolution_mode",
            "max_edge",
            "scale_factor",
            "method",
            "jpeg_quality",
            "embed_basic_exif",
        },
    )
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

    effective_budget = memory_budget or current_memory_budget() or MemoryBudget()
    estimated_peak = _estimate_pipeline_peak_bytes(
        frame.buffer.data.shape,
        target_dtype=target_dtype,
        demosaic_op=demosaic_op,
        use_malvar_memmap=use_malvar_memmap,
        noise_params=active_noise_params,
        has_dcp=(profile is not None),
        has_working_rgb=(profile is not None and color_space != "xyz_d50"),
        backend=backend,
        has_sharpen=sharpen_options is not None,
    )
    check_memory_budget(estimated_peak, effective_budget)

    if use_malvar_memmap:
        mmap_dir = scratch_directory or output_path.parent
        mmap_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_mmap_name = tempfile.mkstemp(
            prefix=f".{output_path.stem}_demosaic_",
            suffix=".mmap",
            dir=mmap_dir,
        )
        os.close(fd)
        mmap_temp = Path(tmp_mmap_name)
        demosaic_params["memmap_path"] = str(mmap_temp)
        for idx, step in enumerate(steps):
            if step.id == "demosaic":
                steps[idx] = step.model_copy(update={"params": dict(demosaic_params)})
                break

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
        RecipeStep(
            id=s.id,
            operator=s.operator,
            params={key: value for key, value in s.params.items() if key != "profile"},
        )
        if s.operator == "color.profile_look"
        else RecipeStep(
            id=s.id,
            operator=s.operator,
            params={key: value for key, value in s.params.items() if key != "memmap_path"},
        )
        if "memmap_path" in s.params
        else s
        if s.operator != "color.dcp_transform"
        else RecipeStep(
            id=s.id,
            operator=s.operator,
            params={
                "mode": "colorimetric",
                "target_dtype": target_dtype,
                "camera_neutral": s.params.get("camera_neutral"),
            },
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
        metadata={
            "noise_frame": frame,
            "noise_manifest": manifest,
            "noise_catalog": noise_catalog,
            "noise_chart_regions": noise_chart_regions,
            "noise_chart_capture_sha256": noise_chart_capture_sha256,
            "noise_cancellation_token": effective_cancel_token,
            "cancellation_token": effective_cancel_token,
            "memory_budget": effective_budget,
            # The demosaicing and colour kernels exist in float32 only.
            "backend": backend if target_dtype == "float32" else "cpu",
            "device": backend,
        },
    )

    proxy_diag: dict[str, Any] | None = None
    proxy_path_obj: Path | None = None
    proxy_quality_val: int | None = None
    out_buf: ImageBuffer | None = None
    succeeded = False

    def _cleanup_mmap_temp(*, force_close_output: bool) -> str | None:
        if mmap_temp is None:
            return None
        output_uses_mmap = out_buf is not None and find_memmap_root(out_buf.data) is not None
        if output_uses_mmap and not force_close_output:
            return None
        if output_uses_mmap and out_buf is not None:
            close_array_memmap(out_buf.data, target_path=mmap_temp)
        if mmap_temp.exists():
            try:
                mmap_temp.unlink()
            except OSError as exc:
                return f"Could not remove temporary demosaic memmap '{mmap_temp.name}': {exc}"
        return None

    # Note: execute() validates full recipe; compute recipe hash without non-JSON ProfileDefinition
    try:
        if not proxy_enabled:
            out_buf, report = executor.execute(recipe_for_exec, frame.buffer, ctx)
        else:
            assert proxy_options is not None
            executor.validate_and_plan(recipe_for_exec, frame.buffer, ctx)
            pre_recipe = recipe_for_exec.model_copy(
                update={"steps": tuple(steps[:pre_branch_count])}
            )
            branch_xyz_buf, pre_report = executor.execute(pre_recipe, frame.buffer, ctx)
            tail_ctx = ctx.model_copy(
                update={"applied_corrections": pre_report.applied_corrections}
            )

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
                    "proxy_steps": tuple(proxy_records),
                }
            )

        from scientific_raw.provenance.hashing import canonical_sha256, sha256_file

        clean_recipe = recipe_for_exec.model_copy(update={"steps": tuple(recipe_steps_for_hash)})
        update_fields: dict[str, Any] = {
            "recipe_sha256": canonical_sha256(clean_recipe.model_dump(mode="json")),
            "source_raw": {"file_name": Path(input_label).name, "sha256": frame.source_sha256},
            "capture": _build_capture_metadata_block(frame, capture_metadata_sources),
            "chart_calibration": chart_evidence,
            "recipe_transfer": (
                recipe_authorization.model_dump(mode="json")
                if recipe_authorization is not None
                else None
            ),
        }
        extra_warnings: list[str] = [
            check.reason
            for check in resolution.checks
            if check.id in ("catalog_color", "external_dcp_companion")
        ]
        if (
            wb_mode == "measured"
            and camera_neutral_override is None
            and manifest is not None
            and resolution.profile_source in ("dcp_only", "catalog")
        ):
            extra_warnings.append("WB_MEASURED_FROM_CAL_WITH_OTHER_COLOR_SOURCE")
        extra_warnings.extend(sharpen_warnings)
        if apply_baseline_exposure:
            extra_warnings.append(
                f"BASELINE_EXPOSURE_APPLIED_EV={baseline_ev:+.4f} ({baseline_source or 'database'})"
            )

        if collect_scientific_metrics or proxy_enabled:
            export_diag = report.steps[-1].diagnostics if report.steps else {}
            dcp_step = next(
                (s for s in report.steps if s.operator_id == "color.dcp_transform"), None
            )
            effective_neutral = (
                dcp_step.resolved_params.get("camera_neutral") if dcp_step is not None else None
            )
            if (
                effective_neutral is None
                and profile is not None
                and profile.effective_camera_neutral is not None
            ):
                effective_neutral = list(profile.effective_camera_neutral)
            is_linear = (
                color_space in ("xyz_d50", "srgb_linear", "adobe_rgb_linear", "prophoto_linear")
                and chart_tone_nodes is None
                and not (sharpen_options or {}).get("amount")
            )
            update_fields["radiometry"] = {
                "ev100": _compute_ev100(frame),
                "is_radiometrically_linear": is_linear,
                "camera_neutral_effective": effective_neutral,
                "raw_saturated_fraction": _compute_raw_saturated_fraction(frame, pattern),
                "out_of_range_below_zero_fraction": export_diag.get(
                    "out_of_range_below_zero_fraction"
                ),
                "out_of_range_above_one_fraction": export_diag.get(
                    "out_of_range_above_one_fraction"
                ),
                "channel_stats": _compute_channel_stats(out_buf, memory_budget=effective_budget),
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
                    "relative_path": os.path.relpath(proxy_path_obj, output_path.parent).replace(
                        "\\", "/"
                    ),
                    "sha256": sha256_file(proxy_path_obj) if proxy_path_obj.is_file() else None,
                    "dimensions": [p_w, p_h],
                    "scale_factor": 1.0
                    if exact_1to1
                    else (float(p_w) / float(master_w) if master_w else None),
                    "coordinate_mapping": "pixel_exact_1to1" if exact_1to1 else "scaled",
                    "color_space": "srgb",
                    "jpeg_quality": proxy_quality_val,
                    "clipped_low_fraction": proxy_diag.get("clipped_low_fraction"),
                    "clipped_high_fraction": proxy_diag.get("clipped_high_fraction"),
                }
            update_fields["artifacts"] = artifacts

        cleanup_warning = _cleanup_mmap_temp(force_close_output=not keep_output_buffer)
        if cleanup_warning is not None:
            extra_warnings.append(cleanup_warning)
        if extra_warnings:
            update_fields["warnings"] = (*report.warnings, *extra_warnings)
        report = report.model_copy(update=update_fields)
        succeeded = True
        return out_buf, report, resolution
    finally:
        if not succeeded:
            cleanup_warning = _cleanup_mmap_temp(force_close_output=True)
            if cleanup_warning is not None:
                warnings.warn(cleanup_warning, RuntimeWarning, stacklevel=2)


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
    cancellation_token: Any | None = None,
    encoding: str = "float32",
    mode: Literal["strict", "standard"] = "strict",
    wb_mode: Literal["evaluator", "measured", "camera"] = "evaluator",
    apply_hue_sat_map: bool = True,
    apply_look_table: bool = False,
    apply_tone_curve: bool = False,
    apply_baseline_exposure: bool = False,
    exposure_ev: float = 0.0,
    sharpen_options: dict[str, Any] | None = None,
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
    keep_output_buffer: bool = True,
    memory_budget: MemoryBudget | None = None,
    resolved_recipe: Any | None = None,
    verify_inspection: bool = True,
) -> tuple[ImageBuffer, ProcessingReport, CalibrationResolution]:
    """Decode a real RAW file and execute the full H07 pipeline."""
    effective_cancel_token = cancellation_token or noise_cancellation_token
    if effective_cancel_token is not None and hasattr(effective_cancel_token, "check"):
        effective_cancel_token.check()
    require_export_backend(backend)
    ensure_outputs_preserve_sources(
        (output_path, _proxy_output_path(proxy_options)), (raw_path, manifest_path, profile_path)
    )
    inspected_here = inspection is None
    insp = inspection if inspection is not None else inspect_raw_service(raw_path)
    if insp.cfa_pattern_visible is None:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Unsupported RAW layout {insp.layout.value} for H07 Bayer pipeline",
        )
    active_recipe_bundle = resolved_recipe
    if (
        active_recipe_bundle is None
        and manifest_path is not None
        and manifest_path.suffix.lower() == ".recipe"
    ):
        from scientific_raw.provenance.develop_recipe import load_recipe_payload

        active_recipe_bundle = load_recipe_payload(manifest_path)
    camera_baseline = None
    if apply_baseline_exposure:
        snapshot = (
            active_recipe_bundle.recipe.catalog_snapshot
            if active_recipe_bundle is not None
            else None
        )
        camera_baseline = camera_baseline_exposure(
            raw_path, insp.camera_make, insp.camera_model, snapshot
        )
    frame = RawPyDecoder().decode(
        raw_path,
        report=insp,
        verify_hash=(verify_inspection and not inspected_here),
    )
    return develop_frame_service(
        frame,
        insp.cfa_pattern_visible,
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
        cancellation_token=effective_cancel_token,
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
        sharpen_options=sharpen_options,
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
        keep_output_buffer=keep_output_buffer,
        memory_budget=memory_budget,
        resolved_recipe=active_recipe_bundle,
    )
