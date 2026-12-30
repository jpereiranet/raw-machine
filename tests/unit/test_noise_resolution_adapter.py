"""E4 adapters retain current capture geometry and unbalanced CFA masks."""

import numpy as np
import pytest
from sensor_noise_core import ChartConfig, PatchROI, characterize_chart

from scientific_raw.core.buffers import ImageBuffer, MaskSet, RawFrame
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import (
    CaptureMetadata,
    Geometry,
    ProcessingContext,
    SensorMetadata,
    SignalDescriptor,
)
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.measurement.chart_geometry import PatchRegion
from scientific_raw.measurement.regions import Region
from scientific_raw.noise.adapters import adapt_current_chart_regions, adapt_noise_input
from scientific_raw.noise.nlm_operator import CfaNlmOperator


def make_input():
    shape = (96, 96)
    geometry = Geometry(visible_size=(96, 96), visible_origin=(1, 3))
    descriptor = SignalDescriptor(
        domain=Domain.NORMALIZED_LINEAR_CFA,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        normalization_id="test-domain",
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=geometry,
        dtype="float64",
    )
    pixels = np.full(shape, 0.3)
    masks = MaskSet(saturated=np.zeros(shape, bool), invalid=np.zeros(shape, bool))
    buffer = ImageBuffer(
        pixels,
        descriptor,
        masks,
        applied_operations=(
            "raw.linearize_table@1.0.0",
            "raw.subtract_black@1.0.0",
            "raw.normalize_per_plane@1.0.0",
        ),
    )
    sensor = SensorMetadata(
        camera_make="TEST",
        camera_model="TEST",
        black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 512.0),
        white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 4512.0),
    )
    frame = RawFrame(
        buffer=buffer, sensor=sensor, capture=CaptureMetadata(iso=200), source_sha256="a" * 64
    )
    raw = adapt_noise_input(
        buffer,
        frame,
        (("R", "G1"), ("G2", "B")),
        denominators_dn=dict.fromkeys(("R", "G1", "G2", "B"), 4000.0),
    )
    return raw, buffer, frame


def test_native_chart_masks_and_capture_binding():
    raw, _, _ = make_input()
    mask = np.ones((48, 48), bool)
    mask[:8, :8] = False
    region = Region(12, 12, 60, 60)
    patch = PatchRegion("P1", Region(6, 6, 30, 30), region, raw_selection=mask)
    rois = adapt_current_chart_regions((patch,), raw, detection_capture_sha256="a" * 64)
    result = characterize_chart(raw, rois, ChartConfig(bootstrap_replicates=0))
    assert sum(v["total"] for v in result["patches"][0]["channels"].values()) == mask.sum()
    shared = PatchROI(
        "P1",
        rois[0].sampling_polygon,
        "other_adapter",
        capture_sha256=raw.capture_sha256,
        raster_mask=mask,
        raster_origin=(12, 12),
    )
    other_result = characterize_chart(raw, [shared], ChartConfig(bootstrap_replicates=0))
    assert result["patches"][0]["channels"] == other_result["patches"][0]["channels"]
    assert raw.domain.visible_origin == (1, 3)
    with pytest.raises(ValueError, match="current capture"):
        adapt_current_chart_regions((patch,), raw, detection_capture_sha256="b" * 64)
    with pytest.raises(ValueError, match="pixel budget"):
        adapt_current_chart_regions(
            (patch,), raw, detection_capture_sha256="a" * 64, max_region_pixels=1
        )


def test_rejects_processed_or_unverified_cfa():
    _, buffer, frame = make_input()
    args = (frame, (("R", "G1"), ("G2", "B")))
    den = dict.fromkeys(("R", "G1", "G2", "B"), 4000.0)
    processed = ImageBuffer(
        buffer.data,
        buffer.descriptor,
        buffer.masks,
        (*buffer.applied_operations, "noise.denoise_cfa@1.0.0"),
    )
    with pytest.raises(ValueError, match="prior to other corrections"):
        adapt_noise_input(processed, *args, denominators_dn=den)
    decoded = ImageBuffer(
        buffer.data,
        buffer.descriptor,
        buffer.masks,
        ("raw.decode@1.0.0", *buffer.applied_operations),
    )
    assert (
        adapt_noise_input(decoded, *args, denominators_dn=den).capture_sha256 == frame.source_sha256
    )
    decoded_processed = ImageBuffer(
        buffer.data,
        buffer.descriptor,
        buffer.masks,
        ("raw.decode@1.0.0", *buffer.applied_operations, "optics.lca_cfa@2.0.0"),
    )
    with pytest.raises(ValueError, match="prior to other corrections"):
        adapt_noise_input(decoded_processed, *args, denominators_dn=den)
    missing_sat = ImageBuffer(buffer.data, buffer.descriptor, MaskSet(), buffer.applied_operations)
    with pytest.raises(ValueError, match="saturation mask"):
        adapt_noise_input(missing_sat, *args, denominators_dn=den)
    den["R"] = 2.0
    with pytest.raises(ValueError, match="normalization"):
        adapt_noise_input(buffer, *args, denominators_dn=den)


def test_operator_cancellation_and_duplicate_correction():
    _, buffer, frame = make_input()
    manual = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.0004, "usable_range": [0.01, 0.9]} for p in ("R", "G1", "G2", "B")
        },
    }
    params = {
        "visible_pattern": (("R", "G1"), ("G2", "B")),
        "denominators_dn": dict.fromkeys(("R", "G1", "G2", "B"), 4000.0),
        "source": "MANUAL",
        "manual_model": manual,
        "authorized": True,
    }
    op = CfaNlmOperator()
    duplicate = op.validate(
        buffer, params, ProcessingContext(applied_corrections=("cfa_denoising",))
    )
    assert not duplicate.valid and duplicate.errors[0].code == ErrorCode.DUPLICATE_CORRECTION
    token = CancellationToken()
    token.cancel()
    context = ProcessingContext(metadata={"noise_frame": frame, "noise_cancellation_token": token})
    with pytest.raises(ScientificRawError) as exc:
        op.execute(buffer, params, context)
    assert exc.value.code == ErrorCode.CANCELLED
