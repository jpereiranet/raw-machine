import numpy as np
import pytest

from scientific_raw.measurement.radiometric_samples import normalized_patch
from scientific_raw.measurement.regions import Region


def test_normalization_separate_planes_and_equal_green_weight():
    pattern = (("R", "G1"), ("G2", "B"))
    data = np.tile([[30.0, 50.0], [70.0, 90.0]], (3, 3))
    black = {"R": 10.0, "G1": 10.0, "G2": 10.0, "B": 10.0}
    white = {"R": 110.0, "G1": 110.0, "G2": 210.0, "B": 210.0}
    result = normalized_patch(
        data, pattern, Region(0, 0, 6, 6), np.ones((6, 6), bool), black, white, already_linear=True
    )
    np.testing.assert_allclose(result["camera_rgb"], [0.2, 0.35, 0.4])


def test_unknown_linearization_and_saturation_are_rejected():
    pattern = (("R", "G1"), ("G2", "B"))
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.0)
    white = dict.fromkeys(("R", "G1", "G2", "B"), 10.0)
    data = np.ones((4, 4))
    with pytest.raises(ValueError, match="linearization"):
        normalized_patch(
            data,
            pattern,
            Region(0, 0, 4, 4),
            np.ones((4, 4), bool),
            black,
            white,
            already_linear=False,
        )
    data[0, 0] = 10
    with pytest.raises(ValueError, match="saturated"):
        normalized_patch(
            data,
            pattern,
            Region(0, 0, 4, 4),
            np.ones((4, 4), bool),
            black,
            white,
            already_linear=True,
        )


def test_chart_wb_from_raw_samples_and_reference_chromaticities():
    from types import SimpleNamespace

    from scientific_raw.color import (
        D50_WHITE_XYZ,
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.color.profile import ProfileDefinition
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
    from scientific_raw.measurement.wb_chart import estimate_chart_wb

    profile = ProfileDefinition(
        color_matrix_1=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        forward_matrix_1=(
            (D50_WHITE_XYZ[0], 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, D50_WHITE_XYZ[2]),
        ),
        effective_camera_neutral=(1.0, 1.0, 1.0),
    )
    samples = np.array([[0.2, 0.3, 0.25], [0.4, 0.45, 0.5], [0.6, 0.7, 0.55]])
    raw = np.zeros((4, 12))
    patches = []
    for i, (r, g, b) in enumerate(samples):
        raw[0::2, 4 * i : 4 * i + 4 : 2] = r * 1000
        raw[0::2, 4 * i + 1 : 4 * i + 4 : 2] = g * 1000
        raw[1::2, 4 * i : 4 * i + 4 : 2] = g * 1000
        raw[1::2, 4 * i + 1 : 4 * i + 4 : 2] = b * 1000
        patches.append(
            SimpleNamespace(
                patch_id=f"{i + 1:03}",
                raw=Region(4 * i, 0, 4 * i + 4, 4),
                raw_selection=np.ones((4, 4), bool),
            )
        )
    expected = [0.8, 1.0, 1.2]
    xyz = evaluate_camera_rgb_to_xyz_d50(
        samples, compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected)
    )
    ref = LabReference(
        {p.patch_id: xyz_to_lab(x, D50_WHITE_XYZ) for p, x in zip(patches, xyz, strict=True)},
        D50_WHITE_XYZ,
        "synthetic",
    )
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.0)
    white = dict.fromkeys(black, 1000.0)
    result, used, rejected = estimate_chart_wb(
        raw,
        (("R", "G1"), ("G2", "B")),
        patches,
        tuple(p.patch_id for p in patches),
        ref,
        profile,
        [1, 1, 1],
        black,
        white,
        already_linear=True,
        lower_ratios=(0.2, 0.2),
        upper_ratios=(3, 3),
    )
    np.testing.assert_allclose(result.neutral, expected, atol=1e-6)
    assert len(used) == 3 and not rejected
    saturation = np.zeros_like(raw, dtype=bool)
    saturation[0, 0] = True
    result, used, rejected = estimate_chart_wb(
        raw,
        (("R", "G1"), ("G2", "B")),
        patches,
        tuple(p.patch_id for p in patches),
        ref,
        profile,
        [1, 1, 1],
        black,
        white,
        already_linear=True,
        lower_ratios=(0.2, 0.2),
        upper_ratios=(3, 3),
        saturated_mask=saturation,
    )
    assert len(used) == 2 and "001" in rejected


def test_chart_wb_tapers_shadow_weights_for_noise_robustness():
    from types import SimpleNamespace

    from scientific_raw.color import (
        D50_WHITE_XYZ,
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.color.profile import ProfileDefinition
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
    from scientific_raw.measurement.wb_chart import estimate_chart_wb

    profile = ProfileDefinition(
        color_matrix_1=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        forward_matrix_1=(
            (D50_WHITE_XYZ[0], 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, D50_WHITE_XYZ[2]),
        ),
        effective_camera_neutral=(1.0, 1.0, 1.0),
    )
    # Patch 1 is a very dark shadow (Y~0.02), Patches 2..4 are mid/bright grays (Y>=0.20)
    clean = np.array(
        [[0.018, 0.020, 0.022], [0.18, 0.20, 0.22], [0.36, 0.40, 0.44], [0.54, 0.60, 0.66]]
    )
    expected = [0.9, 1.0, 1.1]
    xyz_ref = evaluate_camera_rgb_to_xyz_d50(
        clean, compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected)
    )
    raw = np.zeros((4, 16), dtype=np.float64)
    patches = []
    # Inject a slight black-level / read-noise bias only in the dark shadow patch
    noisy = clean.copy()
    noisy[0] += np.array([0.008, 0.0, -0.006])
    for i, (r, g, b) in enumerate(noisy):
        raw[0::2, 4 * i : 4 * i + 4 : 2] = r * 1000.0
        raw[0::2, 4 * i + 1 : 4 * i + 4 : 2] = g * 1000.0
        raw[1::2, 4 * i : 4 * i + 4 : 2] = g * 1000.0
        raw[1::2, 4 * i + 1 : 4 * i + 4 : 2] = b * 1000.0
        patches.append(
            SimpleNamespace(
                patch_id=f"{i + 1:03d}",
                raw=Region(4 * i, 0, 4 * i + 4, 4),
                raw_selection=np.ones((4, 4), dtype=bool),
            )
        )
    ref = LabReference(
        {p.patch_id: xyz_to_lab(x, D50_WHITE_XYZ) for p, x in zip(patches, xyz_ref, strict=True)},
        D50_WHITE_XYZ,
        "synthetic",
    )
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.0)
    white = dict.fromkeys(black, 1000.0)
    weighted, used, _ = estimate_chart_wb(
        raw,
        (("R", "G1"), ("G2", "B")),
        patches,
        tuple(p.patch_id for p in patches),
        ref,
        profile,
        [1.0, 1.0, 1.0],
        black,
        white,
        already_linear=True,
        lower_ratios=(0.2, 0.2),
        upper_ratios=(3.0, 3.0),
    )
    unweighted, _, _ = estimate_chart_wb(
        raw,
        (("R", "G1"), ("G2", "B")),
        patches,
        tuple(p.patch_id for p in patches),
        ref,
        profile,
        [1.0, 1.0, 1.0],
        black,
        white,
        already_linear=True,
        lower_ratios=(0.2, 0.2),
        upper_ratios=(3.0, 3.0),
        shadow_weight_floor=1.0,
    )
    assert len(used) == 4
    assert weighted.weights is not None
    assert weighted.weights[0] < weighted.weights[1] == pytest.approx(1.0)
    assert np.linalg.norm(np.array(weighted.neutral) - np.array(expected)) < np.linalg.norm(
        np.array(unweighted.neutral) - np.array(expected)
    )


def test_chart_tone_computes_float64_from_cfa_and_excludes_saturated_patches():
    from types import SimpleNamespace

    from scientific_raw.color import (
        D50_WHITE_XYZ,
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.color.profile import ProfileDefinition
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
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
    # 7 neutral levels; patch 7 will be marked saturated
    levels = np.array([0.05, 0.12, 0.22, 0.35, 0.50, 0.70, 0.95])
    samples = np.column_stack([levels, levels, levels])
    raw = np.zeros((4, 4 * len(levels)), dtype=np.float64)
    patches = []
    for i, (r, g, b) in enumerate(samples):
        raw[0::2, 4 * i : 4 * i + 4 : 2] = r * 1000.0
        raw[0::2, 4 * i + 1 : 4 * i + 4 : 2] = g * 1000.0
        raw[1::2, 4 * i : 4 * i + 4 : 2] = g * 1000.0
        raw[1::2, 4 * i + 1 : 4 * i + 4 : 2] = b * 1000.0
        patches.append(
            SimpleNamespace(
                patch_id=f"{i + 1:03d}",
                raw=Region(4 * i, 0, 4 * i + 4, 4),
                raw_selection=np.ones((4, 4), dtype=bool),
            )
        )
    matrix = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=(1.0, 1.0, 1.0))
    # Reference has 1.25x target gain vs raw response
    xyz_ref = evaluate_camera_rgb_to_xyz_d50(samples * 1.25, matrix)
    ref = LabReference(
        {p.patch_id: xyz_to_lab(x, D50_WHITE_XYZ) for p, x in zip(patches, xyz_ref, strict=True)},
        D50_WHITE_XYZ,
        "synthetic",
    )
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.0)
    white = dict.fromkeys(black, 1000.0)
    sat = np.zeros_like(raw, dtype=bool)
    sat[0, 4 * 6] = True  # Saturate only patch 7

    fit, curve, points, used, rejected, curve_err = estimate_chart_tone(
        raw,
        (("R", "G1"), ("G2", "B")),
        patches,
        tuple(p.patch_id for p in patches),
        ref,
        profile,
        (1.0, 1.0, 1.0),
        black,
        white,
        already_linear=True,
        saturated_mask=sat,
    )
    assert len(used) == 6
    assert "007" in rejected
    assert curve is not None
    assert curve_err is None
    assert fit.gain == pytest.approx(1.25, abs=1e-12)
    assert len(points) == 6

    # Saturate a second patch -> 5 left -> fit succeeds, curve is None with clear reason
    sat[0, 4 * 5] = True
    fit2, curve2, _, used2, rejected2, curve_err2 = estimate_chart_tone(
        raw,
        (("R", "G1"), ("G2", "B")),
        patches,
        tuple(p.patch_id for p in patches),
        ref,
        profile,
        (1.0, 1.0, 1.0),
        black,
        white,
        already_linear=True,
        saturated_mask=sat,
    )
    assert len(used2) == 5
    assert len(rejected2) == 2
    assert curve2 is None
    assert "6" in (curve_err2 or "")
    assert fit2.gain == pytest.approx(1.25, abs=1e-12)


def test_chart_wb_soft_l1_resists_outlier_and_predicts_global_delta_e():
    from types import SimpleNamespace

    from scientific_raw.color import (
        D50_WHITE_XYZ,
        compute_camera_to_xyz_d50_matrix,
        evaluate_camera_rgb_to_xyz_d50,
    )
    from scientific_raw.color.profile import ProfileDefinition
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
    from scientific_raw.measurement.wb_chart import estimate_chart_wb, predict_wb_delta_e_impact

    profile = ProfileDefinition(
        color_matrix_1=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        forward_matrix_1=(
            (D50_WHITE_XYZ[0], 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, D50_WHITE_XYZ[2]),
        ),
        effective_camera_neutral=(1.0, 1.0, 1.0),
    )
    clean = np.array(
        [[0.25, 0.25, 0.25], [0.40, 0.40, 0.40], [0.60, 0.60, 0.60], [0.80, 0.80, 0.80]]
    )
    expected = [0.85, 1.0, 1.15]
    xyz_ref = evaluate_camera_rgb_to_xyz_d50(
        clean, compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected)
    )
    # Inject a strong chromatic outlier on one patch (e.g. optical brightener / glare)
    noisy = clean.copy()
    noisy[2] = np.array([0.45, 0.60, 0.78])

    raw = np.zeros((4, 16), dtype=np.float64)
    patches = []
    for i, (r, g, b) in enumerate(noisy):
        raw[0::2, 4 * i : 4 * i + 4 : 2] = r * 1000.0
        raw[0::2, 4 * i + 1 : 4 * i + 4 : 2] = g * 1000.0
        raw[1::2, 4 * i : 4 * i + 4 : 2] = g * 1000.0
        raw[1::2, 4 * i + 1 : 4 * i + 4 : 2] = b * 1000.0
        patches.append(
            SimpleNamespace(
                patch_id=f"{i + 1:03d}",
                raw=Region(4 * i, 0, 4 * i + 4, 4),
                raw_selection=np.ones((4, 4), dtype=bool),
            )
        )
    ref = LabReference(
        {p.patch_id: xyz_to_lab(x, D50_WHITE_XYZ) for p, x in zip(patches, xyz_ref, strict=True)},
        D50_WHITE_XYZ,
        "synthetic",
    )
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.0)
    white = dict.fromkeys(black, 1000.0)
    robust, _, _ = estimate_chart_wb(
        raw,
        (("R", "G1"), ("G2", "B")),
        patches,
        tuple(p.patch_id for p in patches),
        ref,
        profile,
        [1.0, 1.0, 1.0],
        black,
        white,
        already_linear=True,
        lower_ratios=(0.2, 0.2),
        upper_ratios=(3.0, 3.0),
        loss="soft_l1",
        f_scale=1.0,
    )
    linear, _, _ = estimate_chart_wb(
        raw,
        (("R", "G1"), ("G2", "B")),
        patches,
        tuple(p.patch_id for p in patches),
        ref,
        profile,
        [1.0, 1.0, 1.0],
        black,
        white,
        already_linear=True,
        lower_ratios=(0.2, 0.2),
        upper_ratios=(3.0, 3.0),
        loss="linear",
    )
    assert np.linalg.norm(np.array(robust.neutral) - np.array(expected)) < np.linalg.norm(
        np.array(linear.neutral) - np.array(expected)
    )

    # Global ΔE00 prediction flags regression when candidate worsens clean chromatic patches
    clean_raw = np.zeros((4, 16), dtype=np.float64)
    for i, (r, g, b) in enumerate(clean):
        clean_raw[0::2, 4 * i : 4 * i + 4 : 2] = r * 1000.0
        clean_raw[0::2, 4 * i + 1 : 4 * i + 4 : 2] = g * 1000.0
        clean_raw[1::2, 4 * i : 4 * i + 4 : 2] = g * 1000.0
        clean_raw[1::2, 4 * i + 1 : 4 * i + 4 : 2] = b * 1000.0
    xyz_at_init = evaluate_camera_rgb_to_xyz_d50(
        clean, compute_camera_to_xyz_d50_matrix(profile, camera_neutral=(1.0, 1.0, 1.0))
    )
    init_ref = LabReference(
        {
            p.patch_id: xyz_to_lab(x, D50_WHITE_XYZ)
            for p, x in zip(patches, xyz_at_init, strict=True)
        },
        D50_WHITE_XYZ,
        "synthetic",
    )
    impact = predict_wb_delta_e_impact(
        clean_raw,
        (("R", "G1"), ("G2", "B")),
        patches,
        init_ref,
        profile,
        (1.0, 1.0, 1.0),
        (0.85, 1.0, 1.15),
        black,
        white,
        already_linear=True,
    )
    assert impact is not None
    assert impact["count"] == 4
    assert impact["mean_after"] > impact["mean_before"]
    assert impact["worsens_global"] is True
