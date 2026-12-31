"""Accordion section: Output format (TIFF/JPEG), color space, bit depth, and export action."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, QThreadPool, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QWidget,
)

from scientific_raw.core.output_guard import ensure_outputs_preserve_sources
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.execution.tasks import EXPORT
from scientific_raw.gui.resources.icons import lucide_icon
from scientific_raw.gui.state import (
    GuiSessionState,
    noise_options_from_parameters,
    session_develop_arguments,
    sharpen_options_from_parameters,
)
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.provenance.recipe import ProcessingReport
from scientific_raw.workflows import develop_raw_service
from scientific_raw.workflows.pipeline import write_report_sidecar

_CTX = "ExportOutputSection"


class ExportOutputSection(QWidget):
    """Configure TIFF/JPEG format, XYZ_D50 vs working RGB, encoding, and run develop."""

    noise_cancellation_available = Signal(bool)
    task_started = Signal(str, str)
    task_finished = Signal(str, object)
    batch_requested = Signal()

    def __init__(
        self,
        state: GuiSessionState,
        pool: QThreadPool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._state = state
        self._pool = pool

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.format_lbl = QLabel()
        self.format_combo = bind_ui_id(QComboBox(), "export.format_combo")
        self.format_combo.addItem("TIFF (*.tif)", "tiff")
        self.format_combo.addItem("JPEG (*.jpg)", "jpeg")
        layout.addRow(self.format_lbl, self.format_combo)

        self.cs_lbl = QLabel()
        self.cs_combo = bind_ui_id(QComboBox(), "export.cs_combo")
        self.cs_combo.addItem("", "xyz_d50")
        self.cs_combo.addItem("sRGB (TRC)", "srgb")
        self.cs_combo.addItem("", "srgb_linear")
        self.cs_combo.addItem("Adobe RGB (1998)", "adobe_rgb")
        self.cs_combo.addItem("", "adobe_rgb_linear")
        self.cs_combo.addItem("ProPhoto RGB (ROMM)", "prophoto")
        self.cs_combo.addItem("", "prophoto_linear")
        layout.addRow(self.cs_lbl, self.cs_combo)

        self.encoding_lbl = QLabel()
        self.encoding_combo = bind_ui_id(QComboBox(), "export.encoding_combo")
        self.encoding_combo.addItem("", "float32")
        self.encoding_combo.addItem("", "uint16")
        layout.addRow(self.encoding_lbl, self.encoding_combo)

        self.quality_lbl = QLabel()
        self.quality_spin = bind_ui_id(QSpinBox(), "export.quality_spin")
        self.quality_spin.setRange(1, 100)
        self.quality_spin.setValue(95)
        self.quality_spin.setSuffix("%")
        self.quality_spin.setEnabled(False)
        layout.addRow(self.quality_lbl, self.quality_spin)

        self.export_btn = bind_ui_id(QPushButton(), "export.export_btn")
        self.export_btn.setIcon(lucide_icon("download", size=15))
        self.export_btn.setStyleSheet(
            "QPushButton { background-color: #2a82da; color: #ffffff; "
            "font-weight: 600; padding: 6px 10px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #3690ea; }"
            "QPushButton:disabled { background-color: #3a3a40; color: #7a7a82; }"
        )
        layout.addRow(self.export_btn)
        self.batch_btn = bind_ui_id(QPushButton(), "export.batch_btn")
        self.batch_btn.setIcon(lucide_icon("layers", size=14))
        layout.addRow(self.batch_btn)
        self._noise_cancel_token: CancellationToken | None = None

        self.retranslate_ui()
        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        self.cs_combo.currentIndexChanged.connect(self._sync_to_state)
        self.encoding_combo.currentIndexChanged.connect(self._sync_to_state)
        self.quality_spin.valueChanged.connect(self._sync_to_state)
        self.export_btn.clicked.connect(self._on_export_clicked)
        self.batch_btn.clicked.connect(self.batch_requested.emit)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.format_lbl.setText(tr_ui(_CTX, "export.format_lbl", "Format:"))
        self.cs_lbl.setText(tr_ui(_CTX, "export.cs_lbl", "Color space:"))
        with QSignalBlocker(self.cs_combo):
            self.cs_combo.setItemText(
                0, tr_ui(_CTX, "export.cs_combo.opt_xyz_d50", "XYZ D50 (scientific)")
            )
            self.cs_combo.setItemText(
                2, tr_ui(_CTX, "export.cs_combo.opt_srgb_linear", "sRGB Linear")
            )
            self.cs_combo.setItemText(
                4, tr_ui(_CTX, "export.cs_combo.opt_adobe_linear", "Adobe RGB Linear")
            )
            self.cs_combo.setItemText(
                6, tr_ui(_CTX, "export.cs_combo.opt_prophoto_linear", "ProPhoto RGB Linear")
            )
        self.encoding_lbl.setText(tr_ui(_CTX, "export.encoding_lbl", "Bit depth:"))
        with QSignalBlocker(self.encoding_combo):
            self.encoding_combo.setItemText(
                0, tr_ui(_CTX, "export.encoding_combo.opt_float32", "32-bit float (float32)")
            )
            self.encoding_combo.setItemText(
                1, tr_ui(_CTX, "export.encoding_combo.opt_uint16", "16-bit integer (uint16)")
            )
        self.quality_lbl.setText(tr_ui(_CTX, "export.quality_lbl", "JPEG quality:"))
        self.export_btn.setText(tr_ui(_CTX, "export.export_btn", "Develop and export..."))
        self.batch_btn.setText(tr_ui(_CTX, "export.batch_btn", "Batch Process..."))

    def _on_format_changed(self) -> None:
        fmt = self.format_combo.currentData()
        is_tiff = fmt == "tiff"
        self.encoding_combo.setEnabled(is_tiff)
        self.quality_spin.setEnabled(not is_tiff)
        if not is_tiff and self.cs_combo.currentData() == "xyz_d50":
            srgb_idx = self.cs_combo.findData("srgb")
            if srgb_idx >= 0:
                self.cs_combo.setCurrentIndex(srgb_idx)
        self._sync_to_state()

    def _sync_to_state(self) -> None:
        p = self._state.params
        p.output_format = self.format_combo.currentData()
        p.color_space = self.cs_combo.currentData()
        p.encoding = self.encoding_combo.currentData() if p.output_format == "tiff" else "uint8"
        p.jpeg_quality = int(self.quality_spin.value())
        self._state.notify_params_changed(refresh_preview=False)

    def _on_export_clicked(self) -> None:
        if self._state.raw_path is None:
            self._state.warning_occurred.emit(
                tr_ui(_CTX, "export.warn_no_raw", "Cannot export: load a RAW image first.")
            )
            QMessageBox.warning(
                self,
                tr_ui(_CTX, "export.dlg_no_raw_title", "No RAW"),
                tr_ui(_CTX, "export.dlg_no_raw_body", "Load a RAW image first."),
            )
            return

        p = replace(
            self._state.params, demosaicing_params=deepcopy(self._state.params.demosaicing_params)
        )
        try:
            noise_options = noise_options_from_parameters(p)
            sharpen_options_from_parameters(p)  # reports bad settings before the file dialog
            if noise_options and p.target_dtype != "float64" and p.denoise_strength > 0:
                raise ValueError(
                    tr_ui(_CTX, "export.err_float64_required", "CFA-NLM requires float64 precision")
                )
        except ValueError as exc:
            self._state.warning_occurred.emit(str(exc))
            QMessageBox.warning(
                self,
                tr_ui(_CTX, "export.dlg_noise_title", "Noise configuration"),
                str(exc),
            )
            return
        if p.color_space != "xyz_d50" and not self._state.has_color_inputs():
            message = tr_ui(
                _CTX,
                "export.err_missing_profile",
                "The selected color space requires a calibration profile. "
                "Load a calibration JSON or DCP profile before exporting. "
                "For an uncalibrated TIFF, select XYZ D50; its data remain "
                "in uncalibrated camera RGB.",
            )
            self._state.warning_occurred.emit(message)
            QMessageBox.warning(
                self,
                tr_ui(_CTX, "export.dlg_missing_profile_title", "Missing calibration profile"),
                message,
            )
            return
        if p.output_format == "jpeg" and p.color_space == "xyz_d50":
            self._state.warning_occurred.emit(
                tr_ui(_CTX, "export.warn_jpeg_rgb", "JPEG requires an RGB space, not XYZ D50.")
            )
            QMessageBox.warning(
                self,
                tr_ui(_CTX, "export.dlg_incompatible_space_title", "Incompatible space"),
                tr_ui(
                    _CTX,
                    "export.dlg_incompatible_space_body",
                    "JPEG requires an RGB space (sRGB, Adobe RGB, or ProPhoto), not XYZ D50.",
                ),
            )
            return

        if p.output_format == "jpeg":
            default_path = str(self._state.raw_path.with_suffix(".jpg"))
            filter_str = "JPEG (*.jpg *.jpeg)"
            title = tr_ui(_CTX, "export.dlg_export_jpeg", "Export JPEG")
        else:
            default_path = str(self._state.raw_path.with_suffix(".tif"))
            filter_str = "TIFF (*.tif *.tiff)"
            title = tr_ui(_CTX, "export.dlg_export_tiff", "Export TIFF")

        out_str, _ = QFileDialog.getSaveFileName(self, title, default_path, filter_str)
        if not out_str:
            return
        task_id = self._state.tasks.begin(
            tr_ui(_CTX, "export.task_exporting", "Exporting image"), kind=EXPORT
        )
        if task_id is None:
            self._state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "export.warn_task_busy",
                    "Another task is running; please wait until it finishes.",
                )
            )
            return
        self.task_started.emit(
            task_id, tr_ui(_CTX, "export.task_exporting_ellipsis", "Exporting image...")
        )
        out_path = Path(out_str)
        raw_path = self._state.raw_path
        arguments = session_develop_arguments(self._state, p)
        self.export_btn.setEnabled(False)
        # An export cancelled after its file is in place finishes instead of stopping halfway.
        self._noise_cancel_token = (
            CancellationToken(commit_on_publish=True) if noise_options else None
        )
        self.noise_cancellation_available.emit(self._noise_cancel_token is not None)
        noise_cancel_token = self._noise_cancel_token
        self._state.noise_diagnostics_ready.emit(None)
        self._noise_run_revision = self._state.noise_revision
        self._export_capture_sha256 = (
            self._state.inspection.file_sha256 if self._state.inspection else None
        )
        self._state.status_message.emit(
            tr_ui(
                _CTX,
                "export.status_processing",
                "Processing and exporting {filename}...",
            ).format(filename=out_path.name)
        )

        def _run_develop() -> tuple[str, ProcessingReport]:
            with self._state.scratch.lease() as scratch_directory:
                return _run_develop_in_scratch(scratch_directory)

        def _run_develop_in_scratch(scratch_directory: Path) -> tuple[str, ProcessingReport]:
            sidecar_path = out_path.with_suffix(".json")
            # The sidecar shares the image name, so it could name a recipe or profile in use.
            ensure_outputs_preserve_sources(
                (out_path, sidecar_path),
                (raw_path, arguments["manifest_path"], arguments["profile_path"]),
            )
            _, report, _ = develop_raw_service(
                raw_path,
                output_path=out_path,
                scratch_directory=scratch_directory,
                noise_cancellation_token=noise_cancel_token,
                encoding=p.encoding,
                output_format=p.output_format,
                jpeg_quality=p.jpeg_quality,
                collect_scientific_metrics=True,
                keep_output_buffer=False,
                **arguments,
            )
            # Every exported image gets its metadata sidecar.
            report = write_report_sidecar(report, out_path, sidecar_path)
            return str(out_path), report

        worker = FunctionWorker(_run_develop, signals_parent=self)
        worker.token = self._state.tasks.token(task_id)
        if self._noise_cancel_token is not None:
            self._state.tasks.bind(task_id, self._noise_cancel_token)
            worker.token = self._noise_cancel_token

        def finish_task(error: str | None) -> None:
            self._state.tasks.finish(
                task_id,
                status="cancelled" if worker.cancelled else None,
                error=error,
            )
            self.task_finished.emit(task_id, error)

        worker.signals.finished.connect(lambda _result: finish_task(None))
        worker.signals.error.connect(lambda message: finish_task(message.splitlines()[0]))
        worker.signals.finished.connect(self._on_export_done)
        worker.signals.error.connect(self._on_export_error)
        try:
            self._pool.start(worker)
        except Exception as exc:
            worker.signals.error.emit(str(exc))

    def _on_export_done(self, result: tuple[str, ProcessingReport]) -> None:
        path_str, report = result
        self._state.last_export_report = report.model_dump(mode="json")
        self._state.last_export_context = {
            "capture_sha256": getattr(self, "_export_capture_sha256", None),
            "output_path": path_str,
            "noise_revision": getattr(self, "_noise_run_revision", None),
        }
        self.export_btn.setEnabled(True)
        self.noise_cancellation_available.emit(False)
        self._noise_cancel_token = None
        noise_step = next(
            (step for step in report.steps if step.operator_id == "noise.cfa_nlm"), None
        )
        if getattr(self, "_noise_run_revision", None) == self._state.noise_revision:
            self._state.noise_diagnostics_ready.emit(
                noise_step.diagnostics if noise_step is not None else None
            )
        else:
            self._state.noise_diagnostics_ready.emit(None)
        for step in report.steps:
            self._state.status_message.emit(
                tr_ui(
                    _CTX,
                    "export.status_step",
                    "Step {step_id}: {op_id} v{version}; {in_dom} -> {out_dom}; params={params}; dtype={dtype}",
                ).format(
                    step_id=step.step_id,
                    op_id=step.operator_id,
                    version=step.version,
                    in_dom=step.input_domain.value,
                    out_dom=step.output_domain.value,
                    params=step.resolved_params,
                    dtype=step.dtype,
                )
            )
        for warning in report.warnings:
            self._state.warning_occurred.emit(warning)
        self._state.status_message.emit(
            tr_ui(_CTX, "export.status_completed", "Export completed: {filename}").format(
                filename=Path(path_str).name
            )
        )

    def _on_export_error(self, err: str) -> None:
        self.export_btn.setEnabled(True)
        self.noise_cancellation_available.emit(False)
        self._noise_cancel_token = None
        self._state.error_occurred.emit(err)

    def _cancel_noise(self) -> None:
        if self._noise_cancel_token is not None:
            self._noise_cancel_token.cancel()
            self.noise_cancellation_available.emit(False)
            self._state.status_message.emit(
                tr_ui(
                    _CTX,
                    "export.status_cancel_requested",
                    "Cancellation requested; checked during noise analysis or filtering.",
                )
            )
