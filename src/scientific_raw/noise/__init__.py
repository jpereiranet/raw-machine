"""Noise statistics, Poisson-Gaussian modeling, covariance propagation, and optional denoising."""

from scientific_raw.noise.covariance import (
    compute_uncertainty_map,
    propagate_diagonal_rgb_variance,
    propagate_linear_transform_covariance,
)
from scientific_raw.noise.denoising import (
    CfaNoiseAwareDenoiseOperator,
    denoise_cfa_same_phase_bilateral,
)
from scientific_raw.noise.poisson_gaussian import PoissonGaussianModel
from scientific_raw.noise.statistics import (
    NoisePatchStats,
    compute_patch_noise_stats,
    estimate_poisson_gaussian_from_samples,
)

__all__ = [
    "CfaNoiseAwareDenoiseOperator",
    "NoisePatchStats",
    "PoissonGaussianModel",
    "compute_patch_noise_stats",
    "compute_uncertainty_map",
    "denoise_cfa_same_phase_bilateral",
    "estimate_poisson_gaussian_from_samples",
    "propagate_diagonal_rgb_variance",
    "propagate_linear_transform_covariance",
]
