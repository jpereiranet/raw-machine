"""Accordion section: Output format (TIFF/JPEG), color space, bit depth, and export action."""

from __future__ import annotations

from pathlib import Path
from dataclasses import replace
from copy import deepcopy

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QWidget,
)

from scientific_raw.gui.resources.icons import lucide_icon
from scientific_raw.gui.state import GuiSessionState, noise_options_from_parameters
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.provenance.recipe import ProcessingReport
from scientific_raw.workflows import develop_raw_service
from scientific_raw.execution.cancellation import CancellationToken


class ExportOutputSection(QWidget):
    """Configure TIFF/JPEG format, XYZ_D50 vs working RGB, encoding, and run develop."""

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

        self.format_combo = QComboBox()
        self.format_combo.addItem("TIFF (*.tif)", "tiff")
        self.format_combo.addItem("JPEG (*.jpg)", "jpeg")
        layout.addRow("Formato:", self.format_combo)

        self.cs_combo = QComboBox()
        self.cs_combo.addItem("XYZ D50 (científico)", "xyz_d50")
        self.cs_combo.addItem("sRGB (TRC)", "srgb")
        self.cs_combo.addItem("sRGB Lineal", "srgb_linear")
        self.cs_combo.addItem("Adobe RGB (1998)", "adobe_rgb")
        self.cs_combo.addItem("Adobe RGB Lineal", "adobe_rgb_linear")
        self.cs_combo.addItem("ProPhoto RGB (ROMM)", "prophoto")
        self.cs_combo.addItem("ProPhoto RGB Lineal", "prophoto_linear")
        layout.addRow("Espacio color:", self.cs_combo)

        self.encoding_combo = QComboBox()
        self.encoding_combo.addItem("32-bit float (float32)", "float32")
        self.encoding_combo.addItem("16-bit entero (uint16)", "uint16")
        layout.addRow("Profundidad:", self.encoding_combo)

        self.quality_spin = QSpinBox()
        self.quality_spin.setRange(1, 100)
        self.quality_spin.setValue(95)
        self.quality_spin.setSuffix("%")
        self.quality_spin.setEnabled(False)
        layout.addRow("Calidad JPEG:", self.quality_spin)

        self.report_check = QCheckBox("Guardar informe de receta (*.report.json)")
        self.report_check.setChecked(False)
        self.report_check.hide()

        self.export_btn = QPushButton("Revelar y exportar...")
        self.export_btn.setIcon(lucide_icon("download", size=15))
        self.export_btn.setStyleSheet(
            "QPushButton { background-color: #2a82da; color: #ffffff; "
            "font-weight: 600; padding: 6px 10px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #3690ea; }"
            "QPushButton:disabled { background-color: #3a3a40; color: #7a7a82; }"
        )
        layout.addRow(self.export_btn)
        self.cancel_noise_btn = QPushButton("Solicitar cancelación de ruido")
        self.cancel_noise_btn.setEnabled(False)
        self.cancel_noise_btn.clicked.connect(self._cancel_noise)
        layout.addRow(self.cancel_noise_btn)
        self._noise_cancel_token: CancellationToken | None = None

        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        self.cs_combo.currentIndexChanged.connect(self._sync_to_state)
        self.encoding_combo.currentIndexChanged.connect(self._sync_to_state)
        self.quality_spin.valueChanged.connect(self._sync_to_state)
        self.report_check.toggled.connect(self._sync_to_state)
        self.export_btn.clicked.connect(self._on_export_clicked)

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
        p.export_report_json = self.report_check.isChecked()
        self._state.notify_params_changed(refresh_preview=False)

    def _on_export_clicked(self) -> None:
        if self._state.raw_path is None:
            self._state.warning_occurred.emit("No se puede exportar: carga primero una imagen RAW.")
            QMessageBox.warning(self, "Sin RAW", "Carga primero una imagen RAW.")
            return

        p = replace(self._state.params, demosaicing_params=deepcopy(self._state.params.demosaicing_params))
        try:
            noise_options = noise_options_from_parameters(p)
            if noise_options and p.target_dtype != "float64" and p.denoise_strength > 0:
                raise ValueError("CFA-NLM requiere precisión float64")
        except ValueError as exc:
            self._state.warning_occurred.emit(str(exc))
            QMessageBox.warning(self, "Configuración de ruido", str(exc))
            return
        if (p.color_space != "xyz_d50" and self._state.manifest_path is None
                and self._state.profile_path is None):
            message = (
                "El espacio de color seleccionado requiere un perfil de calibración. "
                "Carga un archivo JSON de calibración o un perfil DCP antes de exportar. "
                "Para un TIFF sin calibrar, selecciona XYZ D50; sus datos permanecen "
                "en RGB de cámara sin calibrar."
            )
            self._state.warning_occurred.emit(message)
            QMessageBox.warning(self, "Falta el perfil de calibración", message)
            return
        if p.output_format == "jpeg" and p.color_space == "xyz_d50":
            self._state.warning_occurred.emit("JPEG requiere un espacio RGB, no XYZ D50.")
            QMessageBox.warning(
                self,
                "Espacio incompatible",
                "JPEG requiere un espacio RGB (sRGB, Adobe RGB o ProPhoto), no XYZ D50.",
            )
            return

        if p.output_format == "jpeg":
            default_path = str(self._state.raw_path.with_suffix(".jpg"))
            filter_str = "JPEG (*.jpg *.jpeg)"
            title = "Exportar JPEG"
        else:
            default_path = str(self._state.raw_path.with_suffix(".tif"))
            filter_str = "TIFF (*.tif *.tiff)"
            title = "Exportar TIFF"

        out_str, _ = QFileDialog.getSaveFileName(self, title, default_path, filter_str)
        if not out_str:
            return
        out_path = Path(out_str)
        raw_path = self._state.raw_path
        manifest_path = self._state.manifest_path
        profile_path = self._state.profile_path
        recipe_authorization = deepcopy(self._state.recipe_authorization)
        chart_neutral = self._state.chart_neutral
        chart_tone_nodes = self._state.chart_tone_nodes
        chart_exposure_gain = self._state.chart_exposure_gain
        chart_evidence = {"wb": deepcopy(self._state.chart_wb_evidence),
                          "tone": deepcopy(self._state.chart_tone_evidence)}
        noise_chart_regions = deepcopy(self._state.noise_chart_regions)
        noise_chart_sha256 = self._state.noise_chart_capture_sha256
        if not any(chart_evidence.values()):
            chart_evidence = None

        self.export_btn.setEnabled(False)
        self._noise_cancel_token = CancellationToken() if noise_options else None
        self.cancel_noise_btn.setEnabled(self._noise_cancel_token is not None)
        noise_cancel_token = self._noise_cancel_token
        self._state.noise_diagnostics_ready.emit(None)
        self._noise_run_revision = self._state.noise_revision
        self._export_capture_sha256 = self._state.inspection.file_sha256 if self._state.inspection else None
        self._state.status_message.emit(f"Procesando y exportando {out_path.name}...")

        def _run_develop() -> tuple[str, ProcessingReport]:
            with self._state.scratch.lease() as scratch_directory:
                return _run_develop_in_scratch(scratch_directory)

        def _run_develop_in_scratch(scratch_directory: Path) -> tuple[str, ProcessingReport]:
            _, report, _ = develop_raw_service(
                raw_path,
                output_path=out_path,
                scratch_directory=scratch_directory,
                manifest_path=manifest_path,
                profile_path=profile_path,
                **({"recipe_authorization": recipe_authorization} if recipe_authorization else {}),
                demosaicing=p.demosaicing,
                demosaicing_params=p.demosaicing_params,
                lca_enabled=p.lca_enabled,
                noise_options=noise_options,
                noise_chart_regions=noise_chart_regions,
                noise_chart_capture_sha256=noise_chart_sha256,
                noise_cancellation_token=noise_cancel_token,
                encoding=p.encoding,
                mode=p.mode,
                wb_mode=p.wb_mode,
                exposure_ev=p.exposure_ev,
                exposure_authorized=p.exposure_authorized,
                camera_neutral_override=chart_neutral,
                chart_tone_nodes=chart_tone_nodes,
                chart_exposure_gain=chart_exposure_gain,
                chart_evidence=chart_evidence,
                color_space=p.color_space,
                output_format=p.output_format,
                jpeg_quality=p.jpeg_quality,
                target_dtype=p.target_dtype,
            )
            if p.export_report_json:
                report_path = out_path.with_suffix(".report.json")
                report_path.write_text(
                    report.model_dump_json(indent=2),
                    encoding="utf-8",
                )
            return str(out_path), report

        worker = FunctionWorker(_run_develop, signals_parent=self)
        worker.signals.finished.connect(self._on_export_done)
        worker.signals.error.connect(self._on_export_error)
        self._pool.start(worker)

    def _on_export_done(self, result: tuple[str, ProcessingReport]) -> None:
        path_str, report = result
        self._state.last_export_report = report.model_dump(mode="json")
        self._state.last_export_context = {"capture_sha256": getattr(self, "_export_capture_sha256", None),
                                           "output_path": path_str, "noise_revision": getattr(self, "_noise_run_revision", None)}
        self.export_btn.setEnabled(True)
        self.cancel_noise_btn.setEnabled(False)
        self._noise_cancel_token = None
        noise_step = next((step for step in report.steps if step.operator_id == "noise.cfa_nlm"), None)
        if getattr(self, "_noise_run_revision", None) == self._state.noise_revision:
            self._state.noise_diagnostics_ready.emit(noise_step.diagnostics if noise_step is not None else None)
        else:
            self._state.noise_diagnostics_ready.emit(None)
        for step in report.steps:
            self._state.status_message.emit(
                f"Paso {step.step_id}: {step.operator_id} v{step.version}; "
                f"{step.input_domain.value} → {step.output_domain.value}; "
                f"parámetros={step.resolved_params}; dtype={step.dtype}"
            )
        for warning in report.warnings:
            self._state.warning_occurred.emit(warning)
        self._state.status_message.emit(f"Exportación completada: {Path(path_str).name}")

    def _on_export_error(self, err: str) -> None:
        self.export_btn.setEnabled(True)
        self.cancel_noise_btn.setEnabled(False)
        self._noise_cancel_token = None
        self._state.error_occurred.emit(err)

    def _cancel_noise(self) -> None:
        if self._noise_cancel_token is not None:
            self._noise_cancel_token.cancel()
            self.cancel_noise_btn.setEnabled(False)
            self._state.status_message.emit("Cancelación solicitada; se comprueba durante el análisis o filtrado de ruido.")
