"""Accordion section: Optional CFA denoising."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Signal

from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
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

_CTX = "NoiseSection"


class NoiseSection(QWidget):
    """Experimental CFA-NLM export controls and measured ROI diagnostics."""

    evaluate_requested = Signal()

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.denoise_check = bind_ui_id(QCheckBox(), "noise.denoise_check")
        self.source = bind_ui_id(QComboBox(), "noise.source")
        self.source.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.source.addItem("", "AUTO")
        self.source.addItem("", "MANIFEST")
        self.source.addItem("", "MANUAL")
        self.source.addItem("", "EXTERNAL")
        self.catalog_check = bind_ui_id(QCheckBox(), "noise.catalog_check")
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
        layout.addRow(self.denoise_check)
        self.source_lbl = QLabel()
        self.backend_lbl = QLabel()
        self.radius_lbl = QLabel()
        self.strength_lbl = QLabel()
        self.selectivity_lbl = QLabel()
        self.patch_size_lbl = QLabel()
        layout.addRow(self.source_lbl, self.source)
        layout.addRow(self.catalog_check)
        layout.addRow(self.backend_lbl, self.backend)
        layout.addRow(self.radius_lbl, self.denoise_radius)
        layout.addRow(self.strength_lbl, self.denoise_strength)
        layout.addRow(self.selectivity_lbl, self.selectivity)
        layout.addRow(self.patch_size_lbl, self.patch_size)
        self.sigmas_hdr = QLabel("Sigmas")
        layout.addRow(self.sigmas_hdr)
        sigma_grid = QGridLayout()
        self.sigmas: dict[str, QDoubleSpinBox] = {}
        for index, phase in enumerate(("R", "G1", "G2", "B")):
            spin = QDoubleSpinBox()
            spin.setDecimals(6)
            spin.setRange(0.0, 1.0)
            spin.setSingleStep(0.001)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            self.sigmas[phase] = spin
            sigma_grid.addWidget(QLabel(f"{phase}:"), (index // 2) * 2, index % 2)
            sigma_grid.addWidget(spin, (index // 2) * 2 + 1, index % 2)
        layout.addRow(sigma_grid)
        self.signal_min = bind_ui_id(QDoubleSpinBox(), "noise.signal_min")
        self.signal_max = bind_ui_id(QDoubleSpinBox(), "noise.signal_max")
        for spin in (self.signal_min, self.signal_max):
            spin.setDecimals(4)
            spin.setRange(0.0, 16.0)
        self.signal_max.setValue(1.0)
        self.signal_hdr = QLabel()
        layout.addRow(self.signal_hdr)
        signal_grid = QGridLayout()
        self.signal_min_lbl = QLabel()
        self.signal_max_lbl = QLabel()
        signal_grid.addWidget(self.signal_min_lbl, 0, 0)
        signal_grid.addWidget(self.signal_max_lbl, 0, 1)
        signal_grid.addWidget(self.signal_min, 1, 0)
        signal_grid.addWidget(self.signal_max, 1, 1)
        layout.addRow(signal_grid)
        self.auth_hint = bind_ui_id(QLabel(), "noise.auth_hint")
        self.auth_hint.setWordWrap(True)
        self.auth_hint.setStyleSheet("color: #fbbf24; font-size: 11px;")
        layout.addRow(self.auth_hint)
        self.evaluate_button = bind_ui_id(QPushButton(), "noise.evaluate_button")
        layout.addRow(self.evaluate_button)
        self.evaluate_button.clicked.connect(self.evaluate_requested.emit)
        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #9ca3af; font-size: 11px;")
        layout.addRow(self.note_label)

        self.retranslate_ui()
        self.denoise_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.source.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.catalog_check.toggled.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.backend.currentIndexChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_radius.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.denoise_strength.valueChanged.connect(
            lambda: self._sync_to_state(refresh_preview=False)
        )
        self.selectivity.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self.patch_size.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        for spin in (*self.sigmas.values(), self.signal_min, self.signal_max):
            spin.valueChanged.connect(lambda: self._sync_to_state(refresh_preview=False))
        self._sync_to_state(refresh_preview=False)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.denoise_check.setText(tr_ui(_CTX, "noise.denoise_check", "Authorize CFA-NLM"))
        self.denoise_check.setToolTip(
            tr_ui(_CTX, "noise.denoise_check.tooltip", "Authorize CFA-NLM noise reduction.")
        )
        with QSignalBlocker(self.source):
            self.source.setItemText(
                0,
                tr_ui(_CTX, "noise.source.opt_auto", "Automatic (may remain in bypass)"),
            )
            self.source.setItemText(
                1, tr_ui(_CTX, "noise.source.opt_manifest", "Compatible manifest")
            )
            self.source.setItemText(
                2, tr_ui(_CTX, "noise.source.opt_manual", "Manual: sigma per phase")
            )
            self.source.setItemText(
                3, tr_ui(_CTX, "noise.source.opt_external", "Camera profile database (Adobe)")
            )
        self.catalog_check.setText(
            tr_ui(_CTX, "noise.catalog_check", "Camera profiles")
        )
        self.catalog_check.setToolTip(
            tr_ui(
                _CTX,
                "noise.catalog_check.tooltip",
                "In automatic mode, look up the Adobe profile for this camera and ISO. "
                "Only the camera make and model are sent to the profile service.",
            )
        )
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
        self.signal_min_lbl.setText(tr_ui(_CTX, "noise.signal_min_lbl", "Minimum:"))
        self.signal_max_lbl.setText(tr_ui(_CTX, "noise.signal_max_lbl", "Maximum:"))
        self.auth_hint.setText(
            tr_ui(_CTX, "noise.auth_hint", "Tick “Authorize CFA-NLM” to evaluate on the chart.")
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

    def _sync_to_state(self, *, refresh_preview: bool) -> None:
        p = self._state.params
        p.denoise_enabled = self.denoise_check.isChecked()
        self.auth_hint.setVisible(not p.denoise_enabled)
        p.denoise_radius = self.denoise_radius.value()
        p.denoise_strength = float(self.denoise_strength.value())
        p.denoise_h = float(self.selectivity.value())
        p.denoise_patch_size = self.patch_size.value()
        p.denoise_source = self.source.currentData()
        p.denoise_backend = self.backend.currentData()
        p.denoise_catalog = self.catalog_check.isChecked()
        self.catalog_check.setEnabled(p.denoise_source == "AUTO")
        for phase, spin in self.sigmas.items():
            setattr(p, f"denoise_sigma_{phase.lower()}", float(spin.value()))
            spin.setEnabled(p.denoise_source == "MANUAL")
        p.denoise_signal_min = float(self.signal_min.value())
        p.denoise_signal_max = float(self.signal_max.value())
        self.signal_min.setEnabled(p.denoise_source == "MANUAL")
        self.signal_max.setEnabled(p.denoise_source == "MANUAL")
        self._state.notify_params_changed(refresh_preview=refresh_preview)
