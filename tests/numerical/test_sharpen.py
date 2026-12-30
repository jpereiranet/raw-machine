"""Synthetic acceptance checks of the multiscale sharpening.

The limits below (overshoot, noise gain) were fixed before running the tests.
"""

from __future__ import annotations

import numpy as np
import pytest
from scipy.ndimage import gaussian_filter

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.detail.sharpen import (
    MARGIN,
    NoiseEstimate,
    SharpenSettings,
    estimate_noise,
    linear,
    perceptual,
    sharpen_xyz,
)

D50 = np.array([0.9642, 1.0, 0.8249])
STRONG = SharpenSettings(amount=1.0)


def _xyz(y: np.ndarray) -> np.ndarray:
    return y[..., None] * D50


def _edge(
    size: int = 256,
    low: float = 0.15,
    high: float = 0.6,
    blur: float = 1.2,
    noise: float = 0.0,
    seed: int = 0,
) -> np.ndarray:
    y = np.full((size, size), low)
    y[:, size // 2 :] = high
    y = gaussian_filter(y, blur)
    if noise:
        y = y + np.random.default_rng(seed).normal(0, noise, y.shape)
    return y


def test_curve_is_reversible_without_clipping() -> None:
    values = np.array([-0.05, 0.0, 0.001, 0.008856, 0.18, 1.0, 1.7])
    np.testing.assert_allclose(linear(perceptual(values)), values, atol=1e-12)


def test_zero_amount_returns_the_input() -> None:
    image = _xyz(_edge(noise=0.002))
    out, diagnostics = sharpen_xyz(image, SharpenSettings())
    assert out is image and diagnostics["applied"] is False


def test_edge_gets_steeper_with_bounded_overshoot() -> None:
    y = _edge()
    out, _ = sharpen_xyz(_xyz(y), STRONG)
    result = out[..., 1]
    row = 128
    slope = np.abs(np.diff(y[row])).max()
    assert np.abs(np.diff(result[row])).max() > 1.15 * slope
    step = perceptual(np.array(0.6)) - perceptual(np.array(0.15))
    overshoot = max(
        perceptual(result).max() - perceptual(y).max(),
        perceptual(y).min() - perceptual(result).min(),
    )
    assert overshoot <= 0.02 * step  # default halo limit
    free, _ = sharpen_xyz(_xyz(y), SharpenSettings(amount=1.0, halo_limit=0.0))
    limited, _ = sharpen_xyz(_xyz(y), SharpenSettings(amount=1.0, halo_limit=1.0))
    assert free[..., 1].max() > result.max() >= limited[..., 1].max()
    assert limited[..., 1].max() <= y.max() * (1 + 1e-6)


def test_chromaticity_and_mean_are_kept() -> None:
    rng = np.random.default_rng(1)
    base = gaussian_filter(rng.random((256, 256)), 1.0)
    y = 0.05 + (base - base.min()) / np.ptp(base) * 0.8
    image = y[..., None] * np.array([0.6, 1.0, 1.4])
    out, diagnostics = sharpen_xyz(image, SharpenSettings(amount=1.0, noise_threshold=0.0))
    assert diagnostics["changed_fraction"] > 0.5
    np.testing.assert_allclose(out / out[..., 1:2], image / image[..., 1:2], rtol=1e-6)
    assert out[..., 1].mean() == pytest.approx(y.mean(), rel=0.005)


@pytest.mark.parametrize("sigma", [0.002, 0.01])
def test_noise_in_smooth_areas_is_not_amplified(sigma: float) -> None:
    rng = np.random.default_rng(2)
    y = 0.3 + gaussian_filter(rng.normal(0, sigma, (512, 512)), 0.6)
    out, diagnostics = sharpen_xyz(_xyz(y), STRONG)
    assert out[..., 1].std() <= 1.02 * y.std()
    assert diagnostics["noise_estimate"]["sigma_per_scale"][0][0] > 0
    unprotected, _ = sharpen_xyz(_xyz(y), SharpenSettings(amount=1.0, noise_threshold=0.0))
    assert unprotected[..., 1].std() > 1.3 * y.std()


def test_texture_everywhere_needs_the_camera_noise_model() -> None:
    rng = np.random.default_rng(4)
    base = gaussian_filter(rng.random((512, 512)), 1.0)
    y = 0.05 + (base - base.min()) / np.ptp(base) * 0.8
    image = _xyz(y)

    def gain(out: np.ndarray) -> float:
        return float(np.std(np.diff(out[..., 1], axis=1)) / np.std(np.diff(y, axis=1)))

    alone, _ = sharpen_xyz(image, STRONG)  # no smooth area: the texture looks like noise
    assert gain(alone) < 1.03
    camera = NoiseEstimate((0.5,), ((0.003, 0.001),), "manifest")
    bounded = estimate_noise(y).bounded_by(camera)
    assert bounded.source.startswith("manifest")
    out, _ = sharpen_xyz(image, STRONG, noise=bounded)
    assert gain(out) > 1.3
    assert out[..., 1].mean() == pytest.approx(y.mean(), rel=1e-4)
    assert NoiseEstimate.from_dict(bounded.as_dict()) == bounded


def test_edge_is_still_sharpened_over_noise() -> None:
    y = _edge(512, noise=0.003)
    out, _ = sharpen_xyz(_xyz(y), STRONG)
    profile, result = y.mean(axis=0), out[..., 1].mean(axis=0)
    assert np.abs(np.diff(result)).max() > 1.1 * np.abs(np.diff(profile)).max()
    assert out[:, :128, 1].std() <= 1.02 * y[:, :128].std()


def test_protected_and_black_pixels_are_untouched() -> None:
    y = _edge(noise=0.001)
    y[:40] = 0.0
    protected = np.zeros(y.shape, dtype=bool)
    protected[100, 126:131] = True
    out, _ = sharpen_xyz(_xyz(y), STRONG, protected=protected)
    np.testing.assert_array_equal(out[96:105, 122:135], _xyz(y)[96:105, 122:135])
    np.testing.assert_array_equal(out[:40], _xyz(y)[:40])
    assert np.any(out[150] != _xyz(y)[150])


def test_crop_with_the_image_noise_matches_the_whole_image() -> None:
    rng = np.random.default_rng(3)
    y = 0.3 + 0.25 * (gaussian_filter(rng.random((1200, 900)), 1.0) - 0.5) * 3
    image = _xyz(y)
    noise = estimate_noise(y)
    whole, _ = sharpen_xyz(image, STRONG)
    for y0, x0 in ((0, 0), (490, 300), (1200 - 256, 900 - 256)):
        top, left = max(0, y0 - MARGIN), max(0, x0 - MARGIN)
        crop, _ = sharpen_xyz(
            image[top : y0 + 256 + MARGIN, left : x0 + 256 + MARGIN], STRONG, noise=noise
        )
        np.testing.assert_allclose(
            crop[y0 - top : y0 - top + 256, x0 - left : x0 - left + 256],
            whole[y0 : y0 + 256, x0 : x0 + 256],
            rtol=1e-5,
        )


def test_amount_and_radius_are_monotonic_and_validated() -> None:
    y = _edge(blur=2.0)
    steepness = [
        np.abs(np.diff(sharpen_xyz(_xyz(y), SharpenSettings(amount=a))[0][128, :, 1])).max()
        for a in (0.25, 0.5, 1.0)
    ]
    assert steepness[0] < steepness[1] < steepness[2]
    assert SharpenSettings(radius=0.5).band_weights() == (1.0, 0.0)
    assert SharpenSettings(radius=2.0).band_weights() == (0.5, 1.0)
    for bad in (
        {"amount": 1.5},
        {"radius": 0.1},
        {"noise_threshold": -1.0},
        {"halo_limit": float("nan")},
        {"method": "deconvolution"},
        {"amount": True},
    ):
        with pytest.raises(ScientificRawError):
            SharpenSettings(**bad)
