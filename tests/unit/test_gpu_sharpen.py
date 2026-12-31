"""Sharpening on the GPU against the CPU reference."""

from __future__ import annotations

import numpy as np
import pytest

from scientific_raw.detail.sharpen import (
    NoiseEstimate,
    SharpenSettings,
    estimate_noise,
    sharpen_xyz,
)
from scientific_raw.execution.backend import gpu_status

pytestmark = pytest.mark.skipif(not gpu_status()["available"], reason="no CUDA GPU")


def _image(dtype: str) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(11)
    xyz = (rng.random((600, 420, 3)) * 0.8).astype(dtype)  # several strips
    xyz[:300] = 0.3 + xyz[:300] * 0.01  # a smooth half, so the noise gate matters
    return xyz, rng.random((600, 420)) > 0.999


@pytest.mark.parametrize("dtype", ["float32", "float64"])
@pytest.mark.parametrize("radius,threshold", [(0.8, 2.0), (1.6, 0.0)])
@pytest.mark.parametrize("masked", [False, True])
def test_gpu_sharpen_matches_cpu(dtype: str, radius: float, threshold: float, masked: bool) -> None:
    xyz, protected = _image(dtype)
    mask = protected if masked else None
    settings = SharpenSettings(amount=0.7, radius=radius, noise_threshold=threshold)
    noise = NoiseEstimate((0.3, 0.9), ((0.05, 0.02), (0.08, 0.03)))
    cpu, cpu_diag = sharpen_xyz(xyz, settings, protected=mask, noise=noise)
    gpu, gpu_diag = sharpen_xyz(xyz, settings, protected=mask, noise=noise, device="gpu")
    assert gpu.dtype == xyz.dtype
    np.testing.assert_allclose(gpu, cpu, rtol=0, atol=2e-6)
    assert gpu_diag["changed_fraction"] == pytest.approx(cpu_diag["changed_fraction"], abs=1e-4)


def test_gpu_noise_estimate_matches_cpu() -> None:
    xyz, protected = _image("float64")
    cpu = estimate_noise(xyz[..., 1], protected)
    gpu = estimate_noise(xyz[..., 1], protected, device="gpu")
    np.testing.assert_allclose(gpu.level, cpu.level, rtol=0, atol=1e-5)
    np.testing.assert_allclose(gpu.sigma, cpu.sigma, rtol=0, atol=1e-5)


def test_gpu_sharpen_with_a_steep_noise_table() -> None:
    """Half smooth, half noisy: the estimated table jumps between close lightness levels
    and amplifies the float32 rounding of the lightness. It stays far below one 16-bit step
    of the gain where it matters."""
    xyz, _ = _image("float64")
    settings = SharpenSettings(amount=0.7, radius=0.8)
    cpu, _ = sharpen_xyz(xyz, settings)
    gpu, _ = sharpen_xyz(xyz, settings, device="gpu")
    np.testing.assert_allclose(gpu, cpu, rtol=0, atol=5e-4)
    assert np.mean(np.abs(gpu - cpu) > 2e-6) < 0.01
