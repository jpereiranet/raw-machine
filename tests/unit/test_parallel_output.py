"""Row-block output stages must give exactly the single-pass NumPy result."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import tifffile

from scientific_raw.color.evaluator import evaluate_camera_rgb_to_xyz_d50
from scientific_raw.color.transforms import (
    apply_working_trc,
    xyz_d50_to_working_matrix,
    xyz_d50_to_working_rgb,
)
from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.metadata import Geometry, SignalDescriptor
from scientific_raw.execution.parallel import BLOCK_ROWS, negative_mask
from scientific_raw.export.tiff import export_scientific_tiff

_DATA = (
    np.random.default_rng(8).random((3 * BLOCK_ROWS + 7, 53, 3)).astype(np.float32) * 1.3 - 0.15
)


@pytest.mark.parametrize("dtype", ["float32", "float64"])
def test_colour_transforms_by_blocks_are_exact(dtype: str) -> None:
    matrix = xyz_d50_to_working_matrix("srgb")
    linear = _DATA.astype(np.float64) @ matrix.T
    np.testing.assert_array_equal(
        xyz_d50_to_working_rgb(_DATA, color_space="srgb", apply_trc=True, dtype=dtype),
        apply_working_trc(linear, "srgb").astype(dtype),
    )
    np.testing.assert_array_equal(
        evaluate_camera_rgb_to_xyz_d50(_DATA, matrix, dtype=dtype), linear.astype(dtype)
    )
    np.testing.assert_array_equal(negative_mask(_DATA), (_DATA < 0.0).any(axis=-1))


def test_uint16_tiff_by_blocks_is_exact(tmp_path: Path) -> None:
    height, width = _DATA.shape[:2]
    descriptor = SignalDescriptor(
        domain=Domain.XYZ_D50,
        layout=Layout.XYZ,
        channels=("X", "Y", "Z"),
        unit="relative",
        encoding="linear",
        white_balance_state=WhiteBalanceState.D50_ADAPTED,
        coordinate_system=CoordinateSystem.RECONSTRUCTED,
        geometry=Geometry(visible_size=(width, height)),
        dtype="float32",
    )
    meta = export_scientific_tiff(
        ImageBuffer(data=_DATA, descriptor=descriptor), tmp_path / "a.tif", encoding="uint16"
    )
    scaled = _DATA.astype(np.float64) * 65535.0
    np.testing.assert_array_equal(
        tifffile.imread(tmp_path / "a.tif"),
        np.clip(np.rint(scaled), 0, 65535).astype(np.uint16),
    )
    assert meta["clipped_low_fraction"] == np.count_nonzero(scaled < 0) / _DATA.size
    assert meta["clipped_high_fraction"] == np.count_nonzero(scaled > 65535) / _DATA.size
