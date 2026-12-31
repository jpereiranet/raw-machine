"""Decoupled batch processing auditor and runner (no Qt or HTTP dependencies)."""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Condition, Lock
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from scientific_raw.batch.schemas import (
    BatchAuditItem,
    BatchAuditReport,
    BatchInputSpec,
    BatchJobSpec,
    BatchManifest,
    BatchManifestEntry,
    BatchProgressSnapshot,
)
from scientific_raw.calibration import (
    load_manifest_json,
    resolve_calibration,
)
from scientific_raw.calibration.capture_audit import audit_camera, audit_capture
from scientific_raw.color.profile import ProfileDefinition
from scientific_raw.color.rendering import active_layers
from scientific_raw.core.atomic_io import atomic_write_text
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.framing import capture_framing
from scientific_raw.core.metadata import SensorMetadata
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.execution.device import compute_device
from scientific_raw.execution.memory_budget import MemoryBudget
from scientific_raw.execution.parallel import limit_tile_threads, tile_threads
from scientific_raw.optics.lens_catalog import lens_request
from scientific_raw.optics.lens_manual import manual_values
from scientific_raw.optics.selection import applied_lens_components
from scientific_raw.provenance.develop_recipe import (
    DevelopRecipe,
    LoadedRecipe,
    RecipeCaptureAuthorization,
    read_recipe,
    recipe_binding,
    recipe_crop_decision,
    recipe_profile,
    upgrade_recipe_parameters,
)
from scientific_raw.provenance.recipe_adjustments import validate_recipe_adjustments
from scientific_raw.workflows.pipeline import (
    develop_raw_service,
    inspect_raw_service,
    require_export_backend,
)


class _StrictRecipeParams(BaseModel):
    """UI-independent validation mirror of DevelopParameters saved inside .recipe."""

    model_config = ConfigDict(extra="forbid", strict=True)

    @model_validator(mode="before")
    @classmethod
    def _drop_retired(cls, data: Any) -> Any:
        return upgrade_recipe_parameters(data) if isinstance(data, dict) else data

    mode: Literal["strict", "standard"]
    wb_mode: Literal["evaluator", "measured", "camera"]
    apply_hue_sat_map: bool
    color_source: Literal["auto", "cal", "dcp", "catalog"] = "auto"
    apply_look_table: bool
    apply_tone_curve: bool
    apply_baseline_exposure: bool = False
    demosaicing: Literal[
        "superpixel",
        "bilinear",
        "malvar2004",
        "menon2007",
        "mlri",
        "dlmmse2005",
        "ari",
        "dcb",
        "ahd",
        "vng4",
    ]
    demosaicing_params: dict[str, Any] = Field(default_factory=dict)
    denoise_radius: int = Field(ge=0, le=18)
    denoise_strength: float = Field(ge=0.0, le=1.0)
    denoise_h: float = Field(ge=0.1, le=4.0)
    denoise_patch_size: int = Field(ge=1, le=31)
    denoise_source: Literal["AUTO", "MANIFEST", "MANUAL", "EXTERNAL"]
    denoise_catalog: bool = False
    denoise_sigma_r: float = Field(ge=0.0, le=1.0)
    denoise_sigma_g1: float = Field(ge=0.0, le=1.0)
    denoise_sigma_g2: float = Field(ge=0.0, le=1.0)
    denoise_sigma_b: float = Field(ge=0.0, le=1.0)
    denoise_signal_min: float = Field(ge=0.0, le=16.0)
    denoise_signal_max: float = Field(ge=0.0, le=16.0)
    lca_enabled: bool
    lca_domain: Literal["cfa"]
    lca_method: Literal["auto", "manual"] = "auto"
    lca_red_1: float = 0.0
    lca_red_3: float = 0.0
    lca_red_5: float = 0.0
    lca_blue_1: float = 0.0
    lca_blue_3: float = 0.0
    lca_blue_5: float = 0.0
    lens_enabled: bool = False
    tca_source: Literal["lens_source", "auto", "cal", "catalog"] = "lens_source"
    aberration_apply: bool = True
    distortion_apply: bool = True
    lens_source: Literal["auto", "cal", "catalog", "manual"] = "auto"
    lens_k1: float = 0.0
    lens_k2: float = 0.0
    lens_k3: float = 0.0
    lens_p1: float = 0.0
    lens_p2: float = 0.0
    lens_center_x: float = 0.0
    lens_center_y: float = 0.0
    lens_scale: float = 1.0
    lens_vig_1: float = 0.0
    lens_vig_2: float = 0.0
    lens_id: str = ""
    lens_distortion: bool = True
    lens_tca: bool = True
    lens_vignetting: bool = True
    exposure_ev: float = Field(ge=-4.0, le=4.0)
    rotate_quarter_turns: int = Field(default=0, ge=0, le=3)
    crop_enabled: bool = False
    crop_left: float = Field(default=0.0, ge=0.0, lt=1.0)
    crop_top: float = Field(default=0.0, ge=0.0, lt=1.0)
    crop_width: float = Field(default=1.0, gt=0.0, le=1.0)
    crop_height: float = Field(default=1.0, gt=0.0, le=1.0)
    sharpen_amount: float = Field(default=0.0, ge=0.0, le=1.0)
    sharpen_method: Literal["multiscale"] = "multiscale"
    sharpen_radius: float = Field(default=1.0, ge=0.5, le=2.0)
    sharpen_noise_threshold: float = Field(default=2.0, ge=0.0, le=5.0)
    sharpen_halo_limit: float = Field(default=0.8, ge=0.0, le=1.0)
    target_dtype: Literal["float64", "float32"]
    output_format: Literal["tiff", "jpeg"]
    color_space: Literal[
        "xyz_d50",
        "srgb_linear",
        "srgb",
        "adobe_rgb_linear",
        "adobe_rgb",
        "prophoto_linear",
        "prophoto",
    ]
    encoding: Literal["float32", "uint16", "uint8"]
    jpeg_quality: int = Field(ge=1, le=100)
    export_report_json: bool


@dataclass(frozen=True, slots=True)
class ResolvedBatchRecipe:
    """Validated recipe, manifest, profile, and resolved output settings."""

    recipe: DevelopRecipe
    manifest: dict[str, Any] | None  # None: recipe made without a CAL
    manifest_sha256: str | None
    profile: ProfileDefinition
    source_capture_sha256: str
    recipe_camera_make: str | None
    recipe_camera_model: str | None
    parameters: dict[str, Any]
    resolved_output: dict[str, Any]
    noise_options: dict[str, Any] | None
    chart_neutral: tuple[float, float, float] | None
    chart_tone_nodes: tuple[tuple[float, ...], tuple[float, ...]] | None
    chart_exposure_gain: float | None
    chart_evidence: dict[str, Any] | None
    dcp_bytes: bytes | None = None
    loaded_recipe: LoadedRecipe | None = None


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    text = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    atomic_write_text(path, text)


def _batch_device(spec: BatchJobSpec) -> str:
    """The device a job asks for; "auto" is the preference of this machine."""
    requested = spec.execution.backend
    return compute_device() if requested == "auto" else requested


def _noise_options_from_recipe_params(p: dict[str, Any]) -> dict[str, Any] | None:
    if p["mode"] != "standard":
        return None
    if p["denoise_radius"] % 2 != 0:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "denoise_radius must be a non-negative even integer",
        )
    if p["denoise_patch_size"] % 2 != 1:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "denoise_patch_size must be an odd integer",
        )
    if p["target_dtype"] != "float64" and p["denoise_strength"] > 0:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "CFA-NLM requires target_dtype='float64'",
        )
    opts: dict[str, Any] = {
        "enabled": True,
        "authorized": True,
        "source": p["denoise_source"],
        "strength": float(p["denoise_strength"]),
        "search_radius_raw": int(p["denoise_radius"]),
        "h": float(p["denoise_h"]),
        "patch_size_raw": int(p["denoise_patch_size"]),
    }
    if p.get("denoise_catalog") or p["denoise_source"] == "EXTERNAL":
        opts["catalog"] = True
    elif p["denoise_source"] == "AUTO":
        opts["catalog"] = "downloaded"
    if p["denoise_source"] == "MANUAL":
        if not (0.0 <= p["denoise_signal_min"] < p["denoise_signal_max"] <= 16.0):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "Manual noise signal range must be increasing in [0, 16]",
            )
        sigmas = (
            p["denoise_sigma_r"],
            p["denoise_sigma_g1"],
            p["denoise_sigma_g2"],
            p["denoise_sigma_b"],
        )
        opts["manual_model"] = {
            "model_type": "gaussian_constant",
            "channels": {
                plane: {
                    "variance": float(sigma) ** 2,
                    "usable_range": [
                        float(p["denoise_signal_min"]),
                        float(p["denoise_signal_max"]),
                    ],
                }
                for plane, sigma in zip(("R", "G1", "G2", "B"), sigmas, strict=True)
            },
        }
    return opts


def _sharpen_options(p: dict[str, Any]) -> dict[str, Any] | None:
    if p["mode"] != "standard" or p["sharpen_amount"] == 0:
        return None
    return {
        "amount": p["sharpen_amount"],
        "method": p["sharpen_method"],
        "radius": p["sharpen_radius"],
        "noise_threshold": p["sharpen_noise_threshold"],
        "halo_limit": p["sharpen_halo_limit"],
        "authorized": True,
    }


def load_and_validate_batch_recipe(spec: BatchJobSpec) -> ResolvedBatchRecipe:
    """Read, verify, and resolve a .recipe together with BatchOutputSpec overrides."""
    try:
        recipe, manifest_bytes, dcp_bytes = read_recipe(spec.recipe_path)
    except (OSError, ValueError, TypeError) as exc:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Invalid or unreadable recipe {spec.recipe_path}: {exc}",
        ) from exc

    try:
        validated_params = _StrictRecipeParams.model_validate(recipe.parameters).model_dump()
    except Exception as exc:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Recipe parameters are incomplete or invalid: {exc}",
        ) from exc

    if {"visible_pattern", "target_dtype", "memmap_path"} & set(
        validated_params["demosaicing_params"]
    ):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "Recipe demosaicing_params contains reserved keys",
        )

    manifest, manifest_sha = (
        load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
        if manifest_bytes is not None
        else (None, None)
    )
    binding = recipe_binding(recipe, manifest)
    source_sha = binding.get("sha256")
    if not isinstance(source_sha, str) or not source_sha:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "Recipe CAL manifest does not identify source_capture.sha256",
        )

    try:
        validate_recipe_adjustments(
            recipe.chart_adjustments,
            source_sha256=source_sha,
            manifest_sha256=manifest_sha,
        )
    except ValueError as exc:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, str(exc)) from exc

    profile = recipe_profile(
        manifest, dcp_bytes, validated_params["color_source"], recipe.catalog_snapshot
    )
    p = validated_params
    for key in ("wb_evidence", "tone_evidence"):
        evidence = recipe.chart_adjustments[key]
        if evidence is not None and evidence.get("profile_sha256") != profile.profile_sha256:
            raise ScientificRawError(
                ErrorCode.PROFILE_HASH_MISMATCH,
                f"Recipe chart {key} does not match profile SHA-256",
            )
    tone_ev = recipe.chart_adjustments["tone_evidence"]
    if tone_ev is not None and "wb_mode" in tone_ev:
        if (
            tone_ev["wb_mode"] != p["wb_mode"]
            or tone_ev.get("camera_neutral_override") != recipe.chart_adjustments["neutral"]
        ):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "Recipe tonal adjustment does not match recipe white balance",
            )

    if p["exposure_ev"] != 0 and (
        recipe.chart_adjustments["tone_nodes"] is not None
        or recipe.chart_adjustments["exposure_gain"] is not None
    ):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "Manual exposure cannot be combined with chart tonal adjustment",
        )
    if p["mode"] != "standard" and any(
        recipe.chart_adjustments.get(k) is not None
        for k in ("neutral", "tone_nodes", "exposure_gain")
    ):
        raise ScientificRawError(
            ErrorCode.CORRECTION_NOT_AUTHORIZED,
            "Chart adjustments require mode='standard'",
        )
    if _lca_active(p) and p["demosaicing"] not in ("bilinear", "malvar2004"):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            "LCA requires 'bilinear' or 'malvar2004' demosaicing",
        )
    look_on, tone_on = active_layers(profile, p["apply_look_table"], p["apply_tone_curve"])
    if (look_on or tone_on or p["apply_baseline_exposure"]) and p["mode"] != "standard":
        raise ScientificRawError(
            ErrorCode.CORRECTION_NOT_AUTHORIZED,
            "BaselineExposure, LookTable and ToneCurve require mode='standard'",
        )

    noise_opts = _noise_options_from_recipe_params(p)

    # Resolve output overrides against recipe defaults
    eff_format = spec.output.format or p["output_format"]
    eff_color_space = spec.output.color_space or p["color_space"]
    if eff_format == "jpeg":
        if eff_color_space == "xyz_d50":
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "JPEG output requires an RGB color space, not 'xyz_d50'",
            )
        if spec.proxy.enabled:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                "Proxy JPEG generation requires a TIFF master (output.format='tiff')",
            )
        eff_encoding = spec.output.encoding or "uint8"
        if eff_encoding != "uint8":
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                f"JPEG output requires encoding='uint8', got {eff_encoding!r}",
            )
    else:
        raw_enc = spec.output.encoding or p["encoding"]
        eff_encoding = raw_enc if raw_enc in ("float32", "uint16") else "float32"

    eff_quality = (
        int(spec.output.jpeg_quality)
        if spec.output.jpeg_quality is not None
        else int(p["jpeg_quality"])
    )

    adj = recipe.chart_adjustments
    neutral = tuple(float(v) for v in adj["neutral"]) if adj["neutral"] is not None else None
    nodes = (
        tuple(tuple(float(x) for x in row) for row in adj["tone_nodes"])
        if adj["tone_nodes"] is not None
        else None
    )
    gain = float(adj["exposure_gain"]) if adj["exposure_gain"] is not None else None
    chart_ev_raw = {"wb": adj["wb_evidence"], "tone": adj["tone_evidence"]}
    chart_ev = chart_ev_raw if any(chart_ev_raw.values()) else None

    return ResolvedBatchRecipe(
        recipe=recipe,
        manifest=manifest,
        manifest_sha256=manifest_sha,
        profile=profile,
        source_capture_sha256=source_sha,
        recipe_camera_make=binding.get("manufacturer"),
        recipe_camera_model=binding.get("model"),
        parameters=p,
        resolved_output={
            "format": eff_format,
            "color_space": eff_color_space,
            "encoding": eff_encoding,
            "jpeg_quality": eff_quality,
        },
        noise_options=noise_opts,
        chart_neutral=neutral,  # type: ignore[arg-type]
        chart_tone_nodes=nodes,
        chart_exposure_gain=gain,
        chart_evidence=chart_ev,
        dcp_bytes=dcp_bytes,
        loaded_recipe=LoadedRecipe(
            recipe=recipe,
            manifest_bytes=manifest_bytes,
            manifest=manifest,
            manifest_sha256=manifest_sha,
            dcp_bytes=dcp_bytes,
        ),
    )


def discover_raw_files(input_spec: BatchInputSpec) -> list[Path]:
    """Deterministically discover RAW files in input_spec.directory."""
    root = input_spec.directory
    if not root.is_dir():
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Batch input directory does not exist: {root}",
        )
    exts = set(input_spec.extensions)
    candidates = root.rglob("*") if input_spec.recursive else root.iterdir()
    files = [p for p in candidates if p.is_file() and p.suffix.lower() in exts]
    files.sort(
        key=lambda p: (
            p.relative_to(root).as_posix().lower(),
            p.relative_to(root).as_posix(),
        )
    )
    return files


def _classify_item(
    raw_path: Path,
    *,
    input_root: Path,
    resolved: ResolvedBatchRecipe,
    spec: BatchJobSpec,
    inspection: RawInspectionReport | None = None,
    inspect_error: str | None = None,
) -> tuple[BatchAuditItem, RawInspectionReport | None]:
    rel = raw_path.relative_to(input_root).as_posix()
    if inspect_error is not None or inspection is None:
        return (
            BatchAuditItem(
                source_raw=str(raw_path),
                relative_path=rel,
                audit_status="error",
                decision="abort" if spec.policy.on_mismatch == "abort" else "skip",
                reasons=(inspect_error or "INSPECTION_FAILED",),
            ),
            None,
        )

    audit = (
        audit_capture(resolved.manifest, inspection)
        if resolved.manifest is not None
        else audit_camera(resolved.recipe.source_capture, inspection)
    )
    checks_by_field = {c["field"]: c["status"] for c in audit["checks"]}
    camera_match = (
        checks_by_field.get("camera_make") == "match"
        and checks_by_field.get("camera_model") == "match"
    )
    is_source = inspection.file_sha256 == resolved.source_capture_sha256

    sensor = SensorMetadata(
        camera_make=inspection.camera_make,
        camera_model=inspection.camera_model,
        camera_model_exif=inspection.camera_model_exif,
        cfa_pattern=inspection.cfa_pattern_string,
        black_level_per_plane=inspection.black_level_per_plane,
        white_level_per_plane=inspection.white_level_per_plane,
    )
    without_cal = resolved.manifest is None
    own_color = resolved.parameters["color_source"] in ("auto", "cal")
    cal_res = resolve_calibration(
        resolved.manifest if own_color else None,
        resolved.manifest_sha256 if own_color else None,
        profile=resolved.profile,
        sensor=sensor,
        mode=resolved.parameters["mode"],
    )

    reasons: list[str] = []
    decision: Literal["process", "skip", "abort", "requires_authorization"] = "process"
    eff_denoise: str | None = (
        resolved.parameters["denoise_source"] if resolved.noise_options else None
    )

    if without_cal and not camera_match:
        # Without a CAL the camera model is the only binding left: no policy overrides it.
        reasons.append("CAMERA_MISMATCH")
        decision = "abort" if spec.policy.on_mismatch == "abort" else "skip"
    elif resolved.parameters["mode"] == "strict" and cal_res.binding_status == "incompatible":
        reasons.append("CALIBRATION_INCOMPATIBLE_STRICT")
        decision = "abort" if spec.policy.on_mismatch == "abort" else "skip"
    elif not is_source:
        if not spec.policy.accept_capture_deviations:
            reasons.append("REQUIRES_CAPTURE_TRANSFER_AUTHORIZATION")
            if spec.policy.on_mismatch == "abort":
                decision = "abort"
            else:
                decision = "requires_authorization"
        elif without_cal:
            reasons.append("CAPTURE_CONDITIONS_UNVERIFIED_NO_CAL")
        else:
            if spec.policy.on_mismatch == "authorize_same_camera":
                if not camera_match:
                    reasons.append("CAMERA_MISMATCH")
                    decision = "skip"
                elif audit["status"] != "match":
                    reasons.append("ACQUISITION_DEVIATION_AUTHORIZED_SAME_CAMERA")
            elif spec.policy.on_mismatch == "skip":
                if audit["status"] != "match":
                    reasons.append("CAPTURE_AUDIT_NOT_MATCH")
                    decision = "skip"
            elif spec.policy.on_mismatch == "abort":
                if audit["status"] != "match":
                    reasons.append("CAPTURE_AUDIT_NOT_MATCH")
                    decision = "abort"

    if (
        decision == "process"
        and not is_source
        and resolved.noise_options is not None
        and resolved.parameters["denoise_source"] == "MANIFEST"
    ):
        if spec.policy.manifest_noise_policy == "reject":
            reasons.append("MANIFEST_NOISE_BOUND_TO_SOURCE_CAPTURE")
            eff_denoise = "rejected"
            decision = "abort" if spec.policy.on_mismatch == "abort" else "skip"
        elif spec.policy.manifest_noise_policy == "fallback_auto":
            reasons.append("MANIFEST_NOISE_FALLBACK_AUTO")
            eff_denoise = "AUTO"
        elif spec.policy.manifest_noise_policy == "disable":
            reasons.append("MANIFEST_NOISE_DISABLED")
            eff_denoise = "disabled"

    crop_applied: bool | None = None
    if resolved.parameters["crop_enabled"]:
        crop_applied, crop_reason = recipe_crop_decision(
            resolved.recipe,
            inspection.file_sha256,
            getattr(inspection.geometry, "visible_size", None),
            other_captures=spec.policy.apply_crop_to_other_captures,
        )
        if crop_reason is not None:
            reasons.append(crop_reason)

    return (
        BatchAuditItem(
            source_raw=str(raw_path),
            relative_path=rel,
            capture_sha256=inspection.file_sha256,
            camera_make=inspection.camera_make,
            camera_model=inspection.camera_model,
            is_source_capture=is_source,
            camera_match=camera_match,
            audit_status=audit["status"],
            decision=decision,
            reasons=tuple(reasons),
            effective_denoise_source=eff_denoise,
            checks=tuple(audit["checks"]),
            crop_applied=crop_applied,
        ),
        inspection,
    )


def _file_stat_key(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (int(st.st_size), int(st.st_mtime_ns))


def audit_batch(spec: BatchJobSpec) -> BatchAuditReport:
    """Validate recipe, scan directory, and classify every RAW without decoding pixels."""
    resolved = load_and_validate_batch_recipe(spec)
    files = discover_raw_files(spec.input)
    items: list[BatchAuditItem] = []
    audited_inspections: dict[str, tuple[tuple[int, int] | None, RawInspectionReport]] = {}

    for raw_path in files:
        try:
            insp = inspect_raw_service(raw_path)
            item, _ = _classify_item(
                raw_path,
                input_root=spec.input.directory,
                resolved=resolved,
                spec=spec,
                inspection=insp,
            )
            audited_inspections[_target_key(raw_path)] = (_file_stat_key(raw_path), insp)
            item = item.model_copy(
                update={"capture_orientation": capture_framing(insp).orientation}
            )
        except Exception as exc:
            err_msg = (
                str(exc)
                if isinstance(exc, ScientificRawError) and str(exc)
                else (f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__)
            )
            item, _ = _classify_item(
                raw_path,
                input_root=spec.input.directory,
                resolved=resolved,
                spec=spec,
                inspect_error=err_msg,
            )
        items.append(item)

    process_count = sum(1 for i in items if i.decision == "process")
    skip_count = sum(1 for i in items if i.decision == "skip")
    abort_count = sum(1 for i in items if i.decision == "abort")
    req_auth_count = sum(1 for i in items if i.decision == "requires_authorization")
    error_count = sum(1 for i in items if i.audit_status == "error")

    warnings: list[str] = []
    if (
        resolved.noise_options is not None
        and resolved.parameters["denoise_source"] == "MANIFEST"
        and any(not i.is_source_capture for i in items)
    ):
        warnings.append(
            f"Recipe uses denoise_source='MANIFEST'; policy={spec.policy.manifest_noise_policy}"
        )
    if req_auth_count > 0:
        warnings.append(
            f"{req_auth_count} capture(s) differ from source_capture and require "
            "accept_capture_deviations=True"
        )
    if resolved.chart_evidence is not None and any(
        "reference_sha256" in ev and ev["reference_sha256"] != resolved.manifest_sha256
        for ev in resolved.chart_evidence.values()
        if isinstance(ev, dict)
    ):
        warnings.append(
            "Recipe chart evidence used an external CGATS reference not embedded in CAL"
        )

    renamed_count = len(_renamed_outputs(files, spec))
    if renamed_count:
        warnings.append(
            f"{renamed_count} capture(s) share a file name with another one; "
            "their outputs add the source extension"
        )

    omitted = sum(1 for i in items if i.crop_applied is False)
    if omitted:
        warnings.append(
            f"The crop of the recipe is left out of {omitted} capture(s): it was drawn on another "
            "image (see apply_crop_to_other_captures and each file's reasons)"
        )

    orientations = sorted(
        {i.capture_orientation for i in items if i.capture_orientation is not None}
    )
    if len(orientations) > 1:
        warnings.append(
            f"Captures declare different orientations (flip codes {orientations}); the turn of "
            "the recipe is added to each one"
        )

    can_run = abort_count == 0 and (req_auth_count == 0 or spec.policy.on_mismatch == "skip")
    report = BatchAuditReport(
        recipe_path=str(spec.recipe_path),
        recipe_sha256=resolved.recipe.payload_sha256,
        manifest_sha256=resolved.manifest_sha256,
        profile_sha256=resolved.profile.profile_sha256,
        source_capture_sha256=resolved.source_capture_sha256,
        recipe_camera_make=resolved.recipe_camera_make,
        recipe_camera_model=resolved.recipe_camera_model,
        recipe_denoise_enabled=bool(resolved.noise_options),
        recipe_denoise_source=(
            resolved.parameters["denoise_source"] if resolved.noise_options else None
        ),
        resolved_output=resolved.resolved_output,
        total_files=len(items),
        process_count=process_count,
        skip_count=skip_count,
        abort_count=abort_count,
        requires_authorization_count=req_auth_count,
        error_count=error_count,
        can_run=can_run,
        warnings=tuple(warnings),
        items=tuple(items),
    )
    report._inspections = audited_inspections
    return report


def _target_key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def _renamed_outputs(files: list[Path], spec: BatchJobSpec) -> dict[str, str]:
    """Output stems for captures of one folder that share a name, such as IMG.dng and IMG.nef.

    Each gets its source extension (IMG_dng, IMG_nef), so none takes the name another run gave
    to a different capture. ``suffix`` needs no plan: it never reuses a name.
    """
    if spec.output.collision_policy == "suffix":
        return {}

    def _name(path: Path, stem: str) -> tuple[str, str]:
        return path.relative_to(spec.input.directory).parent.as_posix().casefold(), stem.casefold()

    uses = Counter(_name(path, path.stem) for path in files)
    claimed = {name for name, count in uses.items() if count == 1}
    renamed: dict[str, str] = {}
    for path in files:
        if uses[_name(path, path.stem)] == 1:
            continue
        base = f"{path.stem}_{path.suffix.lstrip('.').lower()}"
        stem, number = base, 2
        while _name(path, stem) in claimed:
            stem, number = f"{base}_{number}", number + 1
        claimed.add(_name(path, stem))
        renamed[_target_key(path)] = stem
    return renamed


def _resolve_target_paths(
    raw_path: Path,
    *,
    spec: BatchJobSpec,
    master_ext: str,
    reserved_keys: set[str] | None = None,
    stem: str | None = None,
) -> tuple[Path, Path, Path | None, bool]:
    """Compute (master_path, report_path, proxy_path, skip_due_to_collision)."""
    rel_parent = raw_path.relative_to(spec.input.directory).parent
    stem = stem or raw_path.stem
    out_dir = spec.output.directory / rel_parent
    proxy_dir = (
        spec.output.directory / spec.proxy.subfolder / rel_parent if spec.proxy.enabled else None
    )
    reserved = reserved_keys if reserved_keys is not None else set()

    def _candidate(suffix_str: str) -> tuple[Path, Path, Path | None]:
        name_stem = f"{stem}{suffix_str}"
        m_path = out_dir / f"{name_stem}{master_ext}"
        r_path = out_dir / f"{name_stem}.json"
        p_path = (proxy_dir / f"{name_stem}.jpg") if proxy_dir is not None else None
        return m_path, r_path, p_path

    def _is_taken(m_path: Path, r_path: Path, p_path: Path | None) -> bool:
        if m_path.exists() or r_path.exists() or (p_path is not None and p_path.exists()):
            return True
        if _target_key(m_path) in reserved or _target_key(r_path) in reserved:
            return True
        return p_path is not None and _target_key(p_path) in reserved

    def _reserve(m_path: Path, r_path: Path, p_path: Path | None) -> None:
        reserved.add(_target_key(m_path))
        reserved.add(_target_key(r_path))
        if p_path is not None:
            reserved.add(_target_key(p_path))

    master_path, report_path, proxy_path = _candidate("")
    if spec.output.collision_policy == "overwrite":
        return master_path, report_path, proxy_path, False
    if spec.output.collision_policy == "skip":
        # Treat an item as already complete only when its master, optional proxy,
        # and final committed JSON sidecar are all present on disk, or when an active
        # worker in this batch already claimed the exact same target paths.
        complete = (
            master_path.is_file()
            and report_path.is_file()
            and (proxy_path is None or proxy_path.is_file())
        )
        claimed = (
            _target_key(master_path) in reserved
            or _target_key(report_path) in reserved
            or (proxy_path is not None and _target_key(proxy_path) in reserved)
        )
        if complete or claimed:
            return master_path, report_path, proxy_path, True
        _reserve(master_path, report_path, proxy_path)
        return master_path, report_path, proxy_path, False

    if not _is_taken(master_path, report_path, proxy_path):
        _reserve(master_path, report_path, proxy_path)
        return master_path, report_path, proxy_path, False

    idx = 1
    while True:
        cand_m, cand_r, cand_p = _candidate(f"_{idx}")
        if not _is_taken(cand_m, cand_r, cand_p):
            _reserve(cand_m, cand_r, cand_p)
            return cand_m, cand_r, cand_p, False
        idx += 1


def _build_authorization(
    resolved: ResolvedBatchRecipe,
    item: BatchAuditItem,
) -> RecipeCaptureAuthorization:
    assert item.capture_sha256 is not None
    return RecipeCaptureAuthorization(
        recipe_sha256=resolved.recipe.payload_sha256,
        manifest_sha256=resolved.manifest_sha256,
        source_capture_sha256=resolved.source_capture_sha256,
        target_capture_sha256=item.capture_sha256,
        accepted_deviations=True,
        audit={
            "audit_status": item.audit_status,
            "camera_match": item.camera_match,
            "checks": list(item.checks),
        },
    )


def _lca_active(p: dict[str, Any]) -> bool:
    return bool(p["lca_enabled"] and p.get("aberration_apply", True))


def _lca_options(p: dict[str, Any]) -> dict[str, Any] | None:
    if not _lca_active(p) or p.get("lca_method", "auto") != "manual":
        return None
    return {
        "mode": "manual",
        "corner_px": {
            name: [float(p.get(f"lca_{name}_{term}", 0.0)) for term in (1, 3, 5)]
            for name in ("red", "blue")
        },
    }


def _lens_options(p: dict[str, Any]) -> dict[str, Any] | None:
    if not p.get("lens_enabled"):
        return None
    components = applied_lens_components(
        distortion=p.get("lens_distortion", True),
        chromatic=p.get("lens_tca", True),
        vignetting=p.get("lens_vignetting", True),
        aberration_apply=p.get("aberration_apply", True),
        distortion_apply=p.get("distortion_apply", True),
    )
    return lens_request(
        p.get("lens_source", "auto"),
        p.get("lens_id", ""),
        components,
        manual_values(p),
        p.get("tca_source", "lens_source"),
    )


def _process_single_item(
    raw_path: Path,
    *,
    spec: BatchJobSpec,
    resolved: ResolvedBatchRecipe,
    scratch_directory: Path | None,
    cancel_token: CancellationToken | None,
    path_lock: Lock,
    reserved_keys: set[str] | None = None,
    active_overwrite_keys: set[str] | None = None,
    path_condition: Condition | None = None,
    memory_budget: MemoryBudget | None = None,
    cached_inspection: RawInspectionReport | None = None,
    output_stem: str | None = None,
) -> BatchManifestEntry:
    out_root = spec.output.directory
    master_ext = ".jpg" if resolved.resolved_output["format"] == "jpeg" else ".tif"

    if cancel_token is not None:
        cancel_token.check()
    insp = cached_inspection if cached_inspection is not None else inspect_raw_service(raw_path)
    if cancel_token is not None:
        cancel_token.check()
    item, _ = _classify_item(
        raw_path,
        input_root=spec.input.directory,
        resolved=resolved,
        spec=spec,
        inspection=insp,
    )

    if item.decision == "abort":
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            f"Batch aborted for {raw_path.name}: {', '.join(item.reasons)}",
        )
    if item.decision in ("skip", "requires_authorization"):
        return BatchManifestEntry(
            source_raw=str(raw_path),
            source_capture_sha256=item.capture_sha256,
            status="skipped",
            warnings=item.reasons,
        )

    active_key: str | None = None
    cond = path_condition
    with cond if cond is not None else path_lock:
        master_path, report_path, proxy_path, should_skip = _resolve_target_paths(
            raw_path,
            spec=spec,
            master_ext=master_ext,
            reserved_keys=reserved_keys,
            stem=output_stem,
        )
        if should_skip:
            return BatchManifestEntry(
                source_raw=str(raw_path),
                source_capture_sha256=item.capture_sha256,
                status="skipped",
                warnings=("OUTPUT_COLLISION_SKIPPED",),
            )
        if spec.output.collision_policy == "overwrite" and active_overwrite_keys is not None:
            key = _target_key(master_path)
            if cond is not None:
                while key in active_overwrite_keys:
                    cond.wait()
            active_overwrite_keys.add(key)
            active_key = key
        master_path.parent.mkdir(parents=True, exist_ok=True)
        if proxy_path is not None:
            proxy_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        recipe_auth = None if item.is_source_capture else _build_authorization(resolved, item)

        p = resolved.parameters
        eff_noise = (
            None
            if resolved.noise_options is None
            else {**resolved.noise_options, "backend": _batch_device(spec)}
        )
        item_warnings: list[str] = [r for r in item.reasons if r.startswith("CROP_")]
        if output_stem is not None:
            item_warnings.append(f"OUTPUT_NAME_SHARED_RENAMED: {output_stem}")
        if (
            eff_noise is not None
            and not item.is_source_capture
            and p["denoise_source"] == "MANIFEST"
        ):
            if spec.policy.manifest_noise_policy == "fallback_auto":
                eff_noise["source"] = "AUTO"
                item_warnings.append(
                    "Manifest noise model bound to source capture; fell back to denoise_source='AUTO'."
                )
            elif spec.policy.manifest_noise_policy == "disable":
                eff_noise = None
                item_warnings.append(
                    "Manifest noise model bound to source capture; denoising disabled by batch policy."
                )

        resample_opts = (
            {
                "enabled": True,
                "mode": spec.resample.mode,
                "value": spec.resample.value,
                "method": spec.resample.method,
            }
            if spec.resample.enabled
            else None
        )
        proxy_opts = (
            {
                "enabled": True,
                "output_path": str(proxy_path),
                "resolution_mode": spec.proxy.resolution_mode,
                "max_edge": spec.proxy.max_edge,
                "scale_factor": spec.proxy.scale_factor,
                "method": spec.proxy.method,
                "jpeg_quality": spec.proxy.jpeg_quality,
                "embed_basic_exif": spec.proxy.embed_basic_exif,
            }
            if spec.proxy.enabled and proxy_path is not None
            else None
        )

        _, report, _ = develop_raw_service(
            raw_path,
            output_path=master_path,
            scratch_directory=scratch_directory,
            manifest_path=spec.recipe_path,
            profile_path=None,
            recipe_authorization=recipe_auth,
            demosaicing=p["demosaicing"],
            demosaicing_params=dict(p["demosaicing_params"]),
            lca_enabled=_lca_active(p),
            lca_options=_lca_options(p),
            lens_options=_lens_options(p),
            noise_options=eff_noise,
            noise_cancellation_token=cancel_token,
            cancellation_token=cancel_token,
            encoding=resolved.resolved_output["encoding"],
            mode=p["mode"],
            wb_mode=p["wb_mode"],
            apply_hue_sat_map=p["apply_hue_sat_map"],
            apply_look_table=p["apply_look_table"],
            apply_tone_curve=p["apply_tone_curve"],
            apply_baseline_exposure=p["apply_baseline_exposure"],
            exposure_ev=p["exposure_ev"],
            rotate_quarter_turns=p["rotate_quarter_turns"],
            crop=(p["crop_left"], p["crop_top"], p["crop_width"], p["crop_height"])
            if item.crop_applied
            else None,
            sharpen_options=_sharpen_options(p),
            camera_neutral_override=resolved.chart_neutral,
            chart_tone_nodes=resolved.chart_tone_nodes,
            chart_exposure_gain=resolved.chart_exposure_gain,
            chart_evidence=resolved.chart_evidence,
            color_space=resolved.resolved_output["color_space"],
            output_format=resolved.resolved_output["format"],
            jpeg_quality=resolved.resolved_output["jpeg_quality"],
            target_dtype=p["target_dtype"],
            resample_options=resample_opts,
            proxy_options=proxy_opts,
            collect_scientific_metrics=True,
            inspection=insp,
            backend=_batch_device(spec),
            keep_output_buffer=False,
            memory_budget=memory_budget,
            resolved_recipe=resolved,
            verify_inspection=False,
        )

        if item_warnings:
            report = report.model_copy(update={"warnings": (*report.warnings, *item_warnings)})

        # Ensure artifact paths inside the sidecar are strictly relative to the sidecar's folder
        if report.artifacts is not None:
            updated_artifacts = dict(report.artifacts)
            if "master" in updated_artifacts:
                m_art = dict(updated_artifacts["master"])
                m_art["relative_path"] = os.path.relpath(master_path, report_path.parent).replace(
                    "\\", "/"
                )
                updated_artifacts["master"] = m_art
            if "proxy" in updated_artifacts and proxy_path is not None:
                p_art = dict(updated_artifacts["proxy"])
                p_art["relative_path"] = os.path.relpath(proxy_path, report_path.parent).replace(
                    "\\", "/"
                )
                updated_artifacts["proxy"] = p_art
            report = report.model_copy(update={"artifacts": updated_artifacts})

        _atomic_write_json(report_path, report.model_dump(mode="json"))

        return BatchManifestEntry(
            source_raw=str(raw_path),
            source_capture_sha256=insp.file_sha256,
            status="succeeded",
            report_relative_path=os.path.relpath(report_path, out_root).replace("\\", "/"),
            master_relative_path=os.path.relpath(master_path, out_root).replace("\\", "/"),
            proxy_relative_path=(
                os.path.relpath(proxy_path, out_root).replace("\\", "/")
                if proxy_path is not None and proxy_path.is_file()
                else None
            ),
            warnings=report.warnings,
        )
    finally:
        if active_key is not None and active_overwrite_keys is not None:
            with cond if cond is not None else path_lock:
                active_overwrite_keys.discard(active_key)
                if cond is not None:
                    cond.notify_all()


class BatchRunner:
    """Stateless orchestrator for batch auditing and execution."""

    def audit(self, spec: BatchJobSpec) -> BatchAuditReport:
        return audit_batch(spec)

    def run(
        self,
        spec: BatchJobSpec,
        *,
        cancel_token: CancellationToken | None = None,
        on_progress: Callable[[BatchProgressSnapshot], None] | None = None,
        scratch_directory: Path | None = None,
        batch_id: str | None = None,
        audit_report: BatchAuditReport | None = None,
    ) -> BatchManifest:
        return run_batch(
            spec,
            cancel_token=cancel_token,
            on_progress=on_progress,
            scratch_directory=scratch_directory,
            batch_id=batch_id,
            audit_report=audit_report,
        )


def run_batch(
    spec: BatchJobSpec,
    *,
    cancel_token: CancellationToken | None = None,
    on_progress: Callable[[BatchProgressSnapshot], None] | None = None,
    scratch_directory: Path | None = None,
    batch_id: str | None = None,
    audit_report: BatchAuditReport | None = None,
) -> BatchManifest:
    """Execute a validated BatchJobSpec over all discovered RAW files."""
    resolved = load_and_validate_batch_recipe(spec)
    require_export_backend(_batch_device(spec))
    files = discover_raw_files(spec.input)
    run_id = batch_id or uuid4().hex
    started_utc = datetime.now(UTC).isoformat()
    spec.output.directory.mkdir(parents=True, exist_ok=True)
    manifest_path = spec.output.directory / "batch_manifest.json"
    job_spec_dump = spec.model_dump(mode="json")

    entries_by_index: dict[int, BatchManifestEntry] = {}
    path_lock = Lock()
    path_condition = Condition(path_lock)
    reserved_keys: set[str] = set()
    active_overwrite_keys: set[str] = set()
    state_lock = Lock()
    abort_reason: str | None = None
    renamed = _renamed_outputs(files, spec)

    def _build_manifest(
        status: Literal["running", "completed", "failed", "cancelled"],
    ) -> BatchManifest:
        ordered = tuple(entries_by_index[idx] for idx in sorted(entries_by_index))
        succeeded = sum(1 for e in ordered if e.status == "succeeded")
        skipped = sum(1 for e in ordered if e.status == "skipped")
        failed = sum(1 for e in ordered if e.status == "failed")
        return BatchManifest(
            batch_id=run_id,
            created_utc=started_utc,
            status=status,
            recipe_sha256=resolved.recipe.payload_sha256,
            manifest_sha256=resolved.manifest_sha256,
            profile_sha256=resolved.profile.profile_sha256,
            job_spec=job_spec_dump,
            counts={
                "total": len(files),
                "completed": len(ordered),
                "succeeded": succeeded,
                "skipped": skipped,
                "failed": failed,
            },
            entries=ordered,
        )

    def _emit_progress(
        status: Literal["running", "completed", "failed", "cancelled"],
        *,
        current_file: str | None = None,
        finished_utc: str | None = None,
        error: str | None = None,
    ) -> None:
        if on_progress is None:
            return
        ordered = list(entries_by_index.values())
        snap = BatchProgressSnapshot(
            batch_id=run_id,
            status=status,
            started_utc=started_utc,
            finished_utc=finished_utc,
            total=len(files),
            completed=len(ordered),
            succeeded=sum(1 for e in ordered if e.status == "succeeded"),
            skipped=sum(1 for e in ordered if e.status == "skipped"),
            failed=sum(1 for e in ordered if e.status == "failed"),
            current_file=current_file,
            manifest_path=str(manifest_path),
            error=error,
        )
        on_progress(snap)

    _atomic_write_json(manifest_path, _build_manifest("running").model_dump(mode="json"))
    _emit_progress("running")

    def _cached_inspection_for(raw_path: Path) -> RawInspectionReport | None:
        if audit_report is None or not audit_report._inspections:
            return None
        entry = audit_report._inspections.get(_target_key(raw_path))
        if entry is None:
            return None
        cached_stat, cached_insp = entry
        if cached_stat is None or _file_stat_key(raw_path) != cached_stat:
            return None
        return cached_insp

    def _run_index(idx: int, raw_path: Path) -> BatchManifestEntry:
        if cancel_token is not None and cancel_token.is_cancelled():
            return BatchManifestEntry(
                source_raw=str(raw_path),
                status="cancelled",
                error="Batch cancelled",
            )
        try:
            with limit_tile_threads(threads_per_file):
                return _process_single_item(
                    raw_path,
                    spec=spec,
                    resolved=resolved,
                    scratch_directory=scratch_directory,
                    cancel_token=cancel_token,
                    path_lock=path_lock,
                    reserved_keys=reserved_keys,
                    active_overwrite_keys=active_overwrite_keys,
                    path_condition=path_condition,
                    memory_budget=file_budget,
                    cached_inspection=_cached_inspection_for(raw_path),
                    output_stem=renamed.get(_target_key(raw_path)),
                )
        except ScientificRawError as exc:
            if exc.code == ErrorCode.CANCELLED:
                return BatchManifestEntry(
                    source_raw=str(raw_path),
                    status="cancelled",
                    error=str(exc),
                )
            return BatchManifestEntry(
                source_raw=str(raw_path),
                status="failed",
                error=str(exc),
            )
        except Exception as exc:
            if cancel_token is not None and cancel_token.is_cancelled():
                return BatchManifestEntry(
                    source_raw=str(raw_path),
                    status="cancelled",
                    error=str(exc),
                )
            return BatchManifestEntry(
                source_raw=str(raw_path),
                status="failed",
                error=str(exc),
            )

    max_workers = int(spec.execution.max_workers)
    concurrent_files = max(1, min(max_workers, len(files)))
    # Files running side by side share the cores instead of each using all of them.
    threads_per_file = max(1, tile_threads() // concurrent_files)
    file_budget: MemoryBudget | None = None
    if spec.execution.memory_budget_mb is not None:
        per_file_bytes = (int(spec.execution.memory_budget_mb) * 1024 * 1024) // concurrent_files
        file_budget = MemoryBudget(max_ram_bytes=max(1, per_file_bytes))
    if max_workers <= 1 or len(files) <= 1:
        for idx, raw_path in enumerate(files):
            if cancel_token is not None and cancel_token.is_cancelled():
                break
            _emit_progress("running", current_file=raw_path.name)
            entry = _run_index(idx, raw_path)
            entries_by_index[idx] = entry
            _atomic_write_json(manifest_path, _build_manifest("running").model_dump(mode="json"))
            _emit_progress("running", current_file=raw_path.name)
            if entry.status == "failed" and spec.policy.on_mismatch == "abort":
                abort_reason = entry.error or "Batch aborted on mismatch"
                break
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            pending: dict[Future[BatchManifestEntry], tuple[int, Path]] = {}
            next_idx = 0
            while (next_idx < len(files) and len(pending) < max_workers) or pending:
                while (
                    next_idx < len(files)
                    and len(pending) < max_workers
                    and abort_reason is None
                    and not (cancel_token is not None and cancel_token.is_cancelled())
                ):
                    raw_path = files[next_idx]
                    _emit_progress("running", current_file=raw_path.name)
                    fut = pool.submit(_run_index, next_idx, raw_path)
                    pending[fut] = (next_idx, raw_path)
                    next_idx += 1

                if not pending:
                    break
                done_set, _ = wait(pending.keys(), return_when=FIRST_COMPLETED)
                for fut in done_set:
                    idx, raw_path = pending.pop(fut)
                    entry = fut.result()
                    with state_lock:
                        entries_by_index[idx] = entry
                        _atomic_write_json(
                            manifest_path, _build_manifest("running").model_dump(mode="json")
                        )
                        _emit_progress("running", current_file=raw_path.name)
                        if entry.status == "failed" and spec.policy.on_mismatch == "abort":
                            abort_reason = entry.error or "Batch aborted on mismatch"

    was_cancelled = cancel_token is not None and cancel_token.is_cancelled()
    final_status: Literal["completed", "failed", "cancelled"]
    if was_cancelled:
        final_status = "cancelled"
    elif abort_reason is not None:
        final_status = "failed"
    else:
        final_status = "completed"

    final_manifest = _build_manifest(final_status)
    _atomic_write_json(manifest_path, final_manifest.model_dump(mode="json"))
    _emit_progress(
        final_status,
        finished_utc=datetime.now(UTC).isoformat(),
        error=abort_reason,
    )
    return final_manifest
