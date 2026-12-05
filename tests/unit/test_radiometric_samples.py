import numpy as np
import pytest

from scientific_raw.measurement.radiometric_samples import normalized_patch
from scientific_raw.measurement.regions import Region


def test_normalization_separate_planes_and_equal_green_weight():
    pattern = (("R", "G1"), ("G2", "B"))
    data = np.tile([[30., 50.], [70., 90.]], (3, 3))
    black = {"R": 10., "G1": 10., "G2": 10., "B": 10.}
    white = {"R": 110., "G1": 110., "G2": 210., "B": 210.}
    result = normalized_patch(data, pattern, Region(0, 0, 6, 6), np.ones((6, 6), bool), black, white, already_linear=True)
    np.testing.assert_allclose(result["camera_rgb"], [.2, .35, .4])


def test_unknown_linearization_and_saturation_are_rejected():
    pattern = (("R", "G1"), ("G2", "B"))
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.)
    white = dict.fromkeys(("R", "G1", "G2", "B"), 10.)
    data = np.ones((4, 4))
    with pytest.raises(ValueError, match="linealización"):
        normalized_patch(data, pattern, Region(0, 0, 4, 4), np.ones((4, 4), bool), black, white, already_linear=False)
    data[0, 0] = 10
    with pytest.raises(ValueError, match="saturado"):
        normalized_patch(data, pattern, Region(0, 0, 4, 4), np.ones((4, 4), bool), black, white, already_linear=True)


def test_chart_wb_from_raw_samples_and_reference_chromaticities():
    from types import SimpleNamespace
    from scientific_raw.color import D50_WHITE_XYZ, compute_camera_to_xyz_d50_matrix, evaluate_camera_rgb_to_xyz_d50
    from scientific_raw.color.profile import ProfileDefinition
    from scientific_raw.measurement.reference_color import LabReference, xyz_to_lab
    from scientific_raw.measurement.wb_chart import estimate_chart_wb
    profile = ProfileDefinition(color_matrix_1=((1., 0., 0.), (0., 1., 0.), (0., 0., 1.)),
                                forward_matrix_1=((D50_WHITE_XYZ[0], 0., 0.), (0., 1., 0.), (0., 0., D50_WHITE_XYZ[2])),
                                effective_camera_neutral=(1., 1., 1.))
    samples = np.array([[.2, .3, .25], [.4, .45, .5], [.6, .7, .55]])
    raw = np.zeros((4, 12))
    patches = []
    for i, (r, g, b) in enumerate(samples):
        raw[0::2, 4*i:4*i+4:2] = r * 1000
        raw[0::2, 4*i+1:4*i+4:2] = g * 1000
        raw[1::2, 4*i:4*i+4:2] = g * 1000
        raw[1::2, 4*i+1:4*i+4:2] = b * 1000
        patches.append(SimpleNamespace(patch_id=f"sample-{i+1:03}", raw=Region(4*i, 0, 4*i+4, 4), raw_selection=np.ones((4, 4), bool)))
    expected = [.8, 1., 1.2]
    xyz = evaluate_camera_rgb_to_xyz_d50(samples, compute_camera_to_xyz_d50_matrix(profile, camera_neutral=expected))
    ref = LabReference({p.patch_id: xyz_to_lab(x, D50_WHITE_XYZ) for p, x in zip(patches, xyz)}, D50_WHITE_XYZ, "synthetic")
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.)
    white = dict.fromkeys(black, 1000.)
    result, used, rejected = estimate_chart_wb(raw, (("R", "G1"), ("G2", "B")), patches,
        tuple(p.patch_id for p in patches), ref, profile, [1, 1, 1], black, white, already_linear=True,
        lower_ratios=(.2, .2), upper_ratios=(3, 3))
    np.testing.assert_allclose(result.neutral, expected, atol=1e-6)
    assert len(used) == 3 and not rejected
    saturation = np.zeros_like(raw, dtype=bool)
    saturation[0, 0] = True
    result, used, rejected = estimate_chart_wb(raw, (("R", "G1"), ("G2", "B")), patches,
        tuple(p.patch_id for p in patches), ref, profile, [1, 1, 1], black, white, already_linear=True,
        lower_ratios=(.2, .2), upper_ratios=(3, 3), saturated_mask=saturation)
    assert len(used) == 2 and "sample-001" in rejected
