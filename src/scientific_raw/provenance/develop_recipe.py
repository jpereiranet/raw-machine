"""Portable, non-executable develop recipe storage and integrity checks."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from scientific_raw.calibration.manifest import ManifestProfileAdapter, load_manifest_json
from scientific_raw.core.metadata import StrictModel

_LIMIT = 160 * 1024 * 1024


class RecipeBlob(StrictModel):
    sha256: str
    base64: str


class DevelopRecipe(StrictModel):
    document_type: Literal["scientific_raw.develop_recipe"] = "scientific_raw.develop_recipe"
    schema_version: Literal["1.0.0", "1.1.0"] = "1.1.0"
    created_utc: datetime
    producer: str = "scientific-raw"
    manifest: dict[str, Any] | RecipeBlob
    manifest_original_json: str | None = None
    manifest_sha256: str | None = None
    external_dcp: RecipeBlob | None = None
    parameters: dict[str, Any]
    chart_adjustments: dict[str, Any] = Field(default_factory=dict)
    payload_sha256: str


class RecipeCaptureAuthorization(StrictModel):
    """Explicit transfer decision, limited to a recipe, manifest and target RAW."""

    recipe_sha256: str
    manifest_sha256: str
    source_capture_sha256: str
    target_capture_sha256: str
    accepted_deviations: bool
    audit: dict[str, Any] | None = None


def _blob(data: bytes) -> RecipeBlob:
    return RecipeBlob(sha256=hashlib.sha256(data).hexdigest(),
                      base64=base64.b64encode(data).decode("ascii"))


def _bytes(blob: RecipeBlob) -> bytes:
    try:
        value = base64.b64decode(blob.base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Contenido base64 de receta inválido") from exc
    if hashlib.sha256(value).hexdigest() != blob.sha256:
        raise ValueError("Hash de recurso de receta incorrecto")
    return value


def _digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def create_recipe(manifest_bytes: bytes, parameters: dict[str, Any],
                  chart_adjustments: dict[str, Any], *, dcp_bytes: bytes | None = None) -> DevelopRecipe:
    # Validate before Pydantic's JSON serialization can replace NaN/Inf with null.
    json.dumps({"parameters": parameters, "chart_adjustments": chart_adjustments}, allow_nan=False)
    if len(manifest_bytes) > 32 * 1024 * 1024 or (dcp_bytes is not None and len(dcp_bytes) > 16 * 1024 * 1024):
        raise ValueError("Recursos de calibración demasiado grandes")
    manifest, _ = load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
    ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=dcp_bytes)
    data = {"document_type": "scientific_raw.develop_recipe", "schema_version": "1.1.0",
            "created_utc": datetime.now(UTC).isoformat(), "producer": "scientific-raw",
            "manifest": manifest,
            "manifest_original_json": manifest_bytes.decode("utf-8"),
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "external_dcp": _blob(dcp_bytes).model_dump(mode="json") if dcp_bytes is not None else None,
            "parameters": parameters, "chart_adjustments": chart_adjustments}
    preliminary = DevelopRecipe.model_validate({**data, "payload_sha256": ""})
    normalized = preliminary.model_dump(mode="json", exclude={"payload_sha256"})
    return preliminary.model_copy(update={"payload_sha256": _digest(normalized)})


def read_recipe(path: Path) -> tuple[DevelopRecipe, bytes, bytes | None]:
    if path.stat().st_size > _LIMIT:
        raise ValueError("Receta demasiado grande")
    def reject_constant(value: str) -> None:
        raise ValueError(f"Constante JSON no válida: {value}")
    data = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
    if not isinstance(data, dict):
        raise ValueError("La receta debe ser un objeto JSON")
    expected = data.get("payload_sha256")
    if expected != _digest({key: value for key, value in data.items() if key != "payload_sha256"}):
        raise ValueError("Hash de receta incorrecto")
    recipe = DevelopRecipe.model_validate(data)
    if recipe.schema_version == "1.0.0":
        legacy = RecipeBlob.model_validate(recipe.manifest)
        manifest_bytes = _bytes(legacy)
    else:
        if not isinstance(recipe.manifest, dict) or recipe.manifest_original_json is None:
            raise ValueError("La receta no contiene el CAL JSON y su original")
        manifest_bytes = recipe.manifest_original_json.encode("utf-8")
        if hashlib.sha256(manifest_bytes).hexdigest() != recipe.manifest_sha256:
            raise ValueError("Hash del CAL original incorrecto")
    dcp_bytes = _bytes(recipe.external_dcp) if recipe.external_dcp is not None else None
    manifest, _ = load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
    if recipe.schema_version == "1.1.0" and _digest(manifest) != _digest(recipe.manifest):
        raise ValueError("El CAL JSON no coincide con el original")
    ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=dcp_bytes)
    return recipe, manifest_bytes, dcp_bytes


def write_recipe(path: Path, recipe: DevelopRecipe) -> None:
    if path.suffix.lower() != ".recipe":
        raise ValueError("La receta debe tener extensión .recipe")
    text = json.dumps(recipe.model_dump(mode="json", exclude_unset=True), indent=2, ensure_ascii=False, allow_nan=False)
    if len(text.encode("utf-8")) > _LIMIT:
        raise ValueError("Receta demasiado grande")
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".recipe-", delete=False) as stream:
            name = stream.name
            stream.write(text + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if name is not None and os.path.exists(name):
            os.unlink(name)
