"""Reactive Qt session state for the Scientific RAW GUI."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
from typing import Any, Literal

from PySide6.QtCore import QObject, Signal

from scientific_raw.calibration import CalibrationResolution
from scientific_raw.decoders import RawInspectionReport


@dataclass
class DevelopParameters:
    """UI-editable parameters mapped to scientific_raw workflows."""

    mode: Literal["strict", "standard"] = "strict"
    wb_mode: Literal["evaluator", "measured", "camera"] = "evaluator"
    apply_hue_sat_map: bool = True
    apply_look_table: bool = False
    apply_tone_curve: bool = False

    demosaicing: str = "malvar2004"
    demosaicing_params: dict[str, Any] = field(default_factory=dict)

    denoise_enabled: bool = False
    denoise_radius: int = 10
    denoise_strength: float = 0.3
    denoise_h: float = 0.8
    denoise_patch_size: int = 5
    denoise_source: Literal["AUTO", "MANIFEST", "MANUAL"] = "AUTO"
    denoise_backend: Literal["cpu", "gpu"] = "cpu"
    denoise_sigma_r: float = 0.0
    denoise_sigma_g1: float = 0.0
    denoise_sigma_g2: float = 0.0
    denoise_sigma_b: float = 0.0
    denoise_signal_min: float = 0.0
    denoise_signal_max: float = 1.0

    lca_enabled: bool = False
    lca_domain: Literal["cfa"] = "cfa"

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
    export_report_json: bool = False


def noise_options_from_parameters(params: DevelopParameters) -> dict[str, Any] | None:
    """Convert explicit GUI settings to a serializable noise request."""
    if not params.denoise_enabled:
        return None
    if type(params.denoise_radius) is not int or not 0 <= params.denoise_radius <= 18 or params.denoise_radius % 2:
        raise ValueError("El radio CFA debe ser un entero par no negativo")
    if (isinstance(params.denoise_strength, bool) or not isinstance(params.denoise_strength, (int, float))
            or not math.isfinite(params.denoise_strength) or not 0 <= params.denoise_strength <= 1):
        raise ValueError("La intensidad debe estar entre 0 y 1")
    if not math.isfinite(params.denoise_h) or not 0.1 <= params.denoise_h <= 4:
        raise ValueError("La selectividad h debe estar entre 0.1 y 4")
    if type(params.denoise_patch_size) is not int or not 1 <= params.denoise_patch_size <= 31 or params.denoise_patch_size % 2 != 1:
        raise ValueError("El tamaño del bloque RAW debe ser impar entre 1 y 31")
    if params.denoise_source not in ("AUTO", "MANIFEST", "MANUAL"):
        raise ValueError("Origen de ruido no válido")
    if params.denoise_backend not in ("cpu", "gpu"):
        raise ValueError("Backend de ruido no válido")
    opts: dict[str, Any] = {"enabled": True, "authorized": True,
                            "source": params.denoise_source, "strength": params.denoise_strength,
                            "search_radius_raw": params.denoise_radius, "backend": params.denoise_backend,
                            "h": params.denoise_h, "patch_size_raw": params.denoise_patch_size}
    if params.denoise_source == "MANUAL":
        if (not math.isfinite(params.denoise_signal_min) or not math.isfinite(params.denoise_signal_max)
                or not 0 <= params.denoise_signal_min < params.denoise_signal_max <= 16):
            raise ValueError("El rango manual de señal debe ser creciente y no negativo")
        sigmas = (params.denoise_sigma_r, params.denoise_sigma_g1,
                  params.denoise_sigma_g2, params.denoise_sigma_b)
        if any(isinstance(s, bool) or not isinstance(s, (int, float)) or not math.isfinite(s) or not 0 <= s <= 1 for s in sigmas):
            raise ValueError("Cada sigma manual debe estar entre 0 y 1")
        opts["manual_model"] = {"model_type": "gaussian_constant", "channels": {
            p: {"variance": float(sigma)**2,
                "usable_range": [float(params.denoise_signal_min), float(params.denoise_signal_max)]}
            for p, sigma in zip(("R", "G1", "G2", "B"), sigmas, strict=True)}}
    return opts


class GuiSessionState(QObject):
    """Centralized Qt state container emitting granular change signals."""

    raw_loaded = Signal(object)  # RawInspectionReport | None
    calibration_updated = Signal(object)  # CalibrationResolution | None
    params_changed = Signal()
    preview_requested = Signal()
    status_message = Signal(str)
    warning_occurred = Signal(str)
    error_occurred = Signal(str)
    noise_diagnostics_ready = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        from scientific_raw.scratch import ScratchSession

        self.scratch = ScratchSession()
        self.raw_path: Path | None = None
        self.manifest_path: Path | None = None
        self.profile_path: Path | None = None
        self.inspection: RawInspectionReport | None = None
        self.calibration: CalibrationResolution | None = None
        self.recipe_authorization: Any | None = None
        self.chart_neutral: tuple[float, float, float] | None = None
        self.chart_tone_nodes: tuple[tuple[float, ...], tuple[float, ...]] | None = None
        self.chart_exposure_gain: float | None = None
        self.chart_wb_evidence: dict[str, Any] | None = None
        self.chart_tone_evidence: dict[str, Any] | None = None
        self.noise_chart_regions: tuple[Any, ...] = ()
        self.noise_chart_capture_sha256: str | None = None
        self.noise_revision = 0
        self.noise_analysis: dict[str, Any] | None = None
        self.noise_analysis_status = "unavailable"
        self.noise_analysis_error: str | None = None
        self.noise_analysis_context: dict[str, Any] | None = None
        self.last_export_report: dict[str, Any] | None = None
        self.last_export_context: dict[str, Any] | None = None
        self.params = DevelopParameters()

    def set_raw_inspection(self, path: Path, report: RawInspectionReport) -> None:
        """Store loaded RAW path and inspection report."""
        self.scratch.rotate()
        if self.recipe_authorization is not None:
            self.manifest_path = None
            self.profile_path = None
            self.calibration = None
            self.chart_neutral = None
            self.chart_tone_nodes = None
            self.chart_exposure_gain = None
            self.chart_wb_evidence = None
            self.chart_tone_evidence = None
            self.params = DevelopParameters()
        self.raw_path = path
        self.recipe_authorization = None
        self.inspection = report
        self.noise_chart_regions = ()
        self.noise_chart_capture_sha256 = None
        self.last_export_report = None
        self.last_export_context = None
        self.invalidate_noise_diagnostics()
        self.raw_loaded.emit(report)
        self.preview_requested.emit()

    def set_calibration(self, resolution: CalibrationResolution | None) -> None:
        """Store validated calibration resolution."""
        self.calibration = resolution
        self.invalidate_noise_diagnostics()
        self.calibration_updated.emit(resolution)
        self.preview_requested.emit()

    def notify_params_changed(self, *, refresh_preview: bool = True) -> None:
        """Notify listeners that processing parameters changed."""
        self.invalidate_noise_diagnostics()
        self.params_changed.emit()
        if refresh_preview:
            self.preview_requested.emit()

    def invalidate_noise_diagnostics(self) -> None:
        self.noise_revision += 1
        self.noise_analysis = None
        self.noise_analysis_status = "stale"
        self.noise_analysis_error = None
        self.noise_analysis_context = None
        self.noise_diagnostics_ready.emit(None)
