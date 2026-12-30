"""Color profile of the camera-profile database (ADR-008)."""

import base64
import hashlib
import json
import struct
import zlib

import numpy as np
import pytest

from scientific_raw.calibration.compatibility import resolve_calibration
from scientific_raw.catalog import client, snapshot
from scientific_raw.color import apply_profile_hue_sat_map, compute_camera_to_xyz_d50_matrix
from scientific_raw.color.catalog_profile import catalog_profile_definition, select_color_profile
from scientific_raw.color.dcp_parser import BinaryDcpAdapter
from scientific_raw.core.errors import ScientificRawError

CM = {
    17: [0.9, -0.3, -0.1, -0.4, 1.2, 0.2, -0.1, 0.2, 0.7],
    21: [0.8, -0.2, -0.1, -0.5, 1.3, 0.2, -0.1, 0.15, 0.6],
}
FM = {
    17: [0.60, 0.25, 0.11, 0.25, 0.73, 0.02, 0.02, 0.01, 0.79],
    21: [0.58, 0.27, 0.11, 0.24, 0.74, 0.02, 0.02, 0.01, 0.80],
}
IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1]
DIMS = (6, 4, 1)


def _values(seed: int) -> np.ndarray:
    table = np.random.default_rng(seed).uniform(-1.0, 1.0, (DIMS[0] * DIMS[1], 3))
    return (table * (8.0, 0.1, 0.05) + (0.0, 1.0, 1.0)).astype("<f4").ravel()


def _entry(slot: int, values: np.ndarray) -> dict:
    raw = values.astype("<f4").tobytes()
    return {
        "slot": slot,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "dtype": "float32",
        "codec": "zlib",
        "data": base64.b64encode(zlib.compress(raw)).decode("ascii"),
    }


def _row(*, calibration=IDENTITY, source="adobe_dng", dims=DIMS, values=None) -> dict:
    maps = [_entry(slot, _values(slot) if values is None else values) for slot in (1, 2)]
    return {
        "id": "x",
        "source_kind": source,
        "hue_sat_dims": list(dims),
        "hue_sat_1_sha256": maps[0]["sha256"],
        "hue_sat_2_sha256": maps[1]["sha256"],
        "hue_sat_maps": maps,
        "look_table_sha256": None,
        "tone_curve_sha256": None,
        "anchors": [
            {
                "anchor_ordinal": n,
                "illuminant_code": code,
                "color_matrix": CM[code],
                "forward_matrix": FM[code],
                "reduction_matrix": None,
                "camera_calibration": calibration,
            }
            for n, code in ((1, 17), (2, 21))
        ],
    }


def _dcp() -> bytes:
    """A binary DCP with the same matrices, illuminants and tables as ``_row()``."""
    entries = [
        (50721, 12, CM[17]),
        (50722, 12, CM[21]),
        (50964, 12, FM[17]),
        (50965, 12, FM[21]),
        (50778, 3, [17]),
        (50779, 3, [21]),
        (50937, 4, list(DIMS)),
        (50938, 11, _values(1).tolist()),
        (50939, 11, _values(2).tolist()),
    ]
    fmt = {3: "H", 4: "I", 11: "f", 12: "d"}
    head = 8 + 2 + 12 * len(entries) + 4
    directory, payload = b"", b""
    for tag, kind, values in sorted(entries):
        data = struct.pack(f"<{len(values)}{fmt[kind]}", *values)
        if len(data) <= 4:
            field = data.ljust(4, b"\0")
        else:
            field = struct.pack("<I", head + len(payload))
            payload += data
        directory += struct.pack("<HHI", tag, kind, len(values)) + field
    return b"IIRC" + struct.pack("<IH", 8, len(entries)) + directory + bytes(4) + payload


@pytest.mark.parametrize("neutral", [(0.45, 1.0, 0.70), (0.65, 1.0, 0.45)])
def test_database_profile_matches_an_equivalent_dcp_in_float64(neutral):
    catalog, warnings = catalog_profile_definition(_row())
    dcp = BinaryDcpAdapter.to_profile_definition(_dcp())
    rgb = np.random.default_rng(3).uniform(0.0, 1.0, (8, 9, 3))
    outputs = []
    for profile in (catalog, dcp):
        matrix = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=neutral)
        outputs.append(apply_profile_hue_sat_map(rgb @ matrix.T, profile, camera_neutral=neutral))
    assert warnings == ()
    np.testing.assert_array_equal(outputs[0], outputs[1])
    assert not np.allclose(
        outputs[0], rgb @ compute_camera_to_xyz_d50_matrix(catalog, camera_neutral=neutral).T
    )


def test_camera_calibration_applies_only_to_per_model_values():
    calibration = [1.05, 0, 0, 0, 1, 0, 0, 0, 0.91]
    applied, warnings = catalog_profile_definition(_row(calibration=calibration))
    assert applied.evaluator_context.camera_calibration[0][0] == 1.05 and warnings == ()
    ignored, warnings = catalog_profile_definition(
        _row(calibration=calibration, source="native_dng")
    )
    assert ignored.evaluator_context.camera_calibration[0][0] == 1.0
    assert warnings == ("CATALOG_COLOR_UNIT_CALIBRATION_IGNORED",)


def _reason(row: dict) -> str:
    with pytest.raises(ScientificRawError) as error:
        catalog_profile_definition(row)
    return error.value.details.get("reason") or error.value.message


def test_what_would_need_a_guess_is_rejected():
    row = _row()
    row["anchors"][1]["camera_calibration"] = [1.1, 0, 0, 0, 1, 0, 0, 0, 1]
    assert _reason(row) == "CATALOG_COLOR_CALIBRATION_DIFFERS"
    row = _row()
    row["anchors"][0]["color_matrix"] = [1.0] * 12
    assert _reason(row) == "CATALOG_COLOR_MATRIX_UNSUPPORTED"
    row = _row()
    row["anchors"][0]["illuminant_code"] = 3
    assert "illuminant" in _reason(row)
    row = _row()
    del row["hue_sat_maps"]
    assert _reason(row) == "CATALOG_COLOR_TABLES_NOT_DOWNLOADED"
    row = _row()
    row["hue_sat_maps"][0]["data"] = None
    assert _reason(row) == "CATALOG_COLOR_TABLE_UNAVAILABLE"
    row = _row()
    row["hue_sat_maps"][0]["data"] = base64.b64encode(zlib.compress(_values(9).tobytes())).decode()
    assert _reason(row) == "CATALOG_COLOR_TABLE_DAMAGED"
    assert _reason(_row(dims=(6, 2, 2))) == "CATALOG_COLOR_TABLE_ENCODING_UNKNOWN"


def test_one_profile_per_camera():
    assert select_color_profile([_row(), _row()])["id"] == "x"
    other = _row()
    other["anchors"][0]["color_matrix"] = IDENTITY
    for rows, reason in (
        ([], "CATALOG_COLOR_NOT_AVAILABLE"),
        ([_row(), other], "CATALOG_COLOR_AMBIGUOUS"),
    ):
        with pytest.raises(ScientificRawError) as error:
            select_color_profile(rows)
        assert error.value.details["reason"] == reason


def test_strict_mode_admits_it_as_conditional():
    profile, _ = catalog_profile_definition(_row(), camera_name="Make Model")
    resolution = resolve_calibration(None, None, profile=profile, mode="strict")
    assert (resolution.profile_source, resolution.binding_status) == ("catalog", "conditional")
    assert profile.profile_name == "Database profile · Make Model"


def test_color_is_kept_in_the_recipe_and_reused_without_cache_or_network(tmp_path, monkeypatch):
    document = {"contract": client.CONTRACT, "development": {"color_profiles": [_row()]}}
    calls = []

    def fetch(*args, **options):
        calls.append(args)
        return client.CatalogDocument(document, "network", "2026-12-24T00:00:00+00:00")

    monkeypatch.setattr(client, "fetch", fetch)
    kept = snapshot.build_snapshot("Make", "Model", noise=False, lens_id=None, color=True)
    kept = json.loads(json.dumps(kept))
    snapshot.validate_snapshot(kept)
    live, info = snapshot.catalog_color_profile("Make", "Model")
    assert info["origin"] == "catalog" and len(calls) == 2
    replayed, info = snapshot.catalog_color_profile("Make", "Model", snapshot=kept)
    assert info["origin"] == "recipe" and len(calls) == 2
    assert replayed == live

    kept["color"]["profile"]["hue_sat_maps"][0]["data"] = None
    with pytest.raises(ValueError):
        snapshot.validate_snapshot(kept)
