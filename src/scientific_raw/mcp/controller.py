"""UI-agnostic and Qt-synchronizable control plane for Scientific RAW MCP AI agents."""

from __future__ import annotations

import threading
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

import numpy as np

from scientific_raw.auth.manager import KnowledgeAuthManager
from scientific_raw.mcp.controller_chart import ChartTools
from scientific_raw.mcp.controller_export import ExportTools
from scientific_raw.mcp.controller_inputs import InputTools
from scientific_raw.mcp.controller_optics import AnalysisTools
from scientific_raw.mcp.controller_parameters import ParameterTools
from scientific_raw.mcp.controller_preview import PreviewTools
from scientific_raw.mcp.controller_recipes import RecipeTools
from scientific_raw.mcp.controller_view import ViewTools
from scientific_raw.mcp.schemas import ToolResultEnvelope
from scientific_raw.mcp.session_state import (
    HeadlessSessionState,
)
from scientific_raw.measurement.catalog import Catalog, load_catalog
from scientific_raw.measurement.cgats import CgatsTable
from scientific_raw.measurement.chart_geometry import (
    PatchRegion,
)
from scientific_raw.measurement.reference_color import (
    LabReference,
)
from scientific_raw.workflows import (
    build_default_registry,
)
from scientific_raw.workflows.inputs import session_color_source

if TYPE_CHECKING:
    from scientific_raw.gui.preview_service import PreviewResult, PreviewService


def _default_catalog_path() -> Path:
    return Path(str(files("scientific_raw.measurement").joinpath("card_catalog.json")))


def inspect_operator_catalog() -> list[dict[str, Any]]:
    """Return metadata and parameter schemas for all registered scientific operators."""
    reg = build_default_registry()
    return [desc.model_dump(mode="json") for desc in reg.list_descriptors()]


class ScientificRawAgentController(
    ParameterTools,
    InputTools,
    RecipeTools,
    PreviewTools,
    ChartTools,
    AnalysisTools,
    ExportTools,
    ViewTools,
):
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
