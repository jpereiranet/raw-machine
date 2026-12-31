"""Crop of the sensor image: geometry, export routes, recipe transfer and canvas (synthetic data)."""

from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np
import pytest
import tifffile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QMessageBox
from test_detail_service import dcp, write_dng  # noqa: F401  (fixture and DNG writer)

from scientific_raw.batch.runner import audit_batch, run_batch
from scientific_raw.batch.schemas import BatchJobSpec
from scientific_raw.cli.main import main
from scientific_raw.core import crop as geometry
from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.crop import crop_from_parameters
from scientific_raw.core.domains import Domain, Layout, WhiteBalanceState
from scientific_raw.core.framing import Framing
from scientific_raw.core.metadata import Geometry, ProcessingContext, SignalDescriptor
from scientific_raw.detail.service import request_from_state
from scientific_raw.export.framing import FramingOperator
from scientific_raw.gui import hfp_service
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.gui.preview_service import PreviewResult, kept_statistics
from scientific_raw.gui.widgets.preview_canvas import PreviewCanvas
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import McpParameterError
from scientific_raw.workflows.pipeline import inspect_raw_service

SIZE = (64, 96)  # as write_dng takes it: height, width
# x, y, width, height in pixels of that 96 x 64 sensor image
PIXELS = (10, 8, 40, 24)
FRACTIONS = {
    "crop_left": 10 / 96,
    "crop_top": 8 / 64,
    "crop_width": 40 / 96,
    "crop_height": 24 / 64,
}


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _cut(image: np.ndarray) -> np.ndarray:
    x, y, w, h = PIXELS
    return image[y : y + h, x : x + w]


# --- geometry ----------------------------------------------------------------------------


@pytest.mark.parametrize("size", [(11648, 8736), (4288, 2848), (97, 63)])
def test_fractions_give_back_the_pixels_and_equal_sides_stay_equal(size) -> None:
    rect = (3, 5, 41, 41)
    fractions = geometry.to_fractions(rect, size)
    assert geometry.pixel_rect(fractions, size) == rect
    half = (size[0] // 2, size[1] // 2)  # superpixel development
    _, _, w, h = geometry.pixel_rect(fractions, half)
    assert abs(w - h) <= 1
    assert geometry.to_fractions((0, 0, *size), size) is None


def test_presets_are_exact_and_follow_the_shape_of_the_rectangle() -> None:
    size = (6000, 4000)
    wide, tall = (0, 0, 600, 300), (0, 0, 300, 600)
    assert geometry.ratio_for("3:2", wide, size) == (3, 2)
    assert geometry.ratio_for("3:2", tall, size) == (2, 3)
    assert geometry.ratio_for("free", wide, size) is None
    assert geometry.ratio_for("original", tall, size) == (2, 3)
    for key, (a, b) in geometry.PRESETS.items():
        _, _, w, h = geometry.fit_ratio((1000, 1000, 900, 700), (a, b), size)
        assert w * b == h * a, key
        assert geometry.match_ratio((0, 0, w, h), size) == key
    assert geometry.match_ratio((0, 0, 500, 133), size) == "free"
    assert geometry.match_ratio(None, size) == "free"


def test_fitting_and_swapping_keep_the_centre_and_stay_inside() -> None:
    size = (6000, 4000)
    x, y, w, h = geometry.fit_ratio((1000, 500, 2000, 1000), (1, 1), size)
    assert w == h and abs(x + w / 2 - 2000) <= 1 and abs(y + h / 2 - 1000) <= 1
    assert geometry.swapped((1000, 1000, 2000, 1000), size) == (1500, 500, 1000, 2000)
    x, y, w, h = geometry.swapped((0, 0, 6000, 4000), size)  # does not fit: made smaller
    assert h == 4000 and w < h and 0 <= x <= 6000 - w and y == 0


def test_dragging_keeps_the_limits_and_the_ratio() -> None:
    size = (600, 400)
    rect = (100, 100, 200, 100)
    assert geometry.moved(rect, 1000, -1000, size) == (400, 0, 200, 100)
    assert geometry.resized(rect, "l", (900, 0), None, size) == (284, 100, 16, 100)
    assert geometry.resized(rect, "br", (900, 900), None, size) == (100, 100, 500, 300)
    # A fixed ratio anchors the opposite corner and stops at the border.
    assert geometry.resized(rect, "br", (900, 900), (2, 1), size) == (100, 100, 500, 250)
    x, y, w, h = geometry.resized(rect, "tl", (0, 0), (1, 1), size)
    assert w == h == 200 and (x + w, y + h) == (300, 200)
    assert geometry.resized(rect, "r", (500, 0), (2, 1), size) == rect  # sides do not move


@pytest.mark.parametrize("orientation", range(8))
def test_a_crop_is_cut_on_the_sensor_and_then_turned(orientation: int) -> None:
    image = np.arange(8 * 12).reshape(8, 12)
    fractions = geometry.to_fractions((2, 1, 6, 4), (12, 8))
    framing = Framing(orientation, crop=fractions)
    np.testing.assert_array_equal(framing.apply(image), Framing(orientation).apply(image[1:5, 2:8]))
    points = [(2.0, 1.0), (8.0, 5.0)]
    shown = framing.to_output(points, 12, 8)
    assert tuple(np.round(shown.max(axis=0) - shown.min(axis=0))) == framing.output_size(12, 8)
    np.testing.assert_allclose(shown.min(axis=0), (0, 0), atol=1e-9)
    np.testing.assert_allclose(framing.to_sensor(shown, 12, 8), points, atol=1e-9)


def test_a_whole_image_crop_is_no_crop_and_outside_ones_are_refused() -> None:
    assert Framing(crop=geometry.FULL).is_identity
    for wrong in ((0.5, 0.0, 0.6, 1.0), (0.0, 0.0, 0.0, 1.0), (-0.1, 0.0, 0.5, 0.5)):
        with pytest.raises(ValueError):
            Framing(crop=wrong)


def test_operator_cuts_data_and_masks_alike() -> None:
    plane = np.arange(8 * 12, dtype=np.float32).reshape(8, 12)
    buffer = ImageBuffer(
        data=np.repeat(plane[..., None], 3, axis=2),
        descriptor=SignalDescriptor(
            domain=Domain.XYZ_D50,
            layout=Layout.XYZ,
            channels=("X", "Y", "Z"),
            unit="relative",
            encoding="linear",
            white_balance_state=WhiteBalanceState.CAMERA_NEUTRAL_APPLIED,
            geometry=Geometry(visible_size=(12, 8)),
            dtype="float32",
        ),
        masks=MaskSet(invalid=plane > 40),
    )
    context = ProcessingContext(mode="strict", reference_dtype="float32")
    params = {"orientation": 0, "crop": list(geometry.to_fractions((2, 1, 6, 4), (12, 8)))}
    result = FramingOperator().execute(buffer, params, context)
    np.testing.assert_array_equal(result.buffer.data[..., 0], plane[1:5, 2:8])
    np.testing.assert_array_equal(result.buffer.masks.invalid, (plane > 40)[1:5, 2:8])
    assert result.diagnostics["crop_pixels"] == [2, 1, 6, 4]
    assert result.buffer.descriptor.geometry.visible_size == (6, 4)


# --- every export route ------------------------------------------------------------------


def _session(monkeypatch, raw: Path, profile: Path) -> ScientificRawAgentController:
    monkeypatch.setattr(ScientificRawAgentController, "render_preview", lambda self, *a, **k: {})
    controller = ScientificRawAgentController()
    controller.load_raw_file(str(raw), render_preview=False)
    controller.load_dcp_profile(str(profile))
    controller.update_parameters(color_source="dcp", apply_hue_sat_map=False)
    return controller


def _export(controller: ScientificRawAgentController, path: Path) -> np.ndarray:
    controller.develop_and_export(output_path=str(path), save_report_json=False)
    return tifffile.imread(path)


def _load(controller: ScientificRawAgentController, recipe: Path, **options) -> dict:
    audit = controller.audit_develop_recipe(str(recipe))["data"]
    return controller.load_develop_recipe(
        str(recipe),
        accepted_recipe_sha256=audit["recipe_sha256"],
        accept_deviations=True,
        accepted_capture_sha256=audit["capture"]["capture_sha256"],
        accepted_current_manifest_sha256=None,
        **options,
    )["data"]


def _spec(recipe: Path, in_dir: Path, out_dir: Path, **policy) -> BatchJobSpec:
    return BatchJobSpec.model_validate(
        {
            "recipe_path": str(recipe),
            "input": {"directory": str(in_dir)},
            "output": {"directory": str(out_dir)},
            "policy": {"accept_capture_deviations": True, **policy},
        }
    )


def test_agent_cli_and_batch_export_the_cut_of_the_uncropped_image(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    raw = write_dng(in_dir / "a.dng", size=SIZE)
    controller = _session(monkeypatch, raw, dcp)
    plain = _export(controller, tmp_path / "plain.tif")

    controller.update_parameters(**FRACTIONS)  # sending a rectangle turns the crop on
    assert controller.session.params.crop_enabled
    cut = _export(controller, tmp_path / "agent.tif")
    np.testing.assert_array_equal(cut, _cut(plain))
    controller.update_parameters(rotate_quarter_turns=1)
    turned = _export(controller, tmp_path / "turned.tif")
    np.testing.assert_array_equal(turned, np.rot90(_cut(plain), -1))
    block = controller._framing_data(48, 32)
    assert block["crop_sensor_pixels"] == list(PIXELS) and block["upright_size"] == [12, 20]

    command = [
        "develop",
        str(raw),
        "--output",
        str(tmp_path / "cli.tif"),
        "--profile",
        str(dcp),
        "--color-source",
        "dcp",
        "--wb",
        "camera",
        "--rotate",
        "90",
        "--crop",
        ",".join(map(str, PIXELS)),
    ]
    assert main(command) == 0
    np.testing.assert_array_equal(tifffile.imread(tmp_path / "cli.tif"), turned)
    command[command.index("--crop") + 1] = "90,0,40,24"
    assert main(command) != 0  # outside the sensor

    recipe = tmp_path / "cut.recipe"
    controller.save_develop_recipe(str(recipe))
    controller.update_parameters(crop_enabled=False, rotate_quarter_turns=0)
    assert controller.session.params.crop_width == 1.0
    assert _load(controller, recipe)["crop"] == {"applied": True, "reason": None}
    assert controller.session.params.crop_width == FRACTIONS["crop_width"]

    done = run_batch(_spec(recipe, in_dir, tmp_path / "out"))
    assert done.counts["succeeded"] == 1
    (batch_output,) = (tmp_path / "out").rglob("*.tif")
    np.testing.assert_array_equal(tifffile.imread(batch_output), turned)


def test_the_crop_reaches_another_image_only_when_asked(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    first = write_dng(in_dir / "a.dng", size=SIZE)
    second = write_dng(in_dir / "b.dng", size=SIZE, noise=0.01)
    small = write_dng(tmp_path / "small.dng", size=(48, 64))
    controller = _session(monkeypatch, first, dcp)
    controller.update_parameters(**FRACTIONS)
    recipe = tmp_path / "cut.recipe"
    controller.save_develop_recipe(str(recipe))

    controller.load_raw_file(str(second), render_preview=False)
    assert not controller.session.params.crop_enabled  # a new image starts whole
    controller.load_dcp_profile(str(dcp))
    assert _load(controller, recipe)["crop"]["reason"] == "CROP_OMITTED_OTHER_CAPTURE"
    assert not controller.session.params.crop_enabled
    controller.load_raw_file(str(second), render_preview=False)
    controller.load_dcp_profile(str(dcp))
    assert _load(controller, recipe, apply_crop=True)["crop"]["applied"]
    assert controller.session.params.crop_enabled

    controller.load_raw_file(str(small), render_preview=False)
    controller.load_dcp_profile(str(dcp))
    result = _load(controller, recipe, apply_crop=True)
    assert result["crop"]["reason"] == "CROP_OMITTED_OTHER_SENSOR_SIZE"

    audit = audit_batch(_spec(recipe, in_dir, tmp_path / "out"))
    assert [i.crop_applied for i in audit.items] == [True, False]
    assert "CROP_OMITTED_OTHER_CAPTURE" in audit.items[1].reasons
    assert any("left out" in w for w in audit.warnings)
    done = run_batch(_spec(recipe, in_dir, tmp_path / "out"))
    assert done.counts["succeeded"] == 2
    sizes = {p.name[0]: tifffile.imread(p).shape for p in (tmp_path / "out").rglob("*.tif")}
    assert sizes == {"a": (24, 40, 3), "b": (64, 96, 3)}

    asked = audit_batch(_spec(recipe, in_dir, tmp_path / "out2", apply_crop_to_other_captures=True))
    assert [i.crop_applied for i in asked.items] == [True, True]


def test_bad_crops_are_refused_and_a_crop_leaves_the_analyses_current(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    controller = _session(monkeypatch, write_dng(tmp_path / "a.dng", size=SIZE), dcp)
    with pytest.raises(McpParameterError, match="inside"):
        controller.update_parameters(crop_left=0.5, crop_width=0.6)
    with pytest.raises(McpParameterError, match="16"):
        controller.update_parameters(crop_width=0.05)
    assert not controller.session.params.crop_enabled
    before = request_from_state(controller.session, stage="developed").fingerprint()
    revision = controller.session.noise_revision
    controller.update_parameters(**FRACTIONS)
    assert request_from_state(controller.session, stage="developed").fingerprint() == before
    assert controller.session.noise_revision == revision


def test_histogram_and_hfp_count_only_what_is_kept(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    controller = _session(monkeypatch, write_dng(tmp_path / "a.dng", size=SIZE), dcp)
    controller.update_parameters(color_space="srgb", **FRACTIONS)
    scratch = controller.session.scratch
    result = hfp_service.render_hfp(hfp_service.capture_hfp_request(controller.session), scratch)
    assert result.image.shape == (64, 96, 3)  # shown whole; the canvas clips it
    assert result.metadata["crop"] == list(crop_from_parameters(controller.session.params))
    assert result.histogram["pixels"] == 40 * 24
    assert sum(result.histogram["counts"]["g"]) == 40 * 24

    linear = np.zeros((32, 48, 3), np.float32)
    linear[:4] = 2.0  # clipped rows outside the crop
    preview = PreviewResult(np.zeros((32, 48, 3), np.uint8), linear, 0.0, 0.125, True)
    kept, _, below, above = kept_statistics(
        preview, crop_from_parameters(controller.session.params)
    )
    assert kept.shape == (12, 20, 3) and (below, above) == (0.0, 0.0)


def test_loading_a_recipe_asks_apart_for_a_crop_of_another_image(
    app: QApplication, monkeypatch
) -> None:
    window = ScientificRawMainWindow()
    try:
        monkeypatch.setattr(QMessageBox, "exec", lambda box: QMessageBox.StandardButton.Yes)
        assert window._confirm_recipe("Load?", True) == (True, False)  # unticked

        def tick(box: QMessageBox) -> QMessageBox.StandardButton:
            box.checkBox().setChecked(True)
            return QMessageBox.StandardButton.Yes

        monkeypatch.setattr(QMessageBox, "exec", tick)
        assert window._confirm_recipe("Load?", True) == (True, True)
    finally:
        window.close()


# --- window ------------------------------------------------------------------------------


def _pump(seconds: float = 0.05) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()


def _drag(canvas: PreviewCanvas, start: tuple, end: tuple) -> None:
    """A real left-button drag between two points of the preview image."""
    view = canvas.plot_widget.viewport()

    def at(point: tuple) -> QPointF:
        return QPointF(canvas.plot_widget.mapFromScene(canvas.content.mapToScene(QPointF(*point))))

    def send(kind, position, button, buttons) -> None:
        screen = view.mapToGlobal(position)
        event = QMouseEvent(kind, position, screen, button, buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(view, event)
        _pump()

    a, b = at(start), at(end)
    none, left = Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton
    send(QEvent.Type.MouseMove, a, none, none)
    send(QEvent.Type.MouseButtonPress, a, left, left)
    for step in (0.25, 0.5, 0.75, 1.0):
        send(QEvent.Type.MouseMove, a + (b - a) * step, none, left)
    send(QEvent.Type.MouseButtonRelease, b, left, none)


def test_dragging_on_the_canvas_edits_the_crop_and_outside_it_pans(app: QApplication) -> None:
    canvas = PreviewCanvas()
    canvas.resize(600, 600)
    canvas.show()
    canvas.set_image(np.zeros((200, 300, 3), np.uint8))
    canvas.set_crop((0.25, 0.25, 0.5, 0.5), (600, 400), editing=True)
    _pump(0.2)
    edited: list = []
    canvas.crop_edited.connect(edited.append)
    view = canvas.plot_widget.getViewBox()
    before = view.viewRange()
    _drag(canvas, (75, 50), (30, 20))  # the top left corner
    x, y, w, h = canvas.crop_overlay.rect
    assert np.allclose((x, y, x + w, y + h), (60, 40, 450, 300), atol=3)
    assert edited[-1] == geometry.to_fractions((x, y, w, h), (600, 400))
    _drag(canvas, (100, 100), (130, 110))  # inside: move
    moved = canvas.crop_overlay.rect
    assert moved[2:] == (w, h) and np.allclose(moved[:2], (x + 60, y + 20), atol=3)
    assert view.viewRange() == before
    _drag(canvas, (290, 190), (250, 150))  # outside: the view pans
    assert canvas.crop_overlay.rect == moved and view.viewRange() != before
    canvas.close()


def test_canvas_shows_the_cut_or_the_whole_image_when_it_is_needed(app: QApplication) -> None:
    canvas = PreviewCanvas()
    canvas.resize(500, 500)
    canvas.show()
    canvas.set_image(np.full((200, 300, 3), 200, np.uint8))
    canvas.set_crop((0.0, 0.0, 0.5, 0.5), (600, 400))
    _pump(0.2)
    assert canvas.crop_mode == "cropped" and canvas.display_size() == (150, 100)
    assert not canvas.crop_overlay.isVisible() and not canvas.crop_shade.isVisible()

    def grey_at(x: float, y: float) -> int:
        point = canvas.plot_widget.mapFromScene(canvas.content.mapToScene(QPointF(x, y)))
        return canvas.plot_widget.viewport().grab().toImage().pixelColor(point).red()

    assert grey_at(75, 50) == 200 and grey_at(225, 150) != 200  # the rest is clipped away
    canvas.place_chart_roi(1.5)  # charts see the whole image, with the rest shaded
    assert canvas.crop_mode == "outlined" and canvas.display_size() == (300, 200)
    assert canvas.crop_shade.isVisible()
    canvas.set_chart_visible(False)
    assert canvas.crop_mode == "cropped"
    canvas.set_crop((0.0, 0.0, 0.5, 0.5), (600, 400), editing=True)
    assert canvas.crop_mode == "editing" and canvas.crop_overlay.rect == (0, 0, 300, 200)
    assert not canvas.chart_roi.isVisible()
    canvas.set_crop(None, (600, 400))
    assert canvas.crop_mode == "full" and canvas.display_size() == (300, 200)
    canvas.close()


def test_panel_presets_swap_remove_and_undo(app: QApplication, tmp_path: Path) -> None:
    window = ScientificRawMainWindow()
    try:
        state, section = window.state, window.framing_section
        assert not section.edit_crop.isEnabled()
        state.inspection = inspect_raw_service(write_dng(tmp_path / "a.dng", size=SIZE))
        section.sync_from_state()
        window.preview_canvas.set_image(np.zeros((32, 48, 3), np.uint8))
        requested: list = []
        state.preview_requested.connect(lambda: requested.append(True))

        def choose(key: str) -> None:
            index = section.aspect_combo.findData(key)
            section.aspect_combo.setCurrentIndex(index)
            section.aspect_combo.activated.emit(index)

        choose("1:1")
        _, _, w, h = geometry.pixel_rect(crop_from_parameters(state.params), (96, 64))
        assert w == h and window.preview_canvas.display_size() == (32, 32)
        assert f"{w} × {h}" in section.size_label.text()
        choose("3:2")
        _, _, w, h = geometry.pixel_rect(crop_from_parameters(state.params), (96, 64))
        assert w * 2 == h * 3
        section.swap_button.click()
        _, _, sw, sh = geometry.pixel_rect(crop_from_parameters(state.params), (96, 64))
        assert sh > sw and section.aspect_combo.currentData() == "3:2"
        kept = crop_from_parameters(state.params)

        section.edit_crop.setChecked(True)
        assert window.preview_canvas.crop_mode == "editing"
        assert all(s.isEnabled() for s in window.crop_shortcuts)
        window.preview_canvas.crop_edited.emit((0.0, 0.0, 0.5, 0.5))
        window.crop_shortcuts[-1].activated.emit()  # Esc
        assert crop_from_parameters(state.params) == kept and not state.crop_editing
        section.edit_crop.setChecked(True)
        window.preview_canvas.crop_edited.emit((0.0, 0.0, 0.5, 0.5))
        window.crop_shortcuts[0].activated.emit()  # Enter
        assert (
            crop_from_parameters(state.params) == (0.0, 0.0, 0.5, 0.5)
            and not section.edit_crop.isChecked()
        )

        # An agent cropping the window goes the same way; the combo follows the shape.
        state.params.crop_width = state.params.crop_height = 0.25
        window.mcp_bridge._sync_gui_from_controller("params_updated", {"changed": ["crop_width"]})
        assert window.preview_canvas.crop == (0.0, 0.0, 0.25, 0.25)
        section.remove_button.click()
        assert not state.params.crop_enabled and section.aspect_combo.currentData() == "free"
        assert window.preview_canvas.crop_mode == "full" and not requested
    finally:
        window.close()
