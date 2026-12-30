"""Unit tests for H06 manifest loading, embedded DCP verification, and compatibility."""

import copy
import json
from pathlib import Path

import pytest

from scientific_raw.calibration import (
    ManifestProfileAdapter,
    decode_embedded_dcp_bytes,
    load_manifest_json,
    resolve_calibration,
)
from scientific_raw.color import BinaryDcpAdapter
from scientific_raw.core import ErrorCode, ScientificRawError, SensorMetadata

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
)


def test_cal_extension_preserves_manifest_contents(tmp_path: Path) -> None:
    cal_path = tmp_path / "camera.cal"
    cal_path.write_bytes(FIXTURE_PATH.read_bytes())
    original, _ = load_manifest_json(FIXTURE_PATH)
    loaded, _ = load_manifest_json(cal_path)
    assert loaded == original


def test_noise_contract_revision_does_not_change_color_profile() -> None:
    old, _ = load_manifest_json(FIXTURE_PATH)
    revised = copy.deepcopy(old)
    revised["schema_version"] = "1.1.0"
    revised["noise_statistics"] = {
        "schema_version": "1.0.0",
        "status": "unavailable",
        "application_policy": "diagnostic_only",
        "issues": ["NOISE_INSUFFICIENT_DATA"],
        "temporal_noise_isolated": False,
        "model": None,
        "model_sha256": None,
    }
    parsed, _ = load_manifest_json(raw_text=json.dumps(revised))
    assert ManifestProfileAdapter.from_manifest(parsed) == ManifestProfileAdapter.from_manifest(old)
    with pytest.raises(ScientificRawError):
        load_manifest_json(raw_text='{"schema_version":"1.4.0"}')


def test_schema_1_3_final_manifest_resolves_to_the_same_profile() -> None:
    old, _ = load_manifest_json(FIXTURE_PATH)
    revised = copy.deepcopy(old)
    revised.update(schema_version="1.3.0", manifest_stage="final", prepared_dataset=None)
    parsed, _ = load_manifest_json(raw_text=json.dumps(revised))
    assert ManifestProfileAdapter.from_manifest(parsed) == ManifestProfileAdapter.from_manifest(old)


@pytest.mark.parametrize("stage", ["colorimetry", None])
def test_schema_1_3_without_final_stage_is_rejected(stage: str | None) -> None:
    document = {"schema_version": "1.3.0", "manifest_stage": stage}
    with pytest.raises(ScientificRawError) as exc_info:
        load_manifest_json(raw_text=json.dumps(document))
    assert exc_info.value.code == ErrorCode.UNSUPPORTED_INPUT


def test_cal_t07_rejects_nan_in_manifest() -> None:
    with pytest.raises(ScientificRawError) as exc_info:
        load_manifest_json(raw_text='{"schema_version": "1.0.0", "x": NaN}')
    assert exc_info.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN


def test_cal_t16_rejects_corrupt_base64_hash_and_semantic_mismatch() -> None:
    manifest, _ = load_manifest_json(FIXTURE_PATH)

    bad_b64 = copy.deepcopy(manifest)
    bad_b64["profile"]["embedded_dcp_base64"] = "not-valid-base64!!!"
    with pytest.raises(ScientificRawError) as exc_b64:
        ManifestProfileAdapter.from_manifest(bad_b64)
    assert exc_b64.value.code == ErrorCode.INCOMPLETE_PROFILE_PAYLOAD

    bad_hash = copy.deepcopy(manifest)
    bad_hash["applicability"]["profile_sha256"] = "0" * 64
    with pytest.raises(ScientificRawError) as exc_hash:
        ManifestProfileAdapter.from_manifest(bad_hash)
    assert exc_hash.value.code == ErrorCode.PROFILE_HASH_MISMATCH

    # External DCP bytes with wrong hash must be rejected
    bad_ext = b"II\x52\x43\x08\x00\x00\x00\x00\x00"
    with pytest.raises(ScientificRawError) as exc_ext:
        ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=bad_ext)
    assert exc_ext.value.code == ErrorCode.PROFILE_HASH_MISMATCH


def test_cal_t10_active_huesatmap_without_payload_rejected() -> None:
    manifest, _ = load_manifest_json(FIXTURE_PATH)
    manifest_no_bin = copy.deepcopy(manifest)
    manifest_no_bin["profile"].pop("embedded_dcp_base64", None)
    manifest_no_bin["profile"]["storage"] = "external"
    manifest_no_bin["profile"]["hue_sat_map"]["present"] = True
    manifest_no_bin["profile"]["hue_sat_map"]["maps"] = []

    prof = ManifestProfileAdapter.from_manifest(manifest_no_bin)
    assert prof.has_hue_sat_map is True
    assert prof.hue_sat_map_payload_present is False

    from scientific_raw.color import compute_camera_to_xyz_d50_matrix

    with pytest.raises(ScientificRawError) as exc_info:
        compute_camera_to_xyz_d50_matrix(prof, mode="colorimetric")
    assert exc_info.value.code == ErrorCode.INCOMPLETE_PROFILE_PAYLOAD


def test_cal_t03_t04_t12_compatibility_and_dcp_only_policies() -> None:
    manifest, manifest_sha = load_manifest_json(FIXTURE_PATH)
    profile = ManifestProfileAdapter.from_manifest(manifest)

    # Matching Nikon D90 + raw_domain_id
    res_ok = resolve_calibration(
        manifest,
        manifest_sha,
        profile=profile,
        sensor=SensorMetadata(camera_model="NIKON CORPORATION NIKON D90"),
        raw_domain_id=manifest["raw_domain"]["id"],
        mode="strict",
    )
    assert res_ok.binary_integrity == "verified"
    assert res_ok.claims["domain_equivalence"] is True
    assert res_ok.claims["independent_color_validation"] is False
    assert res_ok.authorized_corrections == ()
    skipped_ids = {d.id: d.policy for d in res_ok.skipped_corrections}
    assert skipped_ids["exposure_gain_residual"] == "requires_confirmation"
    assert skipped_ids["tone_correction"] == "forbidden"
    assert skipped_ids["green_balance"] == "diagnostic_only"

    alias = resolve_calibration(
        manifest,
        manifest_sha,
        profile=profile,
        sensor=SensorMetadata(camera_make="NIKON CORPORATION", camera_model="NIKON D90"),
        mode="strict",
    )
    assert alias.binding_status == "conditional"
    assert any(c.reason == "CAMERA_MODEL_REGISTERED_ALIAS_MATCH" for c in alias.checks)
    assert alias.claims["domain_equivalence"] is False
    no_make = resolve_calibration(
        manifest,
        manifest_sha,
        profile=profile,
        sensor=SensorMetadata(camera_model="NIKON D90"),
        mode="strict",
    )
    assert no_make.binding_status == "incompatible"

    # General "<camera_make> <camera_model>" == UniqueCameraModel (e.g. NIKON D850)
    d850_profile = profile.model_copy(
        update={"unique_camera_model": "NIKON CORPORATION NIKON D850"}
    )
    d850_ok = resolve_calibration(
        manifest,
        manifest_sha,
        profile=d850_profile,
        sensor=SensorMetadata(camera_make="NIKON CORPORATION", camera_model="NIKON D850"),
        mode="strict",
    )
    assert d850_ok.binding_status == "conditional"
    assert any(c.reason == "CAMERA_MODEL_MAKE_MODEL_MATCH" for c in d850_ok.checks)
    d850_no_make = resolve_calibration(
        manifest,
        manifest_sha,
        profile=d850_profile,
        sensor=SensorMetadata(camera_model="NIKON D850"),
        mode="strict",
    )
    assert d850_no_make.binding_status == "incompatible"

    # Mismatched camera (Fujifilm GFX100 II) -> incompatible
    res_mismatch = resolve_calibration(
        manifest,
        manifest_sha,
        profile=profile,
        sensor=SensorMetadata(camera_model="GFX100 II"),
        mode="strict",
    )
    assert res_mismatch.binding_status == "incompatible"

    # DCP-only mode -> unverified transfer, no domain equivalence claim
    dcp_bytes = decode_embedded_dcp_bytes(manifest)
    assert dcp_bytes is not None
    dcp_only_prof = BinaryDcpAdapter.to_profile_definition(dcp_bytes)
    res_dcp_only = resolve_calibration(None, None, profile=dcp_only_prof, mode="standard")
    assert res_dcp_only.profile_source == "dcp_only"
    assert res_dcp_only.binding_status == "unverified"
    assert res_dcp_only.claims["domain_equivalence"] is False
