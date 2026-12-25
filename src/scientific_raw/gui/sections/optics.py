"""Accordion section: Optical corrections (lateral chromatic aberration)."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRegularExpression, QSortFilterProxyModel, Qt, QThreadPool, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QFormLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from scientific_raw.gui.sections.fine_tuning import _FINE_TUNING_BUTTON_STYLE
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.optics.cal_lens import CAL_LENS_ID, lens_block_of_file, lens_name
from scientific_raw.optics.lens_catalog import list_lenses

_CTX = "OpticsSection"


class _WrappedLabel(QLabel):
    """A word-wrapped label that keeps the height its text needs inside the accordion."""

    def setText(self, text: str) -> None:
        super().setText(text)
        self._fit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        self.setMinimumHeight(max(0, self.heightForWidth(self.width())) if self.text() else 0)


class OpticsSection(QWidget):
    """Controls for optics.lca_* and the catalogue lens correction."""

    catalog_read = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.lca_check = bind_ui_id(QPushButton(), "optics.lca_check")
        self.lca_check.setCheckable(True)
        self.lca_check.setStyleSheet(_FINE_TUNING_BUTTON_STYLE)
        layout.addRow(self.lca_check)

        self.lens_load = bind_ui_id(QPushButton(), "optics.lens_load")
        layout.addRow(self.lens_load)
        self.lens_combo = bind_ui_id(QComboBox(), "optics.lens_combo")
        self.lens_combo.setEditable(True)
        self.lens_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.lens_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.lens_combo.setMinimumContentsLength(18)
        # The selector is also the search box: every typed word must appear in the name.
        self._filter = QSortFilterProxyModel(self)
        self._filter.setSourceModel(self.lens_combo.model())
        completer = QCompleter(self._filter, self)
        completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        completer.setMaxVisibleItems(15)
        self.lens_combo.setCompleter(None)
        self.lens_combo.lineEdit().setCompleter(completer)
        self.lens_combo.lineEdit().textEdited.connect(self._search)
        self.lens_combo.lineEdit().editingFinished.connect(self._restore_text)
        completer.activated[str].connect(self._pick)
        self.lens_focal = bind_ui_id(QCheckBox(), "optics.lens_focal")
        self.lens_focal.setChecked(True)
        layout.addRow(self.lens_combo)
        layout.addRow(self.lens_focal)
        self._lenses: list = []
        self.lens_distortion = bind_ui_id(QCheckBox(), "optics.lens_distortion")
        self.lens_tca = bind_ui_id(QCheckBox(), "optics.lens_tca")
        self.lens_vignetting = bind_ui_id(QCheckBox(), "optics.lens_vignetting")
        self.lens_enabled = bind_ui_id(QCheckBox(), "optics.lens_enabled")
        for check in (self.lens_enabled, self.lens_distortion, self.lens_tca, self.lens_vignetting):
            layout.addRow(check)
        self.lens_status = bind_ui_id(_WrappedLabel(), "optics.lens_status")
        self.lens_status.setWordWrap(True)
        layout.addRow(self.lens_status)
        self._lens_worker: FunctionWorker | None = None

        self.retranslate_ui()
        self.sync_lens_from_state()
        self.lens_load.clicked.connect(self._load_lenses)
        self.lens_combo.currentIndexChanged.connect(lambda: self._sync_lens(refresh=True))
        for check in (self.lens_distortion, self.lens_tca, self.lens_vignetting, self.lens_enabled):
            check.toggled.connect(lambda: self._sync_lens(refresh=True))
        self.lens_focal.toggled.connect(lambda: self._fill_combo())
        self._state.raw_loaded.connect(lambda _report: self._capture_changed())
        self._state.calibration_updated.connect(lambda _resolution: self._cal_changed())
        self.lca_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=True))

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def _focal_text(self) -> str:
        report = self._state.inspection
        focal = report.capture.focal_length_mm if report is not None else None
        return tr_ui(_CTX, "optics.lens_focal", "Only lenses for {focal} mm").format(
            focal=f"{focal:g}" if focal else "—")

    def retranslate_ui(self) -> None:
        self.lens_focal.setText(self._focal_text())
        self.lens_load.setText(tr_ui(_CTX, "optics.lens_load", "Load catalogue lenses"))
        self.lens_load.setToolTip(tr_ui(
            _CTX, "optics.lens_load.tooltip",
            "Asks the camera profile service; only the camera make and model are sent."))
        self.lens_combo.setToolTip(tr_ui(
            _CTX, "optics.lens_combo.tooltip", "Choose your lens; type part of its name to search."))
        self.lens_distortion.setText(tr_ui(_CTX, "optics.lens.distortion", "Distortion"))
        self.lens_tca.setText(tr_ui(_CTX, "optics.lens.tca", "Chromatic aberration"))
        self.lens_vignetting.setText(tr_ui(_CTX, "optics.lens.vignetting", "Vignetting"))
        self.lens_enabled.setText(tr_ui(_CTX, "optics.lens_enabled", "Apply lens correction"))
        self.lens_enabled.setToolTip(tr_ui(
            _CTX, "optics.lens_enabled.tooltip",
            "Turn off to compare with the captured image. Nothing is applied until a lens is chosen. "
            "While a chart is placed the preview keeps the captured geometry."))
        self.lca_check.setText(
            tr_ui(_CTX, "optics.lca_check", "Automatic LCA correction")
        )
        self.lca_check.setToolTip(
            tr_ui(
                _CTX,
                "optics.lca_check.tooltip",
                "Available with bilinear or Malvar demosaicing; diagnostics in the LCA tab.",
            )
        )

    def _capture_changed(self) -> None:
        if not self._state.params.lens_id:
            self._lenses = []
            self._set_status("")
            self._fill_combo()
        self.sync_lens_from_state()

    def _cal_entry(self) -> str:
        """Name of the CAL lens in the selector; empty when the loaded CAL has none."""
        block = lens_block_of_file(self._state.manifest_path)
        if block is None:
            return ""
        return tr_ui(_CTX, "optics.lens.from_cal", "From the CAL: {lens}").format(lens=lens_name(block))

    def _cal_changed(self) -> None:
        self._fill_combo()
        self.sync_lens_from_state()

    def sync_lens_from_state(self) -> None:
        p = self._state.params
        for check, value in ((self.lens_distortion, p.lens_distortion), (self.lens_tca, p.lens_tca),
                             (self.lens_vignetting, p.lens_vignetting), (self.lens_enabled, p.lens_enabled)):
            check.blockSignals(True)
            check.setChecked(value)
            check.blockSignals(False)
        self.lens_combo.blockSignals(True)
        index = self.lens_combo.findData(p.lens_id)
        if p.lens_id and index < 0:
            label = ""
            if p.lens_id == CAL_LENS_ID:
                label = self._cal_entry() or tr_ui(_CTX, "optics.lens.cal_missing", "From the CAL (it has no lens)")
            self.lens_combo.addItem(label or p.lens_id, p.lens_id)
            index = self.lens_combo.count() - 1
        self.lens_combo.setCurrentIndex(index)
        self.lens_combo.blockSignals(False)
        self._update_controls()

    def _update_controls(self) -> None:
        for check in (self.lens_distortion, self.lens_tca, self.lens_vignetting):
            check.setEnabled(self.lens_enabled.isChecked())
        if self._lenses:
            hint = tr_ui(_CTX, "optics.lens.search_hint", "{count} lenses loaded — type to search").format(
                count=self.lens_combo.count() - bool(self._cal_entry()))
        else:
            hint = tr_ui(_CTX, "optics.lens.not_loaded", "Load the catalogue first")
        self.lens_combo.lineEdit().setPlaceholderText(hint)

    def _fill_combo(self) -> None:
        chosen = self._state.params.lens_id
        shown = [lens for lens in self._lenses
                 if lens["id"] == chosen or not self.lens_focal.isChecked() or lens["covers_focal"]]
        self.lens_combo.blockSignals(True)
        self.lens_combo.clear()
        entry = self._cal_entry()
        if entry:
            self.lens_combo.addItem(entry, CAL_LENS_ID)
        for lens in shown:
            self.lens_combo.addItem(lens["name"], lens["id"])
        # Nothing is preselected: several lenses share the same EXIF name.
        self.lens_combo.setCurrentIndex(self.lens_combo.findData(chosen) if chosen else -1)
        self.lens_combo.blockSignals(False)
        self._update_controls()

    def _search(self, text: str) -> None:
        pattern = "".join(f"(?=.*{QRegularExpression.escape(word)})" for word in text.split())
        self._filter.setFilterRegularExpression(QRegularExpression(
            "^" + pattern, QRegularExpression.PatternOption.CaseInsensitiveOption))
        completer = self.lens_combo.lineEdit().completer()
        completer.complete()

    def _pick(self, name: str) -> None:
        index = self.lens_combo.findText(name, Qt.MatchFlag.MatchExactly)
        if index >= 0:
            self.lens_combo.setCurrentIndex(index)

    def _restore_text(self) -> None:
        """The box must never show a half-typed name that is not the applied lens."""
        index = self.lens_combo.currentIndex()
        self.lens_combo.setEditText(self.lens_combo.itemText(index) if index >= 0 else "")

    def _set_status(self, text: str, *, warning: bool = False) -> None:
        self.lens_status.setStyleSheet("color: #d9a441; font-weight: bold;" if warning else "")
        self.lens_status.setText(text)

    def _sync_lens(self, *, refresh: bool) -> None:
        p = self._state.params
        p.lens_id = self.lens_combo.currentData() or ""
        p.lens_distortion = self.lens_distortion.isChecked()
        p.lens_tca = self.lens_tca.isChecked()
        p.lens_vignetting = self.lens_vignetting.isChecked()
        p.lens_enabled = self.lens_enabled.isChecked()
        self._update_controls()
        if not p.lens_enabled or not p.lens_id:
            self._set_status("")
        self._state.notify_params_changed(refresh_preview=refresh)

    def _load_lenses(self) -> None:
        report = self._state.inspection
        if report is None or not report.camera_make or not report.camera_model:
            self.lens_status.setText(tr_ui(_CTX, "optics.lens.need_raw", "Load a RAW file first"))
            return
        self.lens_load.setEnabled(False)
        self.lens_status.setText(tr_ui(_CTX, "optics.lens.loading", "Loading lenses…"))
        worker = FunctionWorker(list_lenses, report.camera_make, report.camera_model,
                                exif_lens=report.capture.lens_model,
                                focal_mm=report.capture.focal_length_mm, signals_parent=self)
        worker.signals.finished.connect(lambda lenses: self._lenses_ready(report, lenses))
        worker.signals.error.connect(self._lenses_failed)
        self._lens_worker = worker
        QThreadPool.globalInstance().start(worker)

    def reload_if_loaded(self) -> None:
        """Read the lens list again after the camera data was updated."""
        if self._lenses:
            self._load_lenses()

    def _lenses_ready(self, report: object, lenses: list) -> None:
        self.lens_load.setEnabled(True)
        self.catalog_read.emit()
        if self._state.inspection is not report:
            return
        self._lenses = lenses
        self.lens_focal.setText(self._focal_text())
        self._fill_combo()
        self._set_status(tr_ui(
            _CTX, "optics.lens.loaded", "{count} lenses; {matches} match the EXIF name “{exif}”").format(
                count=self.lens_combo.count() - bool(self._cal_entry()),
                matches=sum(1 for item in lenses if item["matches_exif"] and item["covers_focal"]),
                exif=report.capture.lens_model or "—"))

    def _lenses_failed(self, message: str) -> None:
        self.lens_load.setEnabled(True)
        self._set_status(message.splitlines()[0], warning=True)

    def show_lens_diagnostics(self, diagnostics: dict | None) -> None:
        if diagnostics is None:
            return
        if "error" in diagnostics:
            self._set_status(tr_ui(_CTX, "optics.lens.not_corrected", "Image NOT corrected. {detail}").format(
                detail=diagnostics["error"]), warning=True)
            return
        names = {"distortion": tr_ui(_CTX, "optics.lens.distortion", "Distortion"),
                 "chromatic": tr_ui(_CTX, "optics.lens.tca", "Chromatic aberration"),
                 "vignetting": tr_ui(_CTX, "optics.lens.vignetting", "Vignetting")}
        profiles = {True: tr_ui(_CTX, "optics.lens.cal_profile", "Measured lens from the CAL"),
                    False: tr_ui(_CTX, "optics.lens.database_profile", "Camera database profile")}
        lines = [f"{names[name]}: {profiles[part.get('source') == 'user']}" + (f" ({', '.join(part['notes'])})" if part["notes"] else "")
                 for name, part in diagnostics["applied"].items()]
        lines += [f"{names[name]}: {reason}" for name, reason in diagnostics["unavailable"].items()]
        lines += diagnostics.get("warnings", [])
        effect = diagnostics.get("effect")
        if effect:
            lines.append(tr_ui(
                _CTX, "optics.lens.effect",
                "Full frame: moves up to {shift} px, brightens up to {gain} %").format(
                    shift=f"{effect['max_shift_px']:.1f}", gain=f"{effect['max_gain_percent']:.1f}"))
        self._set_status("\n".join(lines))

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.lca_enabled = self.lca_check.isChecked()
        self._state.notify_params_changed(refresh_preview=refresh_preview)
