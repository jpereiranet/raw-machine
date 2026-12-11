"""Optional CUDA comparison against float64 CPU reference, synthetic only."""

import numpy as np
import pytest

cp = pytest.importorskip("cupy")
try:
    if cp.cuda.runtime.getDeviceCount() < 1:
        pytest.skip("CUDA device unavailable", allow_module_level=True)
except Exception:
    pytest.skip("CUDA runtime unavailable", allow_module_level=True)

from sensor_noise_core import (AcquisitionMetadata, CfaLayout, NlmConfig, RawDomain, RawNoiseInput,
                               ResolveOptions, denoise_cfa, denoise_cfa_tiled, resolve_noise_model)
from sensor_noise_core.gpu import denoise_cfa_gpu


def make_input():
    rng = np.random.default_rng(20261212)
    image = 0.4 + rng.normal(0, 0.025, (65, 67))
    image[4, 4] = -0.123456789123
    valid = np.ones(image.shape, bool)
    valid[4, 4] = False
    saturated = np.zeros(image.shape, bool)
    saturated[38, 39] = True
    domain = RawDomain("gpu-synthetic", CfaLayout((("R", "G1"), ("G2", "B"))),
                       (1.,)*4, (0.,)*4, (0, 0))
    raw = RawNoiseInput(image, domain, AcquisitionMetadata(), valid, saturated, "a"*64)
    model = {"model_type": "gaussian_constant", "channels": {
        p: {"variance": 0.000625, "usable_range": [0.01, 0.95]} for p in ("R", "G1", "G2", "B")}}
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


def test_gpu_does_not_expand_signal_range_by_float32_rounding():
    raw, model = make_input()
    image = np.full(raw.mosaic.shape, 0.50000001, dtype=np.float64)
    raw = RawNoiseInput(image, raw.domain, raw.acquisition, np.ones(image.shape, bool),
                        np.zeros(image.shape, bool), raw.capture_sha256)
    for channel in model["model"]["channels"].values():
        channel["usable_range"] = [0.01, 0.5]
    result = denoise_cfa_gpu(raw, model, NlmConfig(search_radius_raw=4))
    assert result["status"] == "bypass"
    np.testing.assert_array_equal(result["image"], image)
