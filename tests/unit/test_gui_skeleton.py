"""Smoke tests for the Scientific RAW PySide6 + PyQtGraph GUI skeleton."""

from __future__ import annotations

import os
import json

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


def test_chart_roi_is_invalidated_on_chart_change() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.catalog = Catalog(1, "test", (Chart("grid", "Grid", 1, ("oecf",),
            {"kind": "rectangular_grid", "columns": 2, "rows": 1, "inset": 0.1}),))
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
        win.chart_controls.catalog = Catalog(1, "test", (Chart("grid", "Grid", 1, ("oecf",),
            {"kind": "rectangular_grid", "columns": 2, "rows": 1, "inset": 0.1}),))
        win.chart_controls.chart_combo.clear()
        win.chart_controls.chart_combo.addItem("Grid", "grid")
        win.preview_canvas.set_image(np.zeros((100, 100, 3), dtype=np.uint8))
        win._place_chart()
        win.state.raw_path = Path("synthetic.raw")
        win.preview_service._cached_path = win.state.raw_path
        win.preview_service._cached_frame = SimpleNamespace(buffer=SimpleNamespace(data=np.ones((200, 200)), masks=None))
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win._latest_preview = PreviewResult(np.zeros((100, 100, 3), np.uint8),
                                            np.ones((100, 100, 3), np.float32), 0, 0, False)
        win._measure_chart_cfa()
        assert win.preview_tabs.tabText(0) == "Preview"
        assert win.preview_tabs.tabText(1) == "Mediciones"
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


def test_delta_e_summary_counts_only_available_values() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        raw = {name: {"mean": 1} for name in ("R", "G1", "G2", "B")}
        base = {"rgb": np.ones(3), "lab": np.zeros(3), "count": 5}
        readings = [("one", raw, {**base, "delta_e": 1.0}),
                    ("two", raw, {**base, "delta_e": 3.0}),
                    ("unmatched", raw, dict(base))]
        win.measurements_table.show_measurements(readings, True, "referencia")
        summary = win.measurements_table.delta_summary.text()
        assert "media: 2.000" in summary
        assert "máximo: 3.000" in summary and "mínimo: 1.000" in summary
        assert "2/3" in summary
        assert win.measurements_table.table.item(2, 12).text() == "—"
        win.measurements_table.show_comparison([{"patch_id": "two", "difference": [.1, -.2, .3]}])
        assert win.measurements_table.table.item(1, 13).text() == "0.1"
        assert win.measurements_table.table.item(0, 13).text() == "—"
        win.measurements_table.clear_comparison()
        assert win.measurements_table.table.item(1, 13).text() == "—"
        win.measurements_table.clear_measurements()
        assert "sin comparación" in win.measurements_table.delta_summary.text()
    finally:
        win.close()


def test_measurement_pipeline_compares_manifest_reference(tmp_path: Path) -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        path = tmp_path / "reference.json"
        target = {"catalog_card_id": "classic", "illuminant": "D50", "observer": "CIE_1931_2",
                  "white_point": D50_WHITE_XYZ.tolist(), "patches": [{"patch_id": "A1", "lab": [100, 0, 0]}]}
        path.write_text(json.dumps({"reference_target": target}), encoding="utf-8")
        win.chart_controls.chart_combo.setCurrentIndex(win.chart_controls.chart_combo.findData("classic"))
        win.preview_canvas.set_image(np.zeros((100, 150, 3), dtype=np.uint8))
        win._place_chart()
        win.state.raw_path = Path("synthetic.raw")
        win.state.manifest_path = path
        win.preview_service._cached_path = win.state.raw_path
        win.preview_service._cached_frame = SimpleNamespace(buffer=SimpleNamespace(data=np.ones((200, 300)), masks=None))
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        white_rgb = xyz_d50_to_working_rgb(D50_WHITE_XYZ, color_space="srgb", dtype="float32")
        rgb = np.broadcast_to(white_rgb, (100, 150, 3)).copy()
        win._latest_preview = PreviewResult(np.zeros((100, 150, 3), np.uint8), rgb, 0, 0, True, True)
        win._measure_chart_cfa()
        assert float(win.measurements_table.table.item(0, 12).text()) == pytest.approx(0, abs=1e-4)
        assert "1/24" in win.measurements_table.delta_summary.text()
        assert win.measurements_table.table.item(1, 12).text() == "—"
        assert win.preview_tabs.tabText(2) == "Delta-E"
        assert win.preview_tabs.tabText(3) == "OECF"
        assert win.preview_tabs.tabText(4) == "WB"
        assert any(isinstance(item, pg.BarGraphItem) for item in win.delta_tab.plot.items())
        assert "Sin pares válidos" in win.oecf_tab.detail_label.text()
        win.chart_controls.chart_combo.setCurrentIndex(-1)
        assert "pendiente" in win.delta_tab.detail_label.text()
    finally:
        win.close()


def test_measurement_table_columns_share_available_width() -> None:
    from PySide6.QtWidgets import QHeaderView
    _get_app()
    win = ScientificRawMainWindow()
    try:
        header = win.measurements_table.table.horizontalHeader()
        assert not header.stretchLastSection()
        assert all(header.sectionResizeMode(i) == QHeaderView.ResizeMode.Stretch for i in range(header.count()))
    finally:
        win.close()


def test_oecf_and_wb_tabs_display_identity_and_measured_curves() -> None:
    from scientific_raw.measurement.reference_color import LabReference
    _get_app()
    win = ScientificRawMainWindow()
    try:
        reference = LabReference({"sample-001": np.array([50., 0, 0]),
                                  "sample-002": np.array([100., 0, 0])}, D50_WHITE_XYZ, "test")
        readings = [("sample-001", {}, {"delta_e": 1., "xyz_d50": D50_WHITE_XYZ * .3, "lab": np.array([50, 2, -3])}),
                    ("sample-002", {}, {"delta_e": 2., "xyz_d50": D50_WHITE_XYZ, "lab": np.array([100, -1, 4])})]
        win.oecf_tab.show_measurement(readings, reference, ("sample-001", "sample-002"), "test")
        win.wb_tab.show_measurement(readings, reference, ("sample-001", "sample-002"), "test")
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
        ref = LabReference({"sample-001": np.array([50., 2, -1]), "sample-002": np.array([100., 1, 1])}, D50_WHITE_XYZ, "test")
        readings = [("sample-001", {}, {"xyz_d50": D50_WHITE_XYZ * .3, "lab": np.array([50., 3, 1])}),
                    ("sample-002", {}, {"xyz_d50": D50_WHITE_XYZ * .8, "lab": np.array([100., 2, 3])})]
        win._calibration_inputs = (readings, ref, ("sample-001", "sample-002"))
        win.chart_controls.tonal_button.click()
        assert win.preview_tabs.currentWidget() is win.oecf_tab
        assert "No aplicada" in win.oecf_tab.detail_label.text()
        win.chart_controls.wb_button.click()
        assert win.preview_tabs.currentWidget() is win.wb_tab
        assert "Δa* medio 1" in win.wb_tab.detail_label.text()
        assert "Δb* medio 2" in win.wb_tab.detail_label.text()
        assert "Candidato WB no disponible" in win.wb_tab.detail_label.text()
    finally:
        win.close()


def test_chart_wb_activation_and_roi_change_invalidation() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win._wb_candidate = (.8, 1., 1.2)
        win._wb_evidence = {"synthetic": True}
        win.state.params.mode = "experimental"
        win.chart_controls.apply_wb.setEnabled(True)
        win.chart_controls.apply_wb.setChecked(True)
        assert win.state.chart_neutral == (.8, 1., 1.2)
        win._invalidate_chart_measurement()
        assert win.state.chart_neutral is None
        assert not win.chart_controls.apply_wb.isChecked()
        assert not win.chart_controls.apply_wb.isEnabled()
    finally:
        win.close()


def test_synthetic_chart_generates_and_activates_wb_and_tone() -> None:
    from scientific_raw.color import compute_camera_to_xyz_d50_matrix, evaluate_camera_rgb_to_xyz_d50
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
    from scientific_raw.workflows.pipeline import _resolve_profile_inputs
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(win.chart_controls.chart_combo.findData("gs"))
        win.preview_canvas.set_image(np.zeros((100, 600, 3), dtype=np.uint8))
        win._place_chart()
        assert len(win._chart_patches) == 6
        sensor = SensorMetadata(camera_model="NIKON CORPORATION NIKON D90", cfa_pattern="RGGB",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1000.))
        manifest_path = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        _, _, profile, _ = _resolve_profile_inputs(manifest_path, None, sensor=sensor, mode="experimental")
        initial = np.asarray(profile.effective_camera_neutral)
        expected = initial * np.array([.9, 1., 1.1])
        values = np.array([[.15+.09*i, .2+.10*i, .16+.08*i] for i in range(6)])
        cfa = np.zeros((200, 1200), dtype=np.float64)
        for patch, (r, g, b) in zip(win._chart_patches, values):
            region = patch.raw
            tile = cfa[region.y0:region.y1, region.x0:region.x1]
            tile[0::2, 0::2], tile[0::2, 1::2] = r*1000, g*1000
            tile[1::2, 0::2], tile[1::2, 1::2] = g*1000, b*1000
        matrix = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected)
        xyz = evaluate_camera_rgb_to_xyz_d50(values, matrix)
        ref = LabReference({p.patch_id: xyz_to_lab(v, D50_WHITE_XYZ) for p, v in zip(win._chart_patches, xyz)},
                           D50_WHITE_XYZ, "synthetic")
        readings = [(p.patch_id, {}, {"lab": ref.labs[p.patch_id], "xyz_d50": v}) for p, v in zip(win._chart_patches, xyz)]
        win.preview_service._cached_frame = SimpleNamespace(buffer=SimpleNamespace(data=cfa, masks=None),
                                                            sensor=sensor, source_sha256="synthetic-sha")
        win.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win.state.manifest_path = manifest_path
        win.state.params.mode = "experimental"
        win._calibration_inputs = (readings, ref, tuple(p.patch_id for p in win._chart_patches))
        win._diagnose_wb()
        np.testing.assert_allclose(win._wb_candidate, expected, atol=1e-6)
        win.chart_controls.apply_wb.setChecked(True)
        assert win.state.chart_neutral == win._wb_candidate
        json.dumps(win.state.chart_wb_evidence, allow_nan=False)
        win._calibration_inputs = (readings, ref, tuple(p.patch_id for p in win._chart_patches))
        win._diagnose_tonal()
        assert win._tone_candidate is not None
        win.chart_controls.apply_tone.setChecked(True)
        assert win.state.chart_exposure_gain is not None
        assert win.state.chart_tone_nodes is None
        json.dumps(win.state.chart_tone_evidence, allow_nan=False)

        # Switching tonal model to pchip clears scalar gain and builds monotone curve nodes
        win.chart_controls.tone_model_combo.setCurrentIndex(
            win.chart_controls.tone_model_combo.findData("pchip")
        )
        assert win.state.chart_exposure_gain is None
        win._calibration_inputs = (readings, ref, tuple(p.patch_id for p in win._chart_patches))
        win._diagnose_tonal()
        win.chart_controls.apply_tone.setChecked(True)
        assert win.state.chart_tone_nodes is not None
        assert win.state.chart_exposure_gain is None
        json.dumps(win.state.chart_tone_evidence, allow_nan=False)
    finally:
        win.close()


def test_tone_requires_experimental_mode_and_wb_change_invalidates_tone() -> None:
    from scientific_raw.measurement.tone_curve import build_tone_candidate
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win._tone_candidate = build_tone_candidate([.1, .2, .4], [.2, .3, .5])
        win._tone_evidence = {"synthetic": True}
        win.chart_controls.apply_tone.setEnabled(True)
        win.chart_controls.apply_tone.setChecked(True)
        assert win.state.chart_tone_nodes is None
        assert not win.chart_controls.apply_tone.isChecked()
        win.state.params.mode = "experimental"
        win.chart_controls.apply_tone.setChecked(True)
        assert win.state.chart_tone_nodes is not None
        win._wb_candidate = (.8, 1., 1.2)
        win._wb_evidence = {"synthetic": True}
        win.chart_controls.apply_wb.setEnabled(True)
        win.chart_controls.apply_wb.setChecked(True)
        assert win.state.chart_neutral == (.8, 1., 1.2)
        assert win.state.chart_tone_nodes is None
        assert not win.chart_controls.apply_tone.isChecked()
    finally:
        win.close()


def test_comparison_worker_reports_synthetic_result() -> None:
    app = _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.catalog = Catalog(1, "test", (Chart("grid", "Grid", 1, ("oecf",),
            {"kind": "rectangular_grid", "columns": 2, "rows": 1, "inset": .1}),))
        win.chart_controls.chart_combo.clear()
        win.chart_controls.chart_combo.addItem("Grid", "grid")
        win.preview_canvas.set_image(np.zeros((40, 60, 3), np.uint8))
        win._place_chart()
        sensor = SimpleNamespace(black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.),
                                 white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 100.))
        win.preview_service._cached_frame = SimpleNamespace(buffer=SimpleNamespace(data=np.ones((80, 120)), masks=None), sensor=sensor)
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win._latest_preview = PreviewResult(np.zeros((40, 60, 3), np.uint8), np.ones((40, 60, 3), np.float32), 0, 0, False)
        win.state.params.demosaicing = "bilinear"
        win._compare_demosaicing()
        assert win.pool.waitForDone(10000)
        app.processEvents()
        assert "2 parches" in win.chart_controls.status.text()
        assert "no verificado físicamente" in win.chart_controls.status.text()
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
        assert any(p.raw_selection is not None and not p.raw_selection.all() for p in win._chart_patches)
    finally:
        win.close()


def test_chart_sampling_outlines_follow_drag_and_measurement_is_invalidated() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(win.chart_controls.chart_combo.findData("classic"))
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


@pytest.mark.parametrize("card_id,ratio", [("classic", 1.5), ("gs", 6.0), ("sg_grayscale", 3.0)])
@pytest.mark.parametrize("angle", [0, 25])
def test_chart_corner_drag_preserves_aspect(card_id: str, ratio: float, angle: int) -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(win.chart_controls.chart_combo.findData(card_id))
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


def test_chart_controls_share_first_row() -> None:
    _get_app()
    win = ScientificRawMainWindow()
    try:
        controls = win.chart_controls
        row = controls.layout().itemAt(0, controls.layout().ItemRole.FieldRole).layout()
        assert [row.itemAt(i).widget() for i in range(row.count())] == [
            controls.chart_combo, controls.place_button, controls.measure_button
        ]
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
        win.input_section.mode_combo.setCurrentIndex(win.input_section.mode_combo.findData("experimental"))
        win._wb_candidate = (0.8, 1.0, 1.2)
        win._wb_evidence = {"synthetic": True}
        win._tone_candidate = build_tone_candidate([0.1, 0.2, 0.4], [0.15, 0.25, 0.5])
        win._tone_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        win.chart_controls.apply_wb.setChecked(True)
        win._tone_candidate = build_tone_candidate([0.1, 0.2, 0.4], [0.15, 0.25, 0.5])
        win._tone_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        win.chart_controls.apply_tone.setChecked(True)
        assert win.state.chart_neutral == (0.8, 1.0, 1.2)
        assert win.state.chart_tone_nodes is not None

        # Changing export format/color_space/precision/demosaicing must NOT drop chart WB/tone
        win.export_section.cs_combo.setCurrentIndex(win.export_section.cs_combo.findData("srgb"))
        win.export_section.encoding_combo.setCurrentIndex(win.export_section.encoding_combo.findData("uint16"))
        win.export_section.format_combo.setCurrentIndex(win.export_section.format_combo.findData("jpeg"))
        win.precision_section.precision_combo.setCurrentIndex(win.precision_section.precision_combo.findData("float32"))
        win.demosaic_section.algo_combo.setCurrentIndex(win.demosaic_section.algo_combo.findData("bilinear"))
        assert win.state.chart_neutral == (0.8, 1.0, 1.2)
        assert win.state.chart_tone_nodes is not None
        assert win.chart_controls.apply_wb.isChecked()
        assert win.chart_controls.apply_tone.isChecked()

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
        win._wb_candidate = (0.9, 1.0, 1.1)
        win._wb_evidence = {"synthetic": True}
        win._sync_chart_apply_controls()
        assert not win.chart_controls.apply_wb.isEnabled()

        # Switching to experimental enables apply_wb and preserves candidate
        win.input_section.mode_combo.setCurrentIndex(win.input_section.mode_combo.findData("experimental"))
        assert win.state.params.mode == "experimental"
        assert win._wb_candidate == (0.9, 1.0, 1.1)
        assert win.chart_controls.apply_wb.isEnabled()
        win.chart_controls.apply_wb.setChecked(True)
        assert win.state.chart_neutral == (0.9, 1.0, 1.1)

        # Switching back to strict unapplies override & disables checkbox, preserving candidate
        win.input_section.mode_combo.setCurrentIndex(win.input_section.mode_combo.findData("strict"))
        assert win.state.chart_neutral is None
        assert not win.chart_controls.apply_wb.isChecked()
        assert not win.chart_controls.apply_wb.isEnabled()
        assert win._wb_candidate == (0.9, 1.0, 1.1)
    finally:
        win.close()


def test_preview_refresh_auto_remeasures_chart_and_allows_wb_then_tonal(monkeypatch) -> None:
    from scientific_raw.color import compute_camera_to_xyz_d50_matrix, evaluate_camera_rgb_to_xyz_d50
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
    from scientific_raw.workflows.pipeline import _resolve_profile_inputs
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(win.chart_controls.chart_combo.findData("gs"))
        win.preview_canvas.set_image(np.zeros((100, 600, 3), dtype=np.uint8))
        win._place_chart()
        sensor = SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="RGGB",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1000.0),
        )
        manifest_path = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        _, _, profile, _ = _resolve_profile_inputs(manifest_path, None, sensor=sensor, mode="experimental")
        initial = np.asarray(profile.effective_camera_neutral)
        expected_wb = initial * np.array([0.85, 1.0, 1.15])
        values = np.array([[0.15 + 0.09 * i, 0.2 + 0.10 * i, 0.16 + 0.08 * i] for i in range(6)])
        cfa = np.zeros((200, 1200), dtype=np.float64)
        for patch, (r, g, b) in zip(win._chart_patches, values):
            region = patch.raw
            tile = cfa[region.y0:region.y1, region.x0:region.x1]
            tile[0::2, 0::2], tile[0::2, 1::2] = r * 1000.0, g * 1000.0
            tile[1::2, 0::2], tile[1::2, 1::2] = g * 1000.0, b * 1000.0
        matrix = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected_wb)
        xyz = evaluate_camera_rgb_to_xyz_d50(values, matrix)
        ref = LabReference({p.patch_id: xyz_to_lab(v, D50_WHITE_XYZ) for p, v in zip(win._chart_patches, xyz)},
                           D50_WHITE_XYZ, "synthetic")
        win.preview_service._cached_path = Path("synthetic.raw")
        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=cfa, masks=None), sensor=sensor, source_sha256="synthetic-sha"
        )
        win.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win.state.raw_path = Path("synthetic.raw")
        win.state.manifest_path = manifest_path
        win.input_section.mode_combo.setCurrentIndex(win.input_section.mode_combo.findData("experimental"))

        # Provide synchronous preview helper
        def make_preview(neutral_override=None):
            mat = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=neutral_override)
            lin_rgb = np.zeros((100, 600, 3), dtype=np.float32)
            for patch, val in zip(win._chart_patches, values):
                p_xyz = evaluate_camera_rgb_to_xyz_d50(val, mat)
                p_rgb = xyz_d50_to_working_rgb(p_xyz, color_space="srgb", apply_srgb_trc=False, dtype="float32")
                lin_rgb[patch.preview.y0:patch.preview.y1, patch.preview.x0:patch.preview.x1] = p_rgb
            return PreviewResult(np.zeros((100, 600, 3), np.uint8), lin_rgb, 0.0, 0.0, True, True)

        monkeypatch.setattr("scientific_raw.gui.main_window.manifest_reference", lambda _p, _c: ref)
        win._latest_preview = make_preview(initial)
        win._measure_chart_cfa()
        assert win._has_chart_measurements
        assert win.measurements_table.table.rowCount() == 6

        win._diagnose_wb()
        assert win.preview_tabs.currentWidget() is win.wb_tab
        assert len(win.wb_tab.plot.listDataItems()) == 4
        assert "Propuesta estimada" in win.wb_tab.state_label.text()
        win.preview_tabs.setCurrentWidget(win.delta_tab)
        win.chart_controls.apply_wb.setChecked(True)
        assert "Aplicado" in win.wb_tab.state_label.text()
        assert win.chart_controls.apply_wb.text() == "WB aplicado ✓"
        # Simulate fast preview completion for the new generation without waiting on rawpy
        win._on_preview_ready(win._preview_generation, make_preview(win.state.chart_neutral))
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
        # Tonal calibration must work immediately without manual Medir CFA (first scalar_gain, then pchip)
        win._diagnose_tonal()
        assert win._tone_candidate is not None
        assert win.preview_tabs.currentWidget() is win.oecf_tab
        assert len(win.oecf_tab.plot.listDataItems()) == 3
        win.chart_controls.apply_tone.setChecked(True)
        assert win.state.chart_exposure_gain is not None
        assert "Aplicada" in win.oecf_tab.state_label.text()
        assert win.chart_controls.apply_tone.text() == "Tonal aplicada ✓"
        win._on_preview_ready(win._preview_generation, make_preview(win.state.chart_neutral))
        assert len(win.oecf_tab.plot.listDataItems()) == 3
        assert "→" in win.oecf_tab.cards[1].value_label.text()

        # Switch to pchip model and confirm 4-item diagnostic plot + applied re-measure
        win.chart_controls.tone_model_combo.setCurrentIndex(
            win.chart_controls.tone_model_combo.findData("pchip")
        )
        win._on_preview_ready(win._preview_generation, make_preview(win.state.chart_neutral))
        win._diagnose_tonal()
        assert len(win.oecf_tab.plot.listDataItems()) == 4
        win.chart_controls.apply_tone.setChecked(True)
        assert win.state.chart_tone_nodes is not None
        win._on_preview_ready(win._preview_generation, make_preview(win.state.chart_neutral))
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
        assert [win.preview_tabs.tabText(i) for i in range(5)] == ["Preview", "Mediciones", "Delta-E", "OECF", "WB"]
        # Verify 2x2 button grid [Estimar WB] [Aplicar WB] / [Estimar Tonal] [Aplicar Tonal]
        assert win.chart_controls.wb_button.text() == "Estimar WB"
        assert win.chart_controls.apply_wb.text() == "Aplicar WB"
        assert win.chart_controls.apply_wb.isCheckable()
        assert win.chart_controls.tonal_button.text() == "Estimar Tonal"
        assert win.chart_controls.apply_tone.text() == "Aplicar Tonal"
        assert win.chart_controls.apply_tone.isCheckable()

        # Verify each plot occupies the left half cleanly without aspect locking
        for tab in (win.delta_tab, win.oecf_tab, win.wb_tab):
            win.preview_tabs.setCurrentWidget(tab)
            app.processEvents()
            assert tab.plot.width() >= tab.width() * 0.45
            assert not tab.plot.getViewBox().state["aspectLocked"]

        # Small residuals must still display the meaningful [-4, 4] and [0, 5] ranges
        ref = LabReference(
            {f"sample-{i+1:03d}": np.array([20.0 + 12.0 * i, 0.0, 0.0]) for i in range(6)},
            D50_WHITE_XYZ,
            "test",
        )
        readings = [
            (
                f"sample-{i+1:03d}",
                {},
                {
                    "delta_e": 0.3,
                    "xyz_d50": D50_WHITE_XYZ * (0.05 + 0.15 * i),
                    "lab": np.array([20.0 + 12.0 * i, -0.18, 0.04]),
                },
            )
            for i in range(6)
        ]
        seq = tuple(f"sample-{i+1:03d}" for i in range(6))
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
                f"sample-{i+1:03d}",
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
        win.chart_controls.wb_button.click()
        assert win.preview_tabs.currentWidget() is win.wb_tab
        assert "Desviación despreciable" in win.wb_tab.detail_label.text()
        assert len(win.wb_tab.plot.listDataItems()) == 2
        _, wb_diag_y = win.wb_tab.plot.getViewBox().viewRange()
        assert wb_diag_y == pytest.approx([-4.0, 4.0])

        win.chart_controls.tonal_button.click()
        assert win.preview_tabs.currentWidget() is win.oecf_tab
        assert len(win.oecf_tab.plot.listDataItems()) == 3
        assert "EV" in win.oecf_tab.cards[0].value_label.text()
    finally:
        win.close()


def test_tonal_estimation_warns_not_recommended_when_global_delta_e_worsens(monkeypatch) -> None:
    from scientific_raw.color import compute_camera_to_xyz_d50_matrix, evaluate_camera_rgb_to_xyz_d50
    from scientific_raw.measurement.plot_data import reference_lab_to_xyz
    from scientific_raw.measurement.reference_color import LabReference, delta_e_for_xyz, xyz_to_lab
    from scientific_raw.workflows.pipeline import _resolve_profile_inputs
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(win.chart_controls.chart_combo.findData("classic"))
        win.preview_canvas.set_image(np.zeros((400, 600, 3), dtype=np.uint8))
        win._place_chart()
        sensor = SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="RGGB",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1000.0),
        )
        manifest_path = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        _, _, profile, _ = _resolve_profile_inputs(manifest_path, None, sensor=sensor, mode="experimental")
        neutral = tuple(float(v) for v in profile.effective_camera_neutral)
        mat = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=neutral)
        inv_mat = np.linalg.inv(mat)

        # Build 6 gray patches 8% darker than reference, while 18 chromatic patches match reference
        gray_ids = {f"sample-{i:03d}" for i in range(19, 25)}
        ref_labs = {}
        cam_rgbs = {}
        for idx, patch in enumerate(win._chart_patches):
            if patch.patch_id in gray_ids:
                g_idx = idx - 18
                l_star = 20.0 + 13.0 * g_idx
                lab = np.array([l_star, 0.0, 0.0])
            else:
                lab = np.array([50.0 + (idx % 3) * 10.0, 20.0 - (idx % 4) * 10.0, -15.0 + (idx % 5) * 8.0])
            ref_labs[patch.patch_id] = lab
            xyz_target = reference_lab_to_xyz(lab, D50_WHITE_XYZ)
            xyz_meas = xyz_target * 0.90 if patch.patch_id in gray_ids else xyz_target
            cam_rgbs[patch.patch_id] = (inv_mat @ xyz_meas)

        cfa = np.zeros((800, 1200), dtype=np.float64)
        measurements = []
        ref = LabReference(ref_labs, D50_WHITE_XYZ, "synthetic")
        for patch in win._chart_patches:
            r, g, b = cam_rgbs[patch.patch_id]
            reg = patch.raw
            tile = cfa[reg.y0:reg.y1, reg.x0:reg.x1]
            tile[0::2, 0::2], tile[0::2, 1::2] = r * 1000.0, g * 1000.0
            tile[1::2, 0::2], tile[1::2, 1::2] = g * 1000.0, b * 1000.0
            xyz_val = evaluate_camera_rgb_to_xyz_d50(cam_rgbs[patch.patch_id], mat)
            measurements.append((
                patch.patch_id,
                {},
                {
                    "xyz_d50": xyz_val,
                    "lab": xyz_to_lab(xyz_val, D50_WHITE_XYZ),
                    "delta_e": delta_e_for_xyz(xyz_val, ref_labs[patch.patch_id], D50_WHITE_XYZ),
                },
            ))

        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=cfa, masks=None), sensor=sensor, source_sha256="synthetic-sha"
        )
        win.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win.state.manifest_path = manifest_path
        win.state.params.mode = "experimental"
        win._calibration_inputs = (measurements, ref, tuple(f"sample-{i:03d}" for i in range(19, 25)))

        win.chart_controls.tonal_button.click()
        assert win.preview_tabs.currentWidget() is win.oecf_tab
        assert "no recomendada" in win.oecf_tab.state_label.text()
        assert "NO REC." in win.oecf_tab.cards[3].title_label.text()
        assert "→" in win.oecf_tab.cards[3].value_label.text()
        assert "No recomendado" in win.oecf_tab.detail_label.text()
    finally:
        win.close()


def test_wb_estimation_warns_not_recommended_when_global_delta_e_worsens() -> None:
    from scientific_raw.color import compute_camera_to_xyz_d50_matrix, evaluate_camera_rgb_to_xyz_d50
    from scientific_raw.measurement.plot_data import reference_lab_to_xyz
    from scientific_raw.measurement.reference_color import LabReference, delta_e_for_xyz, xyz_to_lab
    from scientific_raw.workflows.pipeline import _resolve_profile_inputs
    _get_app()
    win = ScientificRawMainWindow()
    try:
        win.chart_controls.chart_combo.setCurrentIndex(win.chart_controls.chart_combo.findData("classic"))
        win.preview_canvas.set_image(np.zeros((400, 600, 3), dtype=np.uint8))
        win._place_chart()
        sensor = SensorMetadata(
            camera_model="NIKON CORPORATION NIKON D90",
            cfa_pattern="RGGB",
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1000.0),
        )
        manifest_path = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
        _, _, profile, _ = _resolve_profile_inputs(manifest_path, None, sensor=sensor, mode="experimental")
        initial = np.asarray(profile.effective_camera_neutral)
        shifted = initial * np.array([0.85, 1.0, 1.15])
        mat_init = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=initial)
        mat_shift = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=shifted)
        inv_init = np.linalg.inv(mat_init)
        inv_shift = np.linalg.inv(mat_shift)

        # Grays follow shifted WB, while 18 chromatics already match initial WB -> global ΔE00 worsens
        gray_ids = {f"sample-{i:03d}" for i in range(19, 25)}
        ref_labs = {}
        cam_rgbs = {}
        for idx, patch in enumerate(win._chart_patches):
            if patch.patch_id in gray_ids:
                g_idx = idx - 18
                lab = np.array([20.0 + 13.0 * g_idx, 0.0, 0.0])
                xyz_target = reference_lab_to_xyz(lab, D50_WHITE_XYZ)
                cam_rgbs[patch.patch_id] = inv_shift @ xyz_target
            else:
                lab = np.array([50.0 + (idx % 3) * 10.0, 20.0 - (idx % 4) * 10.0, -15.0 + (idx % 5) * 8.0])
                xyz_target = reference_lab_to_xyz(lab, D50_WHITE_XYZ)
                cam_rgbs[patch.patch_id] = inv_init @ xyz_target
            ref_labs[patch.patch_id] = lab

        cfa = np.zeros((800, 1200), dtype=np.float64)
        measurements = []
        ref = LabReference(ref_labs, D50_WHITE_XYZ, "synthetic")
        for patch in win._chart_patches:
            r, g, b = cam_rgbs[patch.patch_id]
            reg = patch.raw
            tile = cfa[reg.y0:reg.y1, reg.x0:reg.x1]
            tile[0::2, 0::2], tile[0::2, 1::2] = r * 1000.0, g * 1000.0
            tile[1::2, 0::2], tile[1::2, 1::2] = g * 1000.0, b * 1000.0
            xyz_val = evaluate_camera_rgb_to_xyz_d50(cam_rgbs[patch.patch_id], mat_init)
            measurements.append((
                patch.patch_id,
                {},
                {
                    "xyz_d50": xyz_val,
                    "lab": xyz_to_lab(xyz_val, D50_WHITE_XYZ),
                    "delta_e": delta_e_for_xyz(xyz_val, ref_labs[patch.patch_id], D50_WHITE_XYZ),
                },
            ))

        win.preview_service._cached_frame = SimpleNamespace(
            buffer=SimpleNamespace(data=cfa, masks=None), sensor=sensor, source_sha256="synthetic-sha"
        )
        win.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
        win.preview_service._cached_pattern = BAYER_PATTERNS["RGGB"]
        win.state.manifest_path = manifest_path
        win.state.params.mode = "experimental"
        win._calibration_inputs = (measurements, ref, tuple(f"sample-{i:03d}" for i in range(19, 25)))

        win.chart_controls.wb_button.click()
        assert win.preview_tabs.currentWidget() is win.wb_tab
        assert "no recomendada" in win.wb_tab.state_label.text()
        assert "NO REC." in win.wb_tab.cards[3].title_label.text()
        assert "→" in win.wb_tab.cards[3].value_label.text()
        assert "No recomendado" in win.wb_tab.detail_label.text()
    finally:
        win.close()
