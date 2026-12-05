import pytest
import numpy as np

from scientific_raw.measurement.chart_geometry import rectangular_grid_regions, rotated_chart_regions
from scientific_raw.measurement.regions import Region
from scientific_raw.measurement.regions import compare_superpixel_to_full
from scientific_raw.reconstruction.demosaicing.patterns import BAYER_PATTERNS, remosaic_rgb_to_bayer
from scientific_raw.reconstruction.demosaicing.algorithms.bilinear import demosaic_bilinear
from scientific_raw.reconstruction.demosaicing.algorithms.superpixel import demosaic_superpixel


def test_grid_uses_complete_superpixel_cells():
    patches = rectangular_grid_regions({"kind": "rectangular_grid", "columns": 2, "rows": 1, "inset": 0.1},
                                       (0, 0, 20, 10), (10, 20))
    assert patches[0].patch_id == "sample-001"
    assert patches[0].preview == Region(1, 1, 9, 9)
    assert patches[0].raw == Region(2, 2, 18, 18)
    assert patches[1].preview == Region(11, 1, 19, 9)


def test_grid_rejects_small_outside_and_unsupported():
    pattern = {"kind": "rectangular_grid", "columns": 6, "rows": 4, "inset": 0.08}
    with pytest.raises(ValueError):
        rectangular_grid_regions(pattern, (0, 0, 4, 4), (10, 10))
    with pytest.raises(ValueError):
        rectangular_grid_regions(pattern, (-1, 0, 10, 10), (10, 10))
    with pytest.raises(ValueError):
        rectangular_grid_regions({"kind": "affine_grid"}, (0, 0, 10, 10), (10, 10))


@pytest.mark.parametrize("pattern", list(BAYER_PATTERNS.values()))
def test_constant_fields_preview_and_final_cover_same_cells(pattern):
    rgb = np.broadcast_to(np.array([0.2, 0.4, 0.7]), (13, 17, 3)).copy()
    cfa = remosaic_rgb_to_bayer(rgb, pattern)
    preview, _ = demosaic_superpixel(cfa, pattern)
    final = demosaic_bilinear(cfa, pattern)
    result = compare_superpixel_to_full(preview, final, Region(1, 1, 7, 5))
    np.testing.assert_allclose(result["difference"], 0, atol=1e-14)


def test_rotated_patch_uses_mask_instead_of_bounding_rectangle():
    pattern = {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0.1}
    patch = rotated_chart_regions(pattern, ((20, 10), (40, 30), (10, 20)), (50, 50))[0]
    assert patch.raw_selection is not None
    assert 0 < patch.raw_selection.sum() < patch.raw_selection.size
    from scientific_raw.measurement.regions import measure_cfa
    result = measure_cfa(np.ones((100, 100)), BAYER_PATTERNS["RGGB"], patch.raw,
                         selection_mask=patch.raw_selection)
    counts = [result[c]["count_total"] for c in ("R", "G1", "G2", "B")]
    assert counts == [int(patch.raw_selection.sum()) // 4] * 4


@pytest.mark.parametrize("corners", [((10, 10), (110, 10), (10, 110)),
                                      ((60, 10), (110, 60), (10, 60))])
def test_sampling_area_is_inner_polygon_and_actual_raw_support(corners):
    pattern = {"kind": "rectangular_grid", "columns": 1, "rows": 1, "inset": 0.1}
    patch = rotated_chart_regions(pattern, corners, (120, 120))[0]
    outer = np.asarray(patch.polygon)
    inner = np.asarray(patch.sampling_polygon)
    np.testing.assert_allclose(inner.mean(axis=0), outer.mean(axis=0), atol=1e-12)
    np.testing.assert_allclose(inner - inner.mean(axis=0),
                               0.6 * (outer - outer.mean(axis=0)), atol=1e-12)
    assert patch.raw_selection is not None
    y, x = np.nonzero(patch.raw_selection)
    centers = np.column_stack(((x + patch.raw.x0 + 0.5) / 2,
                               (y + patch.raw.y0 + 0.5) / 2))
    vectors = np.column_stack((inner[1] - inner[0], inner[3] - inner[0]))
    uv = (centers - inner[0]) @ np.linalg.inv(vectors).T
    assert np.all((uv >= 0) & (uv <= 1))


def test_all_internal_catalog_patterns_have_valid_geometry():
    from importlib.resources import files
    from pathlib import Path
    from scientific_raw.measurement.catalog import load_catalog
    catalog = load_catalog(Path(str(files("scientific_raw.measurement").joinpath("card_catalog.json"))))
    assert len(catalog.charts) == 16
    for chart in catalog.charts:
        patches = rotated_chart_regions(chart.sample_pattern, ((300, 300), (2300, 300), (300, 2300)), (3000, 3000))
        assert patches
        assert len({patch.patch_id for patch in patches}) == len(patches)
