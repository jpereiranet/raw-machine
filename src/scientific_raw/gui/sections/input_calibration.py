"""Accordion section: RAW input, JSON/DCP calibration profile, and execution mode."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, QThreadPool, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from scientific_raw.calibration import CalibrationResolution
from scientific_raw.calibration.source_pairing import (
    accept_discovered_cal,
    add_manifest,
    add_profile,
)
from scientific_raw.catalog import client as catalog_client
from scientific_raw.catalog.snapshot import catalog_color_status
from scientific_raw.core.output_guard import COMMON_RAW_EXTENSIONS
from scientific_raw.decoders import RawInspectionReport
from scientific_raw.gui.resources.icons import lucide_icon
from scientific_raw.gui.state import GuiSessionState, use_camera_wb_without_neutral
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.provenance.develop_recipe import has_cal
from scientific_raw.workflows import inspect_raw_service, validate_calibration_service
from scientific_raw.workflows.pipeline import discover_adjacent_cal

_CTX = "InputCalibrationSection"


def _format_exposure_time(seconds: float | None) -> str:
    """Format the recorded seconds for display without changing metadata."""
    if seconds is None or not math.isfinite(seconds) or seconds <= 0:
        return tr_ui(_CTX, "input.msg_unknown", "unknown")
    if seconds < 1:
        reciprocal = 1 / seconds
        if math.isfinite(reciprocal):
            denominator = round(reciprocal)
            if denominator > 1 and math.isclose(reciprocal, denominator, rel_tol=0.0001):
                return f"1/{denominator}s"
    return f"{seconds:.4g}s"


class InputCalibrationSection(QWidget):
    """Load RAW capture, JSON manifest and/or DCP profile, and choose execution mode."""

    raw_selected = Signal(Path)
    calibration_source_changed = Signal()
    recipe_discarded = Signal()
    catalog_updated = Signal()
    color_source_changed = Signal()
    wb_changed = Signal()
    task_started = Signal(str, str)
    task_finished = Signal(str, object)

    def __init__(
        self,
        state: GuiSessionState,
        pool: QThreadPool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._state = state
        self._pool = pool
        self._validation_revision = 0
        self._raw_revision = 0
        self._manifest_revision = 0
        self.suppress_auto_preview = False

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.raw_edit = bind_ui_id(QLineEdit(), "input.raw_edit")
        self.raw_edit.setReadOnly(True)
        self.raw_btn = bind_ui_id(QPushButton(), "input.raw_btn")
        self.raw_btn.setIcon(lucide_icon("folder-open", size=14))
        raw_row = QHBoxLayout()
        raw_row.setSpacing(4)
        raw_row.addWidget(self.raw_edit, 1)
        raw_row.addWidget(self.raw_btn)
        layout.addRow("RAW:", raw_row)

        self.manifest_edit = bind_ui_id(QLineEdit(), "input.manifest_edit")
        self.manifest_edit.setReadOnly(True)
        self.manifest_btn = bind_ui_id(QPushButton(), "input.manifest_btn")
        self.manifest_btn.setIcon(lucide_icon("file-json", size=14))
        manifest_row = QHBoxLayout()
        manifest_row.setSpacing(4)
        manifest_row.addWidget(self.manifest_edit, 1)
        manifest_row.addWidget(self.manifest_btn)
        layout.addRow("CAL:", manifest_row)

        self.dcp_edit = bind_ui_id(QLineEdit(), "input.dcp_edit")
        self.dcp_edit.setReadOnly(True)
        self.dcp_btn = bind_ui_id(QPushButton(), "input.dcp_btn")
        self.dcp_btn.setIcon(lucide_icon("folder-open", size=14))
        dcp_row = QHBoxLayout()
        dcp_row.setSpacing(4)
        dcp_row.addWidget(self.dcp_edit, 1)
        dcp_row.addWidget(self.dcp_btn)
        layout.addRow("DCP:", dcp_row)

        self.mode_lbl = QLabel()
        self.mode_combo = bind_ui_id(QComboBox(), "input.mode_combo")
        self.mode_combo.addItem("", "strict")
        self.mode_combo.addItem("", "standard")
        layout.addRow(self.mode_lbl, self.mode_combo)

        self.color_source_lbl = QLabel()
        self.color_source_combo = bind_ui_id(QComboBox(), "input.color_source_combo")
        for source in ("auto", "cal", "dcp", "catalog"):
            self.color_source_combo.addItem(source, source)
        # Camera data: two icons beside the selector, to download it and to work without connecting.
        self.catalog_update = bind_ui_id(QPushButton(), "input.catalog_update")
        self.catalog_offline = bind_ui_id(QPushButton(), "input.catalog_offline")
        self.catalog_offline.setCheckable(True)
        self.catalog_offline.setChecked(catalog_client.is_offline())
        self.catalog_offline.setStyleSheet(
            "QPushButton:checked { background: #b45309; border-radius: 4px; }"
        )
        self._set_catalog_icons()
        source_row = QHBoxLayout()
        source_row.setSpacing(4)
        source_row.addWidget(self.color_source_combo, 1)
        for button in (self.catalog_update, self.catalog_offline):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            source_row.addWidget(button)
        layout.addRow(self.color_source_lbl, source_row)
        self.catalog_status = bind_ui_id(QLabel(), "input.catalog_status")
        self.catalog_status.setWordWrap(True)
        self.catalog_status.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.catalog_status)
        self._catalog_worker: FunctionWorker | None = None
        self._catalog_error = ""

        self.info_label = bind_ui_id(QLabel(), "input.info_label")
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.info_label)

        self.retranslate_ui()
        self.raw_btn.clicked.connect(self._browse_raw)
        self.manifest_btn.clicked.connect(self._browse_manifest)
        self.dcp_btn.clicked.connect(self._browse_dcp)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.color_source_combo.currentIndexChanged.connect(
            lambda _index: self.set_color_source(self.color_source_combo.currentData())
        )
        self._state.params_changed.connect(self.sync_color_source)
        self.catalog_update.clicked.connect(self._update_catalog)
        self.catalog_offline.toggled.connect(self._set_offline)
        self._state.raw_loaded.connect(lambda _report: self._reset_catalog_status())
        self._state.calibration_updated.connect(lambda _resolution: self._refresh_summary())

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        elif event.type() == QEvent.Type.PaletteChange:
            self._set_catalog_icons()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.raw_edit.setPlaceholderText(
            tr_ui(_CTX, "input.placeholder_raw_path", "Select RAW file...")
        )
        self.raw_btn.setToolTip(tr_ui(_CTX, "input.raw_btn.tooltip", "Load RAW image"))
        self.manifest_edit.setPlaceholderText(
            tr_ui(_CTX, "input.placeholder_manifest_path", "CAL manifest (*.cal)...")
        )
        self.manifest_btn.setToolTip(tr_ui(_CTX, "input.manifest_btn.tooltip", "Load CAL manifest"))
        self.dcp_edit.setPlaceholderText(
            tr_ui(_CTX, "input.placeholder_dcp_path", "Optional DCP profile (*.dcp)...")
        )
        self.dcp_btn.setToolTip(tr_ui(_CTX, "input.dcp_btn.tooltip", "Load DCP profile"))
        self.mode_lbl.setText(tr_ui(_CTX, "input.mode_lbl", "Mode:"))
        with QSignalBlocker(self.mode_combo):
            self.mode_combo.setItemText(
                0, tr_ui(_CTX, "input.mode_combo.opt_strict", "Calibrated (scientific)")
            )
            self.mode_combo.setItemText(
                1, tr_ui(_CTX, "input.mode_combo.opt_fine_tuning", "Fine Tuning")
            )
        self.color_source_lbl.setText(tr_ui(_CTX, "input.color_source_lbl", "Color source:"))
        with QSignalBlocker(self.color_source_combo):
            for index, text in enumerate(
                (
                    tr_ui(_CTX, "input.color_source.opt_auto", "Automatic"),
                    tr_ui(_CTX, "input.color_source.opt_cal", "CAL"),
                    tr_ui(_CTX, "input.color_source.opt_dcp", "DCP"),
                    tr_ui(_CTX, "input.color_source.opt_catalog", "Camera database"),
                )
            ):
                self.color_source_combo.setItemText(index, text)
        self.color_source_combo.setToolTip(
            tr_ui(
                _CTX,
                "input.color_source.tooltip",
                "Automatic uses the CAL, then the DCP. Without them, Fine Tuning mode uses downloaded "
                "camera data; Calibrated (scientific) mode only if you choose it.",
            )
        )
        self._update_hint = tr_ui(
            _CTX,
            "input.catalog_update.tooltip",
            "Download the camera profile data again. Only the camera make and model and the lens id are sent.",
        )
        offline = tr_ui(_CTX, "input.catalog_offline", "Offline")
        self.catalog_offline.setAccessibleName(offline)
        self.catalog_offline.setToolTip(
            offline
            + "\n"
            + tr_ui(
                _CTX,
                "input.catalog_offline.tooltip",
                "Use only data already downloaded; never connect to the profile service.",
            )
        )
        self.refresh_catalog_status()
        self._refresh_summary()

    def _camera(self) -> tuple[str, str] | None:
        report = self._state.inspection
        if report is None or not report.camera_make or not report.camera_model:
            return None
        return report.camera_make, report.camera_model

    def _set_catalog_icons(self) -> None:
        color = self.palette().buttonText().color().name()
        self.catalog_update.setIcon(lucide_icon("database", color=color))
        self.catalog_offline.setIcon(lucide_icon("database-x", color=color))

    def _reset_catalog_status(self) -> None:
        self._catalog_error = ""
        self.refresh_catalog_status()

    def refresh_catalog_status(self) -> None:
        """Show what is downloaded for the loaded camera, without connecting."""
        camera = self._camera()
        busy = self._catalog_worker is not None
        self.catalog_update.setEnabled(
            camera is not None and not busy and not self.catalog_offline.isChecked()
        )
        downloaded = False
        if camera is not None:
            try:
                downloaded = catalog_client.camera_status(*camera)["cached"]
            except catalog_client.CatalogUnavailable:
                pass
        action = (
            tr_ui(_CTX, "input.catalog_update", "Update")
            if downloaded
            else tr_ui(_CTX, "input.catalog_download", "Download")
        )
        self.catalog_update.setAccessibleName(action)
        self.catalog_update.setToolTip(action + "\n" + self._update_hint)
        self.sync_color_source()
        if camera is None:
            text = tr_ui(_CTX, "input.catalog_no_camera", "Load a RAW file first")
        elif busy:
            text = tr_ui(_CTX, "input.catalog_updating", "Updating camera data…")
        else:
            try:
                status = catalog_client.camera_status(*camera)
            except catalog_client.CatalogUnavailable as exc:
                status = {"downloaded_at": None}
                self._catalog_error = str(exc)
            text = (
                tr_ui(_CTX, "input.catalog_downloaded", "Downloaded on {date}").format(
                    date=status["downloaded_at"][:10]
                )
                if status["downloaded_at"]
                else tr_ui(_CTX, "input.catalog_missing", "Not downloaded yet")
            )
            if self._catalog_error:
                text += "\n" + tr_ui(
                    _CTX,
                    "input.catalog_failed",
                    "Update failed: {reason}. The downloaded copy is kept.",
                ).format(reason=self._catalog_error)
        self.catalog_status.setText(text)

    def _set_offline(self, offline: bool) -> None:
        catalog_client.set_offline(offline)
        self.refresh_catalog_status()

    def _update_catalog(self) -> None:
        camera = self._camera()
        if camera is None or self._catalog_worker is not None:
            return
        self._catalog_error = ""
        worker = FunctionWorker(
            catalog_client.update_camera,
            *camera,
            lens_id=self._state.params.lens_id or None,
            signals_parent=self,
        )
        raw_path = self._state.raw_path
        worker.signals.finished.connect(lambda _result: self._catalog_finished("", raw_path))
        worker.signals.error.connect(
            lambda message: self._catalog_finished(message.splitlines()[0], raw_path)
        )
        self._catalog_worker = worker
        self.refresh_catalog_status()
        self._submit_worker(worker)

    def sync_color_source(self) -> None:
        """Show the selected source and offer only those that can be used."""
        camera = self._camera()
        available = {
            "auto": True,
            "cal": has_cal(self._state.manifest_path),
            "dcp": self._state.profile_path is not None,
            "catalog": camera is not None and catalog_color_status(*camera)["available"],
        }
        selected = self._state.params.color_source
        with QSignalBlocker(self.color_source_combo):
            for index in range(self.color_source_combo.count()):
                source = self.color_source_combo.itemData(index)
                self.color_source_combo.model().item(index).setEnabled(
                    available[source] or source == selected
                )
            self.color_source_combo.setCurrentIndex(self.color_source_combo.findData(selected))

    def set_color_source(self, source: str) -> None:
        params = self._state.params
        if source == params.color_source:
            return
        params.color_source = source
        if any(
            value is not None
            for value in (
                self._state.chart_neutral,
                self._state.chart_tone_nodes,
                self._state.chart_exposure_gain,
            )
        ):
            self._state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "input.warn_chart_disabled",
                    "Chart adjustments disabled: they were measured with another color source.",
                )
            )
        self.color_source_changed.emit()
        self._revalidate_calibration()
        self._ensure_neutral()
        self._state.notify_params_changed(refresh_preview=False)

    def _ensure_neutral(self) -> None:
        if use_camera_wb_without_neutral(self._state):
            self.wb_changed.emit()
            self._state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "input.warn_wb_camera",
                    "White balance set to camera: the chosen source has no neutral of its own.",
                )
            )
            self._state.notify_params_changed(refresh_preview=False)

    def _catalog_finished(self, error: str, raw_path: Path | None) -> None:
        self._catalog_worker = None
        if raw_path != self._state.raw_path:
            self.refresh_catalog_status()
            return
        self._catalog_error = error
        self.refresh_catalog_status()
        if not error:
            self.catalog_updated.emit()

    def _browse_raw(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            tr_ui(_CTX, "input.dlg_select_raw", "Select RAW image"),
            "",
            f"RAW files ({' '.join(f'*{ext}' for ext in COMMON_RAW_EXTENSIONS)});;All files (*.*)",
        )
        if not path_str:
            return
        self.start_raw_path(Path(path_str))

    def start_raw_path(
        self, path: Path, *, render_preview: bool = True, origin: str = "gui"
    ) -> str | None:
        task_id = self._state.tasks.begin(
            tr_ui(_CTX, "input.task_inspecting_raw", "Inspecting RAW"), origin=origin
        )
        if task_id is None:
            self._state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "input.warn_task_busy",
                    "Another task is running; please wait until it finishes.",
                )
            )
            return None
        self.suppress_auto_preview = not render_preview
        self.task_started.emit(
            task_id, tr_ui(_CTX, "input.task_inspecting_raw_ellipsis", "Inspecting RAW...")
        )
        self._raw_revision += 1
        revision = self._raw_revision
        manifest_revision = self._manifest_revision
        self.raw_edit.setText(path.name)
        self._state.status_message.emit(
            tr_ui(_CTX, "input.status_inspecting", "Inspecting {filename}...").format(
                filename=path.name
            )
        )
        worker = FunctionWorker(inspect_raw_service, path, signals_parent=self)
        self._track_task(worker, task_id)
        worker.signals.finished.connect(
            lambda rep: (
                self._on_raw_inspected(
                    path, rep, keep_manifest=manifest_revision != self._manifest_revision
                )
                if revision == self._raw_revision
                else None
            )
        )
        worker.signals.error.connect(lambda message: self._raw_inspection_error(revision, message))
        self._submit_worker(worker)
        return task_id

    def _raw_inspection_error(self, revision: int, message: str) -> None:
        if revision == self._raw_revision:
            self.suppress_auto_preview = False
            self._state.error_occurred.emit(message)

    def _on_raw_inspected(
        self, path: Path, report: RawInspectionReport, *, keep_manifest: bool = False
    ) -> None:
        had_recipe = self._state.recipe_authorization is not None
        manual_manifest = self._state.manifest_path if keep_manifest else None
        discovery = discover_adjacent_cal(path) if not keep_manifest else None
        self._validation_revision += 1
        self._state.calibration = None
        self._state.manifest_path = None
        self._state.cal_discovery = discovery
        self._state.calibration_validation_pending = True
        self._state.set_raw_inspection(path, report)
        selected = manual_manifest or accept_discovered_cal(self._state, discovery)
        self._state.manifest_path = selected
        if self._state.profile_path is None:
            self.dcp_edit.clear()
        if discovery and discovery["status"] == "skipped":
            self._state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "input.warn_cal_skipped",
                    "{filename} was found beside the RAW and not loaded: a DCP is loaded. "
                    "Load that CAL to use it instead.",
                ).format(filename=Path(discovery["path"]).name)
            )
        self._state.calibration_updated.emit(None)
        self.manifest_edit.setText(str(selected) if selected else "")
        self.manifest_edit.setToolTip(str(selected) if selected else "")
        self.calibration_source_changed.emit()
        if discovery and discovery["status"] == "error":
            self._state.warning_occurred.emit(
                tr_ui(_CTX, "input.warn_cal_search", "Could not search for CAL: {error}").format(
                    error=discovery["error"]
                )
            )
        if had_recipe:
            self.dcp_edit.clear()
            self.recipe_discarded.emit()
        self._refresh_summary()
        self._revalidate_calibration()
        self.raw_selected.emit(path)
        if not self._state.has_color_inputs():
            self.suppress_auto_preview = False

    def _browse_manifest(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            tr_ui(_CTX, "input.dlg_select_cal", "Select CAL manifest"),
            "",
            tr_ui(_CTX, "input.filter_cal", "CAL manifest (*.cal);;All files (*.*)"),
        )
        if not path_str:
            return
        path = Path(path_str)
        self._manifest_revision += 1
        self._state.cal_discovery = None
        self._state.recipe_authorization = None
        outcome = add_manifest(self._state, path)
        self.manifest_edit.setText(str(path))
        self.manifest_edit.setToolTip(str(path))
        self._state.status_message.emit(
            tr_ui(_CTX, "input.status_cal_selected", "CAL selected: {filename}").format(
                filename=path.name
            )
        )
        if outcome == "replaced":
            self.dcp_edit.clear()
            self._state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "input.warn_dcp_removed",
                    "DCP removed: a session uses a CAL or a DCP, and the CAL was loaded.",
                )
            )
        self.calibration_source_changed.emit()
        self._revalidate_calibration()

    def _browse_dcp(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            tr_ui(_CTX, "input.dlg_select_dcp", "Select DCP profile"),
            "",
            "DCP profiles (*.dcp);;All files (*.*)",
        )
        if not path_str:
            return
        path = Path(path_str)
        outcome = add_profile(self._state, path)
        if outcome == "included":
            self._state.status_message.emit(
                tr_ui(
                    _CTX,
                    "input.status_dcp_included",
                    "{filename} is not loaded: the CAL already carries this profile.",
                ).format(filename=path.name)
            )
            return
        self._state.recipe_authorization = None
        self.dcp_edit.setText(path.name)
        self._state.status_message.emit(
            tr_ui(_CTX, "input.status_dcp_selected", "DCP selected: {filename}").format(
                filename=path.name
            )
        )
        if outcome == "replaced":
            self.manifest_edit.clear()
            self.manifest_edit.setToolTip("")
            self._state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "input.warn_cal_removed",
                    "CAL removed: a session uses a CAL or a DCP, and the DCP was loaded. "
                    "Its lens and noise data go with it.",
                )
            )
        self.calibration_source_changed.emit()
        self._revalidate_calibration()

    def _on_mode_changed(self) -> None:
        mode = self.mode_combo.currentData()
        previous_source = self._state.engine_color_source()
        self._state.params.mode = mode
        # Without files, the mode decides whether the downloaded database color is used.
        changes_source = previous_source != self._state.engine_color_source()
        if self._state.calibration is not None and not changes_source:
            self._state.calibration = self._state.calibration.model_copy(update={"mode": mode})
            self._state.calibration_updated.emit(self._state.calibration)
            self._refresh_summary()
        elif changes_source or self._state.has_color_inputs():
            self._revalidate_calibration()
        self._state.notify_params_changed(refresh_preview=False)

    def _revalidate_calibration(self) -> str | None:
        self._validation_revision += 1
        revision = self._validation_revision
        self._state.calibration_validation_pending = True
        if self._state.cal_discovery and self._state.cal_discovery.get("status") == "found":
            self._state.cal_discovery.update(validation="pending", error=None)
        if self._state.calibration is not None:
            self._state.set_calibration(None)
        self._refresh_summary()
        self._ensure_neutral()
        if not self._state.has_color_inputs():
            self._state.calibration_validation_pending = False
            self._state.preview_requested.emit()
            return
        task_id = self._state.tasks.begin(
            tr_ui(_CTX, "input.task_validating_cal", "Validating calibration")
        )
        if task_id is None:
            self._state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "input.warn_task_busy",
                    "Another task is running; please wait until it finishes.",
                )
            )
            return
        self.task_started.emit(
            task_id,
            tr_ui(_CTX, "input.task_validating_cal_ellipsis", "Validating calibration..."),
        )
        worker = FunctionWorker(
            validate_calibration_service,
            manifest_path=self._state.manifest_path,
            profile_path=self._state.profile_path,
            raw_path=self._state.raw_path,
            mode=self._state.params.mode,
            color_source=self._state.engine_color_source(),
            recipe_authorization=self._state.recipe_authorization,
            signals_parent=self,
        )
        self._track_task(worker, task_id)
        worker.signals.finished.connect(
            lambda result: (
                self._on_calibration_validated(result)
                if revision == self._validation_revision
                else None
            )
        )
        worker.signals.error.connect(
            lambda message: (
                self._on_validation_error(message)
                if revision == self._validation_revision
                else None
            )
        )
        self._submit_worker(worker)
        return task_id

    def _submit_worker(self, worker: FunctionWorker) -> None:
        try:
            self._pool.start(worker)
        except Exception as exc:
            worker.signals.error.emit(str(exc))

    def _track_task(self, worker: FunctionWorker, task_id: str) -> None:
        def finish(error: str | None) -> None:
            self._state.tasks.finish(
                task_id,
                status="cancelled" if worker.cancelled else None,
                error=error,
            )
            self.task_finished.emit(task_id, error)

        worker.signals.finished.connect(lambda _result: finish(None))
        worker.signals.error.connect(lambda message: finish(message.splitlines()[0]))

    def _on_calibration_validated(self, resolution: CalibrationResolution) -> None:
        if resolution.mode == "strict" and resolution.binding_status == "incompatible":
            self._on_validation_error(
                tr_ui(
                    _CTX,
                    "input.err_incompatible_strict",
                    "Calibration incompatible with camera in Calibrated (scientific) mode",
                )
            )
            return
        self._state.calibration_validation_pending = False
        if self._state.cal_discovery and self._state.cal_discovery["status"] == "found":
            self._state.cal_discovery.update(validation="validated", error=None)
        self._state.set_calibration(resolution)
        self.suppress_auto_preview = False
        self._refresh_summary()

    def _on_validation_error(self, message: str) -> None:
        self.suppress_auto_preview = False
        self._state.calibration_validation_pending = True
        if self._state.cal_discovery and self._state.cal_discovery["status"] == "found":
            self._state.cal_discovery.update(validation="error", error=message.splitlines()[0])
        self._refresh_summary()
        self._state.error_occurred.emit(message)

    def _refresh_summary(self) -> None:
        self.sync_color_source()  # the loaded files may have changed
        parts: list[str] = []
        insp = self._state.inspection
        if insp is not None:
            w, h = insp.geometry.visible_size
            parts.append(f"CFA: {insp.cfa_pattern_string or insp.layout.value} | {w}×{h}")
            capture = insp.capture
            unknown_lbl = tr_ui(_CTX, "input.msg_unknown", "unknown")
            parts.append(
                tr_ui(
                    _CTX,
                    "input.summary_capture_meta",
                    "ISO: {iso} | Time: {time} | f/: {fnum}",
                ).format(
                    iso=capture.iso or unknown_lbl,
                    time=_format_exposure_time(capture.exposure_time_s),
                    fnum=capture.aperture_f_number or unknown_lbl,
                )
            )
        cal = self._state.calibration
        if cal is not None:
            source = {
                "manifest": "CAL",
                "dcp_only": "DCP",
                "catalog": tr_ui(_CTX, "input.color_source.opt_catalog", "Camera database"),
            }.get(cal.profile_source, cal.profile_source)
            binding_map = {
                "conditional": tr_ui(
                    _CTX, "input.binding_conditional", "matching model (conditional)"
                ),
                "incompatible": tr_ui(_CTX, "input.binding_incompatible", "incompatible model"),
                "unverified": tr_ui(_CTX, "input.binding_unverified", "unverified model"),
                "compatible": tr_ui(_CTX, "input.binding_compatible", "compatible"),
                "not_applicable": tr_ui(_CTX, "input.binding_not_applicable", "not applicable"),
            }
            binding = binding_map.get(cal.binding_status, cal.binding_status)
            parts.append(
                tr_ui(_CTX, "input.summary_profile", "Active color: {source} · {binding}").format(
                    source=source, binding=binding
                )
            )
            checks = {check.id: check for check in cal.checks}
            identity = checks.get("source_capture_sha256")
            if identity is not None:
                id_map = {
                    "compatible": tr_ui(
                        _CTX, "input.sha_compatible", "CAL from this capture (SHA-256)"
                    ),
                    "incompatible": tr_ui(
                        _CTX, "input.sha_incompatible", "CAL from another capture (SHA-256)"
                    ),
                    "unverified": tr_ui(_CTX, "input.sha_unverified", "Source capture unverified"),
                }
                parts.append(id_map[identity.status])
            metadata = [check for check in cal.checks if check.id.startswith("capture_metadata.")]
            if metadata:
                counts = {
                    status: sum(c.status == status for c in metadata)
                    for status in ("compatible", "incompatible", "unverified")
                }
                parts.append(
                    tr_ui(
                        _CTX,
                        "input.summary_metadata_counts",
                        "Metadata: {ok} match · {diff} differ · {unv} unverified",
                    ).format(
                        ok=counts["compatible"],
                        diff=counts["incompatible"],
                        unv=counts["unverified"],
                    )
                )
            elif "capture_metadata" in checks:
                parts.append(
                    tr_ui(_CTX, "input.summary_metadata_unverified", "Metadata: unverified")
                )
        elif self._state.has_color_inputs() or self._state.params.color_source != "auto":
            discovery = self._state.cal_discovery
            parts.append(
                tr_ui(_CTX, "input.summary_cal_error", "Calibration: validation error")
                if discovery and discovery.get("validation") == "error"
                else tr_ui(
                    _CTX,
                    "input.summary_cal_pending",
                    "Calibration: pending validation or unavailable",
                )
            )
        self.info_label.setText(
            "\n".join(parts)
            if parts
            else tr_ui(_CTX, "input.info_label", "No RAW or profile loaded.")
        )
