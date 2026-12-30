"""Synthetic spatial characterization; never a physical sensor validation."""

import unittest

import numpy as np
from sensor_noise_core import (
    AcquisitionMetadata,
    CfaLayout,
    ChartConfig,
    PatchROI,
    RawDomain,
    RawNoiseInput,
    characterize_chart,
)
from sensor_noise_core.chart import _block, polygon_mask


def synthetic_chart(seed=20261211, zero_intercept=False):
    rng = np.random.default_rng(seed)
    size, n = 96, 8
    pattern = (("R", "G1"), ("G2", "B"))
    params = {
        "R": (0.0004, 0.000015),
        "G1": (0.0005, 0.00002),
        "G2": (0.0006, 0.000025),
        "B": (0.0007, 0.00003),
    }
    if zero_intercept:
        params = {phase: (a, 0.0) for phase, (a, _) in params.items()}
    image = np.zeros((size, size * n), dtype=np.float64)
    rois = []
    for index, level in enumerate(np.linspace(0.03, 0.8, n)):
        x0 = index * size
        for r in range(2):
            for c in range(2):
                a, b = params[pattern[r][c]]
                noise = a * rng.poisson(level / a, (size // 2, size // 2))
                noise = noise + rng.normal(0, np.sqrt(b), noise.shape)
                image[r::2, x0 + c : x0 + size : 2] = noise
        polygon = np.array([[x0, 0], [x0 + size, 0], [x0 + size, size], [x0, size]], dtype=float)
        rois.append(
            PatchROI(str(index), polygon, "accepted", is_neutral=True, capture_sha256="a" * 64)
        )
    domain = RawDomain("synthetic", CfaLayout(pattern), (1.0,) * 4, (0.0,) * 4, (0, 0))
    raw = RawNoiseInput(
        image,
        domain,
        AcquisitionMetadata(),
        np.ones(image.shape, bool),
        np.zeros(image.shape, bool),
        "a" * 64,
        near_saturation_mask=np.zeros(image.shape, bool),
    )
    return raw, rois, params


class ChartTests(unittest.TestCase):
    def test_ols_removes_gradient_and_uses_n_minus_rank(self):
        y, x = np.indices((12, 12))
        values = 0.2 + 0.001 * x + 0.002 * y + ((x + y) % 2) * 0.01
        result, reason = _block(
            values, np.ones((12, 12), bool), ChartConfig(max_robust_scale_disagreement=1)
        )
        self.assertIsNone(reason)
        design = np.column_stack((np.ones(144), x.ravel(), y.ravel()))
        residual = values.ravel() - design @ np.linalg.lstsq(design, values.ravel(), rcond=None)[0]
        self.assertAlmostEqual(
            result["variance"], float(np.dot(residual, residual) / 141), places=16
        )
        self.assertEqual(result["dof"], 141)

    def test_texture_exposes_correlation_without_claiming_rejection(self):
        rng = np.random.default_rng(42)
        y, x = np.indices((12, 12))
        textured = 0.3 + 0.04 * np.sin(2 * np.pi * x / 8) + rng.normal(0, 0.001, (12, 12))
        result, reason = _block(
            textured, np.ones((12, 12), bool), ChartConfig(max_robust_scale_disagreement=1)
        )
        self.assertIsNone(reason)
        self.assertGreater(result["lag1_correlation"]["horizontal"], 0.5)
        result, reason = _block(
            textured,
            np.ones((12, 12), bool),
            ChartConfig(max_robust_scale_disagreement=1, max_abs_lag1_correlation=0.3),
        )
        self.assertIsNone(result)
        self.assertEqual(reason, "STRUCTURE")
        with self.assertRaises(ValueError):
            ChartConfig(max_abs_lag1_correlation=1.1)

    def test_synthetic_nlf_by_phase(self):
        raw, rois, truth = synthetic_chart()
        config = ChartConfig(bootstrap_replicates=20, seed=4)
        result = characterize_chart(raw, rois, config)
        self.assertEqual(result["status"], "estimated")
        self.assertEqual(result["application_policy"], "diagnostic_only")
        for phase, (a, b) in truth.items():
            fit = result["channels"][phase]
            signal = np.linspace(0.03, 0.8, 20)
            errors = np.abs((fit["a"] * signal + fit["b"]) / (a * signal + b) - 1)
            self.assertLess(float(np.median(errors)), 0.15, phase)
            self.assertLess(float(np.percentile(errors, 90)), 0.30, phase)
        self.assertEqual(result, characterize_chart(raw, rois, config))

    def test_masks_limits_and_capture_mismatch(self):
        raw, rois, _ = synthetic_chart()
        result = characterize_chart(raw, rois[:2], ChartConfig(bootstrap_replicates=0))
        self.assertEqual(result["status"], "insufficient_data")
        bad = PatchROI("bad", rois[0].sampling_polygon, "accepted", capture_sha256="b" * 64)
        with self.assertRaises(ValueError):
            characterize_chart(raw, [bad])
        with self.assertRaises(ValueError):
            characterize_chart(raw, [rois[0]], ChartConfig(max_roi_pixels=4))
        with self.assertRaises(ValueError):
            characterize_chart(raw, [rois[0]], ChartConfig(max_total_blocks=1))
        with self.assertRaises(InterruptedError):
            characterize_chart(raw, rois, cancelled=lambda: True)
        sat = raw.saturation_mask.copy()
        sat[:96, :96] = True
        masked = RawNoiseInput(
            raw.mosaic, raw.domain, raw.acquisition, raw.valid_mask, sat, raw.capture_sha256
        )
        clipped = characterize_chart(masked, rois[:1], ChartConfig(bootstrap_replicates=0))
        self.assertEqual(clipped["patches"][0]["channels"]["R"]["rejections"], ["CLIPPING"])
        black = np.zeros_like(sat)
        black[0, 0] = True
        masked_black = RawNoiseInput(
            raw.mosaic,
            raw.domain,
            raw.acquisition,
            raw.valid_mask,
            raw.saturation_mask,
            raw.capture_sha256,
            black_clipped_mask=black,
        )
        result_black = characterize_chart(
            masked_black, rois[:1], ChartConfig(bootstrap_replicates=0)
        )
        self.assertEqual(result_black["patches"][0]["channels"]["R"]["rejections"], ["CLIPPING"])
        duplicate = PatchROI(
            "duplicate", rois[0].sampling_polygon, "accepted", capture_sha256=raw.capture_sha256
        )
        overlap = characterize_chart(raw, [rois[0], duplicate], ChartConfig(bootstrap_replicates=0))
        self.assertTrue(all(p["rejection"] == "OVERLAPPING_ROI" for p in overlap["patches"]))
        with self.assertRaises(ValueError):
            characterize_chart(raw, rois[:2], ChartConfig(max_rois=1))

    def test_missing_black_evidence_and_censored_negative_policy(self):
        raw, rois, _ = synthetic_chart()
        result = characterize_chart(raw, rois[:1], ChartConfig(bootstrap_replicates=0))
        self.assertIn("BLACK_CLIPPING_UNVERIFIED", result["warnings"])
        self.assertEqual(result["application_policy"], "diagnostic_only")
        self.assertEqual(result["status"], "insufficient_data")

    def test_intercept_boundary_does_not_authorize_shadow_extrapolation(self):
        raw, rois, _ = synthetic_chart(zero_intercept=True)
        result = characterize_chart(raw, rois, ChartConfig(bootstrap_replicates=30, seed=10))
        self.assertEqual(result["status"], "estimated")
        self.assertEqual(result["application_policy"], "diagnostic_only")
        for phase in ("R", "G1", "G2", "B"):
            fit = result["channels"][phase]
            self.assertGreaterEqual(fit["b"], 0)
            self.assertGreater(fit["observed_range"][0], 0)
            self.assertNotIn("usable_range", fit)
            self.assertGreaterEqual(fit["bootstrap_valid"], 20)
            self.assertIsNotNone(fit["bootstrap_interval_95"])

    def test_multiple_independent_seeds_ideal_noise(self):
        errors = []
        for seed in range(8):
            raw, rois, truth = synthetic_chart(seed)
            result = characterize_chart(raw, rois, ChartConfig(bootstrap_replicates=0))
            self.assertEqual(result["status"], "estimated")
            for phase, (a, b) in truth.items():
                fit = result["channels"][phase]
                signal = np.linspace(0.03, 0.8, 20)
                errors.extend(np.abs((fit["a"] * signal + fit["b"]) / (a * signal + b) - 1))
        self.assertLess(float(np.median(errors)), 0.15)
        self.assertLess(float(np.percentile(errors, 90)), 0.30)

    def test_rasterization_at_centers(self):
        p = np.array([[1.0, 1.0], [4.0, 1.0], [4.0, 3.0], [1.0, 3.0]])
        expected = np.zeros((5, 6), bool)
        expected[1:3, 1:4] = True
        np.testing.assert_array_equal(polygon_mask((5, 6), p), expected)

    def test_external_raster_masks_preserve_sampling_and_overlap(self):
        raw, rois, _ = synthetic_chart()
        supplied = np.ones((96, 96), dtype=bool)
        supplied[0:10, 0:10] = False
        roi = PatchROI(
            "masked",
            rois[0].sampling_polygon,
            "accepted",
            capture_sha256=raw.capture_sha256,
            raster_mask=supplied,
            raster_origin=(0, 0),
        )
        result = characterize_chart(raw, [roi], ChartConfig(bootstrap_replicates=0))
        self.assertEqual(
            sum(v["total"] for v in result["patches"][0]["channels"].values()), int(supplied.sum())
        )
        other = PatchROI(
            "other",
            rois[0].sampling_polygon,
            "accepted",
            raster_mask=~supplied,
            raster_origin=(0, 0),
        )
        result = characterize_chart(raw, [roi, other], ChartConfig(bootstrap_replicates=0))
        self.assertTrue(all("rejection" not in p for p in result["patches"]))

    def test_odd_crop_keeps_cfa_phase_and_samples(self):
        raw, _, _ = synthetic_chart()
        polygon = np.array([[1.0, 1.0], [95.0, 1.0], [95.0, 95.0], [1.0, 95.0]])
        roi = PatchROI("one", polygon, "accepted", capture_sha256=raw.capture_sha256)
        cropped_domain = RawDomain(
            raw.domain.domain_id,
            raw.domain.layout.cropped((1, 1)),
            raw.domain.denominators,
            raw.domain.black_levels_dn,
            (1, 1),
        )
        cropped = RawNoiseInput(
            raw.mosaic[1:, 1:],
            cropped_domain,
            raw.acquisition,
            raw.valid_mask[1:, 1:],
            raw.saturation_mask[1:, 1:],
            raw.capture_sha256,
        )
        moved_roi = PatchROI("one", polygon - 1, "accepted", capture_sha256=raw.capture_sha256)
        cfg = ChartConfig(bootstrap_replicates=0)
        a = characterize_chart(raw, [roi], cfg)["patches"][0]["channels"]
        b = characterize_chart(cropped, [moved_roi], cfg)["patches"][0]["channels"]
        for phase in ("R", "G1", "G2", "B"):
            self.assertEqual(a[phase]["total"], b[phase]["total"])
            self.assertEqual(a[phase]["observation"], b[phase]["observation"])


if __name__ == "__main__":
    unittest.main()
