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

_CTX = "DemosaicingSection"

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
        self.sp_strict.setChecked(True)
        self.sp_strict.toggled.connect(self._sync_to_state)
        f_sp.addRow(self.sp_strict)
        self._add_page("superpixel", w_sp)

        # menon2007: refining
        w_menon = QWidget()
        f_menon = QFormLayout(w_menon)
        f_menon.setContentsMargins(0, 0, 0, 0)
        self.menon_refining = QCheckBox()
        self.menon_refining.setChecked(True)
        self.menon_refining.toggled.connect(self._sync_to_state)
        f_menon.addRow(self.menon_refining)
        self._add_page("menon2007", w_menon)

        # mlri: radius, regularization
        w_mlri = QWidget()
        f_mlri = QFormLayout(w_mlri)
        f_mlri.setContentsMargins(0, 0, 0, 0)
        self.mlri_radius = QSpinBox()
        self.mlri_radius.setRange(1, 8)
        self.mlri_radius.setValue(2)
        self.mlri_reg = QDoubleSpinBox()
        self.mlri_reg.setDecimals(6)
        self.mlri_reg.setRange(1e-7, 1.0)
        self.mlri_reg.setValue(1e-4)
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
        self.dl_sigma.setRange(0.1, 10.0)
        self.dl_sigma.setValue(2.0)
        self.dl_noise_var = QDoubleSpinBox()
        self.dl_noise_var.setDecimals(6)
        self.dl_noise_var.setRange(0.0, 1.0)
        self.dl_noise_var.setValue(0.0)
        self.dl_sigma.valueChanged.connect(self._sync_to_state)
        self.dl_noise_var.valueChanged.connect(self._sync_to_state)
        self.dl_noise_lbl = QLabel()
        f_dl.addRow("Sigma:", self.dl_sigma)
        f_dl.addRow(self.dl_noise_lbl, self.dl_noise_var)
        self._add_page("dlmmse2005", w_dl)

        # ari: iterations, regularization
        w_ari = QWidget()
        f_ari = QFormLayout(w_ari)
        f_ari.setContentsMargins(0, 0, 0, 0)
        self.ari_iters = QSpinBox()
        self.ari_iters.setRange(1, 20)
        self.ari_iters.setValue(2)
        self.ari_reg = QDoubleSpinBox()
        self.ari_reg.setDecimals(6)
        self.ari_reg.setRange(1e-7, 1.0)
        self.ari_reg.setValue(1e-4)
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
        self.dcb_iters.setRange(0, 10)
        self.dcb_iters.setValue(1)
        self.dcb_iters.valueChanged.connect(self._sync_to_state)
        self.dcb_iters_lbl = QLabel()
        f_dcb.addRow(self.dcb_iters_lbl, self.dcb_iters)
        self._add_page("dcb", w_dcb)

        # vng4: k1, k2
        w_vng = QWidget()
        f_vng = QFormLayout(w_vng)
        f_vng.setContentsMargins(0, 0, 0, 0)
        self.vng_k1 = QDoubleSpinBox()
        self.vng_k1.setRange(0.1, 10.0)
        self.vng_k1.setValue(1.5)
        self.vng_k2 = QDoubleSpinBox()
        self.vng_k2.setRange(0.0, 10.0)
        self.vng_k2.setValue(0.5)
        self.vng_k1.valueChanged.connect(self._sync_to_state)
        self.vng_k2.valueChanged.connect(self._sync_to_state)
        f_vng.addRow("k1:", self.vng_k1)
        f_vng.addRow("k2:", self.vng_k2)
        self._add_page("vng4", w_vng)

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
