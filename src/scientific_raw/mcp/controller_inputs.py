"""Agent controller: RAW, calibration sources and scratch folder."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from scientific_raw.calibration import CalibrationResolution
from scientific_raw.calibration.source_pairing import (
    accept_discovered_cal,
    add_manifest,
    add_profile,
    dcp_relation,
)
from scientific_raw.core.crop import set_crop_parameters
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.mcp.exceptions import (
    McpParameterError,
    McpPreconditionError,
    ScientificRawMcpError,
)
from scientific_raw.mcp.session_state import (
    _default_develop_parameters,
)
from scientific_raw.scratch import ScratchSession, save_directory, validate_directory
from scientific_raw.workflows import (
    inspect_raw_service,
    validate_calibration_service,
)
from scientific_raw.workflows.pipeline import (
    discover_adjacent_cal,
)

if TYPE_CHECKING:
    pass
from scientific_raw.mcp.controller_attributes import ControllerAttributes


class InputTools(ControllerAttributes):
    """Agent controller: RAW, calibration sources and scratch folder."""

    def _sensor_metadata(self) -> Any:
        from scientific_raw.core.metadata import SensorMetadata

        report = self.session.inspection
        return SensorMetadata(
            camera_make=report.camera_make,
            camera_model=report.camera_model,
            camera_model_exif=report.camera_model_exif,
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
                    f"Calibration is incompatible with the camera in strict mode: "
                    f"{res.binding_mismatch()}",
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
        previous = self.session.inspection
        if previous is not None and previous.file_sha256 != report.file_sha256:
            self.session.params.rotate_quarter_turns = 0  # as when the window loads it
            set_crop_parameters(self.session.params, None)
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
                    f"Calibration is incompatible with the camera in strict mode: "
                    f"{res.binding_mismatch()}",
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
