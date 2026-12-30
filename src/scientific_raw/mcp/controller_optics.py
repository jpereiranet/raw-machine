"""Agent controller: detail analysis, lenses, LCA and camera data."""

from __future__ import annotations

import threading
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from scientific_raw.catalog.snapshot import catalog_color_status
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.execution.device import (
    compute_device,
)
from scientific_raw.mcp.exceptions import (
    McpParameterError,
    McpPreconditionError,
    ScientificRawMcpError,
)
from scientific_raw.mcp.session_state import (
    HeadlessSessionState,
)
from scientific_raw.optics.cal_lens import CAL_LENS_ID, lens_block_of_file, lens_name
from scientific_raw.provenance.develop_recipe import (
    recipe_catalog_snapshot,
)

if TYPE_CHECKING:
    pass
from scientific_raw.mcp.controller_attributes import ControllerAttributes


class AnalysisTools(ControllerAttributes):
    """Agent controller: detail analysis, lenses, LCA and camera data."""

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
            self.session.tasks.bind(task_id, token)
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

    def _remember_lca(self, request: dict[str, Any], diagnostics: dict[str, Any]) -> None:
        """Make the analysis visible to the window and to later previews of the same numbers."""
        win = self._window()
        if win is not None:
            win._lca_analysis_made(self.session.raw_path, request, diagnostics)
        else:
            self.preview_service.remember_lca_analysis(self.session.raw_path, request, diagnostics)

    def analyze_manual_lca(self) -> dict[str, Any]:
        """Edges before and after the current manual values, applied or not."""
        from scientific_raw.gui.preview_service import analyze_manual_lca
        from scientific_raw.gui.state import manual_lca_request

        if self.session.raw_path is None:
            raise McpPreconditionError(
                "Load a RAW first.", stage="optics", missing_prerequisite="raw_loaded"
            )
        request = manual_lca_request(self.session.params)
        if request is None:
            raise McpPreconditionError(
                "Set lca_enabled with lca_method 'manual' first.",
                stage="optics",
                missing_prerequisite="manual_lca",
            )
        win = self._window()
        if win is not None:  # the same background worker as the button; the window stays usable
            win.optics_section.lca.analyze_values()
            return self._envelope(
                action="analyze_manual_lca",
                stage="optics",
                summary="LCA analysis started.",
                data={"status": "running", "result_tool": "get_lca_diagnostics"},
            )
        try:
            diagnostics = analyze_manual_lca(self.session.raw_path, request, compute_device())
        except (ScientificRawError, OSError, ValueError) as exc:
            raise ScientificRawMcpError(
                f"Error analyzing LCA: {exc}", code="LCA_ANALYSIS_ERROR", stage="optics"
            ) from exc
        self._remember_lca(request, diagnostics)
        return self._envelope(
            action="analyze_manual_lca",
            stage="optics",
            summary=f"LCA analysis: {diagnostics['status']}.",
            data={"status": "completed", "diagnostics": diagnostics},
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
        diagnostics = estimate.pop("diagnostics")
        estimate["statistics"] = diagnostics.get("statistics", {})
        if estimate["coefficients"]:
            from scientific_raw.gui.state import manual_lca_request

            self.update_parameters(  # as the Estimate button: writing values applies nothing
                lca_enabled=True,
                lca_method="manual",
                lens_tca=False,
                aberration_apply=self.session.params.aberration_apply,
                **estimate["coefficients"],
            )
            request = manual_lca_request(self.session.params)
            assert request is not None
            self._remember_lca(request, diagnostics)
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
        from scientific_raw.optics.selection import set_distortion_source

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
                lca_enabled=True,
                lca_method="manual",
                lens_tca=False,
                aberration_apply=self.session.params.aberration_apply,
                **copied["coefficients"],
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
        analyzing = win is not None and win.optics_section.lca.analyzing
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
                "in_image": bool(diagnostics.get("in_image", diagnostics.get("applied"))),
                "analyzing": analyzing,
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
            isolated = type(self)(session=HeadlessSessionState(raw_path=raw_path))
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
