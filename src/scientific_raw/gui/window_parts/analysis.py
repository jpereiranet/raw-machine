"""Main window: noise test, sharpness loupe and detail."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.detail.loupe import build_loupe_base, loupe_request_from_state
from scientific_raw.detail.render import export_analysis, export_paths
from scientific_raw.detail.service import request_from_state, run_detail_analysis
from scientific_raw.detail.sharpen import SharpenSettings
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.gui.state import (
    noise_options_from_parameters,
)
from scientific_raw.gui.widgets.loupe_dialog import LoupeDialog
from scientific_raw.gui.window_parts.attributes import WindowAttributes
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import (
    tr_ui,
)

_CTX = "MainWindow"


class AnalysisActions(WindowAttributes):
    """Main window: noise test, sharpness loupe and detail."""

    def _invalidate_noise_chart(self, value: object) -> None:
        if value is None:
            if self._noise_token is not None:
                self._noise_token.cancel()
            self.state.noise_analysis = None
            self.state.noise_analysis_context = None
            self.state.noise_analysis_error = None
            self.state.noise_analysis_status = "stale"
            self.noise_tab.clear_noise()

    def _evaluate_noise_chart(self, baseline_only: bool = False, *, origin: str = "gui") -> None:
        from copy import deepcopy

        self._noise_generation += 1
        generation = self._noise_generation
        if self._noise_token is not None:
            self._noise_token.cancel()
        token = self._noise_token = CancellationToken()
        self.state.noise_analysis = None
        self.state.noise_analysis_context = None
        self.state.noise_analysis_error = None
        frame = self.preview_service._cached_frame
        pattern = self.preview_service._cached_pattern
        ids = getattr(self, "_noise_neutral_ids", ())
        if frame is None or pattern is None or not ids or not self._chart_patches:
            message = tr_ui(
                _CTX,
                "noise.eval.need_chart",
                "Place and measure a chart with an identified neutral sequence.",
            )
            self.state.noise_analysis_status, self.state.noise_analysis_error = "error", message
            self.noise_tab.clear_noise(message)
            return
        try:
            options = None if baseline_only else noise_options_from_parameters(self.state.params)
        except ValueError as exc:
            self.state.noise_analysis_status, self.state.noise_analysis_error = "error", str(exc)
            self.noise_tab.clear_noise(str(exc))
            return
        if not baseline_only and options is None:
            message = tr_ui(
                _CTX,
                "noise.eval.enable_denoise",
                "Noise reduction applies only in Fine Tuning mode.",
            )
            self.state.noise_analysis_status, self.state.noise_analysis_error = "error", message
            self.noise_tab.clear_noise(message)
            self.preview_tabs.setCurrentWidget(self.noise_tab)
            self.state.warning_occurred.emit(message)
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "noise.eval.task_name", "Evaluating chart noise"), origin=origin
        )
        if task_id is None:
            self.state.noise_analysis_status = "error"
            self.state.noise_analysis_error = tr_ui(
                _CTX, "noise.eval.task_busy", "Another task is running"
            )
            return
        self._show_task(task_id, tr_ui(_CTX, "noise.eval.task_progress", "Evaluating chart noise…"))
        options = deepcopy(options)
        by_id = {p.patch_id: p for p in self._chart_patches}
        regions = tuple(deepcopy(by_id[i]) for i in ids if i in by_id)
        revision = self.state.noise_revision
        manifest_path = self.state.manifest_path
        recipe_authorization = deepcopy(self.state.recipe_authorization)
        self.state.noise_analysis = None
        self.state.noise_analysis_status = "running"
        self.state.noise_analysis_error = None
        self.state.noise_analysis_context = {
            "capture_sha256": getattr(frame, "source_sha256", None),
            "manifest_sha256": (
                self.state.calibration.manifest_sha256 if self.state.calibration else None
            ),
            "chart_id": self.chart_controls.chart_combo.currentData(),
            "neutral_sequence": list(ids),
            "noise_revision": revision,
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
        self.noise_tab.clear_noise(
            tr_ui(
                _CTX,
                "noise.eval.computing",
                "Computing CFA statistics for the neutral scale…",
            )
        )

        def evaluate() -> dict:
            try:
                from scientific_raw.noise.chart_evaluation import evaluate_chart_frame
            except ModuleNotFoundError as exc:
                if exc.name == "sensor_noise_core":
                    raise RuntimeError(
                        tr_ui(
                            _CTX,
                            "noise.eval.missing_core",
                            "Missing sensor-noise-core; install the local package "
                            "packages/sensor-noise-core in the application environment to "
                            "evaluate noise.",
                        )
                    ) from exc
                raise
            return evaluate_chart_frame(
                frame,
                pattern,
                regions,
                manifest_path,
                options,
                cancelled=token.is_cancelled,
                **({"recipe_authorization": recipe_authorization} if recipe_authorization else {}),
            )

        worker = FunctionWorker(evaluate, signals_parent=self)
        self.state.tasks.bind(task_id, token)
        self._track_task_worker(worker, task_id, is_cancelled=token.is_cancelled)

        def stopped() -> bool:
            """Show the evaluation as cancelled if it was and is still the current one."""
            current = revision == self.state.noise_revision and generation == self._noise_generation
            if current and token.is_cancelled():
                self.state.noise_analysis_status = "cancelled"
                self.noise_tab.clear_noise(tr_ui(_CTX, "task.cancelled", "Task cancelled."))
            return token.is_cancelled()

        def finished(result: dict) -> None:
            if (
                stopped()
                or revision != self.state.noise_revision
                or generation != self._noise_generation
            ):
                return
            self.state.noise_analysis = result
            self.state.noise_analysis_status = "completed"
            self.noise_tab.show_noise(result)

        def failed(error: str) -> None:
            if (
                stopped()
                or revision != self.state.noise_revision
                or generation != self._noise_generation
            ):
                return
            self.state.noise_analysis_status = "error"
            self.state.noise_analysis_error = error.splitlines()[0]
            self.noise_tab.clear_noise(self.state.noise_analysis_error)

        worker.signals.finished.connect(finished)
        worker.signals.error.connect(failed)
        self._submit_task_worker(worker, task_id)

    def _loupe_settings(self) -> SharpenSettings:
        p = self.state.params
        return SharpenSettings(
            amount=p.sharpen_amount,
            method=p.sharpen_method,
            radius=p.sharpen_radius,
            noise_threshold=p.sharpen_noise_threshold,
            halo_limit=p.sharpen_halo_limit,
        )

    def _open_loupe(self) -> None:
        """Show the loupe, developing the image if what it holds is missing or outdated."""
        if self.loupe_dialog is None:
            self.loupe_dialog = LoupeDialog(self._loupe_settings, self)
            self.loupe_dialog.update_requested.connect(self._start_loupe)
            self.loupe_dialog.cancel_requested.connect(self._cancel_loupe)
            self.loupe_dialog.set_framing(self.preview_canvas.framing)
            self.loupe_dialog.set_crop(self.preview_canvas.crop)
        if self._latest_preview is not None:
            self.loupe_dialog.set_preview(self._latest_preview.display_rgb_u8)
        self.loupe_dialog.show()
        self.loupe_dialog.raise_()
        self._check_loupe()
        if self.loupe_dialog.status == "ready":
            self.loupe_dialog.render_crop()
        elif self.loupe_dialog.status != "running":
            self._start_loupe()

    def _start_loupe(self) -> None:
        dialog = self.loupe_dialog
        try:
            request = loupe_request_from_state(self.state)
        except (ScientificRawError, ValueError, OSError) as exc:
            self._loupe_failed(str(exc))
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "loupe.task_name", "Preparing the 100% loupe"), origin="gui"
        )
        if task_id is None:
            self._loupe_failed(
                self._with_active_task(tr_ui(_CTX, "loupe.task_busy", "Another task is running"))
            )
            return
        token = self._loupe_token = CancellationToken()
        noise = (request.develop_options or {}).get("noise_options") or {}
        dialog.set_running(bool(noise.get("strength")) and noise.get("backend") == "cpu")
        scratch = self.state.scratch
        worker = FunctionWorker(
            lambda: build_loupe_base(request, scratch, token.is_cancelled), signals_parent=self
        )
        self.state.tasks.bind(task_id, token)
        self._track_task_worker(worker, task_id, is_cancelled=token.is_cancelled)

        def finished(base: object) -> None:
            if token is not self._loupe_token or token.is_cancelled():
                base.close()
                if token is self._loupe_token:
                    dialog.set_status("cancelled")
                return
            dialog.set_base(base)
            self._log(
                tr_ui(_CTX, "loupe.log_ready", "Loupe: image developed in {seconds} s.").format(
                    seconds=f"{dialog.elapsed():.1f}"
                )
            )
            self._check_loupe()

        def failed(error: str) -> None:
            if token is not self._loupe_token:
                return
            if token.is_cancelled():
                dialog.set_status("cancelled")
            else:
                self._loupe_failed(error.splitlines()[0])

        worker.signals.finished.connect(finished)
        worker.signals.error.connect(failed)
        self._submit_task_worker(worker, task_id)

    def _cancel_loupe(self) -> None:
        """Stop a development still running; a loupe already shown stays as it is."""
        dialog = self.loupe_dialog
        if dialog is None or dialog.status != "running" or self._loupe_token is None:
            return
        self._loupe_token.cancel()
        dialog.set_status("cancelled")

    def _loupe_failed(self, message: str) -> None:
        self.loupe_dialog.set_status("error", message)
        self._log(message)

    def _check_loupe(self, *_args: object) -> None:
        """Sharpening changes repaint the crop; other development changes outdate the base."""
        dialog = self.loupe_dialog
        if dialog is None or dialog.base is None or dialog.status == "running":
            return
        try:
            current = loupe_request_from_state(self.state).fingerprint()
        except (ScientificRawError, ValueError, OSError):
            current = None
        dialog.set_status("ready" if current == dialog.base.fingerprint else "stale")
        dialog.schedule_render()

    def _discard_loupe(self, *_args: object) -> None:
        """A crop of another capture must never stay on screen."""
        if self._loupe_token is not None:
            self._loupe_token.cancel()
        if self.loupe_dialog is not None:
            self.loupe_dialog.clear()

    def _start_detail_analysis(self, *, origin: str = "gui") -> None:
        """Analyse the chosen stage in the background; the tab keeps the Cancel button."""
        try:
            request = request_from_state(
                self.state, self.detail_tab.stage(), self.detail_tab.window_size()
            )
        except (ScientificRawError, ValueError, OSError) as exc:
            self._detail_failed(str(exc))
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "detail.task_name", "Analyzing detail"), origin=origin
        )
        if task_id is None:
            self._detail_failed(
                self._with_active_task(tr_ui(_CTX, "detail.task_busy", "Another task is running"))
            )
            return
        token = self._detail_token = CancellationToken()
        self.state.detail_status, self.state.detail_error = "running", None
        self.detail_tab.set_status("running")
        scratch = self.state.scratch
        worker = FunctionWorker(
            lambda: run_detail_analysis(request, scratch=scratch, cancelled=token.is_cancelled),
            signals_parent=self,
        )
        self.state.tasks.bind(task_id, token)
        self._track_task_worker(worker, task_id, is_cancelled=token.is_cancelled)

        def stopped() -> None:
            if token is self._detail_token and token.is_cancelled():
                self.state.detail_status = "cancelled"
                self.detail_tab.set_status("cancelled")

        def finished(analysis: object) -> None:
            if token is not self._detail_token or token.is_cancelled():
                stopped()
                return
            self.state.detail_analysis = analysis
            self.state.detail_status = "completed"
            self.detail_tab.show_analysis(analysis)
            self._check_detail_outdated()

        def failed(error: str) -> None:
            stopped()
            if token is self._detail_token and not token.is_cancelled():
                self._detail_failed(error.splitlines()[0])

        worker.signals.finished.connect(finished)
        worker.signals.error.connect(failed)
        self._submit_task_worker(worker, task_id)

    def _detail_failed(self, message: str) -> None:
        self.state.detail_status, self.state.detail_error = "error", message
        self.detail_tab.set_status("error", message)
        self._log(message)

    def _cancel_detail_analysis(self) -> None:
        if self._detail_token is None or self.state.detail_status != "running":
            return
        self._detail_token.cancel()
        self.state.detail_status = "cancelled"
        self.detail_tab.set_status("cancelled")

    def _discard_detail_analysis(self, *_args: object) -> None:
        """A map of another capture must never stay on screen."""
        if self._detail_token is not None:
            self._detail_token.cancel()
        self.state.detail_analysis = None
        self.state.detail_status, self.state.detail_error = "unavailable", None
        self.detail_tab.clear()

    def _check_detail_outdated(self, *_args: object) -> None:
        analysis = self.state.detail_analysis
        if analysis is None or self.state.detail_status == "running":
            return
        try:
            window = analysis.result.config.window
            current = request_from_state(self.state, analysis.stage, window).fingerprint()
        except (ScientificRawError, ValueError, OSError):
            current = None
        status = "completed" if current == analysis.fingerprint else "stale"
        self.state.detail_status = status
        self.detail_tab.set_status("ready" if status == "completed" else "stale")

    def _export_detail_analysis(self) -> None:
        analysis = self.state.detail_analysis
        if analysis is None or self.state.raw_path is None:
            return
        proposed = str(self.state.raw_path.with_name(f"{self.state.raw_path.stem}_detail.json"))
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr_ui(_CTX, "detail.export.title", "Export detail analysis"),
            proposed,
            tr_ui(_CTX, "detail.export.filter", "Detail analysis (*.json)"),
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        target = Path(path)
        existing = [p.name for p in export_paths(target) if p.exists()]
        if (
            existing
            and QMessageBox.question(
                self,
                tr_ui(_CTX, "detail.export.title", "Export detail analysis"),
                tr_ui(_CTX, "detail.export.overwrite", "Replace {files}?").format(
                    files=", ".join(existing)
                ),
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            written = export_analysis(
                analysis.result,
                target,
                preview=analysis.preview,
                preview_scale=analysis.preview_scale,
                map_name=self.detail_tab.map_name(),
                limits=self.detail_tab.limits(),
                opacity=self.detail_tab.opacity(),
                overwrite=True,
            )
        except (ScientificRawError, OSError, ValueError) as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "detail.export.failed", "Could not export"), str(exc)
            )
            return
        self.state.status_message.emit(
            tr_ui(_CTX, "detail.export.ok", "Detail analysis saved: {path}").format(
                path=written["json"]
            )
        )
