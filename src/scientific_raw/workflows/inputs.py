"""Which calibration, recipe, color source and white balance apply."""

from __future__ import annotations

import math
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
    ProfileDefinition,
)
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import SensorMetadata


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
