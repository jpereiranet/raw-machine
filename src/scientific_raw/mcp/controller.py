"""UI-agnostic and Qt-synchronizable control plane for Scientific RAW MCP AI agents."""

from __future__ import annotations

import base64
import hashlib
import io
import threading
from collections.abc import Callable
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

import numpy as np

from scientific_raw.auth.manager import KnowledgeAuthManager
from scientific_raw.calibration import CalibrationResolution
from scientific_raw.calibration.source_pairing import (
    accept_discovered_cal,
    add_manifest,
    add_profile,
    dcp_relation,
)
from scientific_raw.catalog.snapshot import catalog_color_status
from scientific_raw.color.rendering import active_layers
from scientific_raw.color.tone_source_status import active_tone_source, tone_source_status
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.output_guard import ensure_outputs_preserve_sources
from scientific_raw.decoders import RawInspectionReport
from scientific_raw.detail.sharpen import LIMITS as SHARPEN_LIMITS
from scientific_raw.detail.sharpen import METHODS as SHARPEN_METHODS
from scientific_raw.execution.device import (
    COMPUTE_DEVICES,
    compute_device,
    device_report,
    set_preferred_device,
)
from scientific_raw.execution.tasks import (
    CHART_MEASURE,
    CHART_TONE,
    CHART_WB,
    EXPORT,
    PREVIEW,
    TaskCoordinator,
)
from scientific_raw.mcp.exceptions import (
    McpParameterError,
    McpPreconditionError,
    ScientificRawMcpError,
)
from scientific_raw.mcp.schemas import ToolResultEnvelope
from scientific_raw.measurement.catalog import Catalog, load_catalog, neutral_patch_ids
from scientific_raw.measurement.cgats import CgatsTable, read_cgats
from scientific_raw.measurement.chart_detection import detect_colour_checker_classic
from scientific_raw.measurement.chart_geometry import (
    CHART_ORIENTATIONS,
    PatchRegion,
    footprint_needs_transpose,
    oriented_aspect_ratio,
    rotated_chart_regions,
    transpose_corners,
)
from scientific_raw.measurement.color_readings import preview_patch_color
from scientific_raw.measurement.reference_color import (
    LabReference,
    cgats_reference,
    delta_e_for_xyz,
    manifest_reference,
    xyz_to_lab,
)
from scientific_raw.measurement.regions import measure_cfa
from scientific_raw.measurement.tonal import ExposureDiagnostic
from scientific_raw.noise.source_status import noise_source_status
from scientific_raw.optics.cal_lens import CAL_LENS_ID, lens_block_of_file, lens_name
from scientific_raw.optics.lca_manual import MANUAL_LIMIT_PX
from scientific_raw.optics.lens_catalog import catalog_lens_id
from scientific_raw.optics.lens_manual import MANUAL_PARAMS
from scientific_raw.optics.source_status import lens_source_status
from scientific_raw.provenance.develop_recipe import (
    recipe_catalog_snapshot,
    upgrade_recipe_parameters,
)
from scientific_raw.scratch import ScratchSession, save_directory, validate_directory
from scientific_raw.workflows import (
    build_default_registry,
    develop_raw_service,
    inspect_raw_service,
    validate_calibration_service,
)
from scientific_raw.workflows.pipeline import (
    discover_adjacent_cal,
    session_color_source,
    write_report_sidecar,
)

if TYPE_CHECKING:
    from scientific_raw.gui.preview_service import PreviewResult, PreviewService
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


def _default_catalog_path() -> Path:
    return Path(str(files("scientific_raw.measurement").joinpath("card_catalog.json")))


def inspect_operator_catalog() -> list[dict[str, Any]]:
    """Return metadata and parameter schemas for all registered scientific operators."""
    reg = build_default_registry()
    return [desc.model_dump(mode="json") for desc in reg.list_descriptors()]


class ScientificRawAgentController:
    """High-level orchestrator exposing Scientific RAW workflows to MCP tools and GUI bridges."""

    def __init__(
        self,
        session: Any | None = None,
        *,
        preview_service: PreviewService | None = None,
        auth_manager: KnowledgeAuthManager | None = None,
        ui_sync_callback: Callable[[str, dict[str, Any]], None] | None = None,
        ui_highlight_callback: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        ui_list_elements_callback: Callable[[str | None], list[dict[str, str]]] | None = None,
        ui_window_provider: Callable[[], Any] | None = None,
        batch_manager: Any | None = None,
    ) -> None:
        self.session: Any = session if session is not None else HeadlessSessionState()
        if preview_service is None:
            from scientific_raw.gui.preview_service import PreviewService

            self.preview_service: PreviewService = PreviewService()
        else:
            self.preview_service = preview_service
        self.auth_manager = auth_manager
        self._ui_sync_callback = ui_sync_callback
        self._ui_highlight_callback = ui_highlight_callback
        self._ui_list_elements_callback = ui_list_elements_callback
        self._ui_window_provider = ui_window_provider

        # Headless chart & preview fallback caches (used when no GUI window is attached)
        self._headless_catalog: Catalog | None = None
        self._headless_chart_id: str | None = None
        self._headless_orientation = 0
        self._headless_corners: np.ndarray | None = None
        self._headless_cgats_path: Path | None = None
        self._headless_cgats_table: CgatsTable | None = None
        self._headless_preview: PreviewResult | None = None
        self._headless_loupe: Any = None
        self._headless_hfp: Any = None
        self._headless_hfp_revision: int | None = None
        self._headless_hfp_diagnostic: dict[str, Any] | None = None
        self._headless_patches: tuple[PatchRegion, ...] = ()
        self._headless_measurements: list[tuple[str, dict[str, Any], dict[str, Any]]] | None = None
        self._headless_reference: LabReference | None = None
        self._headless_neutral_ids: tuple[str, ...] = ()
        self._headless_wb_candidate: tuple[float, float, float] | None = None
        self._headless_wb_evidence: dict[str, Any] | None = None
        self._headless_tone_candidate: Any = None
        self._headless_tone_evidence: dict[str, Any] | None = None
        self._headless_tone_model: Literal["pchip", "scalar_gain"] = "pchip"
        self._headless_color_space: Literal["srgb", "adobe_rgb", "prophoto"] = "srgb"
        self._last_export_report: dict[str, Any] | None = None
        self._headless_noise_token: Any = None
        self._last_batch_audit: tuple[Path, Any] | None = None
        self._headless_noise_generation = 0
        self._noise_lock = threading.RLock()
        self._headless_detail_token: Any = None
        self._detail_lock = threading.RLock()
        if batch_manager is None:
            from scientific_raw.batch.manager import BatchJobManager

            self.batch_manager: BatchJobManager = BatchJobManager()
        else:
            self.batch_manager = batch_manager

    def _invalidate_headless_noise(self) -> None:
        if self._window() is not None:
            return
        with self._noise_lock:
            if self._headless_noise_token is not None:
                self._headless_noise_token.cancel()
            self._headless_noise_generation += 1
            self.session.noise_revision += 1
            self.session.noise_analysis = None
            self.session.noise_analysis_status = "stale"
            self.session.noise_analysis_error = None
            self.session.noise_analysis_context = None

    def _window(self) -> Any | None:
        if self._ui_window_provider is not None:
            return self._ui_window_provider()
        return None

    def _notify_ui(self, action: str, payload: dict[str, Any] | None = None) -> None:
        if self._ui_sync_callback is not None:
            self._ui_sync_callback(action, dict(payload or {}))

    def _envelope(
        self,
        *,
        action: str,
        stage: str,
        summary: str,
        data: dict[str, Any] | None = None,
        warnings: tuple[str, ...] | list[str] = (),
        ok: bool = True,
    ) -> dict[str, Any]:
        return ToolResultEnvelope(
            ok=ok,
            action=action,
            stage=stage,
            summary=summary,
            data=dict(data or {}),
            warnings=tuple(warnings),
            mode=str(self.session.params.mode),
        ).to_dict()

    def _get_catalog(self) -> Catalog:
        win = self._window()
        if win is not None and win.chart_controls.catalog is not None:
            return cast(Catalog, win.chart_controls.catalog)
        if self._headless_catalog is None:
            self._headless_catalog = load_catalog(_default_catalog_path())
        return self._headless_catalog

    def _record_log(self, message: str) -> None:
        win = self._window()
        if win is not None and hasattr(win, "_log"):
            win._log(f"[MCP] {message}")
        elif hasattr(self.session, "logs"):
            self.session.logs.append(message)

    def _current_calibration_summary(self) -> dict[str, Any] | None:
        cal: CalibrationResolution | None = self.session.calibration
        if cal is None:
            return None
        return cal.model_dump(mode="json")

    def _current_inspection_summary(self) -> dict[str, Any] | None:
        insp: RawInspectionReport | None = self.session.inspection
        if insp is None:
            return None
        return insp.model_dump(mode="json")

    def get_session_overview(self) -> dict[str, Any]:
        """Return a complete JSON-safe snapshot of the current Scientific RAW session."""
        win = self._window()
        params = asdict(self.session.params)
        chart_id = (
            win.chart_controls.chart_combo.currentData()
            if win is not None
            else self._headless_chart_id
        )
        cgats_path = win.chart_controls.cgats_path if win is not None else self._headless_cgats_path
        patches = win._chart_patches if win is not None else self._headless_patches
        preview = win._latest_preview if win is not None else self._headless_preview
        has_measurements = (
            bool(win._has_chart_measurements)
            if win is not None
            else self._headless_measurements is not None
        )
        has_wb_cand = (
            win._wb_candidate is not None
            if win is not None
            else self._headless_wb_candidate is not None
        )
        has_tone_cand = (
            win._tone_candidate is not None
            if win is not None
            else self._headless_tone_candidate is not None
        )
        kb_auth = (
            self.auth_manager.get_snapshot().to_dict() if self.auth_manager is not None else None
        )
        data: dict[str, Any] = {
            "gui_attached": win is not None,
            "raw_path": str(self.session.raw_path) if self.session.raw_path else None,
            "manifest_path": str(self.session.manifest_path)
            if self.session.manifest_path
            else None,
            "cal_discovery": self.session.cal_discovery,
            "task_status": self.session.tasks.snapshot(),
            "profile_path": str(self.session.profile_path) if self.session.profile_path else None,
            "inspection": self._current_inspection_summary(),
            "calibration": self._current_calibration_summary(),
            "recipe_authorization": (
                self.session.recipe_authorization.model_dump(mode="json")
                if self.session.recipe_authorization is not None
                else None
            ),
            "parameters": params,
            "preview": {
                "available": preview is not None,
                "shape": list(preview.display_rgb_u8.shape[:2]) if preview is not None else None,
                "below_zero_fraction": float(preview.below_zero_fraction) if preview else None,
                "above_one_fraction": float(preview.above_one_fraction) if preview else None,
                "wb_applied": bool(preview.wb_applied) if preview else False,
                "calibrated_rgb": bool(preview.calibrated_rgb) if preview else False,
            },
            "chart": {
                "chart_id": chart_id,
                "orientation": self._chart_orientation(),
                "cgats_path": str(cgats_path) if cgats_path else None,
                "patch_count": len(patches),
                "has_measurements": has_measurements,
                "has_wb_candidate": has_wb_cand,
                "wb_applied": self.session.chart_neutral is not None,
                "chart_neutral": (
                    list(self.session.chart_neutral) if self.session.chart_neutral else None
                ),
                "has_tone_candidate": has_tone_cand,
                "tone_applied": (
                    self.session.chart_tone_nodes is not None
                    or self.session.chart_exposure_gain is not None
                ),
                "chart_exposure_gain": self.session.chart_exposure_gain,
                "chart_tone_node_count": (
                    len(self.session.chart_tone_nodes[0])
                    if self.session.chart_tone_nodes is not None
                    else 0
                ),
            },
            "last_export_report": getattr(
                self.session, "last_export_report", self._last_export_report
            ),
            "noise_analysis": {
                "status": getattr(self.session, "noise_analysis_status", "unavailable"),
                "context": deepcopy(getattr(self.session, "noise_analysis_context", None)),
            },
            "knowledge_auth": kb_auth,
        }
        raw_desc = self.session.raw_path.name if self.session.raw_path else "no RAW"
        cal_desc = (
            self.session.calibration.binding_status
            if self.session.calibration is not None
            else "no profile"
        )
        return self._envelope(
            action="get_session_overview",
            stage="session",
            summary=f"Session ({self.session.params.mode}): RAW={raw_desc}, calibration={cal_desc}.",
            data=data,
        )

    def get_parameters(self) -> dict[str, Any]:
        """Return active DevelopParameters and allowed domains."""
        return self._envelope(
            action="get_parameters",
            stage="parameters",
            summary="Active processing and export parameters.",
            data={
                "parameters": asdict(self.session.params),
                "compute": device_report(),
                "tone_source": active_tone_source(
                    self.session.params.apply_tone_curve,
                    self.session.chart_tone_nodes,
                    self.session.chart_exposure_gain,
                ),
                "tone_sources": tone_source_status(
                    self.session.manifest_path,
                    self.session.profile_path,
                    self.session.inspection,
                    self._color_source(),
                    self.session.params.mode,
                ),
                "noise_sources": noise_source_status(
                    self.session.manifest_path,
                    self.session.inspection,
                    recipe_catalog_snapshot(self.session.manifest_path),
                ),
                "lens_sources": lens_source_status(
                    self.session.manifest_path,
                    self.session.inspection,
                    self.session.params.lens_id,
                    recipe_catalog_snapshot(self.session.manifest_path),
                ),
                "parameter_effects": {
                    "compute_device": {"preview": True, "export": True},
                    "compute_device_note": "Machine preference (not stored in recipes). On the GPU: preview, CFA noise reduction and chromatic aberration; bilinear/Malvar demosaicing and color only with float32. The rest is computed on the CPU.",
                    "exposure_ev": {"preview": True, "export": True},
                    "apply_hue_sat_map": {"preview": True, "export": True},
                    "apply_look_table": {"preview": True, "export": True},
                    "apply_tone_curve": {"preview": True, "export": True},
                    "apply_baseline_exposure": {"preview": True, "export": True},
                    **{
                        key: {"preview": True, "export": True}
                        for key in (
                            "lca_enabled",
                            "lca_method",
                            "lca_red_1",
                            "lca_red_3",
                            "lca_red_5",
                            "lca_blue_1",
                            "lca_blue_3",
                            "lca_blue_5",
                        )
                    },
                    **{
                        key: {"preview": True, "export": True}
                        for key in (
                            "lens_enabled",
                            "lens_source",
                            "lens_id",
                            "lens_distortion",
                            "lens_tca",
                            "lens_vignetting",
                            "tca_source",
                            "optics_apply",
                            *MANUAL_PARAMS,
                        )
                    },
                    **{
                        f"sharpen_{key}": {"preview": False, "export": True}
                        for key in ("amount", "method", "radius", "noise_threshold", "halo_limit")
                    },
                    "sharpen_note": "Sharpening only acts in standard mode with sharpen_amount > 0; the fast preview does not show it (see render_sharpness_loupe or HFP).",
                    "note": "apply_tone_curve is the 'profile' tone source; the chart sources are enabled with apply_chart_tone and exclude it.",
                },
                "allowed_domains": {
                    "mode": list(VALID_MODES),
                    "wb_mode": list(VALID_WB_MODES),
                    "color_source": ["auto", "cal", "dcp", "catalog"],
                    "lens_source": ["auto", "cal", "catalog", "manual"],
                    "tca_source": ["lens_source", "auto", "cal", "catalog"],
                    "demosaicing": list(VALID_DEMOSAICING),
                    "sharpen_method": list(SHARPEN_METHODS),
                    "denoise_source": ["AUTO", "MANIFEST", "MANUAL", "EXTERNAL"],
                    "compute_device": list(COMPUTE_DEVICES),
                    "lca_domain": list(VALID_LCA_DOMAINS),
                    "lca_method": ["auto", "manual"],
                    "target_dtype": list(VALID_DTYPES),
                    "output_format": list(VALID_OUTPUT_FORMATS),
                    "color_space": list(VALID_COLOR_SPACES),
                    "encoding": list(VALID_ENCODINGS),
                },
            },
        )

    def update_parameters(self, *, _validate_only: bool = False, **updates: Any) -> dict[str, Any]:
        """Validate and update DevelopParameters, synchronizing GUI widgets if attached."""
        p = self.session.params
        clean = {k: v for k, v in updates.items() if v is not None}
        if not clean:
            return self.get_parameters()
        device = clean.pop("compute_device", None)
        if device is not None:
            if device not in COMPUTE_DEVICES:
                raise McpParameterError(
                    "Invalid compute_device.", parameter="compute_device", allowed=COMPUTE_DEVICES
                )
            status = device_report()
            if device == "gpu" and not status["gpu_available"]:
                raise McpParameterError(
                    f"GPU not available: {status['gpu_unavailable_reason']}",
                    parameter="compute_device",
                    allowed=("cpu",),
                )

        unknown = set(clean) - set(asdict(p))
        if unknown:
            raise McpParameterError(
                f"Unknown parameters: {sorted(unknown)}",
                stage="parameters",
                parameter=sorted(unknown)[0],
                allowed=sorted(asdict(p)),
            )

        if "mode" in clean and clean["mode"] not in VALID_MODES:
            raise McpParameterError("Invalid mode.", parameter="mode", allowed=VALID_MODES)
        if "color_source" in clean and clean["color_source"] not in (
            "auto",
            "cal",
            "dcp",
            "catalog",
        ):
            raise McpParameterError(
                "Invalid color source.",
                parameter="color_source",
                allowed=("auto", "cal", "dcp", "catalog"),
            )
        if "wb_mode" in clean and clean["wb_mode"] not in VALID_WB_MODES:
            raise McpParameterError("Invalid wb_mode.", parameter="wb_mode", allowed=VALID_WB_MODES)
        if "demosaicing" in clean and clean["demosaicing"] not in VALID_DEMOSAICING:
            raise McpParameterError(
                "Invalid demosaicing algorithm.",
                parameter="demosaicing",
                allowed=VALID_DEMOSAICING,
            )
        if "lca_domain" in clean and clean["lca_domain"] not in VALID_LCA_DOMAINS:
            raise McpParameterError(
                "Invalid LCA domain.", parameter="lca_domain", allowed=VALID_LCA_DOMAINS
            )
        if "target_dtype" in clean and clean["target_dtype"] not in VALID_DTYPES:
            raise McpParameterError(
                "Invalid target_dtype.", parameter="target_dtype", allowed=VALID_DTYPES
            )
        if "output_format" in clean and clean["output_format"] not in VALID_OUTPUT_FORMATS:
            raise McpParameterError(
                "Invalid output_format.", parameter="output_format", allowed=VALID_OUTPUT_FORMATS
            )
        if "color_space" in clean and clean["color_space"] not in VALID_COLOR_SPACES:
            raise McpParameterError(
                "Invalid color_space.", parameter="color_space", allowed=VALID_COLOR_SPACES
            )
        if "encoding" in clean and clean["encoding"] not in VALID_ENCODINGS:
            raise McpParameterError(
                "Invalid encoding.", parameter="encoding", allowed=VALID_ENCODINGS
            )

        new_fmt = clean.get("output_format", p.output_format)
        new_cs = clean.get("color_space", p.color_space)
        if new_fmt == "jpeg":
            if "color_space" not in clean and new_cs == "xyz_d50":
                clean["color_space"] = "srgb"
                new_cs = "srgb"
            elif new_cs == "xyz_d50":
                raise McpParameterError(
                    "JPEG requires an RGB space (not 'xyz_d50').",
                    stage="export",
                    parameter="color_space",
                    allowed=[cs for cs in VALID_COLOR_SPACES if cs != "xyz_d50"],
                )
            clean.setdefault("encoding", "uint8")

        if "jpeg_quality" in clean:
            q = int(clean["jpeg_quality"])
            if not 1 <= q <= 100:
                raise McpParameterError(
                    "jpeg_quality must be between 1 and 100.",
                    parameter="jpeg_quality",
                )
            clean["jpeg_quality"] = q

        if "exposure_ev" in clean:
            ev = float(clean["exposure_ev"])
            if not -4.0 <= ev <= 4.0:
                raise McpParameterError(
                    "exposure_ev must be between -4.0 and 4.0 EV.",
                    parameter="exposure_ev",
                )
            clean["exposure_ev"] = ev

        if "denoise_radius" in clean:
            rad = clean["denoise_radius"]
            if type(rad) is not int or not 0 <= rad <= 18 or rad % 2:
                raise McpParameterError(
                    "denoise_radius must be even and between 0 and 18.", parameter="denoise_radius"
                )
            clean["denoise_radius"] = rad

        if "denoise_strength" in clean:
            st = float(clean["denoise_strength"])
            if not np.isfinite(st) or not 0 <= st <= 1:
                raise McpParameterError(
                    "denoise_strength must be between 0 and 1.",
                    parameter="denoise_strength",
                )
            clean["denoise_strength"] = st

        for key, (low, high) in SHARPEN_LIMITS.items():
            name = f"sharpen_{key}"
            if name in clean:
                value = float(clean[name])
                if not np.isfinite(value) or not low <= value <= high:
                    raise McpParameterError(
                        f"{name} must be between {low} and {high}.", parameter=name
                    )
                clean[name] = value
        if "sharpen_method" in clean and clean["sharpen_method"] not in SHARPEN_METHODS:
            raise McpParameterError("Invalid sharpen_method.", parameter="sharpen_method")

        if "lca_method" in clean and clean["lca_method"] not in ("auto", "manual"):
            raise McpParameterError("Invalid lca_method.", parameter="lca_method")
        for key in (f"lca_{name}_{term}" for name in ("red", "blue") for term in (1, 3, 5)):
            if key in clean:
                value = float(clean[key])
                if not np.isfinite(value) or abs(value) > MANUAL_LIMIT_PX:
                    raise McpParameterError(f"{key} out of range.", parameter=key)
                clean[key] = value
        if "tca_source" in clean and clean["tca_source"] not in (
            "lens_source",
            "auto",
            "cal",
            "catalog",
        ):
            raise McpParameterError("Invalid tca_source.", parameter="tca_source")
        # Asking for a correction over MCP also switches optics on, unless said otherwise.
        if "optics_apply" not in clean and (clean.get("lca_enabled") or clean.get("lens_enabled")):
            clean["optics_apply"] = True
        if "lens_source" in clean and clean["lens_source"] not in (
            "auto",
            "cal",
            "catalog",
            "manual",
        ):
            raise McpParameterError("Invalid lens_source.", parameter="lens_source")
        for key, (_, low, high, _default) in MANUAL_PARAMS.items():
            if key in clean:
                value = float(clean[key])
                if not np.isfinite(value) or not low <= value <= high:
                    raise McpParameterError(f"{key} out of range.", parameter=key)
                clean[key] = value
        if "denoise_catalog" in clean and type(clean["denoise_catalog"]) is not bool:
            raise McpParameterError("denoise_catalog must be boolean.", parameter="denoise_catalog")
        if "denoise_source" in clean and clean["denoise_source"] not in (
            "AUTO",
            "MANIFEST",
            "MANUAL",
            "EXTERNAL",
        ):
            raise McpParameterError("Invalid denoise_source.", parameter="denoise_source")
        if "denoise_h" in clean:
            value = float(clean["denoise_h"])
            if not np.isfinite(value) or not 0.1 <= value <= 4:
                raise McpParameterError("denoise_h out of range.", parameter="denoise_h")
            clean["denoise_h"] = value
        if "denoise_patch_size" in clean:
            value = clean["denoise_patch_size"]
            if type(value) is not int or not 1 <= value <= 31 or value % 2 != 1:
                raise McpParameterError(
                    "denoise_patch_size must be odd and between 1 and 31.",
                    parameter="denoise_patch_size",
                )
        for key in (
            "denoise_sigma_r",
            "denoise_sigma_g1",
            "denoise_sigma_g2",
            "denoise_sigma_b",
            "denoise_signal_min",
            "denoise_signal_max",
        ):
            if key in clean:
                value = float(clean[key])
                upper = 16.0 if key.startswith("denoise_signal_") else 1.0
                if not np.isfinite(value) or not 0 <= value <= upper:
                    raise McpParameterError(f"{key} out of range.", parameter=key)
                clean[key] = value
        if clean.get("denoise_signal_min", p.denoise_signal_min) >= clean.get(
            "denoise_signal_max", p.denoise_signal_max
        ):
            raise McpParameterError(
                "The signal range must be increasing.", parameter="denoise_signal_min"
            )

        if _validate_only:
            return clean

        source_changed = "color_source" in clean and clean["color_source"] != p.color_source
        if (
            source_changed
            and clean["color_source"] in ("dcp", "catalog")
            and clean.get("wb_mode", p.wb_mode) in ("evaluator", "measured")
        ):
            # Those sources have no neutral of their own, and the CAL's one belongs to the CAL.
            clean["wb_mode"] = "camera"
            message = (
                "White balance changed to 'camera': the chosen source has no neutral of its own."
            )
            if self._window() is not None:
                from scientific_raw.gui import (
                    agent_texts,
                )  # GUI session only: headless has no window

                self.session.warning_occurred.emit(agent_texts.white_balance_reset())
            else:
                self._record_log(message)
        if self._window() is None and any(
            key in clean and clean[key] != getattr(p, key)
            for key in ("wb_mode", "exposure_ev", "color_source")
        ):
            self.session.chart_neutral = None
            self.session.chart_tone_nodes = None
            self.session.chart_exposure_gain = None
            self.session.chart_wb_evidence = None
            self.session.chart_tone_evidence = None
        for k, v in clean.items():
            setattr(p, k, v)
        if clean.get("apply_tone_curve") and self._window() is None:
            self.session.chart_tone_nodes = None
            self.session.chart_exposure_gain = None
            self.session.chart_tone_evidence = None
        if clean:
            self._invalidate_headless_noise()
        device_changed = device is not None and device != compute_device()
        if device is not None:
            # For this process only: the saved preference of the user is changed from the menu.
            set_preferred_device(device)

        refresh_preview = device_changed or bool(
            {"wb_mode", "exposure_ev", "color_source"} & set(clean)
        )
        changed = sorted([*clean, *(["compute_device"] if device is not None else [])])
        self._notify_ui("params_updated", {"changed": changed, "refresh_preview": refresh_preview})

        validation_task = None
        if source_changed or (
            "mode" in clean and (self.session.calibration is not None or self._has_color_inputs())
        ):
            win = self._window()
            if win is not None:
                validation_task = win.input_section._revalidate_calibration()
            else:
                self._revalidate_calibration()

        if self._window() is None and refresh_preview and self.session.raw_path is not None:
            self.render_preview()

        self._record_log(f"Parameters updated: {changed}")
        return self._envelope(
            action="update_parameters",
            stage="parameters",
            summary=f"Updated {len(changed)} parameters ({', '.join(changed)}).",
            data={
                "updated": changed,
                "parameters": asdict(p),
                "compute": device_report(),
                "validation_task_id": validation_task,
            },
        )

    def _color_source(self) -> str:
        """The color source the engine is asked for with the current session."""
        report = self.session.inspection
        return session_color_source(
            self.session.params.color_source,
            manifest_path=self.session.manifest_path,
            profile_path=self.session.profile_path,
            make=report.camera_make if report else None,
            model=report.camera_model if report else None,
            mode=self.session.params.mode,
        )

    def _has_color_inputs(self) -> bool:
        return (
            self.session.manifest_path is not None
            or self.session.profile_path is not None
            or self._color_source() == "catalog"
        )

    def _sensor_metadata(self) -> Any:
        from scientific_raw.core.metadata import SensorMetadata

        report = self.session.inspection
        return SensorMetadata(
            camera_make=report.camera_make,
            camera_model=report.camera_model,
            cfa_pattern=report.cfa_pattern_string,
            black_level_per_plane=report.black_level_per_plane,
            white_level_per_plane=report.white_level_per_plane,
        )

    def _revalidate_calibration(self) -> CalibrationResolution | None:
        from scientific_raw.gui.state import use_camera_wb_without_neutral

        use_camera_wb_without_neutral(self.session)
        if not self._has_color_inputs():
            self.session.calibration = None
            self.session.calibration_validation_pending = False
            self._notify_ui("calibration_updated", {"resolution": None})
            return None
        try:
            res = validate_calibration_service(
                manifest_path=self.session.manifest_path,
                profile_path=self.session.profile_path,
                raw_path=self.session.raw_path,
                mode=self.session.params.mode,
                color_source=self._color_source(),
                **(
                    {"recipe_authorization": self.session.recipe_authorization}
                    if self.session.recipe_authorization
                    else {}
                ),
            )
            if res.mode == "strict" and res.binding_status == "incompatible":
                raise ScientificRawError(
                    ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                    "Calibration is incompatible with the camera in strict mode",
                )
        except ScientificRawError as exc:
            self.session.calibration = None
            self.session.calibration_validation_pending = True
            discovery = self.session.cal_discovery
            if discovery and discovery.get("status") == "found":
                discovery.update(validation="error", error=str(exc))
            raise ScientificRawMcpError(
                exc.message,
                code=exc.code.value,
                error_code=exc.code,
                stage="calibration",
                details=exc.details,
            ) from exc
        self.session.calibration = res
        self.session.calibration_validation_pending = False
        discovery = self.session.cal_discovery
        if discovery and discovery.get("status") == "found":
            discovery.update(validation="validated", error=None)
        self._notify_ui("calibration_updated", {"resolution": res})
        return res

    def inspect_raw(self, raw_path: str | None = None) -> dict[str, Any]:
        """Inspect a RAW file (or the currently loaded RAW) without modifying session state."""
        target = Path(raw_path) if raw_path else self.session.raw_path
        if target is None:
            raise McpPreconditionError(
                "No RAW is loaded and no 'raw_path' was given.",
                stage="input",
                missing_prerequisite="raw_path",
            )
        win = self._window()
        if win is not None:
            task_id = win._start_mcp_read_task(
                "Inspecting RAW",
                lambda: {
                    "raw_path": str(target),
                    "inspection": inspect_raw_service(target).model_dump(mode="json"),
                },
            )
            return self._envelope(
                action="inspect_raw",
                stage="input",
                summary="Inspection started.",
                data={"status": "running", "task_id": task_id, "result_tool": "get_task_status"},
            )
        try:
            report = inspect_raw_service(target)
        except (ScientificRawError, OSError) as exc:
            raise ScientificRawMcpError(
                str(exc), code="RAW_INSPECTION_ERROR", stage="input"
            ) from exc
        return self._envelope(
            action="inspect_raw",
            stage="input",
            summary=f"RAW inspection of '{target.name}': {report.cfa_pattern_string or report.layout.value}.",
            data={"raw_path": str(target), "inspection": report.model_dump(mode="json")},
        )

    def _catalog_snapshot(
        self, manifest_path: Path | None, *, color: bool = False
    ) -> dict[str, Any] | None:
        """Catalogue data behind the current settings, to be embedded in the recipe."""
        from scientific_raw.catalog.client import CatalogUnavailable
        from scientific_raw.catalog.snapshot import build_snapshot
        from scientific_raw.gui.state import (
            lens_options_from_parameters,
            noise_options_from_parameters,
        )
        from scientific_raw.provenance.develop_recipe import recipe_catalog_snapshot

        params = self.session.params
        report = self.session.inspection
        noise = noise_options_from_parameters(params)
        lens = lens_options_from_parameters(params)
        exposure = bool(
            params.apply_baseline_exposure
            and self.session.raw_path is not None
            and self.session.raw_path.suffix.lower() != ".dng"
        )
        uses_noise = noise.get("catalog", False) if noise and params.denoise_strength > 0 else False
        if not report.camera_make or not report.camera_model:
            return None
        try:
            return build_snapshot(
                report.camera_make,
                report.camera_model,
                noise=uses_noise,
                lens_id=catalog_lens_id(lens),
                color=color,
                exposure=exposure,
                previous=recipe_catalog_snapshot(manifest_path),
            )
        except (CatalogUnavailable, KeyError, TypeError) as exc:
            raise ValueError(f"The camera data cannot be included in the recipe: {exc}") from exc

    def save_develop_recipe(self, recipe_path: str | None = None) -> dict[str, Any]:
        """Save the effective session settings with the CAL, or without one with a DCP or database color."""
        from scientific_raw.calibration.manifest import ManifestProfileAdapter, load_manifest_json
        from scientific_raw.provenance.develop_recipe import (
            create_recipe,
            read_recipe,
            write_recipe,
        )
        from scientific_raw.workflows.pipeline import (
            require_manifest_capture,
            resolve_authorized_recipe_inputs,
        )

        if self.session.inspection is None:
            raise McpPreconditionError(
                "A loaded RAW is required.", stage="input", missing_prerequisite="raw"
            )
        if recipe_path is None:
            if self.session.raw_path is None:
                raise McpPreconditionError(
                    "The RAW path is required to propose the name.",
                    stage="input",
                    missing_prerequisite="raw_path",
                )
            recipe_path = str(self.session.raw_path.with_suffix(".recipe"))
            if Path(recipe_path).exists():
                raise McpPreconditionError(
                    "The default recipe already exists; give an explicit path.",
                    stage="calibration",
                    missing_prerequisite="recipe_path",
                )
        try:
            manifest_path = self.session.manifest_path
            manifest_bytes = dcp = source_capture = None
            if manifest_path is not None and manifest_path.suffix.lower() == ".recipe":
                loaded, manifest_bytes, dcp = read_recipe(manifest_path)
                source_capture = loaded.source_capture
                resolve_authorized_recipe_inputs(
                    manifest_path,
                    self.session.inspection.file_sha256,
                    self.session.recipe_authorization,
                    sensor=self._sensor_metadata(),
                )
            elif manifest_path is not None:
                manifest_bytes = manifest_path.read_bytes()
            if self.session.profile_path is not None:
                dcp = self.session.profile_path.read_bytes()
            manifest = manifest_hash = None
            if manifest_bytes is not None:
                manifest, manifest_hash = load_manifest_json(
                    raw_text=manifest_bytes.decode("utf-8")
                )
                if manifest_path.suffix.lower() != ".recipe":
                    require_manifest_capture(manifest, self.session.inspection.file_sha256)
                if (
                    self.session.calibration is None
                    or self.session.calibration.manifest_sha256 != manifest_hash
                ):
                    raise ValueError("The CAL must be validated and unchanged since it was loaded")
            elif (
                self.session.calibration is None
                or self.session.calibration_validation_pending
                or self.session.calibration.profile_source not in ("dcp_only", "catalog")
            ):
                raise ValueError("Without a CAL, choose a DCP or the database as color source")
            # The recipe keeps the source that was actually used, never "auto".
            used = {"manifest": "cal", "dcp_only": "dcp", "catalog": "catalog"}[
                self.session.calibration.profile_source
            ]
            if manifest is None:
                report = self.session.inspection
                if source_capture is None:
                    if not report.camera_make or not report.camera_model:
                        raise ValueError(
                            "The RAW does not identify the camera; without a CAL the recipe cannot be saved"
                        )
                    source_capture = {
                        "sha256": report.file_sha256,
                        "manufacturer": report.camera_make,
                        "model": report.camera_model,
                    }
                if used != "dcp":
                    dcp = None
                source_sha = source_capture["sha256"]
            else:
                source_capture = None
                source_sha = manifest.get("source_capture", {}).get("sha256")
                if used != "dcp" and dcp is not None:
                    try:
                        ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=dcp)
                    except ScientificRawError:
                        dcp = None  # a loaded DCP that is not the CAL's companion was not used
            adjustments = {
                "neutral": self.session.chart_neutral,
                "tone_nodes": self.session.chart_tone_nodes,
                "exposure_gain": self.session.chart_exposure_gain,
                "wb_evidence": self.session.chart_wb_evidence,
                "tone_evidence": self.session.chart_tone_evidence,
            }
            for name, value, evidence in (
                ("WB", self.session.chart_neutral, self.session.chart_wb_evidence),
                (
                    "tono",
                    self.session.chart_tone_nodes or self.session.chart_exposure_gain,
                    self.session.chart_tone_evidence,
                ),
            ):
                if value is not None and (
                    not isinstance(evidence, dict)
                    or evidence.get("capture_sha256") != source_sha
                    or evidence.get("manifest_sha256") != manifest_hash
                ):
                    raise ValueError(
                        f"The active {name} evidence does not match the capture and the CAL"
                    )
            recipe = create_recipe(
                manifest_bytes,
                {**asdict(self.session.params), "color_source": used},
                adjustments,
                dcp_bytes=dcp,
                source_capture=source_capture,
                catalog_snapshot=self._catalog_snapshot(manifest_path, color=used == "catalog"),
            )
            write_recipe(Path(recipe_path), recipe)
            if (
                self.session.recipe_authorization is not None
                and manifest_path is not None
                and manifest_path.resolve() == Path(recipe_path).resolve()
            ):
                self.session.recipe_authorization = self.session.recipe_authorization.model_copy(
                    update={"recipe_sha256": recipe.payload_sha256}
                )
        except (ScientificRawError, OSError, ValueError, TypeError) as exc:
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_SAVE_ERROR", stage="calibration"
            ) from exc
        return self._envelope(
            action="save_develop_recipe",
            stage="calibration",
            summary="Recipe saved.",
            data={"recipe_path": recipe_path, "payload_sha256": recipe.payload_sha256},
        )

    def inspect_develop_recipe(self, recipe_path: str) -> dict[str, Any]:
        """Verify a recipe without applying settings or authorizing its use."""
        from scientific_raw.provenance.develop_recipe import read_recipe

        try:
            recipe, _, _ = read_recipe(Path(recipe_path))
        except (ScientificRawError, OSError, ValueError, TypeError) as exc:
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_READ_ERROR", stage="calibration"
            ) from exc
        return self._envelope(
            action="inspect_develop_recipe",
            stage="calibration",
            summary="Recipe verified; not applied.",
            data=recipe.model_dump(
                mode="json", exclude={"manifest", "manifest_original_json", "external_dcp"}
            ),
        )

    def audit_develop_recipe(self, recipe_path: str) -> dict[str, Any]:
        """Verify a recipe and compare it with the current capture and CAL."""
        from scientific_raw.calibration.manifest import load_manifest_json
        from scientific_raw.calibration.recipe_audit import audit_recipe, audit_recipe_without_cal
        from scientific_raw.provenance.develop_recipe import (
            has_cal,
            read_recipe,
            recipe_accepts_camera,
            recipe_binding,
            recipe_color_source,
            recipe_profile,
        )
        from scientific_raw.provenance.recipe_adjustments import validate_recipe_adjustments

        if self.session.inspection is None:
            raise McpPreconditionError(
                "A loaded RAW is required.", stage="input", missing_prerequisite="raw"
            )
        try:
            recipe, manifest_bytes, dcp_bytes = read_recipe(Path(recipe_path))
            from scientific_raw.mcp.tools import _UpdateParametersArgs

            expected_params = set(asdict(self.session.params))
            # Recipes written before the color selector do not carry it.
            stored = {
                "color_source": "auto",
                "apply_baseline_exposure": False,
                "lens_source": "auto",
                "tca_source": "lens_source",
                "optics_apply": True,
                **{name: spec[3] for name, spec in MANUAL_PARAMS.items()},
                "sharpen_amount": 0.0,
                "sharpen_method": "multiscale",
                "sharpen_radius": 1.0,
                "sharpen_noise_threshold": 2.0,
                "sharpen_halo_limit": 0.8,
                "lca_method": "auto",
                "lca_red_1": 0.0,
                "lca_red_3": 0.0,
                "lca_red_5": 0.0,
                "lca_blue_1": 0.0,
                "lca_blue_3": 0.0,
                "lca_blue_5": 0.0,
                **recipe.parameters,
            }
            stored = upgrade_recipe_parameters(stored)
            if set(stored) != expected_params or any(v is None for v in stored.values()):
                raise ValueError("The recipe does not contain every session parameter")
            validated_params = _UpdateParametersArgs.model_validate(
                stored, strict=True
            ).model_dump()
            clean_params = self.update_parameters(_validate_only=True, **validated_params)
            if clean_params != stored:
                raise ValueError("The recipe parameters require an implicit conversion")
            if {"visible_pattern", "target_dtype", "memmap_path"} & set(
                clean_params["demosaicing_params"]
            ):
                raise ValueError("The demosaicing parameters include reserved fields")
            manifest, manifest_sha = (
                load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
                if manifest_bytes is not None
                else (None, None)
            )
            current, current_sha = (
                load_manifest_json(self.session.manifest_path)
                if has_cal(self.session.manifest_path)
                else (None, None)
            )
            if manifest is not None:
                result = audit_recipe(manifest, self.session.inspection, current)
            else:
                report = self.session.inspection
                if not recipe_accepts_camera(recipe, report.camera_make, report.camera_model):
                    raise ValueError("The recipe belongs to another camera model")
                result = audit_recipe_without_cal(recipe.source_capture, report)
            source_sha = recipe_binding(recipe, manifest).get("sha256")
            if not isinstance(source_sha, str) or not source_sha:
                raise ValueError("The recipe CAL does not identify its original capture")
            validate_recipe_adjustments(
                recipe.chart_adjustments, source_sha256=source_sha, manifest_sha256=manifest_sha
            )
            profile = recipe_profile(
                manifest, dcp_bytes, recipe_color_source(recipe), recipe.catalog_snapshot
            )
            p = stored
            for name in ("wb_evidence", "tone_evidence"):
                evidence = recipe.chart_adjustments[name]
                if (
                    evidence is not None
                    and evidence.get("profile_sha256") != profile.profile_sha256
                ):
                    raise ValueError(f"The {name} evidence does not match the profile")
            tone_evidence = recipe.chart_adjustments["tone_evidence"]
            if tone_evidence is not None and "wb_mode" in tone_evidence:
                if (
                    tone_evidence["wb_mode"] != p["wb_mode"]
                    or tone_evidence.get("camera_neutral_override")
                    != recipe.chart_adjustments["neutral"]
                ):
                    raise ValueError(
                        "The tone adjustment does not correspond to the recipe balance"
                    )
            external_reference = any(
                isinstance(recipe.chart_adjustments[name], dict)
                and recipe.chart_adjustments[name].get("reference_sha256") != manifest_sha
                for name in ("wb_evidence", "tone_evidence")
            )
            if (p["output_format"] == "jpeg" and p["encoding"] != "uint8") or (
                p["output_format"] == "tiff" and p["encoding"] not in ("float32", "uint16")
            ):
                raise ValueError("The encoding does not correspond to the output format")
            if p["exposure_ev"] != 0 and (
                recipe.chart_adjustments["tone_nodes"] is not None
                or recipe.chart_adjustments["exposure_gain"] is not None
            ):
                raise ValueError(
                    "Manual exposure cannot be combined with the chart tone adjustment"
                )
            if p["mode"] != "standard" and any(
                recipe.chart_adjustments.get(k) is not None
                for k in ("neutral", "tone_nodes", "exposure_gain")
            ):
                raise ValueError("Chart adjustments require standard (Fine Tuning) mode")
            if (
                p["lca_enabled"]
                and p.get("optics_apply", True)
                and p["demosaicing"] not in ("bilinear", "malvar2004")
            ):
                raise ValueError("LCA requires bilinear or Malvar")
            if (
                p["mode"] == "standard"
                and p["denoise_strength"]
                and p["denoise_source"] == "MANIFEST"
                and source_sha != self.session.inspection.file_sha256
            ):
                raise ValueError("The noise model of the CAL is tied to another capture")
            look_on, tone_on = active_layers(profile, p["apply_look_table"], p["apply_tone_curve"])
            if (look_on or tone_on or p.get("apply_baseline_exposure")) and p["mode"] != "standard":
                raise ValueError(
                    "BaselineExposure, LookTable and tone curve require standard (Fine Tuning) mode"
                )
            result.update(
                {
                    "recipe_sha256": recipe.payload_sha256,
                    "manifest_sha256": manifest_sha,
                    "chart_adjustments_status": "validated",
                    "parameters_status": "validated",
                    "external_reference_not_embedded": external_reference,
                    "current_manifest_sha256": current_sha,
                    "current_manifest_validated": bool(
                        current_sha
                        and self.session.calibration is not None
                        and self.session.calibration.manifest_sha256 == current_sha
                    ),
                }
            )
        except (ScientificRawError, OSError, ValueError, TypeError) as exc:
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_AUDIT_ERROR", stage="calibration"
            ) from exc
        return self._envelope(
            action="audit_develop_recipe",
            stage="calibration",
            summary="Recipe audit; nothing applied.",
            data=result,
        )

    def load_develop_recipe(
        self,
        recipe_path: str,
        *,
        accepted_recipe_sha256: str,
        accepted_capture_sha256: str,
        accepted_current_manifest_sha256: str | None,
        accept_deviations: bool = False,
    ) -> dict[str, Any]:
        """Apply a reviewed recipe to one inspected capture, after explicit acceptance."""
        from scientific_raw.calibration.manifest import load_manifest_json
        from scientific_raw.provenance.develop_recipe import (
            RecipeCaptureAuthorization,
            read_recipe,
            recipe_binding,
        )
        from scientific_raw.workflows.pipeline import resolve_authorized_recipe_inputs

        if not accept_deviations:
            raise McpPreconditionError(
                "Explicit acceptance of the audit is required.",
                stage="calibration",
                missing_prerequisite="accept_deviations",
            )
        if self.session.raw_path is None or self.session.inspection is None:
            raise McpPreconditionError(
                "A loaded RAW is required.", stage="input", missing_prerequisite="raw"
            )
        try:
            audit = self.audit_develop_recipe(recipe_path)["data"]
            capture_sha = self.session.inspection.file_sha256
            if (
                audit["recipe_sha256"] != accepted_recipe_sha256
                or capture_sha != accepted_capture_sha256
            ):
                raise ValueError("The recipe or the capture changed since the confirmation")
            if audit["current_manifest_sha256"] != accepted_current_manifest_sha256:
                raise ValueError("The session CAL changed since the confirmation")
            with self.session.raw_path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != capture_sha:
                    raise ValueError("The RAW changed since its inspection")
            recipe, manifest_bytes, _ = read_recipe(Path(recipe_path))
            if recipe.payload_sha256 != accepted_recipe_sha256:
                raise ValueError("The recipe changed while loading")
            manifest, manifest_sha = (
                load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
                if manifest_bytes is not None
                else (None, None)
            )
            source_sha = recipe_binding(recipe, manifest)["sha256"]
            approval = RecipeCaptureAuthorization(
                recipe_sha256=recipe.payload_sha256,
                manifest_sha256=manifest_sha,
                source_capture_sha256=source_sha,
                target_capture_sha256=capture_sha,
                accepted_deviations=True,
                audit={
                    "capture": audit["capture"],
                    "calibration": audit["calibration"],
                    "current_manifest_sha256": audit["current_manifest_sha256"],
                    "external_reference_not_embedded": audit["external_reference_not_embedded"],
                },
            )
            p = recipe.parameters
            if p["mode"] != "standard" and any(
                recipe.chart_adjustments.get(k) is not None
                for k in ("neutral", "tone_nodes", "exposure_gain")
            ):
                raise ValueError("Chart adjustments require standard (Fine Tuning) mode")
            if (
                p["lca_enabled"]
                and p.get("optics_apply", True)
                and p["demosaicing"] not in ("bilinear", "malvar2004")
            ):
                raise ValueError("LCA requires bilinear or Malvar")
            sensor = self._sensor_metadata()
            _, _, profile, resolution, _ = resolve_authorized_recipe_inputs(
                Path(recipe_path), capture_sha, approval, sensor=sensor, mode=p["mode"]
            )
            if p["mode"] == "strict" and resolution.binding_status == "incompatible":
                raise ValueError("The profile is incompatible in strict mode")
            look_on, tone_on = active_layers(profile, p["apply_look_table"], p["apply_tone_curve"])
            if (look_on or tone_on or p.get("apply_baseline_exposure")) and p["mode"] != "standard":
                raise ValueError(
                    "BaselineExposure, LookTable and tone curve require standard (Fine Tuning) mode"
                )
            params = type(self.session.params)(**deepcopy(p))
            a = recipe.chart_adjustments
            neutral = tuple(a["neutral"]) if a["neutral"] is not None else None
            nodes = (
                tuple(tuple(row) for row in a["tone_nodes"])
                if a["tone_nodes"] is not None
                else None
            )
        except (
            ScientificRawError,
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
        ) as exc:
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_LOAD_ERROR", stage="calibration"
            ) from exc

        updates = {
            "params": params,
            "manifest_path": Path(recipe_path),
            "profile_path": None,
            "calibration": resolution,
            "recipe_authorization": approval,
            "chart_neutral": neutral,
            "chart_tone_nodes": nodes,
            "chart_exposure_gain": a["exposure_gain"],
            "chart_wb_evidence": deepcopy(a["wb_evidence"]),
            "chart_tone_evidence": deepcopy(a["tone_evidence"]),
        }
        previous = {key: getattr(self.session, key) for key in updates}
        try:
            for key, value in updates.items():
                setattr(self.session, key, value)
            self._notify_ui("recipe_loaded", {"path": recipe_path, "audit": audit})
        except Exception as exc:
            for key, value in previous.items():
                setattr(self.session, key, value)
            try:
                self._notify_ui("recipe_load_rolled_back", {})
            except Exception:
                pass
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_LOAD_ERROR", stage="calibration"
            ) from exc
        self._invalidate_headless_noise()
        self._headless_cgats_path = None
        self._headless_cgats_table = None
        return self._envelope(
            action="load_develop_recipe",
            stage="calibration",
            summary="Recipe loaded for the authorized RAW.",
            data={
                "audit": audit,
                "authorization": approval.model_dump(mode="json"),
                "parameters": asdict(params),
            },
        )

    def audit_capture_conditions(
        self, manifest: dict[str, Any], raw_path: str | None = None
    ) -> dict[str, Any]:
        """Audit acquisition metadata; does not validate or apply the manifest."""
        from scientific_raw.calibration.capture_audit import audit_capture

        target = Path(raw_path) if raw_path else self.session.raw_path
        if target is None:
            raise McpPreconditionError(
                "No RAW is loaded.", stage="input", missing_prerequisite="raw_path"
            )
        win = self._window()
        if win is not None:
            document = deepcopy(manifest)
            task_id = win._start_mcp_read_task(
                "Auditing capture", lambda: audit_capture(document, inspect_raw_service(target))
            )
            return self._envelope(
                action="audit_capture_conditions",
                stage="input",
                summary="Audit started.",
                data={"status": "running", "task_id": task_id, "result_tool": "get_task_status"},
            )
        try:
            result = audit_capture(manifest, inspect_raw_service(target))
        except (ScientificRawError, OSError, ValueError) as exc:
            raise ScientificRawMcpError(
                str(exc), code="CAPTURE_AUDIT_ERROR", stage="input"
            ) from exc
        return self._envelope(
            action="audit_capture_conditions",
            stage="input",
            summary="Capture audit; it authorizes no correction.",
            data=result,
        )

    def load_raw_file(self, raw_path: str, *, render_preview: bool = True) -> dict[str, Any]:
        """Load and inspect a RAW capture into the active session and GUI."""
        path = Path(raw_path)
        if not path.is_file():
            raise McpParameterError(
                f"The RAW file does not exist: '{path}'.",
                stage="input",
                parameter="raw_path",
            )
        win = self._window()
        if win is not None:
            task_id = win.input_section.start_raw_path(
                path, render_preview=render_preview, origin="mcp"
            )
            if task_id is None:
                raise ScientificRawMcpError(
                    "A task is in progress; wait for it to finish.",
                    code="TASK_BUSY",
                    stage="input",
                    details={"active": self.session.tasks.snapshot()["active"]},
                )
            return self._envelope(
                action="load_raw_file",
                stage="input",
                summary="RAW load started.",
                data={
                    "status": "running",
                    "task_id": task_id,
                    "result_tool": "get_session_overview",
                },
            )
        try:
            report = inspect_raw_service(path)
        except (ScientificRawError, OSError) as exc:
            raise ScientificRawMcpError(str(exc), code="RAW_LOAD_ERROR", stage="input") from exc

        self.session.scratch.rotate()
        if self.session.recipe_authorization is not None:
            self.session.manifest_path = None
            self.session.profile_path = None
            self.session.calibration = None
            self.session.chart_neutral = None
            self.session.chart_tone_nodes = None
            self.session.chart_exposure_gain = None
            self.session.chart_wb_evidence = None
            self.session.chart_tone_evidence = None
            self.session.params = _default_develop_parameters()
        self.session.raw_path = path
        self.session.recipe_authorization = None
        self.session.inspection = report
        discovery = discover_adjacent_cal(path)
        self.session.cal_discovery = discovery
        self.session.manifest_path = accept_discovered_cal(self.session, discovery)
        self.session.calibration = None
        self.session.calibration_validation_pending = True
        self._invalidate_headless_noise()
        self._discard_headless_detail()
        self._discard_headless_loupe()
        self._last_export_report = None
        if hasattr(self.session, "last_export_report"):
            self.session.last_export_report = None
            self.session.last_export_context = None
        self._headless_preview = None
        self._headless_patches = ()
        self._headless_measurements = None
        self.preview_service.invalidate()

        self._notify_ui("raw_loaded", {"path": str(path), "report": report})
        validation_error = None
        try:
            res = self._revalidate_calibration()
            if res is not None and res.mode == "strict" and res.binding_status == "incompatible":
                raise ScientificRawMcpError(
                    "Calibration is incompatible with the camera in strict mode",
                    stage="calibration",
                )
        except (ScientificRawMcpError, OSError, ValueError) as exc:
            validation_error = str(exc)
            self.session.calibration = None
            discovery.update(validation="error", error=validation_error)
            res = None
        else:
            self.session.calibration_validation_pending = False
            if discovery["status"] == "found":
                discovery["validation"] = "validated"
        self._notify_ui("cal_discovery_updated", {"discovery": discovery})
        preview_data: dict[str, Any] | None = None
        if render_preview and validation_error is None:
            preview_env = self.render_preview()
            preview_data = preview_env["data"]

        self._record_log(f"RAW loaded: {path.name}")
        return self._envelope(
            action="load_raw_file",
            stage="input",
            summary=f"RAW loaded: '{path.name}' ({report.geometry.visible_size[0]}×{report.geometry.visible_size[1]}).",
            data={
                "raw_path": str(path),
                "inspection": report.model_dump(mode="json"),
                "cal_discovery": discovery,
                "calibration": res.model_dump(mode="json") if res is not None else None,
                "preview": preview_data,
            },
        )

    def get_scratch_settings(self) -> dict[str, Any]:
        status = self.session.scratch.status()
        try:
            status.update(validate_directory(Path(str(status["directory"]))))
        except (OSError, ValueError) as exc:
            status["availability_error"] = str(exc)
            effective_dir = status.get("effective_directory")
            if isinstance(effective_dir, str) and effective_dir:
                try:
                    effective_info = validate_directory(Path(effective_dir))
                except (OSError, ValueError):
                    pass
                else:
                    status["free_bytes"] = effective_info["free_bytes"]
                    status["total_bytes"] = effective_info["total_bytes"]
        fallback_warning = status.get("fallback_warning")
        warnings_list = (
            [str(fallback_warning)]
            if isinstance(fallback_warning, str) and fallback_warning
            else []
        )
        return self._envelope(
            action="get_scratch_settings",
            stage="session",
            summary="Temporary directory status",
            data=status,
            warnings=warnings_list,
        )

    def render_high_fidelity_preview(self) -> dict[str, Any]:
        from scientific_raw.gui.hfp_service import capture_hfp_request, render_hfp_with_fallback

        try:
            request = capture_hfp_request(self.session)
            win = self._window()
            if win is not None:
                if win._hfp_running:
                    raise ValueError("A High-Fidelity Preview is already running")
                win._start_hfp()
                result = self.get_high_fidelity_preview()
                result["action"] = "render_high_fidelity_preview"
                return result
            revision = self.session.noise_revision
            outcome = render_hfp_with_fallback(request, self.session.scratch)
            self._headless_hfp_diagnostic = outcome if isinstance(outcome, dict) else None
            if not isinstance(outcome, dict):
                self._headless_hfp = outcome
            self._headless_hfp_revision = revision
            result = self.get_high_fidelity_preview()
            result["action"] = "render_high_fidelity_preview"
            return result
        except (OSError, ValueError, ScientificRawError) as exc:
            raise ScientificRawMcpError(str(exc), code="HFP_ERROR", stage="preview") from exc

    def get_high_fidelity_preview(
        self, *, include_image: bool = False, max_dimension: int = 1024
    ) -> dict[str, Any]:
        win = self._window()
        result = win._hfp_result if win is not None else self._headless_hfp
        running = bool(win is not None and win._hfp_running)
        stale = (
            bool(win._hfp_stale)
            if win is not None
            else (result is not None and self._headless_hfp_revision != self.session.noise_revision)
        )
        diagnostic = win._hfp_diagnostic if win is not None else self._headless_hfp_diagnostic
        error = (
            win._hfp_error_message
            if win is not None
            else (diagnostic["message"] if diagnostic else None)
        )
        if diagnostic is not None:
            stale = result is not None
        data: dict[str, Any] = {
            "status": "running"
            if running
            else "error"
            if error
            else "stale"
            if stale
            else "ready"
            if result is not None
            else "unavailable",
            "error": error,
            "diagnostic": diagnostic,
            "image": None,
        }
        if result is not None:
            data.update(result.metadata)
            data["histogram"] = {**result.histogram, "stale": stale}
            if include_image:
                from PIL import Image

                image = Image.fromarray(result.image)
                image.thumbnail((max_dimension, max_dimension))
                output = io.BytesIO()
                image.save(output, format="PNG")
                data["image"] = {
                    "mime_type": "image/png",
                    "width": image.width,
                    "height": image.height,
                    "base64": base64.b64encode(output.getvalue()).decode("ascii"),
                }
        return self._envelope(
            action="get_high_fidelity_preview", stage="preview", summary="HFP status", data=data
        )

    def _discard_headless_loupe(self) -> None:
        if self._headless_loupe is not None:
            self._headless_loupe.close()
            self._headless_loupe = None

    def render_sharpness_loupe(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        size: int = 512,
        original: bool = False,
        include_image: bool = True,
    ) -> dict[str, Any]:
        """One crop of the export development with the session's sharpening, at 100 %."""
        from scientific_raw.detail.loupe import (
            build_loupe_base,
            loupe_request_from_state,
            to_display,
        )
        from scientific_raw.detail.sharpen import SharpenSettings

        def answer(
            status: str, data: dict[str, Any], warnings: tuple[str, ...] = ()
        ) -> dict[str, Any]:
            return self._envelope(
                action="render_sharpness_loupe",
                stage="detail",
                summary=f"Sharpness loupe: {status}.",
                data={"status": status, **data},
                warnings=warnings,
            )

        try:
            request = loupe_request_from_state(self.session)
            win = self._window()
            if win is not None:
                win._open_loupe()
                dialog = win.loupe_dialog
                if dialog.status == "error":
                    raise ValueError(dialog._message)
                if dialog.status != "ready" or dialog.base is None:
                    return answer("running", {"result_tool": "render_sharpness_loupe"})
                base = dialog.base
            else:
                base = self._headless_loupe
                if base is None or base.fingerprint != request.fingerprint():
                    self._discard_headless_loupe()
                    base = self._headless_loupe = build_loupe_base(request, self.session.scratch)
            p = self.session.params
            settings = SharpenSettings(
                amount=p.sharpen_amount,
                method=p.sharpen_method,
                radius=p.sharpen_radius,
                noise_threshold=p.sharpen_noise_threshold,
                halo_limit=p.sharpen_halo_limit,
            )
            box = base.box(x, y, size)
            height, width = base.size
            if original:
                xyz, diagnostics = base.original(box), None
            else:
                xyz, diagnostics = base.sharpened(box, settings)
            if win is not None:
                left, top, w, h = box
                win.loupe_dialog._center = (left + w // 2, top + h // 2)
                win.loupe_dialog.original.setChecked(original)
                win.loupe_dialog.render_crop()
            image = None
            if include_image:
                from PIL import Image

                output = io.BytesIO()
                Image.fromarray(to_display(xyz)).save(output, format="PNG")
                image = {
                    "mime_type": "image/png",
                    "width": box[2],
                    "height": box[3],
                    "base64": base64.b64encode(output.getvalue()).decode("ascii"),
                }
        except InterruptedError as exc:
            raise ScientificRawMcpError(str(exc), code="LOUPE_CANCELLED", stage="detail") from exc
        except (ScientificRawError, OSError, ValueError) as exc:
            code = exc.code.value if isinstance(exc, ScientificRawError) else "LOUPE_ERROR"
            raise ScientificRawMcpError(str(exc), code=code, stage="detail") from exc
        return answer(
            "ready",
            {
                "image_size": [width, height],
                "box": dict(zip(("left", "top", "width", "height"), box, strict=True)),
                "settings": asdict(settings),
                "original": original,
                "diagnostics": diagnostics,
                "noise_estimate": base.noise.as_dict(),
                "display": "srgb_8bit",
                "image": image,
            },
            base.warnings,
        )

    def set_scratch_directory(self, directory: str) -> dict[str, Any]:
        try:
            validate_directory(Path(directory))
            self.session.scratch.retire_for_reconfiguration()
            self.session.scratch = ScratchSession()
            info = save_directory(Path(directory))
        except (OSError, ValueError) as exc:
            raise McpParameterError(str(exc), parameter="directory") from exc
        return self._envelope(
            action="set_scratch_directory",
            stage="session",
            summary="Temporary directory updated",
            data=dict(info),
        )

    def _discard_recipe_adjustments(self) -> None:
        if self.session.recipe_authorization is not None:
            self.session.chart_neutral = None
            self.session.chart_tone_nodes = None
            self.session.chart_exposure_gain = None
            self.session.chart_wb_evidence = None
            self.session.chart_tone_evidence = None
        self.session.recipe_authorization = None

    def load_calibration_manifest(self, manifest_path: str) -> dict[str, Any]:
        """Load and validate a *.cal manifest into the active session."""
        path = Path(manifest_path)
        if not path.is_file():
            raise McpParameterError(
                f"The JSON file does not exist: '{path}'.",
                stage="calibration",
                parameter="manifest_path",
            )
        self._discard_recipe_adjustments()
        self.session.cal_discovery = None
        outcome = add_manifest(self.session, path)
        self._invalidate_headless_noise()
        if self._window() is None:
            self._headless_measurements = None
            self._headless_reference = None
            self._headless_neutral_ids = ()
        self._notify_ui(
            "manifest_loaded", {"path": str(path), "removed_dcp": outcome == "replaced"}
        )
        win = self._window()
        if win is not None:
            task_id = win.input_section._revalidate_calibration()
            if task_id is None:
                raise ScientificRawMcpError(
                    "The validation could not be started.", code="TASK_BUSY", stage="calibration"
                )
            return self._envelope(
                action="load_calibration_manifest",
                stage="calibration",
                summary="CAL validation started.",
                data={
                    "status": "running",
                    "task_id": task_id,
                    "manifest_path": str(path),
                    "result_tool": "get_session_overview",
                    "source_pairing": outcome,
                },
            )
        res = self._revalidate_calibration()
        assert res is not None
        if self._window() is None and self.session.raw_path is not None:
            self.render_preview()
        self._record_log(f"JSON manifest loaded: {path.name}")
        return self._envelope(
            action="load_calibration_manifest",
            stage="calibration",
            summary=f"Manifest '{path.name}' validated ({res.profile_source}, {res.binding_status}).",
            data={
                "manifest_path": str(path),
                "calibration": res.model_dump(mode="json"),
                "source_pairing": outcome,
            },
        )

    def load_dcp_profile(self, profile_path: str) -> dict[str, Any]:
        """Load and validate an optional external *.dcp profile into the active session."""
        path = Path(profile_path)
        if not path.is_file():
            raise McpParameterError(
                f"The DCP file does not exist: '{path}'.",
                stage="calibration",
                parameter="profile_path",
            )
        if (
            self.session.manifest_path is not None
            and dcp_relation(self.session.manifest_path, path) == "included"
        ):
            return self._envelope(
                action="load_dcp_profile",
                stage="calibration",
                summary=f"'{path.name}' is not loaded: the CAL already carries this profile.",
                data={"profile_path": None, "source_pairing": "included"},
            )
        self._discard_recipe_adjustments()
        outcome = add_profile(self.session, path)
        self._invalidate_headless_noise()
        if self._window() is None:
            self._headless_measurements = None
            self._headless_reference = None
            self._headless_neutral_ids = ()
        self._notify_ui("profile_loaded", {"path": str(path), "removed_cal": outcome == "replaced"})
        win = self._window()
        if win is not None:
            task_id = win.input_section._revalidate_calibration()
            if task_id is None:
                raise ScientificRawMcpError(
                    "The validation could not be started.", code="TASK_BUSY", stage="calibration"
                )
            return self._envelope(
                action="load_dcp_profile",
                stage="calibration",
                summary="DCP validation started.",
                data={
                    "status": "running",
                    "task_id": task_id,
                    "profile_path": str(path),
                    "result_tool": "get_session_overview",
                    "source_pairing": outcome,
                },
            )
        res = self._revalidate_calibration()
        assert res is not None
        if self._window() is None and self.session.raw_path is not None:
            self.render_preview()
        self._record_log(f"DCP profile loaded: {path.name}")
        return self._envelope(
            action="load_dcp_profile",
            stage="calibration",
            summary=f"DCP profile '{path.name}' validated ({res.profile_source}, {res.binding_status}).",
            data={
                "profile_path": str(path),
                "calibration": res.model_dump(mode="json"),
                "source_pairing": outcome,
            },
        )

    def clear_calibration_sources(
        self, *, clear_manifest: bool = True, clear_profile: bool = True
    ) -> dict[str, Any]:
        """Clear loaded JSON manifest and/or external DCP profile."""
        self._discard_recipe_adjustments()
        if clear_manifest:
            self.session.manifest_path = None
            self.session.cal_discovery = None
        if clear_profile:
            self.session.profile_path = None
        if (clear_manifest and self.session.params.color_source == "cal") or (
            clear_profile and self.session.params.color_source == "dcp"
        ):
            self.session.params.color_source = "auto"
        self._invalidate_headless_noise()
        if self._window() is None:
            self._headless_measurements = None
            self._headless_reference = None
            self._headless_neutral_ids = ()
        self._notify_ui(
            "calibration_cleared",
            {"clear_manifest": clear_manifest, "clear_profile": clear_profile},
        )
        win = self._window()
        if win is not None:
            task_id = win.input_section._revalidate_calibration()
            return self._envelope(
                action="clear_calibration_sources",
                stage="calibration",
                summary="Calibration sources updated.",
                data={
                    "manifest_path": str(self.session.manifest_path)
                    if self.session.manifest_path
                    else None,
                    "profile_path": str(self.session.profile_path)
                    if self.session.profile_path
                    else None,
                    "calibration": None,
                    "validation_task_id": task_id,
                },
            )
        res = self._revalidate_calibration()
        return self._envelope(
            action="clear_calibration_sources",
            stage="calibration",
            summary="Calibration sources updated.",
            data={
                "manifest_path": str(self.session.manifest_path)
                if self.session.manifest_path
                else None,
                "profile_path": str(self.session.profile_path)
                if self.session.profile_path
                else None,
                "calibration": res.model_dump(mode="json") if res is not None else None,
            },
        )

    def validate_calibration(
        self,
        *,
        manifest_path: str | None = None,
        profile_path: str | None = None,
        raw_path: str | None = None,
        mode: Literal["strict", "standard"] | None = None,
    ) -> dict[str, Any]:
        """Run validate_calibration_service on session or explicit paths."""
        mf = Path(manifest_path) if manifest_path else self.session.manifest_path
        pf = Path(profile_path) if profile_path else self.session.profile_path
        rw = Path(raw_path) if raw_path else self.session.raw_path
        md = mode or self.session.params.mode
        source = "auto" if manifest_path or profile_path else self._color_source()
        if mf is None and pf is None and source != "catalog":
            raise McpPreconditionError(
                "At least a JSON manifest or a DCP file is required to validate.",
                stage="calibration",
                missing_prerequisite="manifest_path or profile_path",
            )
        win = self._window()
        if win is not None:
            task_id = win._start_mcp_read_task(
                "Validating calibration",
                lambda: {
                    "calibration": validate_calibration_service(
                        manifest_path=mf, profile_path=pf, raw_path=rw, mode=md, color_source=source
                    ).model_dump(mode="json")
                },
            )
            return self._envelope(
                action="validate_calibration",
                stage="calibration",
                summary="Validation started.",
                data={"status": "running", "task_id": task_id, "result_tool": "get_task_status"},
            )
        try:
            res = validate_calibration_service(
                manifest_path=mf, profile_path=pf, raw_path=rw, mode=md, color_source=source
            )
        except (ScientificRawError, OSError) as exc:
            raise ScientificRawMcpError(
                str(exc), code="CALIBRATION_VALIDATION_ERROR", stage="calibration"
            ) from exc
        return self._envelope(
            action="validate_calibration",
            stage="calibration",
            summary=f"Validation ({md}): source={res.profile_source}, binding={res.binding_status}.",
            data={"calibration": res.model_dump(mode="json")},
        )

    def render_preview(self) -> dict[str, Any]:
        """Compute fast float32 superpixel preview and update GUI canvas & histogram."""
        raw_path = self.session.raw_path
        if self.session.calibration_validation_pending:
            raise McpPreconditionError(
                "The calibration is pending or failed its validation.",
                stage="preview",
                missing_prerequisite="validated_calibration",
            )
        if raw_path is None:
            raise McpPreconditionError(
                "The preview cannot be built: load a RAW image first.",
                stage="preview",
                missing_prerequisite="raw_path",
            )
        win = self._window()
        if win is not None:
            win._preview_timer.stop()
            task_id = win._run_fast_preview(origin="mcp")
            if task_id is None:
                raise McpPreconditionError(
                    "The preview cannot be started yet.",
                    stage="preview",
                    missing_prerequisite="preview_ready",
                )
            return self._envelope(
                action="render_preview",
                stage="preview",
                summary="Preview started.",
                data={"status": "running", "task_id": task_id, "result_tool": "get_preview_data"},
            )
        p = self.session.params
        try:
            from scientific_raw.gui.preview_service import render_stored_preview
            from scientific_raw.gui.state import (
                lca_active,
                lca_options_from_parameters,
                lens_options_from_parameters,
            )

            result = render_stored_preview(
                self.preview_service,
                self.session.scratch,
                raw_path,
                manifest_path=self.session.manifest_path,
                profile_path=self.session.profile_path,
                color_source=self._color_source(),
                **(
                    {"recipe_authorization": self.session.recipe_authorization}
                    if self.session.recipe_authorization
                    else {}
                ),
                wb_mode=p.wb_mode,
                exposure_ev=p.exposure_ev,
                camera_neutral_override=self.session.chart_neutral,
                chart_tone_nodes=self.session.chart_tone_nodes,
                chart_exposure_gain=self.session.chart_exposure_gain,
                lca_enabled=lca_active(p),
                lca_options=lca_options_from_parameters(p),
                apply_hue_sat_map=p.apply_hue_sat_map,
                apply_look_table=p.apply_look_table,
                apply_tone_curve=p.apply_tone_curve,
                apply_baseline_exposure=p.apply_baseline_exposure,
                lens_options=lens_options_from_parameters(p),
                backend=compute_device(),
            )
        except (ScientificRawError, OSError, ValueError) as exc:
            raise ScientificRawMcpError(
                f"Error building the preview: {exc}", code="PREVIEW_ERROR", stage="preview"
            ) from exc

        self._headless_preview = result if self._window() is None else None
        self._notify_ui("preview_ready", {"result": result})
        h, w = result.display_rgb_u8.shape[:2]
        return self._envelope(
            action="render_preview",
            stage="preview",
            summary=f"Fast preview built ({w}×{h} px, calibrated_rgb={result.calibrated_rgb}).",
            data={
                "width": w,
                "height": h,
                "below_zero_fraction": float(result.below_zero_fraction),
                "above_one_fraction": float(result.above_one_fraction),
                "wb_applied": bool(result.wb_applied),
                "calibrated_rgb": bool(result.calibrated_rgb),
                "storage": result.storage,
            },
        )

    def get_preview_data(
        self, *, include_image: bool = False, max_dimension: int = 1024
    ) -> dict[str, Any]:
        active = self.session.tasks.snapshot()["active"]
        if active is not None and active["kind"] == PREVIEW:
            raise ScientificRawMcpError(
                "The preview is in progress.",
                code="TASK_BUSY",
                stage="preview",
                details={"active": active},
            )
        """Return preview statistics, visible histogram curves and an optional bounded PNG."""
        if type(max_dimension) is not int or not 1 <= max_dimension <= 4096:
            raise McpParameterError(
                "max_dimension must be between 1 and 4096.", parameter="max_dimension"
            )
        win = self._window()
        preview = win._latest_preview if win is not None else self._headless_preview
        if preview is None:
            raise McpPreconditionError(
                "No preview is available.", stage="preview", missing_prerequisite="preview"
            )
        data: dict[str, Any] = {
            "shape": list(preview.display_rgb_u8.shape),
            "below_zero_fraction": float(preview.below_zero_fraction),
            "above_one_fraction": float(preview.above_one_fraction),
            "wb_applied": bool(preview.wb_applied),
            "calibrated_rgb": bool(preview.calibrated_rgb),
            "representation": "display_preview_superpixel",
            "storage": getattr(preview, "storage", "memory"),
            "histogram": None,
            "image": None,
        }
        if win is not None:
            hist = win.histogram
            curves = {}
            for name, curve in hist._curves.items():
                x, y = curve.getData()
                if x is not None and y is not None and len(x):
                    curves[name] = {"x": np.asarray(x).tolist(), "y": np.asarray(y).tolist()}
            data["histogram"] = {
                "channel": hist.channel_combo.currentData(),
                "scale": hist.scale_combo.currentData(),
                "selected_patches": hist.scope_button.isChecked(),
                "scope": "hfp"
                if hist.hfp_button.isChecked()
                else "selection"
                if hist.scope_button.isChecked()
                else "full",
                "hfp_available": hist._hfp_histogram is not None,
                "hfp_stale": bool(win._hfp_stale) if hist._hfp_histogram is not None else None,
                "curves": curves,
                "values": "display_heights_normalized_to_peak",
            }
            data["view"] = {
                "zoom_percent": win.preview_canvas.current_zoom_percent(),
                "chart_hidden": win.chart_controls.visibility_button.isChecked(),
                "point_samples": list(win._point_samples),
            }
        if include_image:
            from PIL import Image

            image = Image.fromarray(preview.display_rgb_u8)
            image.thumbnail((max_dimension, max_dimension))
            output = io.BytesIO()
            image.save(output, format="PNG")
            data["image"] = {
                "mime_type": "image/png",
                "width": image.width,
                "height": image.height,
                "base64": base64.b64encode(output.getvalue()).decode("ascii"),
            }
        return self._envelope(
            action="get_preview_data", stage="preview", summary="Preview data.", data=data
        )

    def set_preview_view(
        self,
        *,
        histogram_channel: str | None = None,
        histogram_scale: str | None = None,
        selected_patches: bool | None = None,
        histogram_scope: str | None = None,
        zoom_percent: float | None = None,
        fit: bool = False,
        chart_hidden: bool | None = None,
    ) -> dict[str, Any]:
        win = self._window()
        if win is None:
            raise McpPreconditionError(
                "The visual controls require the GUI.",
                stage="preview",
                missing_prerequisite="gui_session",
            )
        hist = win.histogram
        channel_index = (
            hist.channel_combo.findData(histogram_channel) if histogram_channel is not None else -1
        )
        scale_index = (
            hist.scale_combo.findData(histogram_scale) if histogram_scale is not None else -1
        )
        if histogram_channel is not None and channel_index < 0:
            raise McpParameterError("Invalid histogram channel.", parameter="histogram_channel")
        if histogram_scale is not None and scale_index < 0:
            raise McpParameterError("Invalid histogram scale.", parameter="histogram_scale")
        if histogram_scope not in (None, "full", "selection", "hfp"):
            raise McpParameterError("Invalid histogram scope.", parameter="histogram_scope")
        if histogram_scope is not None and selected_patches is not None:
            raise McpParameterError(
                "Use histogram_scope or selected_patches, not both.", parameter="histogram_scope"
            )
        if histogram_scope == "hfp" and hist._hfp_histogram is None:
            raise McpPreconditionError(
                "Build the HFP first.", stage="preview", missing_prerequisite="hfp"
            )
        selecting_patches = histogram_scope == "selection" or selected_patches is True
        if selecting_patches and not (
            hist._patch_means or (hist._patch_samples is not None and hist._patch_samples.size)
        ):
            raise McpPreconditionError(
                "Measure the chart patches first.",
                stage="preview",
                missing_prerequisite="chart_measurements",
            )
        target_hfp = histogram_scope == "hfp" or (
            histogram_scope is None and selected_patches is None and hist.hfp_button.isChecked()
        )
        if (
            target_hfp
            and histogram_scale is not None
            and histogram_scale != hist._hfp_histogram["space"]
        ):
            raise McpParameterError(
                "The HFP scale is fixed to the export space used.", parameter="histogram_scale"
            )
        if zoom_percent is not None and (
            not np.isfinite(zoom_percent) or not 20 <= zoom_percent <= 300
        ):
            raise McpParameterError(
                "The zoom must be between 20 and 300 percent.", parameter="zoom_percent"
            )
        if fit and zoom_percent is not None:
            raise McpParameterError("Use fit or zoom_percent, not both.", parameter="zoom_percent")
        if channel_index >= 0:
            hist.channel_combo.setCurrentIndex(channel_index)
        if histogram_scope is not None or selected_patches is not None:
            scope = histogram_scope or ("selection" if selected_patches else "full")
            hist.hfp_button.setChecked(scope == "hfp")
            hist.scope_button.setChecked(scope == "selection")
        if scale_index >= 0:
            hist.scale_combo.setCurrentIndex(scale_index)
        if chart_hidden is not None:
            win.chart_controls.visibility_button.setChecked(chart_hidden)
        if fit:
            win.preview_canvas.fit_to_view()
        elif zoom_percent is not None:
            win.preview_canvas.set_zoom_percent(float(zoom_percent))
        return self._envelope(
            action="set_preview_view",
            stage="preview",
            summary="View updated.",
            data={
                "histogram_channel": hist.channel_combo.currentData(),
                "histogram_scale": hist.scale_combo.currentData(),
                "histogram_scope": "hfp"
                if hist.hfp_button.isChecked()
                else "selection"
                if hist.scope_button.isChecked()
                else "full",
                "selected_patches": hist.scope_button.isChecked(),
                "zoom_percent": win.preview_canvas.current_zoom_percent(),
                "chart_hidden": win.chart_controls.visibility_button.isChecked(),
            },
        )

    def measure_preview_point(self, *, x: int, y: int, color_space: str = "srgb") -> dict[str, Any]:
        """Measure one superpixel and its corresponding native 2×2 CFA support."""
        from scientific_raw.measurement.regions import Region

        if type(x) is not int or type(y) is not int or x < 0 or y < 0:
            raise McpParameterError("The coordinates must be non-negative integers.", parameter="x")
        if color_space not in ("srgb", "adobe_rgb", "prophoto"):
            raise McpParameterError("Invalid color space.", parameter="color_space")
        win = self._window()
        preview = win._latest_preview if win is not None else self._headless_preview
        frame, pattern = self.preview_service._cached_frame, self.preview_service._cached_pattern
        if preview is None or frame is None or pattern is None:
            raise McpPreconditionError(
                "A current RAW and preview are required.",
                stage="preview",
                missing_prerequisite="preview",
            )
        if y >= preview.linear_rgb.shape[0] or x >= preview.linear_rgb.shape[1]:
            raise McpParameterError("The point is outside the preview.", parameter="x")
        if win is not None:

            def measure_point() -> dict[str, Any]:
                region = Region(x, y, x + 1, y + 1)
                patch = PatchRegion(
                    "point", region, region.raw_support(), raw_selection=np.ones((2, 2), dtype=bool)
                )
                invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
                raw = measure_cfa(
                    frame.buffer.data, pattern, patch.raw, invalid, patch.raw_selection
                )
                color = preview_patch_color(
                    preview.linear_rgb,
                    patch,
                    calibrated_rgb=preview.calibrated_rgb,
                    color_space=color_space,
                    invalid_mask=invalid,
                )
                return {
                    "preview_xy": [x, y],
                    "raw_bounds": [patch.raw.x0, patch.raw.y0, patch.raw.x1, patch.raw.y1],
                    "capture_sha256": frame.source_sha256,
                    "cfa_statistics": raw,
                    "preview_color": {
                        k: (v.tolist() if isinstance(v, np.ndarray) else v)
                        for k, v in color.items()
                    },
                    "qualification": "One superpixel cell; it is not a noise measurement.",
                }

            task_id = win._start_mcp_read_task("Measuring point", measure_point)
            return self._envelope(
                action="measure_preview_point",
                stage="preview",
                summary="Measurement started.",
                data={"status": "running", "task_id": task_id, "result_tool": "get_task_status"},
            )
        region = Region(x, y, x + 1, y + 1)
        patch = PatchRegion(
            "point", region, region.raw_support(), raw_selection=np.ones((2, 2), dtype=bool)
        )
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        raw = measure_cfa(frame.buffer.data, pattern, patch.raw, invalid, patch.raw_selection)
        color = preview_patch_color(
            preview.linear_rgb,
            patch,
            calibrated_rgb=preview.calibrated_rgb,
            color_space=color_space,
            invalid_mask=invalid,
        )
        result_color = {
            k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in color.items()
        }
        return self._envelope(
            action="measure_preview_point",
            stage="preview",
            summary="Preview sample.",
            data={
                "preview_xy": [x, y],
                "raw_bounds": [patch.raw.x0, patch.raw.y0, patch.raw.x1, patch.raw.y1],
                "capture_sha256": frame.source_sha256,
                "cfa_statistics": raw,
                "preview_color": result_color,
                "qualification": "One superpixel cell; it is not a noise measurement.",
            },
        )

    def get_chart_analysis(self) -> dict[str, Any]:
        """Return structured current and baseline chart series used by OECF and WB."""
        active = self.session.tasks.snapshot()["active"]
        if active is not None and active["kind"] in {CHART_MEASURE, CHART_WB, CHART_TONE}:
            raise ScientificRawMcpError(
                "The chart analysis is in progress.",
                code="TASK_BUSY",
                stage="chart",
                details={"active": active},
            )
        from scientific_raw.measurement.plot_data import graph_data, wb_calibration_plot_data

        def safe(value: Any) -> Any:
            if isinstance(value, np.ndarray):
                return safe(value.tolist())
            if isinstance(value, np.generic):
                return safe(value.item())
            if isinstance(value, float) and not np.isfinite(value):
                return None
            if isinstance(value, dict):
                return {str(k): safe(v) for k, v in value.items()}
            if isinstance(value, (tuple, list)):
                return [safe(v) for v in value]
            return value

        win = self._window()
        inputs = (
            win._calibration_inputs
            if win is not None
            else (
                (self._headless_measurements, self._headless_reference, self._headless_neutral_ids)
                if self._headless_measurements is not None
                else None
            )
        )
        if inputs is None:
            raise McpPreconditionError(
                "There are no chart measurements.",
                stage="chart",
                missing_prerequisite="chart_measurements",
            )
        measurements, reference, neutral_ids = inputs
        bars, points = graph_data(measurements, reference, neutral_ids)
        for bar in bars:
            bar["color"] = [int(value) for value in bar["color"]]
        wb = (
            wb_calibration_plot_data(measurements, reference, neutral_ids)
            if reference is not None
            else None
        )
        if wb is not None:
            wb = {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in wb.items()}
        baseline = getattr(win, "_wb_baseline_measurements", None) if win is not None else None
        baseline_wb = (
            wb_calibration_plot_data(baseline, reference, neutral_ids)
            if baseline is not None and reference is not None
            else None
        )
        if baseline_wb is not None:
            baseline_wb = {
                k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in baseline_wb.items()
            }
        return self._envelope(
            action="get_chart_analysis",
            stage="chart",
            summary="Chart series.",
            data={
                "capture_sha256": self.session.inspection.file_sha256
                if self.session.inspection
                else None,
                "manifest_sha256": self.session.calibration.manifest_sha256
                if self.session.calibration
                else None,
                "chart_id": win.chart_controls.chart_combo.currentData()
                if win is not None
                else self._headless_chart_id,
                "chart_orientation": self._chart_orientation(),
                "reference": reference.description if reference is not None else None,
                "reference_white_xyz": safe(reference.white_xyz) if reference is not None else None,
                "reference_labs": safe(reference.labs) if reference is not None else None,
                "neutral_sequence": list(neutral_ids),
                "delta_e_bars": bars,
                "oecf_current": points,
                "oecf_baseline": deepcopy(getattr(win, "_tone_baseline_points", None))
                if win is not None
                else None,
                "wb_current": wb,
                "wb_baseline": baseline_wb,
                "oecf_diagnosis": safe(win.oecf_tab._last_diagnosis) if win is not None else None,
                "wb_diagnosis": safe(win.wb_tab._last_diagnosis) if win is not None else None,
                "display_cards": (
                    {
                        key: [
                            {"label": c.title_label.text(), "value": c.value_label.text()}
                            for c in tab.cards
                        ]
                        for key, tab in (
                            ("delta_e", win.delta_tab),
                            ("oecf", win.oecf_tab),
                            ("wb", win.wb_tab),
                            ("lca", win.lca_tab),
                        )
                    }
                    if win is not None
                    else None
                ),
                "wb_evidence": deepcopy(self.session.chart_wb_evidence),
                "tone_evidence": deepcopy(self.session.chart_tone_evidence),
                "wb_applied": self.session.chart_neutral is not None,
                "tone_applied": self.session.chart_tone_nodes is not None
                or self.session.chart_exposure_gain is not None,
                "chart_tone_nodes": deepcopy(self.session.chart_tone_nodes),
                "chart_exposure_gain": self.session.chart_exposure_gain,
                "qualification": "preview_superpixel; a missing reference is expressed as null",
            },
        )

    def get_chart_regions(self, *, include_masks: bool = False) -> dict[str, Any]:
        """Return current chart geometry; masks are optional bounded packed bits."""
        win = self._window()
        regions = win._chart_patches if win is not None else self._headless_patches
        if not regions:
            raise McpPreconditionError(
                "No chart is placed.", stage="chart", missing_prerequisite="chart_roi"
            )
        chart_id = (
            win.chart_controls.chart_combo.currentData()
            if win is not None
            else self._headless_chart_id
        )
        chart = next((c for c in self._get_catalog().charts if c.id == chart_id), None)
        neutral_ids = frozenset(chart.neutral_sequence if chart is not None else ())
        total = sum(p.raw_selection.size for p in regions if p.raw_selection is not None)
        if include_masks and total > 4_000_000:
            raise McpParameterError(
                "The masks exceed the budget of 4 million samples.", parameter="include_masks"
            )
        items = []
        for p in regions:
            mask = p.raw_selection
            data = {
                "patch_id": p.patch_id,
                "catalog_neutral": p.patch_id in neutral_ids,
                "raw_bounds": [p.raw.x0, p.raw.y0, p.raw.x1, p.raw.y1],
                "preview_bounds": [p.preview.x0, p.preview.y0, p.preview.x1, p.preview.y1],
                "polygon_preview": [list(point) for point in p.polygon],
                "sampling_polygon_preview": [list(point) for point in p.sampling_polygon],
                "mask_shape": list(mask.shape) if mask is not None else None,
                "mask_sha256": hashlib.sha256(np.ascontiguousarray(mask).tobytes()).hexdigest()
                if mask is not None
                else None,
            }
            if include_masks and mask is not None:
                data["mask_packed_base64"] = base64.b64encode(
                    np.packbits(mask.ravel(), bitorder="big").tobytes()
                ).decode("ascii")
                data["mask_encoding"] = "numpy.packbits_row_major_big"
            items.append(data)
        return self._envelope(
            action="get_chart_regions",
            stage="chart",
            summary="Chart geometry.",
            data={
                "chart_id": chart_id,
                "orientation": self._chart_orientation(),
                "capture_sha256": self.session.inspection.file_sha256
                if self.session.inspection
                else None,
                "raw_coordinate_system": "RAW_VISIBLE",
                "preview_coordinate_system": "SUPERPIXEL_PREVIEW",
                "regions": items,
            },
        )

    def evaluate_noise_chart(self, *, baseline_only: bool = False) -> dict[str, Any]:
        """Start the same asynchronous local chart evaluation used by the GUI."""
        with self._noise_lock:
            return self._evaluate_noise_chart_locked(baseline_only=baseline_only)

    def _evaluate_noise_chart_locked(self, *, baseline_only: bool = False) -> dict[str, Any]:
        win = self._window()
        if win is None:
            from scientific_raw.execution.cancellation import CancellationToken
            from scientific_raw.gui.state import noise_options_from_parameters
            from scientific_raw.noise.chart_evaluation import evaluate_chart_frame

            frame, pattern = (
                self.preview_service._cached_frame,
                self.preview_service._cached_pattern,
            )
            if (
                self._headless_measurements is None
                or not self._headless_neutral_ids
                or frame is None
                or pattern is None
            ):
                raise McpPreconditionError(
                    "First place and measure a chart with a neutral scale.",
                    stage="noise",
                    missing_prerequisite="neutral_chart_measurements",
                )
            options = None if baseline_only else noise_options_from_parameters(self.session.params)
            if not baseline_only and options is None:
                raise McpPreconditionError(
                    "Noise reduction applies only in standard (Fine Tuning) mode.",
                    stage="noise",
                    missing_prerequisite="calibrated_mode",
                )
            task_id = self.session.tasks.begin("Evaluating chart noise", origin="mcp")
            if task_id is None:
                raise ScientificRawMcpError(
                    "A task is in progress; wait for it to finish.",
                    code="TASK_BUSY",
                    stage="noise",
                    details={"active": self.session.tasks.snapshot()["active"]},
                )
            try:
                self._invalidate_headless_noise()
                generation = self._headless_noise_generation
                token = self._headless_noise_token = CancellationToken()
                by_id = {p.patch_id: p for p in self._headless_patches}
                regions = tuple(
                    deepcopy(by_id[i]) for i in self._headless_neutral_ids if i in by_id
                )
                manifest_path = self.session.manifest_path
                recipe_authorization = deepcopy(self.session.recipe_authorization)
                self.session.noise_analysis_status = "running"
                self.session.noise_analysis_context = {
                    "capture_sha256": frame.source_sha256,
                    "manifest_sha256": (
                        self.session.calibration.manifest_sha256
                        if self.session.calibration
                        else None
                    ),
                    "chart_id": self._headless_chart_id,
                    "neutral_sequence": list(self._headless_neutral_ids),
                    "noise_revision": self.session.noise_revision,
                    "baseline_only": baseline_only,
                    "options": deepcopy(options),
                    "regions": [
                        {
                            "patch_id": p.patch_id,
                            "bounds_raw": [p.raw.x0, p.raw.y0, p.raw.x1, p.raw.y1],
                            "mask_sha256": hashlib.sha256(
                                np.ascontiguousarray(p.raw_selection).tobytes()
                            ).hexdigest()
                            if p.raw_selection is not None
                            else None,
                        }
                        for p in regions
                    ],
                }
            except BaseException as exc:
                self.session.noise_analysis_status = "error"
                self.session.tasks.finish(task_id, error=str(exc))
                raise

            def work() -> None:
                task_error = None
                try:
                    result = evaluate_chart_frame(
                        frame,
                        pattern,
                        regions,
                        manifest_path,
                        options,
                        cancelled=token.is_cancelled,
                        **(
                            {"recipe_authorization": recipe_authorization}
                            if recipe_authorization
                            else {}
                        ),
                    )
                except Exception as exc:
                    task_error = str(exc)
                    with self._noise_lock:
                        if (
                            generation == self._headless_noise_generation
                            and not token.is_cancelled()
                        ):
                            self.session.noise_analysis_error = str(exc)
                            self.session.noise_analysis_status = "error"
                else:
                    with self._noise_lock:
                        if (
                            generation == self._headless_noise_generation
                            and not token.is_cancelled()
                        ):
                            self.session.noise_analysis = result
                            self.session.noise_analysis_status = "completed"
                finally:
                    cancelled = token.is_cancelled()
                    self.session.tasks.finish(
                        task_id,
                        status="cancelled" if cancelled else None,
                        error=task_error or ("Cancelled" if cancelled else None),
                    )

            try:
                threading.Thread(target=work, daemon=True, name="mcp-noise-chart").start()
            except BaseException as exc:
                self.session.noise_analysis_status = "error"
                self.session.tasks.finish(task_id, error=str(exc))
                raise
            return self.get_noise_diagnostics()
        if not win._has_chart_measurements or not getattr(win, "_noise_neutral_ids", ()):
            raise McpPreconditionError(
                "First place and measure a chart with a neutral scale.",
                stage="noise",
                missing_prerequisite="neutral_chart_measurements",
            )
        win._evaluate_noise_chart(baseline_only=baseline_only, origin="mcp")
        return self.get_noise_diagnostics()

    def get_noise_diagnostics(self) -> dict[str, Any]:
        """Return the unrounded shared result, context and asynchronous status."""
        with self._noise_lock:
            status = getattr(self.session, "noise_analysis_status", "unavailable")
            error = getattr(self.session, "noise_analysis_error", None)
            context = deepcopy(getattr(self.session, "noise_analysis_context", None))
            result = deepcopy(getattr(self.session, "noise_analysis", None))
        return self._envelope(
            action="get_noise_diagnostics",
            stage="noise",
            summary=f"Noise evaluation: {status}.",
            data={
                "status": status,
                "error": error,
                "context": context,
                "result": result,
            },
        )

    def cancel_noise_chart(self) -> dict[str, Any]:
        win = self._window()
        if win is None:
            with self._noise_lock:
                running = self.session.noise_analysis_status == "running"
                if running and self._headless_noise_token is not None:
                    self._headless_noise_token.cancel()
                    self._headless_noise_generation += 1
                    self.session.noise_analysis_status = "cancelled"
                    self.session.noise_analysis = None
            return self._envelope(
                action="cancel_noise_chart",
                stage="noise",
                summary="Noise cancellation.",
                data={"cancelled": running, "status": self.session.noise_analysis_status},
            )
        running = self.session.noise_analysis_status == "running"
        if running and win._noise_token is not None:
            win._noise_token.cancel()
            win._noise_generation += 1
            self.session.noise_analysis_status = "cancelled"
            self.session.noise_analysis = None
            win.noise_tab.clear_noise("Noise evaluation cancelled.")
        return self._envelope(
            action="cancel_noise_chart",
            stage="noise",
            summary="Noise cancellation.",
            data={"cancelled": running, "status": self.session.noise_analysis_status},
        )

    def analyze_detail(self, *, stage: str = "capture", window: int = 128) -> dict[str, Any]:
        """Start the same background detail analysis as the Detail tab."""
        from scientific_raw.detail.engine import DetailConfig
        from scientific_raw.detail.service import request_from_state, run_detail_analysis

        try:
            DetailConfig(window=window)
            request = request_from_state(self.session, stage, window)
        except (ScientificRawError, ValueError, OSError) as exc:
            raise McpPreconditionError(
                str(exc), stage="detail", missing_prerequisite="raw_and_stage_settings"
            ) from exc
        active = self.session.tasks.snapshot()["active"]
        if active is not None:
            raise ScientificRawMcpError(
                "A task is in progress; wait for it to finish.",
                code="TASK_BUSY",
                stage="detail",
                details={"active": active},
            )
        win = self._window()
        if win is not None:
            win.detail_tab.select(stage=stage, window=window)
            win._start_detail_analysis(origin="mcp")
            return self.get_detail_analysis()

        from scientific_raw.execution.cancellation import CancellationToken

        with self._detail_lock:
            task_id = self.session.tasks.begin("Analyzing detail", origin="mcp")
            if task_id is None:
                raise ScientificRawMcpError(
                    "A task is in progress; wait for it to finish.",
                    code="TASK_BUSY",
                    stage="detail",
                )
            token = self._headless_detail_token = CancellationToken()
            self.session.detail_analysis = None
            self.session.detail_status, self.session.detail_error = "running", None
            scratch = self.session.scratch

        def work() -> None:
            error = None
            try:
                analysis = run_detail_analysis(
                    request, scratch=scratch, cancelled=token.is_cancelled
                )
            except InterruptedError:
                pass
            except Exception as exc:  # reported through the session, never silently
                error = str(exc)
                with self._detail_lock:
                    if token is self._headless_detail_token and not token.is_cancelled():
                        self.session.detail_status, self.session.detail_error = "error", error
            else:
                with self._detail_lock:
                    if token is self._headless_detail_token and not token.is_cancelled():
                        self.session.detail_analysis = analysis
                        self.session.detail_status = "completed"
            finally:
                cancelled = token.is_cancelled()
                self.session.tasks.finish(
                    task_id,
                    status="cancelled" if cancelled else None,
                    error=error or ("Cancelled" if cancelled else None),
                )

        try:
            threading.Thread(target=work, daemon=True, name="mcp-detail").start()
        except BaseException as exc:
            self.session.detail_status, self.session.detail_error = "error", str(exc)
            self.session.tasks.finish(task_id, error=str(exc))
            raise
        return self.get_detail_analysis()

    def _discard_headless_detail(self) -> None:
        if self._window() is not None:
            return
        with self._detail_lock:
            if self._headless_detail_token is not None:
                self._headless_detail_token.cancel()
                self._headless_detail_token = None
            self.session.detail_analysis = None
            self.session.detail_status, self.session.detail_error = "unavailable", None

    def _current_detail(self) -> tuple[Any, str, str | None]:
        """Stored analysis, its status (``stale`` when a setting changed) and error."""
        from scientific_raw.detail.service import request_from_state

        with self._detail_lock:
            analysis = getattr(self.session, "detail_analysis", None)
            status = getattr(self.session, "detail_status", "unavailable")
            error = getattr(self.session, "detail_error", None)
        if analysis is not None and status in ("completed", "stale"):
            try:
                current = request_from_state(
                    self.session, analysis.stage, analysis.result.config.window
                ).fingerprint()
            except (ScientificRawError, ValueError, OSError):
                current = None
            status = "completed" if current == analysis.fingerprint else "stale"
        return analysis, status, error

    def get_detail_analysis(
        self,
        *,
        window_row: int | None = None,
        window_column: int | None = None,
        map_name: str | None = None,
    ) -> dict[str, Any]:
        """Status, versioned report and, on request, one window or one numeric map."""
        from scientific_raw.detail.render import MAP_UNITS, map_values, report

        if (window_row is None) != (window_column is None):
            raise McpParameterError(
                "Give window_row and window_column together.",
                stage="detail",
                parameter="window_row",
            )
        analysis, status, error = self._current_detail()
        data: dict[str, Any] = {
            "status": status,
            "error": error,
            "report": None,
            "window": None,
            "map": None,
        }
        warnings: tuple[str, ...] = ()
        if analysis is not None:
            result = analysis.result
            data["report"] = report(result)
            warnings = tuple(result.warnings)
            if window_row is not None:
                try:
                    data["window"] = result.window_info(window_row, window_column)
                except ScientificRawError as exc:
                    raise McpParameterError(
                        str(exc), stage="detail", parameter="window_row"
                    ) from exc
            if map_name is not None:
                values = map_values(result, map_name)
                data["map"] = {
                    "name": map_name,
                    "unit": MAP_UNITS[map_name],
                    "rows_columns": list(result.grid_shape),
                    "origin_px": list(result.window_origin(0, 0)),
                    "stride_px": result.config.stride,
                    "window_px": result.config.window,
                    "values": [
                        [float(v) if np.isfinite(v) else None for v in row] for row in values
                    ],
                }
        if status == "stale":
            warnings = (*warnings, "Stale result: a setting of this stage changed.")
        return self._envelope(
            action="get_detail_analysis",
            stage="detail",
            summary=f"Detail analysis: {status}.",
            data=data,
            warnings=warnings,
        )

    def cancel_detail_analysis(self) -> dict[str, Any]:
        running = getattr(self.session, "detail_status", None) == "running"
        win = self._window()
        if running and win is not None:
            win._cancel_detail_analysis()
        elif running:
            with self._detail_lock:
                if self._headless_detail_token is not None:
                    self._headless_detail_token.cancel()
                self.session.detail_status = "cancelled"
        return self._envelope(
            action="cancel_detail_analysis",
            stage="detail",
            summary="Cancellation of the detail analysis.",
            data={
                "cancelled": running,
                "status": getattr(self.session, "detail_status", "unavailable"),
            },
        )

    def export_detail_analysis(
        self,
        *,
        output_path: str,
        map_name: str = "fine_band_energy",
        scale_low: float | None = None,
        scale_high: float | None = None,
        opacity: float = 0.65,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Write the JSON report, numeric maps (NPZ) and picture (PNG) of the analysis."""
        from scientific_raw.detail.render import export_analysis

        analysis, status, _ = self._current_detail()
        if analysis is None:
            raise McpPreconditionError(
                "There is no detail analysis to export.",
                stage="detail",
                missing_prerequisite="detail_analysis",
            )
        if (scale_low is None) != (scale_high is None):
            raise McpParameterError(
                "Give scale_low and scale_high together.", stage="detail", parameter="scale_low"
            )
        limits = None if scale_low is None else (float(scale_low), float(scale_high))
        try:
            written = export_analysis(
                analysis.result,
                Path(output_path),
                preview=analysis.preview,
                preview_scale=analysis.preview_scale,
                map_name=map_name,
                limits=limits,
                opacity=opacity,
                overwrite=overwrite,
            )
        except (ScientificRawError, OSError, ValueError) as exc:
            raise McpParameterError(str(exc), stage="detail", parameter="output_path") from exc
        return self._envelope(
            action="export_detail_analysis",
            stage="detail",
            summary="Analysis exported.",
            data={"status": status, "files": written},
            warnings=("Stale result.",) if status == "stale" else (),
        )

    def get_export_status(self) -> dict[str, Any]:
        win = self._window()
        running = bool(win is not None and not win.export_section.export_btn.isEnabled())
        token = win.export_section._noise_cancel_token if win is not None else None
        context = getattr(self.session, "last_export_context", None)
        current_hash = self.session.inspection.file_sha256 if self.session.inspection else None
        same_capture = (
            context.get("capture_sha256") == current_hash
            if context and context.get("capture_sha256") and current_hash
            else None
        )
        return self._envelope(
            action="get_export_status",
            stage="export",
            summary="Export status.",
            data={
                "gui_export_running": running,
                "noise_cancellation_available": bool(
                    token is not None and not token.is_cancelled()
                ),
                "noise_cancellation_requested": bool(token is not None and token.is_cancelled()),
                "last_report": deepcopy(
                    getattr(self.session, "last_export_report", self._last_export_report)
                ),
                "last_report_context": deepcopy(context),
                "matches_current_capture": same_capture,
                "progress": None,
                "progress_reason": "The pipeline publishes no quantitative progress.",
            },
        )

    def cancel_export_noise(self) -> dict[str, Any]:
        win = self._window()
        if win is None:
            raise McpPreconditionError(
                "Cancellation requires an export started in the GUI.",
                stage="export",
                missing_prerequisite="gui_session",
            )
        token = win.export_section._noise_cancel_token
        available = token is not None and not token.is_cancelled()
        if available:
            win.export_section._cancel_noise()
        return self._envelope(
            action="cancel_export_noise",
            stage="export",
            summary="Cancellation requested.",
            data={"requested": available, "scope": "noise_stage_only"},
        )

    def list_lens_profiles(
        self, search: str | None = None, only_exif_matches: bool = True, limit: int = 50
    ) -> dict[str, Any]:
        """Catalogue lenses for the loaded capture; sends only camera make and model."""
        from scientific_raw.optics.lens_catalog import LensCatalogUnavailable, list_lenses

        report = self.session.inspection
        if report is None or not report.camera_make or not report.camera_model:
            raise McpPreconditionError(
                "First load a RAW with a camera identity.",
                stage="optics",
                missing_prerequisite="raw_loaded",
            )
        block = lens_block_of_file(self.session.manifest_path)
        cal_lens = None if block is None else {"id": CAL_LENS_ID, "name": lens_name(block)}
        try:
            lenses = list_lenses(
                report.camera_make,
                report.camera_model,
                exif_lens=report.capture.lens_model,
                search=search,
                focal_mm=report.capture.focal_length_mm,
            )
            lenses = [item for item in lenses if item["covers_focal"]]
        except LensCatalogUnavailable as exc:
            if cal_lens is None:
                raise ScientificRawMcpError(
                    f"Lens catalog not available: {exc}", code=str(exc), stage="optics"
                ) from exc
            lenses = []  # the lens of the CAL needs no catalogue
        if only_exif_matches and not search:
            lenses = [item for item in lenses if item["matches_exif"]]
        return self._envelope(
            action="list_lens_profiles",
            stage="optics",
            summary=f"{len(lenses)} objetivos.",
            data={
                "exif_lens": report.capture.lens_model,
                "total": len(lenses),
                "lenses": lenses[:limit],
                "cal_lens": cal_lens,
            },
        )

    def _camera_identity(self) -> tuple[str, str]:
        report = self.session.inspection
        if report is None or not report.camera_make or not report.camera_model:
            raise McpPreconditionError(
                "First load a RAW with a camera identity.",
                stage="input",
                missing_prerequisite="raw_loaded",
            )
        return report.camera_make, report.camera_model

    def get_camera_data_status(self) -> dict[str, Any]:
        """Downloaded camera data for the loaded capture; never connects."""
        from scientific_raw.catalog import client

        identity = self._camera_identity()
        calibration = self.session.calibration
        status = {
            **client.camera_status(*identity),
            "color": catalog_color_status(*identity),
            "color_source": self.session.params.color_source,
            "active_color": calibration.profile_source if calibration else "none",
        }
        summary = (
            f"Camera data downloaded on {status['downloaded_at'][:10]}."
            if status["cached"]
            else "No downloaded camera data."
        )
        return self._envelope(
            action="get_camera_data_status", stage="input", summary=summary, data=status
        )

    def update_camera_data(self, lens_id: str | None = None) -> dict[str, Any]:
        """Download the camera data again; nothing is applied."""
        from scientific_raw.catalog import client

        camera = self._camera_identity()
        try:
            result = client.update_camera(
                *camera, lens_id=lens_id or self.session.params.lens_id or None
            )
        except client.CatalogUnavailable as exc:
            raise ScientificRawMcpError(
                f"The camera data could not be updated: {exc}", code=str(exc), stage="input"
            ) from exc
        self.preview_service.drop_lens_data()
        return self._envelope(
            action="update_camera_data", stage="input", summary="Camera data updated.", data=result
        )

    def set_catalog_offline(self, offline: bool) -> dict[str, Any]:
        """Forbid or allow connections to the profile service in this session."""
        from scientific_raw.catalog import client

        client.set_offline(offline)
        win = self._window()
        if win is not None:
            win.input_section.catalog_offline.setChecked(offline)
        return self._envelope(
            action="set_catalog_offline",
            stage="input",
            summary="Offline mode enabled." if offline else "Offline mode disabled.",
            data={"offline": offline},
        )

    def estimate_manual_lca(self) -> dict[str, Any]:
        """Automatic LCA estimate of the loaded RAW, written into the manual coefficients."""
        from scientific_raw.gui.preview_service import estimate_lca

        if self.session.raw_path is None:
            raise McpPreconditionError(
                "Load a RAW first.", stage="optics", missing_prerequisite="raw_loaded"
            )
        try:
            estimate = estimate_lca(self.session.raw_path, compute_device())
        except (ScientificRawError, OSError, ValueError) as exc:
            raise ScientificRawMcpError(
                f"The LCA could not be estimated: {exc}", code="LCA_ESTIMATE_ERROR", stage="optics"
            ) from exc
        if estimate["coefficients"]:
            self.update_parameters(
                lca_enabled=True, lca_method="manual", lens_tca=False, **estimate["coefficients"]
            )
        summary = (
            f"LCA estimated ({estimate['status']})."
            if estimate["coefficients"]
            else f"No valid estimate ({estimate['status']}); nothing is changed."
        )
        return self._envelope(
            action="estimate_manual_lca", stage="optics", summary=summary, data=estimate
        )

    def copy_manual_lens(self, source: str, target: str = "distortion") -> dict[str, Any]:
        """Start the manual geometry or aberration from the CAL lens or the chosen database lens."""
        from scientific_raw.gui.preview_service import copy_lca_terms, copy_lens_terms
        from scientific_raw.gui.state import set_distortion_source

        if self.session.raw_path is None:
            raise McpPreconditionError(
                "Load a RAW first.", stage="optics", missing_prerequisite="raw_loaded"
            )
        lens_id = "cal" if source == "cal" else self.session.params.lens_id
        if not lens_id:
            raise McpPreconditionError(
                "First choose a lens from the catalog.",
                stage="optics",
                missing_prerequisite="lens_id",
            )
        try:
            copy = copy_lca_terms if target == "aberration" else copy_lens_terms
            copied = copy(
                self.session.raw_path,
                self.session.manifest_path,
                lens_id,
                recipe_catalog_snapshot(self.session.manifest_path),
            )
        except (ScientificRawError, OSError, ValueError) as exc:
            raise ScientificRawMcpError(
                f"The lens could not be copied: {exc}", code="LENS_COPY_ERROR", stage="optics"
            ) from exc
        if target == "aberration":
            self.update_parameters(
                lca_enabled=True, lca_method="manual", lens_tca=False, **copied["coefficients"]
            )
        else:
            set_distortion_source(self.session.params, "manual")
            self.update_parameters(
                lens_source="manual",
                tca_source=self.session.params.tca_source,
                **copied["parameters"],
            )
        return self._envelope(
            action="copy_manual_lens",
            stage="optics",
            summary=f"Lens copied to the manual controls ({source}).",
            data=copied,
        )

    def get_lca_diagnostics(self) -> dict[str, Any]:
        """Return the most recently completed preview diagnostics."""
        win = self._window()
        preview = win._latest_preview if win is not None else self._headless_preview
        diagnostics = getattr(preview, "lca_diagnostics", None) if preview is not None else None
        if diagnostics is None:
            raise McpPreconditionError(
                "There is no LCA diagnostic in the last preview; enable LCA and build a preview.",
                stage="optics",
                missing_prerequisite="lca_preview",
            )
        return self._envelope(
            action="get_lca_diagnostics",
            stage="optics",
            summary=f"LCA diagnostic of the last preview: {diagnostics['status']}.",
            data={
                "diagnostics": deepcopy(diagnostics),
                "source": "last_completed_preview",
                "dtype": "float32",
            },
            warnings=("LOW_RADIAL_COVERAGE",)
            if "LOW_RADIAL_COVERAGE"
            in diagnostics.get("statistics", {}).get("coverage_warnings", [])
            else (),
        )

    def analyze_lca(
        self,
        *,
        mode: str = "auto",
        roi: tuple[int, int, int, int] | None = None,
        profile: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
        interpolation: str = "catmull_rom",
        dtype: str = "float64",
    ) -> dict[str, Any]:
        """Independently analyze the loaded RAW without mutating session or exporting."""
        raw_path = self.session.raw_path
        if raw_path is None:
            raise McpPreconditionError(
                "Load a RAW image first.", stage="optics", missing_prerequisite="raw_path"
            )
        win = self._window()
        if win is not None:
            isolated = ScientificRawAgentController(session=HeadlessSessionState(raw_path=raw_path))
            profile_snapshot, config_snapshot = deepcopy(profile), deepcopy(config)
            task_id = win._start_mcp_read_task(
                "Analyzing LCA",
                lambda: isolated.analyze_lca(
                    mode=mode,
                    roi=roi,
                    profile=profile_snapshot,
                    config=config_snapshot,
                    interpolation=interpolation,
                    dtype=dtype,
                )["data"],
            )
            return self._envelope(
                action="analyze_lca",
                stage="optics",
                summary="LCA analysis started.",
                data={"status": "running", "task_id": task_id, "result_tool": "get_task_status"},
            )
        from scientific_raw.gui.preview_service import PreviewService
        from scientific_raw.optics.lca_adapter import analyze_lca
        from scientific_raw.optics.lca_engine import Config, Profile

        try:
            service = PreviewService()
            frame, _, pattern = service._load_frame(raw_path)
            buf = service.normalized_cfa(frame, pattern, dtype=dtype, require_levels=True)
            _, result = analyze_lca(
                buf,
                pattern,
                mode=mode,
                roi=roi,
                config=Config(**(config or {})),
                profile=Profile.from_dict(profile) if profile is not None else None,
                interpolation=interpolation,
            )
        except (ScientificRawError, OSError, TypeError, ValueError, KeyError) as exc:
            raise ScientificRawMcpError(
                f"Error analyzing LCA: {exc}", code="LCA_ANALYSIS_ERROR", stage="optics"
            ) from exc
        warnings = (
            ("LOW_RADIAL_COVERAGE",)
            if "LOW_RADIAL_COVERAGE" in result.statistics.get("coverage_warnings", [])
            else ()
        )
        return self._envelope(
            action="analyze_lca",
            stage="optics",
            summary=f"LCA analysis: {result.status}.",
            data={"diagnostics": result.to_dict(), "dtype": dtype, "session_modified": False},
            warnings=warnings,
        )

    def list_chart_catalog(self) -> dict[str, Any]:
        """Return available charts from the internal card catalog."""
        catalog = self._get_catalog()
        charts = [
            {
                "id": c.id,
                "label": c.label,
                "revision": c.revision,
                "analyses": list(c.analyses),
                "aspect_ratio": c.aspect_ratio,
                "rotation_allowed": c.rotation_allowed,
                "fixed_aspect_ratio": c.fixed_aspect_ratio,
                "neutral_sequence": list(c.neutral_sequence),
            }
            for c in catalog.charts
        ]
        return self._envelope(
            action="list_chart_catalog",
            stage="chart",
            summary=f"Chart catalog loaded ({len(charts)} entries).",
            data={"version": catalog.version, "sha256": catalog.sha256, "charts": charts},
        )

    def _chart_orientation(self) -> int:
        win = self._window()
        return win.chart_controls.orientation() if win is not None else self._headless_orientation

    def select_chart_and_place_roi(
        self,
        *,
        chart_id: str | None = None,
        auto_detect: bool = False,
        corners: list[list[float]] | None = None,
        angle: float | None = None,
        orientation: int | None = None,
    ) -> dict[str, Any]:
        """Select a chart from catalog and place or auto-detect its ROI."""
        win = self._window()
        catalog = self._get_catalog()
        resolved_id = chart_id
        if resolved_id is None:
            resolved_id = (
                win.chart_controls.chart_combo.currentData()
                if win is not None
                else self._headless_chart_id
            )
        if not resolved_id:
            if auto_detect:
                resolved_id = "classic"
            else:
                raise McpPreconditionError(
                    "Select a 'chart_id' from the catalog before placing the chart.",
                    stage="chart",
                    missing_prerequisite="chart_id",
                )

        chart = next((c for c in catalog.charts if c.id == resolved_id), None)
        if chart is None:
            raise McpParameterError(
                f"Unknown chart '{resolved_id}'.",
                stage="chart",
                parameter="chart_id",
                allowed=[c.id for c in catalog.charts],
            )
        if orientation is not None and orientation not in CHART_ORIENTATIONS:
            raise McpParameterError(
                f"Invalid orientation '{orientation}'.",
                stage="chart",
                parameter="orientation",
                allowed=list(CHART_ORIENTATIONS),
            )
        previous_chart_id = (
            win.chart_controls.chart_combo.currentData()
            if win is not None
            else self._headless_chart_id
        )
        previous_orientation = self._chart_orientation()
        # Orientation alone rotates the ROI already placed instead of replacing it.
        rotate_only = (
            orientation is not None
            and corners is None
            and angle is None
            and not auto_detect
            and previous_chart_id == resolved_id
            and (
                win.preview_canvas.chart_roi is not None
                if win is not None
                else bool(self._headless_patches) and self._headless_corners is not None
            )
        )
        self._headless_chart_id = resolved_id
        if win is not None:
            idx = win.chart_controls.chart_combo.findData(resolved_id)
            if idx >= 0:
                win.chart_controls.chart_combo.setCurrentIndex(idx)
            if orientation is not None:
                win.chart_controls.set_orientation(orientation)
        elif orientation is not None:
            self._headless_orientation = orientation

        preview = win._latest_preview if win is not None else self._headless_preview
        if preview is None:
            if self.session.raw_path is not None and win is None:
                self.render_preview()
                preview = win._latest_preview if win is not None else self._headless_preview
            if preview is None:
                raise McpPreconditionError(
                    "A loaded preview is required before placing or detecting the chart.",
                    stage="chart",
                    missing_prerequisite="preview",
                )

        img_shape = (int(preview.display_rgb_u8.shape[0]), int(preview.display_rgb_u8.shape[1]))
        detected_corners: list[list[float]] | None = corners
        if auto_detect:
            if resolved_id != "classic":
                raise McpParameterError(
                    "Automatic detection is only available for 'classic' (ColorChecker Classic).",
                    stage="chart",
                    parameter="chart_id",
                    allowed=["classic"],
                )
            if win is not None:
                task_id = win._auto_detect_chart(origin="mcp", angle=angle)
                if task_id is None:
                    raise McpPreconditionError(
                        "The chart detection could not be started.",
                        stage="chart",
                        missing_prerequisite="preview_and_chart",
                    )
                return self._envelope(
                    action="select_chart_and_place_roi",
                    stage="chart",
                    summary="Chart detection started.",
                    data={
                        "status": "running",
                        "task_id": task_id,
                        "result_tool": "get_chart_regions",
                    },
                )
            candidates = detect_colour_checker_classic(preview.display_rgb_u8, chart_id=resolved_id)
            if len(candidates) != 1:
                raise McpPreconditionError(
                    f"Automatic detection found {len(candidates)} charts (1 expected).",
                    stage="chart",
                    missing_prerequisite="manual_roi_placement",
                )
            detected_corners = [[float(x), float(y)] for x, y in candidates[0].corners]

        if win is not None:
            if rotate_only:
                pass  # the orientation selector already re-assigned the patches
            elif detected_corners is not None:
                win.preview_canvas.place_chart_roi_from_corners(
                    np.asarray(detected_corners, dtype=np.float64),
                    rotation_allowed=chart.rotation_allowed,
                )
            else:
                win.preview_canvas.place_chart_roi(chart.aspect_ratio, chart.rotation_allowed)
            if angle is not None and win.preview_canvas.chart_roi is not None:
                win.preview_canvas.chart_roi.setAngle(float(angle), finish=True)
            patches = win._chart_patches
        else:
            current = self._headless_orientation
            if rotate_only:
                points = self._headless_corners
                width, height = (float(np.linalg.norm(points[i] - points[0])) for i in (1, 2))
                if (previous_orientation - current) % 180 and footprint_needs_transpose(
                    width, height, chart.aspect_ratio, current
                ):
                    points = transpose_corners(points)
            else:
                if detected_corners is None:
                    h, w = img_shape
                    ratio = oriented_aspect_ratio(chart.aspect_ratio or 1.5, current)
                    roi_w = min(w * 0.5, h * 0.5 * ratio)
                    roi_h = roi_w / ratio
                    x0 = (w - roi_w) / 2.0
                    y0 = (h - roi_h) / 2.0
                    points = np.array([(x0, y0), (x0 + roi_w, y0), (x0, y0 + roi_h)])
                else:
                    points = np.asarray(detected_corners, dtype=np.float64)[[0, 1, 3]]
                if angle is not None:
                    # Same convention as the GUI ROI: rotate about its origin.
                    rad = np.radians(float(angle))
                    turn = np.array([[np.cos(rad), -np.sin(rad)], [np.sin(rad), np.cos(rad)]])
                    points = points[0] + (points - points[0]) @ turn.T
            patches = rotated_chart_regions(
                chart.sample_pattern, points, img_shape, orientation=current
            )
            self._headless_corners = points
            self._headless_patches = patches
            self._headless_measurements = None
            self._headless_reference = None
            self._headless_neutral_ids = ()
            self._invalidate_headless_noise()

        return self._envelope(
            action="select_chart_and_place_roi",
            stage="chart",
            summary=f"Chart '{resolved_id}' placed with {len(patches)} patches.",
            data={
                "chart_id": resolved_id,
                "patch_count": len(patches),
                "patch_ids": [p.patch_id for p in patches],
                "auto_detected": auto_detect,
                "orientation": self._chart_orientation(),
            },
        )

    def load_cgats_reference(
        self, *, cgats_path: str | None = None, use_manifest: bool = False
    ) -> dict[str, Any]:
        """Load a CGATS reference file or switch back to the JSON calibration manifest reference."""
        win = self._window()
        if use_manifest or cgats_path is None:
            self._headless_cgats_path = None
            self._headless_cgats_table = None
            if win is not None:
                win.chart_controls._use_manifest()
            else:
                self._headless_measurements = None
                self._headless_reference = None
                self._headless_neutral_ids = ()
                self._invalidate_headless_noise()
            return self._envelope(
                action="load_cgats_reference",
                stage="chart",
                summary="Reference set to the calibration JSON.",
                data={"source": "manifest"},
            )

        path = Path(cgats_path)
        if not path.is_file():
            raise McpParameterError(
                f"The CGATS file does not exist: '{path}'.",
                stage="chart",
                parameter="cgats_path",
            )
        try:
            table = read_cgats(path)
        except (OSError, ValueError, UnicodeError) as exc:
            raise McpParameterError(
                f"Invalid CGATS: {exc}", stage="chart", parameter="cgats_path"
            ) from exc

        self._headless_cgats_path = path
        self._headless_cgats_table = table
        if win is not None:
            win.chart_controls.cgats_path = path
            win.chart_controls.cgats_table = table
            win.chart_controls._update_reference_style()
            win.chart_controls.reference_changed.emit()
        else:
            self._headless_measurements = None
            self._headless_reference = None
            self._headless_neutral_ids = ()
            self._invalidate_headless_noise()

        return self._envelope(
            action="load_cgats_reference",
            stage="chart",
            summary=f"CGATS reference '{path.name}' loaded ({len(table.rows)} rows).",
            data={"source": "cgats", "cgats_path": str(path), "rows": len(table.rows)},
        )

    def measure_chart_cfa(
        self,
        *,
        color_space: Literal["srgb", "adobe_rgb", "prophoto"] | None = None,
        switch_tab: bool = True,
    ) -> dict[str, Any]:
        """Measure CFA patch DN and preview Lab/Delta-E00 across placed chart regions."""
        win = self._window()
        if color_space is not None:
            if color_space not in ("srgb", "adobe_rgb", "prophoto"):
                raise McpParameterError(
                    "Invalid measurement color_space.",
                    stage="chart",
                    parameter="color_space",
                    allowed=["srgb", "adobe_rgb", "prophoto"],
                )
            self._headless_color_space = color_space
            if win is not None:
                idx = win.measurements_table.color_space.findData(color_space)
                if idx >= 0:
                    win.measurements_table.color_space.setCurrentIndex(idx)

        if win is not None:
            if (
                not win._chart_patches
                or win.preview_service._cached_frame is None
                or win.preview_service._cached_pattern is None
                or win._latest_preview is None
            ):
                raise McpPreconditionError(
                    "Load a RAW, build a preview and place the chart before measuring the CFA.",
                    stage="chart",
                    missing_prerequisite="chart_patches_and_preview",
                )
            task_id = win._start_chart_measurement(switch_tab=switch_tab, origin="mcp")
            if task_id is None:
                raise McpPreconditionError(
                    "The measurement could not be started.",
                    stage="chart",
                    missing_prerequisite="measurement_ready",
                )
            return self._envelope(
                action="measure_chart_cfa",
                stage="chart",
                summary="Measurement started.",
                data={
                    "status": "running",
                    "task_id": task_id,
                    "result_tool": "get_chart_measurements",
                },
            )

        # Headless measurement fallback
        frame = self.preview_service._cached_frame
        pattern = self.preview_service._cached_pattern
        preview = self._headless_preview
        patches = self._headless_patches
        if not patches or frame is None or pattern is None or preview is None:
            raise McpPreconditionError(
                "Load a RAW, build a preview and place the chart before measuring the CFA.",
                stage="chart",
                missing_prerequisite="chart_patches_and_preview",
            )
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        measurements: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
            (
                p.patch_id,
                measure_cfa(frame.buffer.data, pattern, p.raw, invalid, p.raw_selection),
                preview_patch_color(
                    preview.linear_rgb,
                    p,
                    calibrated_rgb=preview.calibrated_rgb,
                    color_space=self._headless_color_space,
                    invalid_mask=invalid,
                ),
            )
            for p in patches
        ]
        from scientific_raw.provenance.develop_recipe import has_cal

        reference: LabReference | None = None
        if preview.calibrated_rgb and self._headless_chart_id:
            if self._headless_cgats_table is not None:
                reference = cgats_reference(self._headless_cgats_table, self._headless_chart_id)
            elif has_cal(self.session.manifest_path):
                reference = manifest_reference(self.session.manifest_path, self._headless_chart_id)
            if reference is not None:
                for ident, _, color in measurements:
                    if color.get("xyz_d50") is not None:
                        color["lab"] = xyz_to_lab(color["xyz_d50"], reference.white_xyz)
                        if ident in reference.labs:
                            color["delta_e"] = delta_e_for_xyz(
                                color["xyz_d50"], reference.labs[ident], reference.white_xyz
                            )
        catalog = self._get_catalog()
        chart = next((c for c in catalog.charts if c.id == self._headless_chart_id), None)
        neutral_ids = neutral_patch_ids(chart, tuple(p.patch_id for p in patches)) if chart else ()
        self._headless_measurements = measurements
        self._invalidate_headless_noise()
        self._headless_reference = reference
        self._headless_neutral_ids = neutral_ids
        return self.get_chart_measurements()

    def get_chart_measurements(self) -> dict[str, Any]:
        """Return serialized chart CFA/Lab/Delta-E00 measurements from active session."""
        active = self.session.tasks.snapshot()["active"]
        if active is not None and active["kind"] == CHART_MEASURE:
            raise ScientificRawMcpError(
                "The chart measurement is in progress.",
                code="TASK_BUSY",
                stage="chart",
                details={"active": active},
            )
        win = self._window()
        if win is not None:
            cal_inputs = win._calibration_inputs
            if cal_inputs is None:
                raise McpPreconditionError(
                    "There are no active chart measurements; run measure_chart_cfa first.",
                    stage="chart",
                    missing_prerequisite="chart_measurements",
                )
            measurements, reference, neutral_ids = cal_inputs
        else:
            if self._headless_measurements is None:
                raise McpPreconditionError(
                    "There are no active chart measurements; run measure_chart_cfa first.",
                    stage="chart",
                    missing_prerequisite="chart_measurements",
                )
            measurements = self._headless_measurements
            reference = self._headless_reference
            neutral_ids = self._headless_neutral_ids

        rows: list[dict[str, Any]] = []
        errors: list[float] = []
        patch_regions = {
            p.patch_id: p
            for p in (win._chart_patches if win is not None else self._headless_patches)
        }
        for ident, raw_stats, color in measurements:
            de = color.get("delta_e")
            if de is not None:
                errors.append(float(de))
            lab_val = color.get("lab")
            rgb_val = color.get("rgb")
            xyz_val = color.get("xyz_d50")
            rows.append(
                {
                    "patch_id": ident,
                    "dn_means": {
                        c: (
                            float(raw_stats[c]["mean"])
                            if raw_stats[c]["mean"] is not None
                            else None
                        )
                        for c in ("R", "G1", "G2", "B")
                        if c in raw_stats
                    },
                    "cfa_statistics": {
                        c: {
                            "mean_dn": float(raw_stats[c]["mean"])
                            if raw_stats[c]["mean"] is not None
                            else None,
                            "std_dn": float(raw_stats[c]["std"])
                            if raw_stats[c]["std"] is not None
                            else None,
                            "count_total": int(raw_stats[c]["count_total"]),
                            "count_valid": int(raw_stats[c]["count_valid"]),
                            "count_excluded": int(
                                raw_stats[c]["count_total"] - raw_stats[c]["count_valid"]
                            ),
                            "saturated_count": None,
                        }
                        for c in ("R", "G1", "G2", "B")
                        if c in raw_stats
                    },
                    "is_neutral": ident in neutral_ids,
                    "raw_region": (
                        [
                            patch_regions[ident].raw.x0,
                            patch_regions[ident].raw.y0,
                            patch_regions[ident].raw.x1,
                            patch_regions[ident].raw.y1,
                        ]
                        if ident in patch_regions
                        else None
                    ),
                    "raw_selection_sha256": (
                        hashlib.sha256(
                            np.ascontiguousarray(patch_regions[ident].raw_selection).tobytes()
                        ).hexdigest()
                        if ident in patch_regions and patch_regions[ident].raw_selection is not None
                        else None
                    ),
                    "rgb": [float(v) for v in rgb_val] if rgb_val is not None else None,
                    "xyz_d50": [float(v) for v in xyz_val] if xyz_val is not None else None,
                    "lab": [float(v) for v in lab_val] if lab_val is not None else None,
                    "delta_e": float(de) if de is not None else None,
                    "cell_count": int(color.get("count", 0)),
                }
            )

        de_summary: dict[str, Any] | None = None
        if errors:
            de_summary = {
                "matched_patches": len(errors),
                "total_patches": len(rows),
                "mean": float(np.mean(errors)),
                "median": float(np.median(errors)),
                "p95": float(np.percentile(errors, 95)),
                "max": float(np.max(errors)),
                "min": float(np.min(errors)),
            }

        return self._envelope(
            action="get_chart_measurements",
            stage="chart",
            summary=(
                f"{len(rows)} patches measured"
                + (f", ΔE00 medio={de_summary['mean']:.3f}" if de_summary else "")
                + "."
            ),
            data={
                "patch_count": len(rows),
                "capture_sha256": self.session.inspection.file_sha256
                if self.session.inspection
                else None,
                "manifest_sha256": self.session.calibration.manifest_sha256
                if self.session.calibration
                else None,
                "neutral_sequence": list(neutral_ids),
                "reference_description": reference.description if reference is not None else None,
                "cfa_statistics_note": "Invalid samples excluded; saturation is not counted by this measurement.",
                "delta_e_summary": de_summary,
                "patches": rows,
            },
        )

    def get_chart_diagnostics(self) -> dict[str, Any]:
        """Return current chart candidates and their evidence after the worker finishes."""
        win = self._window()
        if win is None:
            raise McpPreconditionError(
                "The diagnostics require a GUI session.",
                stage="chart",
                missing_prerequisite="gui_session",
            )
        active = self.session.tasks.snapshot()["active"]
        if active is not None:
            return self._envelope(
                action="get_chart_diagnostics",
                stage="chart",
                summary="Task in progress.",
                data={"status": "running", "task": active},
            )
        tone = win._tone_candidate
        if isinstance(tone, ExposureDiagnostic):
            tone_value = {"type": "scalar_gain", "gain": float(tone.gain)}
        elif tone is not None:
            tone_value = {
                "type": "pchip",
                "input_y": list(tone.input_y),
                "output_y": list(tone.output_y),
            }
        else:
            tone_value = None
        return self._envelope(
            action="get_chart_diagnostics",
            stage="chart",
            summary="Chart diagnostics.",
            data={
                "status": "ready",
                "wb": {
                    "candidate_neutral": list(win._wb_candidate) if win._wb_candidate else None,
                    "evidence": deepcopy(win._wb_evidence),
                    "detail": win.wb_tab.detail_label.text(),
                },
                "tone": {
                    "candidate": tone_value,
                    "evidence": deepcopy(win._tone_evidence),
                    "detail": win.oecf_tab.detail_label.text(),
                },
            },
        )

    def diagnose_chart_wb(self) -> dict[str, Any]:
        """Compute experimental chart WB candidate without applying it."""
        win = self._window()
        if win is None:
            raise McpPreconditionError(
                "The interactive WB diagnostic on the chart requires the active GUI session.",
                stage="color_wb",
                missing_prerequisite="gui_session",
            )
        if win._calibration_inputs is None:
            raise McpPreconditionError(
                "First measure the chart CFA with a compatible profile and reference.",
                stage="color_wb",
                missing_prerequisite="chart_measurements",
            )
        task_id = win._start_chart_diagnostic("wb", origin="mcp")
        if task_id is not None:
            return self._envelope(
                action="diagnose_chart_wb",
                stage="color_wb",
                summary="WB diagnostic started.",
                data={
                    "status": "running",
                    "task_id": task_id,
                    "result_tool": "get_chart_diagnostics",
                },
            )
        return self._envelope(
            action="diagnose_chart_wb",
            stage="color_wb",
            summary=(
                f"Candidato WB={list(win._wb_candidate)}"
                if win._wb_candidate is not None
                else "WB candidate not available."
            ),
            data={
                "has_candidate": win._wb_candidate is not None,
                "candidate_neutral": list(win._wb_candidate) if win._wb_candidate else None,
                "evidence": deepcopy(win._wb_evidence),
                "detail": win.wb_tab.detail_label.text(),
            },
        )

    def apply_chart_wb(self, *, apply: bool = True, reset: bool = False) -> dict[str, Any]:
        """Apply, disable, or reset the experimental chart WB candidate."""
        win = self._window()
        if win is None:
            if reset or not apply:
                self.session.chart_neutral = None
                self.session.chart_wb_evidence = None
                return self._envelope(
                    action="apply_chart_wb",
                    stage="color_wb",
                    summary="Chart WB disabled.",
                    data={"applied": False},
                )
            raise McpPreconditionError(
                "Applying a candidate WB requires a GUI session with a previous measurement.",
                stage="color_wb",
                missing_prerequisite="gui_session",
            )
        if reset:
            win._reset_chart_wb()
        else:
            if apply and self.session.params.mode != "standard":
                raise McpPreconditionError(
                    "'strict' mode is active: change 'mode' to 'standard' before applying the chart WB.",
                    stage="color_wb",
                    missing_prerequisite="mode=standard",
                    error_code=ErrorCode.CORRECTION_NOT_AUTHORIZED,
                )
            if apply and win._wb_candidate is None:
                raise McpPreconditionError(
                    "No WB candidate has been computed; run diagnose_chart_wb first.",
                    stage="color_wb",
                    missing_prerequisite="wb_candidate",
                )
            win._apply_chart_wb(apply)
        return self._envelope(
            action="apply_chart_wb",
            stage="color_wb",
            summary=f"Chart WB {'applied' if self.session.chart_neutral else 'inactive'}.",
            data={
                "applied": self.session.chart_neutral is not None,
                "chart_neutral": (
                    list(self.session.chart_neutral) if self.session.chart_neutral else None
                ),
            },
        )

    def diagnose_chart_tone(
        self, *, tone_model: Literal["pchip", "scalar_gain"] | None = None
    ) -> dict[str, Any]:
        """Compute experimental chart tonal curve or scalar gain candidate."""
        win = self._window()
        if win is None:
            raise McpPreconditionError(
                "The interactive tone diagnostic requires the active GUI session.",
                stage="tone",
                missing_prerequisite="gui_session",
            )
        if tone_model is not None:
            if tone_model not in ("pchip", "scalar_gain"):
                raise McpParameterError(
                    "Invalid tone_model.",
                    stage="tone",
                    parameter="tone_model",
                    allowed=["pchip", "scalar_gain"],
                )
        # Estimating from the chart selects the chart as tone source, replacing the profile curve.
        chart_source = tone_model or win.tone_section.chart_model()
        if win.tone_section.source() != chart_source:
            win.tone_section.set_source(chart_source)
        if win._calibration_inputs is None:
            raise McpPreconditionError(
                "First measure the chart CFA with a compatible profile and reference.",
                stage="tone",
                missing_prerequisite="chart_measurements",
            )
        task_id = win._start_chart_diagnostic("tone", origin="mcp")
        if task_id is not None:
            return self._envelope(
                action="diagnose_chart_tone",
                stage="tone",
                summary="Tone diagnostic started.",
                data={
                    "status": "running",
                    "task_id": task_id,
                    "result_tool": "get_chart_diagnostics",
                },
            )
        cand = win._tone_candidate
        cand_info: dict[str, Any] | None = None
        if isinstance(cand, ExposureDiagnostic):
            cand_info = {"type": "scalar_gain", "gain": float(cand.gain)}
        elif cand is not None:
            cand_info = {
                "type": "pchip",
                "input_y": [float(v) for v in cand.input_y],
                "output_y": [float(v) for v in cand.output_y],
            }
        return self._envelope(
            action="diagnose_chart_tone",
            stage="tone",
            summary=(
                f"Tone candidate ({cand_info['type']}) computed."
                if cand_info is not None
                else "Tone candidate not available."
            ),
            data={
                "has_candidate": cand is not None,
                "candidate": cand_info,
                "evidence": deepcopy(win._tone_evidence),
                "detail": win.oecf_tab.detail_label.text(),
            },
        )

    def apply_chart_tone(self, *, apply: bool = True, reset: bool = False) -> dict[str, Any]:
        """Apply, disable, or reset the experimental chart tonal candidate."""
        win = self._window()
        if win is None:
            if reset or not apply:
                self.session.chart_tone_nodes = None
                self.session.chart_exposure_gain = None
                self.session.chart_tone_evidence = None
                return self._envelope(
                    action="apply_chart_tone",
                    stage="tone",
                    summary="Chart tone adjustment disabled.",
                    data={"applied": False},
                )
            raise McpPreconditionError(
                "Applying a tone adjustment requires a GUI session with a previous measurement.",
                stage="tone",
                missing_prerequisite="gui_session",
            )
        if reset:
            win._reset_chart_tone()
        else:
            if apply and self.session.params.mode != "standard":
                raise McpPreconditionError(
                    "'strict' mode is active: change 'mode' to 'standard' before applying the tone adjustment.",
                    stage="tone",
                    missing_prerequisite="mode=standard",
                    error_code=ErrorCode.CORRECTION_NOT_AUTHORIZED,
                )
            if apply and win._tone_candidate is None:
                raise McpPreconditionError(
                    "No tone candidate has been computed; run diagnose_chart_tone first.",
                    stage="tone",
                    missing_prerequisite="tone_candidate",
                )
            win._apply_chart_tone(apply)
        applied = (
            self.session.chart_tone_nodes is not None
            or self.session.chart_exposure_gain is not None
        )
        return self._envelope(
            action="apply_chart_tone",
            stage="tone",
            summary=f"Tone adjustment {'applied' if applied else 'inactive'}.",
            data={
                "applied": applied,
                "chart_exposure_gain": self.session.chart_exposure_gain,
                "chart_tone_node_count": (
                    len(self.session.chart_tone_nodes[0])
                    if self.session.chart_tone_nodes is not None
                    else 0
                ),
            },
        )

    def develop_and_export(
        self,
        *,
        output_path: str,
        report_path: str | None = None,
        save_report_json: bool | None = None,
        lca_options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run the full scientific develop pipeline using current session parameters."""
        raw_path = self.session.raw_path
        if raw_path is None:
            raise McpPreconditionError(
                "The export is not possible: load a RAW image first.",
                stage="export",
                missing_prerequisite="raw_path",
            )

        resolved_report_path: Path | None = None
        if save_report_json is None or save_report_json:
            resolved_report_path = (
                Path(report_path) if report_path else Path(output_path).with_suffix(".report.json")
            )
        try:
            ensure_outputs_preserve_sources(
                (output_path, resolved_report_path),
                (raw_path, self.session.manifest_path, self.session.profile_path),
            )
        except ScientificRawError as exc:
            raise ScientificRawMcpError(
                str(exc), code=exc.code.value, error_code=exc.code, stage="export"
            ) from exc

        win = self._window()
        if win is not None:
            from scientific_raw.gui.workers import FunctionWorker

            snapshot = HeadlessSessionState(
                raw_path=raw_path,
                scratch=self.session.scratch,
                manifest_path=self.session.manifest_path,
                profile_path=self.session.profile_path,
                inspection=self.session.inspection,
                calibration=self.session.calibration,
                recipe_authorization=deepcopy(self.session.recipe_authorization),
                chart_neutral=deepcopy(self.session.chart_neutral),
                chart_tone_nodes=deepcopy(self.session.chart_tone_nodes),
                chart_exposure_gain=self.session.chart_exposure_gain,
                chart_wb_evidence=deepcopy(self.session.chart_wb_evidence),
                chart_tone_evidence=deepcopy(self.session.chart_tone_evidence),
                params=deepcopy(self.session.params),
                noise_revision=self.session.noise_revision,
            )
            snapshot.noise_chart_regions = deepcopy(
                getattr(self.session, "noise_chart_regions", ())
            )
            snapshot.noise_chart_capture_sha256 = getattr(
                self.session, "noise_chart_capture_sha256", None
            )
            # The export runs apart from the session; its completion notice is replayed here.
            notice: dict[str, Any] = {}

            def keep_notice(action: str, payload: dict[str, Any]) -> None:
                if action == "export_completed":
                    notice.update(payload)

            isolated = ScientificRawAgentController(
                session=snapshot, preview_service=self.preview_service, ui_sync_callback=keep_notice
            )
            task_id = self.session.tasks.begin("Exporting image", origin="mcp", kind=EXPORT)
            if task_id is None:
                raise ScientificRawMcpError(
                    "A task is in progress; wait for it to finish.",
                    code="TASK_BUSY",
                    stage="export",
                    details={"active": self.session.tasks.snapshot()["active"]},
                )
            from scientific_raw.gui import agent_texts

            win._show_task(task_id, f"{agent_texts.task_name('Exporting image')}…")
            win.export_section.export_btn.setEnabled(False)
            worker = FunctionWorker(
                isolated.develop_and_export,
                output_path=output_path,
                report_path=report_path,
                save_report_json=save_report_json,
                lca_options=deepcopy(lca_options),
                signals_parent=win,
            )

            def done(result: dict[str, Any]) -> None:
                data = result["data"]
                self._last_export_report = data["report"]
                self.session.last_export_report = data["report"]
                self.session.last_export_context = deepcopy(snapshot.last_export_context)
                win.export_section.export_btn.setEnabled(True)
                win._finish_task(
                    task_id,
                    None,
                    {
                        "output_path": data["output_path"],
                        "report_path": data["report_path"],
                        "calibration": data["calibration"],
                    },
                )
                # Same update as an export started from the window: steps, noise and warnings.
                self._notify_ui("export_completed", notice)

            def failed(message: str) -> None:
                win.export_section.export_btn.setEnabled(True)
                win._finish_task(
                    task_id,
                    message.splitlines()[0],
                    status="cancelled" if worker.cancelled else None,
                )
                self.session.error_occurred.emit(message)

            worker.signals.finished.connect(done)
            worker.signals.error.connect(failed)
            try:
                win.pool.start(worker)
            except BaseException as exc:
                win.export_section.export_btn.setEnabled(True)
                win._finish_task(task_id, str(exc))
                raise
            return self._envelope(
                action="develop_and_export",
                stage="export",
                summary="Export started.",
                data={"status": "running", "task_id": task_id, "result_tool": "get_export_status"},
            )

        p = self.session.params
        noise_revision = getattr(self.session, "noise_revision", None)
        out_path = Path(output_path)
        chart_evidence_raw: dict[str, Any] = {
            "wb": deepcopy(self.session.chart_wb_evidence),
            "tone": deepcopy(self.session.chart_tone_evidence),
        }
        chart_evidence: dict[str, Any] | None = (
            chart_evidence_raw if any(chart_evidence_raw.values()) else None
        )

        try:
            from scientific_raw.gui.state import (
                lca_active,
                lca_options_from_parameters,
                lens_options_from_parameters,
                noise_options_from_parameters,
                sharpen_options_from_parameters,
            )

            noise_options = noise_options_from_parameters(p)
            noise_regions = getattr(self.session, "noise_chart_regions", ())
            noise_capture = getattr(self.session, "noise_chart_capture_sha256", None)
            if not noise_regions and self._headless_patches:
                cached = getattr(self.preview_service, "_cached_frame", None)
                if (
                    cached is not None
                    and getattr(self.preview_service, "_cached_path", None) == raw_path
                    and self.session.inspection is not None
                    and cached.source_sha256 == self.session.inspection.file_sha256
                ):
                    noise_regions = self._headless_patches
                    noise_capture = cached.source_sha256
            with self.session.scratch.lease() as scratch_directory:
                _, report, resolution = develop_raw_service(
                    raw_path,
                    output_path=out_path,
                    scratch_directory=scratch_directory,
                    manifest_path=self.session.manifest_path,
                    profile_path=self.session.profile_path,
                    color_source=self._color_source(),
                    **(
                        {"recipe_authorization": self.session.recipe_authorization}
                        if self.session.recipe_authorization
                        else {}
                    ),
                    demosaicing=p.demosaicing,
                    demosaicing_params=deepcopy(p.demosaicing_params),
                    lca_enabled=lca_active(p) or lca_options is not None,
                    lca_options=lca_options
                    if lca_options is not None
                    else lca_options_from_parameters(p),
                    lens_options=lens_options_from_parameters(p),
                    noise_options=noise_options,
                    noise_chart_regions=deepcopy(noise_regions),
                    noise_chart_capture_sha256=noise_capture,
                    encoding=p.encoding,
                    mode=p.mode,
                    wb_mode=p.wb_mode,
                    apply_hue_sat_map=p.apply_hue_sat_map,
                    apply_look_table=p.apply_look_table,
                    apply_tone_curve=p.apply_tone_curve,
                    apply_baseline_exposure=p.apply_baseline_exposure,
                    exposure_ev=p.exposure_ev,
                    sharpen_options=sharpen_options_from_parameters(p),
                    camera_neutral_override=self.session.chart_neutral,
                    chart_tone_nodes=self.session.chart_tone_nodes,
                    chart_exposure_gain=self.session.chart_exposure_gain,
                    chart_evidence=chart_evidence,
                    color_space=p.color_space,
                    output_format=p.output_format,
                    jpeg_quality=p.jpeg_quality,
                    target_dtype=p.target_dtype,
                    backend=compute_device(),
                    collect_scientific_metrics=True,
                    keep_output_buffer=False,
                )
        except (ScientificRawError, OSError, ValueError) as exc:
            code = exc.code.value if isinstance(exc, ScientificRawError) else "EXPORT_ERROR"
            err_code = (
                exc.code if isinstance(exc, ScientificRawError) else ErrorCode.INVALID_PARAMETER
            )
            raise ScientificRawMcpError(
                str(exc), code=code, error_code=err_code, stage="export"
            ) from exc

        if resolved_report_path is not None:
            report = write_report_sidecar(report, out_path, resolved_report_path)

        report_dict = report.model_dump(mode="json")
        self._last_export_report = report_dict
        self.session.last_export_report = report_dict
        self.session.last_export_context = {
            "capture_sha256": self.session.inspection.file_sha256
            if self.session.inspection
            else None,
            "output_path": str(out_path),
            "noise_revision": noise_revision,
        }
        self._notify_ui(
            "export_completed",
            {
                "output_path": str(out_path),
                "report": report,
                "noise_revision": noise_revision,
                "capture_sha256": self.session.inspection.file_sha256
                if self.session.inspection
                else None,
            },
        )
        self._record_log(f"Export completed: {out_path.name}")
        return self._envelope(
            action="develop_and_export",
            stage="export",
            summary=f"Developed and exported '{out_path.name}' ({p.output_format}, {p.color_space}, {p.target_dtype}).",
            data={
                "output_path": str(out_path),
                "report_path": str(resolved_report_path) if resolved_report_path else None,
                "report": report_dict,
                "calibration": resolution.model_dump(mode="json"),
            },
            warnings=tuple(report.warnings),
        )

    def select_gui_tab(
        self,
        *,
        preview_tab: Literal[
            "preview", "hfp", "measurements", "delta_e", "oecf", "wb", "lca", "noise", "detail"
        ]
        | None = None,
        accordion_section: str | None = None,
    ) -> dict[str, Any]:
        """Switch the active preview/analysis tab or expand an accordion section in the GUI."""
        win = self._window()
        if win is None:
            return self._envelope(
                action="select_gui_tab",
                stage="ui",
                summary="No active GUI window (headless mode).",
                data={"applied": False},
            )
        tab_map = {
            "preview": 0,
            "hfp": win.preview_tabs.indexOf(win.hfp_tab),
            "measurements": win.preview_tabs.indexOf(win.measurements_table),
            "delta_e": win.preview_tabs.indexOf(win.delta_tab),
            "oecf": win.preview_tabs.indexOf(win.oecf_tab),
            "wb": win.preview_tabs.indexOf(win.wb_tab),
            "lca": win.preview_tabs.indexOf(win.lca_tab),
            "noise": win.preview_tabs.indexOf(win.noise_tab),
            "detail": win.preview_tabs.indexOf(win.detail_tab),
        }
        if preview_tab is not None:
            if preview_tab not in tab_map:
                raise McpParameterError(
                    "Invalid preview tab.",
                    stage="ui",
                    parameter="preview_tab",
                    allowed=list(tab_map),
                )
            if tab_map[preview_tab] < 0:
                raise McpPreconditionError(
                    "The HFP tab has not been built yet.", stage="ui", missing_prerequisite="hfp"
                )
            win.preview_tabs.setCurrentIndex(tab_map[preview_tab])
        if accordion_section is not None and hasattr(win, "agent_highlighter"):
            win.agent_highlighter.focus_section(accordion_section, force=True)
        return self._envelope(
            action="select_gui_tab",
            stage="ui",
            summary="GUI view updated.",
            data={
                "applied": True,
                "preview_tab": preview_tab,
                "accordion_section": accordion_section,
            },
        )

    def get_console_logs(self, *, max_lines: int = 80) -> dict[str, Any]:
        """Return recent scientific console logs and warnings."""
        win = self._window()
        if win is not None:
            logs = win.log_view.toPlainText().splitlines()[-max_lines:]
            warnings = win.warnings_view.toPlainText().splitlines()[-max_lines:]
        else:
            logs = list(getattr(self.session, "logs", ()))[-max_lines:]
            warnings = list(getattr(self.session, "warnings", ()))[-max_lines:]
        return self._envelope(
            action="get_console_logs",
            stage="ui",
            summary=f"{len(logs)} log lines and {len(warnings)} warnings.",
            data={"logs": logs, "warnings": warnings},
        )

    def list_ui_elements(self, *, section_key: str | None = None) -> dict[str, Any]:
        """Return registered semantic GUI element IDs for agent highlighting."""
        elements: list[dict[str, str]] = []
        if self._ui_list_elements_callback is not None:
            elements = self._ui_list_elements_callback(section_key)
        return {
            "count": len(elements),
            "section_key": section_key,
            "elements": elements,
        }

    def highlight_ui_elements(
        self,
        *,
        element_ids: list[str],
        mode: str = "review",
        section_key: str | None = None,
        note: str | None = None,
        clear_previous: bool = False,
        pulse: bool = True,
    ) -> dict[str, Any]:
        """Highlight specific GUI widgets to guide the user."""
        if self._ui_highlight_callback is None:
            return self._envelope(
                action="highlight_ui_elements",
                stage="ui",
                summary="No active GUI highlighter.",
                data={"applied": False, "reason": "no_gui"},
            )
        if mode == "clear":
            res = self._ui_highlight_callback(
                {"action": "clear", "element_ids": element_ids or None}
            )
        else:
            res = self._ui_highlight_callback(
                {
                    "action": "highlight",
                    "element_ids": list(element_ids),
                    "mode": mode,
                    "section_key": section_key,
                    "note": note,
                    "clear_previous": clear_previous,
                    "pulse": pulse,
                }
            )
        return self._envelope(
            action="highlight_ui_elements",
            stage="ui",
            summary=f"GUI highlight applied ({mode}): {len(res.get('highlighted', []))} controls.",
            data=res,
        )

    def clear_ui_highlights(self, *, element_ids: list[str] | None = None) -> dict[str, Any]:
        """Clear agent highlights in the GUI."""
        if self._ui_highlight_callback is None:
            return self._envelope(
                action="clear_ui_highlights",
                stage="ui",
                summary="No active GUI highlighter.",
                data={"applied": False},
            )
        res = self._ui_highlight_callback({"action": "clear", "element_ids": element_ids})
        return self._envelope(
            action="clear_ui_highlights",
            stage="ui",
            summary="Agent highlights cleared.",
            data=res,
        )

    def _parse_batch_spec(self, job_spec: dict[str, Any]) -> Any:
        import json

        from pydantic import ValidationError

        from scientific_raw.batch.schemas import parse_batch_job_spec_json

        try:
            raw_json = json.dumps(job_spec, ensure_ascii=False, allow_nan=False)
            return parse_batch_job_spec_json(raw_json)
        except (TypeError, ValueError, ValidationError) as exc:
            raise McpParameterError(
                f"Invalid BatchJobSpec: {exc}",
                stage="export",
                parameter="job_spec",
            ) from exc

    def audit_batch_job(self, *, job_spec: dict[str, Any]) -> dict[str, Any]:
        """Audit a batch job specification against discovered RAWs without decoding pixels."""
        from scientific_raw.batch.runner import audit_batch

        spec = self._parse_batch_spec(job_spec)
        try:
            report = audit_batch(spec)
        except (ScientificRawError, OSError, ValueError) as exc:
            code = exc.code.value if isinstance(exc, ScientificRawError) else "BATCH_AUDIT_ERROR"
            err_code = (
                exc.code if isinstance(exc, ScientificRawError) else ErrorCode.INVALID_PARAMETER
            )
            raise ScientificRawMcpError(
                str(exc), code=code, error_code=err_code, stage="export"
            ) from exc
        self._last_batch_audit = (spec.input.directory, report)
        data = report.model_dump(mode="json")
        return self._envelope(
            action="audit_batch_job",
            stage="export",
            summary=(
                f"Batch audit: {report.total_files} file(s), {report.process_count} ready to process, {report.skip_count} skipped."
            ),
            data=data,
            warnings=report.warnings,
        )

    def start_batch_job(self, *, job_spec: dict[str, Any]) -> dict[str, Any]:
        """Start a background batch job without blocking the interactive GUI session."""
        from scientific_raw.scratch import resolve_batch_scratch_directory

        spec = self._parse_batch_spec(job_spec)
        scratch_dir, scratch_warnings = resolve_batch_scratch_directory(
            getattr(self.session, "scratch", None)
        )
        for warn in scratch_warnings:
            self._record_log(warn)
        audit_report = (
            self._last_batch_audit[1]
            if self._last_batch_audit is not None
            and self._last_batch_audit[0] == spec.input.directory
            else None
        )
        try:
            snap = self.batch_manager.start_job(
                spec, scratch_directory=scratch_dir, audit_report=audit_report
            )
        except (ScientificRawError, OSError, ValueError) as exc:
            code = exc.code.value if isinstance(exc, ScientificRawError) else "BATCH_START_ERROR"
            err_code = (
                exc.code if isinstance(exc, ScientificRawError) else ErrorCode.INVALID_PARAMETER
            )
            raise ScientificRawMcpError(
                str(exc), code=code, error_code=err_code, stage="export"
            ) from exc
        self._record_log(f"Batch started ({snap.batch_id[:8]}): {spec.input.directory}")
        return self._envelope(
            action="start_batch_job",
            stage="export",
            summary=f"Batch processing started in the background ({snap.batch_id[:8]}).",
            data={
                "status": snap.status,
                "batch_id": snap.batch_id,
                "manifest_path": snap.manifest_path,
                "result_tool": "get_batch_status",
            },
            warnings=scratch_warnings,
        )

    def get_batch_status(self, *, batch_id: str | None = None) -> dict[str, Any]:
        """Return live or last batch job progress and manifest counts."""
        status_payload = self.batch_manager.get_status(batch_id=batch_id)
        req = status_payload.get("requested")
        state_str = req["status"] if isinstance(req, dict) else "idle"
        return self._envelope(
            action="get_batch_status",
            stage="export",
            summary=f"Batch status: {state_str}.",
            data=status_payload,
        )

    def cancel_batch_job(self, *, batch_id: str | None = None) -> dict[str, Any]:
        """Request cooperative cancellation of the running batch job."""
        res = self.batch_manager.cancel_job(batch_id=batch_id)
        return self._envelope(
            action="cancel_batch_job",
            stage="export",
            summary=(
                f"Cancellation requested for batch {res.get('batch_id')}."
                if res.get("cancelled")
                else "There is no active batch to cancel."
            ),
            data=res,
        )
