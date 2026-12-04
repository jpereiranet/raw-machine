"""Numerical and comparative tests for H08 advanced demosaicing (REC-T01..REC-T06)."""

import numpy as np
import pytest

from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    Geometry,
    ImageBuffer,
    Layout,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.reconstruction.demosaicing import (
    BAYER_PATTERNS,
    demosaic_ahd,
    demosaic_ari,
    demosaic_bilinear,
    demosaic_dcb,
    demosaic_dlmmse2005,
    demosaic_malvar2004,
    demosaic_mlri,
    demosaic_vng4,
    reconstruct,
    remosaic_rgb_to_bayer,
)

H08_ALGORITHMS = (
    ("reconstruction.mlri", demosaic_mlri),
    ("reconstruction.dlmmse2005", demosaic_dlmmse2005),
    ("reconstruction.ari", demosaic_ari),
    ("reconstruction.dcb", demosaic_dcb),
    ("reconstruction.ahd", demosaic_ahd),
    ("reconstruction.vng4", demosaic_vng4),
)


def _make_cfa_buffer(cfa: np.ndarray) -> ImageBuffer:
    h, w = cfa.shape
    return ImageBuffer(
        data=cfa,
        descriptor=SignalDescriptor(
            domain=Domain.NORMALIZED_LINEAR_CFA,
            layout=Layout.BAYER,
            channels=("R", "G1", "G2", "B"),
            unit="dimensionless",
            encoding="linear",
            white_balance_state=WhiteBalanceState.UNBALANCED,
            coordinate_system=CoordinateSystem.RAW_VISIBLE,
            geometry=Geometry(visible_size=(w, h)),
            dtype=cfa.dtype.name,
        ),
    )


@pytest.mark.parametrize("pattern_name", ["RGGB", "BGGR", "GRBG", "GBRG"])
@pytest.mark.parametrize("algo_id,fn", H08_ALGORITHMS)
def test_h08_rec_t01_constant_field_and_negative_hdr_preservation(
    pattern_name: str,
    algo_id: str,
    fn: object,
) -> None:
    pattern = BAYER_PATTERNS[pattern_name]
    gt = np.empty((15, 17, 3), dtype=np.float64)
    gt[..., 0] = -0.05
    gt[..., 1] = 0.45
    gt[..., 2] = 1.35
    cfa = remosaic_rgb_to_bayer(gt, pattern)

    res = reconstruct(
        _make_cfa_buffer(cfa),
        algorithm_id=algo_id,
        parameters={"visible_pattern": pattern},
    )
    assert res.buffer.descriptor.domain == Domain.LINEAR_CAMERA_RGB
    assert res.buffer.data.shape == gt.shape
    np.testing.assert_allclose(res.buffer.data, gt, atol=1e-10)


@pytest.mark.parametrize("algo_id,fn", H08_ALGORITHMS)
def test_h08_rec_t02_remosaic_preserves_original_cfa_samples(
    algo_id: str,
    fn: object,
) -> None:
    rng = np.random.default_rng(99)
    pattern = BAYER_PATTERNS["GBRG"]
    cfa = rng.uniform(-0.1, 1.3, size=(19, 21)).astype(np.float64)

    res = reconstruct(
        _make_cfa_buffer(cfa),
        algorithm_id=algo_id,
        parameters={"visible_pattern": pattern},
    )
    remosaiced = remosaic_rgb_to_bayer(res.buffer.data, pattern)
    np.testing.assert_allclose(remosaiced, cfa, atol=1e-13)


def test_h08_rec_t05_dlmmse_noise_advantage_over_bilinear() -> None:
    """Verify DLMMSE reduces RMSE compared to Bilinear and MHC on noisy chromatic slanted edge."""
    rng = np.random.default_rng(2026)
    h, w = 48, 48
    yy, xx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    edge = 0.5 * (1.0 + np.tanh((xx - 1.2 * yy + 4.0) / 0.6))
    gt = np.stack((0.15 + 0.65 * edge, 0.25 + 0.55 * edge, 0.35 + 0.40 * edge), axis=-1)
    pattern = BAYER_PATTERNS["GBRG"]
    cfa_clean = remosaic_rgb_to_bayer(gt, pattern)
    cfa_noisy = cfa_clean + rng.normal(0.0, 0.015, size=(h, w))

    rgb_bil = demosaic_bilinear(cfa_noisy, pattern)
    rgb_mhc = demosaic_malvar2004(cfa_noisy, pattern)
    rgb_dlmmse = demosaic_dlmmse2005(cfa_noisy, pattern, sigma=2.0)

    rmse_bil = float(np.sqrt(np.mean((rgb_bil[6:-6, 6:-6] - gt[6:-6, 6:-6]) ** 2)))
    rmse_mhc = float(np.sqrt(np.mean((rgb_mhc[6:-6, 6:-6] - gt[6:-6, 6:-6]) ** 2)))
    rmse_dlmmse = float(np.sqrt(np.mean((rgb_dlmmse[6:-6, 6:-6] - gt[6:-6, 6:-6]) ** 2)))
    assert rmse_dlmmse < rmse_bil
    assert rmse_dlmmse < rmse_mhc


def test_h08_rec_t06_adaptive_algorithms_beat_bilinear_on_slanted_edge() -> None:
    """Verify MLRI/ARI/DCB/AHD/VNG4 improve interior RMSE over Bilinear on sharp slanted edge."""
    h, w = 48, 48
    yy, xx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    # Smoothly anti-aliased sharp diagonal edge with distinct chromaticity
    edge = 0.5 * (1.0 + np.tanh((xx - 1.2 * yy + 4.0) / 0.6))
    gt = np.stack((0.15 + 0.65 * edge, 0.25 + 0.55 * edge, 0.35 + 0.40 * edge), axis=-1)
    pattern = BAYER_PATTERNS["GBRG"]
    cfa = remosaic_rgb_to_bayer(gt, pattern)

    def _rmse(rgb: np.ndarray) -> float:
        diff = rgb[6:-6, 6:-6] - gt[6:-6, 6:-6]
        return float(np.sqrt(np.mean(diff * diff)))

    rmse_bil = _rmse(demosaic_bilinear(cfa, pattern))
    rmse_mhc = _rmse(demosaic_malvar2004(cfa, pattern))
    assert rmse_mhc < rmse_bil

    for _, fn in H08_ALGORITHMS:
        rmse_algo = _rmse(fn(cfa, pattern))  # type: ignore[operator]
        assert rmse_algo < rmse_bil
