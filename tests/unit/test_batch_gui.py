"""GUI unit tests for BatchConfigDialog, BatchProgressDialog, and MainWindow integration (B4)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from scientific_raw.gui.batch_dialog import BatchConfigDialog, BatchProgressDialog
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import TranslationManager
from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe


def _get_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


def _default_recipe_parameters(**overrides: Any) -> dict[str, Any]:
    params: dict[str, Any] = {
        "mode": "strict",
        "wb_mode": "evaluator",
        "apply_hue_sat_map": False,
        "apply_look_table": False,
        "apply_tone_curve": False,
        "demosaicing": "bilinear",
        "demosaicing_params": {},
        "denoise_enabled": False,
        "denoise_radius": 10,
        "denoise_strength": 0.3,
        "denoise_h": 0.8,
        "denoise_patch_size": 5,
        "denoise_source": "AUTO",
        "denoise_backend": "cpu",
        "denoise_sigma_r": 0.0,
        "denoise_sigma_g1": 0.0,
        "denoise_sigma_g2": 0.0,
        "denoise_sigma_b": 0.0,
        "denoise_signal_min": 0.0,
        "denoise_signal_max": 1.0,
        "lca_enabled": False,
        "lca_domain": "cfa",
        "exposure_ev": 0.0,
        "exposure_authorized": False,
        "target_dtype": "float64",
        "output_format": "tiff",
        "color_space": "xyz_d50",
        "encoding": "float32",
        "jpeg_quality": 95,
        "export_report_json": True,
    }
    params.update(overrides)
    return params


def test_batch_entry_points_enabled_without_raw_and_live_retranslate() -> None:
    app = _get_app()
    tm = TranslationManager()
    tm.apply_language("en", app, persist=False, require_qm=False)
    win = ScientificRawMainWindow()
    try:
        assert win.export_section.batch_btn.isEnabled()
        assert win.batch_action.isEnabled()
        assert win.export_section.batch_btn.text() == "Batch Process..."
        assert win.tools_menu.title() == "Tools"

        tm.apply_language("es", app, persist=False, require_qm=True)
        app.processEvents()
        assert win.export_section.batch_btn.text() == "Procesamiento por lotes..."
        assert win.tools_menu.title() == "Herramientas"
    finally:
        tm.apply_language("en", app, persist=False, require_qm=False)
        win.close()


def test_batch_config_dialog_recipe_discovery_proxy_auto_and_spec(tmp_path: Path) -> None:
    app = _get_app()
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest_bytes = fixture.read_bytes()

    raw_dir = tmp_path / "session"
    raw_dir.mkdir()
    raw_file = raw_dir / "IMG_0001.nef"
    raw_file.write_bytes(b"RAW")

    state = GuiSessionState()
    state.raw_path = raw_file

    # 0 recipes -> warning visible
    dlg0 = BatchConfigDialog(state)
    try:
        assert dlg0.recipe_combo.count() == 0
        assert not dlg0.recipe_none_warn.isHidden()
        assert dlg0.raw_count_lbl.text() == "Detected RAWs: 1"
    finally:
        dlg0.close()

    # 2 recipes -> both populated, same-stem preselected, proxy auto-checked for TIFF + XYZ D50
    adj = {"neutral": None, "tone_nodes": None, "exposure_gain": None, "wb_evidence": None, "tone_evidence": None}
    r1 = create_recipe(manifest_bytes, _default_recipe_parameters(), adj)
    r2 = create_recipe(
        manifest_bytes,
        _default_recipe_parameters(denoise_enabled=True, denoise_source="MANIFEST"),
        adj,
    )
    write_recipe(raw_dir / "IMG_0001.recipe", r1)
    write_recipe(raw_dir / "other.recipe", r2)

    dlg2 = BatchConfigDialog(state)
    try:
        assert dlg2.recipe_combo.count() == 2
        assert dlg2.recipe_none_warn.isHidden()
        assert Path(str(dlg2.recipe_combo.currentData())).name == "IMG_0001.recipe"
        assert dlg2.proxy_chk.isChecked() is True
        assert dlg2.accept_deviations_chk.isChecked() is True
        assert dlg2.noise_policy_combo.currentData() == "disable"
        assert dlg2.manifest_noise_warn.isHidden()

        # Select second recipe -> MANIFEST noise warning appears
        idx_other = dlg2.recipe_combo.findText("other.recipe")
        dlg2.recipe_combo.setCurrentIndex(idx_other)
        assert not dlg2.manifest_noise_warn.isHidden()

        # Switch to JPEG -> proxy disabled and unchecked
        idx_jpeg = dlg2.format_combo.findData("jpeg")
        dlg2.format_combo.setCurrentIndex(idx_jpeg)
        assert not dlg2.proxy_chk.isEnabled()
        assert not dlg2.proxy_chk.isChecked()

        # Switch back to TIFF + XYZ D50 -> proxy auto-checked again
        idx_tiff = dlg2.format_combo.findData("tiff")
        dlg2.format_combo.setCurrentIndex(idx_tiff)
        idx_xyz = dlg2.cs_combo.findData("xyz_d50")
        dlg2.cs_combo.setCurrentIndex(idx_xyz)
        assert dlg2.proxy_chk.isChecked() is True

        dlg2.accept_deviations_chk.setChecked(True)
        spec = dlg2.build_job_spec()
        assert spec.output.format == "tiff"
        assert spec.output.color_space == "xyz_d50"
        assert spec.proxy.enabled is True
        assert spec.proxy.resolution_mode == "match_1to1"
        assert spec.policy.accept_capture_deviations is True

        # Language switch inside BatchConfigDialog preserves combo itemData
        tm = TranslationManager()
        tm.apply_language("es", app, persist=False, require_qm=True)
        app.processEvents()
        assert dlg2.collision_combo.currentData() == "skip"
        assert dlg2.run_btn.text() == "Ejecutar en segundo plano"
        tm.apply_language("en", app, persist=False, require_qm=False)
    finally:
        dlg2.close()


def test_batch_progress_dialog_updates_without_blocking() -> None:
    from datetime import UTC, datetime

    from scientific_raw.batch.schemas import BatchProgressSnapshot

    _get_app()
    cancelled = []
    dlg = BatchProgressDialog(on_cancel_requested=lambda: cancelled.append(True))
    try:
        snap = BatchProgressSnapshot(
            batch_id="abcd1234",
            status="running",
            started_utc=datetime.now(UTC).isoformat(),
            total=10,
            completed=4,
            succeeded=3,
            skipped=1,
            failed=0,
            current_file="IMG_0004.RAF",
        )
        dlg.update_snapshot(snap)
        assert dlg.progress_bar.maximum() == 10
        assert dlg.progress_bar.value() == 4
        assert "IMG_0004.RAF" in dlg.status_lbl.text()
        assert dlg.cancel_btn.isEnabled()
        dlg.cancel_btn.click()
        assert cancelled == [True]
    finally:
        dlg.close()
