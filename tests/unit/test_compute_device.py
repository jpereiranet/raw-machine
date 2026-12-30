"""The compute device is one preference of the machine that every process follows."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import numpy as np
import pytest
from test_detail_service import dcp, write_dng  # noqa: F401 - dcp is a fixture

from scientific_raw.execution import device
from scientific_raw.execution.backend import gpu_status
from scientific_raw.gui.state import DevelopParameters, noise_options_from_parameters
from scientific_raw.provenance.develop_recipe import upgrade_recipe_parameters
from scientific_raw.workflows import develop_raw_service

_GPU = {"available": True, "device": "Test GPU", "vram_bytes": 8 << 30, "reason": None}
_NO_GPU = {"available": False, "device": None, "vram_bytes": None, "reason": "no driver"}
needs_gpu = pytest.mark.skipif(not gpu_status()["available"], reason="no usable CUDA GPU")


def test_gpu_is_the_default_and_falls_back_without_one(monkeypatch) -> None:
    monkeypatch.delenv(device.ENV_VAR)
    monkeypatch.setattr(device, "gpu_status", lambda: dict(_GPU))
    assert device.preferred_device() == "gpu" and device.compute_device() == "gpu"
    monkeypatch.setattr(device, "gpu_status", lambda: dict(_NO_GPU))
    assert device.compute_device() == "cpu"
    report = device.device_report()
    assert report["preferred"] == "gpu" and report["in_use"] == "cpu"
    assert report["gpu_unavailable_reason"] == "no driver"


def test_saved_environment_and_process_choices(monkeypatch) -> None:
    saved: list[str] = []
    monkeypatch.delenv(device.ENV_VAR)
    monkeypatch.setattr(device, "_load", lambda: "cpu")
    monkeypatch.setattr(device, "_save", saved.append)
    assert device.preferred_device() == "cpu"
    monkeypatch.setenv(device.ENV_VAR, "gpu")
    assert device.preferred_device() == "gpu"
    device.set_preferred_device("cpu")
    assert device.preferred_device() == "cpu" and saved == []
    device.set_preferred_device("gpu", persist=True)
    assert saved == ["gpu"]
    with pytest.raises(Exception, match="Compute device"):
        device.set_preferred_device("tpu")


def test_noise_reduction_follows_the_device_and_recipes_do_not_carry_it(monkeypatch) -> None:
    monkeypatch.setattr(device, "gpu_status", lambda: dict(_GPU))
    params = DevelopParameters(mode="standard")
    assert "denoise_backend" not in asdict(params)
    assert noise_options_from_parameters(params)["backend"] == "cpu"
    device.set_preferred_device("gpu")
    assert noise_options_from_parameters(params)["backend"] == "gpu"
    stored = upgrade_recipe_parameters({"denoise_backend": "cpu", "denoise_strength": 0.3})
    assert stored == {"denoise_strength": 0.3}


@pytest.fixture
def capture(tmp_path: Path, dcp: Path) -> dict:  # noqa: F811
    raw = write_dng(tmp_path / "noisy.dng", size=(384, 512), noise=0.01)
    model = {
        "model_type": "gaussian_constant",
        "channels": {
            phase: {"variance": 0.01**2, "usable_range": [0.0, 1.0]}
            for phase in ("R", "G1", "G2", "B")
        },
    }
    return {
        "raw_path": raw,
        "profile_path": dcp,
        "color_source": "dcp",
        "mode": "standard",
        "wb_mode": "camera",
        "color_space": "xyz_d50",
        "encoding": "float32",
        "noise_options": {
            "enabled": True,
            "authorized": True,
            "strength": 0.5,
            "source": "MANUAL",
            "manual_model": model,
        },
    }


def _develop(capture: dict, tmp_path: Path, backend: str, dtype: str = "float64"):
    options = dict(capture)
    options["noise_options"] = {**options["noise_options"], "backend": backend}
    out, report, _ = develop_raw_service(
        options.pop("raw_path"),
        output_path=tmp_path / f"{backend}-{dtype}.tif",
        target_dtype=dtype,
        backend=backend,
        **options,
    )
    steps = {step.operator_id: step.diagnostics for step in report.steps}
    return np.array(out.data), steps


@needs_gpu
def test_float64_development_reduces_noise_on_the_gpu(capture: dict, tmp_path: Path) -> None:
    cpu, cpu_steps = _develop(capture, tmp_path, "cpu")
    gpu, gpu_steps = _develop(capture, tmp_path, "gpu")
    assert cpu_steps["noise.cfa_nlm"]["backend"] == "cpu"
    assert gpu_steps["noise.cfa_nlm"]["backend"] == "gpu"
    assert gpu_steps["noise.cfa_nlm"]["status"] == "applied"
    # Demosaicing and colour have no float64 GPU kernels, so they stay on the CPU.
    assert "device" not in gpu_steps["reconstruction.malvar2004"]
    np.testing.assert_allclose(gpu, cpu, rtol=0, atol=1e-4)


@needs_gpu
def test_chromatic_aberration_is_the_same_on_both_devices() -> None:
    from scientific_raw.optics.lca_manual import corrected_mosaic

    data = np.random.default_rng(2).random((300, 420))
    options = {"mode": "manual", "corner_px": {"red": (1.5, 0.0, 0.0), "blue": (-1.0, 0.0, 0.0)}}
    pattern = (("R", "G1"), ("G2", "B"))
    cpu, cpu_valid, _ = corrected_mosaic(data, pattern, None, options, "cpu")
    gpu, gpu_valid, _ = corrected_mosaic(data, pattern, None, options, "gpu")
    assert not np.array_equal(cpu, data)
    np.testing.assert_allclose(gpu, cpu, rtol=0, atol=1e-12)
    np.testing.assert_array_equal(gpu_valid, cpu_valid)


def test_options_menu_shows_the_gpu_and_keeps_the_choice(tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtWidgets import QApplication

    from scientific_raw import scratch
    from scientific_raw.gui import main_window

    saved: list[str] = []
    monkeypatch.delenv(device.ENV_VAR)
    monkeypatch.setattr(device, "_save", saved.append)
    monkeypatch.setattr(device, "gpu_status", lambda: dict(_GPU))
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    QApplication.instance() or QApplication([])
    window = main_window.ScientificRawMainWindow(start_mcp=False)
    try:
        gpu, cpu = window._compute_actions["gpu"], window._compute_actions["cpu"]
        assert "Test GPU" in gpu.text() and "8" in gpu.text() and gpu.isChecked()
        cpu.trigger()
        assert saved == ["cpu"] and device.compute_device() == "cpu" and cpu.isChecked()
        monkeypatch.setattr(device, "gpu_status", lambda: dict(_NO_GPU))
        window.sync_compute_device()
        assert not gpu.isEnabled() and cpu.isChecked()
    finally:
        window.close()


def test_the_aberration_estimate_button_passes_the_device(tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.sections.lca_controls import LcaControls
    from scientific_raw.gui.state import GuiSessionState

    QApplication.instance() or QApplication([])
    state = GuiSessionState()
    state.raw_path = tmp_path / "capture.dng"
    panel = LcaControls(state)
    calls: list[tuple] = []
    monkeypatch.setattr(panel, "_run", lambda function, _ready, *args: calls.append(args))
    panel._estimate()
    assert calls == [("cpu",)]
