"""Optional CUDA comparison against float64 CPU reference, synthetic only."""

import numpy as np
import pytest

cp = pytest.importorskip("cupy")
try:
    if cp.cuda.runtime.getDeviceCount() < 1:
        pytest.skip("CUDA device unavailable", allow_module_level=True)
except Exception:
    pytest.skip("CUDA runtime unavailable", allow_module_level=True)

from sensor_noise_core import (  # noqa: E402 - after importorskip
    AcquisitionMetadata,
    CfaLayout,
    NlmConfig,
    RawDomain,
    RawNoiseInput,
    ResolveOptions,
    denoise_cfa,
    denoise_cfa_tiled,
    resolve_noise_model,
)
from sensor_noise_core.gpu import denoise_cfa_gpu  # noqa: E402 - after importorskip


def make_input():
    rng = np.random.default_rng(20261212)
    image = 0.4 + rng.normal(0, 0.025, (65, 67))
    image[4, 4] = -0.123456789123
    valid = np.ones(image.shape, bool)
    valid[4, 4] = False
    saturated = np.zeros(image.shape, bool)
    saturated[38, 39] = True
    domain = RawDomain(
        "gpu-synthetic", CfaLayout((("R", "G1"), ("G2", "B"))), (1.0,) * 4, (0.0,) * 4, (0, 0)
    )
    raw = RawNoiseInput(image, domain, AcquisitionMetadata(), valid, saturated, "a" * 64)
    model = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.000625, "usable_range": [0.01, 0.95]} for p in ("R", "G1", "G2", "B")
        },
    }
    selected = resolve_noise_model(raw, manual_model=model, options=ResolveOptions(source="MANUAL"))
    return raw, selected


def test_gpu_matches_cpu_and_preserves_censored_samples():
    raw, model = make_input()
    cfg = NlmConfig(search_radius_raw=4, strength=0.5)
    cpu = denoise_cfa(raw, model, cfg)
    gpu = denoise_cfa_gpu(raw, model, cfg)
    np.testing.assert_allclose(gpu["image"], cpu["image"], atol=2e-6, rtol=1e-5)
    assert gpu["image"][4, 4] == raw.mosaic[4, 4]
    assert gpu["image"][38, 39] == raw.mosaic[38, 39]
    tiled = denoise_cfa_tiled(raw, model, cfg, tile_size_raw=(16, 18), backend="gpu")
    np.testing.assert_allclose(tiled["image"], cpu["image"], atol=2e-6, rtol=1e-5)
    assert tiled["image"][4, 4] == raw.mosaic[4, 4]


def test_gpu_budget_and_cancel_fail_explicitly():
    raw, model = make_input()
    with pytest.raises(ValueError, match="VRAM budget"):
        denoise_cfa_gpu(raw, model, max_vram_bytes=1)
    with pytest.raises(InterruptedError):
        denoise_cfa_gpu(raw, model, cancelled=lambda: True)


@pytest.mark.parametrize(
    "grid",
    [
        (("R", "G1"), ("G2", "B")),
        (("B", "G1"), ("G2", "R")),
        (("G1", "R"), ("B", "G2")),
        (("G1", "B"), ("R", "G2")),
    ],
)
def test_gpu_poisson_gaussian_four_bayer_patterns(grid):
    rng = np.random.default_rng(20261212)
    means = {"R": 0.2, "G1": 0.35, "G2": 0.5, "B": 0.7}
    image = np.empty((33, 35))
    for row in range(2):
        for col in range(2):
            data = image[row::2, col::2]
            data[:] = means[grid[row][col]] + rng.normal(0, 0.01, data.shape)
    domain = RawDomain("gpu-synthetic", CfaLayout(grid), (1.0,) * 4, (0.0,) * 4, (1, 1))
    raw = RawNoiseInput(
        image,
        domain,
        AcquisitionMetadata(),
        np.ones(image.shape, bool),
        np.zeros(image.shape, bool),
        "a" * 64,
    )
    model = {
        "model_type": "poisson_gaussian",
        "channels": {
            phase: {"a": 0.0001 * (i + 1), "b": 0.00002 * (i + 1), "usable_range": [0.01, 0.95]}
            for i, phase in enumerate(("R", "G1", "G2", "B"))
        },
    }
    selected = resolve_noise_model(raw, manual_model=model, options=ResolveOptions(source="MANUAL"))
    config = NlmConfig(search_radius_raw=4, strength=0.5)
    cpu = denoise_cfa(raw, selected, config)
    gpu = denoise_cfa_gpu(raw, selected, config)
    np.testing.assert_allclose(gpu["image"], cpu["image"], atol=2e-6, rtol=1e-5)


def test_gpu_does_not_expand_signal_range_by_float32_rounding():
    raw, model = make_input()
    image = np.full(raw.mosaic.shape, 0.50000001, dtype=np.float64)
    raw = RawNoiseInput(
        image,
        raw.domain,
        raw.acquisition,
        np.ones(image.shape, bool),
        np.zeros(image.shape, bool),
        raw.capture_sha256,
    )
    for channel in model["model"]["channels"].values():
        channel["usable_range"] = [0.01, 0.5]
    result = denoise_cfa_gpu(raw, model, NlmConfig(search_radius_raw=4))
    assert result["status"] == "bypass"
    np.testing.assert_array_equal(result["image"], image)


def test_gpu_operator_executes_with_explicit_backend_and_reports_precision():
    from scientific_raw.core.buffers import ImageBuffer, MaskSet, RawFrame
    from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
    from scientific_raw.core.metadata import (
        Geometry,
        ProcessingContext,
        SensorMetadata,
        SignalDescriptor,
    )
    from scientific_raw.noise.nlm_operator import CfaNlmOperator

    raw, model = make_input()
    height, width = raw.mosaic.shape
    geometry = Geometry(visible_size=(width, height))
    desc = SignalDescriptor(
        domain=Domain.NORMALIZED_LINEAR_CFA,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=geometry,
        normalization_id=raw.domain.domain_id,
        dtype="float64",
    )
    masks = MaskSet(saturated=raw.saturation_mask, invalid=~raw.valid_mask)
    buf = ImageBuffer(
        raw.mosaic,
        desc,
        masks,
        ("raw.linearize_table@1", "raw.subtract_black@1", "raw.normalize_per_plane@1"),
    )
    sensor = SensorMetadata(
        black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
        white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 1.0),
    )
    frame = RawFrame(buf, sensor, source_sha256=raw.capture_sha256)
    params = {
        "authorized": True,
        "source": "MANUAL",
        "manual_model": model["model"],
        "visible_pattern": (("R", "G1"), ("G2", "B")),
        "denominators_dn": dict.fromkeys(("R", "G1", "G2", "B"), 1.0),
        "backend": "gpu",
        "search_radius_raw": 4,
        "strength": 0.5,
    }
    out = CfaNlmOperator().execute(buf, params, ProcessingContext(metadata={"noise_frame": frame}))
    assert out.diagnostics["backend"] == "gpu"
    assert "NOISE_GPU_FLOAT32_SYNTHETIC_VALIDATION_ONLY" in out.warnings
    cpu = denoise_cfa(raw, model, NlmConfig(search_radius_raw=4, strength=0.5))
    np.testing.assert_allclose(out.buffer.data, cpu["image"], atol=2e-6, rtol=1e-5)
