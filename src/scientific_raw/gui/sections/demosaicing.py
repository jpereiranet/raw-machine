"""Accordion section: Demosaicing algorithm selector and dynamic per-algorithm parameters."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QSignalBlocker
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.reconstruction.demosaicing.options import (
    DEMOSAIC_OPTIONS,
    effective_options,
)

_CTX = "DemosaicingSection"

# Shown in the box while the noise is estimated, for whoever turns the estimation off.
_NOISE_VARIANCE_START = 1e-4

DEMOSAIC_ALGORITHMS: tuple[tuple[str, str], ...] = (
    ("malvar2004", "Malvar-He-Cutler (2004) — Linear"),
    ("bilinear", "Bilinear — Fast linear"),
    ("superpixel", "Superpixel 2×2 — Half resolution"),
    ("menon2007", "Menon (2007) — DDFAPD"),
    ("mlri", "MLRI — Minimized residual"),
    ("dlmmse2005", "DLMMSE (2005) — Directional LMMSE"),
    ("ari", "ARI — Adaptive residual iterative"),
    ("dcb", "DCB — Color Bilinear + refinement"),
    ("ahd", "AHD — Adaptive homogeneity"),
    ("vng4", "VNG4 — Variable number of gradients"),
)


def _demosaic_labels() -> dict[str, str]:
    return {
        "malvar2004": tr_ui(
            _CTX, "demosaicing.algo.opt_malvar2004", "Malvar-He-Cutler (2004) — Linear"
        ),
        "bilinear": tr_ui(_CTX, "demosaicing.algo.opt_bilinear", "Bilinear — Fast linear"),
        "superpixel": tr_ui(
            _CTX, "demosaicing.algo.opt_superpixel", "Superpixel 2×2 — Half resolution"
        ),
        "menon2007": tr_ui(_CTX, "demosaicing.algo.opt_menon2007", "Menon (2007) — DDFAPD"),
        "mlri": tr_ui(_CTX, "demosaicing.algo.opt_mlri", "MLRI — Minimized residual"),
        "dlmmse2005": tr_ui(
            _CTX, "demosaicing.algo.opt_dlmmse2005", "DLMMSE (2005) — Directional LMMSE"
        ),
        "ari": tr_ui(_CTX, "demosaicing.algo.opt_ari", "ARI — Adaptive residual iterative"),
        "dcb": tr_ui(_CTX, "demosaicing.algo.opt_dcb", "DCB — Color Bilinear + refinement"),
        "ahd": tr_ui(_CTX, "demosaicing.algo.opt_ahd", "AHD — Adaptive homogeneity"),
        "vng4": tr_ui(_CTX, "demosaicing.algo.opt_vng4", "VNG4 — Variable number of gradients"),
    }


def _configure(spin: QSpinBox | QDoubleSpinBox, algorithm: str, name: str) -> None:
    """Range and starting value of one option; decimals must be set before."""
    option = DEMOSAIC_OPTIONS[algorithm][name]
    spin.setRange(option.minimum, option.maximum)  # type: ignore[arg-type]
    if option.default is not None:
        spin.setValue(option.default)


class DemosaicingSection(QWidget):
    """Algorithm selector paired with a QStackedWidget of algorithm-specific parameters."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state
        self._page_index: dict[str, int] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        top_form = QFormLayout()
        top_form.setContentsMargins(0, 0, 0, 0)
        self.algo_lbl = QLabel()
        self.algo_combo = bind_ui_id(QComboBox(), "demosaicing.algo_combo")
        for algo_id, _label in DEMOSAIC_ALGORITHMS:
            self.algo_combo.addItem("", algo_id)
        top_form.addRow(self.algo_lbl, self.algo_combo)
        root.addLayout(top_form)

        self.params_stack = QStackedWidget()
        root.addWidget(self.params_stack)

        self._build_pages()
        self.retranslate_ui()
        self.algo_combo.currentIndexChanged.connect(self._on_algo_changed)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.algo_lbl.setText(tr_ui(_CTX, "demosaicing.algo_lbl", "Algorithm:"))
        labels = _demosaic_labels()
        with QSignalBlocker(self.algo_combo):
            for idx in range(self.algo_combo.count()):
                aid = str(self.algo_combo.itemData(idx))
                if aid in labels:
                    self.algo_combo.setItemText(idx, labels[aid])
        no_extra = tr_ui(_CTX, "demosaicing.note_no_params", "No additional parameters.")
        self.malvar_note.setText(no_extra)
        self.bilinear_note.setText(no_extra)
        self.ahd_note.setText(
            tr_ui(_CTX, "demosaicing.note_ahd", "Uses default auxiliary matrix/white point.")
        )
        self.sp_strict.setText(tr_ui(_CTX, "demosaicing.sp_strict", "Strict mode (strict)"))
        self.dl_noise_auto.setText(
            tr_ui(_CTX, "demosaicing.noise_auto", "Estimate noise from the image")
        )
        self.menon_refining.setText(
            tr_ui(_CTX, "demosaicing.menon_refining", "Directional refinement (refining)")
        )
        self.mlri_radius_lbl.setText(tr_ui(_CTX, "demosaicing.radius_lbl", "Radius:"))
        self.mlri_reg_lbl.setText(tr_ui(_CTX, "demosaicing.reg_lbl", "Regularization:"))
        self.dl_noise_lbl.setText(tr_ui(_CTX, "demosaicing.noise_var_lbl", "Noise variance:"))
        self.ari_iters_lbl.setText(tr_ui(_CTX, "demosaicing.iters_lbl", "Iterations:"))
        self.ari_reg_lbl.setText(tr_ui(_CTX, "demosaicing.reg_lbl", "Regularization:"))
        self.dcb_iters_lbl.setText(tr_ui(_CTX, "demosaicing.iters_lbl", "Iterations:"))

    def _add_page(self, algo_id: str, widget: QWidget) -> None:
        idx = self.params_stack.addWidget(widget)
        self._page_index[algo_id] = idx

    def _empty_page(self) -> tuple[QWidget, QLabel]:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel()
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #9ca3af; font-size: 11px;")
        lay.addWidget(lbl)
        return w, lbl

    def _build_pages(self) -> None:
        w_m, self.malvar_note = self._empty_page()
        self._add_page("malvar2004", w_m)
        w_b, self.bilinear_note = self._empty_page()
        self._add_page("bilinear", w_b)
        w_a, self.ahd_note = self._empty_page()
        self._add_page("ahd", w_a)

        # superpixel: strict
        w_sp = QWidget()
        f_sp = QFormLayout(w_sp)
        f_sp.setContentsMargins(0, 0, 0, 0)
        self.sp_strict = QCheckBox()
        self.sp_strict.setChecked(DEMOSAIC_OPTIONS["superpixel"]["strict"].default)
        self.sp_strict.toggled.connect(self._sync_to_state)
        f_sp.addRow(self.sp_strict)
        self._add_page("superpixel", w_sp)

        # menon2007: refining
        w_menon = QWidget()
        f_menon = QFormLayout(w_menon)
        f_menon.setContentsMargins(0, 0, 0, 0)
        self.menon_refining = QCheckBox()
        self.menon_refining.setChecked(DEMOSAIC_OPTIONS["menon2007"]["refining"].default)
        self.menon_refining.toggled.connect(self._sync_to_state)
        f_menon.addRow(self.menon_refining)
        self._add_page("menon2007", w_menon)

        # mlri: radius, regularization
        w_mlri = QWidget()
        f_mlri = QFormLayout(w_mlri)
        f_mlri.setContentsMargins(0, 0, 0, 0)
        self.mlri_radius = QSpinBox()
        _configure(self.mlri_radius, "mlri", "radius")
        self.mlri_reg = QDoubleSpinBox()
        self.mlri_reg.setDecimals(10)  # the default is 1e-10
        self.mlri_reg.setStepType(QDoubleSpinBox.StepType.AdaptiveDecimalStepType)
        _configure(self.mlri_reg, "mlri", "regularization")
        self.mlri_radius.valueChanged.connect(self._sync_to_state)
        self.mlri_reg.valueChanged.connect(self._sync_to_state)
        self.mlri_radius_lbl = QLabel()
        self.mlri_reg_lbl = QLabel()
        f_mlri.addRow(self.mlri_radius_lbl, self.mlri_radius)
        f_mlri.addRow(self.mlri_reg_lbl, self.mlri_reg)
        self._add_page("mlri", w_mlri)

        # dlmmse2005: sigma, noise_variance
        w_dl = QWidget()
        f_dl = QFormLayout(w_dl)
        f_dl.setContentsMargins(0, 0, 0, 0)
        self.dl_sigma = QDoubleSpinBox()
        _configure(self.dl_sigma, "dlmmse2005", "sigma")
        self.dl_noise_var = QDoubleSpinBox()
        self.dl_noise_var.setDecimals(10)
        self.dl_noise_var.setStepType(QDoubleSpinBox.StepType.AdaptiveDecimalStepType)
        _configure(self.dl_noise_var, "dlmmse2005", "noise_variance")
        self.dl_noise_var.setValue(_NOISE_VARIANCE_START)
        self.dl_noise_var.setEnabled(False)
        self.dl_noise_auto = QCheckBox()
        self.dl_noise_auto.setChecked(True)
        self.dl_noise_auto.toggled.connect(self._on_noise_auto)
        self.dl_sigma.valueChanged.connect(self._sync_to_state)
        self.dl_noise_var.valueChanged.connect(self._sync_to_state)
        self.dl_noise_lbl = QLabel()
        f_dl.addRow("Sigma:", self.dl_sigma)
        f_dl.addRow(self.dl_noise_auto)
        f_dl.addRow(self.dl_noise_lbl, self.dl_noise_var)
        self._add_page("dlmmse2005", w_dl)

        # ari: iterations, regularization
        w_ari = QWidget()
        f_ari = QFormLayout(w_ari)
        f_ari.setContentsMargins(0, 0, 0, 0)
        self.ari_iters = QSpinBox()
        _configure(self.ari_iters, "ari", "iterations")
        self.ari_reg = QDoubleSpinBox()
        self.ari_reg.setDecimals(10)
        self.ari_reg.setStepType(QDoubleSpinBox.StepType.AdaptiveDecimalStepType)
        _configure(self.ari_reg, "ari", "regularization")
        self.ari_iters.valueChanged.connect(self._sync_to_state)
        self.ari_reg.valueChanged.connect(self._sync_to_state)
        self.ari_iters_lbl = QLabel()
        self.ari_reg_lbl = QLabel()
        f_ari.addRow(self.ari_iters_lbl, self.ari_iters)
        f_ari.addRow(self.ari_reg_lbl, self.ari_reg)
        self._add_page("ari", w_ari)

        # dcb: iterations
        w_dcb = QWidget()
        f_dcb = QFormLayout(w_dcb)
        f_dcb.setContentsMargins(0, 0, 0, 0)
        self.dcb_iters = QSpinBox()
        _configure(self.dcb_iters, "dcb", "iterations")
        self.dcb_iters.valueChanged.connect(self._sync_to_state)
        self.dcb_iters_lbl = QLabel()
        f_dcb.addRow(self.dcb_iters_lbl, self.dcb_iters)
        self._add_page("dcb", w_dcb)

        # vng4: k1, k2
        w_vng = QWidget()
        f_vng = QFormLayout(w_vng)
        f_vng.setContentsMargins(0, 0, 0, 0)
        self.vng_k1 = QDoubleSpinBox()
        _configure(self.vng_k1, "vng4", "k1")
        self.vng_k2 = QDoubleSpinBox()
        _configure(self.vng_k2, "vng4", "k2")
        self.vng_k1.valueChanged.connect(self._sync_to_state)
        self.vng_k2.valueChanged.connect(self._sync_to_state)
        f_vng.addRow("k1:", self.vng_k1)
        f_vng.addRow("k2:", self.vng_k2)
        self._add_page("vng4", w_vng)

    def sync_from_state(self) -> None:
        """Show what the engine will use, for recipes and agent changes."""
        p = self._state.params
        used = effective_options(p.demosaicing, p.demosaicing_params)
        controls: dict[str, dict[str, QCheckBox | QSpinBox | QDoubleSpinBox]] = {
            "superpixel": {"strict": self.sp_strict},
            "menon2007": {"refining": self.menon_refining},
            "mlri": {"radius": self.mlri_radius, "regularization": self.mlri_reg},
            "dlmmse2005": {"sigma": self.dl_sigma, "noise_variance": self.dl_noise_var},
            "ari": {"iterations": self.ari_iters, "regularization": self.ari_reg},
            "dcb": {"iterations": self.dcb_iters},
            "vng4": {"k1": self.vng_k1, "k2": self.vng_k2},
        }
        with QSignalBlocker(self.algo_combo):
            self.algo_combo.setCurrentIndex(self.algo_combo.findData(p.demosaicing))
        self.params_stack.setCurrentIndex(self._page_index.get(p.demosaicing, 0))
        for name, control in controls.get(p.demosaicing, {}).items():
            value = used[name]
            with QSignalBlocker(control):
                if isinstance(control, QCheckBox):
                    control.setChecked(bool(value))
                elif value is not None:
                    control.setValue(value)
        if p.demosaicing == "dlmmse2005":
            estimated = used["noise_variance"] is None
            with QSignalBlocker(self.dl_noise_auto):
                self.dl_noise_auto.setChecked(estimated)
            self.dl_noise_var.setEnabled(not estimated)

    def _on_noise_auto(self, estimated: bool) -> None:
        self.dl_noise_var.setEnabled(not estimated)
        self._sync_to_state()

    def _on_algo_changed(self) -> None:
        algo_id = str(self.algo_combo.currentData())
        idx = self._page_index.get(algo_id, 0)
        self.params_stack.setCurrentIndex(idx)
        self._sync_to_state()

    def _sync_to_state(self) -> None:
        algo_id = str(self.algo_combo.currentData())
        extra: dict[str, Any] = {}
        if algo_id == "superpixel":
            extra["strict"] = self.sp_strict.isChecked()
        elif algo_id == "menon2007":
            extra["refining"] = self.menon_refining.isChecked()
        elif algo_id == "mlri":
            extra["radius"] = self.mlri_radius.value()
            extra["regularization"] = self.mlri_reg.value()
        elif algo_id == "dlmmse2005":
            extra["sigma"] = self.dl_sigma.value()
            if not self.dl_noise_auto.isChecked():  # absent: the engine estimates it
                extra["noise_variance"] = self.dl_noise_var.value()
        elif algo_id == "ari":
            extra["iterations"] = self.ari_iters.value()
            extra["regularization"] = self.ari_reg.value()
        elif algo_id == "dcb":
            extra["iterations"] = self.dcb_iters.value()
        elif algo_id == "vng4":
            extra["k1"] = self.vng_k1.value()
            extra["k2"] = self.vng_k2.value()

        self._state.params.demosaicing = algo_id
        self._state.params.demosaicing_params = extra
        self._state.notify_params_changed(refresh_preview=False)
