"""E1: analytical domain and contract checks; no physical validation claimed."""

import copy
import json
import unittest
from pathlib import Path

import numpy as np
from sensor_noise_core import (
    AcquisitionMetadata,
    CfaLayout,
    NoiseCoefficients,
    NoiseContractError,
    PatchROI,
    RawDomain,
    RawNoiseInput,
    canonical_model_hash,
    dumps_noise_block,
    loads_noise_block,
    phase_masks,
    validate_noise_block,
)


def block():
    channel = {
        "a": 0.0001,
        "b": 0.000002,
        "observed_range": [0.01, 0.8],
        "usable_range": [0.02, 0.7],
    }
    model = {
        "model_type": "poisson_gaussian",
        "domain": {
            "domain_id": "example-v1",
            "unit": "normalized_linear",
            "pattern": [["R", "G1"], ["G2", "B"]],
            "visible_origin": [0, 0],
            "black_levels_dn": dict.fromkeys(("R", "G1", "G2", "B"), 512),
            "denominators_dn": dict.fromkeys(("R", "G1", "G2", "B"), 4000),
            "black_corrected": True,
            "white_balance_applied": False,
            "demosaicing_applied": False,
        },
        "measurement": {
            "method": "synthetic",
            "algorithm_version": "1.0.0",
            "source_capture_sha256": "a" * 64,
            "config_sha256": "b" * 64,
        },
        "acquisition": {
            "camera_make": None,
            "camera_model": None,
            "unit_id": None,
            "iso": 200,
            "readout_mode": None,
            "raw_bit_depth": None,
            "raw_compression": None,
            "exposure_time_s": None,
        },
        "channels": {p: dict(channel) for p in ("R", "G1", "G2", "B")},
        "validation": {
            "status": "provisional",
            "warnings": ["TEMPORAL_NOISE_NOT_ISOLATED"],
            "independent_evidence_sha256": None,
        },
        "applicability": {
            "transfer_scope": "same_capture_only",
            "iso_policy": "exact_match",
            "unknown_condition_policy": "do_not_auto_apply",
            "extrapolation_policy": "do_not_filter",
        },
    }
    result = {
        "schema_version": "1.0.0",
        "status": "spatial_usable",
        "application_policy": "auto_conservative",
        "issues": [],
        "temporal_noise_isolated": False,
        "model": model,
        "model_sha256": None,
    }
    result["model_sha256"] = canonical_model_hash(result)
    return result


class DomainTests(unittest.TestCase):
    def test_patterns_offsets_odd_shapes_preserve_phase(self):
        for grid in (
            (("R", "G1"), ("G2", "B")),
            (("B", "G1"), ("G2", "R")),
            (("G1", "R"), ("B", "G2")),
            (("G1", "B"), ("R", "G2")),
        ):
            layout = CfaLayout(grid)
            for dx in (0, 1, 2):
                for dy in (0, 1, 2):
                    masks = phase_masks((5, 7), layout, (dx, dy))
                    self.assertTrue(np.all(sum(m.astype(int) for m in masks.values()) == 1))
                    for y in range(5):
                        for x in range(7):
                            self.assertTrue(masks[grid[(y + dy) % 2][(x + dx) % 2]][y, x])

    def test_scaling_analytical_and_negative_pilot(self):
        coeff = NoiseCoefficients(0.8, 4.0)
        normalized = RawDomain(
            "test",
            CfaLayout((("R", "G1"), ("G2", "B"))),
            (10.0, 20.0, 40.0, 80.0),
            (1.0, 2.0, 3.0, 4.0),
            (0, 0),
        ).normalize_coefficients("G1", coeff)
        self.assertAlmostEqual(normalized.a, 0.8 / 20)
        self.assertAlmostEqual(normalized.b, 4 / 400)
        np.testing.assert_allclose(
            normalized.variance(np.array([-1.0, 0.0, 0.5])), [0.01, 0.01, 0.03], rtol=0, atol=1e-15
        )
        with self.assertRaises(ValueError):
            coeff.rescaled(0)
        with self.assertRaises(ValueError):
            CfaLayout((("R", "B"), ("G1", "G2")))


class ContractTests(unittest.TestCase):
    def test_valid_and_json_roundtrip(self):
        value = block()
        validate_noise_block(json.loads(json.dumps(value)))
        value["status"] = "estimated"
        value["application_policy"] = "diagnostic_only"
        value["model_sha256"] = canonical_model_hash(value)
        validate_noise_block(value)
        validate_noise_block(
            {
                "schema_version": "1.0.0",
                "status": "unavailable",
                "application_policy": "diagnostic_only",
                "issues": ["NO_SAMPLES"],
                "temporal_noise_isolated": False,
                "model": None,
                "model_sha256": None,
            }
        )

    def test_rejects_bad_contract_even_with_recomputed_hash(self):
        for field, value in (
            ("a", -1),
            ("b", float("inf")),
            ("usable_range", [0.0, 0.9]),
            ("usable_range", None),
        ):
            data = block()
            data["model"]["channels"]["R"][field] = value
            if field != "b":
                data["model_sha256"] = canonical_model_hash(data)
            with self.subTest(field=field), self.assertRaises(NoiseContractError):
                validate_noise_block(data)

    def test_rejects_tampering_unsupported_policy_and_unverified_transfer(self):
        for change in ("hash", "version", "transfer", "status", "extra", "temporal"):
            data = block()
            if change == "hash":
                data["model"]["channels"]["B"]["a"] = 0.2
            elif change == "version":
                data["schema_version"] = "2.0.0"
            elif change == "transfer":
                data["model"]["applicability"]["transfer_scope"] = "same_conditions"
                data["model_sha256"] = canonical_model_hash(data)
            elif change == "status":
                data["status"] = "estimated"
            elif change == "extra":
                data["model"]["domain"]["unknown"] = True
                data["model_sha256"] = canonical_model_hash(data)
            else:
                data["temporal_noise_isolated"] = True
            with self.subTest(change=change), self.assertRaises(NoiseContractError):
                validate_noise_block(data)

    def test_canonical_hash_stable_across_key_order(self):
        data = block()
        reordered = dict(reversed(list(copy.deepcopy(data).items())))
        self.assertEqual(canonical_model_hash(data), canonical_model_hash(reordered))

    def test_domain_and_hash_cover_phase_and_policy(self):
        for kind in ("origin", "black", "policy", "missing_phase", "green_swap"):
            data = block()
            domain = data["model"]["domain"]
            if kind == "origin":
                domain["visible_origin"] = [-1, 0]
            elif kind == "black":
                domain["black_levels_dn"]["G1"] = None
            elif kind == "policy":
                data["status"] = "estimated"
                data["application_policy"] = "diagnostic_only"
            elif kind == "missing_phase":
                del domain["denominators_dn"]["G2"]
            else:
                domain["pattern"][0][1] = "G2"
                domain["pattern"][1][0] = "G1"
            # Policy and the G1/G2 swap are valid structures but must break the old hash.
            if kind in ("origin", "black", "missing_phase"):
                data["model_sha256"] = canonical_model_hash(data)
            with self.subTest(kind=kind), self.assertRaises(NoiseContractError):
                validate_noise_block(data)

    def test_validated_transfer_requires_evidence_reference(self):
        data = block()
        data["model"]["validation"]["status"] = "validated"
        data["model"]["applicability"]["transfer_scope"] = "same_conditions"
        data["model_sha256"] = canonical_model_hash(data)
        with self.assertRaises(NoiseContractError):
            validate_noise_block(data)
        data["model"]["validation"]["independent_evidence_sha256"] = "c" * 64
        data["model_sha256"] = canonical_model_hash(data)
        validate_noise_block(data)  # Only structure, never the truth of the referenced evidence.

    def test_strict_serialization_and_duplicate_keys(self):
        value = block()
        self.assertEqual(loads_noise_block(dumps_noise_block(value)), value)
        with self.assertRaises(NoiseContractError):
            loads_noise_block('{"schema_version":"1.0.0","schema_version":"1.0.0"}')
        with self.assertRaises(NoiseContractError):
            loads_noise_block('{"x":NaN}')

    def test_fixed_json_fixture_and_canonical_digest(self):
        fixture = Path(__file__).parent / "fixtures" / "noise_statistics_v1.json"
        value = loads_noise_block(fixture.read_bytes())
        self.assertEqual(
            value["model_sha256"],
            "62d132a36b2fceb6b880595d4429d6885953ba438ab5cd12f67b6673e428fabb",
        )
        self.assertEqual(canonical_model_hash(value), value["model_sha256"])


class InputTests(unittest.TestCase):
    def test_input_readonly_views_preserve_masks_and_negatives(self):
        pixels = np.array([[-0.1, 0.3], [0.2, 1.1]], dtype=np.float64)
        valid = np.array([[True, True], [False, True]])
        sat = np.array([[False, False], [False, True]])
        domain = RawDomain(
            "test",
            CfaLayout((("R", "G1"), ("G2", "B"))),
            (1.0, 1.0, 1.0, 1.0),
            (0.0, 0.0, 0.0, 0.0),
            (2, 4),
        )
        raw = RawNoiseInput(pixels, domain, AcquisitionMetadata(), valid, sat, "a" * 64)
        self.assertTrue(np.shares_memory(raw.mosaic, pixels))
        self.assertEqual(raw.mosaic[0, 0], -0.1)
        self.assertFalse(raw.mosaic.flags.writeable)
        self.assertFalse(raw.valid_mask[1, 0])
        self.assertTrue(raw.saturation_mask[1, 1])
        with self.assertRaises(ValueError):
            RawNoiseInput(pixels, domain, AcquisitionMetadata(), valid[:1], sat, "a" * 64)
        with self.assertRaises(ValueError):
            AcquisitionMetadata(iso=0)
        roi = PatchROI("A1", np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]]), "accepted")
        self.assertFalse(roi.sampling_polygon.flags.writeable)


if __name__ == "__main__":
    unittest.main()
