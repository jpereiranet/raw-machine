"""Accordion section: Demosaicing algorithm selector and dynamic per-algorithm parameters."""

from __future__ import annotations

from typing import Any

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

DEMOSAIC_ALGORITHMS: tuple[tuple[str, str], ...] = (
    ("malvar2004", "Malvar-He-Cutler (2004) — Lineal"),
    ("bilinear", "Bilineal — Rápido lineal"),
    ("superpixel", "Superpixel 2×2 — Mitad de resolución"),
    ("menon2007", "Menon (2007) — DDFAPD"),
    ("mlri", "MLRI — Residual minimizado"),
    ("dlmmse2005", "DLMMSE (2005) — Direccional LMMSE"),
    ("ari", "ARI — Iterativo residual adaptativo"),
    ("dcb", "DCB — Color Bilinear + refinamiento"),
    ("ahd", "AHD — Homogeneidad adaptativa"),
    ("vng4", "VNG4 — Gradientes variables"),
)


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
        self.algo_combo = QComboBox()
        for algo_id, label in DEMOSAIC_ALGORITHMS:
            self.algo_combo.addItem(label, algo_id)
        top_form.addRow("Algoritmo:", self.algo_combo)
        root.addLayout(top_form)

        self.params_stack = QStackedWidget()
        root.addWidget(self.params_stack)

        self._build_pages()
        self.algo_combo.currentIndexChanged.connect(self._on_algo_changed)

    def _add_page(self, algo_id: str, widget: QWidget) -> None:
        idx = self.params_stack.addWidget(widget)
        self._page_index[algo_id] = idx

    def _empty_page(self, note: str) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(note)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #9ca3af; font-size: 11px;")
        lay.addWidget(lbl)
        return w

    def _build_pages(self) -> None:
        self._add_page("malvar2004", self._empty_page("Sin parámetros adicionales."))
        self._add_page("bilinear", self._empty_page("Sin parámetros adicionales."))
        self._add_page("ahd", self._empty_page("Usa matriz/blanco auxiliar por defecto."))

        # superpixel: strict
        w_sp = QWidget()
        f_sp = QFormLayout(w_sp)
        f_sp.setContentsMargins(0, 0, 0, 0)
        self.sp_strict = QCheckBox("Modo estricto (strict)")
        self.sp_strict.setChecked(True)
        self.sp_strict.toggled.connect(self._sync_to_state)
        f_sp.addRow(self.sp_strict)
        self._add_page("superpixel", w_sp)

        # menon2007: refining
        w_menon = QWidget()
        f_menon = QFormLayout(w_menon)
        f_menon.setContentsMargins(0, 0, 0, 0)
        self.menon_refining = QCheckBox("Refinamiento direccional (refining)")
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
        f_mlri.addRow("Radio:", self.mlri_radius)
        f_mlri.addRow("Regularización:", self.mlri_reg)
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
        f_dl.addRow("Sigma:", self.dl_sigma)
        f_dl.addRow("Varianza ruido:", self.dl_noise_var)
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
        f_ari.addRow("Iteraciones:", self.ari_iters)
        f_ari.addRow("Regularización:", self.ari_reg)
        self._add_page("ari", w_ari)

        # dcb: iterations
        w_dcb = QWidget()
        f_dcb = QFormLayout(w_dcb)
        f_dcb.setContentsMargins(0, 0, 0, 0)
        self.dcb_iters = QSpinBox()
        self.dcb_iters.setRange(0, 10)
        self.dcb_iters.setValue(1)
        self.dcb_iters.valueChanged.connect(self._sync_to_state)
        f_dcb.addRow("Iteraciones:", self.dcb_iters)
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
