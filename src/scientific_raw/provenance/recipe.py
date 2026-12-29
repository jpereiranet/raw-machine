"""Processing recipe and execution report schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from scientific_raw.core.domains import Domain
from scientific_raw.core.metadata import ProfileSourceMode, StrictModel


class RecipeInput(StrictModel):
    """Input reference in a ProcessingRecipe."""

    id: str
    path: str
    sha256: str | None = None


class RecipeCalibration(StrictModel):
    """Calibration resource references in a ProcessingRecipe."""

    profile_source: ProfileSourceMode = "none"
    manifest: str | None = None
    profile: str | None = None
    manifest_sha256: str | None = None
    profile_sha256: str | None = None


class RecipeStep(StrictModel):
    """Single step in a ProcessingRecipe."""

    id: str
    operator: str
    version: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class ProcessingRecipe(StrictModel):
    """Declarative, reproducible processing recipe."""

    schema_version: str = "0.1.0"
    mode: Literal["strict", "standard"] = "strict"
    inputs: tuple[RecipeInput, ...] = ()
    calibration: RecipeCalibration = Field(default_factory=RecipeCalibration)
    steps: tuple[RecipeStep, ...]


class StepExecutionRecord(StrictModel):
    """Audit record for a single executed step."""

    step_id: str
    operator_id: str
    version: str
    input_domain: Domain
    output_domain: Domain
    shape: tuple[int, ...]
    dtype: str
    duration_ms: float
    resolved_params: dict[str, Any]
    diagnostics: dict[str, Any] = Field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    invalid_fraction: float = 0.0
    applied_correction_id: str | None = None


class ProcessingReport(StrictModel):
    """Complete provenance report for a recipe execution."""

    recipe_sha256: str
    mode: Literal["strict", "standard"]
    status: Literal["success", "failed"]
    steps: tuple[StepExecutionRecord, ...]
    applied_corrections: tuple[str, ...] = ()
    manifest_sha256: str | None = None
    profile_sha256: str | None = None
    warnings: tuple[str, ...] = ()
    chart_calibration: dict[str, Any] | None = None
    recipe_transfer: dict[str, Any] | None = None
    source_raw: dict[str, Any] | None = None
    capture: dict[str, Any] | None = None
    radiometry: dict[str, Any] | None = None
    artifacts: dict[str, Any] | None = None
    proxy_steps: tuple[StepExecutionRecord, ...] | None = None
