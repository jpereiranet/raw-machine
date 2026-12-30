"""Small reproducible CPU/GPU check; not a 24–100 MP performance benchmark."""

import json
import time

import cupy as cp
import numpy as np
from sensor_noise_core import (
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
from sensor_noise_core.gpu import denoise_cfa_gpu


def main() -> None:
    rng = np.random.default_rng(20261212)
    image = 0.4 + rng.normal(0, 0.025, (128, 128))
    domain = RawDomain(
        "gpu-synthetic", CfaLayout((("R", "G1"), ("G2", "B"))), (1.0,) * 4, (0.0,) * 4, (0, 0)
    )
    raw = RawNoiseInput(
        image,
        domain,
        AcquisitionMetadata(),
        np.ones(image.shape, bool),
        np.zeros(image.shape, bool),
        "a" * 64,
    )
    model = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.000625, "usable_range": [0.01, 0.95]} for p in ("R", "G1", "G2", "B")
        },
    }
    selected = resolve_noise_model(raw, manual_model=model, options=ResolveOptions(source="MANUAL"))
    cfg = NlmConfig(search_radius_raw=4, strength=0.5)
    # One untimed warmup avoids conflating JIT compilation with a steady call.
    denoise_cfa_gpu(raw, selected, cfg)
    cp.cuda.Stream.null.synchronize()
    start = time.perf_counter()
    cpu = denoise_cfa(raw, selected, cfg)
    cpu_s = time.perf_counter() - start
    start = time.perf_counter()
    gpu = denoise_cfa_gpu(raw, selected, cfg)
    cp.cuda.Stream.null.synchronize()
    gpu_s = time.perf_counter() - start
    start = time.perf_counter()
    tiled = denoise_cfa_tiled(raw, selected, cfg, tile_size_raw=(64, 64), backend="gpu")
    cp.cuda.Stream.null.synchronize()
    tiled_s = time.perf_counter() - start
    print(
        json.dumps(
            {
                "seed": 20261212,
                "shape": list(image.shape),
                "config": cfg.__dict__,
                "cpu_seconds": cpu_s,
                "gpu_seconds_warm": gpu_s,
                "gpu_tiled_seconds_warm": tiled_s,
                "max_abs_cpu_gpu": float(np.max(np.abs(cpu["image"] - gpu["image"]))),
                "max_abs_cpu_gpu_tiled": float(np.max(np.abs(cpu["image"] - tiled["image"]))),
                "gpu_pool_allocated_bytes": gpu.get("gpu_pool_allocated_bytes"),
                "gpu_tiled_max_pool_allocated_bytes": tiled["tiling"][
                    "max_gpu_pool_allocated_bytes"
                ],
                "gpu_name": cp.cuda.runtime.getDeviceProperties(0)["name"].decode(),
                "cupy_version": cp.__version__,
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
