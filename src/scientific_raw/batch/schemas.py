"""Declarative Pydantic schemas for batch processing jobs, audits, and manifests."""

from __future__ import annotations

import json
import math
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Literal

from pydantic import Field, PrivateAttr, field_validator, model_validator

from scientific_raw.core.metadata import StrictModel
from scientific_raw.core.output_guard import COMMON_RAW_EXTENSIONS

DEFAULT_RAW_EXTENSIONS: tuple[str, ...] = COMMON_RAW_EXTENSIONS

ColorSpaceLiteral = Literal[
    "xyz_d50",
    "srgb_linear",
    "srgb",
    "adobe_rgb_linear",
    "adobe_rgb",
    "prophoto_linear",
    "prophoto",
]


def _ensure_finite_float(value: Any, *, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a finite number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_name} must be finite (NaN/Inf rejected)")
    return result


class BatchInputSpec(StrictModel):
    """Input directory scanning configuration for a batch job."""

    directory: Path
    recursive: bool = False
    extensions: tuple[str, ...] = DEFAULT_RAW_EXTENSIONS

    @field_validator("extensions")
    @classmethod
    def _normalize_extensions(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("extensions must contain at least one extension")
        normalized: list[str] = []
        for ext in value:
            cleaned = ext.strip().lower()
            if not cleaned:
                raise ValueError("extensions cannot contain empty items")
            if not cleaned.startswith("."):
                cleaned = f".{cleaned}"
            if cleaned not in normalized:
                normalized.append(cleaned)
        return tuple(normalized)


class BatchOutputSpec(StrictModel):
    """Output format, color space, encoding, and collision policy."""

    directory: Path
    format: Literal["tiff", "jpeg"] | None = None
    color_space: ColorSpaceLiteral | None = None
    encoding: Literal["float32", "uint16", "uint8"] | None = None
    jpeg_quality: int | None = Field(default=None, ge=1, le=100)
    collision_policy: Literal["skip", "overwrite", "suffix"] = "skip"

    @model_validator(mode="after")
    def _validate_format_combinations(self) -> BatchOutputSpec:
        if self.format == "jpeg":
            if self.color_space == "xyz_d50":
                raise ValueError("JPEG output requires an RGB color space, not 'xyz_d50'")
            if self.encoding is not None and self.encoding != "uint8":
                raise ValueError("JPEG output requires encoding='uint8'")
        elif self.format == "tiff":
            if self.encoding == "uint8":
                raise ValueError("TIFF output supports 'float32' or 'uint16', not 'uint8'")
        return self


class BatchResampleSpec(StrictModel):
    """Post-demosaicing linear downsampling configuration."""

    enabled: bool = False
    mode: Literal["factor", "max_edge"] = "factor"
    value: float | int = 1.0
    method: Literal["area", "lanczos3", "bilinear"] = "area"

    @model_validator(mode="after")
    def _validate_resample(self) -> BatchResampleSpec:
        if self.mode == "factor":
            val = _ensure_finite_float(self.value, field_name="resample.value")
            if val <= 0.0 or val > 1.0:
                raise ValueError("resample.value must be in (0, 1] when mode='factor'")
        else:
            if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 1:
                raise ValueError("resample.value must be an integer >= 1 when mode='max_edge'")
        return self


class BatchProxySpec(StrictModel):
    """Parallel sRGB JPEG proxy configuration."""

    enabled: bool = False
    subfolder: str = "proxies"
    resolution_mode: Literal["match_1to1", "max_edge", "factor"] = "match_1to1"
    max_edge: int | None = Field(default=None, ge=1)
    scale_factor: float | None = Field(default=None, gt=0.0, le=1.0)
    method: Literal["area", "lanczos3", "bilinear"] = "area"
    jpeg_quality: int = Field(default=85, ge=1, le=100)
    embed_basic_exif: bool = True

    @field_validator("subfolder")
    @classmethod
    def _validate_subfolder(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("proxy.subfolder must not be empty")
        win_p = PureWindowsPath(cleaned)
        posix_p = PurePosixPath(cleaned)
        if win_p.is_absolute() or posix_p.is_absolute() or win_p.drive:
            raise ValueError("proxy.subfolder must be a relative subfolder name")
        parts = [p for p in cleaned.replace("\\", "/").split("/") if p]
        if not parts or any(part in (".", "..") for part in parts):
            raise ValueError("proxy.subfolder must not contain '.' or '..' traversal")
        return "/".join(parts)

    @field_validator("scale_factor")
    @classmethod
    def _validate_scale_factor(cls, value: float | None) -> float | None:
        if value is None:
            return None
        val = _ensure_finite_float(value, field_name="proxy.scale_factor")
        if val <= 0.0 or val > 1.0:
            raise ValueError("proxy.scale_factor must be in (0, 1]")
        return val

    @model_validator(mode="after")
    def _validate_resolution_params(self) -> BatchProxySpec:
        if not self.enabled:
            return self
        if self.resolution_mode == "max_edge" and self.max_edge is None:
            raise ValueError("proxy.max_edge is required when resolution_mode='max_edge'")
        if self.resolution_mode == "factor" and self.scale_factor is None:
            raise ValueError("proxy.scale_factor is required when resolution_mode='factor'")
        return self


class BatchPolicySpec(StrictModel):
    """Capture-transfer authorization and manifest noise policies."""

    accept_capture_deviations: bool = True
    on_mismatch: Literal["skip", "abort", "authorize_same_camera"] = "authorize_same_camera"
    manifest_noise_policy: Literal["reject", "fallback_auto", "disable"] = "disable"
    # The recipe crop was drawn on one image; true also takes it for others of its sensor size.
    apply_crop_to_other_captures: bool = False


class BatchExecutionSpec(StrictModel):
    """Resource and concurrency limits for background batch execution."""

    max_workers: int = Field(default=1, ge=1, le=16)
    memory_budget_mb: int | None = Field(default=None, ge=64)
    # "auto" follows the compute device preference of the machine running the batch.
    backend: Literal["auto", "cpu", "gpu"] = "auto"


class BatchJobSpec(StrictModel):
    """Portable, declarative batch job specification for GUI, CLI, MCP, and REST."""

    schema_version: str = "1.0.0"
    recipe_path: Path
    input: BatchInputSpec
    output: BatchOutputSpec
    resample: BatchResampleSpec = Field(default_factory=BatchResampleSpec)
    proxy: BatchProxySpec = Field(default_factory=BatchProxySpec)
    policy: BatchPolicySpec = Field(default_factory=BatchPolicySpec)
    execution: BatchExecutionSpec = Field(default_factory=BatchExecutionSpec)

    @model_validator(mode="after")
    def _validate_cross_fields(self) -> BatchJobSpec:
        if self.output.format == "jpeg" and self.proxy.enabled:
            raise ValueError("Proxy JPEG generation requires a TIFF master (output.format='tiff')")
        return self


def parse_batch_job_spec_json(raw_json: str) -> BatchJobSpec:
    """Strictly parse a BatchJobSpec JSON string, rejecting NaN/Infinity constants."""

    def _reject_constant(token: str) -> None:
        raise ValueError(f"Invalid JSON numeric constant: {token}")

    data = json.loads(raw_json, parse_constant=_reject_constant)
    if not isinstance(data, dict):
        raise ValueError("BatchJobSpec JSON must be an object")
    return BatchJobSpec.model_validate(data)


class BatchAuditItem(StrictModel):
    """Pre-audit classification for a single discovered RAW file."""

    source_raw: str
    relative_path: str
    capture_sha256: str | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    is_source_capture: bool = False
    camera_match: bool = False
    audit_status: Literal["match", "mismatch", "unverified", "error"]
    decision: Literal["process", "skip", "abort", "requires_authorization"]
    reasons: tuple[str, ...] = ()
    effective_denoise_source: str | None = None
    checks: tuple[dict[str, Any], ...] = ()
    capture_orientation: int | None = None  # LibRaw flip code; None: not inspected
    crop_applied: bool | None = None  # None: the recipe has no crop, or not inspected


class BatchAuditReport(StrictModel):
    """Summary of pre-flight batch audit without pixel decoding."""

    recipe_path: str
    recipe_sha256: str
    manifest_sha256: str | None = None  # None: recipe without CAL
    profile_sha256: str
    source_capture_sha256: str
    recipe_camera_make: str | None = None
    recipe_camera_model: str | None = None
    recipe_denoise_enabled: bool = False
    recipe_denoise_source: str | None = None
    resolved_output: dict[str, Any]
    total_files: int
    process_count: int
    skip_count: int
    abort_count: int
    requires_authorization_count: int
    error_count: int
    can_run: bool
    warnings: tuple[str, ...] = ()
    items: tuple[BatchAuditItem, ...] = ()
    _inspections: dict[str, tuple[tuple[int, int] | None, Any]] = PrivateAttr(default_factory=dict)


class BatchManifestEntry(StrictModel):
    """Single item entry in batch_manifest.json."""

    source_raw: str
    source_capture_sha256: str | None = None
    status: Literal["succeeded", "skipped", "failed", "cancelled"]
    report_relative_path: str | None = None
    master_relative_path: str | None = None
    proxy_relative_path: str | None = None
    error: str | None = None
    warnings: tuple[str, ...] = ()


class BatchManifest(StrictModel):
    """Global batch_manifest.json index written in the batch output folder."""

    schema_version: str = "1.0.0"
    batch_id: str
    created_utc: str
    status: Literal["running", "completed", "failed", "cancelled"]
    recipe_sha256: str
    manifest_sha256: str | None = None  # None: recipe without CAL
    profile_sha256: str
    job_spec: dict[str, Any]
    counts: dict[str, int]
    entries: tuple[BatchManifestEntry, ...] = ()


class BatchProgressSnapshot(StrictModel):
    """Thread-safe snapshot of active or completed batch execution."""

    batch_id: str
    status: Literal["idle", "running", "completed", "failed", "cancelled"]
    started_utc: str | None = None
    finished_utc: str | None = None
    total: int = 0
    completed: int = 0
    succeeded: int = 0
    skipped: int = 0
    failed: int = 0
    current_file: str | None = None
    manifest_path: str | None = None
    error: str | None = None
    warnings: tuple[str, ...] = ()
