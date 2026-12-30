import numpy as np
import pytest

from scientific_raw.measurement.chart_geometry import rotated_chart_regions
from scientific_raw.measurement.reconstruction_comparison import (
    compare_patch_from_cfa,
    compare_patch_reconstructions,
)
from scientific_raw.reconstruction.demosaicing.algorithms.bilinear import demosaic_bilinear
from scientific_raw.reconstruction.demosaicing.algorithms.malvar2004 import demosaic_malvar2004
from scientific_raw.reconstruction.demosaicing.algorithms.menon2007 import demosaic_menon2007
from scientific_raw.reconstruction.demosaicing.algorithms.superpixel import demosaic_superpixel
from scientific_raw.reconstruction.demosaicing.patterns import BAYER_PATTERNS, remosaic_rgb_to_bayer


@pytest.mark.parametrize("pattern", list(BAYER_PATTERNS.values()))
@pytest.mark.parametrize("algorithm", [demosaic_bilinear, demosaic_malvar2004])
def test_rotated_patch_comparison_on_constant_field(pattern, algorithm):
    rgb = np.broadcast_to(np.array([0.2, 0.4, 0.7]), (100, 100, 3)).copy()
    cfa = remosaic_rgb_to_bayer(rgb, pattern)
    preview, _ = demosaic_superpixel(cfa, pattern)
    final = algorithm(cfa, pattern)
    patch = rotated_chart_regions(
        {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0.1},
        ((20, 10), (40, 30), (10, 20)),
        (50, 50),
    )[0]
    result = compare_patch_reconstructions(preview, final, patch)
    np.testing.assert_allclose(result["difference"], 0, atol=1e-14)
    assert result["count_cells"] == int(patch.raw_selection.sum()) // 4
    assert result["status"] == "measured_not_validated"


def test_invalid_or_masked_cells_are_not_counted():
    patch = rotated_chart_regions(
        {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0.1},
        ((5, 5), (20, 5), (5, 20)),
        (25, 25),
    )[0]
    mask = np.zeros((50, 50), dtype=bool)
    y, x = np.argwhere(patch.raw_selection)[0]
    mask[y + patch.raw.y0, x + patch.raw.x0] = True
    result = compare_patch_reconstructions(
        np.ones((25, 25, 3)), np.ones((50, 50, 3)), patch, invalid_raw=mask
    )
    assert result["count_cells"] == int(patch.raw_selection.sum()) // 4 - 1


def test_edge_can_produce_nonzero_reconstruction_difference():
    rgb = np.zeros((60, 60, 3))
    rgb[:, :30] = [0.9, 0.2, 0.1]
    rgb[:, 30:] = [0.1, 0.7, 0.8]
    pattern = BAYER_PATTERNS["RGGB"]
    cfa = remosaic_rgb_to_bayer(rgb, pattern)
    preview, _ = demosaic_superpixel(cfa, pattern)
    patch = rotated_chart_regions(
        {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0},
        ((5, 5), (25, 5), (5, 25)),
        (30, 30),
    )[0]
    result = compare_patch_reconstructions(preview, demosaic_bilinear(cfa, pattern), patch)
    assert np.max(np.abs(result["difference"])) > 1e-5


def test_superpixel_final_uses_same_cell_support():
    data = np.random.default_rng(42).uniform(10, 90, size=(49, 51))
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.0)
    white = dict.fromkeys(black, 100.0)
    patch = rotated_chart_regions(
        {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0.1},
        ((8, 8), (20, 12), (5, 20)),
        (24, 25),
    )[0]
    result = compare_patch_from_cfa(
        data, BAYER_PATTERNS["RGGB"], patch, black, white, "superpixel", already_linear=True
    )
    np.testing.assert_array_equal(result["difference"], [0, 0, 0])


@pytest.mark.parametrize("pattern", list(BAYER_PATTERNS.values()))
@pytest.mark.parametrize(
    "name,algorithm", [("bilinear", demosaic_bilinear), ("malvar2004", demosaic_malvar2004)]
)
@pytest.mark.parametrize("corners", [((0, 0), (12, 0), (0, 12)), ((8, 8), (20, 12), (5, 20))])
def test_local_tile_matches_full_frame_reconstruction(pattern, name, algorithm, corners):
    rng = np.random.default_rng(42)
    data = rng.uniform(10, 90, size=(49, 51))
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.0)
    white = dict.fromkeys(black, 100.0)
    patch = rotated_chart_regions(
        {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0.1}, corners, (24, 25)
    )[0]
    preview, _ = demosaic_superpixel(data / 100, pattern)
    expected = compare_patch_reconstructions(preview, algorithm(data / 100, pattern), patch)
    actual = compare_patch_from_cfa(data, pattern, patch, black, white, name, already_linear=True)
    np.testing.assert_allclose(actual["difference"], expected["difference"], atol=1e-14)


@pytest.mark.parametrize("pattern", list(BAYER_PATTERNS.values()))
@pytest.mark.parametrize("refining", [False, True])
@pytest.mark.parametrize("corners", [((0, 0), (12, 0), (0, 12)), ((30, 30), (50, 35), (25, 50))])
def test_local_menon_matches_full_frame(pattern, refining, corners):
    data = np.random.default_rng(42).uniform(10, 90, size=(149, 171))
    black = dict.fromkeys(("R", "G1", "G2", "B"), 0.0)
    white = dict.fromkeys(black, 100.0)
    patch = rotated_chart_regions(
        {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0.1}, corners, (74, 85)
    )[0]
    preview, _ = demosaic_superpixel(data / 100, pattern)
    expected = compare_patch_reconstructions(
        preview, demosaic_menon2007(data / 100, pattern, refining=refining), patch
    )
    actual = compare_patch_from_cfa(
        data, pattern, patch, black, white, "menon2007", already_linear=True, refining=refining
    )
    np.testing.assert_allclose(actual["difference"], expected["difference"], atol=1e-14)
