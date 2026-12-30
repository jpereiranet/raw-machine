"""Aberration tab of the optics section: the source, what the analysis says and the manual values."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from scientific_raw.execution.device import compute_device
from scientific_raw.gui.sections.fine_tuning import FineTuningControls
from scientific_raw.gui.state import GuiSessionState, manual_lca_request
from scientific_raw.gui.widgets.wrapped_label import WrappedLabel
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.optics.lca_manual import MANUAL_LIMIT_PX, terms_of_profile
from scientific_raw.optics.selection import aberration_source_parameters, set_optics_apply
from scientific_raw.provenance.develop_recipe import recipe_catalog_snapshot

_CTX = "LcaControls"
_TERMS = tuple(f"lca_{name}_{term}" for name in ("red", "blue") for term in (1, 3, 5))
_MODES = ("off", "auto", "profile", "cal", "manual")


class LcaControls(QWidget):
    """Off, estimated from the image, from the lens profile or the CAL, or set by hand."""

    analysis_made = Signal(object, object, object)  # RAW path, manual request, diagnostics
    view_requested = Signal()
    changed = Signal()  # the user chose another source

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state
        self._available = {"profile": False, "cal": False}
        self._worker: FunctionWorker | None = None
        self._analysis: dict[str, Any] | None = (
            None  # LCA diagnostics for the current source and values
        )
        # Two columns: red on the left and blue on the right, buttons in pairs.
        layout = QGridLayout(self)
        layout.setContentsMargins(4, 6, 4, 4)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(6)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(3, 1)

        self.mode = bind_ui_id(QComboBox(), "optics.lca_mode")
        self.mode.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for mode in _MODES:
            self.mode.addItem("", mode)
        self.mode_lbl = QLabel()
        layout.addWidget(self.mode_lbl, 0, 0)
        layout.addWidget(self.mode, 0, 1, 1, 3)

        self.spins: dict[str, QDoubleSpinBox] = {}
        self.labels: dict[str, QLabel] = {}
        for name in _TERMS:
            spin = QDoubleSpinBox()
            spin.setDecimals(4)
            spin.setRange(-MANUAL_LIMIT_PX, MANUAL_LIMIT_PX)
            spin.setSingleStep(0.1)
            spin.setKeyboardTracking(False)
            self.spins[name], self.labels[name] = spin, QLabel()
        for term, row in ((1, 1), (3, 3), (5, 4)):
            for column, colour in ((0, "red"), (2, "blue")):
                layout.addWidget(self.labels[f"lca_{colour}_{term}"], row, column)
                layout.addWidget(self.spins[f"lca_{colour}_{term}"], row, column + 1)
        self.advanced = bind_ui_id(QCheckBox(), "optics.lca_advanced")
        layout.addWidget(self.advanced, 2, 0, 1, 2)
        self.unit = bind_ui_id(
            QLabel(), "optics.lca_unit"
        )  # once, so that the boxes keep their digits
        self.unit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.unit.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addWidget(self.unit, 2, 2, 1, 2)
        self.copy_profile = bind_ui_id(QPushButton(), "optics.lca_copy_profile")
        self.copy_cal = bind_ui_id(QPushButton(), "optics.lca_copy_cal")
        self.analyze = bind_ui_id(QPushButton(), "optics.lca_analyze")
        self.view = bind_ui_id(QPushButton(), "optics.lca_view")
        for button, row, column in (
            (self.copy_profile, 5, 0),
            (self.copy_cal, 5, 2),
            (self.analyze, 6, 0),
            (self.view, 6, 2),
        ):
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            layout.addWidget(button, row, column, 1, 2)
        self.result = bind_ui_id(WrappedLabel(), "optics.lca_result")
        self.status = bind_ui_id(WrappedLabel(), "optics.lca_status")
        for row, label in ((7, self.result), (8, self.status)):
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            layout.addWidget(label, row, 0, 1, 4)
        # Estimate, then Apply, and Reset: the same pair as White balance and Tone.
        self.actions = FineTuningControls(
            estimate_label="",
            apply_label="",
            applied_label="",
            estimate_tooltip="",
            apply_tooltip="",
        )
        self.action = bind_ui_id(self.actions.action_button, "optics.aberration_apply")
        self.reset = bind_ui_id(self.actions.reset_button, "optics.aberration_reset")
        layout.addWidget(self.actions, 9, 0, 1, 4)
        layout.setRowStretch(10, 1)

        self.retranslate_ui()
        self.sync_from_state()
        self.mode.currentIndexChanged.connect(lambda: self._mode_chosen())
        for name, spin in self.spins.items():
            spin.valueChanged.connect(lambda value, key=name: self._set_term(key, value))
        self.advanced.toggled.connect(lambda: self._show_rows())
        self.actions.estimate_requested.connect(self._estimate_clicked)
        self.actions.apply_toggled.connect(self._apply_toggled)
        self.actions.reset_requested.connect(self._reset)
        self.analyze.clicked.connect(self.analyze_values)
        self.view.clicked.connect(lambda: self.view_requested.emit())
        self.copy_profile.clicked.connect(lambda: self._copy(self._state.params.lens_id))
        self.copy_cal.clicked.connect(lambda: self._copy("cal"))
        state.raw_loaded.connect(lambda _report: self._capture_changed())

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.mode_lbl.setText(tr_ui(_CTX, "optics.lca_mode_lbl", "Source:"))
        with QSignalBlocker(self.mode):
            for index, text in enumerate(
                (
                    tr_ui(_CTX, "optics.lca_mode.opt_off", "Off"),
                    tr_ui(_CTX, "optics.lca_mode.opt_auto", "Automatic"),
                    tr_ui(_CTX, "optics.lca_mode.opt_profile", "Lens profile"),
                    tr_ui(_CTX, "optics.lca_mode.opt_cal", ".cal"),
                    tr_ui(_CTX, "optics.lca_mode.opt_manual", "Manual"),
                )
            ):
                self.mode.setItemText(index, text)
        self.mode.setToolTip(
            tr_ui(
                _CTX,
                "optics.lca_mode.tooltip",
                "Lens profile needs a lens chosen above. Automatic and Manual need bilinear or Malvar "
                "demosaicing.",
            )
        )
        for name, text in (
            ("lca_red_1", tr_ui(_CTX, "optics.lca.red_1", "Red:")),
            ("lca_red_3", tr_ui(_CTX, "optics.lca.red_3", "Red r³:")),
            ("lca_red_5", tr_ui(_CTX, "optics.lca.red_5", "Red r⁵:")),
            ("lca_blue_1", tr_ui(_CTX, "optics.lca.blue_1", "Blue:")),
            ("lca_blue_3", tr_ui(_CTX, "optics.lca.blue_3", "Blue r³:")),
            ("lca_blue_5", tr_ui(_CTX, "optics.lca.blue_5", "Blue r⁵:")),
        ):
            self.labels[name].setText(text)
            self.spins[name].setToolTip(
                tr_ui(
                    _CTX,
                    "optics.lca.term.tooltip",
                    "Radial shift at the farthest corner, from the corrected position to where it is read.",
                )
            )
        self.advanced.setText(tr_ui(_CTX, "optics.lca_advanced", "Advanced terms"))
        self.unit.setText(tr_ui(_CTX, "optics.lca_unit", "px at the corner"))
        self.actions.set_texts(
            estimate_label=tr_ui(_CTX, "optics.aberration_apply.estimate", "Estimate aberration"),
            apply_label=tr_ui(_CTX, "optics.aberration_apply.apply", "Apply aberration"),
            applied_label=tr_ui(_CTX, "optics.aberration_apply.applied", "Aberration applied ✓"),
            estimate_tooltip=tr_ui(
                _CTX,
                "optics.aberration_apply.tooltip_est",
                "Estimate the aberration from the image; nothing is applied yet.",
            ),
            apply_tooltip=tr_ui(
                _CTX,
                "optics.aberration_apply.tooltip_apply",
                "Apply the aberration correction to preview and export; click again to turn it off.",
            ),
        )
        self.analyze.setText(tr_ui(_CTX, "optics.lca_analyze", "Analyze values"))
        self.analyze.setToolTip(
            tr_ui(
                _CTX,
                "optics.lca_analyze.tooltip",
                "Measure the edges of the image before and after these values.",
            )
        )
        self.view.setText(tr_ui(_CTX, "optics.lca_view", "Show analysis"))
        self.copy_profile.setText(tr_ui(_CTX, "optics.lca_copy_profile", "Load profile"))
        self.copy_cal.setText(tr_ui(_CTX, "optics.lca_copy_cal", "Load .cal"))
        self._show_rows()

    def set_context(self, profile: bool, cal: bool) -> None:
        """Which of the lens profile and the CAL carry this correction."""
        self._available = {"profile": profile, "cal": cal}
        self.sync_from_state()

    def _shown_mode(self) -> str:
        p = self._state.params
        if p.lca_enabled:
            return p.lca_method
        if not p.lens_tca:
            return "off"
        source = p.lens_source if p.tca_source == "lens_source" else p.tca_source
        wanted = {"catalog": ("profile",), "cal": ("cal",), "auto": ("cal", "profile")}.get(
            source, ()
        )
        return next((mode for mode in wanted if self._available[mode]), "off")

    def sync_from_state(self) -> None:
        p = self._state.params
        with QSignalBlocker(self.mode):
            for mode, available in self._available.items():
                self.mode.model().item(self.mode.findData(mode)).setEnabled(available)
            self.mode.setCurrentIndex(self.mode.findData(self._shown_mode()))
        for name, spin in self.spins.items():
            with QSignalBlocker(spin):
                spin.setValue(getattr(p, name))
        if any(getattr(p, name) for name in ("lca_red_3", "lca_red_5", "lca_blue_3", "lca_blue_5")):
            self.advanced.setChecked(True)
        self._show_rows()

    def _show_rows(self) -> None:
        mode = self.mode.currentData()
        manual = mode == "manual"
        for name, spin in self.spins.items():
            shown = manual and (name.endswith("_1") or self.advanced.isChecked())
            spin.setVisible(shown)
            self.labels[name].setVisible(shown)
        for widget in (
            self.advanced,
            self.unit,
            self.analyze,
            self.copy_profile,
            self.copy_cal,
        ):
            widget.setVisible(manual)
        self.view.setVisible(mode in ("auto", "manual"))
        idle = self._worker is None
        loaded = self._state.raw_path is not None
        self.copy_profile.setEnabled(self._available["profile"] and idle)
        self.copy_cal.setEnabled(self._available["cal"] and idle)
        self.analyze.setEnabled(idle and loaded)
        self.view.setEnabled(self._analysis is not None)
        self.result.setText(self._result_text())
        self.result.setVisible(bool(self.result.text()))
        self.status.setVisible(bool(self.status.text()))
        self._sync_actions()

    def _sync_actions(self) -> None:
        p = self._state.params
        mode = self.mode.currentData()
        applied = bool(p.aberration_apply and mode != "off")
        has_terms = any(getattr(p, name) for name in _TERMS)
        found = self._analysis or {}
        requested = (
            self._state.raw_path is not None
            and self._state.lca_estimate_for == self._state.raw_path
        )
        ready = {
            "off": False,
            "auto": bool(found.get("applied") and found.get("profile")),
            "manual": has_terms,
        }.get(mode, True)
        busy = self._worker is not None or (mode == "auto" and requested and self._analysis is None)
        candidate = applied or ready
        self.actions.sync_state(
            has_measurement=True,
            has_candidate=candidate or mode == "off",  # Off reads as a disabled Apply
            is_applied=applied,
            is_standard=True,  # optics is not restricted to Fine Tuning
            can_act=candidate or (mode != "off" and not busy and self._state.raw_path is not None),
            can_reset=applied or has_terms or (mode == "auto" and (requested or bool(found))),
            tooltips=(
                tr_ui(
                    _CTX,
                    "optics.aberration_apply.tooltip_unavailable",
                    "Load a RAW file and choose a source first.",
                ),
                tr_ui(
                    _CTX,
                    "optics.aberration_reset.tooltip",
                    "Turn the aberration correction off and clear its values and estimate.",
                ),
            ),
        )

    def show_analysis(self, diagnostics: dict[str, Any] | None) -> None:
        """What the last preview or analysis says about the current source."""
        self._analysis = diagnostics
        self._show_rows()

    def show_failure(self, message: str) -> None:
        """A preview failed: do not leave the automatic analysis as still running."""
        if self.mode.currentData() == "auto" and self._analysis is None:
            self.show_analysis({"status": "ANALYSIS_ERROR", "applied": False, "error": message})

    def _estimated_terms(self) -> dict[str, Any] | None:
        from scientific_raw.gui.preview_service import manual_terms_of

        if self._analysis is None:
            return None
        return manual_terms_of(self._analysis)

    def _result_text(self) -> str:
        mode = self.mode.currentData()
        if mode == "off":
            return ""
        if mode in ("profile", "cal"):
            return tr_ui(
                _CTX,
                "optics.lca.result.lens_data",
                "Taken from the lens data and applied after demosaicing; it is not measured on "
                "this image.",
            )
        if self._state.raw_path is None:
            return tr_ui(_CTX, "optics.lca.need_raw", "Load a RAW file first")
        found = self._analysis
        if mode == "auto":
            return self._automatic_text(found)
        if found is None or "observations" not in found:
            return tr_ui(
                _CTX,
                "optics.lca.result.not_analyzed",
                "These values are not analyzed yet: press Analyze values.",
            )
        verified = found.get("statistics", {}).get("verification", {})
        if "R" not in verified or "B" not in verified:
            return tr_ui(
                _CTX,
                "optics.lca.result.no_comparison",
                "Edges measured, but there is no before and after to compare ({status}).",
            ).format(status=found["status"])
        return tr_ui(
            _CTX,
            "optics.lca.result.manual",
            "Edge error (RMS): R {r_before} → {r_after} px, B {b_before} → {b_after} px.",
        ).format(
            r_before=f"{verified['R']['before_projected_rms_px']:.3f}",
            r_after=f"{verified['R']['after_projected_rms_px']:.3f}",
            b_before=f"{verified['B']['before_projected_rms_px']:.3f}",
            b_after=f"{verified['B']['after_projected_rms_px']:.3f}",
        )

    def _automatic_text(self, found: dict[str, Any] | None) -> str:
        p = self._state.params
        if found is None and not (
            p.aberration_apply or self._state.lca_estimate_for == self._state.raw_path
        ):
            return tr_ui(
                _CTX,
                "optics.lca.result.not_estimated",
                "Not estimated yet: press Estimate aberration.",
            )
        if found is None:
            return tr_ui(_CTX, "optics.lca.result.analyzing", "Analyzing the image…")
        if found.get("status") == "ANALYSIS_ERROR":
            return tr_ui(
                _CTX, "optics.lca.result.error", "The image could not be analyzed: {error}"
            ).format(error=found.get("error", ""))
        if not found.get("applied") or not found.get("profile"):
            return tr_ui(
                _CTX,
                "optics.lca.result.nothing",
                "No correction from this image ({status}): it stays unchanged.",
            ).format(status=found.get("status"))
        red, blue = terms_of_profile(found["profile"])
        text = tr_ui(
            _CTX,
            "optics.lca.result.found",
            "Found at the farthest corner: red {red} px, blue {blue} px.",
        ).format(red=f"{sum(red):+.2f}", blue=f"{sum(blue):+.2f}")
        state = (
            tr_ui(_CTX, "optics.lca.result.in_image", "In the preview.")
            if found.get("in_image")
            else tr_ui(_CTX, "optics.lca.result.not_in_image", "Not applied yet.")
        )
        return f"{text} {state}"

    def _mode_chosen(self) -> None:
        p = self._state.params
        mode = self.mode.currentData()
        # Manual starts from the automatic estimate, unless values were already set.
        seed = None
        if (
            mode == "manual"
            and p.lca_enabled
            and p.lca_method == "auto"
            and not any(getattr(p, name) for name in _TERMS)
        ):
            seed = self._estimated_terms()
        found = self._analysis
        for name, value in aberration_source_parameters(mode).items():
            setattr(p, name, value)
        # What was applied was the other source.
        set_optics_apply(p, "aberration", False)
        self._state.lca_estimate_for = None
        self._analysis = None
        self._set_status("")
        if seed is not None:
            self._use_terms(
                seed,
                found,
                tr_ui(_CTX, "optics.lca.adjusting", "Estimated values; edit them from here."),
            )
            return
        self.changed.emit()
        self._state.notify_params_changed()

    def _estimate_clicked(self) -> None:
        if self.mode.currentData() != "auto":
            self._estimate()  # writes the estimate into the manual values
            return
        # The preview measures once and keeps the result for when it is applied.
        self._state.lca_estimate_for = self._state.raw_path
        self._analysis = None
        self._set_status("")
        self._state.notify_params_changed()

    def _apply_toggled(self, checked: bool) -> None:
        set_optics_apply(self._state.params, "aberration", checked)
        if self.mode.currentData() == "auto":
            self._state.lca_estimate_for = self._state.raw_path  # turned off, still estimated
        self.changed.emit()
        self._state.notify_params_changed()
        self.sync_from_state()

    def _set_term(self, name: str, value: float) -> None:
        setattr(self._state.params, name, float(value))
        self._analysis = None  # it belonged to other values
        self._set_status("")
        self._state.notify_params_changed()

    def _reset(self) -> None:
        for name in _TERMS:
            setattr(self._state.params, name, 0.0)
        set_optics_apply(self._state.params, "aberration", False)
        self._state.lca_estimate_for = None
        self._analysis = None
        self._set_status("")
        self.sync_from_state()
        self.changed.emit()
        self._state.notify_params_changed()

    def _set_status(self, text: str) -> None:
        self.status.setText(text)
        self._show_rows()

    def _run(self, function, ready, *arguments) -> None:
        worker = FunctionWorker(function, self._state.raw_path, *arguments, signals_parent=self)
        worker.signals.finished.connect(ready)
        worker.signals.error.connect(self._failed)
        self._worker = worker
        self.sync_from_state()
        QThreadPool.globalInstance().start(worker)

    def _failed(self, message: str) -> None:
        self._worker = None
        self.sync_from_state()
        self._set_status(message.splitlines()[0])

    def _estimate(self) -> None:
        from scientific_raw.gui.preview_service import estimate_lca

        path = self._state.raw_path
        if path is None:
            self._set_status(tr_ui(_CTX, "optics.lca.need_raw", "Load a RAW file first"))
            return
        self._set_status(tr_ui(_CTX, "optics.lca.estimating", "Estimating…"))
        self._run(
            estimate_lca,
            lambda found: self._ready(
                path,
                found,
                tr_ui(_CTX, "optics.lca.estimated", "Estimated from the image ({status})").format(
                    status=found["status"]
                ),
            ),
            compute_device(),
        )

    def _copy(self, lens_id: str) -> None:
        from scientific_raw.gui.preview_service import copy_lca_terms

        path = self._state.raw_path
        if path is None or not lens_id:
            return
        manifest = self._state.manifest_path
        self._run(
            copy_lca_terms,
            lambda found: self._ready(
                path,
                found,
                tr_ui(_CTX, "optics.lca.copied", "Loaded as an approximation; edit it from here."),
            ),
            manifest,
            lens_id,
            recipe_catalog_snapshot(manifest),
        )

    def _ready(self, path: object, found: dict[str, Any], message: str) -> None:
        self._worker = None
        if path != self._state.raw_path:
            self.sync_from_state()
            return
        if found["coefficients"] is None:
            self.sync_from_state()
            self._set_status(
                tr_ui(
                    _CTX, "optics.lca.no_estimate", "No valid estimate ({status}); nothing changed."
                ).format(status=found["status"])
            )
            return
        self._use_terms(found["coefficients"], found.get("diagnostics"), message)

    def _use_terms(
        self, coefficients: dict[str, float], diagnostics: dict[str, Any] | None, message: str
    ) -> None:
        """Switch to Manual with these values, keeping the analysis that produced them."""
        p = self._state.params
        p.lca_enabled, p.lca_method, p.lens_tca = True, "manual", False
        for name, value in coefficients.items():
            setattr(p, name, value)
        self._analysis = None
        self.sync_from_state()
        self._set_status(message)
        self.changed.emit()
        request = manual_lca_request(p)
        if diagnostics is not None and request is not None:
            self._report(self._state.raw_path, request, diagnostics)
        self._state.notify_params_changed()

    def _report(self, path: object, request: dict[str, Any], diagnostics: dict[str, Any]) -> None:
        self.analysis_made.emit(path, request, diagnostics)
        if path == self._state.raw_path and request == manual_lca_request(self._state.params):
            in_image = bool(self._state.params.aberration_apply and diagnostics.get("applied"))
            self.show_analysis({**diagnostics, "in_image": in_image})

    def analyze_values(self) -> None:
        """Measure the edges before and after the manual values, applied or not."""
        from scientific_raw.gui.preview_service import analyze_manual_lca

        path = self._state.raw_path
        request = manual_lca_request(self._state.params)
        if path is None or request is None or self._worker is not None:
            return
        self._set_status(tr_ui(_CTX, "optics.lca.analyzing_values", "Analyzing…"))

        def ready(diagnostics: dict[str, Any]) -> None:
            self._worker = None
            if path == self._state.raw_path:
                self._set_status("")
                self._report(path, request, diagnostics)
            self.sync_from_state()

        self._run(analyze_manual_lca, ready, request, compute_device())

    @property
    def analyzing(self) -> bool:
        return self._worker is not None

    def _capture_changed(self) -> None:
        self._analysis = None
        self.status.setText("")
        self.sync_from_state()
