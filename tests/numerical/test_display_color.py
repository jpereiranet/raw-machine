"""Display transforms preserve the existing working-space conversions."""

import numpy as np
import pytest

from scientific_raw.color import xyz_d50_to_working_rgb
from scientific_raw.gui.display_color import working_rgb_to_display_srgb


@pytest.mark.parametrize("space", ["srgb", "adobe_rgb", "prophoto"])
def test_working_rgb_display_matches_srgb_conversion(space: str) -> None:
    xyz = np.array([[0.18, 0.20, 0.15], [0.30, 0.32, 0.25]], dtype=np.float64)
    source = xyz_d50_to_working_rgb(xyz, color_space=space, apply_trc=True)
    expected = xyz_d50_to_working_rgb(xyz, color_space="srgb", apply_trc=True)
    np.testing.assert_allclose(working_rgb_to_display_srgb(source, space), expected, atol=1e-12)


def test_display_conversion_rejects_non_display_space() -> None:
    with pytest.raises(ValueError):
        working_rgb_to_display_srgb(np.zeros((1, 3)), "xyz_d50")
