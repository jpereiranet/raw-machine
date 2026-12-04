"""Mathematical and invariance tests for H04 Bayer demosaicing (REC-T01..REC-T04)."""

import numpy as np
import pytest

from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    Geometry,
    ImageBuffer,
    Layout,
    ProcessingContext,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.provenance import ProcessingRecipe, RecipeExecutor, RecipeStep
from scientific_raw.reconstruction.demosaicing import (
    BAYER_PATTERNS,
    demosaic_bilinear,
    demosaic_malvar2004,
    demosaic_menon2007,
    demosaic_superpixel,
    reconstruct,
    register_h04_demosaicing,
    remosaic_rgb_to_bayer,
)
from scientific_raw.registry import OperatorRegistry


def _make_cfa_buffer(cfa: np.ndarray) -> ImageBuffer:
    h, w = cfa.shape
    desc = SignalDescriptor(
        domain=Domain.NORMALIZED_LINEAR_CFA,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(w, h)),
        dtype=cfa.dtype.name,
    )
    return ImageBuffer(data=cfa, descriptor=desc)


@pytest.mark.parametrize("pattern_name", ["RGGB", "BGGR", "GRBG", "GBRG"])
@pytest.mark.parametrize(
    "rgb_color",
    [
        (0.25, 0.50, 0.75),
        (-0.05, 0.0, 1.35),  # REC-T03: negatives and > 1.0 without clipping
    ],
)
def test_rec_t01_constant_field_all_patterns_and_ranges(
    pattern_name: str, rgb_color: tuple[float, float, float]
) -> None:
    pattern = BAYER_PATTERNS[pattern_name]
    gt = np.empty((12, 14, 3), dtype=np.float64)
    gt[..., 0] = rgb_color[0]
    gt[..., 1] = rgb_color[1]
    gt[..., 2] = rgb_color[2]
    cfa = remosaic_rgb_to_bayer(gt, pattern)

    sp, _ = demosaic_superpixel(cfa, pattern)
    assert sp.shape == (6, 7, 3)
    np.testing.assert_allclose(sp, gt[:12:2, :14:2], atol=1e-12)

    for fn in (demosaic_bilinear, demosaic_malvar2004, demosaic_menon2007):
        out = fn(cfa, pattern)
        assert out.shape == gt.shape
        np.testing.assert_allclose(out, gt, atol=1e-12)


@pytest.mark.parametrize("pattern_name", ["RGGB", "GBRG"])
def test_rec_t02_remosaic_preserves_original_cfa_samples(pattern_name: str) -> None:
    rng = np.random.default_rng(42)
    pattern = BAYER_PATTERNS[pattern_name]
    cfa = rng.uniform(-0.1, 1.4, size=(15, 17)).astype(np.float64)

    for fn in (demosaic_bilinear, demosaic_malvar2004, demosaic_menon2007):
        rgb = fn(cfa, pattern)
        remosaiced = remosaic_rgb_to_bayer(rgb, pattern)
        np.testing.assert_allclose(remosaiced, cfa, atol=1e-14)


def test_rec_t03_linearity_and_exposure_homogeneity() -> None:
    rng = np.random.default_rng(7)
    pattern = BAYER_PATTERNS["GBRG"]
    cfa = rng.uniform(0.05, 0.8, size=(16, 16)).astype(np.float64)
    scale = 1.75

    sp1, _ = demosaic_superpixel(cfa, pattern)
    sp2, _ = demosaic_superpixel(cfa * scale, pattern)
    np.testing.assert_allclose(sp2, sp1 * scale, atol=1e-13)

    for fn in (demosaic_bilinear, demosaic_malvar2004):
        out1 = fn(cfa, pattern)
        out2 = fn(cfa * scale, pattern)
        np.testing.assert_allclose(out2, out1 * scale, atol=1e-13)


def test_rec_t04_odd_shape_superpixel_invalid_mask_and_reconstruct_api() -> None:
    pattern = BAYER_PATTERNS["GBRG"]
    cfa = np.full((7, 9), 0.4, dtype=np.float64)
    inv = np.zeros((7, 9), dtype=np.bool_)
    inv[0, 0] = True

    sp, inv_out = demosaic_superpixel(cfa, pattern, invalid_mask=inv, strict=True)
    assert sp.shape == (3, 4, 3)
    assert inv_out is not None
    assert inv_out.shape == (3, 4)
    assert inv_out[0, 0]
    assert not inv_out[0, 1]

    buf = _make_cfa_buffer(cfa)
    res = reconstruct(
        buf,
        algorithm_id="reconstruction.malvar2004",
        parameters={"visible_pattern": pattern},
    )
    assert res.buffer.descriptor.domain == Domain.LINEAR_CAMERA_RGB
    assert res.buffer.descriptor.layout == Layout.LINEAR_RGB
    assert res.buffer.data.shape == (7, 9, 3)


def test_h04_recipe_executor_integration() -> None:
    pattern = BAYER_PATTERNS["GBRG"]
    cfa = np.full((8, 10), 0.3, dtype=np.float64)
    registry = OperatorRegistry()
    register_h04_demosaicing(registry)
    executor = RecipeExecutor(registry)

    recipe = ProcessingRecipe(
        steps=(
            RecipeStep(
                id="demosaic",
                operator="reconstruction.menon2007",
                params={"visible_pattern": pattern, "refining": True},
            ),
        )
    )
    out_buf, report = executor.execute(recipe, _make_cfa_buffer(cfa), ProcessingContext())
    assert out_buf.descriptor.domain == Domain.LINEAR_CAMERA_RGB
    assert report.status == "success"
    assert report.steps[0].operator_id == "reconstruction.menon2007"
    np.testing.assert_allclose(out_buf.data, 0.3, atol=1e-12)
