"""DCP ProfileHueSatMap: the table that follows the matrix."""

import numpy as np
import pytest

from scientific_raw.color import (
    apply_profile_hue_sat_map,
    resolve_hue_sat_table,
    without_hue_sat_map,
)
from scientific_raw.color.hue_sat_map import (
    PROPHOTO_TO_XYZ_D50,
    apply_hue_sat_table,
    make_table,
)
from scientific_raw.color.profile import ProfileDefinition, is_identity_hue_sat_map
from scientific_raw.core.errors import ScientificRawError


def _table(hue_shift=0.0, sat=1.0, val=1.0, dims=(6, 4, 1), encoding=0):
    values = np.tile([hue_shift, sat, val], dims[0] * dims[1] * dims[2])
    return make_table(dims, values, encoding)


def _xyz(rgb):
    return np.asarray(rgb, dtype=np.float64) @ PROPHOTO_TO_XYZ_D50.T


def _profile(table):
    return ProfileDefinition(
        color_matrix_1=((1, 0, 0), (0, 1, 0), (0, 0, 1)),
        has_hue_sat_map=True, hue_sat_map_payload_present=True, hue_sat_map_1=table)


def test_neutral_table_keeps_out_of_range_samples():
    xyz = _xyz([[0.2, 0.5, 0.1], [2.9, 1.4, 0.5], [-0.1, 0.06, 0.29], [-0.01, -0.02, -0.01]])
    np.testing.assert_allclose(apply_hue_sat_table(xyz, _table()), xyz, atol=1e-12)


def test_hue_rotation_and_scales():
    red = _xyz([[0.5, 0.0, 0.0]])
    np.testing.assert_allclose(apply_hue_sat_table(red, _table(hue_shift=120.0)),
                               _xyz([[0.0, 0.5, 0.0]]), atol=1e-12)
    np.testing.assert_allclose(apply_hue_sat_table(red, _table(sat=0.0, val=0.5)),
                               _xyz([[0.25, 0.25, 0.25]]), atol=1e-12)


def test_reference_mode_clips_like_the_producer():
    bright = _xyz([[2.0, 2.0, 2.0]])
    np.testing.assert_allclose(apply_hue_sat_table(bright, _table(), clip_to_reference=True),
                               _xyz([[1.0, 1.0, 1.0]]), atol=1e-12)


def test_image_shape_dtype_and_srgb_value_axis():
    image = _xyz(np.random.default_rng(0).uniform(0.0, 1.2, (5, 7, 3))).astype(np.float32)
    out = apply_hue_sat_table(image, _table(dims=(6, 4, 3), encoding=1))
    assert out.shape == image.shape and out.dtype == np.float32
    np.testing.assert_allclose(out, image, atol=1e-6)


def test_the_user_can_switch_the_table_off():
    profile = _profile(_table(val=0.5))
    xyz = _xyz([[0.4, 0.4, 0.4]])
    np.testing.assert_allclose(apply_profile_hue_sat_map(xyz, profile), xyz * 0.5, atol=1e-12)
    off = without_hue_sat_map(profile)
    assert resolve_hue_sat_table(off) is None
    assert apply_profile_hue_sat_map(xyz, off) is xyz


@pytest.mark.parametrize(
    "dims,size,encoding", [((6, 4, 1), 9, 0), ((6, 1, 1), 18, 0), ((6, 4, 1), 72, 2)])
def test_malformed_tables_are_rejected(dims, size, encoding):
    with pytest.raises(ScientificRawError):
        make_table(dims, np.zeros(size), encoding)


def test_identity_detection_in_both_layouts():
    assert is_identity_hue_sat_map([[[[0.0, 1.0, 1.0], [-7e-14, 1.0, 1.0]]]])
    assert is_identity_hue_sat_map([0.0, 1.0, 1.0] * 96)
    for values in ([0.5, 1.0, 1.0], [0.0, 1.01, 1.0], [], None, [0.0, 1.0]):
        assert not is_identity_hue_sat_map(values)
