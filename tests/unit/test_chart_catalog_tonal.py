import json

import numpy as np
import pytest

from scientific_raw.measurement.catalog import Chart, load_catalog, neutral_patch_ids
from scientific_raw.measurement.cgats import read_cgats
from scientific_raw.measurement.tonal import fit_exposure, fit_perceptual_exposure
from scientific_raw.measurement.white_balance import fit_neutral, fit_profile_neutral


def test_catalog_filters_and_rejects_duplicate_ids(tmp_path):
    path = tmp_path / "catalog.json"
    document = {
        "version": 2,
        "cards": [
            {"id": "classic", "label": "Classic", "revision": 1, "eligible_analyses": ["delta_e"]},
            {"id": "gs", "label": "GS", "revision": 1, "eligible_analyses": ["oecf", "snr"]},
            {"id": "mtf", "label": "MTF", "revision": 1, "eligible_analyses": ["mtf_sfr"]},
        ],
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    assert [card.id for card in load_catalog(path).charts] == ["classic", "gs"]
    document["cards"].append(document["cards"][0])
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        load_catalog(path)


def test_gray_only_card_has_explicit_all_patches_fallback():
    ids = ("001", "002")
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
    path.write_text(
        "CGATS.17\nNUMBER_OF_FIELDS 3\nNUMBER_OF_SETS 1\nBEGIN_DATA_FORMAT\n"
        "SAMPLE_ID LAB_A LAB_B\nEND_DATA_FORMAT\nBEGIN_DATA\n"
        '"neutral one" -0.5 1.2\nEND_DATA\n',
        encoding="utf-8",
    )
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
    result = fit_neutral(
        rgb, target, np.ones(3), [1, 1, 1], evaluator, lower_ratios=(0.1, 0.1), upper_ratios=(4, 4)
    )
    np.testing.assert_allclose(result.neutral, [2, 1, 0.5], atol=1e-6)
    np.testing.assert_allclose(result.residual_ab, 0, atol=1e-6)
    assert result.application_policy == "diagnostic_only"


def test_neutral_fit_uses_shared_profile_evaluator():
    from scientific_raw.color import (
        D50_WHITE_XYZ,
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.color.profile import ProfileDefinition
    from scientific_raw.measurement.reference_color import xyz_to_lab

    profile = ProfileDefinition(
        color_matrix_1=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        forward_matrix_1=(
            (D50_WHITE_XYZ[0], 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, D50_WHITE_XYZ[2]),
        ),
        effective_camera_neutral=(1.0, 1.0, 1.0),
    )
    rgb = np.array([[0.2, 0.3, 0.25], [0.4, 0.45, 0.5], [0.6, 0.7, 0.55]])
    expected = np.array([0.8, 1.0, 1.2])
    matrix = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected)
    xyz = evaluate_camera_rgb_to_xyz_d50(rgb, matrix)
    target_ab = np.array([xyz_to_lab(v, D50_WHITE_XYZ)[1:] for v in xyz])
    result = fit_profile_neutral(
        rgb,
        target_ab,
        np.ones(3),
        [1, 1, 1],
        profile,
        D50_WHITE_XYZ,
        lower_ratios=(0.2, 0.2),
        upper_ratios=(3, 3),
    )
    np.testing.assert_allclose(result.neutral, expected, atol=1e-6)
    assert result.application_policy == "diagnostic_only"


def test_perceptual_exposure_fit_recovers_uniform_gain_and_resists_highlight_outlier():
    ref_y = np.array([0.034, 0.095, 0.193, 0.372, 0.595, 0.898], dtype=np.float64)
    ev_shift = -0.07
    uniform_meas = ref_y * (2.0**ev_shift)
    exact = fit_perceptual_exposure(uniform_meas, ref_y)
    assert exact.gain == pytest.approx(2.0 ** (-ev_shift), rel=1e-9)
    assert exact.rmse_after == pytest.approx(0.0, abs=1e-9)
    assert exact.application_policy == "diagnostic_only"

    # With a +10% highlight outlier on the brightest patch and -0.04 EV overall,
    # linear Y OLS pulls gain < 1.0 (wrong direction), while CIE L* soft_l1 stays near 2^0.04.
    perturbed = ref_y * (2.0**-0.04)
    perturbed[-1] *= 1.10
    ols = fit_exposure(perturbed, ref_y, np.ones_like(ref_y))
    perceptual = fit_perceptual_exposure(perturbed, ref_y)
    assert ols.gain < 1.0
    assert perceptual.gain > 1.02
    assert perceptual.gain == pytest.approx(2.0**0.04, abs=0.015)

    with pytest.raises(ValueError):
        fit_perceptual_exposure([0.0, 0.0], [0.2, 0.5])
    with pytest.raises(ValueError):
        fit_perceptual_exposure([0.2, np.nan], [0.2, 0.5])
    with pytest.raises(ValueError):
        fit_perceptual_exposure([0.2, 0.5], [0.2, 0.5], f_scale=0.0)


def test_estimate_chart_tone_resists_white_patch_bias():
    from scientific_raw.color import D50_WHITE_XYZ
    from scientific_raw.color.profile import ProfileDefinition
    from scientific_raw.measurement.chart_geometry import PatchRegion
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
    from scientific_raw.measurement.regions import Region
    from scientific_raw.measurement.tone_chart import estimate_chart_tone

    profile = ProfileDefinition(
        color_matrix_1=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        forward_matrix_1=(
            (D50_WHITE_XYZ[0], 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, D50_WHITE_XYZ[2]),
        ),
        effective_camera_neutral=(1.0, 1.0, 1.0),
    )
    seq = ("024", "023", "022", "021", "020", "019")
    ref_ys = [0.034, 0.095, 0.193, 0.372, 0.595, 0.898]
    labs = {
        pid: xyz_to_lab(D50_WHITE_XYZ * y, D50_WHITE_XYZ)
        for pid, y in zip(seq, ref_ys, strict=True)
    }
    reference = LabReference(labs, D50_WHITE_XYZ.copy(), "synthetic grays")

    cfa = np.zeros((4, 24), dtype=np.float64)
    patches = []
    for idx, (pid, ref_y) in enumerate(zip(seq, ref_ys, strict=True)):
        val = ref_y * (2.0**-0.05) * (1.10 if pid == "019" else 1.0)
        c0, c1 = idx * 4, (idx + 1) * 4
        cfa[:, c0:c1] = val
        patches.append(
            PatchRegion(
                patch_id=pid,
                preview=Region(c0 // 2, 0, c1 // 2, 2),
                raw=Region(c0, 0, c1, 4),
                raw_selection=np.ones((4, 4), dtype=bool),
            )
        )

    fit, curve, _, used, rejected, _ = estimate_chart_tone(
        cfa,
        (("R", "G1"), ("G2", "B")),
        tuple(patches),
        seq,
        reference,
        profile,
        (1.0, 1.0, 1.0),
        {"R": 0.0, "G1": 0.0, "G2": 0.0, "B": 0.0},
        {"R": 1.0, "G1": 1.0, "G2": 1.0, "B": 1.0},
        already_linear=True,
    )
    assert len(used) == 6
    assert rejected == {}
    assert curve is not None
    assert fit.gain > 1.025
    assert fit.gain == pytest.approx(2.0**0.05, abs=0.015)
