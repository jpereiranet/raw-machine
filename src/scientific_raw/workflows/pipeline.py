"""Application service layer for inspect, validate, and develop workflows (H07)."""

from __future__ import annotations

from pathlib import Path
import hashlib
import json
import stat
from typing import Any, Literal


import numpy as np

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
from scientific_raw.decoders import RawInspectionReport, RawPyDecoder
from scientific_raw.decoders.cfa import classify_bayer_pattern
from scientific_raw.export import ExportJpegOperator, ExportTiffOperator
from scientific_raw.noise.nlm_operator import CfaNlmOperator
from scientific_raw.optics.lca_operator import LcaCfaOperator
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
    register_all_demosaicing(registry)
    registry.register(PixelShiftOperator())
    registry.register(DcpTransformOperator())
    registry.register(XyzToWorkingRgbOperator())
    registry.register(ExposureGainOperator())
    registry.register(ChartToneCurveOperator())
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


def _resolve_profile_inputs(
    manifest_path: Path | None,
    profile_path: Path | None,
    *,
    sensor: SensorMetadata | None = None,
    mode: Literal["strict", "standard"] = "strict",
) -> tuple[dict[str, Any] | None, str | None, ProfileDefinition | None, CalibrationResolution]:
    manifest: dict[str, Any] | None = None
    manifest_sha: str | None = None
    ext_bytes: bytes | None = None

    if profile_path is not None:
        if not profile_path.is_file():
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"DCP profile file does not exist: {profile_path}",
            )
        ext_bytes = profile_path.read_bytes()

    if manifest_path is not None:
        if manifest_path.suffix.lower() == ".recipe":
            from scientific_raw.provenance.develop_recipe import read_recipe

            _, manifest_bytes, recipe_dcp = read_recipe(manifest_path)
            if ext_bytes is not None and recipe_dcp is not None and ext_bytes != recipe_dcp:
                raise ScientificRawError(ErrorCode.PROFILE_HASH_MISMATCH, "DCP externo distinto al de la receta")
            ext_bytes = recipe_dcp if recipe_dcp is not None else ext_bytes
            manifest, manifest_sha = load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
        else:
            manifest, manifest_sha = load_manifest_json(manifest_path)
        profile = ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=ext_bytes)
    elif ext_bytes is not None:
        profile = BinaryDcpAdapter.to_profile_definition(ext_bytes)
    else:
        profile = None

    resolution = resolve_calibration(
        manifest,
        manifest_sha,
        profile=profile,
        sensor=sensor,
        mode=mode,
    )
    return manifest, manifest_sha, profile, resolution


def resolve_recipe_profile_inputs(
    recipe_path: Path,
    *,
    sensor: SensorMetadata | None = None,
    mode: Literal["strict", "standard"] = "strict",
) -> tuple[dict[str, Any], str, ProfileDefinition, CalibrationResolution, str]:
    """Resolve verified recipe resources in memory without applying its settings.

    The returned recipe hash and original manifest hash allow callers to bind a
    separate transfer authorization to the exact resources that were verified.
    """
    from scientific_raw.provenance.develop_recipe import read_recipe

    recipe, manifest_bytes, dcp_bytes = read_recipe(recipe_path)
    manifest, manifest_sha = load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
    profile = ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=dcp_bytes)
    resolution = resolve_calibration(manifest, manifest_sha, profile=profile, sensor=sensor, mode=mode)
    return manifest, manifest_sha, profile, resolution, recipe.payload_sha256


def resolve_authorized_recipe_inputs(
    recipe_path: Path,
    target_capture_sha256: str,
    authorization: Any,
    *,
    sensor: SensorMetadata | None = None,
    mode: Literal["strict", "standard"] = "strict",
) -> tuple[dict[str, Any], str, ProfileDefinition, CalibrationResolution, str]:
    """Verify recipe resources and authorize them for one specific capture.

    This does not apply the recipe's processing parameters. Callers must still
    validate and restore them before using the returned profile for processing.
    """
    resolved = resolve_recipe_profile_inputs(recipe_path, sensor=sensor, mode=mode)
    manifest, manifest_sha, _profile, _resolution, recipe_sha = resolved
    # Even for the source capture, an authorization supplied for a different
    # recipe must not be silently accepted by this recipe-specific entry point.
    from scientific_raw.provenance.develop_recipe import RecipeCaptureAuthorization

    source = manifest.get("source_capture")
    source_sha = source.get("sha256") if isinstance(source, dict) else None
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
        manifest_path, profile_path, sensor=sensor, mode=mode
    )
    if raw_path is not None:
        if recipe_authorization is not None:
            if manifest_path is None:
                raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Falta la receta autorizada")
            resolve_authorized_recipe_inputs(manifest_path, insp.file_sha256, recipe_authorization,
                                             sensor=sensor, mode=mode)
        else:
            require_manifest_capture(manifest, insp.file_sha256)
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


def develop_frame_service(
    frame: RawFrame,
    visible_pattern: str | tuple[tuple[str, str], tuple[str, str]],
    *,
    output_path: Path,
    scratch_directory: Path | None = None,
    manifest_path: Path | None = None,
    profile_path: Path | None = None,
    recipe_authorization: Any | None = None,
    demosaicing: str = "malvar2004",
    demosaicing_params: dict[str, Any] | None = None,
    lca_enabled: bool = False,
    lca_options: dict[str, Any] | None = None,
    noise_options: dict[str, Any] | None = None,
    noise_chart_regions: tuple[Any, ...] | None = None,
    noise_chart_capture_sha256: str | None = None,
    noise_cancellation_token: Any | None = None,
    encoding: str = "float32",
    mode: Literal["strict", "standard"] = "strict",
    target_dtype: Literal["float64", "float32"] = "float64",
    wb_mode: Literal["evaluator", "measured", "camera"] = "evaluator",
    exposure_ev: float = 0.0,
    exposure_authorized: bool = False,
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
) -> tuple[ImageBuffer, ProcessingReport, CalibrationResolution]:
    """Run the full H07 scientific pipeline on a RawFrame and export TIFF."""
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
        manifest_path, profile_path, sensor=frame.sensor, mode=mode
    )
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
        require_manifest_capture(manifest, frame.source_sha256)
    if chart_tone_nodes is not None and chart_exposure_gain is not None:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "No se puede combinar curva tonal y ganancia escalar de carta",
        )
    if not np.isfinite(exposure_ev) or not -4.0 <= exposure_ev <= 4.0:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Exposición fuera de rango")
    if exposure_ev != 0 and (chart_tone_nodes is not None or chart_exposure_gain is not None):
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "La exposición no se puede combinar con el ajuste tonal de carta")
    if exposure_ev != 0 and not exposure_authorized:
        raise ScientificRawError(ErrorCode.CORRECTION_NOT_AUTHORIZED, "La exposición requiere autorización explícita")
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
    if noise_options is not None:
        noise_params = dict(noise_options)
        enabled = noise_params.pop("enabled", False)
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
            steps.insert(-1, RecipeStep(id="noise", operator="noise.cfa_nlm", version="1.0.0", params=noise_params))
    if lca_enabled:
        options = dict(lca_options or {})
        if "visible_pattern" in options:
            raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "La fase CFA se obtiene de la captura")
        options.setdefault("mode", "auto")
        steps.insert(-1, RecipeStep(
            id="lca", operator="optics.lca_cfa", version="2.0.0",
            params={"visible_pattern": pattern, **options},
        ))
    elif lca_options is not None:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "lca_options requiere lca_enabled=True")

    if profile is not None:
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
        elif exposure_ev != 0:
            steps.append(RecipeStep(id="manual_exposure", operator="tone.exposure_gain", params={
                "gain": float(2.0 ** exposure_ev), "authorized": True,
            }))

        if color_space != "xyz_d50":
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
    elif camera_neutral_override is not None or chart_tone_nodes is not None or chart_exposure_gain is not None or exposure_ev != 0:
        raise ScientificRawError(ErrorCode.MISSING_CALIBRATION_CONTEXT, "El ajuste de carta requiere un perfil")
    elif color_space != "xyz_d50":
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            f"color_space={color_space!r} requires a calibration profile to reach XYZ_D50",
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

    executor = RecipeExecutor(build_default_registry())
    ctx = ProcessingContext(
        mode="strict" if mode != "standard" else "standard",
        reference_dtype=target_dtype,
        calibration=CalibrationContext(
            profile_source=resolution.profile_source,  # type: ignore[arg-type]
            manifest_sha256=resolution.manifest_sha256,
            profile_sha256=profile.profile_sha256 if profile else None,
            authorized_corrections=resolution.authorized_corrections,
        ),
        metadata={"noise_frame": frame, "noise_manifest": manifest,
                  "noise_chart_regions": noise_chart_regions,
                  "noise_chart_capture_sha256": noise_chart_capture_sha256,
                  "noise_cancellation_token": noise_cancellation_token},
    )

    # Note: execute() validates full recipe; compute recipe hash without non-JSON ProfileDefinition
    try:
        out_buf, report = executor.execute(recipe_for_exec, frame.buffer, ctx)
    finally:
        if mmap_temp is not None:
            try:
                if mmap_temp.exists():
                    mmap_temp.unlink()
            except OSError:
                pass
    from scientific_raw.provenance.hashing import canonical_sha256

    clean_recipe = recipe_for_exec.model_copy(update={"steps": tuple(recipe_steps_for_hash)})
    report = report.model_copy(
        update={"recipe_sha256": canonical_sha256(clean_recipe.model_dump(mode="json")),
                "chart_calibration": chart_evidence,
                "recipe_transfer": recipe_authorization.model_dump(mode="json") if recipe_authorization is not None else None}
    )
    return out_buf, report, resolution


def develop_raw_service(
    raw_path: Path,
    *,
    output_path: Path,
    scratch_directory: Path | None = None,
    manifest_path: Path | None = None,
    profile_path: Path | None = None,
    recipe_authorization: Any | None = None,
    demosaicing: str = "malvar2004",
    demosaicing_params: dict[str, Any] | None = None,
    lca_enabled: bool = False,
    lca_options: dict[str, Any] | None = None,
    noise_options: dict[str, Any] | None = None,
    noise_chart_regions: tuple[Any, ...] | None = None,
    noise_chart_capture_sha256: str | None = None,
    noise_cancellation_token: Any | None = None,
    encoding: str = "float32",
    mode: Literal["strict", "standard"] = "strict",
    wb_mode: Literal["evaluator", "measured", "camera"] = "evaluator",
    exposure_ev: float = 0.0,
    exposure_authorized: bool = False,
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
) -> tuple[ImageBuffer, ProcessingReport, CalibrationResolution]:
    """Decode a real RAW file and execute the full H07 pipeline."""
    insp = inspect_raw_service(raw_path)
    if insp.cfa_pattern_string not in BAYER_PATTERNS and insp.cfa_pattern_visible is None:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Unsupported RAW layout {insp.layout.value} for H07 Bayer pipeline",
        )
    frame = RawPyDecoder().decode(raw_path)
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
        recipe_authorization=recipe_authorization,
        demosaicing=demosaicing,
        demosaicing_params=demosaicing_params,
        lca_enabled=lca_enabled,
        lca_options=lca_options,
        noise_options=noise_options,
        noise_chart_regions=noise_chart_regions,
        noise_chart_capture_sha256=noise_chart_capture_sha256,
        noise_cancellation_token=noise_cancellation_token,
        encoding=encoding,
        mode=mode,
        target_dtype=target_dtype,
        wb_mode=wb_mode,
        exposure_ev=exposure_ev,
        exposure_authorized=exposure_authorized,
        camera_neutral_override=camera_neutral_override,
        chart_tone_nodes=chart_tone_nodes,
        chart_exposure_gain=chart_exposure_gain,
        chart_evidence=chart_evidence,
        color_space=color_space,
        output_format=output_format,
        jpeg_quality=jpeg_quality,
        camera_whitebalance=insp.camera_whitebalance,
        input_label=raw_path.name,
    )
