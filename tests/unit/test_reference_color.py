import json

import numpy as np
import pytest

from scientific_raw.measurement.cgats import read_cgats
from scientific_raw.measurement.reference_color import cgats_reference, delta_e_for_xyz, manifest_reference


def test_manifest_id_mapping_and_d50_context(tmp_path):
    path = tmp_path / "reference.json"
    target = {"catalog_card_id": "classic", "illuminant": "D50", "observer": "CIE_1931_2",
              "white_point": [0.9642, 1, 0.8249], "patches": [
                  {"patch_id": "D6", "lab": [20, 1, -2]},
                  {"patch_id": "A1", "lab": [40, 4, 5]}]}
    path.write_text(json.dumps({"reference_target": target}), encoding="utf-8")
    result = manifest_reference(path, "classic")
    assert set(result.labs) == {"sample-001", "sample-024"}
    with pytest.raises(ValueError, match="no corresponde"):
        manifest_reference(path, "gs")
    target["patches"].append({"patch_id": "A01", "lab": [40, 4, 5]})
    path.write_text(json.dumps({"reference_target": target}), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicados"):
        manifest_reference(path, "classic")


def test_cgats_requires_declared_conditions_and_maps_named_patches(tmp_path):
    path = tmp_path / "reference.txt"
    path.write_text('CGATS.17\nILLUMINATION_NAME "D50"\nOBSERVER_ANGLE "2"\n'
                    'NUMBER_OF_FIELDS 5\nNUMBER_OF_SETS 1\nBEGIN_DATA_FORMAT\n'
                    'SAMPLE_ID SAMPLE_NAME LAB_L LAB_A LAB_B\nEND_DATA_FORMAT\n'
                    'BEGIN_DATA\n1 A1 50 2 -3\nEND_DATA\n', encoding="utf-8")
    ref = cgats_reference(read_cgats(path), "classic")
    np.testing.assert_array_equal(ref.labs["sample-001"], [50, 2, -3])
    path.write_text(path.read_text().replace('"D50"', '"D65"'))
    with pytest.raises(ValueError, match="D50"):
        cgats_reference(read_cgats(path), "classic")


def _lab_to_xyz(lab: np.ndarray, white: np.ndarray) -> np.ndarray:
    fy = (lab[0] + 16.0) / 116.0
    fx = fy + lab[1] / 500.0
    fz = fy - lab[2] / 200.0
    delta = 6.0 / 29.0
    f_inv = np.where(np.array([fx, fy, fz]) > delta, np.array([fx, fy, fz]) ** 3, 3.0 * delta**2 * (np.array([fx, fy, fz]) - 4.0 / 29.0))
    return f_inv * white


def test_ciede2000_known_sharma_pair():
    white = np.array([0.9642, 1, 0.8249])
    lab1 = np.array([50, 2.6772, -79.7751])
    lab2 = np.array([50, 0, -82.7485])
    xyz = _lab_to_xyz(lab1, white)
    assert delta_e_for_xyz(xyz, lab2, white) == pytest.approx(2.0425, abs=5e-5)


def test_numeric_ids_require_explicit_mapping(tmp_path):
    path = tmp_path / "gray.txt"
    path.write_text('CGATS.17\nILLUMINATION_NAME "D50"\nOBSERVER_ANGLE "2"\n'
                    'NUMBER_OF_FIELDS 4\nNUMBER_OF_SETS 1\nBEGIN_DATA_FORMAT\n'
                    'SAMPLE_ID LAB_L LAB_A LAB_B\nEND_DATA_FORMAT\n'
                    'BEGIN_DATA\n1 50 2 -3\nEND_DATA\n', encoding="utf-8")
    table = read_cgats(path)
    with pytest.raises(ValueError, match="identificadores"):
        cgats_reference(table, "gs")
    assert "sample-001" in cgats_reference(table, "gs", numeric_sample_ids=True).labs
