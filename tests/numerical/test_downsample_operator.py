"""Numerical and contract tests for transform.downsample operator (B1)."""

from __future__ import annotations

import numpy as np
import pytest

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import Geometry, ProcessingContext, SignalDescriptor
from scientific_raw.export.resample import DownsampleOperator, downsample_image
from scientific_raw.provenance import ProcessingRecipe, RecipeExecutor, RecipeStep
from scientific_raw.workflows import build_default_registry


def _xyz_buffer(data: np.ndarray, *, invalid: np.ndarray | None = None) -> ImageBuffer:
    h, w = data.shape[:2]
    return ImageBuffer(
        data=data,
        descriptor=SignalDescriptor(
            domain=Domain.XYZ_D50,
            layout=Layout.XYZ,
            channels=("X", "Y", "Z"),
            unit="dimensionless",
            encoding="linear",
            white_balance_state=WhiteBalanceState.D50_ADAPTED,
            coordinate_system=CoordinateSystem.RECONSTRUCTED,
            geometry=Geometry(visible_size=(w, h)),
            dtype=data.dtype.name,
        ),
        masks=MaskSet(invalid=invalid) if invalid is not None else None,
    )


@pytest.mark.parametrize("method", ["area", "bilinear", "lanczos3"])
def test_downsample_preserves_constant_signal_and_dtype(method: str) -> None:
    arr = np.full((16, 24, 3), 0.42, dtype=np.float64)
    arr[:, :, 1] = 0.75
    arr[:, :, 2] = 0.13
    buf = _xyz_buffer(arr)
    op = DownsampleOperator()
    ctx = ProcessingContext(mode="strict", reference_dtype="float64")
    res = op.execute(
        buf,
        {"mode": "factor", "value": 0.5, "method": method, "target_dtype": "float64"},
        ctx,
    )
    assert res.buffer.data.shape == (8, 12, 3)
    assert res.buffer.data.dtype == np.float64
    assert res.buffer.descriptor.domain == Domain.XYZ_D50
    assert res.buffer.descriptor.geometry is not None
    assert res.buffer.descriptor.geometry.visible_size == (12, 8)
    assert np.allclose(res.buffer.data[:, :, 0], 0.42, atol=1e-12)
    assert np.allclose(res.buffer.data[:, :, 1], 0.75, atol=1e-12)
    assert np.allclose(res.buffer.data[:, :, 2], 0.13, atol=1e-12)


def test_downsample_area_exact_2x2_block_average_and_mask_propagation() -> None:
    arr = np.arange(4 * 6 * 3, dtype=np.float64).reshape(4, 6, 3)
    invalid = np.zeros((4, 6), dtype=np.bool_)
    invalid[0, 1] = True
    invalid[3, 5] = True
    buf = _xyz_buffer(arr, invalid=invalid)

    out_arr, out_masks, diag = downsample_image(
        buf.data,
        mode="factor",
        value=0.5,
        method="area",
        dtype="float64",
        masks=buf.masks,
    )
    expected = arr.reshape(2, 2, 3, 2, 3).mean(axis=(1, 3))
    assert out_arr.shape == (2, 3, 3)
    assert np.allclose(out_arr, expected, atol=1e-12)
    assert out_masks is not None and out_masks.invalid is not None
    assert out_masks.invalid.shape == (2, 3)
    assert out_masks.invalid[0, 0] is np.True_
    assert out_masks.invalid[1, 2] is np.True_
    assert int(np.count_nonzero(out_masks.invalid)) == 2
    assert diag["output_dimensions"] == [3, 2]


def test_downsample_max_edge_never_upscales_and_rejects_cfa_domain() -> None:
    arr = np.ones((10, 20, 3), dtype=np.float64)
    buf = _xyz_buffer(arr)
    op = DownsampleOperator()
    ctx = ProcessingContext()
    res = op.execute(buf, {"mode": "max_edge", "value": 100, "method": "area"}, ctx)
    assert res.buffer.data.shape == (10, 20, 3)
    assert res.diagnostics["identity"] is True

    res_small = op.execute(buf, {"mode": "max_edge", "value": 10, "method": "bilinear"}, ctx)
    assert res_small.buffer.data.shape == (5, 10, 3)

    cfa_buf = ImageBuffer(
        data=np.ones((8, 8), dtype=np.float64),
        descriptor=SignalDescriptor(
            domain=Domain.NORMALIZED_LINEAR_CFA,
            layout=Layout.BAYER,
            channels=("R", "G1", "G2", "B"),
            unit="dimensionless",
            encoding="linear",
            white_balance_state=WhiteBalanceState.UNBALANCED,
            dtype="float64",
        ),
    )
    rep = op.validate(cfa_buf, {"mode": "factor", "value": 0.5}, ctx)
    assert not rep.valid
    assert rep.errors[0].code == ErrorCode.DOMAIN_MISMATCH

    with pytest.raises(ScientificRawError):
        op.execute(buf, {"mode": "factor", "value": 2.0}, ctx)


def test_recipe_executor_preserves_xyz_d50_across_downsample() -> None:
    arr = np.full((12, 16, 3), 0.25, dtype=np.float64)
    buf = _xyz_buffer(arr)
    registry = build_default_registry()
    executor = RecipeExecutor(registry)
    recipe = ProcessingRecipe(
        steps=(
            RecipeStep(
                id="down",
                operator="transform.downsample",
                params={"mode": "factor", "value": 0.5, "method": "area"},
            ),
            RecipeStep(
                id="rgb",
                operator="color.xyz_to_working_rgb",
                params={"color_space": "srgb", "apply_trc": True},
            ),
        )
    )
    out_buf, report = executor.execute(recipe, buf, ProcessingContext())
    assert report.status == "success"
    assert out_buf.data.shape == (6, 8, 3)
    assert out_buf.descriptor.domain == Domain.WORKING_LINEAR_RGB
