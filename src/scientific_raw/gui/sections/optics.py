"""Accordion section: Optical corrections (lateral chromatic aberration)."""

from __future__ import annotations

from PySide6.QtCore import (
    QEvent,
    QObject,
    QRegularExpression,
    QSignalBlocker,
    QSortFilterProxyModel,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStyle,
    QTabWidget,
    QWidget,
)

from scientific_raw.gui.resources.icons import lucide_icon
from scientific_raw.gui.sections.fine_tuning import FineTuningControls
from scientific_raw.gui.sections.lca_controls import LcaControls
from scientific_raw.gui.sections.lens_manual_controls import LensManualControls
from scientific_raw.gui.state import (
    GuiSessionState,
    lens_options_from_parameters,
)
from scientific_raw.gui.widgets.wrapped_label import WrappedLabel
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.optics.cal_lens import CAL_LENS_ID
from scientific_raw.optics.lens_catalog import list_lenses
from scientific_raw.optics.selection import (
    carries,
    distortion_source_parameters,
    lens_offers,
    optics_selection,
    set_optics_apply,
)
from scientific_raw.optics.source_status import lens_source_status
from scientific_raw.provenance.develop_recipe import recipe_catalog_snapshot

_CTX = "OpticsSection"


class OpticsSection(QWidget):
    """Controls for optics.lca_* and the catalogue lens correction."""

    catalog_read = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Common to both tabs: the lens of the camera profile database.
        self.lens_load = bind_ui_id(QPushButton(), "optics.lens_load")  # icon beside the selector
        self.lens_load.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._set_load_icon()
        self.lens_combo = bind_ui_id(QComboBox(), "optics.lens_combo")
        self.lens_combo.setEditable(True)
        self.lens_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.lens_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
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
        lens_row = QHBoxLayout()
        lens_row.setSpacing(4)
        lens_row.addWidget(self.lens_combo, 1)
        lens_row.addWidget(self.lens_load)
        layout.addRow(lens_row)
        layout.addRow(self.lens_focal)
        self._lenses: list = []
        self.source_status = bind_ui_id(WrappedLabel(), "optics.source_status")
        self.source_status.setWordWrap(True)
        # A reason code with no spaces must not widen the sidebar.
        self.source_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.source_status.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.source_status)

        self.tabs = bind_ui_id(QTabWidget(), "optics.tabs")
        self.lca = LcaControls(state)
        self.lca_mode = self.lca.mode
        self.tabs.addTab(self.lca, "")

        distortion = QWidget()
        page = QFormLayout(distortion)
        page.setContentsMargins(4, 6, 4, 4)
        page.setSpacing(6)
        self.distortion_source = bind_ui_id(QComboBox(), "optics.distortion_source")
        self.distortion_source.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for mode in ("off", "profile", "cal", "manual"):
            self.distortion_source.addItem("", mode)
        self.distortion_source_lbl = QLabel()
        page.addRow(self.distortion_source_lbl, self.distortion_source)
        self.lens_distortion = bind_ui_id(QCheckBox(), "optics.lens_distortion")
        self.lens_vignetting = bind_ui_id(QCheckBox(), "optics.lens_vignetting")
        checks = QHBoxLayout()
        checks.addWidget(self.lens_distortion)
        checks.addWidget(self.lens_vignetting)
        checks.addStretch(1)
        page.addRow(checks)
        self.lens_manual = LensManualControls(state)
        page.addRow(self.lens_manual)
        self.distortion_actions = FineTuningControls(
            estimate_label="",
            apply_label="",
            applied_label="",
            estimate_tooltip="",
            apply_tooltip="",
        )
        self.distortion_action = bind_ui_id(
            self.distortion_actions.action_button, "optics.distortion_apply"
        )
        self.distortion_reset = bind_ui_id(
            self.distortion_actions.reset_button, "optics.distortion_reset"
        )
        page.addRow(self.distortion_actions)
        self.tabs.addTab(distortion, "")
        layout.addRow(self.tabs)

        # Both tabs at a glance: the button of the hidden one is out of sight.
        self.summary = bind_ui_id(WrappedLabel(), "optics.summary")
        self.summary.setWordWrap(True)
        self.summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addRow(self.summary)
        self.lens_status = bind_ui_id(WrappedLabel(), "optics.lens_status")
        self.lens_status.setWordWrap(True)
        layout.addRow(self.lens_status)
        self._lens_worker: FunctionWorker | None = None
        self._showing_diagnostics = False
        self._sources: dict = {}
        self._profile_offers = {"distortion": False, "cal": False}

        self.retranslate_ui()
        self.sync_lens_from_state()
        for index in range(self.tabs.count()):
            self.tabs.widget(index).installEventFilter(self)  # a text appeared or grew
        self.tabs.currentChanged.connect(lambda: self._fit_tabs())
        self.lens_load.clicked.connect(self._load_lenses)
        self.lens_combo.currentIndexChanged.connect(lambda: self._lens_chosen())
        self.distortion_source.currentIndexChanged.connect(lambda: self._distortion_chosen())
        for check in (self.lens_distortion, self.lens_vignetting):
            check.toggled.connect(lambda: self._sync_lens(refresh=True))
        self.distortion_actions.apply_toggled.connect(self._apply_distortion)
        self.distortion_actions.reset_requested.connect(self._reset_distortion)
        self.lens_focal.toggled.connect(lambda: self._fill_combo())
        self.lca.changed.connect(self._selection_changed)
        self._state.params_changed.connect(self._refresh_summary)
        self._state.raw_loaded.connect(lambda _report: self._capture_changed())
        self._state.calibration_updated.connect(lambda _resolution: self._cal_changed())
        self._fit_tabs()

    def _fit_tabs(self) -> None:
        """The tabs take the height of the one shown, not of the taller one."""
        for index in range(self.tabs.count()):
            policy = (
                QSizePolicy.Policy.Preferred
                if index == self.tabs.currentIndex()
                else QSizePolicy.Policy.Ignored
            )
            page = self.tabs.widget(index)
            page.setSizePolicy(QSizePolicy.Policy.Preferred, policy)
        self._reserve_tabs_height()
        self.tabs.updateGeometry()

    def _reserve_tabs_height(self) -> None:
        """Keep room for the source, three lines of text and the buttons, even while empty.

        The texts below the tabs would otherwise squeeze them and cut the buttons. A page that
        needs more (the manual values) still grows.
        """
        page = self.tabs.currentWidget()
        if page is None:
            return
        margins = page.layout().contentsMargins()
        reserved = (
            margins.top()
            + margins.bottom()
            + self.lca.mode.sizeHint().height()
            + 3 * self.fontMetrics().lineSpacing()
            + self.lca.actions.sizeHint().height()
            + 2 * page.layout().verticalSpacing()
        )
        # What the tab widget adds around its page: the tab bar and the frame.
        frame = self.tabs.style().pixelMetric(QStyle.PixelMetric.PM_DefaultFrameWidth, None, self)
        chrome = self.tabs.tabBar().sizeHint().height() + 2 * frame
        self.tabs.setMinimumHeight(chrome + max(reserved, page.minimumSizeHint().height()))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.LayoutRequest and watched is self.tabs.currentWidget():
            self._reserve_tabs_height()
        return super().eventFilter(watched, event)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        elif event.type() == QEvent.Type.PaletteChange:
            self._set_load_icon()
        super().changeEvent(event)

    def _set_load_icon(self) -> None:
        self.lens_load.setIcon(
            lucide_icon("database", color=self.palette().buttonText().color().name())
        )

    def _focal_text(self) -> str:
        report = self._state.inspection
        focal = report.capture.focal_length_mm if report is not None else None
        return tr_ui(_CTX, "optics.lens_focal", "Only lenses for {focal} mm").format(
            focal=f"{focal:g}" if focal else "—"
        )

    def retranslate_ui(self) -> None:
        self._set_tab_titles()
        self.distortion_actions.set_texts(
            estimate_label=tr_ui(_CTX, "optics.distortion_apply.apply", "Apply distortion"),
            apply_label=tr_ui(_CTX, "optics.distortion_apply.apply", "Apply distortion"),
            applied_label=tr_ui(_CTX, "optics.distortion_apply.applied", "Distortion applied ✓"),
            estimate_tooltip="",
            apply_tooltip=tr_ui(
                _CTX,
                "optics.distortion_apply.tooltip_apply",
                "Apply distortion and vignetting to preview and export; click again to turn it "
                "off. While a chart is placed the preview keeps the captured geometry.",
            ),
        )
        self.distortion_source_lbl.setText(tr_ui(_CTX, "optics.distortion_source_lbl", "Source:"))
        with QSignalBlocker(self.distortion_source):
            for index, text in enumerate(
                (
                    tr_ui(_CTX, "optics.distortion_source.opt_off", "Off"),
                    tr_ui(_CTX, "optics.distortion_source.opt_profile", "Lens profile"),
                    tr_ui(_CTX, "optics.distortion_source.opt_cal", ".cal"),
                    tr_ui(_CTX, "optics.distortion_source.opt_manual", "Manual"),
                )
            ):
                self.distortion_source.setItemText(index, text)
        self.lens_focal.setText(self._focal_text())
        name = tr_ui(_CTX, "optics.lens_load", "Load lens profiles")
        self.lens_load.setAccessibleName(name)
        self.lens_load.setToolTip(
            name
            + "\n"
            + tr_ui(
                _CTX,
                "optics.lens_load.tooltip",
                "Asks the camera profile service; only the camera make and model are sent.",
            )
        )
        self.lens_combo.setToolTip(
            tr_ui(
                _CTX,
                "optics.lens_combo.tooltip",
                "Choose your lens; type part of its name to search.",
            )
        )
        self.lens_distortion.setText(tr_ui(_CTX, "optics.lens.distortion", "Distortion"))
        self.lens_vignetting.setText(tr_ui(_CTX, "optics.lens.vignetting", "Vignetting"))
        self.sync_sources()

    def _capture_changed(self) -> None:
        if not self._state.params.lens_id:
            self._lenses = []
            self._set_status("")
            self._fill_combo()
        self.sync_lens_from_state()

    def sync_sources(self) -> None:
        """Offer the lens profile and the CAL only for what they carry, and say why not."""
        p = self._state.params
        path = self._state.manifest_path
        status = lens_source_status(
            path,
            self._state.inspection,
            p.lens_id,
            recipe_catalog_snapshot(path),
            self._lenses or None,
        )
        cal, database = status["cal"], status["catalog"]
        self._sources = status
        profile, _ = lens_offers(status, p.lens_id)
        geometry = {
            name: any(carries(source, part) for part in ("distortion", "vignetting"))
            for name, source in (("profile", profile), ("cal", cal))
        }
        self.lca.set_context(carries(profile, "chromatic"), carries(cal, "chromatic"))
        self.lens_manual.set_context(geometry["cal"], geometry["profile"])

        shown = optics_selection(p, status)["distortion"]
        with QSignalBlocker(self.distortion_source):
            for mode, offered in geometry.items():
                index = self.distortion_source.findData(mode)
                self.distortion_source.model().item(index).setEnabled(offered)
            self.distortion_source.setCurrentIndex(self.distortion_source.findData(shown))
        chosen = {"profile": profile, "cal": cal}.get(shown)
        for name, check in (
            ("distortion", self.lens_distortion),
            ("vignetting", self.lens_vignetting),
        ):
            check.setVisible(shown != "off")
            check.setEnabled(chosen is None or carries(chosen, name))
        self.lens_manual.setVisible(shown == "manual")

        labels = self._component_names()
        lines = []
        if cal["available"]:
            lines.append(
                tr_ui(_CTX, "optics.source_status.from_cal", "From the .cal: {lens}").format(
                    lens=cal["lens"]
                )
            )
        elif path is not None and self._state.inspection is not None:
            lines.append(
                tr_ui(_CTX, "optics.source_status.cal", ".cal lens not usable: {reason}").format(
                    reason=self._reason(cal["reason"])
                )
            )
        if not database["available"] and self._state.inspection is not None:
            lines.append(
                tr_ui(
                    _CTX, "optics.source_status.database", "Camera database not usable: {reason}"
                ).format(reason=self._reason(database["reason"]))
            )
        elif profile["available"]:
            missing = [labels[name] for name in labels if not carries(profile, name)]
            if missing:
                lines.append(
                    tr_ui(
                        _CTX, "optics.source_status.missing", "Not in this lens profile: {names}"
                    ).format(names=", ".join(missing))
                )
        self.source_status.setText("\n".join(lines))
        self.source_status.setVisible(bool(lines))
        self._refresh_summary()
        self._fit_tabs()

    @staticmethod
    def _component_names() -> dict[str, str]:
        return {
            "distortion": tr_ui(_CTX, "optics.lens.distortion", "Distortion"),
            "chromatic": tr_ui(_CTX, "optics.lens.tca", "Chromatic aberration"),
            "vignetting": tr_ui(_CTX, "optics.lens.vignetting", "Vignetting"),
        }

    @staticmethod
    def _reason(code: str) -> str:
        texts = {
            "CAL_HAS_NO_LENS": tr_ui(_CTX, "optics.reason.no_lens", "it has no lens"),
            "CAL_LENS_NOT_FOR_RAW": tr_ui(
                _CTX, "optics.reason.not_for_raw", "it was not measured for RAW"
            ),
            "CAL_LENS_OTHER_CAMERA": tr_ui(
                _CTX, "optics.reason.other_camera", "measured on another camera"
            ),
            "CAL_LENS_OTHER_SIZE": tr_ui(
                _CTX, "optics.reason.other_size", "measured at another image size"
            ),
            "CAL_LENS_OTHER_FOCAL": tr_ui(
                _CTX, "optics.reason.other_focal", "measured at another focal length"
            ),
            "FOCAL_LENGTH_UNKNOWN": tr_ui(
                _CTX, "optics.reason.no_focal", "the focal length of the capture is unknown"
            ),
            "CATALOG_NOT_DOWNLOADED": tr_ui(
                _CTX, "optics.reason.not_downloaded", "camera data not downloaded"
            ),
        }
        return texts.get(code, code)

    def _cal_changed(self) -> None:
        self.sync_sources()

    def sync_lens_from_state(self) -> None:
        p = self._state.params
        for check, value in (
            (self.lens_distortion, p.lens_distortion),
            (self.lens_vignetting, p.lens_vignetting),
        ):
            check.blockSignals(True)
            check.setChecked(value)
            check.blockSignals(False)
        self.lens_manual.sync_from_state()
        self.lens_combo.blockSignals(True)
        lens_id = "" if p.lens_id == CAL_LENS_ID else p.lens_id  # the CAL is a source, not a lens
        index = self.lens_combo.findData(lens_id) if lens_id else -1
        if lens_id and index < 0:
            self.lens_combo.addItem(lens_id, lens_id)
            index = self.lens_combo.count() - 1
        self.lens_combo.setCurrentIndex(index)
        self.lens_combo.blockSignals(False)
        self._update_controls()

    def _update_controls(self) -> None:
        self.sync_sources()
        if self._lenses:
            hint = tr_ui(
                _CTX, "optics.lens.search_hint", "{count} lenses loaded — type to search"
            ).format(count=self.lens_combo.count())
        else:
            hint = tr_ui(_CTX, "optics.lens.not_loaded", "Load the catalogue first")
        self.lens_combo.lineEdit().setPlaceholderText(hint)

    def _fill_combo(self) -> None:
        chosen = self._state.params.lens_id
        shown = [
            lens
            for lens in self._lenses
            if lens["id"] == chosen or not self.lens_focal.isChecked() or lens["covers_focal"]
        ]
        self.lens_combo.blockSignals(True)
        self.lens_combo.clear()
        for lens in shown:
            self.lens_combo.addItem(lens["name"], lens["id"])
        # Nothing is preselected: several lenses share the same EXIF name.
        self.lens_combo.setCurrentIndex(self.lens_combo.findData(chosen) if chosen else -1)
        self.lens_combo.blockSignals(False)
        self._update_controls()

    def _search(self, text: str) -> None:
        pattern = "".join(f"(?=.*{QRegularExpression.escape(word)})" for word in text.split())
        self._filter.setFilterRegularExpression(
            QRegularExpression(
                "^" + pattern, QRegularExpression.PatternOption.CaseInsensitiveOption
            )
        )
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
        self._showing_diagnostics = False
        self.lens_status.setStyleSheet("color: #d9a441; font-weight: bold;" if warning else "")
        self.lens_status.setText(text)

    def _set_tab_titles(self, selection: dict | None = None) -> None:
        """A check mark on the tab whose correction is applied, so it shows from the other one."""
        for index, (tab, title) in enumerate(
            (
                ("aberration", tr_ui(_CTX, "optics.tab_aberration", "Aberration")),
                ("distortion", tr_ui(_CTX, "optics.tab_distortion", "Distortion")),
            )
        ):
            applied = bool(selection and selection[f"{tab}_applied"])
            self.tabs.setTabText(index, f"{title} ✓" if applied else title)

    def _refresh_summary(self) -> None:
        """What each tab selects and whether it is applied, with the buttons that match it."""
        if not self._sources:
            return
        selection = optics_selection(self._state.params, self._sources)
        self._set_tab_titles(selection)
        self.lca.sync_from_state()
        self._sync_distortion_actions(selection)
        if not selection["can_apply"]:
            self.summary.setText(
                tr_ui(
                    _CTX,
                    "optics.summary.nothing",
                    "No correction selected: choose a source in Aberration or Distortion.",
                )
            )
            return
        aberration = self.lca_mode.itemText(self.lca_mode.findData(selection["aberration"]))
        distortion = self.distortion_source.itemText(
            self.distortion_source.findData(selection["distortion"])
        )
        applied = tr_ui(_CTX, "optics.summary.state_applied", "applied")
        pending = tr_ui(_CTX, "optics.summary.state_pending", "not applied yet")
        if selection["aberration"] != "off":
            aberration += f" — {applied if selection['aberration_applied'] else pending}"
        if selection["distortion"] != "off":
            distortion += f" — {applied if selection['distortion_applied'] else pending}"
        lines = [
            tr_ui(_CTX, "optics.summary.aberration", "• Aberration: {source}").format(
                source=aberration
            ),
            tr_ui(
                _CTX, "optics.summary.distortion", "• Distortion and vignetting: {source}"
            ).format(source=distortion),
        ]
        warnings = {
            "MANUAL_ABERRATION_ALL_ZERO": tr_ui(
                _CTX,
                "optics.summary.aberration_zero",
                "Manual aberration is all zero: it changes nothing yet.",
            ),
            "MANUAL_DISTORTION_ALL_ZERO": tr_ui(
                _CTX,
                "optics.summary.distortion_zero",
                "Manual distortion is neutral: it changes nothing yet.",
            ),
            "ABERRATION_NEEDS_BILINEAR_OR_MALVAR": tr_ui(
                _CTX,
                "optics.summary.demosaicing",
                "Export needs Bilinear or Malvar demosaicing for this aberration correction.",
            ),
        }
        lines += [warnings[code] for code in selection["warnings"]]
        self.summary.setText("\n".join(lines))

    def _sync_distortion_actions(self, selection: dict) -> None:
        offered = selection["distortion"] != "off"
        applied = selection["distortion_applied"]
        self.distortion_actions.sync_state(
            has_measurement=offered,
            has_candidate=offered,  # nothing to estimate: the source is the whole correction
            is_applied=applied,
            is_standard=True,
            can_reset=applied or self.lens_manual.changed_from_default,
            tooltips=(
                tr_ui(
                    _CTX, "optics.distortion_apply.tooltip_unavailable", "Choose a source first."
                ),
                tr_ui(
                    _CTX,
                    "optics.distortion_reset.tooltip",
                    "Turn distortion and vignetting off and restore the manual values.",
                ),
            ),
        )

    def _apply_distortion(self, checked: bool) -> None:
        set_optics_apply(self._state.params, "distortion", checked)
        self._applied_changed()

    def _reset_distortion(self) -> None:
        set_optics_apply(self._state.params, "distortion", False)
        self.lens_manual.restore_defaults()
        self._applied_changed()

    def _applied_changed(self) -> None:
        if not self._state.params.lens_enabled:
            self._set_status("")
        self._refresh_summary()
        self._state.notify_params_changed()

    def _selection_changed(self) -> None:
        """A tab left without a source is turned off."""
        p = self._state.params
        if self._sources:
            selection = optics_selection(p, self._sources)
            for tab in ("aberration", "distortion"):
                if getattr(p, f"{tab}_apply") and selection[tab] == "off":
                    set_optics_apply(p, tab, False)
        if not p.lens_enabled:
            self._set_status("")
        self._refresh_summary()

    def _lens_chosen(self) -> None:
        p = self._state.params
        # Choosing a database lens means using it, not whatever the CAL happens to hold.
        if (
            self.lens_combo.currentData()
            and p.lens_source == "auto"
            and p.tca_source == "lens_source"
        ):
            p.lens_source = "catalog"
        self._sync_lens(refresh=True)

    def _distortion_chosen(self) -> None:
        p = self._state.params
        mode = self.distortion_source.currentData()
        values = distortion_source_parameters(p, mode)
        for name, value in values.items():
            setattr(p, name, value)
        # What was applied was the other source.
        set_optics_apply(p, "distortion", False)
        for check, name in (
            (self.lens_distortion, "lens_distortion"),
            (self.lens_vignetting, "lens_vignetting"),
        ):
            with QSignalBlocker(check):
                check.setChecked(values[name])
        self._sync_lens(refresh=True)

    def _sync_lens(self, *, refresh: bool) -> None:
        p = self._state.params
        kept = CAL_LENS_ID if p.lens_id == CAL_LENS_ID else ""
        p.lens_id = self.lens_combo.currentData() or kept
        p.lens_distortion = self.lens_distortion.isChecked()
        p.lens_vignetting = self.lens_vignetting.isChecked()
        self._update_controls()
        self._selection_changed()
        if lens_options_from_parameters(p) is None:
            self._set_status("")
        self._state.notify_params_changed(refresh_preview=refresh)

    def _load_lenses(self) -> None:
        report = self._state.inspection
        if report is None or not report.camera_make or not report.camera_model:
            self.lens_status.setText(tr_ui(_CTX, "optics.lens.need_raw", "Load a RAW file first"))
            return
        self.lens_load.setEnabled(False)
        self.lens_status.setText(tr_ui(_CTX, "optics.lens.loading", "Loading lenses…"))
        worker = FunctionWorker(
            list_lenses,
            report.camera_make,
            report.camera_model,
            exif_lens=report.capture.lens_model,
            focal_mm=report.capture.focal_length_mm,
            signals_parent=self,
        )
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
        self._set_status(
            tr_ui(
                _CTX, "optics.lens.loaded", "{count} lenses; {matches} match the EXIF name “{exif}”"
            ).format(
                count=self.lens_combo.count(),
                matches=sum(1 for item in lenses if item["matches_exif"] and item["covers_focal"]),
                exif=report.capture.lens_model or "—",
            )
        )

    def _lenses_failed(self, message: str) -> None:
        self.lens_load.setEnabled(True)
        self._set_status(message.splitlines()[0], warning=True)

    def show_lens_diagnostics(self, diagnostics: dict | None) -> None:
        if diagnostics is None:
            if self._showing_diagnostics:
                self._set_status("")
            return
        if "error" in diagnostics:
            self._set_status(
                tr_ui(_CTX, "optics.lens.not_corrected", "Image NOT corrected. {detail}").format(
                    detail=diagnostics["error"]
                ),
                warning=True,
            )
            self._showing_diagnostics = True
            return
        names = {
            "distortion": tr_ui(_CTX, "optics.lens.distortion", "Distortion"),
            "chromatic": tr_ui(_CTX, "optics.lens.tca", "Chromatic aberration"),
            "vignetting": tr_ui(_CTX, "optics.lens.vignetting", "Vignetting"),
        }
        profiles = {
            True: tr_ui(_CTX, "optics.lens.cal_profile", "Measured lens from the CAL"),
            False: tr_ui(_CTX, "optics.lens.database_profile", "Camera database profile"),
        }
        manual = tr_ui(_CTX, "optics.lens.manual_profile", "Set by hand")
        lines = [
            f"{names[name]}: {manual if part.get('source') == 'manual' else profiles[part.get('source') == 'user']}"
            + (f" ({', '.join(part['notes'])})" if part["notes"] else "")
            for name, part in diagnostics["applied"].items()
        ]
        lines += [f"{names[name]}: {reason}" for name, reason in diagnostics["unavailable"].items()]
        lines += diagnostics.get("warnings", [])
        effect = diagnostics.get("effect")
        if effect:
            lines.append(
                tr_ui(
                    _CTX,
                    "optics.lens.effect",
                    "Full frame: moves up to {shift} px, brightens up to {gain} %",
                ).format(
                    shift=f"{effect['max_shift_px']:.1f}", gain=f"{effect['max_gain_percent']:.1f}"
                )
            )
        self._set_status("\n".join(lines))
        self._showing_diagnostics = True
