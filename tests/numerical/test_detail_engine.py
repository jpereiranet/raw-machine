"""Synthetic checks of the spectral detail analysis."""

from __future__ import annotations

import json

import numpy as np
import pytest
from scipy.ndimage import gaussian_filter

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.detail.engine import (
    BAND_NAMES,
    BANDS,
    DetailConfig,
    DetailState,
    analyze_channel,
    cfa_noise_variance,
    measure_noise_transfer,
)
from scientific_raw.detail.render import MAPS, composite, export_analysis, render_map
from scientific_raw.reconstruction.demosaicing import demosaic_bilinear

RGGB = (("R", "G1"), ("G2", "B"))


def _sinusoid(frequency: float, angle: float, *, size: int = 384, amplitude: float = 0.05,
              phase: float = 0.3) -> np.ndarray:
    y, x = np.mgrid[0:size, 0:size]
    along = x * np.cos(angle) + y * np.sin(angle)
    return 0.4 + amplitude * np.sin(2 * np.pi * frequency * along + phase)


@pytest.mark.parametrize("band,frequency", [("very_fine", 0.33), ("fine", 0.18),
                                            ("medium", 0.09), ("coarse", 0.035)])
@pytest.mark.parametrize("angle", [0.0, 0.5, np.pi / 2])
def test_sinusoid_energy_lands_in_its_band(band: str, frequency: float, angle: float) -> None:
    result = analyze_channel(_sinusoid(frequency, angle))
    energy = result.band_energy.reshape(-1, len(BANDS)).mean(axis=0)
    index = BAND_NAMES.index(band)
    assert energy[index] / energy.sum() > 0.99
    # A sinusoid of amplitude A carries A^2 / 2 of variance.
    assert energy[index] == pytest.approx(0.05**2 / 2, rel=0.02)


@pytest.mark.parametrize("window", [64, 128, 256])
def test_white_noise_energy_is_its_variance(window: int) -> None:
    rng = np.random.default_rng(1)
    image = 0.5 + rng.normal(0, 0.01, (1024, 1024))
    result = analyze_channel(image, DetailConfig(window=window))
    covered = result.band_energy.sum(axis=2).mean()
    # The annuli leave out the corners of the frequency plane: pi/4 of it.
    assert covered == pytest.approx(0.01**2 * np.pi / 4, rel=0.04)


def test_spectral_ratios_of_two_sinusoids() -> None:
    image = _sinusoid(0.3, 0.0) + _sinusoid(0.0390625, 0.0) - 0.4
    result = analyze_channel(image)
    assert np.all(result.state == DetailState.VALID)
    assert float(np.median(result.hfer)) == pytest.approx(50.0, abs=1.0)
    assert float(np.median(result.centroid)) == pytest.approx((0.3 + 0.0390625) / 2, abs=0.005)


def test_constant_image_is_not_evaluable() -> None:
    result = analyze_channel(np.full((256, 256), 0.3, dtype=np.float32))
    assert np.all(result.state == DetailState.INSUFFICIENT_STRUCTURE)
    assert np.all(np.isnan(result.hfer)) and np.all(np.isnan(result.centroid))
    summary = result.summary()
    assert summary["valid_windows"] == 0
    assert summary["hfer_percent"]["median"] is None
    json.dumps(summary, allow_nan=False)


def test_clipped_and_non_finite_windows_are_rejected() -> None:
    rng = np.random.default_rng(2)
    image = 0.4 + rng.normal(0, 0.05, (256, 256))
    image[10:20, 10:20] = np.nan
    clipped = np.zeros(image.shape, dtype=bool)
    clipped[200:, 200:] = True
    result = analyze_channel(image, clipped=clipped)
    assert result.state[0, 0] == DetailState.INVALID_DATA
    assert result.state[-1, -1] == DetailState.CLIPPED
    assert np.isnan(result.fine_band_energy[0, 0])
    assert np.isnan(result.fine_band_energy[-1, -1])
    assert result.state[0, -1] == DetailState.VALID


def test_increasing_blur_lowers_fine_energy() -> None:
    rng = np.random.default_rng(3)
    sharp = gaussian_filter(rng.random((512, 512)), 0.5)
    energies = [float(np.median(analyze_channel(gaussian_filter(sharp, s)).fine_band_energy))
                for s in (0.0, 0.5, 1.0, 2.0, 3.0)]
    assert all(a > b for a, b in zip(energies, energies[1:], strict=False))


def _green(cfa: np.ndarray) -> np.ndarray:
    return demosaic_bilinear(cfa, RGGB, dtype="float32")[..., 1]


@pytest.mark.parametrize("window", [64, 128])
def test_noise_floor_follows_the_demosaicing(window: int) -> None:
    config = DetailConfig(window=window)
    a, b = 4e-5, 1e-6
    channels = {p: {"a": a, "b": b} for p in ("R", "G1", "G2", "B")}
    transfer = measure_noise_transfer(_green, RGGB, config, linear=True)
    rng = np.random.default_rng(4)

    def noisy(clean: np.ndarray) -> np.ndarray:
        return clean + rng.normal(0, np.sqrt(a * clean + b))

    flat = noisy(np.full((768, 768), 0.25))
    variance = cfa_noise_variance(flat, RGGB, channels, config)
    assert variance.mean() == pytest.approx(a * 0.25 + b, rel=0.01)
    result = analyze_channel(_green(flat), config, noise_variance=variance,
                             noise_transfer=transfer)
    assert np.mean(result.state == DetailState.BELOW_NOISE_FLOOR) > 0.97
    observed = result.band_energy.sum(axis=2)
    assert observed.mean() == pytest.approx(result.noise_energy.sum(axis=2).mean(), rel=0.05)

    y, x = np.mgrid[0:768, 0:768]
    textured = noisy(0.25 + 0.05 * np.sin(2 * np.pi * 0.15 * x))
    result = analyze_channel(_green(textured), config,
                             noise_variance=cfa_noise_variance(textured, RGGB, channels, config),
                             noise_transfer=transfer)
    assert np.mean(result.state == DetailState.VALID) > 0.99


def test_weak_texture_over_the_floor_has_low_confidence() -> None:
    config = DetailConfig()
    transfer = measure_noise_transfer(_green, RGGB, config, linear=True)
    variance = np.full((3, 3, 3), 1e-4)
    floor = float((variance[0, 0] @ transfer.per_color).sum())
    rng = np.random.default_rng(5)
    noise = rng.normal(0, 1, (256, 256))
    energy = analyze_channel(0.4 + 0.01 * noise).band_energy.sum(axis=2).mean()
    image = 0.4 + 0.01 * noise * np.sqrt(1.6 * floor / energy)
    result = analyze_channel(image, config, noise_variance=variance, noise_transfer=transfer)
    assert np.all(result.state == DetailState.LOW_CONFIDENCE)
    assert result.summary()["valid_windows"] == 0


def test_tiles_match_the_whole_image() -> None:
    rng = np.random.default_rng(6)
    image = rng.random((448, 576))
    whole = analyze_channel(image)
    part = analyze_channel(image[128:384, 256:512])
    np.testing.assert_allclose(whole.band_energy[2:5, 4:7], part.band_energy, rtol=1e-6)
    assert whole.window_origin(2, 4) == (256, 128)
    assert whole.window_at(256 + 64, 128 + 64) == (2, 4)
    assert whole.window_at(-500, 0) is None


def test_bad_inputs_and_cancellation() -> None:
    with pytest.raises(ScientificRawError):
        DetailConfig(window=100)
    with pytest.raises(ScientificRawError):
        analyze_channel(np.zeros((64, 64)))
    with pytest.raises(ScientificRawError):
        analyze_channel(np.zeros((256, 256)), clipped=np.zeros((2, 2), dtype=bool))
    with pytest.raises(InterruptedError):
        analyze_channel(np.zeros((256, 256)), cancelled=lambda: True)


def test_render_and_export(tmp_path) -> None:
    rng = np.random.default_rng(7)
    image = 0.4 + rng.normal(0, 0.05, (320, 384))
    image[:, :192] = 0.4
    result = analyze_channel(image, DetailConfig(window=64))
    for name in MAPS:
        picture = render_map(result, name)
        assert picture.rgba.shape == (result.grid_shape[0] * 8, result.grid_shape[1] * 8, 4)
        assert picture.relative == (name != "state")
    assert render_map(result, "hfer", limits=(0, 100)).relative is False
    gray = np.full(image.shape, 90, dtype=np.uint8)
    overlay = composite(gray, 1, result, render_map(result))
    assert overlay.shape == (*image.shape, 3)
    assert np.any(overlay != 90)

    target = tmp_path / "analysis.json"
    written = export_analysis(result, target, preview=gray)
    document = json.loads(target.read_text(encoding="utf-8"))
    assert document["schema_version"] == "1.0.0"
    assert document["summary"]["states"]["INSUFFICIENT_STRUCTURE"] > 0
    assert document["picture"]["relative_scale"] is True
    with np.load(written["npz"]) as arrays:
        assert arrays["band_energy"].shape == (*result.grid_shape, 4)
    with pytest.raises(ScientificRawError):
        export_analysis(result, target, preview=gray)
    export_analysis(result, target, preview=gray, overwrite=True)
    info = result.window_info(0, 0)
    assert info["state"] == "INSUFFICIENT_STRUCTURE" and info["hfer_percent"] is None
    json.dumps(info, allow_nan=False)
