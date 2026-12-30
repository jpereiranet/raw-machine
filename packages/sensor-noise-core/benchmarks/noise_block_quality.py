"""Reproducible diagnostic experiment, not a sensor validation or production preset."""

import json

import numpy as np
from sensor_noise_core.chart import ChartConfig, _block


def wilson_95(accepted: int, total: int) -> list[float]:
    """Approximate binomial interval; blocks are independent in this experiment."""
    z = 1.959963984540054
    proportion = accepted / total
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    half = (
        z
        * np.sqrt(proportion * (1 - proportion) / total + z * z / (4 * total * total))
        / denominator
    )
    return [float(max(0, center - half)), float(min(1, center + half))]


def main() -> None:
    rng = np.random.default_rng(20261212)
    cfg = ChartConfig(bootstrap_replicates=0)
    y, x = np.indices((12, 12))
    sigma = 0.01
    # Calibrate on a separate ideal sample, then measure on new samples. The
    # 99th percentile is an experimental operating point, not a production threshold.
    calibration = []
    for _ in range(1000):
        block, _ = _block(0.3 + rng.normal(0, sigma, (12, 12)), np.ones((12, 12), bool), cfg)
        if block is not None:
            calibration.append(
                max(abs(v) for v in block["lag1_correlation"].values() if v is not None)
            )
    threshold = float(np.quantile(calibration, 0.99))
    output = {
        "calibration_blocks": len(calibration),
        "experimental_threshold": threshold,
        "scenarios": {},
    }
    for label, texture_amplitude in (
        ("ideal", 0.0),
        ("texture_sigma", sigma),
        ("texture_2sigma", 2 * sigma),
    ):
        values = {"default": [], "experimental": []}
        for _ in range(500):
            noise = rng.normal(0, sigma, size=(12, 12))
            signal = 0.3 + noise + texture_amplitude * np.sin(2 * np.pi * x / 8)
            for name, options in (
                ("default", cfg),
                (
                    "experimental",
                    ChartConfig(bootstrap_replicates=0, max_abs_lag1_correlation=threshold),
                ),
            ):
                block, _ = _block(signal, np.ones_like(signal, dtype=bool), options)
                if block is not None:
                    values[name].append(block["variance"])
        output["scenarios"][label] = {
            name: {
                "blocks": 500,
                "accepted": len(variances),
                "accepted_fraction": len(variances) / 500,
                "accepted_fraction_wilson_95": wilson_95(len(variances), 500),
                "accepted_variance_bias": float(np.mean(variances) / sigma**2 - 1)
                if variances
                else None,
            }
            for name, variances in values.items()
        }
    print(json.dumps(output, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
