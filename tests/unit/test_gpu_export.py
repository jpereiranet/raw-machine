"""GPU export kernels: the maths with NumPy/SciPy always, with CuPy when available."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from scipy import ndimage

from scientific_raw.batch.schemas import BatchExecutionSpec
from scientific_raw.color.transforms import apply_working_trc, xyz_d50_to_working_matrix
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.execution import gpu_kernels
from scientific_raw.execution.backend import gpu_status
from scientific_raw.reconstruction.demosaicing.algorithms.bilinear import demosaic_bilinear
from scientific_raw.reconstruction.demosaicing.algorithms.malvar2004 import demosaic_malvar2004
from scientific_raw.workflows.pipeline import develop_raw_service, require_export_backend

_PATTERNS = [
    (("R", "G1"), ("G2", "B")),
    (("B", "G1"), ("G2", "R")),
    (("G1", "R"), ("B", "G2")),
    (("G1", "B"), ("R", "G2")),
]
_CPU = {
    "reconstruction.bilinear": demosaic_bilinear,
    "reconstruction.malvar2004": demosaic_malvar2004,
}


@pytest.mark.parametrize("pattern", _PATTERNS)
@pytest.mark.parametrize("operator_id", gpu_kernels.GPU_DEMOSAICING)
def test_block_demosaic_matches_cpu_reference(operator_id: str, pattern: tuple) -> None:
    cfa = np.random.default_rng(2).random((70, 94)).astype(np.float32) * 1.2 - 0.05
    got = gpu_kernels._demosaic(
        np, ndimage, np.asarray, operator_id, cfa, pattern, tile=(32, 48)
    )
    expected = _CPU[operator_id](cfa, pattern, dtype="float32")
    np.testing.assert_allclose(got, expected, rtol=2e-6, atol=2e-6)


@pytest.mark.parametrize("color_space", [None, "srgb", "adobe_rgb", "prophoto"])
def test_pixel_transform_matches_cpu_reference(color_space: str | None) -> None:
    rgb = np.random.default_rng(3).random((41, 17, 3)).astype(np.float32) * 1.4 - 0.2
    matrix = xyz_d50_to_working_matrix(color_space or "srgb")
    expected = rgb.astype(np.float64) @ matrix.T
    if color_space:
        expected = apply_working_trc(expected, color_space)
    got = gpu_kernels._pixelwise(np, np.asarray, rgb, matrix, color_space, rows=16)
    np.testing.assert_allclose(got, expected, rtol=2e-6, atol=2e-6)


def test_export_engine_is_checked_before_any_work() -> None:
    require_export_backend("cpu", "float64")
    with pytest.raises(ScientificRawError, match="float32"):
        require_export_backend("gpu", "float64")
    with pytest.raises(ScientificRawError, match="Unknown backend"):
        require_export_backend("tpu", "float32")
    with pytest.raises(ScientificRawError, match="float32"):
        develop_raw_service(Path("missing.nef"), output_path=Path("x.tif"), backend="gpu")
    assert BatchExecutionSpec().backend == "cpu"


@pytest.mark.skipif(not gpu_status()["available"], reason="no CUDA GPU")
def test_device_kernels_match_cpu_reference() -> None:
    cfa = np.random.default_rng(5).random((1200, 2300)).astype(np.float32)
    for operator_id, reference in _CPU.items():
        np.testing.assert_allclose(
            gpu_kernels.demosaic(operator_id, cfa, _PATTERNS[0]),
            reference(cfa, _PATTERNS[0], dtype="float32"),
            rtol=2e-6,
            atol=2e-6,
        )
    rgb = np.random.default_rng(6).random((1100, 30, 3)).astype(np.float32)
    matrix = xyz_d50_to_working_matrix("srgb")
    np.testing.assert_allclose(
        gpu_kernels.transform_pixels(rgb, matrix, trc="srgb"),
        apply_working_trc(rgb.astype(np.float64) @ matrix.T, "srgb"),
        rtol=2e-6,
        atol=2e-6,
    )
