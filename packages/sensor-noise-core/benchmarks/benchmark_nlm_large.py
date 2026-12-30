"""Synthetic CPU/GPU tiled scalability benchmark; no real-camera evidence."""

import argparse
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
    denoise_cfa_tiled,
    resolve_noise_model,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mp", type=int, required=True, choices=(24, 45, 61, 100))
    args = parser.parse_args()
    height, width = {24: (4000, 6000), 45: (5500, 8182), 61: (6400, 9532), 100: (10000, 10000)}[
        args.mp
    ]
    rng = np.random.default_rng(20261212)
    image = rng.normal(0.4, 0.025, (height, width)).astype(np.float32)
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
    results = {}
    output = {}
    for backend in ("cpu", "gpu"):
        start = time.perf_counter()
        result = denoise_cfa_tiled(raw, selected, cfg, tile_size_raw=(1024, 1024), backend=backend)
        if backend == "gpu":
            cp.cuda.Stream.null.synchronize()
        elapsed = time.perf_counter() - start
        output[backend] = result["image"]
        results[backend] = {"seconds": elapsed, "tiling": result["tiling"]}
    max_abs = 0.0
    all_close = True
    # Compare in bounded strips so the metric itself does not allocate another full frame.
    for y in range(0, height, 256):
        a = output["cpu"][y : y + 256]
        b = output["gpu"][y : y + 256]
        max_abs = max(max_abs, float(np.max(np.abs(a - b))))
        all_close = all_close and bool(np.allclose(a, b, atol=2e-6, rtol=1e-5))
    print(
        json.dumps(
            {
                "requested_mp": args.mp,
                "shape": [height, width],
                "seed": 20261212,
                "search_radius_raw": 4,
                "strength": 0.5,
                "tile_size_raw": [1024, 1024],
                "atol": 2e-6,
                "rtol": 1e-5,
                "max_abs_cpu_gpu": max_abs,
                "all_close": all_close,
                "cupy_version": cp.__version__,
                "results": results,
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
