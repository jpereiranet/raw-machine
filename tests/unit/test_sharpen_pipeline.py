"""Sharpening inside the real development of synthetic DNG files."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import tifffile
from test_detail_service import dcp, write_dng  # noqa: F401  (fixture and DNG writer)

from scientific_raw.cli.main import main
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.detail.loupe import build_loupe_base, loupe_request_from_state
from scientific_raw.detail.service import request_from_state, run_detail_analysis
from scientific_raw.detail.sharpen import SharpenSettings
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.scratch import ScratchSession
from scientific_raw.workflows import develop_raw_service

OPTIONS = {"amount": 1.0, "authorized": True}


def _develop(raw: Path, profile: Path | None, output: Path, **extra: object):
    arguments = {
        "profile_path": profile,
        "color_source": "dcp",
        "mode": "standard",
        "wb_mode": "camera",
        "target_dtype": "float32",
        **extra,
    }
    _, report, _ = develop_raw_service(raw, output_path=output, **arguments)
    return tifffile.imread(output), report


def _step(report: object) -> object:
    return next((s for s in report.steps if s.operator_id == "detail.sharpen"), None)


def test_loupe_shows_it_is_working_and_can_be_cancelled(
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from scientific_raw.decoders import RawPyDecoder
    from scientific_raw.gui import main_window
    from scientific_raw.gui.window_parts import analysis

    def endless(request: object, scratch: object, cancelled: Callable[[], bool]) -> None:
        while not cancelled():
            time.sleep(0.01)
        raise InterruptedError("loupe cancelled")

    monkeypatch.setattr(analysis, "build_loupe_base", endless)
    app = QApplication.instance() or QApplication([])
    window = main_window.ScientificRawMainWindow()

    def pump(until: Callable[[], bool]) -> None:
        for _ in range(1500):
            app.processEvents()
            if until():
                return
            time.sleep(0.02)
        raise AssertionError("timed out")

    def idle() -> bool:
        return window.state.tasks.active_name() is None

    try:
        raw = write_dng(tmp_path / "gui.dng")
        window.state.set_raw_inspection(raw, RawPyDecoder().inspect(raw))
        pump(idle)
        window.state.profile_path = dcp
        window.state.params.mode = "standard"
        window.state.params.color_source = "dcp"
        window.state.params.wb_mode = "camera"
        window.state.notify_params_changed()  # the preview that loading a RAW shows
        pump(lambda: window._latest_preview is not None and idle())
        window._open_loupe()
        dialog = window.loupe_dialog
        assert dialog.status == "running", dialog.status_label.text()
        assert not dialog.cancel_button.isHidden() and " s" in dialog.status_label.text()
        # The navigator shows the preview of the main window before anything is developed.
        assert dialog.base is None and dialog.overview.pixmap is not None
        assert not dialog.spinner.isHidden() and dialog.update_button.isHidden()
        assert not dialog.original.isEnabled()
        assert window._with_active_task("busy") == f"busy ({window.state.tasks.active_name()})"
        dialog.cancel_button.click()
        assert dialog.status == "cancelled" and not dialog.update_button.isHidden()
        assert dialog.spinner.isHidden()
        pump(idle)
        dialog.update_button.click()
        assert dialog.status == "running" and not idle()
        dialog.reject()  # closing the window also stops the work
        pump(idle)
        assert dialog.status == "cancelled" and dialog.cancel_button.isHidden()
    finally:
        window.close()


def test_amount_zero_is_identical_and_full_amount_sharpens(tmp_path: Path, dcp: Path) -> None:  # noqa: F811
    raw = write_dng(tmp_path / "a.dng", blur=0.7, noise=0.002)
    plain, plain_report = _develop(raw, dcp, tmp_path / "plain.tif")
    zero, zero_report = _develop(
        raw, dcp, tmp_path / "zero.tif", sharpen_options={"amount": 0.0, "authorized": True}
    )
    np.testing.assert_array_equal(plain, zero)
    assert _step(plain_report) is None and _step(zero_report) is not None
    # This scene has no smooth area and no noise model: protection is switched off.
    sharp, report = _develop(
        raw, dcp, tmp_path / "sharp.tif", sharpen_options={**OPTIONS, "noise_threshold": 0.0}
    )
    assert report.recipe_sha256 != plain_report.recipe_sha256
    diagnostics = _step(report).diagnostics
    assert diagnostics["applied"] and diagnostics["changed_fraction"] > 0.3
    assert diagnostics["noise_estimate"]["source"] == "smooth_tiles_of_the_image"
    assert any(w.startswith("SHARPEN_NOISE_FROM_IMAGE_ONLY") for w in report.warnings)
    assert np.std(np.diff(sharp[..., 1], axis=1)) > 1.05 * np.std(np.diff(plain[..., 1], axis=1))
    assert sharp[..., 1].mean() == pytest.approx(plain[..., 1].mean(), rel=0.001)
    inside = plain[..., 1] > 0.02
    np.testing.assert_allclose(
        (sharp / sharp[..., 1:2])[inside], (plain / plain[..., 1:2])[inside], rtol=1e-4
    )


def test_camera_noise_model_reaches_the_step(tmp_path: Path, dcp: Path) -> None:  # noqa: F811
    pytest.importorskip("sensor_noise_core")
    raw = write_dng(tmp_path / "n.dng", noise=0.004)
    model = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.004**2, "usable_range": [0.0, 1.0]} for p in ("R", "G1", "G2", "B")
        },
    }
    _, report = _develop(
        raw,
        dcp,
        tmp_path / "n.tif",
        sharpen_options=OPTIONS,
        noise_options={
            "enabled": True,
            "authorized": True,
            "strength": 0.0,
            "source": "MANUAL",
            "manual_model": model,
        },
    )
    estimate = _step(report).diagnostics["noise_estimate"]
    assert estimate["source"] == "user_supplied+smooth_tiles_of_the_image"
    floor = _step(report).resolved_params["noise_model"]
    assert floor["source"] == "user_supplied" and floor["sigma_per_scale"][-1][0] > 0
    assert not any(w.startswith("SHARPEN_NOISE_FROM_IMAGE_ONLY") for w in report.warnings)


def test_sharpening_needs_authorization_mode_and_profile(tmp_path: Path, dcp: Path) -> None:  # noqa: F811
    raw = write_dng(tmp_path / "e.dng")
    for extra, code in (
        ({"sharpen_options": {"amount": 0.5}}, ErrorCode.CORRECTION_NOT_AUTHORIZED),
        ({"sharpen_options": OPTIONS, "mode": "strict"}, ErrorCode.CORRECTION_NOT_AUTHORIZED),
        ({"sharpen_options": {**OPTIONS, "sigma": 1}}, ErrorCode.INVALID_PARAMETER),
        ({"sharpen_options": {**OPTIONS, "radius": 9.0}}, ErrorCode.INVALID_PARAMETER),
    ):
        with pytest.raises(ScientificRawError) as caught:
            _develop(raw, dcp, tmp_path / "e.tif", **extra)
        assert caught.value.code == code
    with pytest.raises(ScientificRawError) as caught:
        _develop(
            raw,
            None,
            tmp_path / "e.tif",
            sharpen_options=OPTIONS,
            color_source="auto",
            wb_mode="evaluator",
        )
    assert caught.value.code == ErrorCode.MISSING_CALIBRATION_CONTEXT


@pytest.mark.parametrize("threshold", [0.0, 2.0])
def test_loupe_crop_is_the_same_as_the_export(tmp_path: Path, dcp: Path, threshold: float) -> None:  # noqa: F811
    raw = write_dng(tmp_path / "l.dng", size=(384, 448), blur=0.7, noise=0.002)
    settings = {"amount": 0.8, "radius": 1.5, "noise_threshold": threshold, "halo_limit": 0.6}
    exported, _ = _develop(
        raw, dcp, tmp_path / "full.tif", sharpen_options={**settings, "authorized": True}
    )
    state = GuiSessionState()
    state.raw_path, state.profile_path = raw, dcp
    state.params.mode, state.params.wb_mode = "standard", "camera"
    state.params.color_source, state.params.target_dtype = "dcp", "float32"
    state.params.denoise_strength = 0.0  # CFA-NLM would need float64
    scratch = ScratchSession()
    try:
        base = build_loupe_base(loupe_request_from_state(state), scratch)
        try:
            for x, y in ((200, 180), (0, 0), (447, 383)):
                box = base.box(x, y, 128)
                left, top, width, height = box
                crop, _ = base.sharpened(box, SharpenSettings(**settings))
                expected = exported[top : top + height, left : left + width]
                np.testing.assert_allclose(crop, expected, rtol=1e-4, atol=1e-6)
            if threshold == 0.0:
                assert np.abs(crop - base.original(box)).max() > 0.005
            assert base.overview(64).shape[0] <= 64
        finally:
            base.close()
        state.params.mode = "strict"
        with pytest.raises(ScientificRawError) as caught:
            loupe_request_from_state(state)
        assert caught.value.code == ErrorCode.CORRECTION_NOT_AUTHORIZED
    finally:
        scratch.close()


def test_cli_develop_authorizes_sharpening(tmp_path: Path, dcp: Path, capsys) -> None:  # noqa: F811
    raw = write_dng(tmp_path / "c.dng", noise=0.002)
    arguments = [
        "develop",
        str(raw),
        "--output",
        str(tmp_path / "c.tif"),
        "--profile",
        str(dcp),
        "--color-source",
        "dcp",
        "--wb",
        "camera",
        "--sharpen",
        "0.5",
        "--sharpen-radius",
        "1.4",
    ]
    assert main(arguments) != 0  # calibrated (scientific) mode is the default
    assert "CORRECTION_NOT_AUTHORIZED" in capsys.readouterr().err
    assert main([*arguments, "--mode", "standard"]) == 0
    steps = json.loads(capsys.readouterr().out)["steps"]
    resolved = next(s for s in steps if s["operator_id"] == "detail.sharpen")["resolved_params"]
    assert resolved["amount"] == 0.5 and resolved["radius"] == 1.4


def test_a_zero_noise_model_does_not_switch_off_the_protection(tmp_path: Path, dcp: Path) -> None:  # noqa: F811
    pytest.importorskip("sensor_noise_core")
    raw = write_dng(tmp_path / "z.dng", noise=0.004)
    model = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.0, "usable_range": [0.0, 1.0]} for p in ("R", "G1", "G2", "B")
        },
    }
    _, report = _develop(
        raw,
        dcp,
        tmp_path / "z.tif",
        sharpen_options=OPTIONS,
        noise_options={
            "enabled": True,
            "authorized": True,
            "strength": 0.0,
            "source": "MANUAL",
            "manual_model": model,
        },
    )
    step = _step(report)
    assert step.diagnostics["noise_estimate"]["source"] == "smooth_tiles_of_the_image"
    assert any(w.startswith("SHARPEN_NOISE_FROM_IMAGE_ONLY") for w in report.warnings)


def test_detail_analysis_of_the_developed_stage_sees_the_sharpening(
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    raw = write_dng(tmp_path / "d.dng", size=(384, 384), blur=0.7, noise=0.002)
    state = GuiSessionState()
    state.raw_path, state.profile_path = raw, dcp
    state.params.mode, state.params.wb_mode = "standard", "camera"
    state.params.color_source, state.params.target_dtype = "dcp", "float32"
    state.params.denoise_strength, state.params.sharpen_noise_threshold = 0.0, 0.0
    scratch = ScratchSession()
    try:
        before = request_from_state(state, "developed")
        plain = run_detail_analysis(before, scratch=scratch).result
        state.params.sharpen_amount = 1.0
        after = request_from_state(state, "developed")
        sharp = run_detail_analysis(after, scratch=scratch).result
    finally:
        scratch.close()
    assert before.fingerprint() != after.fingerprint()
    finest = [np.nanmedian(r.fine_band_energy) for r in (plain, sharp)]
    assert finest[1] > 1.2 * finest[0]


def test_loupe_and_analysis_of_an_image_large_enough_for_the_memmap_demosaic(
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scientific_raw.workflows import pipeline

    monkeypatch.setattr(pipeline, "_MALVAR_MEMMAP_PIXEL_THRESHOLD", 0)
    state = GuiSessionState()
    state.raw_path, state.profile_path = write_dng(tmp_path / "big.dng"), dcp
    state.params.mode, state.params.wb_mode = "standard", "camera"
    state.params.color_source, state.params.target_dtype = "dcp", "float32"
    state.params.demosaicing, state.params.denoise_strength = "reconstruction.malvar2004", 0.0
    scratch = ScratchSession()
    try:
        build_loupe_base(loupe_request_from_state(state), scratch).close()
        assert run_detail_analysis(request_from_state(state, "developed"), scratch=scratch)
    finally:
        scratch.close()


def test_sharpening_sliders_and_numbers_move_together() -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.sharpness import SharpnessSection

    QApplication.instance() or QApplication([])
    state = GuiSessionState()
    state.params.mode = "standard"
    section = SharpnessSection(state)
    changes: list[float] = []
    state.params_changed.connect(lambda: changes.append(state.params.sharpen_radius))
    section.sliders["radius"].setValue(150)
    assert section.radius.value() == 1.5 and state.params.sharpen_radius == 1.5
    assert changes == [1.5]
    section.noise_threshold.setValue(3.25)
    assert section.sliders["noise_threshold"].value() == 325
    state.params.sharpen_amount = 0.4
    section.sync_from_state()
    assert section.sliders["amount"].value() == 40 and len(changes) == 2
    state.params.mode = "strict"
    section.sync_mode()
    assert not any(slider.isEnabled() for slider in section.sliders.values())


def test_loupe_offers_to_develop_again_only_when_outdated(tmp_path: Path, dcp: Path) -> None:  # noqa: F811
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from scientific_raw.decoders import RawPyDecoder
    from scientific_raw.gui import main_window

    app = QApplication.instance() or QApplication([])
    window = main_window.ScientificRawMainWindow()

    def pump(until: Callable[[], bool]) -> None:
        for _ in range(1500):
            app.processEvents()
            if until():
                return
            time.sleep(0.02)
        raise AssertionError("timed out")

    def idle() -> bool:
        return window.state.tasks.active_name() is None

    try:
        raw = write_dng(tmp_path / "gui.dng")
        window.state.set_raw_inspection(raw, RawPyDecoder().inspect(raw))
        pump(idle)
        window.state.profile_path = dcp
        window.state.params.mode = "standard"
        window.state.params.color_source = "dcp"
        window.state.params.wb_mode = "camera"
        window._open_loupe()
        dialog = window.loupe_dialog
        pump(lambda: dialog.status != "running" and idle())
        assert dialog.status == "ready", dialog.status_label.text()
        assert dialog.card.isHidden() and dialog.original.isEnabled()
        window.sharpness_section.sliders["amount"].setValue(80)
        assert dialog.status == "ready"  # sharpening only repaints the crop
        window.state.params.exposure_ev = 0.5
        window.state.notify_params_changed(refresh_preview=False)
        assert dialog.status == "stale"
        assert not dialog.card.isHidden() and not dialog.update_button.isHidden()
        dialog.update_button.click()
        pump(lambda: dialog.status != "running" and idle())
        assert dialog.status == "ready" and dialog.card.isHidden()
    finally:
        window.close()
