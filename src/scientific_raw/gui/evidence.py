"""Process evidence of the workbench: console messages, supervised tasks and files.

Names follow the Metron event catalogue (``scientific_raw/events.json``).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QFileDialog, QMessageBox

from metron_evidence import EvidenceRecorder, GlobalCapture, Operation, RunSession, Severity, seal
from metron_evidence.crate import ReportContext
from metron_evidence.qt import install_dialog_capture, install_qt_capture
from metron_evidence.report_qt import render_workflow_pdf
from scientific_raw import __version__
from scientific_raw.gui import evidence_results as results
from scientific_raw.i18n import bind_ui_id
from scientific_raw.i18n.translator import UiText, tr_ui

_LOG = logging.getLogger(__name__)
_CTX = "Evidence"

APPLICATION = "raw_machine"
_CATALOGUE = json.loads(
    (Path(__file__).resolve().parents[1] / "events.json").read_text(encoding="utf-8")
)
EVENTS = {entry["ui_id"]: entry for entry in _CATALOGUE["events"]}

# Task name (its key, or the English name the agent uses) -> operation. ``None``: a preview, which
# is not a step of the process.
OPERATIONS: dict[str, str | None] = {
    "input.task_inspecting_raw": "raw.load",
    "Inspecting RAW": "raw.load",
    "input.task_validating_cal": "calibration.validate",
    "Validating calibration": "calibration.validate",
    "export.task_exporting": "image.export",
    "Exporting image": "image.export",
    "noise.eval.task_name": "noise.evaluate",
    "Evaluating chart noise": "noise.evaluate",
    "detail.task_name": "detail.analyze",
    "Analyzing detail": "detail.analyze",
    "chart.detect.task_name": "target.detect",
    "chart.measure.task_name": "cfa.sample",
    "preview.task_name": None,
    "hfp.task.name": None,
    "loupe.task_name": None,
}
_KINDS = {"chart_wb": "chart.white_balance", "chart_tone": "chart.tone", "preview": None}


def evidence_directory() -> Path:
    """Where runs are kept; ``METRON_EVIDENCE_DIR`` overrides the per-user data folder."""
    if override := os.environ.get("METRON_EVIDENCE_DIR"):
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "MetronLab" / "RawMachine" / "evidence"


def _report(context: ReportContext) -> bytes:
    titles = {
        "capture": tr_ui(_CTX, "evidence.result_capture", "Capture"),
        "calibration": tr_ui(_CTX, "evidence.result_calibration", "Calibration"),
        "validation": tr_ui(_CTX, "evidence.result_chart", "Chart measurement"),
        "noise": tr_ui(_CTX, "evidence.result_noise", "Noise"),
        "export": tr_ui(_CTX, "evidence.result_export", "Exported image"),
    }
    return render_workflow_pdf(context, language="es", titles=titles)


class WorkbenchEvidence:
    """One run per application session."""

    def __init__(self, directory: Path) -> None:
        self._packages = directory / "packages"
        self.session = RunSession(
            lambda: EvidenceRecorder(directory, app=APPLICATION, app_version=__version__),
            self._package_ended_run,
        )
        self._state: Any = None
        self._window: Any = None
        self._results = results.ResultWriter()
        self._digests: dict[str, str] = {}
        # Succeeded tasks whose results the window has not stored yet.
        self._pending: list[Operation] = []
        self._running: dict[str, Operation] = {}
        self._files: dict[str, str] = {}
        self._params: dict[str, str] = {}
        self._last_warning = ""
        self._restore: list[Any] = []

    def attach(self, window: Any) -> None:
        self._window = window
        self._state = window.state
        self._params = {k: repr(v) for k, v in vars_of(window.state.params).items()}
        window.console_observer = self.on_console
        self._wrap_tasks(window.state.tasks)

    def _wrap_tasks(self, tasks: Any) -> None:
        begin, finish = tasks.begin, tasks.finish

        def recorded_begin(name: str, **kwargs: Any) -> str | None:
            ident: str | None = begin(name, **kwargs)
            if ident is not None:
                self._started(ident, name, kwargs.get("origin", "gui"), kwargs.get("kind"))
            return ident

        def recorded_finish(ident: str, **kwargs: Any) -> bool:
            done: bool = finish(ident, **kwargs)
            if done:
                self._finished(ident, kwargs.get("status"), kwargs.get("error"))
            return done

        tasks.begin, tasks.finish = recorded_begin, recorded_finish

    def _started(self, ident: str, name: str, origin: str, kind: str | None) -> None:
        recorder = self.session.current()
        if recorder is None:
            return
        self.complete_pending()
        self.record_state()
        key = name.ui_id if isinstance(name, UiText) else str(name)
        operation = OPERATIONS.get(key, _KINDS.get(kind or "", "task.run"))
        if operation is None:
            return
        params = {"task": name.english() if isinstance(name, UiText) else str(name)}
        self._running[ident] = recorder.start_operation(
            f"{APPLICATION}.{operation}", params=params, origin=origin
        )

    def _finished(self, ident: str, status: str | None, error: str | None) -> None:
        operation = self._running.pop(ident, None)
        if operation is None:
            return
        self.record_state()
        if status == "cancelled":
            operation.cancel()
        elif error or status == "failed":
            operation.fail(error or "The task failed.")
        else:
            # The window stores what the task computed after the task is marked as finished:
            # close the operation once those handlers have run, so its results belong to it.
            self._pending.append(operation)
            QTimer.singleShot(0, self.complete_pending)

    def complete_pending(self) -> None:
        pending, self._pending = self._pending, []
        if not pending:
            return
        self.record_state()
        self.record_results()
        for operation in pending:
            operation.succeed()

    def record_results(self) -> None:
        """Record what the session holds that is new or has changed."""
        recorder = self.session.current()
        state = self._state
        if recorder is None or state is None:
            return
        files = self._digests
        write = self._results.write
        if inspection := getattr(state, "inspection", None):
            write(recorder, "capture", results.capture(inspection, files))
        if resolution := getattr(state, "calibration", None):
            write(recorder, "calibration", results.calibration(resolution, files))
        if getattr(self._window, "_has_chart_measurements", False):
            measurements = self._window._calibration_inputs[0]
            write(recorder, "validation", results.chart(measurements))
        if getattr(state, "noise_analysis_status", "") == "completed" and state.noise_analysis:
            write(recorder, "noise", results.noise(state.noise_analysis))
        if state_report := getattr(state, "last_export_report", None):
            context = state.last_export_context or {}
            write(recorder, "export", results.export(state_report, context, files))

    def on_console(self, message: str, warning: bool) -> None:
        recorder = self.session.current()
        if recorder is None:
            return
        self.record_state()
        if isinstance(message, UiText) and message.ui_id == "log.param_changed":
            return  # recorded from the state as ``session.parameter_changed``
        # The window repeats each warning in the log, behind a prefix.
        if not warning and self._last_warning and str(message).endswith(self._last_warning):
            return
        if warning:
            self._last_warning = str(message)
        entry = EVENTS.get(message.ui_id) if isinstance(message, UiText) else None
        if entry is not None:
            assert isinstance(message, UiText)
            severity = Severity[entry["severity"]]
            if warning:
                severity = max(severity, Severity.WARN)
            recorder.log(
                entry["name"],
                severity,
                message.english(),
                params={k: str(v) for k, v in message.params.items()},
                ui_message=str(message),
            )
        elif warning:
            recorder.warning("warnings.warning", str(message), ui_message=str(message))
        else:
            recorder.log("legacy.message", Severity.INFO, str(message), legacy=True)

    def record_state(self) -> None:
        """Files and parameters as the session holds them now."""
        recorder = self.session.current()
        if recorder is None or self._state is None:
            return
        for area, attribute in (
            ("raw", "raw_path"),
            ("calibration", "manifest_path"),
            ("calibration", "profile_path"),
        ):
            path = getattr(self._state, attribute, None)
            if path is not None and self._files.get(attribute) != str(path):
                self._files[attribute] = str(path)
                if digest := recorder.input_loaded(f"{area}.input_loaded", path):
                    self._digests[attribute] = digest
        for key, value in vars_of(self._state.params).items():
            if self._params.get(key) != repr(value):
                self._params[key] = repr(value)
                recorder.log(
                    "session.parameter_changed",
                    Severity.INFO,
                    f"Parameter {key} changed.",
                    params={"name": key, "value": value if value is not None else ""},
                )

    def record_output(self, path: str | Path) -> None:
        if recorder := self.session.current():
            recorder.output_written("image.output_written", path)

    def export(self, destination: str | Path) -> tuple[Path, str]:
        """Package the run in progress; return the folder and its seal."""
        recorder = self.session.current()
        if recorder is None:
            raise ValueError("No run is being recorded.")
        self.complete_pending()
        self.record_state()
        self.record_results()
        package = recorder.export(destination, report=_report)
        return package, seal(package)

    def _package_ended_run(self, recorder: EvidenceRecorder) -> None:
        if not recorder.has_files:
            return
        try:
            package = recorder.export(self._packages, report=_report)
            with (self._packages / "seals.txt").open("a", encoding="utf-8") as seals:
                seals.write(f"{seal(package)}  {package.name}\n")
        except (OSError, ValueError):
            _LOG.warning("The evidence package could not be written", exc_info=True)

    def close(self) -> None:
        for restore in reversed(self._restore):
            restore()
        self._restore.clear()
        self.complete_pending()
        self.record_results()
        self.session.end("success", None)


def vars_of(params: Any) -> dict[str, Any]:
    from dataclasses import asdict

    return asdict(params)


def start_evidence(window: Any) -> WorkbenchEvidence | None:
    """Start recording; the workbench still opens if the evidence folder cannot be written."""
    try:
        evidence = WorkbenchEvidence(evidence_directory())
    except OSError:
        _LOG.warning("Process evidence is not being recorded", exc_info=True)
        return None
    capture = GlobalCapture(evidence.session.current)
    capture.install()
    evidence._restore = [
        capture.uninstall,
        install_qt_capture(evidence.session.current),
        install_dialog_capture(evidence.session.current),
    ]
    evidence.attach(window)

    section = window.export_section
    done = section._on_export_done

    def on_export_done(result: Any) -> None:
        done(result)
        evidence.record_output(result[0])

    section._on_export_done = on_export_done

    def export() -> None:
        title = tr_ui(_CTX, "evidence.dialog_export", "Folder for the process evidence package")
        folder = QFileDialog.getExistingDirectory(window, title)
        if not folder:
            return
        try:
            package, digest = evidence.export(folder)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(window, title, str(exc))
            return
        QMessageBox.information(
            window,
            title,
            tr_ui(
                _CTX,
                "evidence.msg_exported",
                "Exported to {path}\n\nKeep this seal outside the package:\n{seal}",
                path=package,
                seal=digest,
            ),
        )

    action = QAction(tr_ui(_CTX, "evidence.menu_export", "Export process evidence…"), window)
    action.triggered.connect(lambda _checked=False: export())
    bind_ui_id(action, "menu.file.export_evidence")
    window.evidence_action = action  # retranslated with the rest of the window
    window.file_menu.addSeparator()
    window.file_menu.addAction(action)
    return evidence
