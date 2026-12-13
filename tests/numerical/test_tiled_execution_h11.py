"""Numerical tile equivalence and memmap tests for H11 (NUM-T04)."""

from pathlib import Path

import numpy as np
import pytest

from scientific_raw.execution import MemoryBudget, execute_tiled_bayer_to_rgb
from scientific_raw.reconstruction.demosaicing import (
    BAYER_PATTERNS,
    demosaic_bilinear,
    demosaic_dlmmse2005,
    demosaic_malvar2004,
    demosaic_menon2007,
    demosaic_mlri,
    remosaic_rgb_to_bayer,
)


@pytest.mark.parametrize(
    "name,fn,atol",
    [
        ("bilinear", lambda c, p: demosaic_bilinear(c, p), 1e-13),
        ("malvar2004", lambda c, p: demosaic_malvar2004(c, p), 1e-13),
        ("menon2007", lambda c, p: demosaic_menon2007(c, p), 1e-12),
        ("mlri", lambda c, p: demosaic_mlri(c, p), 1e-6),
        (
            "dlmmse2005_fixed_var",
            lambda c, p: demosaic_dlmmse2005(c, p, noise_variance=0.01**2),
            1e-4,
        ),
    ],
)
def test_h11_num_t04_tiled_equivalence_on_odd_shape(
    name: str,
    fn: object,
    atol: float,
) -> None:
    """Verify phase-preserving tiled execution matches full-frame output on odd shapes."""
    rng = np.random.default_rng(77)
    h, w = 131, 157
    yy, xx = np.meshgrid(np.linspace(0.1, 0.9, h), np.linspace(0.2, 0.8, w), indexing="ij")
    gt = np.stack((xx, 0.5 * (xx + yy), yy), axis=-1) + rng.normal(0.0, 0.01, size=(h, w, 3))
    pattern = BAYER_PATTERNS["GBRG"]
    cfa = remosaic_rgb_to_bayer(gt, pattern)

    full = fn(cfa, pattern)  # type: ignore[operator]
    tiled, metrics = execute_tiled_bayer_to_rgb(
        cfa,
        lambda sub: fn(sub, pattern),  # type: ignore[operator]
        tile_size=(64, 64),
        halo=20,
        dtype="float64",
    )
    assert metrics.tiled is True
    assert metrics.tile_count == 9
    assert metrics.megapixels_per_sec > 0.0
    np.testing.assert_allclose(tiled, full, atol=atol)


def test_h11_memmap_execution_within_tight_ram_budget(tmp_path: Path) -> None:
    """Verify memmap mode runs within a RAM budget smaller than the full output array."""
    pattern = BAYER_PATTERNS["RGGB"]
    h, w = 128, 128
    cfa = np.full((h, w), 0.5, dtype=np.float64)
    full_bytes = h * w * 3 * 8  # ~393 KB
    tight_budget = MemoryBudget(max_ram_bytes=full_bytes - 1024)

    # In-memory execution must be rejected by tight_budget
    from scientific_raw.core import ErrorCode, ScientificRawError

    with pytest.raises(ScientificRawError) as exc_mem:
        execute_tiled_bayer_to_rgb(
            cfa,
            lambda sub: demosaic_malvar2004(sub, pattern),
            tile_size=(32, 32),
            halo=8,
            dtype="float64",
            budget=tight_budget,
        )
    assert exc_mem.value.code == ErrorCode.INSUFFICIENT_MEMORY

    # Memmap execution fits within the exact same tight RAM budget
    mmap_path = tmp_path / "out_rgb.mmap"
    out_mm, metrics = execute_tiled_bayer_to_rgb(
        cfa,
        lambda sub: demosaic_malvar2004(sub, pattern),
        tile_size=(32, 32),
        halo=8,
        dtype="float64",
        budget=tight_budget,
        memmap_output_path=mmap_path,
    )
    assert metrics.backend == "cpu_numpy_memmap"
    assert mmap_path.is_file()
    np.testing.assert_allclose(out_mm, 0.5, atol=1e-13)
    # Close memmap handle on Windows before tmp_path cleanup
    del out_mm


def test_malvar_memmap_matches_full_frame_at_tile_boundaries(tmp_path: Path) -> None:
    """The disk-backed result preserves CFA phase across internal tile boundaries."""
    rng = np.random.default_rng(2026)
    cfa = rng.random((130, 158), dtype=np.float32)
    pattern = BAYER_PATTERNS["RGGB"]
    reference = demosaic_malvar2004(cfa, pattern, dtype="float32")
    path = tmp_path / "malvar.mmap"
    actual, metrics = execute_tiled_bayer_to_rgb(
        cfa,
        lambda tile: demosaic_malvar2004(tile, pattern, dtype="float32"),
        tile_size=(64, 64),
        halo=8,
        dtype="float32",
        memmap_output_path=path,
    )
    assert metrics.backend == "cpu_numpy_memmap"
    assert metrics.tile_count == 9
    np.testing.assert_allclose(actual, reference, rtol=0, atol=1e-6)
    actual._mmap.close()
    path.unlink()
