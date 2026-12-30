"""Adobe-style external profile: transport, preconditions, resolver order and mixed-b policy (synthetic)."""

import copy
import unittest
from dataclasses import replace

import numpy as np
from sensor_noise_core import (
    AcquisitionMetadata,
    CfaLayout,
    ChartConfig,
    NlmConfig,
    RawDomain,
    RawNoiseInput,
    ResolveOptions,
    canonical_model_hash,
    characterize_chart,
    denoise_cfa,
    resolve_noise_model,
    transport_external_profile,
)
from test_chart import synthetic_chart
from test_resolve import manifest_and_raw

ACQ = AcquisitionMetadata(camera_make="Nikon", camera_model="D850", iso=100)


def profile(**over):
    base = {
        "camera_make": "NIKON",
        "camera_model": "d850",
        "iso": 100,
        "dng_denominator_dn": 15120.0,
        "channels": {
            "R": {"S": 3.0e-5, "O": 1.4e-8},
            "G": {"S": 2.5e-5, "O": 1.0e-8},
            "B": {"S": 2.8e-5, "O": 1.2e-8},
        },
        "noise_reduction_applied": 0.0,
        "mosaic_equivalent_to_dng": True,
        "source_id": "test",
    }
    base.update(over)
    return base


def raw_input(denominator=14911.0, acquisition=ACQ):
    image = np.full((64, 64), 0.2)
    domain = RawDomain(
        "d850", CfaLayout((("R", "G1"), ("G2", "B"))), (denominator,) * 4, (400.0,) * 4, (0, 0)
    )
    return RawNoiseInput(
        image,
        domain,
        acquisition,
        np.ones(image.shape, bool),
        np.zeros(image.shape, bool),
        "a" * 64,
    )


class TransportTests(unittest.TestCase):
    def test_gain_scales_a_linearly_and_b_quadratically_and_g_is_shared(self):
        raw = raw_input()
        model, info = transport_external_profile(profile(), raw)
        self.assertEqual(info["reasons"], [])
        g = 15120.0 / 14911.0
        self.assertAlmostEqual(model["channels"]["R"]["a"], 3.0e-5 * g, places=15)
        self.assertAlmostEqual(model["channels"]["R"]["b"], 1.4e-8 * g * g, places=18)
        self.assertEqual(model["channels"]["G1"], model["channels"]["G2"])
        self.assertFalse(info["provenance"]["measured_on_this_capture"])

    def test_transport_preserves_variance_in_digital_numbers(self):
        # Same physical variance in DN^2 must come out of both normalisations.
        raw = raw_input(denominator=14911.0)
        model, _ = transport_external_profile(profile(), raw)
        x_ours = 0.3
        x_dng = x_ours * 14911.0 / 15120.0
        dn2_ours = (model["channels"]["R"]["a"] * x_ours + model["channels"]["R"]["b"]) * 14911.0**2
        dn2_dng = (3.0e-5 * x_dng + 1.4e-8) * 15120.0**2
        self.assertAlmostEqual(dn2_ours / dn2_dng, 1.0, places=12)

    def test_preconditions_reject_instead_of_guessing(self):
        cases = [
            ({"iso": 200}, "ISO_MISMATCH"),
            ({"camera_model": "D810"}, "CAMERA_MODEL_MISMATCH"),
            ({"camera_make": "Canon"}, "CAMERA_MAKE_MISMATCH"),
            ({"noise_reduction_applied": 0.3}, "EXTERNAL_NR_APPLIED"),
            ({"mosaic_equivalent_to_dng": False}, "EXTERNAL_MOSAIC_NOT_EQUIVALENT"),
            ({"dng_denominator_dn": 0}, "EXTERNAL_PROFILE_MALFORMED"),
            ({"channels": {"R": {"S": 1, "O": 0}}}, "EXTERNAL_PROFILE_MALFORMED"),
            ({"readout_mode": "crop"}, None),
        ]
        for change, reason in cases:
            acq = replace(ACQ, readout_mode="full")
            model, info = transport_external_profile(profile(**change), raw_input(acquisition=acq))
            if reason is None:
                self.assertIsNone(model)
                self.assertIn("READOUT_MODE_MISMATCH", info["reasons"])
            else:
                self.assertIsNone(model, change)
                self.assertIn(reason, info["reasons"], change)
        model, info = transport_external_profile(
            profile(), raw_input(acquisition=AcquisitionMetadata())
        )
        self.assertIsNone(model)
        self.assertEqual(
            set(info["reasons"]), {"CAMERA_MAKE_UNKNOWN", "CAMERA_MODEL_UNKNOWN", "ISO_UNKNOWN"}
        )

    def test_unknown_optional_facts_are_warnings(self):
        p = profile()
        p["noise_reduction_applied"] = None
        p["mosaic_equivalent_to_dng"] = None
        model, info = transport_external_profile(p, raw_input())
        self.assertIsNotNone(model)
        self.assertEqual(
            set(info["warnings"]),
            {"EXTERNAL_NR_STATE_UNKNOWN", "EXTERNAL_MOSAIC_EQUIVALENCE_UNVERIFIED"},
        )


class ResolverTests(unittest.TestCase):
    def test_auto_without_manifest_uses_external_and_denoise_applies_it(self):
        raw = raw_input()
        result = resolve_noise_model(raw, external_profile=profile())
        self.assertEqual(result["source"], "external_adobe")
        self.assertEqual(
            [a["source"] for a in result["source_attempts"]], ["manifest", "external_adobe"]
        )
        rng = np.random.default_rng(1)
        a = result["model"]["channels"]["R"]["a"]
        noisy = np.full((64, 64), 0.2) + rng.normal(0, np.sqrt(a * 0.2 + 1e-8), (64, 64))
        raw2 = replace(raw, mosaic=noisy)
        out = denoise_cfa(raw2, result, NlmConfig(strength=0.5, max_pixels=10**6))
        self.assertEqual(out["status"], "applied")
        self.assertEqual(out["source"], "external_adobe")
        self.assertLess(float(np.std(out["image"])), float(np.std(noisy)))

    def test_rejected_external_leaves_bypass_with_reason(self):
        result = resolve_noise_model(raw_input(), external_profile=profile(iso=800))
        self.assertEqual(result["status"], "bypass")
        self.assertIn("ISO_MISMATCH", result["source_attempts"][-1]["reasons"])

    def test_measured_manifest_wins_over_external(self):
        manifest, raw = manifest_and_raw()
        raw = replace(raw, acquisition=ACQ)
        result = resolve_noise_model(raw, manifest=manifest, external_profile=profile())
        self.assertEqual(result["source"], "manifest")
        self.assertNotIn("mixed", result)

    def test_mixed_policy_takes_only_b_from_external_when_b_not_identified(self):
        manifest, raw = manifest_and_raw()
        raw = replace(raw, acquisition=ACQ)
        noise = manifest["noise_statistics"]
        noise["schema_version"] = "1.1.0"
        noise["model"]["validation"] = {
            "status": "measured",
            "independent_evidence_sha256": None,
            "warnings": ["NOISE_B_NOT_IDENTIFIED:R", "NOISE_B_NOT_IDENTIFIED:B"],
        }
        noise["model_sha256"] = canonical_model_hash(noise)
        measured = copy.deepcopy(noise["model"]["channels"])
        den = raw.domain.denominators[0]
        result = resolve_noise_model(
            raw, manifest=manifest, external_profile=profile(dng_denominator_dn=den)
        )
        self.assertEqual(result["source"], "manifest_mixed")
        self.assertEqual(result["mixed"]["b_phases"], ["R", "B"])
        ch = result["model"]["channels"]
        self.assertAlmostEqual(ch["R"]["b"], 1.4e-8, places=18)
        self.assertEqual(ch["R"]["a"], measured["R"]["a"])  # slope stays measured
        self.assertEqual(ch["R"]["observed_range"], measured["R"]["observed_range"])
        self.assertEqual(ch["G1"], measured["G1"])  # identified phases untouched
        self.assertIn("B_FROM_EXTERNAL_ADOBE", result["source_attempts"][0]["reasons"])
        out = denoise_cfa(raw, result, NlmConfig(strength=0.3, max_pixels=10**7))
        self.assertIn(out["status"], ("applied", "bypass"))

    def test_mixed_policy_without_external_keeps_measured_model_and_flags_it(self):
        manifest, raw = manifest_and_raw()
        noise = manifest["noise_statistics"]
        noise["model"]["validation"]["warnings"] = ["NOISE_B_NOT_IDENTIFIED:R"]
        noise["model_sha256"] = canonical_model_hash(noise)
        result = resolve_noise_model(raw, manifest=manifest)
        self.assertEqual(result["source"], "manifest")
        self.assertIn("B_NOT_IDENTIFIED_NO_EXTERNAL", result["source_attempts"][0]["reasons"])

    def test_mixed_policy_with_rejected_external_does_not_modify_model(self):
        manifest, raw = manifest_and_raw()
        noise = manifest["noise_statistics"]
        noise["model"]["validation"]["warnings"] = ["NOISE_B_NOT_IDENTIFIED:R"]
        noise["model_sha256"] = canonical_model_hash(noise)
        result = resolve_noise_model(raw, manifest=manifest, external_profile=profile(iso=3200))
        self.assertEqual(result["source"], "manifest")
        self.assertEqual(result["model_sha256"], noise["model_sha256"])
        self.assertTrue(
            any(
                r.startswith("B_SUBSTITUTION_")
                for a in result["source_attempts"]
                for r in a["reasons"]
            )
        )

    def test_explicit_external_source_and_options(self):
        result = resolve_noise_model(
            raw_input(), external_profile=profile(), options=ResolveOptions(source="EXTERNAL")
        )
        self.assertEqual(result["source"], "external_adobe")


class RobustChartTests(unittest.TestCase):
    def test_new_estimator_on_clean_iid_noise_and_b_flag_consistency(self):
        # Clean iid synthetic data is the case where the robust statistic has no advantage: its measured cost
        # (6 seeds, mean |err a| 0.9 % legacy vs 4.9 % new, max 14.7 %) is the price paid for texture robustness
        # shown on the real D850 chart (see informe_integracion). Bound it here so it cannot silently grow.
        raw, rois, truth = synthetic_chart()
        res = characterize_chart(raw, rois, ChartConfig(bootstrap_replicates=40, seed=4))
        self.assertEqual(res["status"], "estimated")
        for phase, (a, _) in truth.items():
            channel = res["channels"][phase]
            self.assertLess(abs(channel["a"] / a - 1), 0.20, phase)
            self.assertIn(channel["b_identified"], (True, False, None))
            self.assertEqual(
                channel["b_identified"] is not True,
                f"NOISE_B_NOT_IDENTIFIED:{phase}" in res["warnings"],
            )

    def test_legacy_statistic_remains_selectable_and_accurate_on_clean_noise(self):
        raw, rois, truth = synthetic_chart()
        res = characterize_chart(
            raw,
            rois,
            ChartConfig(
                bootstrap_replicates=0,
                variance_statistic="residual_mean",
                max_structure_ratio=None,
                prnu_term=False,
            ),
        )
        for phase, (a, _) in truth.items():
            self.assertLess(abs(res["channels"][phase]["a"] / a - 1), 0.05, phase)
            self.assertEqual(res["channels"][phase]["variance_statistic"], "residual_mean")
            self.assertIsNone(res["channels"][phase]["prnu_like_relative"])

    def test_zero_intercept_is_flagged_not_identified(self):
        raw, rois, _ = synthetic_chart(zero_intercept=True)
        res = characterize_chart(raw, rois, ChartConfig(bootstrap_replicates=40, seed=4))
        for phase in ("R", "G1", "G2", "B"):
            self.assertIsNot(res["channels"][phase]["b_identified"], True, phase)
            self.assertIn(f"NOISE_B_NOT_IDENTIFIED:{phase}", res["warnings"])

    def test_structure_screen_rejects_strongly_structured_patch(self):
        raw, rois, _ = synthetic_chart()
        mosaic = raw.mosaic.copy()
        y, x = np.indices(mosaic.shape)
        mask = x < 96
        mosaic[mask] += 0.15 * np.sin(2 * np.pi * x[mask] / 10.0)
        res = characterize_chart(
            replace(raw, mosaic=mosaic), rois, ChartConfig(bootstrap_replicates=0)
        )
        rejected = [p for p in res["patches"] if p["patch_id"] == "0"][0]
        self.assertTrue(all("STRUCTURE" in c["rejections"] for c in rejected["channels"].values()))

    def test_config_validation(self):
        for kwargs in (
            {"variance_statistic": "mean"},
            {"max_structure_ratio": 1.0},
            {"prnu_term": "yes"},
            {"b_max_interval_ratio": 0},
        ):
            with self.assertRaises(ValueError):
                ChartConfig(**kwargs)


if __name__ == "__main__":
    unittest.main()
