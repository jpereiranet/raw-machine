"""Modal batch configuration dialog and non-modal background progress dialog."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QSignalBlocker
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.batch import (
    DEFAULT_RAW_EXTENSIONS,
    BatchExecutionSpec,
    BatchInputSpec,
    BatchJobSpec,
    BatchOutputSpec,
    BatchPolicySpec,
    BatchProgressSnapshot,
    BatchProxySpec,
    BatchResampleSpec,
    audit_batch,
    discover_raw_files,
    load_and_validate_batch_recipe,
)
from scientific_raw.calibration import load_manifest_json
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.execution.device import compute_device
from scientific_raw.execution.workers import recommended_batch_workers
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui
from scientific_raw.provenance.develop_recipe import read_recipe, recipe_binding
from scientific_raw.workflows.pipeline import inspect_raw_service

_CTX = "BatchDialog"


class BatchConfigDialog(QDialog):
    """Modal configuration dialog for batch RAW processing."""

    def __init__(
        self,
        state: GuiSessionState,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._state = state
        self._accepted_spec: BatchJobSpec | None = None
        self._user_toggled_proxy = False
        self._recipe_paths: list[Path] = []
        self.resize(680, 740)

        outer = QVBoxLayout(self)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(10)

        # 1. Recipe group
        self.recipe_group = bind_ui_id(QGroupBox(), "batch.recipe_group")
        recipe_form = QFormLayout(self.recipe_group)
        recipe_row = QHBoxLayout()
        self.recipe_combo = bind_ui_id(QComboBox(), "batch.recipe_combo")
        self.recipe_browse_btn = bind_ui_id(QPushButton(), "batch.recipe_browse_btn")
        recipe_row.addWidget(self.recipe_combo, 1)
        recipe_row.addWidget(self.recipe_browse_btn)
        self.recipe_lbl = QLabel()
        recipe_form.addRow(self.recipe_lbl, recipe_row)

        self.recipe_none_warn = bind_ui_id(QLabel(), "batch.recipe_none_warn")
        self.recipe_none_warn.setWordWrap(True)
        self.recipe_none_warn.setStyleSheet("color: #fbbf24;")
        self.recipe_none_warn.hide()
        recipe_form.addRow(self.recipe_none_warn)

        self.recipe_summary_lbl = bind_ui_id(QLabel(), "batch.recipe_summary_lbl")
        self.recipe_summary_lbl.setWordWrap(True)
        self.recipe_summary_lbl.setStyleSheet("color: #cbd5e1; font-size: 11px;")
        recipe_form.addRow(self.recipe_summary_lbl)

        self.manifest_noise_warn = bind_ui_id(QLabel(), "batch.manifest_noise_warn")
        self.manifest_noise_warn.setWordWrap(True)
        self.manifest_noise_warn.setStyleSheet("color: #fbbf24; font-weight: 600;")
        self.manifest_noise_warn.hide()
        recipe_form.addRow(self.manifest_noise_warn)
        layout.addWidget(self.recipe_group)

        # 2. Input & Output directories group
        self.io_group = bind_ui_id(QGroupBox(), "batch.io_group")
        io_form = QFormLayout(self.io_group)

        in_row = QHBoxLayout()
        self.input_dir_edit = bind_ui_id(QLineEdit(), "batch.input_dir_edit")
        self.input_browse_btn = bind_ui_id(QPushButton(), "batch.input_browse_btn")
        in_row.addWidget(self.input_dir_edit, 1)
        in_row.addWidget(self.input_browse_btn)
        self.input_dir_lbl = QLabel()
        io_form.addRow(self.input_dir_lbl, in_row)

        self.recursive_chk = bind_ui_id(QCheckBox(), "batch.recursive_chk")
        self.raw_count_lbl = bind_ui_id(QLabel(), "batch.raw_count_lbl")
        self.raw_count_lbl.setStyleSheet("color: #9ca3af;")
        rec_row = QHBoxLayout()
        rec_row.addWidget(self.recursive_chk)
        rec_row.addStretch(1)
        rec_row.addWidget(self.raw_count_lbl)
        io_form.addRow("", rec_row)

        out_row = QHBoxLayout()
        self.output_dir_edit = bind_ui_id(QLineEdit(), "batch.output_dir_edit")
        self.output_browse_btn = bind_ui_id(QPushButton(), "batch.output_browse_btn")
        out_row.addWidget(self.output_dir_edit, 1)
        out_row.addWidget(self.output_browse_btn)
        self.output_dir_lbl = QLabel()
        io_form.addRow(self.output_dir_lbl, out_row)

        self.collision_lbl = QLabel()
        self.collision_combo = bind_ui_id(QComboBox(), "batch.collision_combo")
        self.collision_combo.addItem("", "skip")
        self.collision_combo.addItem("", "overwrite")
        self.collision_combo.addItem("", "suffix")
        io_form.addRow(self.collision_lbl, self.collision_combo)
        layout.addWidget(self.io_group)

        # 3. Output format & Downsampling group
        self.output_group = bind_ui_id(QGroupBox(), "batch.output_group")
        out_form = QFormLayout(self.output_group)
        self.format_lbl = QLabel()
        self.format_combo = bind_ui_id(QComboBox(), "batch.format_combo")
        self.format_combo.addItem("TIFF (*.tif)", "tiff")
        self.format_combo.addItem("JPEG (*.jpg)", "jpeg")
        out_form.addRow(self.format_lbl, self.format_combo)

        self.cs_lbl = QLabel()
        self.cs_combo = bind_ui_id(QComboBox(), "batch.cs_combo")
        self.cs_combo.addItem("", "xyz_d50")
        self.cs_combo.addItem("sRGB (TRC)", "srgb")
        self.cs_combo.addItem("", "srgb_linear")
        self.cs_combo.addItem("Adobe RGB (1998)", "adobe_rgb")
        self.cs_combo.addItem("", "adobe_rgb_linear")
        self.cs_combo.addItem("ProPhoto RGB (ROMM)", "prophoto")
        self.cs_combo.addItem("", "prophoto_linear")
        out_form.addRow(self.cs_lbl, self.cs_combo)

        self.encoding_lbl = QLabel()
        self.encoding_combo = bind_ui_id(QComboBox(), "batch.encoding_combo")
        self.encoding_combo.addItem("", "float32")
        self.encoding_combo.addItem("", "uint16")
        out_form.addRow(self.encoding_lbl, self.encoding_combo)

        self.quality_lbl = QLabel()
        self.quality_spin = bind_ui_id(QSpinBox(), "batch.quality_spin")
        self.quality_spin.setRange(1, 100)
        self.quality_spin.setValue(95)
        self.quality_spin.setSuffix("%")
        out_form.addRow(self.quality_lbl, self.quality_spin)

        self.resample_chk = bind_ui_id(QCheckBox(), "batch.resample_chk")
        out_form.addRow(self.resample_chk)

        self.resample_mode_lbl = QLabel()
        self.resample_mode_combo = bind_ui_id(QComboBox(), "batch.resample_mode_combo")
        self.resample_mode_combo.addItem("", "factor")
        self.resample_mode_combo.addItem("", "max_edge")
        out_form.addRow(self.resample_mode_lbl, self.resample_mode_combo)

        self.resample_val_lbl = QLabel()
        res_val_row = QHBoxLayout()
        self.resample_factor_spin = bind_ui_id(QDoubleSpinBox(), "batch.resample_factor_spin")
        self.resample_factor_spin.setRange(0.05, 1.0)
        self.resample_factor_spin.setSingleStep(0.05)
        self.resample_factor_spin.setValue(0.5)
        self.resample_max_edge_spin = bind_ui_id(QSpinBox(), "batch.resample_max_edge_spin")
        self.resample_max_edge_spin.setRange(64, 32768)
        self.resample_max_edge_spin.setValue(2048)
        self.resample_max_edge_spin.setSuffix(" px")
        self.resample_max_edge_spin.hide()
        res_val_row.addWidget(self.resample_factor_spin)
        res_val_row.addWidget(self.resample_max_edge_spin)
        out_form.addRow(self.resample_val_lbl, res_val_row)

        self.resample_method_lbl = QLabel()
        self.resample_method_combo = bind_ui_id(QComboBox(), "batch.resample_method_combo")
        self.resample_method_combo.addItem("", "area")
        self.resample_method_combo.addItem("", "lanczos3")
        self.resample_method_combo.addItem("", "bilinear")
        out_form.addRow(self.resample_method_lbl, self.resample_method_combo)
        layout.addWidget(self.output_group)

        # 4. Proxy JPEG group
        self.proxy_group = bind_ui_id(QGroupBox(), "batch.proxy_group")
        proxy_form = QFormLayout(self.proxy_group)
        self.proxy_chk = bind_ui_id(QCheckBox(), "batch.proxy_chk")
        proxy_form.addRow(self.proxy_chk)

        self.proxy_mode_lbl = QLabel()
        self.proxy_mode_combo = bind_ui_id(QComboBox(), "batch.proxy_mode_combo")
        self.proxy_mode_combo.addItem("", "match_1to1")
        self.proxy_mode_combo.addItem("", "max_edge")
        self.proxy_mode_combo.addItem("", "factor")
        proxy_form.addRow(self.proxy_mode_lbl, self.proxy_mode_combo)

        self.proxy_size_lbl = QLabel()
        psize_row = QHBoxLayout()
        self.proxy_max_edge_spin = bind_ui_id(QSpinBox(), "batch.proxy_max_edge_spin")
        self.proxy_max_edge_spin.setRange(64, 32768)
        self.proxy_max_edge_spin.setValue(2048)
        self.proxy_max_edge_spin.setSuffix(" px")
        self.proxy_factor_spin = bind_ui_id(QDoubleSpinBox(), "batch.proxy_factor_spin")
        self.proxy_factor_spin.setRange(0.05, 1.0)
        self.proxy_factor_spin.setSingleStep(0.05)
        self.proxy_factor_spin.setValue(0.5)
        psize_row.addWidget(self.proxy_max_edge_spin)
        psize_row.addWidget(self.proxy_factor_spin)
        proxy_form.addRow(self.proxy_size_lbl, psize_row)

        self.proxy_quality_lbl = QLabel()
        self.proxy_quality_spin = bind_ui_id(QSpinBox(), "batch.proxy_quality_spin")
        self.proxy_quality_spin.setRange(1, 100)
        self.proxy_quality_spin.setValue(85)
        self.proxy_quality_spin.setSuffix("%")
        proxy_form.addRow(self.proxy_quality_lbl, self.proxy_quality_spin)

        self.proxy_subfolder_lbl = QLabel()
        self.proxy_subfolder_edit = bind_ui_id(QLineEdit("proxies"), "batch.proxy_subfolder_edit")
        proxy_form.addRow(self.proxy_subfolder_lbl, self.proxy_subfolder_edit)

        self.proxy_exif_chk = bind_ui_id(QCheckBox(), "batch.proxy_exif_chk")
        self.proxy_exif_chk.setChecked(True)
        proxy_form.addRow(self.proxy_exif_chk)
        layout.addWidget(self.proxy_group)

        # 5. Transfer & Noise Policies group
        self.policy_group = bind_ui_id(QGroupBox(), "batch.policy_group")
        pol_form = QFormLayout(self.policy_group)
        self.accept_deviations_chk = bind_ui_id(QCheckBox(), "batch.accept_deviations_chk")
        self.accept_deviations_chk.setChecked(True)
        pol_form.addRow(self.accept_deviations_chk)
        self.apply_crop_chk = bind_ui_id(QCheckBox(), "batch.apply_crop_chk")
        pol_form.addRow(self.apply_crop_chk)

        self.mismatch_lbl = QLabel()
        self.mismatch_combo = bind_ui_id(QComboBox(), "batch.mismatch_combo")
        self.mismatch_combo.addItem("", "authorize_same_camera")
        self.mismatch_combo.addItem("", "skip")
        self.mismatch_combo.addItem("", "abort")
        pol_form.addRow(self.mismatch_lbl, self.mismatch_combo)

        self.noise_policy_lbl = QLabel()
        self.noise_policy_combo = bind_ui_id(QComboBox(), "batch.noise_policy_combo")
        self.noise_policy_combo.addItem("", "reject")
        self.noise_policy_combo.addItem("", "fallback_auto")
        self.noise_policy_combo.addItem("", "disable")
        self.noise_policy_combo.setCurrentIndex(self.noise_policy_combo.findData("disable"))
        pol_form.addRow(self.noise_policy_lbl, self.noise_policy_combo)

        self.workers_lbl = QLabel()
        self.workers_spin = bind_ui_id(QSpinBox(), "batch.workers_spin")
        self.workers_spin.setRange(0, 8)  # 0 = automatic, from free RAM and image size
        pol_form.addRow(self.workers_lbl, self.workers_spin)

        layout.addWidget(self.policy_group)

        # 6. Audit summary
        self.audit_view = bind_ui_id(QPlainTextEdit(), "batch.audit_view")
        self.audit_view.setReadOnly(True)
        self.audit_view.setMaximumHeight(120)
        layout.addWidget(self.audit_view)

        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        # Footer action buttons
        btn_row = QHBoxLayout()
        self.audit_btn = bind_ui_id(QPushButton(), "batch.audit_btn")
        self.export_spec_btn = bind_ui_id(QPushButton(), "batch.export_spec_btn")
        self.run_btn = bind_ui_id(QPushButton(), "batch.run_btn")
        self.run_btn.setStyleSheet(
            "QPushButton { background-color: #2a82da; color: #ffffff; font-weight: 600; padding: 6px 12px; }"
        )
        self.cancel_btn = bind_ui_id(QPushButton(), "batch.cancel_btn")
        btn_row.addWidget(self.audit_btn)
        btn_row.addWidget(self.export_spec_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.run_btn)
        outer.addLayout(btn_row)

        self._connect_signals()
        self.retranslate_ui()
        self._populate_initial_defaults()
        self._sync_resample_controls()
        self._sync_proxy_controls()
        self._sync_output_controls(auto_proxy=True)

    @property
    def accepted_spec(self) -> BatchJobSpec | None:
        return self._accepted_spec

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr_ui(_CTX, "batch.dialog.window_title", "Batch Processing"))
        self.recipe_group.setTitle(
            tr_ui(_CTX, "batch.recipe_group", "1. Processing Recipe (.recipe)")
        )
        self.recipe_lbl.setText(tr_ui(_CTX, "batch.recipe_lbl", "Recipe:"))
        self.recipe_browse_btn.setText(tr_ui(_CTX, "batch.recipe_browse_btn", "Browse..."))
        self.recipe_none_warn.setText(
            tr_ui(
                _CTX,
                "batch.recipe_none_warn",
                "No .recipe files found in the active RAW directory. Use Browse... to choose one.",
            )
        )
        self.io_group.setTitle(tr_ui(_CTX, "batch.io_group", "2. Input & Output Folders"))
        self.input_dir_lbl.setText(tr_ui(_CTX, "batch.input_dir_lbl", "Input folder:"))
        self.input_browse_btn.setText(tr_ui(_CTX, "batch.input_browse_btn", "Browse..."))
        self.recursive_chk.setText(tr_ui(_CTX, "batch.recursive_chk", "Include subfolders"))
        self.output_dir_lbl.setText(tr_ui(_CTX, "batch.output_dir_lbl", "Output folder:"))
        self.output_browse_btn.setText(tr_ui(_CTX, "batch.output_browse_btn", "Browse..."))
        self.collision_lbl.setText(tr_ui(_CTX, "batch.collision_lbl", "If output exists:"))
        with QSignalBlocker(self.collision_combo):
            self.collision_combo.setItemText(
                0, tr_ui(_CTX, "batch.collision_combo.opt_skip", "Skip existing")
            )
            self.collision_combo.setItemText(
                1, tr_ui(_CTX, "batch.collision_combo.opt_overwrite", "Overwrite")
            )
            self.collision_combo.setItemText(
                2, tr_ui(_CTX, "batch.collision_combo.opt_suffix", "Add suffix (_1, _2...)")
            )

        self.output_group.setTitle(
            tr_ui(_CTX, "batch.output_group", "3. Master Output & Resampling")
        )
        self.format_lbl.setText(tr_ui(_CTX, "batch.format_lbl", "Format:"))
        self.cs_lbl.setText(tr_ui(_CTX, "batch.cs_lbl", "Color space:"))
        with QSignalBlocker(self.cs_combo):
            self.cs_combo.setItemText(
                0, tr_ui(_CTX, "batch.cs_combo.opt_xyz_d50", "XYZ D50 (scientific)")
            )
            self.cs_combo.setItemText(
                2, tr_ui(_CTX, "batch.cs_combo.opt_srgb_linear", "sRGB Linear")
            )
            self.cs_combo.setItemText(
                4, tr_ui(_CTX, "batch.cs_combo.opt_adobe_linear", "Adobe RGB Linear")
            )
            self.cs_combo.setItemText(
                6, tr_ui(_CTX, "batch.cs_combo.opt_prophoto_linear", "ProPhoto RGB Linear")
            )
        self.encoding_lbl.setText(tr_ui(_CTX, "batch.encoding_lbl", "Bit depth:"))
        with QSignalBlocker(self.encoding_combo):
            self.encoding_combo.setItemText(
                0, tr_ui(_CTX, "batch.encoding_combo.opt_float32", "32-bit float (float32)")
            )
            self.encoding_combo.setItemText(
                1, tr_ui(_CTX, "batch.encoding_combo.opt_uint16", "16-bit integer (uint16)")
            )
        self.quality_lbl.setText(tr_ui(_CTX, "batch.quality_lbl", "JPEG quality:"))
        self.resample_chk.setText(tr_ui(_CTX, "batch.resample_chk", "Enable linear downsampling"))
        self.resample_mode_lbl.setText(tr_ui(_CTX, "batch.resample_mode_lbl", "Downsample mode:"))
        with QSignalBlocker(self.resample_mode_combo):
            self.resample_mode_combo.setItemText(
                0, tr_ui(_CTX, "batch.resample_mode_combo.opt_factor", "Scale factor (0..1]")
            )
            self.resample_mode_combo.setItemText(
                1, tr_ui(_CTX, "batch.resample_mode_combo.opt_max_edge", "Max long edge (px)")
            )
        self.resample_val_lbl.setText(tr_ui(_CTX, "batch.resample_val_lbl", "Target size:"))
        self.resample_method_lbl.setText(
            tr_ui(_CTX, "batch.resample_method_lbl", "Resample filter:")
        )
        with QSignalBlocker(self.resample_method_combo):
            self.resample_method_combo.setItemText(
                0, tr_ui(_CTX, "batch.resample_method_combo.opt_area", "Area (box average)")
            )
            self.resample_method_combo.setItemText(
                1, tr_ui(_CTX, "batch.resample_method_combo.opt_lanczos3", "Lanczos-3")
            )
            self.resample_method_combo.setItemText(
                2, tr_ui(_CTX, "batch.resample_method_combo.opt_bilinear", "Bilinear")
            )

        self.proxy_group.setTitle(tr_ui(_CTX, "batch.proxy_group", "4. Parallel sRGB JPEG Proxy"))
        self.proxy_chk.setText(tr_ui(_CTX, "batch.proxy_chk", "Generate JPEG proxies"))
        self.proxy_mode_lbl.setText(tr_ui(_CTX, "batch.proxy_mode_lbl", "Proxy resolution:"))
        with QSignalBlocker(self.proxy_mode_combo):
            self.proxy_mode_combo.setItemText(
                0, tr_ui(_CTX, "batch.proxy_mode_combo.opt_1to1", "1:1 (same pixel size as master)")
            )
            self.proxy_mode_combo.setItemText(
                1, tr_ui(_CTX, "batch.proxy_mode_combo.opt_max_edge", "Downsampled (max edge px)")
            )
            self.proxy_mode_combo.setItemText(
                2, tr_ui(_CTX, "batch.proxy_mode_combo.opt_factor", "Downsampled (scale factor)")
            )
        self.proxy_size_lbl.setText(tr_ui(_CTX, "batch.proxy_size_lbl", "Proxy target:"))
        self.proxy_quality_lbl.setText(
            tr_ui(_CTX, "batch.proxy_quality_lbl", "Proxy JPEG quality:")
        )
        self.proxy_subfolder_lbl.setText(
            tr_ui(_CTX, "batch.proxy_subfolder_lbl", "Proxy subfolder:")
        )
        self.proxy_exif_chk.setText(
            tr_ui(_CTX, "batch.proxy_exif_chk", "Embed basic EXIF metadata in proxy JPEG")
        )

        self.policy_group.setTitle(
            tr_ui(_CTX, "batch.policy_group", "5. Transfer Authorization & Noise Policy")
        )
        self.accept_deviations_chk.setText(
            tr_ui(
                _CTX,
                "batch.accept_deviations_chk",
                "Accept recipe transfer to matching-camera captures (deviations acknowledged)",
            )
        )
        self.apply_crop_chk.setText(
            tr_ui(
                _CTX,
                "batch.apply_crop_chk",
                "Apply the recipe crop to other captures of the same sensor size",
            )
        )
        self.mismatch_lbl.setText(tr_ui(_CTX, "batch.mismatch_lbl", "On capture mismatch:"))
        with QSignalBlocker(self.mismatch_combo):
            self.mismatch_combo.setItemText(
                0,
                tr_ui(
                    _CTX, "batch.mismatch_combo.opt_same_cam", "Authorize same camera, skip others"
                ),
            )
            self.mismatch_combo.setItemText(
                1, tr_ui(_CTX, "batch.mismatch_combo.opt_skip", "Skip mismatched captures")
            )
            self.mismatch_combo.setItemText(
                2, tr_ui(_CTX, "batch.mismatch_combo.opt_abort", "Abort batch on mismatch")
            )
        self.noise_policy_lbl.setText(
            tr_ui(_CTX, "batch.noise_policy_lbl", "If recipe uses MANIFEST noise:")
        )
        self.workers_lbl.setText(tr_ui(_CTX, "batch.workers_lbl", "Parallel files:"))
        self.workers_spin.setSpecialValueText(tr_ui(_CTX, "batch.workers_spin.opt_auto", "Auto"))
        self.workers_spin.setToolTip(
            tr_ui(
                _CTX,
                "batch.workers_spin.tooltip",
                "RAW files developed at the same time. "
                "Auto chooses from free RAM and the size of the first RAW.",
            )
        )
        with QSignalBlocker(self.noise_policy_combo):
            self.noise_policy_combo.setItemText(
                0, tr_ui(_CTX, "batch.noise_policy_combo.opt_reject", "Reject other captures")
            )
            self.noise_policy_combo.setItemText(
                1, tr_ui(_CTX, "batch.noise_policy_combo.opt_auto", "Fallback to AUTO noise")
            )
            self.noise_policy_combo.setItemText(
                2, tr_ui(_CTX, "batch.noise_policy_combo.opt_disable", "Disable denoising")
            )

        self.audit_view.setPlaceholderText(
            tr_ui(
                _CTX,
                "batch.audit_placeholder",
                "Click 'Audit Batch' to check camera compatibility and policies before starting.",
            )
        )
        self.audit_btn.setText(tr_ui(_CTX, "batch.audit_btn", "Audit Batch"))
        self.export_spec_btn.setText(tr_ui(_CTX, "batch.export_spec_btn", "Export Job JSON..."))
        self.run_btn.setText(tr_ui(_CTX, "batch.run_btn", "Run in Background"))
        self.cancel_btn.setText(tr_ui(_CTX, "batch.cancel_btn", "Cancel"))
        self._refresh_raw_count()

    def _connect_signals(self) -> None:
        self.recipe_combo.currentIndexChanged.connect(self._on_recipe_changed)
        self.recipe_browse_btn.clicked.connect(self._browse_recipe)
        self.input_browse_btn.clicked.connect(self._browse_input_dir)
        self.output_browse_btn.clicked.connect(self._browse_output_dir)
        self.input_dir_edit.textChanged.connect(self._refresh_raw_count)
        self.recursive_chk.toggled.connect(self._refresh_raw_count)
        self.format_combo.currentIndexChanged.connect(
            lambda: self._sync_output_controls(auto_proxy=True)
        )
        self.cs_combo.currentIndexChanged.connect(
            lambda: self._sync_output_controls(auto_proxy=True)
        )
        self.resample_chk.toggled.connect(self._sync_resample_controls)
        self.resample_mode_combo.currentIndexChanged.connect(self._sync_resample_controls)
        self.proxy_chk.clicked.connect(self._on_proxy_user_clicked)
        self.proxy_chk.toggled.connect(self._sync_proxy_controls)
        self.proxy_mode_combo.currentIndexChanged.connect(self._sync_proxy_controls)
        self.audit_btn.clicked.connect(self._on_audit_clicked)
        self.export_spec_btn.clicked.connect(self._on_export_spec_clicked)
        self.run_btn.clicked.connect(self._on_run_clicked)
        self.cancel_btn.clicked.connect(self.reject)

    def _on_proxy_user_clicked(self) -> None:
        self._user_toggled_proxy = True

    def _populate_initial_defaults(self) -> None:
        raw_path = self._state.raw_path
        if raw_path is not None:
            parent_dir = raw_path.parent
            self.input_dir_edit.setText(str(parent_dir))
            if not self.output_dir_edit.text().strip():
                self.output_dir_edit.setText(str(parent_dir / "batch_output"))
            found = sorted(parent_dir.glob("*.recipe"), key=lambda p: p.name.lower())
            self._set_recipe_choices(found, preferred=raw_path.with_suffix(".recipe"))
        else:
            self._set_recipe_choices([])
        self._refresh_raw_count()

    def _set_recipe_choices(self, paths: list[Path], *, preferred: Path | None = None) -> None:
        self._recipe_paths = list(paths)
        with QSignalBlocker(self.recipe_combo):
            self.recipe_combo.clear()
            for p in self._recipe_paths:
                self.recipe_combo.addItem(p.name, str(p))
            if preferred is not None:
                idx = self.recipe_combo.findData(str(preferred))
                if idx >= 0:
                    self.recipe_combo.setCurrentIndex(idx)
        has_any = len(self._recipe_paths) > 0
        self.recipe_none_warn.setVisible(not has_any)
        self.recipe_browse_btn.setStyleSheet(
            "QPushButton { border: 2px solid #fbbf24; border-radius: 4px; }" if not has_any else ""
        )
        self._on_recipe_changed()

    def _add_and_select_recipe(self, path: Path) -> None:
        idx = self.recipe_combo.findData(str(path))
        if idx < 0:
            self._recipe_paths.append(path)
            with QSignalBlocker(self.recipe_combo):
                self.recipe_combo.addItem(path.name, str(path))
                idx = self.recipe_combo.count() - 1
        self.recipe_combo.setCurrentIndex(idx)
        self.recipe_none_warn.hide()
        self.recipe_browse_btn.setStyleSheet("")
        self._on_recipe_changed()

    def _on_recipe_changed(self) -> None:
        data = self.recipe_combo.currentData()
        if not data:
            self.recipe_summary_lbl.setText("")
            self.manifest_noise_warn.hide()
            return
        path = Path(str(data))
        try:
            recipe, manifest_bytes, _ = read_recipe(path)
            manifest, _ = (
                load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
                if manifest_bytes is not None
                else (None, None)
            )
        except Exception as exc:
            self.recipe_summary_lbl.setText(
                tr_ui(_CTX, "batch.recipe_invalid", "Invalid recipe: {error}").format(error=exc)
            )
            self.manifest_noise_warn.hide()
            return

        p = recipe.parameters
        device = recipe_binding(recipe, manifest)
        cam = f"{device.get('manufacturer') or '?'} {device.get('model') or '?'}".strip()
        denoise_src = p.get("denoise_source", "AUTO")
        denoise_on = (
            p.get("mode") == "standard"
            and p.get("denoise_strength", 0) > 0
            and p.get("denoise_enabled", True)
        )
        self.recipe_summary_lbl.setText(
            tr_ui(
                _CTX,
                "batch.recipe_summary_fmt",
                "Camera: {camera} | Mode: {mode} | Demosaic: {demosaic} | "
                "Denoise: {denoise} | Sharpness: {sharpen} | Turn: {turn}° | Crop: {crop} | "
                "Recipe output: {fmt} ({cs})",
            ).format(
                camera=cam,
                mode=p.get("mode", "strict"),
                demosaic=p.get("demosaicing", "malvar2004"),
                denoise=f"{denoise_src}" if denoise_on else "off",
                sharpen=(
                    f"{p['sharpen_amount']:.2f}"
                    if p.get("mode") == "standard" and p.get("sharpen_amount")
                    else "off"
                ),
                turn=90 * p.get("rotate_quarter_turns", 0),
                crop="on" if p.get("crop_enabled") else "off",
                fmt=p.get("output_format", "tiff"),
                cs=p.get("color_space", "xyz_d50"),
            )
        )
        if denoise_on and denoise_src == "MANIFEST":
            self.manifest_noise_warn.setText(
                tr_ui(
                    _CTX,
                    "batch.manifest_noise_warn_text",
                    "Warning: this recipe uses denoise_source='MANIFEST', which is bound by SHA-256 to the source RAW. "
                    "Choose a manifest noise policy below for other captures.",
                )
            )
            self.manifest_noise_warn.show()
        else:
            self.manifest_noise_warn.hide()

        # Preload output controls from recipe
        with QSignalBlocker(self.format_combo):
            idx_fmt = self.format_combo.findData(p.get("output_format", "tiff"))
            if idx_fmt >= 0:
                self.format_combo.setCurrentIndex(idx_fmt)
        with QSignalBlocker(self.cs_combo):
            idx_cs = self.cs_combo.findData(p.get("color_space", "xyz_d50"))
            if idx_cs >= 0:
                self.cs_combo.setCurrentIndex(idx_cs)
        with QSignalBlocker(self.encoding_combo):
            idx_enc = self.encoding_combo.findData(p.get("encoding", "float32"))
            if idx_enc >= 0:
                self.encoding_combo.setCurrentIndex(idx_enc)
        self.quality_spin.setValue(int(p.get("jpeg_quality", 95)))
        self._user_toggled_proxy = False
        self._sync_output_controls(auto_proxy=True)

    def _browse_recipe(self) -> None:
        start_dir = self.input_dir_edit.text().strip() or ""
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            tr_ui(_CTX, "batch.dlg_select_recipe", "Select Processing Recipe"),
            start_dir,
            tr_ui(_CTX, "batch.filter_recipe", "Recipe (*.recipe);;All files (*.*)"),
        )
        if path_str:
            self._add_and_select_recipe(Path(path_str))

    def _browse_input_dir(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            tr_ui(_CTX, "batch.dlg_select_input_dir", "Select Input RAW Folder"),
            self.input_dir_edit.text().strip(),
        )
        if selected:
            self.input_dir_edit.setText(selected)
            if not self.output_dir_edit.text().strip():
                self.output_dir_edit.setText(str(Path(selected) / "batch_output"))

    def _browse_output_dir(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            tr_ui(_CTX, "batch.dlg_select_output_dir", "Select Output Folder"),
            self.output_dir_edit.text().strip(),
        )
        if selected:
            self.output_dir_edit.setText(selected)

    def _refresh_raw_count(self) -> None:
        in_text = self.input_dir_edit.text().strip()
        if not in_text or not Path(in_text).is_dir():
            self.raw_count_lbl.setText(tr_ui(_CTX, "batch.raw_count_none", "Detected RAWs: 0"))
            return
        files = discover_raw_files(
            BatchInputSpec(
                directory=Path(in_text),
                recursive=self.recursive_chk.isChecked(),
                extensions=DEFAULT_RAW_EXTENSIONS,
            )
        )
        self.raw_count_lbl.setText(
            tr_ui(_CTX, "batch.raw_count_fmt", "Detected RAWs: {count}").format(count=len(files))
        )

    def _sync_output_controls(self, *, auto_proxy: bool = False) -> None:
        fmt = str(self.format_combo.currentData() or "tiff")
        is_tiff = fmt == "tiff"
        self.encoding_combo.setEnabled(is_tiff)
        self.quality_spin.setEnabled(not is_tiff)
        if not is_tiff and self.cs_combo.currentData() == "xyz_d50":
            srgb_idx = self.cs_combo.findData("srgb")
            if srgb_idx >= 0:
                with QSignalBlocker(self.cs_combo):
                    self.cs_combo.setCurrentIndex(srgb_idx)
        cs = str(self.cs_combo.currentData() or "xyz_d50")
        self.proxy_chk.setEnabled(is_tiff)
        if not is_tiff:
            with QSignalBlocker(self.proxy_chk):
                self.proxy_chk.setChecked(False)
        elif auto_proxy and cs == "xyz_d50" and not self._user_toggled_proxy:
            with QSignalBlocker(self.proxy_chk):
                self.proxy_chk.setChecked(True)
        self._sync_proxy_controls()

    def _sync_resample_controls(self) -> None:
        enabled = self.resample_chk.isChecked()
        mode = str(self.resample_mode_combo.currentData() or "factor")
        self.resample_mode_combo.setEnabled(enabled)
        self.resample_method_combo.setEnabled(enabled)
        self.resample_factor_spin.setVisible(mode == "factor")
        self.resample_max_edge_spin.setVisible(mode == "max_edge")
        self.resample_factor_spin.setEnabled(enabled and mode == "factor")
        self.resample_max_edge_spin.setEnabled(enabled and mode == "max_edge")

    def _sync_proxy_controls(self) -> None:
        enabled = self.proxy_chk.isEnabled() and self.proxy_chk.isChecked()
        mode = str(self.proxy_mode_combo.currentData() or "match_1to1")
        self.proxy_mode_combo.setEnabled(enabled)
        self.proxy_quality_spin.setEnabled(enabled)
        self.proxy_subfolder_edit.setEnabled(enabled)
        self.proxy_exif_chk.setEnabled(enabled)
        self.proxy_max_edge_spin.setVisible(mode == "max_edge")
        self.proxy_factor_spin.setVisible(mode == "factor")
        self.proxy_size_lbl.setVisible(mode != "match_1to1")
        self.proxy_max_edge_spin.setEnabled(enabled and mode == "max_edge")
        self.proxy_factor_spin.setEnabled(enabled and mode == "factor")

    def _resolve_workers(self, directory: Path, recursive: bool) -> int:
        """Return the chosen parallel file count, resolving 'Auto' from the first RAW."""
        chosen = int(self.workers_spin.value())
        if chosen:
            return chosen
        try:
            files = discover_raw_files(
                BatchInputSpec(
                    directory=directory, recursive=recursive, extensions=DEFAULT_RAW_EXTENSIONS
                )
            )
            if len(files) <= 1:
                return 1
            width, height = inspect_raw_service(files[0]).geometry.visible_size
        except (OSError, ScientificRawError):
            return 1  # audit and run report the problem themselves
        return recommended_batch_workers(width * height)

    def build_job_spec(self) -> BatchJobSpec:
        """Construct a validated BatchJobSpec from the current dialog controls."""
        recipe_data = self.recipe_combo.currentData()
        if not recipe_data:
            raise ValueError(
                tr_ui(_CTX, "batch.err_missing_recipe", "Select a valid .recipe file first.")
            )
        in_dir = self.input_dir_edit.text().strip()
        out_dir = self.output_dir_edit.text().strip()
        if not in_dir:
            raise ValueError(
                tr_ui(
                    _CTX, "batch.err_missing_input", "Select an input folder containing RAW files."
                )
            )
        if not out_dir:
            raise ValueError(tr_ui(_CTX, "batch.err_missing_output", "Select an output folder."))

        fmt = str(self.format_combo.currentData() or "tiff")
        cs = str(self.cs_combo.currentData() or "xyz_d50")
        enc = str(self.encoding_combo.currentData() or "float32") if fmt == "tiff" else "uint8"
        resample_mode = str(self.resample_mode_combo.currentData() or "factor")
        resample_val: float | int = (
            float(self.resample_factor_spin.value())
            if resample_mode == "factor"
            else int(self.resample_max_edge_spin.value())
        )
        proxy_mode = str(self.proxy_mode_combo.currentData() or "match_1to1")
        return BatchJobSpec(
            recipe_path=Path(str(recipe_data)),
            input=BatchInputSpec(
                directory=Path(in_dir),
                recursive=self.recursive_chk.isChecked(),
                extensions=DEFAULT_RAW_EXTENSIONS,
            ),
            output=BatchOutputSpec(
                directory=Path(out_dir),
                format=fmt,  # type: ignore[arg-type]
                color_space=cs,  # type: ignore[arg-type]
                encoding=enc,  # type: ignore[arg-type]
                jpeg_quality=int(self.quality_spin.value()),
                collision_policy=str(self.collision_combo.currentData() or "skip"),  # type: ignore[arg-type]
            ),
            resample=BatchResampleSpec(
                enabled=self.resample_chk.isChecked(),
                mode=resample_mode,  # type: ignore[arg-type]
                value=resample_val,
                method=str(self.resample_method_combo.currentData() or "area"),  # type: ignore[arg-type]
            ),
            proxy=BatchProxySpec(
                enabled=self.proxy_chk.isEnabled() and self.proxy_chk.isChecked(),
                subfolder=self.proxy_subfolder_edit.text().strip() or "proxies",
                resolution_mode=proxy_mode,  # type: ignore[arg-type]
                max_edge=int(self.proxy_max_edge_spin.value())
                if proxy_mode == "max_edge"
                else None,
                scale_factor=float(self.proxy_factor_spin.value())
                if proxy_mode == "factor"
                else None,
                jpeg_quality=int(self.proxy_quality_spin.value()),
                embed_basic_exif=self.proxy_exif_chk.isChecked(),
            ),
            policy=BatchPolicySpec(
                accept_capture_deviations=self.accept_deviations_chk.isChecked(),
                on_mismatch=str(self.mismatch_combo.currentData() or "authorize_same_camera"),  # type: ignore[arg-type]
                manifest_noise_policy=str(self.noise_policy_combo.currentData() or "reject"),  # type: ignore[arg-type]
                apply_crop_to_other_captures=self.apply_crop_chk.isChecked(),
            ),
            execution=BatchExecutionSpec(
                max_workers=self._resolve_workers(Path(in_dir), self.recursive_chk.isChecked()),
                backend=compute_device(),
            ),
        )

    def _on_audit_clicked(self) -> None:
        try:
            spec = self.build_job_spec()
            rep = audit_batch(spec)
        except Exception as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "batch.dlg_audit_error", "Batch audit failed"), str(exc)
            )
            return
        lines = [
            tr_ui(
                _CTX,
                "batch.audit_summary_line",
                "Total: {total} | Process: {proc} | Skip: {skip} | Abort: {abort} | Needs auth: {auth} | Errors: {err}",
            ).format(
                total=rep.total_files,
                proc=rep.process_count,
                skip=rep.skip_count,
                abort=rep.abort_count,
                auth=rep.requires_authorization_count,
                err=rep.error_count,
            )
        ]
        for w in rep.warnings:
            lines.append(f"⚠ {w}")
        for item in rep.items[:30]:
            reasons = f" ({', '.join(item.reasons)})" if item.reasons else ""
            lines.append(f"• {item.relative_path}: {item.decision}{reasons}")
        if len(rep.items) > 30:
            lines.append(f"... (+{len(rep.items) - 30})")
        self.audit_view.setPlainText("\n".join(lines))

    def _on_export_spec_clicked(self) -> None:
        try:
            spec = self.build_job_spec()
        except Exception as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "batch.dlg_spec_error", "Invalid batch configuration"), str(exc)
            )
            return
        out_str, _ = QFileDialog.getSaveFileName(
            self,
            tr_ui(_CTX, "batch.dlg_export_spec_title", "Export Batch Job JSON"),
            str(spec.output.directory / "batch_job.json"),
            "JSON (*.json)",
        )
        if not out_str:
            return
        Path(out_str).write_text(
            json.dumps(spec.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def _on_run_clicked(self) -> None:
        try:
            spec = self.build_job_spec()
            load_and_validate_batch_recipe(spec)
        except Exception as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "batch.dlg_spec_error", "Invalid batch configuration"), str(exc)
            )
            return
        self._accepted_spec = spec
        self.accept()


class BatchProgressDialog(QDialog):
    """Non-modal live progress and log dialog for background batch jobs."""

    def __init__(
        self,
        *,
        on_cancel_requested: Any,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_cancel_requested = on_cancel_requested
        self.setModal(False)
        self.resize(520, 360)

        layout = QVBoxLayout(self)
        self.status_lbl = bind_ui_id(QLabel(), "batch_progress.status_lbl")
        self.status_lbl.setWordWrap(True)
        layout.addWidget(self.status_lbl)

        self.progress_bar = bind_ui_id(QProgressBar(), "batch_progress.bar")
        self.progress_bar.setRange(0, 1)
        layout.addWidget(self.progress_bar)

        self.counts_lbl = bind_ui_id(QLabel(), "batch_progress.counts_lbl")
        layout.addWidget(self.counts_lbl)

        self.log_view = bind_ui_id(QPlainTextEdit(), "batch_progress.log_view")
        self.log_view.setReadOnly(True)
        layout.addWidget(self.log_view, 1)

        btn_row = QHBoxLayout()
        self.cancel_btn = bind_ui_id(QPushButton(), "batch_progress.cancel_btn")
        self.close_btn = bind_ui_id(QPushButton(), "batch_progress.close_btn")
        btn_row.addStretch(1)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.close_btn)
        layout.addLayout(btn_row)

        self.cancel_btn.clicked.connect(self._on_cancel_requested)
        self.close_btn.clicked.connect(self.hide)
        self._last_snapshot: BatchProgressSnapshot | None = None
        self.retranslate_ui()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr_ui(_CTX, "batch_progress.window_title", "Batch Progress"))
        self.cancel_btn.setText(tr_ui(_CTX, "batch_progress.cancel_btn", "Cancel Batch"))
        self.close_btn.setText(tr_ui(_CTX, "batch_progress.close_btn", "Close"))
        if self._last_snapshot is not None:
            self.update_snapshot(self._last_snapshot, append_log=False)
        else:
            self.status_lbl.setText(tr_ui(_CTX, "batch_progress.idle", "No batch job running."))
            self.counts_lbl.setText("")

    def update_snapshot(
        self,
        snap: BatchProgressSnapshot,
        *,
        append_log: bool = True,
    ) -> None:
        self._last_snapshot = snap
        total = max(1, snap.total)
        self.progress_bar.setRange(0, total if snap.total > 0 else 1)
        self.progress_bar.setValue(
            min(snap.completed, total)
            if snap.total > 0
            else (1 if snap.status == "completed" else 0)
        )

        cur = f" — {snap.current_file}" if snap.current_file else ""
        self.status_lbl.setText(
            tr_ui(
                _CTX, "batch_progress.status_fmt", "Status: {status} ({completed}/{total}){current}"
            ).format(
                status=snap.status,
                completed=snap.completed,
                total=snap.total,
                current=cur,
            )
        )
        self.counts_lbl.setText(
            tr_ui(
                _CTX,
                "batch_progress.counts_fmt",
                "Succeeded: {ok} | Skipped: {skip} | Failed: {fail}",
            ).format(ok=snap.succeeded, skip=snap.skipped, fail=snap.failed)
        )
        self.cancel_btn.setEnabled(snap.status == "running")
        if append_log:
            msg = f"[{snap.status}] {snap.completed}/{snap.total}{cur}"
            if snap.error:
                msg += f" — {snap.error}"
            self.log_view.appendPlainText(msg)
