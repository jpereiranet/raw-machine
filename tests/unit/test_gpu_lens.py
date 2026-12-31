"""Lens correction on the GPU against the CPU reference."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("optics_core")

from optics_core import manual_plan  # noqa: E402
from optics_core.model import FisheyeMap, Frame  # noqa: E402

from scientific_raw.execution.backend import gpu_status, load_cupy  # noqa: E402
from scientific_raw.optics.lens_operator import correct_lens  # noqa: E402

pytestmark = pytest.mark.skipif(not gpu_status()["available"], reason="no CUDA GPU")

_TERMS = {"k1": -0.05, "k2": 0.012, "v1": -0.3}


@pytest.mark.parametrize("order", [1, 3])
@pytest.mark.parametrize("dtype", ["float32", "float64"])
@pytest.mark.parametrize(
    "components", [("distortion",), ("vignetting",), ("distortion", "vignetting")]
)
def test_gpu_lens_matches_cpu(components: tuple, dtype: str, order: int) -> None:
    data = np.random.default_rng(4).random((600, 420, 3)).astype(dtype)  # several row blocks
    plan = manual_plan(_TERMS, components)
    cpu = correct_lens(data, plan, order=order)
    gpu = correct_lens(data, plan, order=order, device="gpu")
    assert gpu[0].dtype == data.dtype
    np.testing.assert_allclose(gpu[0], cpu[0], rtol=0, atol=1e-12 if dtype == "float64" else 2e-6)
    np.testing.assert_array_equal(gpu[1], cpu[1])
    for got, expected in zip(gpu[2:], cpu[2:], strict=True):
        if expected is None:
            assert got is None
        else:
            np.testing.assert_allclose(got, expected, rtol=0, atol=1e-3)


def test_fisheye_model_accepts_gpu_coordinates() -> None:
    cp = load_cupy()
    y, x = np.mgrid[0:100, 0:140] + 0.5
    x[0, 0], y[0, 0] = 70.0, 50.0  # the centre, where the radius is zero
    fish = FisheyeMap(Frame(90.0, 90.0, 70.0, 50.0), 0.03, -0.01)
    for got, expected in zip(fish(cp.asarray(x), cp.asarray(y)), fish(x, y), strict=True):
        np.testing.assert_allclose(cp.asnumpy(got), expected, rtol=0, atol=1e-9)
