"""Session state and allowed values shared by the parts of the agent controller."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scientific_raw.calibration import CalibrationResolution
from scientific_raw.decoders import RawInspectionReport
from scientific_raw.execution.tasks import (
    TaskCoordinator,
)
from scientific_raw.scratch import ScratchSession

if TYPE_CHECKING:
    from scientific_raw.gui.state import DevelopParameters


VALID_MODES: tuple[str, ...] = ("strict", "standard")


VALID_WB_MODES: tuple[str, ...] = ("evaluator", "measured", "camera")


VALID_DEMOSAICING: tuple[str, ...] = (
    "malvar2004",
    "bilinear",
    "superpixel",
    "menon2007",
    "mlri",
    "dlmmse2005",
    "ari",
    "dcb",
    "ahd",
    "vng4",
)


VALID_LCA_DOMAINS: tuple[str, ...] = ("cfa",)


VALID_DTYPES: tuple[str, ...] = ("float64", "float32")


VALID_OUTPUT_FORMATS: tuple[str, ...] = ("tiff", "jpeg")


VALID_COLOR_SPACES: tuple[str, ...] = (
    "xyz_d50",
    "srgb_linear",
    "srgb",
    "adobe_rgb_linear",
    "adobe_rgb",
    "prophoto_linear",
    "prophoto",
)


VALID_ENCODINGS: tuple[str, ...] = ("float32", "uint16", "uint8")


def _default_develop_parameters() -> DevelopParameters:
    from scientific_raw.gui.state import DevelopParameters

    return DevelopParameters()


@dataclass
class HeadlessSessionState:
    """Pure-Python session container mirroring GuiSessionState for standalone MCP usage."""

    raw_path: Path | None = None
    scratch: ScratchSession = field(default_factory=ScratchSession)
    manifest_path: Path | None = None
    cal_discovery: dict[str, Any] | None = None
    calibration_validation_pending: bool = False
    tasks: TaskCoordinator = field(default_factory=TaskCoordinator)
    profile_path: Path | None = None
    inspection: RawInspectionReport | None = None
    calibration: CalibrationResolution | None = None
    recipe_authorization: Any | None = None
    chart_neutral: tuple[float, float, float] | None = None
    chart_tone_nodes: tuple[tuple[float, ...], tuple[float, ...]] | None = None
    chart_exposure_gain: float | None = None
    chart_wb_evidence: dict[str, Any] | None = None
    chart_tone_evidence: dict[str, Any] | None = None
    params: DevelopParameters = field(default_factory=_default_develop_parameters)
    logs: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    noise_analysis: dict[str, Any] | None = None
    noise_analysis_status: str = "unavailable"
    noise_analysis_error: str | None = None
    noise_analysis_context: dict[str, Any] | None = None
    noise_revision: int = 0
    last_export_report: dict[str, Any] | None = None
    last_export_context: dict[str, Any] | None = None
    detail_analysis: Any | None = None
    detail_status: str = "unavailable"
    detail_error: str | None = None
