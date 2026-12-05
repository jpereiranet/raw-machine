import json

import numpy as np
import pytest

from scientific_raw.measurement.catalog import Chart, load_catalog, neutral_patch_ids
from scientific_raw.measurement.cgats import read_cgats
from scientific_raw.measurement.tonal import fit_exposure
from scientific_raw.measurement.white_balance import fit_neutral, fit_profile_neutral


def test_catalog_filters_and_rejects_duplicate_ids(tmp_path):
    path = tmp_path / "catalog.json"
    document = {"version": 2, "cards": [
        {"id": "classic", "label": "Classic", "revision": 1, "eligible_analyses": ["delta_e"]},
        {"id": "gs", "label": "GS", "revision": 1, "eligible_analyses": ["oecf", "snr"]},
        {"id": "mtf", "label": "MTF", "revision": 1, "eligible_analyses": ["mtf_sfr"]},
    ]}
    path.write_text(json.dumps(document), encoding="utf-8")
    assert [card.id for card in load_catalog(path).charts] == ["classic", "gs"]
    document["cards"].append(document["cards"][0])
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicado"):
        load_catalog(path)


def test_gray_only_card_has_explicit_all_patches_fallback():
    ids = ("sample-001", "sample-002")
    gray = Chart("gs", "GS", 1, ("oecf",), {})
    assert neutral_patch_ids(gray, ids) == ids
    assert neutral_patch_ids(Chart("other", "Other", 1, ("oecf",), {}), ids) == ()


def test_exposure_fit_is_diagnostic_and_handles_missing_signal():
    result = fit_exposure([0.1, 0.3, 0.7], [0.2, 0.6, 1.4], [1, 1, 1])
    assert result.gain == pytest.approx(2)
    assert result.rmse_after < result.rmse_before
    assert result.application_policy == "diagnostic_only"
    with pytest.raises(ValueError):
        fit_exposure([0, 0], [1, 2], [1, 1])
    with pytest.raises(ValueError):
        fit_exposure([1, np.nan], [1, 2], [1, 1])


def test_cgats_preserves_fields_and_checks_counts(tmp_path):
    path = tmp_path / "reference.txt"
    path.write_text('CGATS.17\nNUMBER_OF_FIELDS 3\nNUMBER_OF_SETS 1\nBEGIN_DATA_FORMAT\n'
                    'SAMPLE_ID LAB_A LAB_B\nEND_DATA_FORMAT\nBEGIN_DATA\n'
                    '"neutral one" -0.5 1.2\nEND_DATA\n', encoding="utf-8")
    table = read_cgats(path)
    assert table.rows[0] == {"SAMPLE_ID": "neutral one", "LAB_A": "-0.5", "LAB_B": "1.2"}
    path.write_text(path.read_text().replace("NUMBER_OF_SETS 1", "NUMBER_OF_SETS 2"))
    with pytest.raises(ValueError, match="Recuento"):
        read_cgats(path)


def test_neutral_fit_preserves_nonzero_reference_chroma_and_scale():
    rgb = np.array([[0.2, 0.4, 0.3], [0.4, 0.6, 0.5], [0.6, 0.7, 0.8]])
    def evaluator(values, neutral):
        return np.column_stack((values[:, 1], values[:, 0] / neutral[0], values[:, 2] / neutral[2]))
    target = evaluator(rgb, np.array([2.0, 1.0, 0.5]))[:, 1:]
    result = fit_neutral(rgb, target, np.ones(3), [1, 1, 1], evaluator,
                         lower_ratios=(0.1, 0.1), upper_ratios=(4, 4))
    np.testing.assert_allclose(result.neutral, [2, 1, 0.5], atol=1e-6)
    np.testing.assert_allclose(result.residual_ab, 0, atol=1e-6)
    assert result.application_policy == "diagnostic_only"


def test_neutral_fit_uses_shared_profile_evaluator():
    from scientific_raw.color import D50_WHITE_XYZ, compute_camera_to_xyz_d50_matrix, evaluate_camera_rgb_to_xyz_d50
    from scientific_raw.color.profile import ProfileDefinition
    from scientific_raw.measurement.reference_color import xyz_to_lab
    profile = ProfileDefinition(color_matrix_1=((1., 0., 0.), (0., 1., 0.), (0., 0., 1.)),
                                forward_matrix_1=((D50_WHITE_XYZ[0], 0., 0.), (0., 1., 0.), (0., 0., D50_WHITE_XYZ[2])),
                                effective_camera_neutral=(1., 1., 1.))
    rgb = np.array([[.2, .3, .25], [.4, .45, .5], [.6, .7, .55]])
    expected = np.array([.8, 1., 1.2])
    matrix = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected)
    xyz = evaluate_camera_rgb_to_xyz_d50(rgb, matrix)
    target_ab = np.array([xyz_to_lab(v, D50_WHITE_XYZ)[1:] for v in xyz])
    result = fit_profile_neutral(rgb, target_ab, np.ones(3), [1, 1, 1], profile, D50_WHITE_XYZ,
                                 lower_ratios=(.2, .2), upper_ratios=(3, 3))
    np.testing.assert_allclose(result.neutral, expected, atol=1e-6)
    assert result.application_policy == "diagnostic_only"
