"""Reactive Qt session state for the Scientific RAW GUI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from PySide6.QtCore import QObject, Signal

from scientific_raw.calibration import CalibrationResolution
from scientific_raw.decoders import RawInspectionReport


@dataclass
class DevelopParameters:
    """UI-editable parameters mapped to scientific_raw workflows."""

    mode: Literal["strict", "standard", "experimental"] = "strict"
    wb_mode: Literal["evaluator", "measured", "camera"] = "evaluator"
    target_cct: float = 5500.0
    tint: float = 0.0
    apply_hue_sat_map: bool = True
    apply_look_table: bool = False
    apply_tone_curve: bool = False

    demosaicing: str = "malvar2004"
    demosaicing_params: dict[str, Any] = field(default_factory=dict)

    denoise_enabled: bool = False
    denoise_radius: int = 1
    denoise_strength: float = 1.0

    lca_enabled: bool = False
    lca_domain: Literal["cfa", "rgb"] = "cfa"

    exposure_ev: float = 0.0
    exposure_authorized: bool = False

    target_dtype: Literal["float64", "float32"] = "float64"

    output_format: Literal["tiff", "jpeg"] = "tiff"
    color_space: Literal[
        "xyz_d50",
        "srgb_linear",
        "srgb",
        "adobe_rgb_linear",
        "adobe_rgb",
        "prophoto_linear",
        "prophoto",
    ] = "xyz_d50"
    encoding: Literal["float32", "uint16", "uint8"] = "float32"
    jpeg_quality: int = 95
    export_report_json: bool = True


class GuiSessionState(QObject):
    """Centralized Qt state container emitting granular change signals."""

    raw_loaded = Signal(object)  # RawInspectionReport | None
    calibration_updated = Signal(object)  # CalibrationResolution | None
    params_changed = Signal()
    preview_requested = Signal()
    status_message = Signal(str)
    warning_occurred = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.raw_path: Path | None = None
        self.manifest_path: Path | None = None
        self.profile_path: Path | None = None
        self.inspection: RawInspectionReport | None = None
        self.calibration: CalibrationResolution | None = None
        self.chart_neutral: tuple[float, float, float] | None = None
        self.chart_tone_nodes: tuple[tuple[float, ...], tuple[float, ...]] | None = None
        self.chart_exposure_gain: float | None = None
        self.chart_wb_evidence: dict[str, Any] | None = None
        self.chart_tone_evidence: dict[str, Any] | None = None
        self.params = DevelopParameters()

    def set_raw_inspection(self, path: Path, report: RawInspectionReport) -> None:
        """Store loaded RAW path and inspection report."""
        self.raw_path = path
        self.inspection = report
        self.raw_loaded.emit(report)
        self.preview_requested.emit()

    def set_calibration(self, resolution: CalibrationResolution | None) -> None:
        """Store validated calibration resolution."""
        self.calibration = resolution
        self.calibration_updated.emit(resolution)
        self.preview_requested.emit()

    def notify_params_changed(self, *, refresh_preview: bool = True) -> None:
        """Notify listeners that processing parameters changed."""
        self.params_changed.emit()
        if refresh_preview:
            self.preview_requested.emit()
