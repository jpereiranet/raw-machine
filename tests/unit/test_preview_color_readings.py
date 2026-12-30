import numpy as np
import pytest

from scientific_raw.color import D50_WHITE_XYZ, xyz_d50_to_working_rgb
from scientific_raw.measurement.chart_geometry import rotated_chart_regions
from scientific_raw.measurement.color_readings import preview_patch_color


@pytest.mark.parametrize("space", ["srgb", "adobe_rgb", "prophoto"])
def test_preview_white_is_neutral_lab_for_all_working_spaces(space):
    patch = rotated_chart_regions(
        {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0},
        ((0, 0), (10, 0), (0, 10)),
        (10, 10),
    )[0]
    srgb = xyz_d50_to_working_rgb(D50_WHITE_XYZ, color_space="srgb")
    preview = np.broadcast_to(srgb, (10, 10, 3)).copy()
    result = preview_patch_color(preview, patch, calibrated_rgb=True, color_space=space)
    np.testing.assert_allclose(result["lab"], [100, 0, 0], atol=1e-10)
    np.testing.assert_allclose(
        result["rgb"], xyz_d50_to_working_rgb(D50_WHITE_XYZ, color_space=space), atol=1e-10
    )


def test_invalid_cfa_cell_and_unprofiled_preview():
    patch = rotated_chart_regions(
        {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0},
        ((0, 0), (10, 0), (0, 10)),
        (10, 10),
    )[0]
    preview = np.ones((10, 10, 3))
    invalid = np.zeros((20, 20), dtype=bool)
    valid_xy = np.argwhere(patch.raw_selection)[0]
    invalid[patch.raw.y0 + valid_xy[0], patch.raw.x0 + valid_xy[1]] = True
    result = preview_patch_color(
        preview, patch, calibrated_rgb=False, color_space="adobe_rgb", invalid_mask=invalid
    )
    assert result["count"] == int(patch.raw_selection.sum()) // 4 - 1
    assert result["lab"] is None
    assert result["domain"] == "camera_rgb_preview"


def test_non_neutral_xyz_round_trip_preserves_working_rgb():
    patch = rotated_chart_regions(
        {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0},
        ((0, 0), (10, 0), (0, 10)),
        (10, 10),
    )[0]
    xyz = np.array([0.3, 0.4, 0.2])
    srgb = xyz_d50_to_working_rgb(xyz, color_space="srgb")
    preview = np.broadcast_to(srgb, (10, 10, 3)).copy()
    result = preview_patch_color(preview, patch, calibrated_rgb=True, color_space="adobe_rgb")
    np.testing.assert_allclose(
        result["rgb"], xyz_d50_to_working_rgb(xyz, color_space="adobe_rgb"), atol=1e-12
    )
