"""Accordion section: CFA denoising, applied in calibrated mode only."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Signal

from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.noise.source_status import noise_source_status
from scientific_raw.provenance.develop_recipe import recipe_catalog_snapshot

_CTX = "NoiseSection"


class NoiseSection(QWidget):
    """Experimental CFA-NLM export controls and measured ROI diagnostics.

    Calibrated mode applies the correction and strict mode never does; there is no
    separate switch. Strength 0 leaves the data untouched.
    """

    evaluate_requested = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.source = bind_ui_id(QComboBox(), "noise.source")
        self.source.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.source.addItem("", "AUTO")
        self.source.addItem("", "MANIFEST")
        self.source.addItem("", "EXTERNAL")
        self.source.addItem("", "MANUAL")
        self.source_status = bind_ui_id(QLabel(), "noise.source_status")
        self.source_status.setWordWrap(True)
        # A reason code with no spaces must not widen the sidebar.
        self.source_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.source_status.setStyleSheet("color: #9ca3af; font-size: 11px;")
        self.backend = bind_ui_id(QComboBox(), "noise.backend")
        self.backend.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.backend.addItem("", "cpu")
        self.backend.addItem("", "gpu")
        self.denoise_radius = bind_ui_id(QSpinBox(), "noise.denoise_radius")
        self.denoise_radius.setRange(0, 18)
        self.denoise_radius.setSingleStep(2)
        self.denoise_radius.setValue(10)
        self.denoise_strength = bind_ui_id(QDoubleSpinBox(), "noise.denoise_strength")
        self.denoise_strength.setRange(0.0, 1.0)
        self.denoise_strength.setSingleStep(0.1)
        self.denoise_strength.setValue(0.3)
        self.selectivity = bind_ui_id(QDoubleSpinBox(), "noise.selectivity")
        self.selectivity.setRange(0.1, 4.0)
        self.selectivity.setSingleStep(0.1)
        self.selectivity.setValue(0.8)
        self.patch_size = bind_ui_id(QSpinBox(), "noise.patch_size")
        self.patch_size.setRange(1, 31)
        self.patch_size.setSingleStep(2)
        self.patch_size.setValue(5)
        self.mode_hint = bind_ui_id(QLabel(), "noise.mode_hint")
        self.mode_hint.setWordWrap(True)
        self.mode_hint.setStyleSheet("color: #fbbf24; font-size: 11px;")
        layout.addRow(self.mode_hint)
        self.source_lbl = QLabel()
        self.backend_lbl = QLabel()
        self.radius_lbl = QLabel()
        self.strength_lbl = QLabel()
        self.selectivity_lbl = QLabel()
        self.patch_size_lbl = QLabel()
        layout.addRow(self.source_lbl, self.source)
        layout.addRow(self.source_status)
        layout.addRow(self.backend_lbl, self.backend)
        layout.addRow(self._pairs(
            (self.radius_lbl, self.denoise_radius), (self.strength_lbl, self.denoise_strength),
            (self.selectivity_lbl, self.selectivity), (self.patch_size_lbl, self.patch_size)))
        self.sigmas_hdr = QLabel("Sigmas")
        layout.addRow(self.sigmas_hdr)
        self.sigmas: dict[str, QDoubleSpinBox] = {}
        for phase in ("R", "G1", "G2", "B"):
            spin = QDoubleSpinBox()
            spin.setDecimals(6)
            spin.setRange(0.0, 1.0)
            spin.setSingleStep(0.001)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            self.sigmas[phase] = spin
        layout.addRow(self._pairs(*((QLabel(f"{phase}:"), spin) for phase, spin in self.sigmas.items())))
        self.signal_min = bind_ui_id(QDoubleSpinBox(), "noise.signal_min")
        self.signal_max = bind_ui_id(QDoubleSpinBox(), "noise.signal_max")
        for spin in (self.signal_min, self.signal_max):
            spin.setDecimals(4)
            spin.setRange(0.0, 16.0)
        self.signal_max.setValue(1.0)
        self.signal_hdr = QLabel()
        layout.addRow(self.signal_hdr)
        self.signal_min_lbl = QLabel()
        self.signal_max_lbl = QLabel()
        layout.addRow(self._pairs(
            (self.signal_min_lbl, self.signal_min), (self.signal_max_lbl, self.signal_max)))
        self.evaluate_button = bind_ui_id(QPushButton(), "noise.evaluate_button")
        layout.addRow(self.evaluate_button)
        self.evaluate_button.clicked.connect(self.evaluate_requested.emit)
        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.note_label)

        self.retranslate_ui()
        self.source.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.source.currentIndexChanged.connect(lambda: self.sync_sources())
        state.raw_loaded.connect(lambda _report: self.sync_sources())
        state.calibration_updated.connect(lambda _resolution: self.sync_sources())
        self.backend.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_radius.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_strength.valueChanged.connect(
            lambda: self._sync_to_state(refresh_preview=False)
        )
        self.selectivity.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.patch_size.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        for spin in (*self.sigmas.values(), self.signal_min, self.signal_max):
            spin.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        state.params_changed.connect(self.sync_mode)
        self._sync_to_state(refresh_preview=False)
        self.sync_mode()
        self.sync_sources()

    @staticmethod
    def _pairs(*pairs: tuple[QLabel, QWidget]) -> QGridLayout:
        """Label and box side by side, two pairs per row."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        for index, (label, box) in enumerate(pairs):
            box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            grid.addWidget(label, index // 2, (index % 2) * 2)
            grid.addWidget(box, index // 2, (index % 2) * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        return grid

    def sync_mode(self) -> None:
        """Enable the controls only in the mode that applies the correction."""
        calibrated = self._state.params.mode == "standard"
        manual = calibrated and self._state.params.denoise_source == "MANUAL"
        self.mode_hint.setVisible(not calibrated)
        for widget in (self.source, self.backend, self.denoise_radius, self.denoise_strength,
                       self.selectivity, self.patch_size, self.evaluate_button):
            widget.setEnabled(calibrated)
        for widget in (*self.sigmas.values(), self.signal_min, self.signal_max):
            widget.setEnabled(manual)

    def sync_sources(self) -> None:
        """Offer only the sources that can serve the loaded capture, and say why not."""
        manifest_path = self._state.manifest_path
        status = noise_source_status(manifest_path, self._state.inspection,
                                     recipe_catalog_snapshot(manifest_path))
        selected = self._state.params.denoise_source
        for index in range(self.source.count()):
            source = self.source.itemData(index)
            self.source.model().item(index).setEnabled(status[source]["available"] or source == selected)
        cal, database = status["MANIFEST"], status["EXTERNAL"]
        lines = []
        if not cal["available"] and cal["reason"] != "NO_CAL":
            lines.append(tr_ui(_CTX, "noise.source_status.cal", ".cal not usable: {reason}").format(
                reason=self._reason(cal["reason"])))
        if not database["available"] and self._state.inspection is not None:
            lines.append(tr_ui(
                _CTX, "noise.source_status.database", "Camera database not usable: {reason}").format(
                    reason=self._reason(database["reason"])))
        if selected == "MANIFEST" and cal["b_not_identified"]:
            lines.append(tr_ui(
                _CTX, "noise.source_status.b_hint",
                "The .cal does not identify the intercept b; Automatic takes it from the camera database."))
        self.source_status.setText("\n".join(lines))
        self.source_status.setVisible(bool(lines))

    @staticmethod
    def _reason(code: str) -> str:
        texts = {
            "NO_NOISE_BLOCK": tr_ui(_CTX, "noise.reason.no_block", "it has no noise data"),
            "INVALID_NOISE_CONTRACT": tr_ui(_CTX, "noise.reason.invalid", "its noise data is not valid"),
            "NO_NOISE_MODEL": tr_ui(_CTX, "noise.reason.no_model", "it has no noise model"),
            "CAPTURE_SHA256_MISMATCH": tr_ui(
                _CTX, "noise.reason.other_capture", "it was measured on another capture"),
            "CATALOG_NOT_DOWNLOADED": tr_ui(
                _CTX, "noise.reason.not_downloaded", "camera data not downloaded"),
            "CATALOG_NO_PROFILE_AT_ISO": tr_ui(
                _CTX, "noise.reason.no_iso", "no profile at this ISO"),
            "CATALOG_NO_SENSOR_MODE": tr_ui(
                _CTX, "noise.reason.no_mode", "no profile for this sensor mode"),
        }
        return texts.get(code, code)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        with QSignalBlocker(self.source):
            self.source.setItemText(
                0,
                tr_ui(_CTX, "noise.source.opt_auto", "Automatic"),
            )
            self.source.setItemText(
                1, tr_ui(_CTX, "noise.source.opt_manifest", ".cal")
            )
            self.source.setItemText(
                2, tr_ui(_CTX, "noise.source.opt_external", "Camera profile database")
            )
            self.source.setItemText(
                3, tr_ui(_CTX, "noise.source.opt_manual", "Manual: sigma per phase")
            )
        self.source.setToolTip(tr_ui(
            _CTX, "noise.source.tooltip",
            "Automatic uses a .cal measured on this capture and completes or replaces it with the camera "
            "data already downloaded; without either, no noise is removed."))
        with QSignalBlocker(self.backend):
            self.backend.setItemText(
                0, tr_ui(_CTX, "noise.backend.opt_cpu", "CPU float64 (reference)")
            )
            self.backend.setItemText(
                1, tr_ui(_CTX, "noise.backend.opt_gpu", "GPU float32 (experimental)")
            )
        self.source_lbl.setText(tr_ui(_CTX, "noise.source_lbl", "Source:"))
        self.backend_lbl.setText(tr_ui(_CTX, "noise.backend_lbl", "Execution:"))
        self.radius_lbl.setText(tr_ui(_CTX, "noise.radius_lbl", "Radius:"))
        self.denoise_radius.setToolTip(
            tr_ui(_CTX, "noise.denoise_radius.tooltip", "RAW radius, expressed as an even integer.")
        )
        self.strength_lbl.setText(tr_ui(_CTX, "noise.strength_lbl", "Strength:"))
        self.selectivity_lbl.setText(tr_ui(_CTX, "noise.selectivity_lbl", "Selectivity:"))
        self.patch_size_lbl.setText(tr_ui(_CTX, "noise.patch_size_lbl", "Block:"))
        self.patch_size.setToolTip(
            tr_ui(_CTX, "noise.patch_size.tooltip", "RAW block size, expressed as an odd integer.")
        )
        self.signal_hdr.setText(tr_ui(_CTX, "noise.signal_hdr", "Signal"))
        self.signal_min_lbl.setText(tr_ui(_CTX, "noise.signal_min_lbl", "Min:"))
        self.signal_max_lbl.setText(tr_ui(_CTX, "noise.signal_max_lbl", "Max:"))
        self.mode_hint.setText(
            tr_ui(_CTX, "noise.mode_hint", "Noise reduction applies only in Fine Tuning mode.")
        )
        self.evaluate_button.setText(tr_ui(_CTX, "noise.evaluate_button", "Evaluate on chart"))
        self.note_label.setText(
            tr_ui(
                _CTX,
                "noise.note_label",
                "Preview does not include denoising. The Noise tab shows the local chart test; "
                "develop applies the correction to the full image.",
            )
        )
        self.sync_sources()

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.denoise_radius = self.denoise_radius.value()
        p.denoise_strength = float(self.denoise_strength.value())
        p.denoise_h = float(self.selectivity.value())
        p.denoise_patch_size = self.patch_size.value()
        p.denoise_source = self.source.currentData()
        p.denoise_backend = self.backend.currentData()
        for phase, spin in self.sigmas.items():
            setattr(p, f"denoise_sigma_{phase.lower()}", float(spin.value()))
        p.denoise_signal_min = float(self.signal_min.value())
        p.denoise_signal_max = float(self.signal_max.value())
        self._state.notify_params_changed(refresh_preview=refresh_preview)
