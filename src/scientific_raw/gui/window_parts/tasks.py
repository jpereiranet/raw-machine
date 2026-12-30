"""Main window: supervised tasks, batch progress and closing."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QWidget,
)

from scientific_raw.execution.tasks import (
    EXPORT,
    TaskFinalStatus,
)
from scientific_raw.gui import agent_texts
from scientific_raw.gui.window_parts.attributes import WindowAttributes
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import (
    bind_ui_id,
    tr_ui,
)

_CTX = "MainWindow"


class TaskActions(WindowAttributes):
    """Main window: supervised tasks, batch progress and closing."""

    def _with_active_task(self, message: str) -> str:
        """``message`` followed by the name of the task that holds the session."""
        name = self.state.tasks.active_name()
        return message if name is None else f"{message} ({name})"

    def _show_task(self, task_id: str, message: str) -> None:
        self._task_dialog.label.setText(message)
        self._task_dialog.set_cancelling(False)
        self._task_dialog.show_progress(None)
        self._task_progress_timer.start()
        if not self._task_dialog.isVisible():
            self._task_dialog_delay.start()

    def _open_task_dialog(self) -> None:
        if self.state.tasks.snapshot()["active"] is not None:
            self._task_dialog.show()

    def _refresh_task_progress(self) -> None:
        active = self.state.tasks.snapshot()["active"]
        if active is not None:
            if active.get("cancel_requested"):
                self._task_dialog.set_cancelling(True)
                return
            self._task_dialog.label.setText(
                active.get("phase") or f"{agent_texts.task_name(active['name'])}…"
            )
            self._task_dialog.show_progress(active.get("progress"))

    def _cancel_active_task(self) -> None:
        if self.state.tasks.cancel():
            self._task_dialog.set_cancelling(True)

    def _force_quit_requested(self) -> None:
        from scientific_raw.gui import force_quit

        if force_quit.confirm(self._task_dialog):
            force_quit.force_quit(self)

    def _track_task_worker(
        self,
        worker: FunctionWorker,
        task_id: str,
        *,
        is_cancelled: object | None = None,
    ) -> None:
        def _cancelled() -> bool:
            return worker.cancelled or (callable(is_cancelled) and bool(is_cancelled()))

        worker.token = self.state.tasks.token(task_id)
        worker.signals.finished.connect(
            lambda result: self._finish_task(
                task_id,
                result.get("message") if isinstance(result, dict) and result.get("code") else None,
                status="cancelled" if _cancelled() else None,
            )
        )
        worker.signals.error.connect(
            lambda message: self._finish_task(
                task_id,
                message.splitlines()[0],
                status="cancelled" if _cancelled() else None,
            )
        )

    def _submit_task_worker(self, worker: FunctionWorker, task_id: str) -> None:
        try:
            self.pool.start(worker)
        except Exception as exc:
            worker.signals.error.emit(str(exc))

    def _start_mcp_read_task(self, name: str, fn: object) -> str:
        """Run an isolated MCP inspection without blocking the GUI thread."""
        task_id = self.state.tasks.begin(name, origin="mcp")
        if task_id is None:
            from scientific_raw.mcp.exceptions import ScientificRawMcpError

            raise ScientificRawMcpError(
                "A task is in progress; wait for it to finish.",
                code="TASK_BUSY",
                stage="session",
                details={"active": self.state.tasks.snapshot()["active"]},
            )
        self._show_task(task_id, f"{agent_texts.task_name(name)}…")
        worker = FunctionWorker(fn, signals_parent=self)
        worker.token = self.state.tasks.token(task_id)
        worker.signals.finished.connect(lambda result: self._finish_task(task_id, None, result))
        worker.signals.error.connect(
            lambda message: self._finish_task(
                task_id,
                message.splitlines()[0],
                status="cancelled" if worker.cancelled else None,
            )
        )
        try:
            self.pool.start(worker)
        except BaseException as exc:
            self._finish_task(task_id, str(exc))
            raise
        return task_id

    def _finish_task(
        self,
        task_id: str,
        error: str | None,
        result: dict | None = None,
        *,
        status: TaskFinalStatus | None = None,
    ) -> None:
        finished = self.state.tasks.finish(task_id, status=status, error=error, result=result)
        snapshot = self.state.tasks.snapshot()
        if finished or (
            snapshot["active"] is None and snapshot["last"] and snapshot["last"]["id"] == task_id
        ):
            self._task_dialog_delay.stop()
            self._task_dialog.hide()
            self._task_progress_timer.stop()
            last = snapshot["last"]
            if last and last["id"] == task_id and last["status"] == "cancelled":
                self._preview_deferred = False  # do not start again what was just stopped
            if self._preview_deferred:
                self._preview_deferred = False
                self._preview_timer.start()

    def _work_in_progress(self) -> list[str]:
        """What closing the window would cut short."""
        reasons = []
        active = self.state.tasks.snapshot()["active"]
        if active is not None and active["kind"] == EXPORT:
            reasons.append(
                tr_ui(
                    _CTX, "close.export_running", "An export is running and may be left unfinished."
                )
            )
        batch = self.mcp_bridge.controller.batch_manager.get_status()["active"]
        if batch is not None and batch["status"] not in ("completed", "failed", "cancelled"):
            reasons.append(
                tr_ui(_CTX, "close.batch_running", "A batch is running and will be cancelled.")
            )
        return reasons

    def _confirm_close(self) -> bool:
        reasons = self._work_in_progress()
        if not reasons:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            tr_ui(_CTX, "close.title", "Work in progress"),
            "\n".join([*reasons, tr_ui(_CTX, "close.question", "Close anyway?")]),
            buttons.Yes | buttons.No,
            buttons.No,
        )
        return answer == buttons.Yes

    def _build_batch_status_bar(self) -> None:
        self.batch_status_widget = QWidget(self)
        row = QHBoxLayout(self.batch_status_widget)
        row.setContentsMargins(4, 0, 4, 0)
        row.setSpacing(4)
        self.batch_status_lbl = bind_ui_id(QLabel(), "batch.status_lbl")
        self.batch_details_btn = bind_ui_id(QPushButton(), "batch.status_details_btn")
        self.batch_details_btn.setText(tr_ui(_CTX, "batch.status_details_btn", "Details"))
        self.batch_cancel_btn = bind_ui_id(QPushButton(), "batch.status_cancel_btn")
        self.batch_cancel_btn.setText(tr_ui(_CTX, "batch.status_cancel_btn", "Cancel"))
        row.addWidget(self.batch_status_lbl)
        row.addWidget(self.batch_details_btn)
        row.addWidget(self.batch_cancel_btn)
        self.batch_details_btn.clicked.connect(self._show_batch_progress_dialog)
        self.batch_cancel_btn.clicked.connect(self._cancel_active_batch)
        self.batch_status_widget.hide()

    def _open_batch_dialog(self) -> None:
        from scientific_raw.gui.batch_dialog import BatchConfigDialog
        from scientific_raw.scratch import resolve_batch_scratch_directory

        dlg = BatchConfigDialog(self.state, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.accepted_spec is None:
            return
        spec = dlg.accepted_spec
        scratch_dir, scratch_warnings = resolve_batch_scratch_directory(self.state.scratch)
        for warn in scratch_warnings:
            self._warning(
                tr_ui(
                    _CTX,
                    "scratch.unavailable",
                    "Temporary directory unavailable: {exc}",
                ).format(exc=warn)
            )
        try:
            snap = self.mcp_bridge.controller.batch_manager.start_job(
                spec, scratch_directory=scratch_dir
            )
            self._log(
                tr_ui(_CTX, "batch.log_started", "Batch job started ({batch_id}).").format(
                    batch_id=snap.batch_id[:8]
                )
            )
        except Exception as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "batch.start_error_title", "Batch Error"), str(exc)
            )

    def _on_batch_manager_event(self, snap: object) -> None:
        if not self._closed:
            self._batch_progress_signal.emit(snap)

    def _on_batch_progress_ui(self, snap: object) -> None:
        if self._closed:
            return
        from scientific_raw.batch.schemas import BatchProgressSnapshot

        if not isinstance(snap, BatchProgressSnapshot):
            return
        self._last_batch_snapshot = snap
        self._update_batch_status_bar(snap)
        if self._batch_progress_dialog is not None:
            self._batch_progress_dialog.update_snapshot(snap)
        if snap.status in ("completed", "failed", "cancelled"):
            self._log(
                tr_ui(
                    _CTX,
                    "batch.log_finished",
                    "Batch {status}: {ok} succeeded, {skip} skipped, {fail} failed.",
                ).format(
                    status=snap.status,
                    ok=snap.succeeded,
                    skip=snap.skipped,
                    fail=snap.failed,
                )
            )

    def _update_batch_status_bar(self, snap: object) -> None:
        from scientific_raw.batch.schemas import BatchProgressSnapshot

        if not isinstance(snap, BatchProgressSnapshot):
            return
        cur = f" — {snap.current_file}" if snap.current_file and snap.status == "running" else ""
        if snap.status == "running":
            self.batch_status_lbl.setText(
                tr_ui(
                    _CTX, "batch.status_running_fmt", "Batch: {completed}/{total}{current}"
                ).format(completed=snap.completed, total=snap.total, current=cur)
            )
        else:
            self.batch_status_lbl.setText(
                tr_ui(
                    _CTX,
                    "batch.status_done_fmt",
                    "Batch {status}: {completed}/{total}",
                ).format(status=snap.status, completed=snap.completed, total=snap.total)
            )
        self.batch_cancel_btn.setEnabled(snap.status == "running")
        self.batch_status_widget.show()

    def _show_batch_progress_dialog(self) -> None:
        from scientific_raw.gui.batch_dialog import BatchProgressDialog

        if self._batch_progress_dialog is None:
            self._batch_progress_dialog = BatchProgressDialog(
                on_cancel_requested=self._cancel_active_batch,
                parent=self,
            )
        if self._last_batch_snapshot is not None:
            self._batch_progress_dialog.update_snapshot(self._last_batch_snapshot, append_log=False)
        self._batch_progress_dialog.show()
        self._batch_progress_dialog.raise_()

    def _cancel_active_batch(self) -> None:
        self.mcp_bridge.controller.batch_manager.cancel_job()
