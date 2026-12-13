"""Accordion section: RAW input, JSON/DCP calibration profile, and execution mode."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThreadPool, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from scientific_raw.calibration import CalibrationResolution
from scientific_raw.decoders import RawInspectionReport
from scientific_raw.gui.resources.icons import lucide_icon
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.workflows import inspect_raw_service, validate_calibration_service


class InputCalibrationSection(QWidget):
    """Load RAW capture, JSON manifest and/or DCP profile, and choose execution mode."""

    raw_selected = Signal(Path)
    calibration_source_changed = Signal()
    recipe_discarded = Signal()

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

        self.raw_edit = QLineEdit()
        self.raw_edit.setReadOnly(True)
        self.raw_edit.setPlaceholderText("Seleccionar archivo RAW...")
        self.raw_btn = QPushButton()
        self.raw_btn.setIcon(lucide_icon("folder-open", size=14))
        self.raw_btn.setToolTip("Cargar imagen RAW")
        raw_row = QHBoxLayout()
        raw_row.setSpacing(4)
        raw_row.addWidget(self.raw_edit, 1)
        raw_row.addWidget(self.raw_btn)
        layout.addRow("RAW:", raw_row)

        self.manifest_edit = QLineEdit()
        self.manifest_edit.setReadOnly(True)
        self.manifest_edit.setPlaceholderText("Manifiesto CAL (*.cal)...")
        self.manifest_btn = QPushButton()
        self.manifest_btn.setIcon(lucide_icon("file-json", size=14))
        self.manifest_btn.setToolTip("Cargar manifiesto CAL")
        manifest_row = QHBoxLayout()
        manifest_row.setSpacing(4)
        manifest_row.addWidget(self.manifest_edit, 1)
        manifest_row.addWidget(self.manifest_btn)
        layout.addRow("CAL:", manifest_row)

        self.dcp_edit = QLineEdit()
        self.dcp_edit.setReadOnly(True)
        self.dcp_edit.setPlaceholderText("Perfil DCP opcional (*.dcp)...")
        self.dcp_btn = QPushButton()
        self.dcp_btn.setIcon(lucide_icon("folder-open", size=14))
        self.dcp_btn.setToolTip("Cargar perfil DCP")
        dcp_row = QHBoxLayout()
        dcp_row.setSpacing(4)
        dcp_row.addWidget(self.dcp_edit, 1)
        dcp_row.addWidget(self.dcp_btn)
        layout.addRow("DCP:", dcp_row)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("strict (científico)", "strict")
        self.mode_combo.addItem("calibrated", "standard")
        layout.addRow("Modo:", self.mode_combo)

        self.info_label = QLabel("Sin RAW ni perfil cargado.")
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.info_label)

        self.raw_btn.clicked.connect(self._browse_raw)
        self.manifest_btn.clicked.connect(self._browse_manifest)
        self.dcp_btn.clicked.connect(self._browse_dcp)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)

    def _browse_raw(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar imagen RAW",
            "",
            "RAW files (*.dng *.nef *.cr2 *.cr3 *.arw *.raf *.orf *.rw2);;All files (*.*)",
        )
        if not path_str:
            return
        path = Path(path_str)
        self.raw_edit.setText(path.name)
        self._state.status_message.emit(f"Inspeccionando {path.name}...")
        worker = FunctionWorker(inspect_raw_service, path, signals_parent=self)
        worker.signals.finished.connect(lambda rep: self._on_raw_inspected(path, rep))
        worker.signals.error.connect(self._state.error_occurred.emit)
        self._pool.start(worker)

    def _on_raw_inspected(self, path: Path, report: RawInspectionReport) -> None:
        had_recipe = self._state.recipe_authorization is not None
        self._state.set_raw_inspection(path, report)
        if had_recipe:
            self.manifest_edit.clear()
            self.dcp_edit.clear()
            self.recipe_discarded.emit()
        self._refresh_summary()
        self._revalidate_calibration()
        self.raw_selected.emit(path)

    def _browse_manifest(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar manifiesto CAL",
            "",
            "Manifiesto CAL (*.cal);;Todos los archivos (*.*)",
        )
        if not path_str:
            return
        path = Path(path_str)
        self._state.recipe_authorization = None
        self._state.manifest_path = path
        self.manifest_edit.setText(path.name)
        self._state.status_message.emit(f"CAL seleccionado: {path.name}")
        self.calibration_source_changed.emit()
        self._revalidate_calibration()

    def _browse_dcp(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar perfil DCP",
            "",
            "DCP profiles (*.dcp);;All files (*.*)",
        )
        if not path_str:
            return
        path = Path(path_str)
        self._state.recipe_authorization = None
        self._state.profile_path = path
        self.dcp_edit.setText(path.name)
        self._state.status_message.emit(f"DCP seleccionado: {path.name}")
        self.calibration_source_changed.emit()
        self._revalidate_calibration()

    def _on_mode_changed(self) -> None:
        mode = self.mode_combo.currentData()
        self._state.params.mode = mode
        if self._state.calibration is not None:
            self._state.calibration = self._state.calibration.model_copy(update={"mode": mode})
            self._state.calibration_updated.emit(self._state.calibration)
            self._refresh_summary()
        elif self._state.manifest_path is not None or self._state.profile_path is not None:
            self._revalidate_calibration()
        self._state.notify_params_changed(refresh_preview=False)

    def _revalidate_calibration(self) -> None:
        if self._state.manifest_path is None and self._state.profile_path is None:
            self._state.set_calibration(None)
            self._refresh_summary()
            return
        worker = FunctionWorker(
            validate_calibration_service,
            manifest_path=self._state.manifest_path,
            profile_path=self._state.profile_path,
            raw_path=self._state.raw_path,
            mode=self._state.params.mode,
            signals_parent=self,
        )
        worker.signals.finished.connect(self._on_calibration_validated)
        worker.signals.error.connect(self._state.error_occurred.emit)
        self._pool.start(worker)

    def _on_calibration_validated(self, resolution: CalibrationResolution) -> None:
        self._state.set_calibration(resolution)
        self._refresh_summary()

    def _refresh_summary(self) -> None:
        parts: list[str] = []
        insp = self._state.inspection
        if insp is not None:
            w, h = insp.geometry.visible_size
            parts.append(
                f"CFA: {insp.cfa_pattern_string or insp.layout.value} | {w}×{h}"
            )
            capture = insp.capture
            parts.append(f"ISO: {capture.iso or 'desconocido'} | "
                         f"Tiempo (s): {capture.exposure_time_s or 'desconocido'} | "
                         f"f/: {capture.aperture_f_number or 'desconocido'}")
        cal = self._state.calibration
        if cal is not None:
            parts.append(f"Perfil: {cal.profile_source} ({cal.binding_status})")
        self.info_label.setText("\n".join(parts) if parts else "Sin RAW ni perfil cargado.")
