"""Portable, non-executable develop recipe storage and integrity checks."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from scientific_raw.calibration.manifest import ManifestProfileAdapter, load_manifest_json
from scientific_raw.catalog.snapshot import camera_label, same_camera, validate_snapshot
from scientific_raw.color.catalog_profile import catalog_profile_definition
from scientific_raw.color.dcp_parser import BinaryDcpAdapter
from scientific_raw.color.profile import ProfileDefinition
from scientific_raw.core.metadata import StrictModel

_LIMIT = 160 * 1024 * 1024


class RecipeBlob(StrictModel):
    sha256: str
    base64: str


_CATALOG_VERSIONS = ("1.2.0", "1.3.0", "1.4.0", "1.5.0", "1.6.0")


class DevelopRecipe(StrictModel):
    document_type: Literal["scientific_raw.develop_recipe"] = "scientific_raw.develop_recipe"
    schema_version: Literal["1.0.0", "1.1.0", "1.2.0", "1.3.0", "1.4.0", "1.5.0", "1.6.0"] = "1.6.0"
    created_utc: datetime
    producer: str = "scientific-raw"
    manifest: dict[str, Any] | RecipeBlob | None = None  # None: developed without a CAL
    manifest_original_json: str | None = None
    manifest_sha256: str | None = None
    external_dcp: RecipeBlob | None = None
    parameters: dict[str, Any]
    chart_adjustments: dict[str, Any] = Field(default_factory=dict)
    catalog_snapshot: dict[str, Any] | None = None
    source_capture: dict[str, str] | None = (
        None  # only without a CAL, which otherwise identifies it
    )
    # Capture and sensor size the crop was drawn on; the CAL's capture is usually another one.
    crop_reference: dict[str, Any] | None = None
    payload_sha256: str


class RecipeCaptureAuthorization(StrictModel):
    """Explicit transfer decision, limited to a recipe, manifest and target RAW."""

    recipe_sha256: str
    manifest_sha256: str | None
    source_capture_sha256: str
    target_capture_sha256: str
    accepted_deviations: bool
    audit: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class LoadedRecipe:
    """In-memory verified .recipe payload, decoded CAL JSON/bytes, and DCP bytes."""

    recipe: DevelopRecipe
    manifest_bytes: bytes | None
    manifest: dict[str, Any] | None
    manifest_sha256: str | None
    dcp_bytes: bytes | None


def _blob(data: bytes) -> RecipeBlob:
    return RecipeBlob(
        sha256=hashlib.sha256(data).hexdigest(), base64=base64.b64encode(data).decode("ascii")
    )


def _bytes(blob: RecipeBlob) -> bytes:
    try:
        value = base64.b64decode(blob.base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid base64 content in the recipe") from exc
    if hashlib.sha256(value).hexdigest() != blob.sha256:
        raise ValueError("Wrong hash of a recipe resource")
    return value


def _digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def recipe_color_source(recipe: DevelopRecipe) -> str:
    """Color source stored with the recipe; ``auto`` for recipes written before the selector."""
    value = recipe.parameters.get("color_source") or "auto"
    if value not in ("auto", "cal", "dcp", "catalog"):
        raise ValueError("Invalid color source in the recipe")
    return value


def recipe_binding(recipe: DevelopRecipe, manifest: dict[str, Any] | None) -> dict[str, str | None]:
    """The capture a recipe was made on: from its CAL, or from the recipe when it has none."""
    if manifest is None:
        return dict(recipe.source_capture or {})
    source = manifest.get("source_capture")
    device = manifest.get("device") if isinstance(manifest.get("device"), dict) else {}
    return {
        "sha256": source.get("sha256") if isinstance(source, dict) else None,
        "manufacturer": device.get("manufacturer"),
        "model": device.get("model"),
    }


def recipe_accepts_camera(recipe: DevelopRecipe, make: str | None, model: str | None) -> bool:
    """A recipe without CAL applies only to the camera model it was made with."""
    return same_camera({"camera": recipe.source_capture}, make, model)


def has_cal(path: Path | None) -> bool:
    """Whether a session source carries a CAL: a CAL file, or a recipe that embeds one."""
    if path is None:
        return False
    if path.suffix.lower() != ".recipe":
        return True
    try:
        return read_recipe(path)[0].manifest is not None
    except (OSError, ValueError, TypeError):
        return False


def recipe_crop_decision(
    recipe: DevelopRecipe,
    capture_sha256: str | None,
    sensor_size: tuple[int, int] | None,
    *,
    other_captures: bool,
) -> tuple[bool, str | None]:
    """Whether the crop of a recipe applies to a capture, and why when that needs saying.

    A crop is a set of coordinates of one image. It applies to its own capture and, only when
    asked for, to others of the same sensor size.
    """
    if not recipe.parameters.get("crop_enabled"):
        return False, None
    reference = recipe.crop_reference or {}
    if capture_sha256 is not None and reference.get("capture_sha256") == capture_sha256:
        return True, None
    if not other_captures:
        return False, "CROP_OMITTED_OTHER_CAPTURE"
    if sensor_size is None or list(sensor_size) != reference.get("sensor_size"):
        return False, "CROP_OMITTED_OTHER_SENSOR_SIZE"
    return True, "CROP_APPLIED_TO_OTHER_CAPTURE"


def _check_crop_reference(recipe: DevelopRecipe) -> None:
    if not recipe.parameters.get("crop_enabled"):
        return
    reference = recipe.crop_reference or {}
    size = reference.get("sensor_size")
    if not (
        isinstance(reference.get("capture_sha256"), str)
        and isinstance(size, list)
        and len(size) == 2
        and all(type(v) is int and v > 0 for v in size)
    ):
        raise ValueError("A recipe with a crop must identify the image it was drawn on")


def upgrade_recipe_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    """Drop retired switches from stored parameters, keeping what the recipe asked for."""
    # The noise engine was stored in recipes before it became a preference of the machine.
    retired = ("exposure_authorized", "denoise_backend")
    upgraded = {k: v for k, v in parameters.items() if k not in retired}
    # Recipes with the old noise switch off must not start denoising.
    if upgraded.pop("denoise_enabled", None) is False:
        upgraded["denoise_strength"] = 0.0
    # Up to 1.4.0 one switch applied every optical correction.
    master = upgraded.pop("optics_apply", None)
    if master is not None:
        upgraded["aberration_apply"] = upgraded["distortion_apply"] = master
    return upgraded


def _check_without_cal(
    color_source: str,
    parameters: dict[str, Any],
    chart_adjustments: dict[str, Any],
    source_capture: dict[str, str] | None,
    catalog_snapshot: dict[str, Any] | None,
) -> None:
    if set(source_capture or {}) != {"sha256", "manufacturer", "model"} or not all(
        isinstance(v, str) and v.strip() for v in source_capture.values()
    ):
        raise ValueError("A recipe without CAL must identify its capture and camera")
    if color_source not in ("dcp", "catalog"):
        raise ValueError("Without a CAL, the recipe color must be a DCP or the database")
    if (
        parameters.get("mode") == "standard"
        and parameters.get("denoise_strength")
        and parameters.get("denoise_source") == "MANIFEST"
    ):
        raise ValueError("The CAL noise is not available in a recipe without CAL")
    if (
        parameters.get("wb_mode") in ("evaluator", "measured")
        and chart_adjustments.get("neutral") is None
    ):
        raise ValueError("Without a CAL, the white balance must be the camera or the chart one")
    if (
        color_source == "catalog"
        and catalog_snapshot is not None
        and not same_camera(
            catalog_snapshot, source_capture["manufacturer"], source_capture["model"]
        )
    ):
        raise ValueError("The catalog color of the recipe belongs to another camera")


def recipe_profile(
    manifest: dict[str, Any] | None,
    dcp_bytes: bytes | None,
    color_source: str,
    catalog_snapshot: dict[str, Any] | None,
) -> ProfileDefinition:
    """The color profile a recipe develops with, checked against its stored resources."""
    if color_source == "dcp":
        if dcp_bytes is None:
            raise ValueError("The recipe uses a DCP and does not include it")
        if manifest is not None:
            ManifestProfileAdapter.from_manifest(manifest)
        return BinaryDcpAdapter.to_profile_definition(dcp_bytes)
    if color_source == "catalog":
        section = (catalog_snapshot or {}).get("color")
        if section is None:
            raise ValueError("The recipe uses the database color and does not include it")
        if manifest is not None:
            ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=dcp_bytes)
        camera = catalog_snapshot["camera"]
        return catalog_profile_definition(
            section["profile"], camera_name=camera_label(camera["manufacturer"], camera["model"])
        )[0]
    return ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=dcp_bytes)


def create_recipe(
    manifest_bytes: bytes | None,
    parameters: dict[str, Any],
    chart_adjustments: dict[str, Any],
    *,
    dcp_bytes: bytes | None = None,
    catalog_snapshot: dict[str, Any] | None = None,
    source_capture: dict[str, str] | None = None,
    crop_reference: dict[str, Any] | None = None,
) -> DevelopRecipe:
    """``source_capture`` identifies the capture only when there is no CAL."""
    # Validate before Pydantic's JSON serialization can replace NaN/Inf with null.
    json.dumps(
        {
            "parameters": parameters,
            "chart_adjustments": chart_adjustments,
            "catalog_snapshot": catalog_snapshot,
        },
        allow_nan=False,
    )
    if catalog_snapshot is not None:
        validate_snapshot(catalog_snapshot)
    if (manifest_bytes is not None and len(manifest_bytes) > 32 * 1024 * 1024) or (
        dcp_bytes is not None and len(dcp_bytes) > 16 * 1024 * 1024
    ):
        raise ValueError("Calibration resources are too large")
    color_source = parameters.get("color_source") or "auto"
    manifest = None
    if manifest_bytes is None:
        _check_without_cal(
            color_source, parameters, chart_adjustments, source_capture, catalog_snapshot
        )
    elif source_capture is not None:
        raise ValueError("With a CAL, the original capture is the one the CAL declares")
    else:
        manifest, _ = load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
    recipe_profile(manifest, dcp_bytes, color_source, catalog_snapshot)
    data = {
        "document_type": "scientific_raw.develop_recipe",
        "schema_version": "1.6.0",
        "created_utc": datetime.now(UTC).isoformat(),
        "producer": "scientific-raw",
        "manifest": manifest,
        "manifest_original_json": None
        if manifest_bytes is None
        else manifest_bytes.decode("utf-8"),
        "manifest_sha256": None
        if manifest_bytes is None
        else hashlib.sha256(manifest_bytes).hexdigest(),
        "external_dcp": _blob(dcp_bytes).model_dump(mode="json") if dcp_bytes is not None else None,
        "parameters": parameters,
        "chart_adjustments": chart_adjustments,
        "catalog_snapshot": catalog_snapshot,
        "source_capture": source_capture,
        "crop_reference": crop_reference,
    }
    preliminary = DevelopRecipe.model_validate({**data, "payload_sha256": ""})
    normalized = preliminary.model_dump(mode="json", exclude={"payload_sha256"})
    return preliminary.model_copy(update={"payload_sha256": _digest(normalized)})


def read_recipe(path: Path) -> tuple[DevelopRecipe, bytes | None, bytes | None]:
    if path.stat().st_size > _LIMIT:
        raise ValueError("Recipe too large")

    def reject_constant(value: str) -> None:
        raise ValueError(f"Invalid JSON constant: {value}")

    data = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
    if not isinstance(data, dict):
        raise ValueError("The recipe must be a JSON object")
    expected = data.get("payload_sha256")
    if expected != _digest({key: value for key, value in data.items() if key != "payload_sha256"}):
        raise ValueError("Wrong recipe hash")
    recipe = DevelopRecipe.model_validate(data)
    _check_crop_reference(recipe)
    if recipe.catalog_snapshot is not None:
        if recipe.schema_version not in _CATALOG_VERSIONS:
            raise ValueError("This recipe version does not accept catalog data")
        validate_snapshot(recipe.catalog_snapshot)
    dcp_bytes = _bytes(recipe.external_dcp) if recipe.external_dcp is not None else None
    if recipe.manifest is None:
        if (
            recipe.schema_version not in _CATALOG_VERSIONS
            or recipe.manifest_original_json is not None
            or recipe.manifest_sha256 is not None
        ):
            raise ValueError("Malformed recipe without CAL")
        color_source = recipe_color_source(recipe)
        _check_without_cal(
            color_source,
            recipe.parameters,
            recipe.chart_adjustments,
            recipe.source_capture,
            recipe.catalog_snapshot,
        )
        recipe_profile(None, dcp_bytes, color_source, recipe.catalog_snapshot)
        return recipe, None, dcp_bytes
    if recipe.source_capture is not None:
        raise ValueError("A recipe with CAL cannot declare another original capture")
    if recipe.schema_version == "1.0.0":
        legacy = RecipeBlob.model_validate(recipe.manifest)
        manifest_bytes = _bytes(legacy)
    else:
        if not isinstance(recipe.manifest, dict) or recipe.manifest_original_json is None:
            raise ValueError("The recipe does not contain the CAL JSON and its original")
        manifest_bytes = recipe.manifest_original_json.encode("utf-8")
        if hashlib.sha256(manifest_bytes).hexdigest() != recipe.manifest_sha256:
            raise ValueError("Wrong hash of the original CAL")
    manifest, _ = load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
    if recipe.schema_version != "1.0.0" and _digest(manifest) != _digest(recipe.manifest):
        raise ValueError("The CAL JSON does not match the original")
    recipe_profile(manifest, dcp_bytes, recipe_color_source(recipe), recipe.catalog_snapshot)
    return recipe, manifest_bytes, dcp_bytes


def load_recipe_payload(path: Path) -> LoadedRecipe:
    """Read and verify a .recipe once and cache its parsed CAL manifest in memory."""
    recipe, manifest_bytes, dcp_bytes = read_recipe(path)
    manifest, manifest_sha = (
        load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
        if manifest_bytes is not None
        else (None, None)
    )
    return LoadedRecipe(
        recipe=recipe,
        manifest_bytes=manifest_bytes,
        manifest=manifest,
        manifest_sha256=manifest_sha,
        dcp_bytes=dcp_bytes,
    )


def recipe_catalog_snapshot(manifest_path: Path | None) -> dict[str, Any] | None:
    """Catalogue data carried by the loaded recipe; ``None`` for a CAL or no source."""
    if manifest_path is None or manifest_path.suffix.lower() != ".recipe":
        return None
    return read_recipe(manifest_path)[0].catalog_snapshot


def write_recipe(path: Path, recipe: DevelopRecipe) -> None:
    if path.suffix.lower() != ".recipe":
        raise ValueError("The recipe must have the .recipe extension")
    text = json.dumps(
        recipe.model_dump(mode="json", exclude_unset=True),
        indent=2,
        ensure_ascii=False,
        allow_nan=False,
    )
    if len(text.encode("utf-8")) > _LIMIT:
        raise ValueError("Recipe too large")
    name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=".recipe-", delete=False
        ) as stream:
            name = stream.name
            stream.write(text + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if name is not None and os.path.exists(name):
            os.unlink(name)
