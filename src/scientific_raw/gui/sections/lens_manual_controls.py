"""Manual distortion and vignetting: sliders, grid and a copy of an existing profile."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.optics.lens_manual import MANUAL_PARAMS
from scientific_raw.provenance.develop_recipe import recipe_catalog_snapshot

_CTX = "LensManualControls"
_STEPS = 1000


class LensManualControls(QWidget):
    """One slider and number per term; the number is the parameter, the slider a way to set it."""

    grid_toggled = Signal(bool)

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state
        self._worker: FunctionWorker | None = None
        self._available = {"cal": False, "catalog": False}
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(3)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(2, 1)

        self.spins: dict[str, QDoubleSpinBox] = {}
        self.sliders: dict[str, QSlider] = {}
        self.labels: dict[str, QLabel] = {}
        for row, (name, (_, low, high, default)) in enumerate(MANUAL_PARAMS.items()):
            label, spin, slider = QLabel(), QDoubleSpinBox(), QSlider(Qt.Orientation.Horizontal)
            spin.setDecimals(4)
            spin.setRange(low, high)
            spin.setSingleStep((high - low) / 200)
            spin.setKeyboardTracking(False)
            spin.setValue(default)
            slider.setRange(0, _STEPS)
            slider.setValue(self._position(name, default))
            spin.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )  # just the digits
            slider.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            self.labels[name], self.spins[name], self.sliders[name] = label, spin, slider
            layout.addWidget(label, row, 0)
            layout.addWidget(slider, row, 1, 1, 2)
            layout.addWidget(spin, row, 3)
            slider.valueChanged.connect(lambda position, key=name: self._slid(key, position))
            slider.sliderPressed.connect(lambda: self._drag(True))
            slider.sliderReleased.connect(lambda: self._drag(False))
            spin.valueChanged.connect(lambda value, key=name: self._set(key, value))

        row = len(MANUAL_PARAMS)
        self.grid = bind_ui_id(QCheckBox(), "optics.manual_grid")
        self.copy_cal = bind_ui_id(QPushButton(), "optics.manual_copy_cal")
        self.copy_catalog = bind_ui_id(QPushButton(), "optics.manual_copy_catalog")
        buttons = QGridLayout()
        buttons.setSpacing(6)
        for widget, place in (
            (self.grid, (0, 0)),
            (self.copy_catalog, (1, 0)),
            (self.copy_cal, (1, 1)),
        ):
            widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            buttons.addWidget(widget, *place)
        layout.addLayout(buttons, row, 0, 1, 4)
        self.status = bind_ui_id(QLabel(), "optics.manual_status")
        self.chart_notice = bind_ui_id(QLabel(), "optics.manual_chart_notice")
        for offset, widget in enumerate((self.status, self.chart_notice)):
            widget.setWordWrap(True)
            widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            widget.setVisible(False)
            layout.addWidget(widget, row + 1 + offset, 0, 1, 4)

        self.retranslate_ui()
        self.grid.toggled.connect(lambda: self._update_grid())
        self.copy_cal.clicked.connect(lambda: self._copy("cal"))
        self.copy_catalog.clicked.connect(lambda: self._copy(self._state.params.lens_id))
        state.raw_loaded.connect(lambda _report: self._set_status(""))

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        for name, text in (
            ("lens_k1", tr_ui(_CTX, "optics.manual.k1", "Distortion k1:")),
            ("lens_k2", tr_ui(_CTX, "optics.manual.k2", "Distortion k2:")),
            ("lens_k3", tr_ui(_CTX, "optics.manual.k3", "Distortion k3:")),
            ("lens_p1", tr_ui(_CTX, "optics.manual.p1", "Tangential p1:")),
            ("lens_p2", tr_ui(_CTX, "optics.manual.p2", "Tangential p2:")),
            ("lens_center_x", tr_ui(_CTX, "optics.manual.center_x", "Centre X:")),
            ("lens_center_y", tr_ui(_CTX, "optics.manual.center_y", "Centre Y:")),
            ("lens_scale", tr_ui(_CTX, "optics.manual.scale", "Scale:")),
            ("lens_vig_1", tr_ui(_CTX, "optics.manual.vig_1", "Falloff r²:")),
            ("lens_vig_2", tr_ui(_CTX, "optics.manual.vig_2", "Falloff r⁴:")),
        ):
            self.labels[name].setText(text)
        tooltip = tr_ui(
            _CTX,
            "optics.manual.tooltip",
            "Radii are relative to the half diagonal. k1 below zero corrects barrel distortion; "
            "falloff below zero brightens the corners.",
        )
        for widget in (*self.spins.values(), *self.sliders.values()):
            widget.setToolTip(tooltip)
        self.grid.setText(tr_ui(_CTX, "optics.manual_grid", "Show grid"))
        self.copy_cal.setText(tr_ui(_CTX, "optics.manual_copy_cal", "Load .cal"))
        self.copy_catalog.setText(tr_ui(_CTX, "optics.manual_copy_catalog", "Load profile"))
        self.chart_notice.setText(
            tr_ui(
                _CTX,
                "optics.manual_chart_notice",
                "A chart is placed: the preview shows vignetting only. Clear it to see the geometry.",
            )
        )

    def set_context(self, cal: bool, catalog: bool) -> None:
        """Which profiles can be loaded as a starting point."""
        self._available = {"cal": cal, "catalog": catalog}
        self.copy_cal.setEnabled(cal and self._worker is None)
        self.copy_catalog.setEnabled(catalog and self._worker is None)
        self._update_grid()

    def set_geometry_hidden(self, hidden: bool) -> None:
        self.chart_notice.setVisible(hidden)

    def sync_from_state(self) -> None:
        for name, spin in self.spins.items():
            value = getattr(self._state.params, name)
            with QSignalBlocker(spin), QSignalBlocker(self.sliders[name]):
                spin.setValue(value)
                self.sliders[name].setValue(self._position(name, value))

    @staticmethod
    def _position(name: str, value: float) -> int:
        _, low, high, _ = MANUAL_PARAMS[name]
        return round((value - low) / (high - low) * _STEPS)

    def _update_grid(self) -> None:
        p = self._state.params
        self.grid_toggled.emit(
            self.grid.isChecked()
            and p.lens_source == "manual"
            and (p.lens_distortion or p.lens_vignetting)
        )

    def _slid(self, name: str, position: int) -> None:
        _, low, high, _ = MANUAL_PARAMS[name]
        value = round(low + (high - low) * position / _STEPS, 4)
        with QSignalBlocker(self.spins[name]):
            self.spins[name].setValue(value)
        self._set(name, value)

    def _set(self, name: str, value: float) -> None:
        setattr(self._state.params, name, float(value))
        with QSignalBlocker(self.sliders[name]):
            if not self.sliders[name].isSliderDown():
                self.sliders[name].setValue(self._position(name, value))
        self._state.notify_params_changed()

    def _drag(self, dragging: bool) -> None:
        self._state.lens_draft = dragging
        if not dragging:  # redraw at full quality
            self._state.notify_params_changed()

    @property
    def changed_from_default(self) -> bool:
        return any(
            getattr(self._state.params, name) != spec[3] for name, spec in MANUAL_PARAMS.items()
        )

    def restore_defaults(self) -> None:
        """Neutral values; the caller notifies the change."""
        for name, (_, _, _, default) in MANUAL_PARAMS.items():
            setattr(self._state.params, name, default)
        self._set_status("")
        self.sync_from_state()

    def _set_status(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _copy(self, lens_id: str) -> None:
        from scientific_raw.gui.preview_service import copy_lens_terms

        path = self._state.raw_path
        if path is None or not lens_id:
            return
        manifest = self._state.manifest_path
        worker = FunctionWorker(
            copy_lens_terms,
            path,
            manifest,
            lens_id,
            recipe_catalog_snapshot(manifest),
            signals_parent=self,
        )
        worker.signals.finished.connect(lambda found: self._copied(path, found))
        worker.signals.error.connect(self._copy_failed)
        self._worker = worker
        self.set_context(**self._available)
        QThreadPool.globalInstance().start(worker)

    def _copy_failed(self, message: str) -> None:
        self._worker = None
        self.set_context(**self._available)
        self._set_status(message.splitlines()[0])

    def _copied(self, path: object, found: dict) -> None:
        self._worker = None
        self.set_context(**self._available)
        if path != self._state.raw_path:
            return
        for name, value in found["parameters"].items():
            setattr(self._state.params, name, value)
        text = tr_ui(_CTX, "optics.manual.copied", "Profile loaded; edit it from here.")
        if found["notes"]:
            text += " " + ", ".join(found["notes"])
        self._set_status(text)
        self.sync_from_state()
        self._state.notify_params_changed()
