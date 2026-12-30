"""Local neutral patch processing must agree with full CFA processing."""

import numpy as np
import pytest
from sensor_noise_core import (
    AcquisitionMetadata,
    CfaLayout,
    NlmConfig,
    PatchROI,
    RawDomain,
    RawNoiseInput,
    ResolveOptions,
    compare_noise,
    denoise_cfa,
    resolve_noise_model,
)

from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    Geometry,
    ImageBuffer,
    Layout,
    RawFrame,
    SensorMetadata,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.gui.preview_service import PreviewService
from scientific_raw.measurement.chart_geometry import PatchRegion
from scientific_raw.measurement.regions import Region
from scientific_raw.noise.adapters import adapt_noise_input
from scientific_raw.noise.chart_evaluation import crop_neutral_frame, evaluate_neutral_regions
from scientific_raw.workflows.pipeline import require_manifest_capture


def input_and_model():
    rng = np.random.default_rng(42)
    data = rng.normal(0.35, 0.03, (64, 64))
    domain = RawDomain(
        "test", CfaLayout((("R", "G1"), ("G2", "B"))), (1.0,) * 4, (0.0,) * 4, (0, 0)
    )
    raw = RawNoiseInput(
        data,
        domain,
        AcquisitionMetadata(),
        np.ones(data.shape, bool),
        np.zeros(data.shape, bool),
        "a" * 64,
    )
    manual = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.0009, "usable_range": [0.01, 0.95]} for p in ("R", "G1", "G2", "B")
        },
    }
    return raw, resolve_noise_model(
        raw, manual_model=manual, options=ResolveOptions(source="MANUAL")
    )


def test_local_chart_matches_full_cfa_with_native_mask():
    raw, model = input_and_model()
    mask = np.ones((16, 18), dtype=bool)
    mask[0, :3] = False
    roi = PatchROI(
        "grey",
        np.array([[19, 17], [37, 17], [37, 33], [19, 33]], float),
        "current_detection",
        capture_sha256=raw.capture_sha256,
        raster_mask=mask,
        raster_origin=(19, 17),
    )
    cfg = NlmConfig(search_radius_raw=4, strength=0.5)
    full = denoise_cfa(raw, model, cfg)["image"]
    reference = compare_noise(raw, full, [roi])["patches"][0]
    actual = evaluate_neutral_regions(raw, [roi], model, cfg)["patches"][0]
    for phase in ("R", "G1", "G2", "B"):
        assert actual["channels"][phase]["count"] == reference["channels"][phase]["count"]
        for field in ("mean_before", "mean_after", "variance_before", "variance_after"):
            assert actual["channels"][phase][field] == pytest.approx(
                reference["channels"][phase][field], abs=1e-14
            )


def test_manifest_requires_exact_capture_identity():
    manifest = {"source_capture": {"sha256": "a" * 64}}
    require_manifest_capture(manifest, "a" * 64)
    with pytest.raises(ScientificRawError, match="RAW capture"):
        require_manifest_capture(manifest, "b" * 64)
    with pytest.raises(ScientificRawError, match="RAW capture"):
        require_manifest_capture({"source_capture": {"sha256": None}}, "a" * 64)


def test_crop_normalization_matches_full_and_keeps_cfa_origin():
    data = np.arange(128 * 128, dtype=np.uint16).reshape(128, 128)
    descriptor = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(128, 128), visible_origin=(1, 3)),
        dtype="uint16",
    )
    sensor = SensorMetadata(
        black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 100.0),
        white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 20000.0),
    )
    frame = RawFrame(
        ImageBuffer(data, descriptor, applied_operations=("raw.decode@1.0.0",)),
        sensor,
        source_sha256="a" * 64,
    )
    patch = PatchRegion(
        "grey",
        Region(25, 25, 35, 35),
        Region(50, 50, 70, 70),
        raw_selection=np.ones((20, 20), bool),
    )
    pattern = (("R", "G1"), ("G2", "B"))
    cropped, local = crop_neutral_frame(frame, (patch,), NlmConfig(search_radius_raw=4))
    geom = cropped.buffer.descriptor.geometry
    x0, y0 = geom.visible_origin[0] - 1, geom.visible_origin[1] - 3
    assert x0 % 2 == y0 % 2 == 0
    assert local[0].raw.x0 == 50 - x0
    full = PreviewService.normalized_cfa(frame, pattern, dtype="float64", require_levels=True)
    reduced = PreviewService.normalized_cfa(cropped, pattern, dtype="float64", require_levels=True)
    raw = adapt_noise_input(
        reduced, cropped, pattern, denominators_dn=dict.fromkeys(("R", "G1", "G2", "B"), 19900.0)
    )
    np.testing.assert_array_equal(raw.mosaic, reduced.data)
    np.testing.assert_array_equal(
        reduced.data, full.data[y0 : y0 + reduced.data.shape[0], x0 : x0 + reduced.data.shape[1]]
    )
