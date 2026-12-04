"""Unit tests for synthetic 4-phase pixel-shift contract (PS-T01)."""

import numpy as np

from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer
from scientific_raw.reconstruction.pixel_shift import (
    GENERIC_BAYER_4PHASE_V1,
    reconstruct_4phase_synthetic,
)


def test_ps_t01_4phase_synthetic_exact_interior_recovery() -> None:
    rng = np.random.default_rng(123)
    pattern = BAYER_PATTERNS["GBRG"]
    h, w = 16, 18
    gt = rng.uniform(0.05, 1.2, size=(h, w, 3)).astype(np.float64)

    # Generate 4 frames shifted by (-dx, -dy) so sample_to_reference shift (dx, dy) aligns them.
    frames = []
    for dx, dy in GENERIC_BAYER_4PHASE_V1.shifts:
        shifted_gt = np.zeros_like(gt)
        y_dst_end = h - dy
        x_dst_end = w - dx
        shifted_gt[:y_dst_end, :x_dst_end] = gt[dy:, dx:]
        frames.append(remosaic_rgb_to_bayer(shifted_gt, pattern))

    res = reconstruct_4phase_synthetic(tuple(frames), pattern, GENERIC_BAYER_4PHASE_V1)
    assert res.rgb.shape == gt.shape
    # Interior [1:, 1:] has all 4 phases covered (left/top 1-px border is incomplete for shift +1)
    assert np.all(res.valid_mask[1:, 1:])
    assert not res.valid_mask[0, 0]
    np.testing.assert_allclose(res.rgb[1:, 1:], gt[1:, 1:], atol=1e-14)
