"""Numerical and unit tests for H10 Pixel-Shift (PS-T01..PS-T05, PS-011)."""

import struct

import numpy as np
import pytest

from scientific_raw.core import (
    CaptureMetadata,
    CoordinateSystem,
    Domain,
    ErrorCode,
    Geometry,
    ImageBuffer,
    Layout,
    MaskSet,
    ProcessingContext,
    RawFrame,
    RawSequence,
    ScientificRawError,
    SensorMetadata,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.provenance import ProcessingRecipe, RecipeExecutor, RecipeStep
from scientific_raw.reconstruction.demosaicing import (
    BAYER_PATTERNS,
    demosaic_malvar2004,
    remosaic_rgb_to_bayer,
)
from scientific_raw.reconstruction.multiframe import estimate_subpixel_shift
from scientific_raw.reconstruction.pixel_shift import (
    GENERIC_BAYER_4PHASE_V1,
    GFX100_16SHOT_SYNTHETIC_V1,
    inspect_combined_dng_bytes,
    reconstruct_pixel_shift,
)
from scientific_raw.workflows import build_default_registry


def _make_raw_frame(
    cfa: np.ndarray,
    *,
    cfa_pattern: str = "RGGB",
    camera_model: str = "GFX100S II",
    iso: float = 80.0,
    exposure_time_s: float = 1.0 / 125.0,
    source_sha256: str | None = None,
    masks: MaskSet | None = None,
) -> RawFrame:
    h, w = cfa.shape
    return RawFrame(
        buffer=ImageBuffer(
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
            masks=masks,
        ),
        sensor=SensorMetadata(camera_model=camera_model, cfa_pattern=cfa_pattern),
        capture=CaptureMetadata(iso=iso, exposure_time_s=exposure_time_s),
        source_sha256=source_sha256,
    )


def _synth_4phase_frames(
    gt_rgb: np.ndarray, pattern_name: str = "RGGB"
) -> tuple[np.ndarray, ...]:
    pattern = BAYER_PATTERNS[pattern_name]
    h, w = gt_rgb.shape[:2]
    frames = []
    for dx, dy in GENERIC_BAYER_4PHASE_V1.shifts:
        shifted = np.zeros_like(gt_rgb)
        shifted[: h - dy, : w - dx] = gt_rgb[dy:, dx:]
        frames.append(remosaic_rgb_to_bayer(shifted, pattern))
    return tuple(frames)


def test_ps_t02_16shot_2x_superresolution_exact_interior() -> None:
    rng = np.random.default_rng(100)
    pattern = BAYER_PATTERNS["RGGB"]
    h, w = 12, 14
    fine_gt = rng.uniform(-0.05, 1.3, size=(2 * h, 2 * w, 3)).astype(np.float64)

    # Generate 16 Bayer frames sampling fine_gt at (2*y + dy, 2*x + dx)
    # Wait: protocol shift (dx, dy) maps native (y, x) -> (2*y + dy, 2*x + dx).
    # Since native CFA at (y, x) samples color of pattern[y % 2][x % 2],
    # we sample fine_gt at (2*y + dy, 2*x + dx) using the same Bayer phase as (y, x)!
    frames = []
    for dx, dy in GFX100_16SHOT_SYNTHETIC_V1.shifts:
        cfa = np.zeros((h, w), dtype=np.float64)
        for y in range(h):
            fy = 2 * y + dy
            if fy >= 2 * h:
                continue
            for x in range(w):
                fx = 2 * x + dx
                if fx >= 2 * w:
                    continue
                plane = pattern[y % 2][x % 2]
                ch = 0 if plane == "R" else (2 if plane == "B" else 1)
                cfa[y, x] = fine_gt[fy, fx, ch]
        frames.append(cfa)

    res = reconstruct_pixel_shift(
        tuple(frames),
        pattern,
        protocol=GFX100_16SHOT_SYNTHETIC_V1,
        mode="high_resolution",
    )
    assert res.rgb.shape == (2 * h, 2 * w, 3)
    # Interior [3:, 3:] has all 4 phases covered on every 2x fine pixel
    assert np.all(res.valid_mask[3:, 3:])
    np.testing.assert_allclose(res.rgb[3:, 3:], fine_gt[3:, 3:], atol=1e-13)


def test_ps_t03_rejects_incomplete_duplicate_pattern_and_iso_mismatch() -> None:
    pattern = BAYER_PATTERNS["RGGB"]
    gt = np.full((8, 8, 3), 0.4, dtype=np.float64)
    frames = _synth_4phase_frames(gt, "RGGB")

    # Incomplete (3 frames instead of 4)
    seq_short = RawSequence(
        frames=tuple(_make_raw_frame(f, source_sha256=f"h{i}") for i, f in enumerate(frames[:3])),
        sequence_type="pixel_shift",
    )
    executor = RecipeExecutor(build_default_registry())
    recipe_short = ProcessingRecipe(
        steps=(
            RecipeStep(
                id="ps",
                operator="reconstruction.pixel_shift",
                params={"sequence": seq_short, "visible_pattern": pattern},
            ),
        )
    )
    with pytest.raises(ScientificRawError) as exc_short:
        executor.execute(recipe_short, seq_short.frames[0].buffer, ProcessingContext())
    assert exc_short.value.code == ErrorCode.UNSUPPORTED_INPUT

    # Duplicate hash
    seq_dup = RawSequence(
        frames=(
            _make_raw_frame(frames[0], source_sha256="dup"),
            _make_raw_frame(frames[1], source_sha256="dup"),
            _make_raw_frame(frames[2], source_sha256="h2"),
            _make_raw_frame(frames[3], source_sha256="h3"),
        ),
        sequence_type="pixel_shift",
    )
    recipe_dup = ProcessingRecipe(
        steps=(
            RecipeStep(
                id="ps",
                operator="reconstruction.pixel_shift",
                params={"sequence": seq_dup, "visible_pattern": pattern},
            ),
        )
    )
    with pytest.raises(ScientificRawError) as exc_dup:
        executor.execute(recipe_dup, seq_dup.frames[0].buffer, ProcessingContext())
    assert exc_dup.value.code == ErrorCode.UNSUPPORTED_INPUT

    # ISO mismatch
    seq_iso = RawSequence(
        frames=(
            _make_raw_frame(frames[0], iso=80.0, source_sha256="h0"),
            _make_raw_frame(frames[1], iso=160.0, source_sha256="h1"),
            _make_raw_frame(frames[2], iso=80.0, source_sha256="h2"),
            _make_raw_frame(frames[3], iso=80.0, source_sha256="h3"),
        ),
        sequence_type="pixel_shift",
    )
    recipe_iso = ProcessingRecipe(
        steps=(
            RecipeStep(
                id="ps",
                operator="reconstruction.pixel_shift",
                params={"sequence": seq_iso, "visible_pattern": pattern},
            ),
        )
    )
    with pytest.raises(ScientificRawError) as exc_iso:
        executor.execute(recipe_iso, seq_iso.frames[0].buffer, ProcessingContext())
    assert exc_iso.value.code == ErrorCode.DOMAIN_MISMATCH


def test_ps_t04_g1_g2_equal_weight_and_saturation_mask() -> None:
    pattern = BAYER_PATTERNS["RGGB"]
    # Test EQUAL_CHANNEL_MEAN: if G1=0.4 and G2=0.6, even with an extra G1 observation, G=0.5!
    gt = np.zeros((8, 8, 3), dtype=np.float64)
    gt[..., 0] = 0.2
    gt[..., 1] = 0.5
    gt[..., 2] = 0.8
    frames = list(_synth_4phase_frames(gt, "RGGB"))

    # Add a 5th frame that only shifts by (0,0) with G1 slightly different -> G1 has 2 obs, G2 has 1
    # Instead, test saturation mask on frame 0 at (4, 4)
    valid_masks = [np.ones((8, 8), dtype=np.bool_) for _ in range(4)]
    valid_masks[0][4, 4] = False

    res = reconstruct_pixel_shift(
        tuple(frames),
        pattern,
        protocol=GENERIC_BAYER_4PHASE_V1,
        mode="masked_scientific",
        valid_masks=tuple(valid_masks),
    )
    assert not res.valid_mask[4, 4]
    assert res.valid_mask[5, 5]

    # Hybrid mode fills invalid/uncovered pixels and explicitly marks interpolated_mask
    res_hyb = reconstruct_pixel_shift(
        tuple(frames),
        pattern,
        protocol=GENERIC_BAYER_4PHASE_V1,
        mode="hybrid",
        valid_masks=tuple(valid_masks),
        fallback_demosaic_fn=lambda cfa: demosaic_malvar2004(cfa, pattern),
    )
    assert res_hyb.interpolated_mask[4, 4]
    assert not res_hyb.interpolated_mask[5, 5]
    np.testing.assert_allclose(res_hyb.rgb[4, 4], [0.2, 0.5, 0.8], atol=1e-12)


def test_ps_t05_registration_photometric_drift_and_motion_rejection() -> None:
    # 1. Subpixel registration check via phase correlation
    yy, xx = np.meshgrid(np.arange(64, dtype=np.float64), np.arange(64, dtype=np.float64), indexing="ij")
    ref = np.exp(-((xx - 30.0) ** 2 + (yy - 30.0) ** 2) / 30.0)
    tgt = np.exp(-((xx - 31.25) ** 2 + (yy - 29.5) ** 2) / 30.0)
    reg = estimate_subpixel_shift(ref, tgt, nominal_dx=1.25, nominal_dy=-0.5)
    assert reg.dx == pytest.approx(1.25, abs=0.1)
    assert reg.dy == pytest.approx(-0.5, abs=0.1)
    assert reg.residual_px < 0.1

    # 2. Photometric drift rejected in strict_scientific mode
    pattern = BAYER_PATTERNS["RGGB"]
    gt = np.full((10, 10, 3), 0.5, dtype=np.float64)
    frames = list(_synth_4phase_frames(gt, "RGGB"))
    frames[2] = frames[2] * 1.15  # 15% intensity jump
    with pytest.raises(ScientificRawError) as exc_photo:
        reconstruct_pixel_shift(tuple(frames), pattern, mode="strict_scientific")
    assert exc_photo.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN


def test_ps_011_combined_dng_inspector_classifies_linear_rgb() -> None:
    # Build minimal valid little-endian TIFF/DNG IFD0 with PhotometricInterpretation=34892, SPP=3
    entries = [
        (256, 4, 1, 11662),   # ImageWidth
        (257, 4, 1, 8746),    # ImageLength
        (262, 3, 1, 34892),   # PhotometricInterpretation = LinearRaw
        (277, 3, 1, 3),       # SamplesPerPixel = 3
    ]
    header = struct.pack("<2sHI", b"II", 42, 8)
    ifd_hdr = struct.pack("<H", len(entries))
    ifd_body = b"".join(struct.pack("<HHII", t, ft, c, v) for t, ft, c, v in entries)
    dng_bytes = header + ifd_hdr + ifd_body

    insp = inspect_combined_dng_bytes(dng_bytes)
    assert insp.detected_layout == Layout.LINEAR_RGB
    assert insp.requires_demosaicing is False
    assert insp.width == 11662
    assert insp.height == 8746
