"""Synthetic E4 source-resolution and blind-estimation tests."""

import copy
import unittest
from dataclasses import replace

import numpy as np
from sensor_noise_core import (
    AcquisitionMetadata,
    BlindConfig,
    ChartConfig,
    RawNoiseInput,
    ResolveOptions,
    canonical_model_hash,
    estimate_blind,
    manifest_compatibility,
    resolve_noise_model,
)
from test_chart import synthetic_chart
from test_e1 import block


def manifest_and_raw():
    raw, _, _ = synthetic_chart()
    data = block()
    model = data["model"]
    domain = replace(
        raw.domain,
        domain_id=model["domain"]["domain_id"],
        denominators=(4000.0,) * 4,
        black_levels_dn=(512.0,) * 4,
    )
    raw = RawNoiseInput(
        raw.mosaic, domain, AcquisitionMetadata(), raw.valid_mask, raw.saturation_mask, "a" * 64
    )
    model["validation"]["status"] = "validated"
    model["validation"]["independent_evidence_sha256"] = "c" * 64
    data["model_sha256"] = canonical_model_hash(data)
    return {"noise_statistics": data}, raw


class ResolutionTests(unittest.TestCase):
    def test_same_capture_measured_manifest_requires_no_evidence_hash(self):
        manifest, raw = manifest_and_raw()
        noise = manifest["noise_statistics"]
        noise["schema_version"] = "1.1.0"
        noise["model"]["validation"] = {
            "status": "measured",
            "warnings": [],
            "independent_evidence_sha256": None,
        }
        noise["model_sha256"] = canonical_model_hash(noise)
        result = resolve_noise_model(raw, manifest=manifest)
        self.assertEqual(result["source"], "manifest")
        self.assertEqual(result["status"], "usable")

    def test_existing_estimated_model_is_used_only_for_matching_capture(self):
        manifest, raw = manifest_and_raw()
        noise = manifest["noise_statistics"]
        noise["status"] = "estimated"
        noise["application_policy"] = "diagnostic_only"
        noise["model"]["validation"] = {
            "status": "provisional",
            "warnings": [],
            "independent_evidence_sha256": None,
        }
        for channel in noise["model"]["channels"].values():
            channel["usable_range"] = None
        noise["model_sha256"] = canonical_model_hash(noise)
        result = resolve_noise_model(raw, manifest=manifest)
        self.assertEqual(result["source"], "manifest")
        self.assertEqual(result["status"], "usable")
        other = replace(raw, capture_sha256="e" * 64)
        self.assertIn("CAPTURE_SHA256_MISMATCH", manifest_compatibility(other, noise)[1])

    def test_off_and_zero_are_exact_bypass_without_model(self):
        for options in (ResolveOptions(enabled=False), ResolveOptions(strength=0)):
            result = resolve_noise_model(None, options=options)
            self.assertEqual(result["reason"], "DISABLED")
            self.assertEqual(result["source_attempts"], [])

    def test_manifest_verified_same_capture_and_phase_mismatch(self):
        manifest, raw = manifest_and_raw()
        options = ResolveOptions()
        result = resolve_noise_model(raw, manifest=manifest, options=options)
        self.assertEqual(result["source"], "manifest")
        self.assertEqual(result["status"], "usable")
        changed = copy.deepcopy(manifest)
        changed["noise_statistics"]["model"]["domain"]["pattern"] = [["B", "G2"], ["G1", "R"]]
        changed["noise_statistics"]["model_sha256"] = canonical_model_hash(
            changed["noise_statistics"]
        )
        valid, reasons = manifest_compatibility(raw, changed["noise_statistics"])
        self.assertFalse(valid)
        self.assertIn("CFA_PHASE_MISMATCH", reasons)
        valid, reasons = manifest_compatibility(raw, manifest["noise_statistics"])
        self.assertTrue(valid)

    def test_fallback_order_and_no_implicit_explicit_fallback(self):
        raw, rois, _ = synthetic_chart()
        result = resolve_noise_model(
            raw,
            manifest={"noise_statistics": {"broken": True}},
            current_rois=rois,
            chart_config=ChartConfig(bootstrap_replicates=0),
        )
        self.assertEqual(result["status"], "bypass")
        self.assertEqual(
            [x["source"] for x in result["source_attempts"]], ["manifest", "external_adobe"]
        )
        self.assertEqual(result["source_attempts"][0]["reasons"], ["INVALID_NOISE_CONTRACT"])
        self.assertEqual(result["source_attempts"][1]["reasons"], ["NO_EXTERNAL_PROFILE"])
        single = resolve_noise_model(raw, options=ResolveOptions(source="MANIFEST"))
        self.assertEqual(len(single["source_attempts"]), 1)

    def test_unknown_conditions_block_other_capture(self):
        manifest, raw = manifest_and_raw()
        block_data = manifest["noise_statistics"]
        block_data["model"]["applicability"]["transfer_scope"] = "same_conditions"
        block_data["model"]["measurement"]["source_capture_sha256"] = "d" * 64
        block_data["model_sha256"] = canonical_model_hash(block_data)
        valid, reasons = manifest_compatibility(raw, block_data)
        self.assertFalse(valid)
        self.assertIn("CAPTURE_SHA256_MISMATCH", reasons)

    def test_transfer_requires_exact_known_conditions_and_trusted_evidence(self):
        manifest, raw = manifest_and_raw()
        conditions = {
            "camera_make": "Test",
            "camera_model": "Model",
            "unit_id": "unit",
            "iso": 200.0,
            "readout_mode": "normal",
            "raw_bit_depth": 14,
            "raw_compression": "lossless",
            "exposure_time_s": 0.01,
        }
        raw = replace(raw, acquisition=AcquisitionMetadata(**conditions))
        noise = manifest["noise_statistics"]
        noise["model"]["acquisition"] = dict(conditions)
        noise["model"]["applicability"]["transfer_scope"] = "same_conditions"
        noise["model"]["measurement"]["source_capture_sha256"] = "d" * 64
        noise["model_sha256"] = canonical_model_hash(noise)
        self.assertFalse(manifest_compatibility(raw, noise)[0])
        raw = replace(raw, acquisition=replace(raw.acquisition, iso=400))
        compatible, reasons = manifest_compatibility(raw, noise)
        self.assertFalse(compatible)
        self.assertIn("CAPTURE_SHA256_MISMATCH", reasons)

    def test_explicit_manual_needs_four_phases_ranges_and_nonzero_variance(self):
        raw, _, _ = synthetic_chart()
        channel = {"variance": 0.0001, "usable_range": [0.01, 0.8]}
        model = {
            "model_type": "gaussian_constant",
            "channels": {p: dict(channel) for p in ("R", "G1", "G2", "B")},
        }
        options = ResolveOptions(source="MANUAL")
        result = resolve_noise_model(raw, manual_model=model, options=options)
        self.assertEqual(result["source"], "user_supplied")
        model["channels"]["R"]["variance"] = 0.7
        self.assertEqual(result["model"]["channels"]["R"]["variance"], 0.0001)
        for item in model["channels"].values():
            item["variance"] = 0.0
        result = resolve_noise_model(raw, manual_model=model, options=options)
        self.assertEqual(result["status"], "bypass")
        self.assertEqual(result["source_attempts"][0]["reasons"], ["ZERO_VARIANCE"])
        del model["channels"]["G2"]
        result = resolve_noise_model(raw, manual_model=model, options=options)
        self.assertEqual(result["source_attempts"][0]["reasons"], ["INVALID_MANUAL_MODEL"])

    def test_stale_roi_and_cancellation(self):
        raw, rois, _ = synthetic_chart()
        wrong = replace(rois[0], capture_sha256="b" * 64)
        result = resolve_noise_model(
            raw, current_rois=[wrong], options=ResolveOptions(source="CHART")
        )
        self.assertEqual(result["source_attempts"][0]["reasons"], ["ROI_CAPTURE_UNVERIFIED"])
        with self.assertRaises(InterruptedError):
            resolve_noise_model(raw, options=ResolveOptions(source="BLIND"), cancelled=lambda: True)


class BlindTests(unittest.TestCase):
    def test_synthetic_nlf_is_deterministic_and_diagnostic(self):
        raw, _, _ = synthetic_chart()
        cfg = BlindConfig(min_blocks_per_phase=8, min_blocks_per_bin=2)
        first = estimate_blind(raw, cfg)
        self.assertEqual(first, estimate_blind(raw, cfg))
        self.assertEqual(first["status"], "estimated")
        self.assertEqual(first["application_policy"], "diagnostic_only")
        self.assertTrue(
            all(v["model_type"] == "poisson_gaussian" for v in first["channels"].values())
        )

    def test_flat_and_censored_images(self):
        raw, _, _ = synthetic_chart()
        rng = np.random.default_rng(42)
        image = 0.3 + rng.normal(0, 0.01, raw.mosaic.shape)
        constant = RawNoiseInput(
            image,
            raw.domain,
            raw.acquisition,
            raw.valid_mask,
            raw.saturation_mask,
            raw.capture_sha256,
        )
        result = estimate_blind(constant)
        self.assertTrue(
            all(x["model_type"] == "gaussian_constant" for x in result["channels"].values())
        )
        censored = RawNoiseInput(
            image,
            raw.domain,
            raw.acquisition,
            raw.valid_mask,
            np.ones(image.shape, bool),
            raw.capture_sha256,
        )
        self.assertEqual(estimate_blind(censored)["status"], "insufficient_data")
        extreme = RawNoiseInput(
            np.full(image.shape, 1e308),
            raw.domain,
            raw.acquisition,
            raw.valid_mask,
            raw.saturation_mask,
            raw.capture_sha256,
        )
        self.assertEqual(estimate_blind(extreme)["status"], "insufficient_data")


if __name__ == "__main__":
    unittest.main()
