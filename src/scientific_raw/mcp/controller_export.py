"""Agent controller: export and batch processing."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.output_guard import ensure_outputs_preserve_sources
from scientific_raw.execution.tasks import (
    EXPORT,
)
from scientific_raw.mcp.exceptions import (
    McpParameterError,
    McpPreconditionError,
    ScientificRawMcpError,
)
from scientific_raw.mcp.session_state import (
    HeadlessSessionState,
)
from scientific_raw.workflows import (
    develop_raw_service,
)
from scientific_raw.workflows.pipeline import (
    write_report_sidecar,
)

if TYPE_CHECKING:
    pass
from scientific_raw.mcp.controller_attributes import ControllerAttributes


class ExportTools(ControllerAttributes):
    """Agent controller: export and batch processing."""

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

    def cancel_task(self) -> dict[str, Any]:
        """Ask the running task to stop, like the Cancel button of the waiting dialog."""
        win = self._window()
        tasks = win.state.tasks if win is not None else self.session.tasks
        requested = tasks.cancel()
        return self._envelope(
            action="cancel_task",
            stage="session",
            summary="Cancellation requested." if requested else "No task is running.",
            data={"requested": requested, "active": tasks.snapshot()["active"]},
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

            isolated = type(self)(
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
            worker.token = self.session.tasks.token(task_id)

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
        try:
            from scientific_raw.gui.state import session_develop_arguments

            arguments = session_develop_arguments(self.session)
            if lca_options is not None:
                arguments.update(lca_enabled=True, lca_options=lca_options)
            if not arguments["noise_chart_regions"] and self._headless_patches:
                cached = getattr(self.preview_service, "_cached_frame", None)
                if (
                    cached is not None
                    and getattr(self.preview_service, "_cached_path", None) == raw_path
                    and self.session.inspection is not None
                    and cached.source_sha256 == self.session.inspection.file_sha256
                ):
                    arguments["noise_chart_regions"] = deepcopy(self._headless_patches)
                    arguments["noise_chart_capture_sha256"] = cached.source_sha256
            with self.session.scratch.lease() as scratch_directory:
                _, report, resolution = develop_raw_service(
                    raw_path,
                    output_path=out_path,
                    scratch_directory=scratch_directory,
                    encoding=p.encoding,
                    output_format=p.output_format,
                    jpeg_quality=p.jpeg_quality,
                    collect_scientific_metrics=True,
                    keep_output_buffer=False,
                    **arguments,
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
