"""GPU preview (phase 1): same result as the CPU path within float32 tolerances."""

from __future__ import annotations

import numpy as np
import pytest

from scientific_raw.color import apply_working_trc, xyz_d50_to_working_matrix
from scientific_raw.execution.backend import gpu_status
from scientific_raw.gui.preview_gpu import render_display

ATOL = RTOL = 2e-6  # NUM-002, well conditioned linear float32 work
CAMERA_TO_XYZ = np.array([[0.61, 0.21, 0.14], [0.27, 0.68, 0.05], [0.02, 0.09, 0.82]])


def _camera_rgb() -> np.ndarray:
    return (np.random.default_rng(3).random((257, 311, 3)) * 1.4 - 0.2).astype(np.float32)


def _reference(cam: np.ndarray, gain: float, ev: float):
    xyz = cam.astype(np.float64) @ CAMERA_TO_XYZ.T * gain
    rgb = xyz @ xyz_d50_to_working_matrix("srgb").T * ev
    encoded = apply_working_trc(np.clip(rgb, 0.0, 1.0), "srgb")
    return rgb, xyz * ev, np.clip(np.rint(encoded * 255.0), 0, 255)


def _check(xp) -> None:
    cam = _camera_rgb()
    out = render_display(
        xp,
        xp.asarray(cam),
        camera_to_xyz=CAMERA_TO_XYZ,
        xyz_to_rgb=xyz_d50_to_working_matrix("srgb"),
        xyz_gain=1.1,
        ev_scale=1.25,
    )
    rgb, xyz, display = _reference(cam, 1.1, 1.25)
    np.testing.assert_allclose(out["linear_rgb"], rgb, atol=ATOL, rtol=RTOL)
    np.testing.assert_allclose(out["xyz_d50"], xyz, atol=ATOL, rtol=RTOL)
    assert np.max(np.abs(out["display_rgb_u8"].astype(int) - display)) <= 1
    assert out["below_zero_fraction"] == pytest.approx(np.mean(rgb < 0), abs=1e-4)
    assert out["above_one_fraction"] == pytest.approx(np.mean(rgb > 1), abs=1e-4)

    gains = np.array([2.0, 1.0, 1.5], dtype=np.float32)
    balanced = render_display(xp, xp.asarray(cam), wb_gains=gains)
    np.testing.assert_allclose(balanced["linear_rgb"], cam * gains, atol=ATOL, rtol=RTOL)
    assert balanced["xyz_d50"] is None


def test_display_maths_with_numpy() -> None:
    _check(np)


@pytest.mark.skipif(not gpu_status()["available"], reason="no usable CUDA GPU")
def test_display_maths_on_gpu() -> None:
    import cupy

    _check(cupy)


def test_backend_preference_is_not_a_develop_parameter() -> None:
    from dataclasses import asdict

    from scientific_raw.gui.state import DevelopParameters

    assert "preview_backend" not in asdict(DevelopParameters())


def test_mcp_sets_and_reports_the_compute_device(monkeypatch) -> None:
    from scientific_raw.execution import device
    from scientific_raw.mcp import controller as mcp_controller

    status = {"available": True, "device": "Test GPU", "vram_bytes": 8 << 30, "reason": None}
    monkeypatch.setattr(device, "gpu_status", lambda: dict(status))
    agent = mcp_controller.ScientificRawAgentController()
    data = agent.update_parameters(compute_device="gpu")["data"]
    assert data["compute"]["in_use"] == "gpu" and data["compute"]["gpu_name"] == "Test GPU"
    assert agent.update_parameters(compute_device="cpu")["data"]["compute"]["in_use"] == "cpu"
    status.update(available=False, reason="x")
    with pytest.raises(Exception, match="GPU not available"):
        agent.update_parameters(compute_device="gpu")
    assert device.preferred_device() == "cpu"
