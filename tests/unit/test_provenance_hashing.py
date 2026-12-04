"""Unit tests for canonical hashing matching the camera-calibrations fixture."""

import json
from pathlib import Path

import pytest

from scientific_raw.provenance import canonical_sha256

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
)


def test_canonical_sha256_rejects_nan() -> None:
    with pytest.raises(ValueError):
        canonical_sha256({"x": float("nan")})


def test_canonical_sha256_matches_manifest_processing_fingerprint() -> None:
    manifest = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    raw_domain = manifest["raw_domain"]
    payload = {
        "raw_domain_id": raw_domain["id"],
        "black_level": raw_domain["black_level"],
        "white_level": raw_domain["white_level"],
        "normalization": raw_domain["normalization"],
        "processing_history": manifest["processing_history"],
        "reference_id": manifest["reference_target"]["id"],
        "model_id": manifest["color_characterization"]["model_id"],
    }
    assert canonical_sha256(payload) == manifest["processing_fingerprint"]
