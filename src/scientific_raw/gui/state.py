"""Reactive Qt session state for the Scientific RAW GUI."""

from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from PySide6.QtCore import QObject, Signal

from scientific_raw.calibration import CalibrationResolution
from scientific_raw.core.crop import crop_from_parameters, set_crop_parameters
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.decoders import RawInspectionReport
from scientific_raw.execution.device import compute_device
from scientific_raw.i18n import tr_ui
from scientific_raw.optics.lens_manual import MANUAL_PARAMS

_CTX_STATE = "GuiState"


@dataclass
class DevelopParameters:
    """UI-editable parameters mapped to scientific_raw workflows."""

    mode: Literal["strict", "standard"] = "strict"
    wb_mode: Literal["evaluator", "measured", "camera"] = "evaluator"
    color_source: Literal["auto", "cal", "dcp", "catalog"] = "auto"
    apply_hue_sat_map: bool = True
    apply_look_table: bool = False
    apply_tone_curve: bool = False
    apply_baseline_exposure: bool = False

    demosaicing: str = "malvar2004"
    demosaicing_params: dict[str, Any] = field(default_factory=dict)

    denoise_radius: int = 10
    denoise_strength: float = 0.3
    denoise_h: float = 0.8
    denoise_patch_size: int = 5
    denoise_source: Literal["AUTO", "MANIFEST", "MANUAL", "EXTERNAL"] = "AUTO"
    denoise_catalog: bool = False
    denoise_sigma_r: float = 0.0
    denoise_sigma_g1: float = 0.0
    denoise_sigma_g2: float = 0.0
    denoise_sigma_b: float = 0.0
    denoise_signal_min: float = 0.0
    denoise_signal_max: float = 1.0

    lca_enabled: bool = False
    lca_domain: Literal["cfa"] = "cfa"
    lca_method: Literal["auto", "manual"] = "auto"
    lca_red_1: float = 0.0  # manual displacement at the corner, in pixels: r, r^3 and r^5 terms
    lca_red_3: float = 0.0
    lca_red_5: float = 0.0
    lca_blue_1: float = 0.0
    lca_blue_3: float = 0.0
    lca_blue_5: float = 0.0

    lens_enabled: bool = False  # loading a CAL or a lens never corrects by itself
    lens_source: Literal["auto", "cal", "catalog", "manual"] = "auto"
    # Manual geometry and vignetting; radii normalised by the semi-diagonal.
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
    # Where the profile aberration comes from; "lens_source" follows the geometry.
    tca_source: Literal["lens_source", "auto", "cal", "catalog"] = "lens_source"
    # One switch per tab of the Optics panel.
    aberration_apply: bool = False
    distortion_apply: bool = False
    lens_distortion: bool = True
    lens_tca: bool = True
    lens_vignetting: bool = True

    exposure_ev: float = 0.0

    # Clockwise quarter turns added to the capture orientation; screen and export only.
    rotate_quarter_turns: int = 0
    # Rectangle of the sensor image that is shown and exported, as fractions of its size.
    crop_enabled: bool = False
    crop_left: float = 0.0
    crop_top: float = 0.0
    crop_width: float = 1.0
    crop_height: float = 1.0

    sharpen_amount: float = 0.0  # 0 leaves the development untouched
    sharpen_method: Literal["multiscale"] = "multiscale"
    sharpen_radius: float = 1.0
    sharpen_noise_threshold: float = 2.0
    sharpen_halo_limit: float = 0.8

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
    export_report_json: bool = True  # Kept for old recipes; the sidecar is always written.


def lca_active(params: DevelopParameters) -> bool:
    return bool(params.lca_enabled and params.aberration_apply)


def lca_options_from_parameters(params: DevelopParameters) -> dict[str, Any] | None:
    """Manual LCA request to apply; ``None`` when the correction is off or automatic."""
    return manual_lca_request(params) if lca_active(params) else None


def manual_lca_request(params: DevelopParameters) -> dict[str, Any] | None:
    """Manual LCA request, applied or only analysed; ``None`` unless the source is manual."""
    if not params.lca_enabled or params.lca_method != "manual":
        return None
    return {
        "mode": "manual",
        "corner_px": {
            "red": [params.lca_red_1, params.lca_red_3, params.lca_red_5],
            "blue": [params.lca_blue_1, params.lca_blue_3, params.lca_blue_5],
        },
    }


def lens_options_from_parameters(params: DevelopParameters) -> dict[str, Any] | None:
    """Lens correction request; ``None`` unless authorized with a component and something to apply."""
    from scientific_raw.optics.lens_catalog import lens_request
    from scientific_raw.optics.lens_manual import manual_values
    from scientific_raw.optics.selection import applied_lens_components

    if not params.lens_enabled:
        return None
    components = applied_lens_components(
        distortion=params.lens_distortion,
        chromatic=params.lens_tca,
        vignetting=params.lens_vignetting,
        aberration_apply=params.aberration_apply,
        distortion_apply=params.distortion_apply,
    )
    return lens_request(
        params.lens_source, params.lens_id, components, manual_values(params), params.tca_source
    )


def sharpen_options_from_parameters(params: DevelopParameters) -> dict[str, Any] | None:
    """Sharpening request; ``None`` in strict mode or with amount 0."""
    from scientific_raw.detail.sharpen import SharpenSettings

    if params.mode != "standard":
        return None
    try:
        settings = SharpenSettings(
            amount=params.sharpen_amount,
            method=params.sharpen_method,
            radius=params.sharpen_radius,
            noise_threshold=params.sharpen_noise_threshold,
            halo_limit=params.sharpen_halo_limit,
        )
    except ScientificRawError as exc:
        raise ValueError(
            tr_ui(
                _CTX_STATE, "state.err_sharpen_settings", "Invalid sharpening settings: {error}"
            ).format(error=exc.message)
        ) from exc
    if settings.amount == 0:
        return None
    return {**asdict(settings), "authorized": True}


def noise_options_from_parameters(params: DevelopParameters) -> dict[str, Any] | None:
    """Noise request for calibrated mode; strict mode never denoises."""
    if params.mode != "standard":
        return None
    if (
        type(params.denoise_radius) is not int
        or not 0 <= params.denoise_radius <= 18
        or params.denoise_radius % 2
    ):
        raise ValueError(
            tr_ui(
                _CTX_STATE, "state.err_cfa_radius", "CFA radius must be a non-negative even integer"
            )
        )
    if (
        isinstance(params.denoise_strength, bool)
        or not isinstance(params.denoise_strength, (int, float))
        or not math.isfinite(params.denoise_strength)
        or not 0 <= params.denoise_strength <= 1
    ):
        raise ValueError(
            tr_ui(_CTX_STATE, "state.err_strength_range", "Strength must be between 0 and 1")
        )
    if not math.isfinite(params.denoise_h) or not 0.1 <= params.denoise_h <= 4:
        raise ValueError(
            tr_ui(_CTX_STATE, "state.err_h_range", "Selectivity h must be between 0.1 and 4")
        )
    if (
        type(params.denoise_patch_size) is not int
        or not 1 <= params.denoise_patch_size <= 31
        or params.denoise_patch_size % 2 != 1
    ):
        raise ValueError(
            tr_ui(
                _CTX_STATE,
                "state.err_patch_size",
                "RAW patch size must be an odd integer between 1 and 31",
            )
        )
    if params.denoise_source not in ("AUTO", "MANIFEST", "MANUAL", "EXTERNAL"):
        raise ValueError(tr_ui(_CTX_STATE, "state.err_noise_source", "Invalid noise source"))
    opts: dict[str, Any] = {
        "enabled": True,
        "authorized": True,
        "source": params.denoise_source,
        "strength": params.denoise_strength,
        "search_radius_raw": params.denoise_radius,
        "backend": compute_device(),
        "h": params.denoise_h,
        "patch_size_raw": params.denoise_patch_size,
    }
    if params.denoise_catalog or params.denoise_source == "EXTERNAL":
        opts["catalog"] = True
    elif params.denoise_source == "AUTO":
        opts["catalog"] = "downloaded"  # no connection; denoise_catalog also allows one
    if params.denoise_source == "MANUAL":
        if (
            not math.isfinite(params.denoise_signal_min)
            or not math.isfinite(params.denoise_signal_max)
            or not 0 <= params.denoise_signal_min < params.denoise_signal_max <= 16
        ):
            raise ValueError(
                tr_ui(
                    _CTX_STATE,
                    "state.err_signal_range",
                    "Manual signal range must be increasing and non-negative",
                )
            )
        sigmas = (
            params.denoise_sigma_r,
            params.denoise_sigma_g1,
            params.denoise_sigma_g2,
            params.denoise_sigma_b,
        )
        if any(
            isinstance(s, bool)
            or not isinstance(s, (int, float))
            or not math.isfinite(s)
            or not 0 <= s <= 1
            for s in sigmas
        ):
            raise ValueError(
                tr_ui(
                    _CTX_STATE, "state.err_sigma_range", "Each manual sigma must be between 0 and 1"
                )
            )
        opts["manual_model"] = {
            "model_type": "gaussian_constant",
            "channels": {
                p: {
                    "variance": float(sigma) ** 2,
                    "usable_range": [
                        float(params.denoise_signal_min),
                        float(params.denoise_signal_max),
                    ],
                }
                for p, sigma in zip(("R", "G1", "G2", "B"), sigmas, strict=True)
            },
        }
    return opts


def engine_color_source(state: Any) -> str:
    """The color source preview, diagnostics and export ask the engine for, for any session state."""
    from scientific_raw.workflows.inputs import session_color_source

    report = state.inspection
    return session_color_source(
        state.params.color_source,
        manifest_path=state.manifest_path,
        profile_path=state.profile_path,
        make=getattr(report, "camera_make", None),
        model=getattr(report, "camera_model", None),
        mode=state.params.mode,
    )


def session_develop_arguments(
    state: Any, params: DevelopParameters | None = None
) -> dict[str, Any]:
    """Arguments of ``develop_raw_service`` that describe what the session would develop.

    The window export, the agent export, HFP, the loupe and the detail analysis all start
    here, so they cannot drift apart. Each caller adds only what is its own: paths, output
    format, encoding, cancellation and metrics. Values are copies, so a worker may use them
    while the session changes. ``params`` replaces ``state.params`` when already snapshot.
    """
    p = deepcopy(state.params if params is None else params)
    evidence = {
        "wb": deepcopy(state.chart_wb_evidence),
        "tone": deepcopy(state.chart_tone_evidence),
    }
    arguments: dict[str, Any] = {
        "manifest_path": state.manifest_path,
        "profile_path": state.profile_path,
        "color_source": engine_color_source(state),
        "demosaicing": p.demosaicing,
        "demosaicing_params": p.demosaicing_params,
        "lca_enabled": lca_active(p),
        "lca_options": lca_options_from_parameters(p),
        "lens_options": lens_options_from_parameters(p),
        "noise_options": noise_options_from_parameters(p),
        "noise_chart_regions": deepcopy(getattr(state, "noise_chart_regions", ())),
        "noise_chart_capture_sha256": getattr(state, "noise_chart_capture_sha256", None),
        "mode": p.mode,
        "wb_mode": p.wb_mode,
        "apply_hue_sat_map": p.apply_hue_sat_map,
        "apply_look_table": p.apply_look_table,
        "apply_tone_curve": p.apply_tone_curve,
        "apply_baseline_exposure": p.apply_baseline_exposure,
        "exposure_ev": p.exposure_ev,
        "rotate_quarter_turns": p.rotate_quarter_turns,
        "crop": crop_from_parameters(p),
        "sharpen_options": sharpen_options_from_parameters(p),
        "camera_neutral_override": deepcopy(state.chart_neutral),
        "chart_tone_nodes": deepcopy(state.chart_tone_nodes),
        "chart_exposure_gain": state.chart_exposure_gain,
        "chart_evidence": evidence if any(evidence.values()) else None,
        "color_space": p.color_space,
        "target_dtype": p.target_dtype,
        "backend": compute_device(),
    }
    authorization = getattr(state, "recipe_authorization", None)
    if authorization:
        arguments["recipe_authorization"] = deepcopy(authorization)
    return arguments


def use_camera_wb_without_neutral(state: Any) -> bool:
    """Switch to camera WB when the active color source has no neutral of its own."""
    source = engine_color_source(state)
    without_cal = (
        source == "dcp"
        or source == "catalog"
        or (source == "auto" and state.manifest_path is None and state.profile_path is not None)
    )
    if not without_cal or state.params.wb_mode not in ("evaluator", "measured"):
        return False
    state.params.wb_mode = "camera"
    return True


class GuiSessionState(QObject):
    """Centralized Qt state container emitting granular change signals."""

    raw_loaded = Signal(object)  # RawInspectionReport | None
    calibration_updated = Signal(object)  # CalibrationResolution | None
    params_changed = Signal()
    framing_changed = Signal()  # crop or turns: nothing is developed or measured again
    preview_requested = Signal()
    status_message = Signal(object)  # keeps the message key for the evidence
    warning_occurred = Signal(object)
    error_occurred = Signal(str)
    noise_diagnostics_ready = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        from scientific_raw.scratch import ScratchSession

        self.scratch = ScratchSession()
        self.raw_path: Path | None = None
        self.manifest_path: Path | None = None
        self.cal_discovery: dict[str, Any] | None = None
        self.calibration_validation_pending = False
        from scientific_raw.execution.tasks import TaskCoordinator

        self.tasks = TaskCoordinator()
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
        # Detail analysis shown in the Detail tab; the same fields exist headless for MCP.
        self.detail_analysis: Any | None = None
        self.detail_status = "unavailable"
        self.detail_error: str | None = None
        self.params = DevelopParameters()
        self.lens_draft = False  # a slider is being dragged: the preview may be coarse
        # RAW whose automatic aberration estimate was asked for and is not applied yet.
        self.lca_estimate_for: Path | None = None
        # How the crop is being edited on screen; neither is part of a recipe.
        self.crop_editing = False
        self.crop_ratio_key = "free"
        self._crop_before_edit: tuple[float, float, float, float] | None = None

    def set_raw_inspection(self, path: Path, report: RawInspectionReport) -> None:
        """Store loaded RAW path and inspection report."""
        self.scratch.rotate()
        previous = self.inspection
        if previous is not None and (previous.camera_model, previous.capture.lens_model) != (
            report.camera_model,
            report.capture.lens_model,
        ):
            # A lens chosen for another camera or lens must be chosen again.
            self.params.lens_id = ""
            for name in ("red", "blue"):  # measured by hand on the previous lens
                for term in (1, 3, 5):
                    setattr(self.params, f"lca_{name}_{term}", 0.0)
            for name, (_, _, _, default) in MANUAL_PARAMS.items():
                setattr(self.params, name, default)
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
        if previous is not None and previous.file_sha256 != report.file_sha256:
            self.params.rotate_quarter_turns = 0  # framing belongs to the image it was set on
            set_crop_parameters(self.params, None)
        if previous is None or previous.file_sha256 != report.file_sha256:
            self.crop_editing = False
            self.crop_ratio_key = "free"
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

    def engine_color_source(self) -> str:
        return engine_color_source(self)

    def has_color_inputs(self) -> bool:
        return (
            self.manifest_path is not None
            or self.profile_path is not None
            or self.engine_color_source() == "catalog"
        )

    def set_calibration(self, resolution: CalibrationResolution | None) -> None:
        """Store validated calibration resolution."""
        self.calibration = resolution
        self.invalidate_noise_diagnostics()
        self.calibration_updated.emit(resolution)
        self.preview_requested.emit()

    def set_quarter_turns(self, quarter_turns: int) -> None:
        """Turn what is shown and exported; nothing is developed or measured again."""
        turns = quarter_turns % 4
        if turns != self.params.rotate_quarter_turns:
            self.params.rotate_quarter_turns = turns
            self.framing_changed.emit()

    def sensor_size(self) -> tuple[int, int] | None:
        """Width and height of the sensor image of the loaded capture."""
        geometry = getattr(self.inspection, "geometry", None)
        return None if geometry is None else geometry.visible_size

    def set_crop(self, crop: tuple[float, float, float, float] | None) -> None:
        """Keep a rectangle of fractions of the sensor, or the whole image."""
        if crop == crop_from_parameters(self.params):
            return
        set_crop_parameters(self.params, crop)
        self.framing_changed.emit()

    def set_crop_editing(self, editing: bool, *, keep: bool = True) -> None:
        """Enter or leave the crop editor; ``keep=False`` restores the crop it started with."""
        if editing == self.crop_editing:
            return
        self.crop_editing = editing
        if editing:
            self._crop_before_edit = crop_from_parameters(self.params)
        elif not keep:
            set_crop_parameters(self.params, self._crop_before_edit)
        self.framing_changed.emit()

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
