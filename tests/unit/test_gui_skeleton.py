"""Smoke tests for the Scientific RAW PySide6 + PyQtGraph GUI skeleton."""

from __future__ import annotations

import json
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pyqtgraph as pg
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication, QSplitter

from scientific_raw.color import D50_WHITE_XYZ, xyz_d50_to_working_rgb
from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    Geometry,
    ImageBuffer,
    Layout,
    RawFrame,
    SensorMetadata,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.gui.preview_service import PreviewResult
from scientific_raw.measurement.catalog import Catalog, Chart
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer
from scientific_raw.workflows import develop_frame_service


def _get_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


def _wait_for_tasks(win: ScientificRawMainWindow) -> None:
    app = _get_app()
    deadline = time.monotonic() + 15
    while win.state.tasks.snapshot()["active"] is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert win.state.tasks.snapshot()["active"] is None


def test_sidebar_width_and_scrollbar_space_remain_stable() -> None:
    app = _get_app()
    win = ScientificRawMainWindow()
    try:
        win.show()
        app.processEvents()
        sidebar = win.accordion
        initial_width = sidebar.width()
        initial_viewport_width = sidebar.viewport().width()
        win.resize(win.width() + 300, win.height())
        for item in win._accordion_sections.values():
            item.toggle_btn.setChecked(True)
        app.processEvents()
        assert sidebar.width() == initial_width == 340
        assert sidebar.viewport().width() == initial_viewport_width
        assert sidebar.verticalScrollBar().maximum() > 0
        assert sidebar.viewport().mapTo(sidebar, sidebar.viewport().rect().topRight()).x() < (
            sidebar.verticalScrollBar()
            .mapTo(sidebar, sidebar.verticalScrollBar().rect().topLeft())
            .x()
        )
    finally:
        win.close()


def test_lca_tab_follows_wb_and_shows_measured_shifts() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        assert win.preview_tabs.tabText(5) == "LCA"
        mode = win.optics_section.lca_mode
        assert not hasattr(win.optics_section, "lca_domain_combo")
        mode.setCurrentIndex(mode.findData("auto"))
        assert win.state.params.lca_enabled and not win.state.params.lens_tca
        assert win.state.params.lca_domain == "cfa"
        mode.setCurrentIndex(mode.findData("off"))
        assert not win.state.params.lca_enabled and not win.state.params.lens_tca
        win.lca_tab.show_diagnostics(
            {
                "status": "CORRECTION_APPLIED",
                "observations": [{"accepted": True, "shift": {"R": 0.4, "B": -0.3}}],
                "statistics": {
                    "verification": {
                        "R": {"before_projected_rms_px": 0.4, "after_projected_rms_px": 0.1},
                        "B": {"before_projected_rms_px": 0.3, "after_projected_rms_px": 0.1},
                    }
                },
            }
        )
        assert win.lca_tab.cards[0].value_label.text() == "CORRECTION_APPLIED"
        assert win.lca_tab.cards[1].value_label.text() == "1"
        assert "0.400" in win.lca_tab.cards[2].value_label.text()
        zero_lines = [
            item
            for item in win.lca_tab.plot.getPlotItem().items
            if isinstance(item, pg.InfiniteLine) and item.value() == 0
        ]
        assert len(zero_lines) == 1
    finally:
        win.close()


def test_preview_reports_whether_lca_was_applied() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        img = np.zeros((8, 8, 3), dtype=np.uint8)
        linear = np.zeros((8, 8, 3), dtype=np.float32)
        result = PreviewResult(
            img,
            linear,
            0,
            0,
            False,
            lca_diagnostics={
                "status": "CORRECTION_APPLIED_LOCAL_EVIDENCE",
                "applied": True,
                "statistics": {},
                "observations": [],
                "after": [],
            },
        )
        win._on_preview_ready(win._preview_generation, result)
        assert "LCA applied (local evidence)" in win.statusBar().currentMessage()
        result.lca_diagnostics = {
            "status": "INSUFFICIENT_FEATURES",
            "applied": False,
            "statistics": {},
            "observations": [],
            "after": [],
        }
        win._on_preview_ready(win._preview_generation, result)
        assert "LCA not applied (INSUFFICIENT_FEATURES)" in win.statusBar().currentMessage()
    finally:
        win.close()


@pytest.mark.parametrize(
    "verification",
    [
        {},
        {
            "R": {"before_projected_rms_px": 0.4, "after_projected_rms_px": 0.1},
            "B": {"before_projected_rms_px": 0.3, "after_projected_rms_px": 0.2},
        },
    ],
)
def test_lca_coverage_diagnostic_handles_both_channels(verification: dict) -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.lca_tab.show_diagnostics(
            {
                "status": "INSUFFICIENT_COVERAGE",
                "observations": [
                    {"accepted": True, "x": 1, "y": 2, "shift": {"R": 0.4, "B": -0.3}}
                ],
                "after": [{"accepted": True, "x": 1, "y": 2, "shift": {"R": 0.1, "B": -0.2}}],
                "statistics": {
                    "accepted": 20,
                    "sectors": 2,
                    "radial_max": 0.4,
                    "max_projected_leverage": 0.2,
                    "verification": verification,
                },
            }
        )
        text = win.lca_tab.detail_label.text()
        assert "20 (minimum 12)" in text
        assert "2 of 8" in text
        assert "0.400 (coverage reference 0.65)" in text
        assert "no correction applied" in text
    finally:
        win.close()


def test_worker_finishes_after_signal_parent_is_destroyed() -> None:
    import shiboken6
    from PySide6.QtCore import QObject

    from scientific_raw.gui.workers import FunctionWorker

    _get_app()
    parent = QObject()
    worker = FunctionWorker(lambda: "ok", signals_parent=parent)
    shiboken6.delete(parent)
    worker.run()


@pytest.mark.parametrize(
    "color_space",
    ["srgb", "srgb_linear", "adobe_rgb", "adobe_rgb_linear", "prophoto", "prophoto_linear"],
)
def test_export_without_profile_warns_before_save_dialog(monkeypatch, color_space: str) -> None:
    from PySide6.QtCore import QThreadPool

    from scientific_raw.gui.sections.export_output import ExportOutputSection
    from scientific_raw.gui.state import GuiSessionState

    _get_app()
    state = GuiSessionState()
    state.raw_path = Path("image.raw")
    state.params.color_space = color_space
    warnings = []
    state.warning_occurred.connect(warnings.append)
    dialogs = []
    monkeypatch.setattr(
        "scientific_raw.gui.sections.export_output.QMessageBox.warning",
        lambda *args: dialogs.append(args),
    )
    monkeypatch.setattr(
        "scientific_raw.gui.sections.export_output.QFileDialog.getSaveFileName",
        lambda *args: pytest.fail("No debe abrirse el diálogo de guardado"),
    )
    section = ExportOutputSection(state, QThreadPool.globalInstance())
    section._on_export_clicked()
    assert len(warnings) == len(dialogs) == 1
    assert "calibration profile" in warnings[0]
    assert "Traceback" not in warnings[0]
    assert section.export_btn.isEnabled()


@pytest.mark.parametrize("source", ["manifest_path", "profile_path", "uncalibrated_tiff"])
def test_export_preflight_allows_available_source_or_uncalibrated_tiff(
    monkeypatch, source: str
) -> None:
    from PySide6.QtCore import QThreadPool

    from scientific_raw.gui.sections.export_output import ExportOutputSection
    from scientific_raw.gui.state import GuiSessionState

    _get_app()
    state = GuiSessionState()
    state.raw_path = Path("image.raw")
    if source != "uncalibrated_tiff":
        setattr(state, source, Path("profile"))
        state.params.color_space = "adobe_rgb"
    dialogs = []
    monkeypatch.setattr(
        "scientific_raw.gui.sections.export_output.QFileDialog.getSaveFileName",
        lambda *args: dialogs.append(True) or ("", ""),
    )
    section = ExportOutputSection(state, QThreadPool.globalInstance())
    section._on_export_clicked()
    assert dialogs == [True]


def test_calibrated_mode_label_preserves_internal_value() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        combo = win.input_section.mode_combo
        index = combo.findData("standard")
        assert index >= 0
        assert combo.itemText(index) == "Fine Tuning"
        assert combo.itemText(combo.findData("strict")) == "Calibrated (scientific)"
        combo.setCurrentIndex(index)
        assert win.state.params.mode == "standard"
    finally:
        win.close()


def test_chart_roi_is_invalidated_on_chart_change() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.catalog = Catalog(
            1,
            "test",
            (
                Chart(
                    "grid",
                    "Grid",
                    1,
                    ("oecf",),
                    {"kind": "rectangular_grid", "columns": 2, "rows": 1, "inset": 0.1},
                ),
            ),
        )
        win.chart_controls.chart_combo.clear()
        win.chart_controls.chart_combo.addItem("Grid", "grid")
        win.preview_canvas.set_image(np.zeros((100, 100, 3), dtype=np.uint8))
        win._place_chart()
        assert len(win._chart_patches) == 2
        assert len(win.preview_canvas._patch_overlays) == 4
        win.chart_controls.chart_combo.setCurrentIndex(-1)
        assert not win._chart_patches
        assert win.preview_canvas.chart_roi is None
    finally:
        win.close()


def test_measurements_tab_populates_and_invalidates(capsys: pytest.CaptureFixture[str]) -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.catalog = Catalog(
            1,
            "test",
            (
                Chart(
                    "grid",
                    "Grid",
                    1,
                    ("oecf",),
                    {"kind": "rectangular_grid", "columns": 2, "rows": 1, "inset": 0.1},
                ),
            ),
        )
        win.chart_controls.chart_combo.clear()
        win.chart_controls.chart_combo.addItem("Grid", "grid")
        win.preview_canvas.set_image(np.zeros((100, 100, 3), dtype=np.uint8))
        win._place_chart()
        win.state.raw_path = Path("synthetic.raw")
        win.preview_service._cached_path = win.state.raw_path
        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=np.ones((200, 200)), masks=None)
        )
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win._latest_preview = PreviewResult(
            np.zeros((100, 100, 3), np.uint8), np.ones((100, 100, 3), np.float32), 0, 0, False
        )
        win._measure_chart_cfa()
        assert win.preview_tabs.tabText(0) == "Preview"
        assert win.preview_tabs.tabText(1) == "Measurements"
        table = win.measurements_table.table
        assert table.rowCount() == 2
        assert table.item(0, 1).text() == "1"
        assert table.item(0, 8).text() == "—"  # no unprofiled Lab
        notifications = []
        win.measurements_table.color_space_changed.connect(lambda: notifications.append(True))
        win.measurements_table.color_space.setCurrentIndex(1)
        win.measurements_table.color_space.setCurrentIndex(2)
        assert len(notifications) == 2
        assert table.rowCount() == 2
        assert "TypeError" not in capsys.readouterr().err
        win._invalidate_chart_measurement()
        assert table.rowCount() == 0
    finally:
        win.close()


def test_missing_noise_package_does_not_interrupt_chart_measurement(monkeypatch) -> None:
    import builtins

    app = _get_app()
    win = ScientificRawMainWindow()
    original_import = builtins.__import__

    def import_without_noise(name, *args, **kwargs):
        if name == "scientific_raw.noise.chart_evaluation":
            raise ModuleNotFoundError(
                "No module named 'sensor_noise_core'", name="sensor_noise_core"
            )
        return original_import(name, *args, **kwargs)

    try:
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData("classic")
        )
        win.preview_canvas.set_image(np.zeros((100, 150, 3), dtype=np.uint8))
        win._place_chart()
        win.state.raw_path = Path("synthetic.raw")
        win.preview_service._cached_path = win.state.raw_path
        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=np.ones((200, 300)), masks=None)
        )
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win._latest_preview = PreviewResult(
            np.zeros((100, 150, 3), np.uint8), np.ones((100, 150, 3), np.float32), 0, 0, False
        )
        monkeypatch.setattr(builtins, "__import__", import_without_noise)
        win._measure_chart_cfa()
        assert win.pool.waitForDone(10000)
        app.processEvents()
        assert win.measurements_table.table.rowCount() == 24
        assert win._has_chart_measurements
        assert win.histogram.scope_button.isEnabled()
        assert win.state.noise_analysis_status == "error"
        assert "sensor-noise-core" in win.state.noise_analysis_error
    finally:
        win.close()


def test_delta_e_summary_counts_only_available_values() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        raw = {name: {"mean": 1} for name in ("R", "G1", "G2", "B")}
        base = {"rgb": np.ones(3), "lab": np.zeros(3), "count": 5}
        readings = [
            ("one", raw, {**base, "delta_e": 1.0}),
            ("two", raw, {**base, "delta_e": 3.0}),
            ("unmatched", raw, dict(base)),
        ]
        win.measurements_table.show_measurements(readings, True, "referencia")
        summary = win.measurements_table.delta_summary.text()
        assert "mean: 2.000" in summary
        assert "max: 3.000" in summary and "min: 1.000" in summary
        assert "2/3" in summary
        assert win.measurements_table.table.item(2, 12).text() == "—"
        assert win.measurements_table.table.columnCount() == 13
        win.measurements_table.clear_measurements()
        assert "no comparison" in win.measurements_table.delta_summary.text()
    finally:
        win.close()


def test_measurement_pipeline_compares_manifest_reference(tmp_path: Path) -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        path = tmp_path / "reference.json"
        target = {
            "catalog_card_id": "classic",
            "illuminant": "D50",
            "observer": "CIE_1931_2",
            "white_point": D50_WHITE_XYZ.tolist(),
            "patches": [{"patch_id": "A1", "lab": [100, 0, 0]}],
        }
        path.write_text(json.dumps({"reference_target": target}), encoding="utf-8")
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData("classic")
        )
        win.preview_canvas.set_image(np.zeros((100, 150, 3), dtype=np.uint8))
        win._place_chart()
        win.state.raw_path = Path("synthetic.raw")
        win.state.manifest_path = path
        win.preview_service._cached_path = win.state.raw_path
        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=np.ones((200, 300)), masks=None)
        )
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        white_rgb = xyz_d50_to_working_rgb(D50_WHITE_XYZ, color_space="srgb", dtype="float32")
        rgb = np.broadcast_to(white_rgb, (100, 150, 3)).copy()
        win._latest_preview = PreviewResult(
            np.zeros((100, 150, 3), np.uint8), rgb, 0, 0, True, True
        )
        win._measure_chart_cfa()
        assert float(win.measurements_table.table.item(0, 12).text()) == pytest.approx(0, abs=1e-4)
        assert "1/24" in win.measurements_table.delta_summary.text()
        assert win.measurements_table.table.item(1, 12).text() == "—"
        assert win.preview_tabs.tabText(2) == "Delta-E"
        assert win.preview_tabs.tabText(3) == "OECF"
        assert win.preview_tabs.tabText(4) == "WB"
        assert any(isinstance(item, pg.BarGraphItem) for item in win.delta_tab.plot.items())
        assert "No valid neutral scale pairs" in win.oecf_tab.detail_label.text()
        win.chart_controls.chart_combo.setCurrentIndex(-1)
        assert "pending" in win.delta_tab.detail_label.text()
    finally:
        win.close()


def test_measurement_table_columns_share_available_width() -> None:
    from PySide6.QtWidgets import QHeaderView

    _get_app()
    win = ScientificRawMainWindow()
    try:
        header = win.measurements_table.table.horizontalHeader()
        assert not header.stretchLastSection()
        assert all(
            header.sectionResizeMode(i) == QHeaderView.ResizeMode.Stretch
            for i in range(header.count())
        )
    finally:
        win.close()


def test_oecf_and_wb_tabs_display_identity_and_measured_curves() -> None:
    from scientific_raw.measurement.reference_color import LabReference

    _get_app()
    win = ScientificRawMainWindow()
    try:
        reference = LabReference(
            {"001": np.array([50.0, 0, 0]), "002": np.array([100.0, 0, 0])}, D50_WHITE_XYZ, "test"
        )
        readings = [
            (
                "001",
                {},
                {"delta_e": 1.0, "xyz_d50": D50_WHITE_XYZ * 0.3, "lab": np.array([50, 2, -3])},
            ),
            ("002", {}, {"delta_e": 2.0, "xyz_d50": D50_WHITE_XYZ, "lab": np.array([100, -1, 4])}),
        ]
        win.oecf_tab.show_measurement(readings, reference, ("001", "002"), "test")
        win.wb_tab.show_measurement(readings, reference, ("001", "002"), "test")
        curves = win.oecf_tab.plot.listDataItems()
        assert len(curves) == 2
        ideal_x, ideal_y = curves[0].getData()
        np.testing.assert_array_equal(ideal_x, ideal_y)
        assert win.oecf_tab.cards[0].value_label.text() == "2 / 2"
        chroma = win.wb_tab.plot.listDataItems()
        assert len(chroma) == 2
        np.testing.assert_array_equal(chroma[0].getData()[1], [2, -1])
        np.testing.assert_array_equal(chroma[1].getData()[1], [-3, 4])
        win.oecf_tab.clear_plot()
        win.wb_tab.clear_plot()
        assert not win.oecf_tab.plot.listDataItems()
        assert not win.wb_tab.plot.listDataItems()
    finally:
        win.close()


def test_calibration_buttons_report_diagnostics_without_applying_corrections() -> None:
    from scientific_raw.measurement.reference_color import LabReference

    _get_app()
    win = ScientificRawMainWindow()
    try:
        ref = LabReference(
            {"001": np.array([50.0, 2, -1]), "002": np.array([100.0, 1, 1])}, D50_WHITE_XYZ, "test"
        )
        readings = [
            ("001", {}, {"xyz_d50": D50_WHITE_XYZ * 0.3, "lab": np.array([50.0, 3, 1])}),
            ("002", {}, {"xyz_d50": D50_WHITE_XYZ * 0.8, "lab": np.array([100.0, 2, 3])}),
        ]
        win._calibration_inputs = (readings, ref, ("001", "002"))
        win._sync_chart_apply_controls()
        win.tone_section.fine_tuning.action_button.click()
        assert win.preview_tabs.currentWidget() is win.oecf_tab
        assert "Not applied" in win.oecf_tab.detail_label.text()
        win.color_section.fine_tuning.action_button.click()
        assert win.preview_tabs.currentWidget() is win.wb_tab
        assert "mean Δa* 1" in win.wb_tab.detail_label.text()
        assert "mean Δb* 2" in win.wb_tab.detail_label.text()
        assert "WB candidate unavailable" in win.wb_tab.detail_label.text()
    finally:
        win.close()


def test_chart_wb_activation_and_roi_change_invalidation() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win._has_chart_measurements = True
        win._calibration_inputs = ([], None, ())
        win._wb_candidate = (0.8, 1.0, 1.2)
        win._wb_evidence = {"synthetic": True}
        win.state.params.mode = "standard"
        win._sync_chart_apply_controls()
        win.color_section.fine_tuning.action_button.setChecked(True)
        assert win.state.chart_neutral == (0.8, 1.0, 1.2)
        win._invalidate_chart_measurement()
        assert win.state.chart_neutral is None
        assert not win.color_section.fine_tuning.action_button.isChecked()
        assert not win.color_section.fine_tuning.action_button.isEnabled()
    finally:
        win.close()


def test_synthetic_chart_generates_and_activates_wb_and_tone() -> None:
    from scientific_raw.color import (
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
    from scientific_raw.workflows.inputs import _resolve_profile_inputs

    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData("gs")
        )
        win.preview_canvas.set_image(np.zeros((100, 600, 3), dtype=np.uint8))
        win._place_chart()
        assert len(win._chart_patches) == 6
        sensor = SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="RGGB",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1000.0),
        )
        manifest_path = (
            Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        )
        _, _, profile, _ = _resolve_profile_inputs(
            manifest_path, None, sensor=sensor, mode="standard"
        )
        initial = np.asarray(profile.effective_camera_neutral)
        expected = initial * np.array([0.9, 1.0, 1.1])
        values = np.array([[0.15 + 0.09 * i, 0.2 + 0.10 * i, 0.16 + 0.08 * i] for i in range(6)])
        cfa = np.zeros((200, 1200), dtype=np.float64)
        for patch, (r, g, b) in zip(win._chart_patches, values, strict=True):
            region = patch.raw
            tile = cfa[region.y0 : region.y1, region.x0 : region.x1]
            tile[0::2, 0::2], tile[0::2, 1::2] = r * 1000, g * 1000
            tile[1::2, 0::2], tile[1::2, 1::2] = g * 1000, b * 1000
        matrix = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected)
        xyz = evaluate_camera_rgb_to_xyz_d50(values, matrix)
        ref = LabReference(
            {
                p.patch_id: xyz_to_lab(v, D50_WHITE_XYZ)
                for p, v in zip(win._chart_patches, xyz, strict=True)
            },
            D50_WHITE_XYZ,
            "synthetic",
        )
        readings = [
            (p.patch_id, {}, {"lab": ref.labs[p.patch_id], "xyz_d50": v})
            for p, v in zip(win._chart_patches, xyz, strict=True)
        ]
        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=cfa, masks=None),
            sensor=sensor,
            source_sha256="synthetic-sha",
        )
        win.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win.state.manifest_path = manifest_path
        win.state.params.mode = "standard"
        win._calibration_inputs = (readings, ref, tuple(p.patch_id for p in win._chart_patches))
        win._diagnose_wb()
        np.testing.assert_allclose(win._wb_candidate, expected, atol=1e-6)
        win.color_section.fine_tuning.action_button.setChecked(True)
        assert win.state.chart_neutral == win._wb_candidate
        json.dumps(win.state.chart_wb_evidence, allow_nan=False)
        win._calibration_inputs = (readings, ref, tuple(p.patch_id for p in win._chart_patches))
        win._diagnose_tonal()
        assert win._tone_candidate is not None
        win.tone_section.fine_tuning.action_button.setChecked(True)
        assert win.state.chart_tone_nodes is not None
        assert win.state.chart_exposure_gain is None
        json.dumps(win.state.chart_tone_evidence, allow_nan=False)

        # Switching tonal model to scalar_gain clears curve nodes and computes scalar exposure gain
        win.tone_section.tone_source_combo.setCurrentIndex(
            win.tone_section.tone_source_combo.findData("scalar_gain")
        )
        assert win.state.chart_tone_nodes is None
        win._calibration_inputs = (readings, ref, tuple(p.patch_id for p in win._chart_patches))
        win._diagnose_tonal()
        win.tone_section.fine_tuning.action_button.setChecked(True)
        assert win.state.chart_exposure_gain is not None
        assert win.state.chart_tone_nodes is None
        json.dumps(win.state.chart_tone_evidence, allow_nan=False)
    finally:
        win.close()


def test_tone_requires_standard_mode_and_wb_change_invalidates_tone() -> None:
    from scientific_raw.measurement.tone_curve import build_tone_candidate

    _get_app()
    win = ScientificRawMainWindow()
    try:
        win._has_chart_measurements = True
        win._calibration_inputs = ([], None, ())
        win._tone_candidate = build_tone_candidate([0.1, 0.2, 0.4], [0.2, 0.3, 0.5])
        win._tone_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        assert not win.tone_section.fine_tuning.action_button.isCheckable()
        win.tone_section.fine_tuning.action_button.click()
        assert win.state.chart_tone_nodes is None
        assert "calibrated (scientific)" in win.chart_controls.status.text().lower()
        win.state.params.mode = "standard"
        win._sync_chart_apply_controls()
        assert win.tone_section.fine_tuning.action_button.isCheckable()
        win.tone_section.fine_tuning.action_button.setChecked(True)
        assert win.state.chart_tone_nodes is not None
        win._wb_candidate = (0.8, 1.0, 1.2)
        win._wb_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        win.color_section.fine_tuning.action_button.setChecked(True)
        assert win.state.chart_neutral == (0.8, 1.0, 1.2)
        assert win.state.chart_tone_nodes is None
        assert not win.tone_section.fine_tuning.action_button.isChecked()
    finally:
        win.close()


def test_chart_roi_obeys_catalog_ratio_and_allows_rotation() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        index = win.chart_controls.chart_combo.findData("classic")
        assert index >= 0
        win.chart_controls.chart_combo.setCurrentIndex(index)
        win.preview_canvas.set_image(np.zeros((400, 600, 3), dtype=np.uint8))
        win._place_chart()
        roi = win.preview_canvas.chart_roi
        assert roi.size().x() / roi.size().y() == pytest.approx(1.5)
        assert roi.rotatable
        roi.setAngle(12, finish=True)
        assert len(win._chart_patches) == 24
        assert any(
            p.raw_selection is not None and not p.raw_selection.all() for p in win._chart_patches
        )
    finally:
        win.close()


@pytest.mark.parametrize(
    "reason", ["CATALOG_BASELINE_EXPOSURE_UNAVAILABLE", "CATALOG_BASELINE_EXPOSURE_NOT_DOWNLOADED"]
)
def test_missing_catalog_baseline_recovers_preview_and_ignores_stale_errors(reason: str) -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.color_section.baseline_check.setChecked(True)
        generation = win._preview_generation
        error = f"[MISSING_CALIBRATION_CONTEXT] {reason}: no value\ntraceback"
        win._on_preview_error(generation - 1, True, error)
        assert win.state.params.apply_baseline_exposure
        win._on_preview_error(generation, True, error)
        assert not win.color_section.baseline_check.isChecked()
        assert not win.state.params.apply_baseline_exposure
        assert win._preview_generation > generation
        assert "BaselineExposure" in win.warnings_view.toPlainText()
        assert "turned off" in win.warnings_view.toPlainText()
        assert not win.state.params.apply_baseline_exposure
    finally:
        win.close()


def test_chart_sampling_outlines_follow_drag_and_measurement_is_invalidated() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData("classic")
        )
        win.preview_canvas.set_image(np.zeros((400, 600, 3), dtype=np.uint8))
        win._place_chart()
        canvas = win.preview_canvas
        assert len(canvas._patch_overlays) == 48
        inner = canvas._patch_overlays[1]
        old_x, old_y = inner.getData()
        old_x, old_y = old_x.copy(), old_y.copy()
        canvas.chart_roi.setPos(canvas.chart_roi.pos() + pg.Point(5, 7), finish=False)
        new_x, new_y = inner.getData()
        np.testing.assert_allclose(new_x, old_x + 5)
        np.testing.assert_allclose(new_y, old_y + 7)
        assert not win._chart_patches
        canvas.chart_roi.stateChanged(finish=True)
        assert len(win._chart_patches) == 24
    finally:
        win.close()


def test_catalog_neutral_outlines_follow_chart_rotation() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData("classic")
        )
        win.preview_canvas.set_image(np.zeros((400, 600, 3), dtype=np.uint8))
        win._place_chart()
        canvas = win.preview_canvas
        for angle in (0, 25):
            canvas.chart_roi.setAngle(angle, finish=True)
            for index, patch in enumerate(win._chart_patches):
                color = canvas._patch_overlays[2 * index].opts["pen"].color().name()
                assert (color == "#00e5ff") == (
                    patch.patch_id in {"019", "020", "021", "022", "023", "024"}
                )
                assert canvas._patch_overlays[2 * index + 1].opts["pen"].color().name() == "#ffd600"
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData("gs")
        )
        win._place_chart()
        assert all(
            canvas._patch_overlays[2 * i].opts["pen"].color().name() != "#00e5ff"
            for i in range(len(win._chart_patches))
        )
    finally:
        win.close()


@pytest.mark.parametrize("card_id,ratio", [("classic", 1.5), ("gs", 6.0), ("sg_grayscale", 3.0)])
@pytest.mark.parametrize("angle", [0, 25])
def test_chart_corner_drag_preserves_aspect(card_id: str, ratio: float, angle: int) -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData(card_id)
        )
        win.preview_canvas.set_image(np.zeros((1200, 1800, 3), dtype=np.uint8))
        win._place_chart()
        roi = win.preview_canvas.chart_roi
        roi.setAngle(angle, finish=True)
        handles = [h for h in roi.handles if h["type"] == "s"]
        assert len(handles) == 4
        for handle in handles:
            old_size = roi.size()
            desired_local = handle["pos"] * old_size + pg.Point(25, 16)
            roi.movePoint(handle["item"], roi.mapToParent(desired_local), finish=True)
            assert roi.size().x() != pytest.approx(old_size.x())
            assert roi.size().x() / roi.size().y() == pytest.approx(ratio)
    finally:
        win.close()


def test_chart_controls_visibility_and_reference_state(tmp_path) -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        controls = win.chart_controls
        canvas = win.preview_canvas
        canvas.set_image(np.zeros((100, 100, 3), dtype=np.uint8))
        canvas.place_chart_roi()
        roi = canvas.chart_roi
        controls.visibility_button.click()
        assert controls.visibility_button.text() == "Show chart"
        assert not roi.isVisible()
        controls.visibility_button.click()
        assert controls.visibility_button.text() == "Hide chart"
        assert roi.isVisible()
        controls.cgats_path = tmp_path / "reference.txt"
        controls._update_reference_style()
        assert "#1d4ed8" in controls.cgats_button.styleSheet()
        assert not controls.reset_button.styleSheet()
        controls._use_manifest()
        assert not controls.cgats_button.styleSheet()
    finally:
        win.close()


def test_top_panel_height_stays_fixed_with_status_changes() -> None:
    app = _get_app()
    win = ScientificRawMainWindow()
    win.show()
    try:
        app.processEvents()
        height = win.top_panel.height()
        status_height = win.chart_controls.status.height()
        win.chart_controls.status.setText("Mensaje largo de prueba " * 30)
        app.processEvents()
        assert win.top_panel.height() == height
        assert win.chart_controls.status.height() == status_height
        assert win.chart_controls.status.toolTip() == win.chart_controls.status.text()
    finally:
        win.close()


def test_fast_preview_warning_is_explicit() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        warning = win.zoom_bar.preview_warning
        assert warning.isHidden()
        win.zoom_bar.set_low_quality_warning(True)
        assert not warning.isHidden()
        assert "low-quality" in warning.toolTip()
        win.zoom_bar.set_low_quality_warning(False)
        assert warning.isHidden()
    finally:
        win.close()


def test_zoom_bar_shows_current_zoom_level() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        label = win.zoom_bar.zoom_level_label
        assert label.text() == "Zoom: —"
        win.preview_canvas.set_image(np.zeros((64, 96, 3), dtype=np.uint8))
        win.preview_canvas.set_zoom_percent(150.0)
        assert label.text() == "Zoom: 150%"
        # A range change that does not come from the zoom bar, as with the mouse wheel.
        win.preview_canvas.plot_widget.getViewBox().scaleBy((0.5, 0.5))
        assert label.text() == f"Zoom: {win.preview_canvas.current_zoom_percent():.0f}%"
        assert label.text() != "Zoom: 150%"
        win.preview_canvas.clear_image()
        assert label.text() == "Zoom: —"
    finally:
        win.close()


def test_point_sampling_uses_preview_lab_and_clears() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.state.raw_path = Path("synthetic.raw")
        win.preview_service._cached_path = win.state.raw_path
        win.preview_service._cached_frame = SimpleNamespace(buffer=SimpleNamespace(masks=None))
        win._latest_preview = SimpleNamespace(linear_rgb=np.ones((2, 2, 3)), calibrated_rgb=True)
        win.chart_controls.sample_button.click()
        win._sample_pixel(0, 0)
        assert len(win._point_samples) == 1
        assert "Lab D50" in win.preview_canvas.sample_label.text()
        win._sample_pixel(1, 1)
        assert len(win._point_samples) == 2
        win.chart_controls.sample_button.click()
        assert not win._point_samples
        assert win.preview_canvas.sample_label.text() == ""
        win._latest_preview.calibrated_rgb = False
        win.chart_controls.sample_button.click()
        win._sample_pixel(0, 0)
        assert not win._point_samples
        assert "Lab unavailable" in win.chart_controls.status.text()
    finally:
        win.close()


def test_scientific_console_records_changes_and_can_be_restored() -> None:
    app = _get_app()
    win = ScientificRawMainWindow()
    win.show()
    app.processEvents()
    try:
        win.state.params.exposure_ev = 1.5
        win.state.notify_params_changed(refresh_preview=False)
        win.state.status_message.emit("Procesando prueba")
        win.state.warning_occurred.emit("Advertencia de prueba")
        assert "exposure_ev" in win.log_view.toPlainText()
        assert "1.5" in win.log_view.toPlainText()
        assert "Procesando prueba" in win.log_view.toPlainText()
        assert "Advertencia de prueba" in win.warnings_view.toPlainText()
        assert "(1)" in win.console_tabs.tabText(1)

        win.log_dock.setFloating(True)
        assert win.log_dock.isFloating()
        win.log_dock.close()
        assert not win.log_dock.isVisible()
        win.log_dock.toggleViewAction().trigger()
        app.processEvents()
        assert win.log_dock.isVisible()
        win._clear_console()
        assert not win.log_view.toPlainText()
        assert not win.warnings_view.toPlainText()
        assert "(0)" in win.console_tabs.tabText(1)
    finally:
        win.close()


def test_gui_main_window_instantiates_and_updates_viewport() -> None:
    """Verify main window layout (preview left, accordion right), histogram, and zoom."""
    _get_app()
    win = ScientificRawMainWindow()
    try:
        assert win.accordion is not None
        assert win.preview_canvas is not None
        assert win.histogram is not None
        assert win.zoom_bar is not None

        # Preview panel is on the left (index 0), accordion on the right (index 1)
        splitter = win.centralWidget()
        assert isinstance(splitter, QSplitter)
        assert splitter.indexOf(win.accordion) == 1

        # Verify demosaicing section switches parameter pages cleanly
        idx = win.demosaic_section.algo_combo.findData("mlri")
        assert idx >= 0
        win.demosaic_section.algo_combo.setCurrentIndex(idx)
        assert win.state.params.demosaicing == "mlri"
        assert "radius" in win.state.params.demosaicing_params

        # Verify JPEG export option enables quality and switches away from xyz_d50
        jpeg_idx = win.export_section.format_combo.findData("jpeg")
        assert jpeg_idx >= 0
        win.export_section.format_combo.setCurrentIndex(jpeg_idx)
        assert win.export_section.quality_spin.isEnabled()
        assert not win.export_section.encoding_combo.isEnabled()
        assert win.state.params.color_space == "srgb"

        # Verify synthetic image and binned histogram update
        rgb_u8 = np.zeros((64, 96, 3), dtype=np.uint8)
        lin = np.linspace(0.0, 1.0, 64 * 96 * 3, dtype=np.float32).reshape(64, 96, 3)
        win.preview_canvas.set_image(rgb_u8, reset_zoom=True)
        win.histogram.update_from_rgb(lin, below_zero_fraction=0.0, above_one_fraction=0.0)
        win.zoom_bar.zoom_percent_selected.emit(100.0)
    finally:
        win.close()


def test_adobe_rgb_and_jpeg_export_end_to_end(tmp_path: Path) -> None:
    """Verify AdobeRGB transform and JPEG/TIFF RGB export in develop_frame_service."""
    adobe_white = xyz_d50_to_working_rgb(D50_WHITE_XYZ, color_space="adobe_rgb", apply_trc=True)
    np.testing.assert_allclose(adobe_white, [1.0, 1.0, 1.0], atol=1e-4)

    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    pattern = BAYER_PATTERNS["GBRG"]
    gt = np.full((12, 12, 3), 0.5 * 3827.0, dtype=np.float64)
    cfa_dn = remosaic_rgb_to_bayer(gt, pattern)
    frame = RawFrame(
        buffer=ImageBuffer(
            data=cfa_dn,
            descriptor=SignalDescriptor(
                domain=Domain.DECODED_CFA_DN,
                layout=Layout.BAYER,
                channels=("R", "G1", "G2", "B"),
                unit="DN",
                encoding="raw_native",
                white_balance_state=WhiteBalanceState.UNBALANCED,
                coordinate_system=CoordinateSystem.RAW_VISIBLE,
                geometry=Geometry(visible_size=(12, 12)),
                dtype="float64",
            ),
        ),
        sensor=SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="GBRG",
            black_level_per_plane={"R": 0.0, "G1": 0.0, "G2": 0.0, "B": 0.0},
            white_level_per_plane={"R": 3827.0, "G1": 3827.0, "G2": 3827.0, "B": 3827.0},
        ),
        source_sha256="acd70bbbabd0b109c03e01603058969f164ae962196af606d1867ce66dcb8053",
    )

    out_jpg = tmp_path / "out.jpg"
    _, report, _ = develop_frame_service(
        frame,
        pattern,
        output_path=out_jpg,
        manifest_path=fixture,
        color_space="adobe_rgb",
        output_format="jpeg",
        jpeg_quality=92,
    )
    assert report.status == "success"
    assert out_jpg.is_file()
    with Image.open(out_jpg) as img:
        assert img.size == (12, 12)
        assert img.mode == "RGB"


def test_export_precision_and_demosaic_changes_preserve_chart_candidates() -> None:
    from scientific_raw.measurement.tone_curve import build_tone_candidate

    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.input_section.mode_combo.setCurrentIndex(
            win.input_section.mode_combo.findData("standard")
        )
        win._has_chart_measurements = True
        win._calibration_inputs = ([], None, ())
        win._wb_candidate = (0.8, 1.0, 1.2)
        win._wb_evidence = {"synthetic": True}
        win._tone_candidate = build_tone_candidate([0.1, 0.2, 0.4], [0.15, 0.25, 0.5])
        win._tone_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        win.color_section.fine_tuning.action_button.setChecked(True)
        win._tone_candidate = build_tone_candidate([0.1, 0.2, 0.4], [0.15, 0.25, 0.5])
        win._tone_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        win.tone_section.fine_tuning.action_button.setChecked(True)
        assert win.state.chart_neutral == (0.8, 1.0, 1.2)
        assert win.state.chart_tone_nodes is not None

        # Changing export format/color_space/precision/demosaicing must NOT drop chart WB/tone
        win.export_section.cs_combo.setCurrentIndex(win.export_section.cs_combo.findData("srgb"))
        win.export_section.encoding_combo.setCurrentIndex(
            win.export_section.encoding_combo.findData("uint16")
        )
        win.export_section.format_combo.setCurrentIndex(
            win.export_section.format_combo.findData("jpeg")
        )
        win.precision_section.precision_combo.setCurrentIndex(
            win.precision_section.precision_combo.findData("float32")
        )
        win.demosaic_section.algo_combo.setCurrentIndex(
            win.demosaic_section.algo_combo.findData("bilinear")
        )
        assert win.state.chart_neutral == (0.8, 1.0, 1.2)
        assert win.state.chart_tone_nodes is not None
        assert win.color_section.fine_tuning.action_button.isChecked()
        assert win.tone_section.fine_tuning.action_button.isChecked()

        # Changing wb_mode or exposure_ev MUST drop WB/tone candidates
        win.color_section.wb_combo.setCurrentIndex(win.color_section.wb_combo.findData("camera"))
        assert win.state.chart_neutral is None
        assert win.state.chart_tone_nodes is None
        assert win._wb_candidate is None
        assert win._tone_candidate is None
    finally:
        win.close()


def test_mode_combo_controls_apply_checkboxes_without_dropping_candidates() -> None:
    from scientific_raw.calibration import CalibrationResolution

    _get_app()
    win = ScientificRawMainWindow()
    try:
        res = CalibrationResolution(
            mode="strict",
            profile_source="manifest",
            profile_semantics="matrix_reproducible",
            binding_status="compatible",
            binary_integrity="verified",
            checks=(),
            claims={},
        )
        win.state.set_calibration(res)
        win._has_chart_measurements = True
        win._calibration_inputs = ([], None, ())
        win._wb_candidate = (0.9, 1.0, 1.1)
        win._wb_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        assert not win.color_section.fine_tuning.action_button.isCheckable()
        win.color_section.fine_tuning.action_button.click()
        assert win.state.chart_neutral is None

        # Switching to standard makes button checkable and preserves candidate
        win.input_section.mode_combo.setCurrentIndex(
            win.input_section.mode_combo.findData("standard")
        )
        assert win.state.params.mode == "standard"
        assert win._wb_candidate == (0.9, 1.0, 1.1)
        assert win.color_section.fine_tuning.action_button.isEnabled()
        assert win.color_section.fine_tuning.action_button.isCheckable()
        win.color_section.fine_tuning.action_button.setChecked(True)
        assert win.state.chart_neutral == (0.9, 1.0, 1.1)

        # Switching back to strict unapplies override & makes button non-checkable, preserving candidate
        win.input_section.mode_combo.setCurrentIndex(
            win.input_section.mode_combo.findData("strict")
        )
        assert win.state.chart_neutral is None
        assert not win.color_section.fine_tuning.action_button.isChecked()
        assert not win.color_section.fine_tuning.action_button.isCheckable()
        assert win._wb_candidate == (0.9, 1.0, 1.1)
    finally:
        win.close()


def test_preview_refresh_auto_remeasures_chart_and_allows_wb_then_tonal(monkeypatch) -> None:
    from scientific_raw.color import (
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
    from scientific_raw.workflows.inputs import _resolve_profile_inputs

    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData("gs")
        )
        win.preview_canvas.set_image(np.zeros((100, 600, 3), dtype=np.uint8))
        win._place_chart()
        sensor = SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="RGGB",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1000.0),
        )
        manifest_path = (
            Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        )
        _, _, profile, _ = _resolve_profile_inputs(
            manifest_path, None, sensor=sensor, mode="standard"
        )
        initial = np.asarray(profile.effective_camera_neutral)
        expected_wb = initial * np.array([0.85, 1.0, 1.15])
        values = np.array([[0.15 + 0.09 * i, 0.2 + 0.10 * i, 0.16 + 0.08 * i] for i in range(6)])
        cfa = np.zeros((200, 1200), dtype=np.float64)
        for patch, (r, g, b) in zip(win._chart_patches, values, strict=True):
            region = patch.raw
            tile = cfa[region.y0 : region.y1, region.x0 : region.x1]
            tile[0::2, 0::2], tile[0::2, 1::2] = r * 1000.0, g * 1000.0
            tile[1::2, 0::2], tile[1::2, 1::2] = g * 1000.0, b * 1000.0
        matrix = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected_wb)
        xyz = evaluate_camera_rgb_to_xyz_d50(values, matrix)
        ref = LabReference(
            {
                p.patch_id: xyz_to_lab(v, D50_WHITE_XYZ)
                for p, v in zip(win._chart_patches, xyz, strict=True)
            },
            D50_WHITE_XYZ,
            "synthetic",
        )
        win.preview_service._cached_path = Path("synthetic.raw")
        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=cfa, masks=None),
            sensor=sensor,
            source_sha256="synthetic-sha",
        )
        win.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win.state.raw_path = Path("synthetic.raw")
        win.state.manifest_path = manifest_path
        win.input_section.mode_combo.setCurrentIndex(
            win.input_section.mode_combo.findData("standard")
        )

        # Provide synchronous preview helper
        def make_preview(neutral_override=None):
            mat = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=neutral_override)
            lin_rgb = np.zeros((100, 600, 3), dtype=np.float32)
            for patch, val in zip(win._chart_patches, values, strict=True):
                p_xyz = evaluate_camera_rgb_to_xyz_d50(val, mat)
                p_rgb = xyz_d50_to_working_rgb(
                    p_xyz, color_space="srgb", apply_srgb_trc=False, dtype="float32"
                )
                lin_rgb[
                    patch.preview.y0 : patch.preview.y1, patch.preview.x0 : patch.preview.x1
                ] = p_rgb
            return PreviewResult(np.zeros((100, 600, 3), np.uint8), lin_rgb, 0.0, 0.0, True, True)

        monkeypatch.setattr(
            "scientific_raw.gui.window_parts.chart.manifest_reference", lambda _p, _c: ref
        )
        win._latest_preview = make_preview(initial)
        win._measure_chart_cfa()
        assert win._has_chart_measurements
        assert win.measurements_table.table.rowCount() == 6
        _wait_for_tasks(win)

        win._diagnose_wb()
        assert win.preview_tabs.currentWidget() is win.wb_tab
        assert len(win.wb_tab.plot.listDataItems()) == 4
        assert "Estimated proposal" in win.wb_tab.state_label.text()
        win.preview_tabs.setCurrentWidget(win.delta_tab)
        win.color_section.fine_tuning.action_button.click()
        assert "Applied" in win.wb_tab.state_label.text()
        assert win.color_section.fine_tuning.action_button.text() == "WB applied ✓"
        # Simulate fast preview completion for the new generation without waiting on rawpy
        win._on_preview_ready(win._preview_generation, make_preview(win.state.chart_neutral))
        _wait_for_tasks(win)
        # Auto-remeasurement must have repopulated measurements & tabs without switching away from Delta-E
        assert win.preview_tabs.currentWidget() is win.delta_tab
        assert win._calibration_inputs is not None
        assert win.measurements_table.table.rowCount() == 6
        # WB tab shows Antes (dashed) vs Después (solid real) -> 4 curves
        assert len(win.wb_tab.plot.listDataItems()) == 4
        assert "→" in win.wb_tab.cards[2].value_label.text()
        # Delta-E tab shows overlaid Before (solid) + After (hatched) BarGraphItems at full width
        delta_bars = [i for i in win.delta_tab.plot.items() if isinstance(i, pg.BarGraphItem)]
        assert len(delta_bars) == 2
        assert delta_bars[0].opts["width"] == pytest.approx(0.78)
        assert delta_bars[1].opts["width"] == pytest.approx(0.78)
        assert "→" in win.delta_tab.cards[0].value_label.text()
        # Tonal calibration defaults to pchip; test scalar_gain then pchip explicitly
        assert win.tone_section.chart_model() == "pchip"
        win.tone_section.tone_source_combo.setCurrentIndex(
            win.tone_section.tone_source_combo.findData("scalar_gain")
        )
        win._diagnose_tonal()
        assert win._tone_candidate is not None
        assert win.preview_tabs.currentWidget() is win.oecf_tab
        assert len(win.oecf_tab.plot.listDataItems()) == 3
        win.tone_section.fine_tuning.action_button.click()
        assert win.state.chart_exposure_gain is not None
        assert "Applied" in win.oecf_tab.state_label.text()
        assert win.tone_section.fine_tuning.action_button.text() == "Tone applied ✓"
        win._on_preview_ready(win._preview_generation, make_preview(win.state.chart_neutral))
        _wait_for_tasks(win)
        assert len(win.oecf_tab.plot.listDataItems()) == 3
        assert "→" in win.oecf_tab.cards[1].value_label.text()

        # Switch to pchip model and confirm 4-item diagnostic plot + applied re-measure
        win.tone_section.tone_source_combo.setCurrentIndex(
            win.tone_section.tone_source_combo.findData("pchip")
        )
        win._on_preview_ready(win._preview_generation, make_preview(win.state.chart_neutral))
        _wait_for_tasks(win)
        win._diagnose_tonal()
        assert len(win.oecf_tab.plot.listDataItems()) == 4
        win.tone_section.fine_tuning.action_button.click()
        assert win.state.chart_tone_nodes is not None
        win._on_preview_ready(win._preview_generation, make_preview(win.state.chart_neutral))
        _wait_for_tasks(win)
        assert len(win.oecf_tab.plot.listDataItems()) == 3

        # Invalidating ROI clears auto-remeasurement flag
        win._invalidate_chart_measurement()
        assert not win._has_chart_measurements
    finally:
        win.close()


def test_fixed_base_scales_half_width_plots_and_two_by_two_buttons() -> None:
    from scientific_raw.measurement.reference_color import LabReference

    app = _get_app()
    win = ScientificRawMainWindow()
    win.show()
    app.processEvents()
    try:
        assert [win.preview_tabs.tabText(i) for i in range(5)] == [
            "Preview",
            "Measurements",
            "Delta-E",
            "OECF",
            "WB",
        ]
        # Verify sidebar order: 3. Tone moved right after 2. White Balance & Color
        acc_layout = win.accordion.widget().layout()
        section_titles = [
            acc_layout.itemAt(i).widget().toggle_btn.text().strip()
            for i in range(acc_layout.count() - 1)
        ]
        assert section_titles == [
            "1. Input && Calibration",
            "2. White Balance && Color",
            "3. Tone-OECF",
            "4. Demosaicing",
            "5. Optics",
            "6. Noise",
            "7. Sharpness",
            "8. Crop && Rotate",
            "9. Precision && Execution",
            "10. Output && Export",
        ]
        # Verify Fine Tuning buttons start disabled with CFA measurement tooltip
        wb_ft = win.color_section.fine_tuning
        tone_ft = win.tone_section.fine_tuning
        assert wb_ft.action_button.text() == "Estimate WB"
        assert not wb_ft.action_button.isEnabled()
        assert not wb_ft.reset_button.isEnabled()
        assert wb_ft.action_button.toolTip() == "Run CFA measurement first"
        assert wb_ft.reset_button.toolTip() == "Run CFA measurement first"
        assert tone_ft.action_button.text() == "Estimate Tone"
        assert not tone_ft.action_button.isEnabled()
        assert not tone_ft.reset_button.isEnabled()
        assert tone_ft.action_button.toolTip() == "Run CFA measurement first"
        assert tone_ft.reset_button.toolTip() == "Run CFA measurement first"

        # Verify each plot occupies the left half cleanly without aspect locking
        for tab in (win.delta_tab, win.oecf_tab, win.wb_tab):
            win.preview_tabs.setCurrentWidget(tab)
            app.processEvents()
            assert tab.plot.width() >= tab.width() * 0.45
            assert not tab.plot.getViewBox().state["aspectLocked"]

        # Small residuals must still display the meaningful [-4, 4] and [0, 5] ranges
        ref = LabReference(
            {f"{i + 1:03d}": np.array([20.0 + 12.0 * i, 0.0, 0.0]) for i in range(6)},
            D50_WHITE_XYZ,
            "test",
        )
        readings = [
            (
                f"{i + 1:03d}",
                {},
                {
                    "delta_e": 0.3,
                    "xyz_d50": D50_WHITE_XYZ * (0.05 + 0.15 * i),
                    "lab": np.array([20.0 + 12.0 * i, -0.18, 0.04]),
                },
            )
            for i in range(6)
        ]
        seq = tuple(f"{i + 1:03d}" for i in range(6))
        win.delta_tab.show_delta(readings, ref, "test")
        win.wb_tab.show_measurement(readings, ref, seq, "test")
        _, wb_y = win.wb_tab.plot.getViewBox().viewRange()
        _, delta_y = win.delta_tab.plot.getViewBox().viewRange()
        assert wb_y[0] == pytest.approx(-4.0)
        assert wb_y[1] == pytest.approx(4.0)
        assert delta_y[0] == pytest.approx(0.0)
        assert delta_y[1] == pytest.approx(5.0)

        # Large residuals must auto-expand without clipping
        large_readings = [
            (
                f"{i + 1:03d}",
                {},
                {
                    "delta_e": 8.0,
                    "xyz_d50": D50_WHITE_XYZ * (0.05 + 0.15 * i),
                    "lab": np.array([20.0 + 12.0 * i, -6.0, 7.0]),
                },
            )
            for i in range(6)
        ]
        win.delta_tab.show_delta(large_readings, ref, "test")
        win.wb_tab.show_measurement(large_readings, ref, seq, "test")
        _, wb_y_large = win.wb_tab.plot.getViewBox().viewRange()
        _, delta_y_large = win.delta_tab.plot.getViewBox().viewRange()
        assert wb_y_large[0] <= -7.0 and wb_y_large[1] >= 7.0
        assert delta_y_large[1] >= 8.5

        # Clicking Estimar WB & Estimar Tonal populates WB & OECF tabs and switches to them
        win._calibration_inputs = (readings, ref, seq)
        win._sync_chart_apply_controls()
        assert win.color_section.fine_tuning.action_button.isEnabled()
        assert win.tone_section.fine_tuning.action_button.isEnabled()
        win.color_section.fine_tuning.action_button.click()
        assert win.preview_tabs.currentWidget() is win.wb_tab
        assert "Negligible deviation" in win.wb_tab.detail_label.text()
        assert len(win.wb_tab.plot.listDataItems()) == 2
        _, wb_diag_y = win.wb_tab.plot.getViewBox().viewRange()
        assert wb_diag_y == pytest.approx([-4.0, 4.0])

        win.tone_section.fine_tuning.action_button.click()
        _wait_for_tasks(win)
        assert win.preview_tabs.currentWidget() is win.oecf_tab
        assert len(win.oecf_tab.plot.listDataItems()) == 3
        assert "EV" in win.oecf_tab.cards[0].value_label.text()
    finally:
        win.close()


def test_tonal_estimation_warns_not_recommended_when_global_delta_e_worsens(monkeypatch) -> None:
    from scientific_raw.color import (
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.measurement.plot_data import reference_lab_to_xyz
    from scientific_raw.measurement.reference_color import LabReference, delta_e_for_xyz, xyz_to_lab
    from scientific_raw.workflows.inputs import _resolve_profile_inputs

    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData("classic")
        )
        win.preview_canvas.set_image(np.zeros((400, 600, 3), dtype=np.uint8))
        win._place_chart()
        sensor = SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="RGGB",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1000.0),
        )
        manifest_path = (
            Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        )
        _, _, profile, _ = _resolve_profile_inputs(
            manifest_path, None, sensor=sensor, mode="standard"
        )
        neutral = tuple(float(v) for v in profile.effective_camera_neutral)
        mat = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=neutral)
        inv_mat = np.linalg.inv(mat)

        # Build 6 gray patches 8% darker than reference, while 18 chromatic patches match reference
        gray_ids = {f"{i:03d}" for i in range(19, 25)}
        ref_labs = {}
        cam_rgbs = {}
        for idx, patch in enumerate(win._chart_patches):
            if patch.patch_id in gray_ids:
                g_idx = idx - 18
                l_star = 20.0 + 13.0 * g_idx
                lab = np.array([l_star, 0.0, 0.0])
            else:
                lab = np.array(
                    [50.0 + (idx % 3) * 10.0, 20.0 - (idx % 4) * 10.0, -15.0 + (idx % 5) * 8.0]
                )
            ref_labs[patch.patch_id] = lab
            xyz_target = reference_lab_to_xyz(lab, D50_WHITE_XYZ)
            xyz_meas = xyz_target * 0.90 if patch.patch_id in gray_ids else xyz_target
            cam_rgbs[patch.patch_id] = inv_mat @ xyz_meas

        cfa = np.zeros((800, 1200), dtype=np.float64)
        measurements = []
        ref = LabReference(ref_labs, D50_WHITE_XYZ, "synthetic")
        for patch in win._chart_patches:
            r, g, b = cam_rgbs[patch.patch_id]
            reg = patch.raw
            tile = cfa[reg.y0 : reg.y1, reg.x0 : reg.x1]
            tile[0::2, 0::2], tile[0::2, 1::2] = r * 1000.0, g * 1000.0
            tile[1::2, 0::2], tile[1::2, 1::2] = g * 1000.0, b * 1000.0
            xyz_val = evaluate_camera_rgb_to_xyz_d50(cam_rgbs[patch.patch_id], mat)
            measurements.append(
                (
                    patch.patch_id,
                    {},
                    {
                        "xyz_d50": xyz_val,
                        "lab": xyz_to_lab(xyz_val, D50_WHITE_XYZ),
                        "delta_e": delta_e_for_xyz(
                            xyz_val, ref_labs[patch.patch_id], D50_WHITE_XYZ
                        ),
                    },
                )
            )

        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=cfa, masks=None),
            sensor=sensor,
            source_sha256="synthetic-sha",
        )
        win.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win.state.manifest_path = manifest_path
        win.state.params.mode = "standard"
        win._calibration_inputs = (measurements, ref, tuple(f"{i:03d}" for i in range(19, 25)))
        win._sync_chart_apply_controls()

        win.tone_section.fine_tuning.action_button.click()
        _wait_for_tasks(win)
        assert win.preview_tabs.currentWidget() is win.oecf_tab
        assert "not recommended" in win.oecf_tab.state_label.text()
        assert "NOT REC." in win.oecf_tab.cards[3].title_label.text()
        assert "→" in win.oecf_tab.cards[3].value_label.text()
        assert "Not recommended" in win.oecf_tab.detail_label.text()
    finally:
        win.close()


def test_wb_estimation_warns_not_recommended_when_global_delta_e_worsens() -> None:
    from scientific_raw.color import (
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.measurement.plot_data import reference_lab_to_xyz
    from scientific_raw.measurement.reference_color import LabReference, delta_e_for_xyz, xyz_to_lab
    from scientific_raw.workflows.inputs import _resolve_profile_inputs

    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(
            win.chart_controls.chart_combo.findData("classic")
        )
        win.preview_canvas.set_image(np.zeros((400, 600, 3), dtype=np.uint8))
        win._place_chart()
        sensor = SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="RGGB",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1000.0),
        )
        manifest_path = (
            Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        )
        _, _, profile, _ = _resolve_profile_inputs(
            manifest_path, None, sensor=sensor, mode="standard"
        )
        initial = np.asarray(profile.effective_camera_neutral)
        shifted = initial * np.array([0.85, 1.0, 1.15])
        mat_init = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=initial)
        mat_shift = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=shifted)
        inv_init = np.linalg.inv(mat_init)
        inv_shift = np.linalg.inv(mat_shift)

        # Grays follow shifted WB, while 18 chromatics already match initial WB -> global ΔE00 worsens
        gray_ids = {f"{i:03d}" for i in range(19, 25)}
        ref_labs = {}
        cam_rgbs = {}
        for idx, patch in enumerate(win._chart_patches):
            if patch.patch_id in gray_ids:
                g_idx = idx - 18
                lab = np.array([20.0 + 13.0 * g_idx, 0.0, 0.0])
                xyz_target = reference_lab_to_xyz(lab, D50_WHITE_XYZ)
                cam_rgbs[patch.patch_id] = inv_shift @ xyz_target
            else:
                lab = np.array(
                    [50.0 + (idx % 3) * 10.0, 20.0 - (idx % 4) * 10.0, -15.0 + (idx % 5) * 8.0]
                )
                xyz_target = reference_lab_to_xyz(lab, D50_WHITE_XYZ)
                cam_rgbs[patch.patch_id] = inv_init @ xyz_target
            ref_labs[patch.patch_id] = lab

        cfa = np.zeros((800, 1200), dtype=np.float64)
        measurements = []
        ref = LabReference(ref_labs, D50_WHITE_XYZ, "synthetic")
        for patch in win._chart_patches:
            r, g, b = cam_rgbs[patch.patch_id]
            reg = patch.raw
            tile = cfa[reg.y0 : reg.y1, reg.x0 : reg.x1]
            tile[0::2, 0::2], tile[0::2, 1::2] = r * 1000.0, g * 1000.0
            tile[1::2, 0::2], tile[1::2, 1::2] = g * 1000.0, b * 1000.0
            xyz_val = evaluate_camera_rgb_to_xyz_d50(cam_rgbs[patch.patch_id], mat_init)
            measurements.append(
                (
                    patch.patch_id,
                    {},
                    {
                        "xyz_d50": xyz_val,
                        "lab": xyz_to_lab(xyz_val, D50_WHITE_XYZ),
                        "delta_e": delta_e_for_xyz(
                            xyz_val, ref_labs[patch.patch_id], D50_WHITE_XYZ
                        ),
                    },
                )
            )

        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=cfa, masks=None),
            sensor=sensor,
            source_sha256="synthetic-sha",
        )
        win.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win.state.manifest_path = manifest_path
        win.state.params.mode = "standard"
        win._calibration_inputs = (measurements, ref, tuple(f"{i:03d}" for i in range(19, 25)))
        win._sync_chart_apply_controls()

        win.color_section.fine_tuning.action_button.click()
        _wait_for_tasks(win)
        assert win.preview_tabs.currentWidget() is win.wb_tab
        assert "not recommended" in win.wb_tab.state_label.text()
        assert "NOT REC." in win.wb_tab.cards[3].title_label.text()
        assert "→" in win.wb_tab.cards[3].value_label.text()
        assert "Not recommended" in win.wb_tab.detail_label.text()
    finally:
        win.close()


def test_fine_tuning_toggle_mutation_and_reset() -> None:
    from scientific_raw.measurement.tone_curve import build_tone_candidate

    _get_app()
    win = ScientificRawMainWindow()
    try:
        wb_ft = win.color_section.fine_tuning
        tone_ft = win.tone_section.fine_tuning

        # Before measurement: disabled with CFA tooltip
        assert not wb_ft.action_button.isEnabled()
        assert not wb_ft.reset_button.isEnabled()
        assert wb_ft.action_button.toolTip() == "Run CFA measurement first"
        assert not tone_ft.action_button.isEnabled()
        assert not tone_ft.reset_button.isEnabled()
        assert tone_ft.action_button.toolTip() == "Run CFA measurement first"

        # After measurement: Estimate enabled, Reset still disabled until candidate exists
        win.state.params.mode = "standard"
        win._has_chart_measurements = True
        win._calibration_inputs = ([], None, ())
        win._sync_chart_apply_controls()
        assert wb_ft.action_button.isEnabled()
        assert wb_ft.action_button.text() == "Estimate WB"
        assert not wb_ft.action_button.isCheckable()
        assert tone_ft.action_button.isEnabled()
        assert tone_ft.action_button.text() == "Estimate Tone"
        assert not tone_ft.action_button.isCheckable()

        # Simulate WB estimation -> mutates to Apply WB + Reset enabled
        win._wb_candidate = (0.85, 1.0, 1.15)
        win._wb_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        assert wb_ft.action_button.text() == "Apply WB"
        assert wb_ft.action_button.isCheckable()
        assert not wb_ft.action_button.isChecked()
        assert wb_ft.reset_button.isEnabled()

        # Click Apply WB -> applies WB and mutates to WB applied ✓
        wb_ft.action_button.click()
        assert win.state.chart_neutral == (0.85, 1.0, 1.15)
        assert wb_ft.action_button.isChecked()
        assert wb_ft.action_button.text() == "WB applied ✓"

        # Click Reset -> clears WB and returns to Estimate WB
        wb_ft.reset_button.click()
        assert win.state.chart_neutral is None
        assert win._wb_candidate is None
        assert wb_ft.action_button.text() == "Estimate WB"
        assert not wb_ft.action_button.isCheckable()
        assert not wb_ft.reset_button.isEnabled()

        # Same toggle + Reset cycle for Tone
        win._tone_candidate = build_tone_candidate([0.1, 0.3, 0.6], [0.15, 0.35, 0.65])
        win._tone_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        assert tone_ft.action_button.text() == "Apply Tone"
        assert tone_ft.action_button.isCheckable()
        assert tone_ft.reset_button.isEnabled()

        tone_ft.action_button.click()
        assert win.state.chart_tone_nodes is not None
        assert tone_ft.action_button.isChecked()
        assert tone_ft.action_button.text() == "Tone applied ✓"

        tone_ft.reset_button.click()
        assert win.state.chart_tone_nodes is None
        assert win._tone_candidate is None
        assert tone_ft.action_button.text() == "Estimate Tone"
        assert not tone_ft.action_button.isCheckable()
        assert not tone_ft.reset_button.isEnabled()
    finally:
        win.close()


def test_histogram_channels_0_255_axis_and_patch_selection_view() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        hist = win.histogram
        assert hist.channel_combo.currentData() == "luminance"
        assert hist.channel_combo.currentText() == "Luminance"
        assert [hist.channel_combo.itemData(i) for i in range(hist.channel_combo.count())] == [
            "luminance",
            "rgb",
            "r",
            "g",
            "b",
        ]
        assert not hist.scope_button.isEnabled()
        assert hist.scope_button.text() == "Full image"
        assert hist.scope_button.toolTip() == "Run CFA measurement first"

        x_range, _ = hist.plot.getViewBox().viewRange()
        assert x_range[0] <= 0.0 and x_range[1] >= 255.0

        lin = np.linspace(0.05, 0.95, 32 * 48 * 3, dtype=np.float32).reshape(32, 48, 3)
        hist.update_from_rgb(lin)
        assert hist._curves["luminance"].isVisible()
        assert not hist._curves["r"].isVisible()

        hist.channel_combo.setCurrentIndex(hist.channel_combo.findData("rgb"))
        assert hist._curves["r"].isVisible()
        assert hist._curves["g"].isVisible()
        assert hist._curves["b"].isVisible()
        assert not hist._curves["luminance"].isVisible()

        patch_samples = np.array(
            [[0.2, 0.2, 0.2], [0.5, 0.5, 0.5], [0.8, 0.8, 0.8]], dtype=np.float32
        )
        patch_means = [
            ("001", np.array([0.2, 0.2, 0.2])),
            ("002", np.array([0.5, 0.5, 0.5])),
            ("003", np.array([0.8, 0.8, 0.8])),
        ]
        hist.set_measured_patches(patch_samples, patch_means)
        assert hist.scope_button.isEnabled()
        hist.scope_button.click()
        assert hist.scope_button.isChecked()
        assert hist.scope_button.text() == "Selection"
        assert len(hist._patch_lines) == 3

        hist.clear_measured_patches()
        assert not hist.scope_button.isEnabled()
        assert not hist.scope_button.isChecked()
        assert hist.scope_button.text() == "Full image"
        assert len(hist._patch_lines) == 0
    finally:
        win.close()


def test_histogram_widget_linear_and_trc_modes() -> None:
    """Verify HistogramWidget switches between linear and gamma/TRC output spaces."""
    _get_app()
    win = ScientificRawMainWindow()
    try:
        hist = win.histogram
        gray_lin = np.full((16, 16, 3), 0.18, dtype=np.float32)
        hist.update_from_rgb(gray_lin, below_zero_fraction=0.0, above_one_fraction=0.0)

        def _peak_x(mode_key: str) -> float:
            idx = hist.scale_combo.findData(mode_key)
            assert idx >= 0
            hist.scale_combo.setCurrentIndex(idx)
            x, y = hist._curves["luminance"].getData()
            return float(x[int(np.argmax(y))])

        assert [hist.scale_combo.itemText(i) for i in range(hist.scale_combo.count())] == [
            "sRGB",
            "AdobeRGB",
            "ProphotoRGB",
            "Gamma 2.2",
            "Linear",
        ]

        x_linear = _peak_x("linear")
        assert 0.15 * 255.0 <= x_linear <= 0.21 * 255.0

        x_srgb = _peak_x("srgb")
        assert 0.43 * 255.0 <= x_srgb <= 0.49 * 255.0

        x_adobe = _peak_x("adobe_rgb")
        assert 0.43 * 255.0 <= x_adobe <= 0.49 * 255.0

        x_prophoto = _peak_x("prophoto")
        assert 0.36 * 255.0 <= x_prophoto <= 0.42 * 255.0

        x_gamma22 = _peak_x("gamma_2_2")
        assert 0.43 * 255.0 <= x_gamma22 <= 0.49 * 255.0

        # With XYZ_D50 provided, a saturated green out-of-gamut in sRGB is in-gamut in ProPhoto
        xyz_wide = np.full((8, 8, 3), [0.15, 0.50, 0.05], dtype=np.float32)
        lin_srgb = xyz_d50_to_working_rgb(
            xyz_wide, color_space="srgb", apply_trc=False, dtype="float32"
        )
        hist.update_from_rgb(lin_srgb, xyz_d50=xyz_wide)

        hist.scale_combo.setCurrentIndex(hist.scale_combo.findData("srgb"))
        assert "<0: 0.00%" not in hist.range_label.text()

        hist.scale_combo.setCurrentIndex(hist.scale_combo.findData("prophoto"))
        assert "<0: 0.00%" in hist.range_label.text()
    finally:
        win.close()
