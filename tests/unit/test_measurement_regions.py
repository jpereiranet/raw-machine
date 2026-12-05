import numpy as np
import pytest

from scientific_raw.measurement import Region, compare_superpixel_to_full, measure_cfa


def test_cfa_phase_and_odd_origin():
    data = np.arange(30).reshape(5, 6)
    result = measure_cfa(data, (("R", "G1"), ("G2", "B")), Region(1, 1, 5, 5))
    assert result["R"]["mean"] == np.mean(data[2:5:2, 2:5:2])
    assert result["B"]["mean"] == np.mean(data[1:5:2, 1:5:2])


def test_comparison_uses_identical_valid_cell_support():
    preview = np.ones((2, 3, 3))
    final = np.ones((5, 7, 3)) * 2
    invalid = np.zeros((5, 7), bool)
    invalid[1, 1] = True
    result = compare_superpixel_to_full(preview, final, Region(0, 0, 3, 2), final_invalid=invalid)
    assert result["count_cells"] == 5
    np.testing.assert_array_equal(result["difference"], [1, 1, 1])
    assert result["raw_region"] == Region(0, 0, 6, 4)


def test_reject_inconsistent_geometry():
    with pytest.raises(ValueError):
        compare_superpixel_to_full(np.zeros((2, 2, 3)), np.zeros((6, 6, 3)), Region(0, 0, 1, 1))
