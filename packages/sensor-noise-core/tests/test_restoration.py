"""Synthetic reference CFA-NLM checks, not physical validation."""

import copy
import unittest

import numpy as np
from sensor_noise_core import (
    AcquisitionMetadata,
    CfaLayout,
    NlmConfig,
    PatchROI,
    RawDomain,
    RawNoiseInput,
    ResolveOptions,
    compare_noise,
    denoise_cfa,
    denoise_cfa_tiled,
    resolve_noise_model,
)


def input_and_model(*, noisy=True):
    rng = np.random.default_rng(20261212)
    grid = (("R", "G1"), ("G2", "B"))
    shape = (64, 64)
    truth = np.empty(shape)
    for r in range(2):
        for c in range(2):
            truth[r::2, c::2] = ((0.2, 0.35), (0.5, 0.7))[r][c]
    image = truth + rng.normal(0, 0.03, shape) if noisy else truth.copy()
    domain = RawDomain("synthetic", CfaLayout(grid), (1.0,) * 4, (0.0,) * 4, (0, 0))
    raw = RawNoiseInput(
        image, domain, AcquisitionMetadata(), np.ones(shape, bool), np.zeros(shape, bool), "a" * 64
    )
    manual = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.0009, "usable_range": [0.01, 0.95]} for p in ("R", "G1", "G2", "B")
        },
    }
    result = resolve_noise_model(raw, manual_model=manual, options=ResolveOptions(source="MANUAL"))
    return raw, result, truth


class NlmTests(unittest.TestCase):
    def test_off_and_missing_model_preserve_bits_and_input(self):
        raw, resolved, _ = input_and_model()
        before = raw.mosaic.copy()
        out = denoise_cfa(raw, resolved, NlmConfig(strength=0))
        np.testing.assert_array_equal(out["image"], before)
        self.assertEqual(out["status"], "bypass")
        out = denoise_cfa(raw, {"status": "bypass"})
        np.testing.assert_array_equal(out["image"], before)
        np.testing.assert_array_equal(raw.mosaic, before)

    def test_no_phase_mixing_and_rmse_improves_on_flat_synthetic(self):
        constant, resolved, truth = input_and_model(noisy=False)
        cfg = NlmConfig(search_radius_raw=4, strength=1.0)
        out = denoise_cfa(constant, resolved, cfg)
        np.testing.assert_allclose(out["image"], truth, rtol=0, atol=1e-14)
        raw, resolved, truth = input_and_model()
        out = denoise_cfa(raw, resolved, cfg)
        self.assertEqual(out["status"], "applied")
        before = float(np.sqrt(np.mean((raw.mosaic[8:-8, 8:-8] - truth[8:-8, 8:-8]) ** 2)))
        after = float(np.sqrt(np.mean((out["image"][8:-8, 8:-8] - truth[8:-8, 8:-8]) ** 2)))
        self.assertLess(after, before)
        np.testing.assert_array_equal(raw.mosaic, input_and_model()[0].mosaic)

    def test_censored_out_of_range_and_zero_variance_are_not_modified(self):
        raw, resolved, _ = input_and_model()
        image = raw.mosaic.copy()
        image[20, 20] = -0.5
        image[30, 30] = 1.5
        saturated = np.zeros(image.shape, bool)
        saturated[30, 30] = True
        valid = np.ones(image.shape, bool)
        valid[20, 20] = False
        raw = RawNoiseInput(
            image, raw.domain, raw.acquisition, valid, saturated, raw.capture_sha256
        )
        out = denoise_cfa(raw, resolved, NlmConfig(search_radius_raw=4))
        self.assertEqual(out["image"][20, 20], -0.5)
        self.assertEqual(out["image"][30, 30], 1.5)
        high = image.copy()
        high[36:51, 36:51] = 1.5
        high_raw = RawNoiseInput(
            high, raw.domain, raw.acquisition, valid, saturated, raw.capture_sha256
        )
        high_out = denoise_cfa(high_raw, resolved, NlmConfig(search_radius_raw=4))
        self.assertEqual(high_out["image"][43, 43], 1.5)
        zero = copy.deepcopy(resolved)
        for phase in zero["model"]["channels"].values():
            phase["variance"] = 0.0
        out = denoise_cfa(raw, zero, NlmConfig(search_radius_raw=4))
        self.assertEqual(out["status"], "bypass")
        np.testing.assert_array_equal(out["image"], image)

    def test_all_bayer_patterns_and_odd_dimensions(self):
        levels = {"R": 0.2, "G1": 0.35, "G2": 0.5, "B": 0.7}
        grids = (
            (("R", "G1"), ("G2", "B")),
            (("B", "G1"), ("G2", "R")),
            (("G1", "R"), ("B", "G2")),
            (("G1", "B"), ("R", "G2")),
        )
        for grid in grids:
            image = np.empty((17, 19))
            for r in range(2):
                for c in range(2):
                    image[r::2, c::2] = levels[grid[r][c]]
            domain = RawDomain("odd", CfaLayout(grid), (1.0,) * 4, (0.0,) * 4, (1, 1))
            raw = RawNoiseInput(
                image,
                domain,
                AcquisitionMetadata(),
                np.ones(image.shape, bool),
                np.zeros(image.shape, bool),
                "a" * 64,
            )
            model = {
                "model_type": "gaussian_constant",
                "channels": {p: {"variance": 0.0009, "usable_range": [0.01, 0.95]} for p in levels},
            }
            resolved = resolve_noise_model(
                raw, manual_model=model, options=ResolveOptions(source="MANUAL")
            )
            out = denoise_cfa(raw, resolved, NlmConfig(search_radius_raw=4, strength=1.0))
            np.testing.assert_allclose(out["image"], image, rtol=0, atol=1e-14)

    def test_resource_limit_and_cancellation(self):
        raw, resolved, _ = input_and_model()
        with self.assertRaises(ValueError):
            denoise_cfa(raw, resolved, NlmConfig(max_pixels=1))
        with self.assertRaises(InterruptedError):
            denoise_cfa(raw, resolved, cancelled=lambda: True)
        with self.assertRaises(ValueError):
            NlmConfig(search_radius_raw=3)
        with self.assertRaises(ValueError):
            NlmConfig(search_radius_raw=100)
        with self.assertRaises(ValueError):
            NlmConfig(h=1e-300)

    def test_tiled_matches_whole_with_masks_and_odd_dimensions(self):
        raw, resolved, _ = input_and_model()
        image = np.pad(raw.mosaic, ((0, 1), (0, 3)), mode="edge")
        valid = np.ones(image.shape, bool)
        valid[23:26, 31:34] = False
        sat = np.zeros(image.shape, bool)
        sat[40, 35] = True
        raw = RawNoiseInput(image, raw.domain, raw.acquisition, valid, sat, raw.capture_sha256)
        cfg = NlmConfig(search_radius_raw=4, strength=0.5)
        full = denoise_cfa(raw, resolved, cfg)
        tiled = denoise_cfa_tiled(raw, resolved, cfg, tile_size_raw=(16, 18))
        np.testing.assert_allclose(tiled["image"], full["image"], rtol=0, atol=2e-13)
        np.testing.assert_array_equal(tiled["image"][~valid], image[~valid])
        self.assertEqual(tiled["image"][40, 35], image[40, 35])
        self.assertEqual(tiled["tiling"]["halo_raw"], 8)

    def test_tiled_resource_limit_and_cancellation(self):
        raw, resolved, _ = input_and_model()
        with self.assertRaisesRegex(ValueError, "byte budget"):
            denoise_cfa_tiled(raw, resolved, max_output_bytes=10)
        with self.assertRaisesRegex(ValueError, "tile"):
            denoise_cfa_tiled(raw, resolved, tile_size_raw=(15, 16))
        with self.assertRaises(InterruptedError):
            denoise_cfa_tiled(raw, resolved, cancelled=lambda: True)

    def test_before_after_same_native_roi_and_undefined_snr(self):
        raw, _, truth = input_and_model()
        after = truth + 0.5 * (raw.mosaic - truth)
        roi = PatchROI(
            "P1",
            np.array([[8.0, 8.0], [56.0, 8.0], [56.0, 56.0], [8.0, 56.0]]),
            "accepted",
            capture_sha256=raw.capture_sha256,
        )
        result = compare_noise(raw, after, [roi])
        for value in result["patches"][0]["channels"].values():
            self.assertEqual(value["count"], 24 * 24)
            self.assertAlmostEqual(value["variance_reduction"], 0.75, places=12)
            self.assertIsNotNone(value["delta_snr_db"])
        constant = RawNoiseInput(
            truth,
            raw.domain,
            raw.acquisition,
            raw.valid_mask,
            raw.saturation_mask,
            raw.capture_sha256,
        )
        result = compare_noise(constant, truth.copy(), [roi])
        self.assertTrue(
            all(
                v["snr_db_before"] is None and v["variance_reduction"] is None
                for v in result["patches"][0]["channels"].values()
            )
        )


if __name__ == "__main__":
    unittest.main()
