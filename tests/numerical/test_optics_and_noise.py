"""Unit and numerical tests for H09 (optics LCA and Poisson-Gaussian noise)."""

import json
from pathlib import Path

import numpy as np
import pytest

from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    ErrorCode,
    Geometry,
    ImageBuffer,
    Layout,
    ProcessingContext,
    ScientificRawError,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.noise import (
    CfaNoiseAwareDenoiseOperator,
    PoissonGaussianModel,
    compute_patch_noise_stats,
    compute_uncertainty_map,
    estimate_poisson_gaussian_from_samples,
    propagate_diagonal_rgb_variance,
    propagate_linear_transform_covariance,
)
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
)


def _cfa_buffer(cfa: np.ndarray) -> ImageBuffer:
    h, w = cfa.shape
    return ImageBuffer(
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
    )


def test_h09_poisson_gaussian_scaling_manifest_and_covariance() -> None:
    manifest = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert PoissonGaussianModel.from_manifest(manifest) is None

    model = PoissonGaussianModel(a=0.002, b=1e-5)
    # Handles negative signals cleanly without NaN
    vars_neg = model.variance(np.array([-0.05, 0.0, 0.5]))
    assert np.all(np.isfinite(vars_neg))
    assert vars_neg[0] == pytest.approx(1e-5)
    assert vars_neg[2] == pytest.approx(0.002 * 0.5 + 1e-5)

    # Unit scaling law: s' = k*s => a' = k*a, b' = k^2*b => Var'(k*s) = k^2 * Var(s)
    k = 3827.0
    scaled = model.rescale(k, new_signal_domain="linear_cfa_dn")
    assert scaled.variance(0.5 * k) == pytest.approx((k * k) * model.variance(0.5))

    # Estimation from synthetic noisy patches
    rng = np.random.default_rng(11)
    means = [0.1, 0.3, 0.6, 0.9]
    obs_means = []
    obs_vars = []
    for mu in means:
        sigma = float(np.sqrt(0.004 * mu + 2e-5))
        patch = mu + rng.normal(0.0, sigma, size=4000)
        stats = compute_patch_noise_stats(patch)
        obs_means.append(stats.mean)
        obs_vars.append(stats.variance)
    fitted = estimate_poisson_gaussian_from_samples(obs_means, obs_vars)
    assert fitted.application_policy == "diagnostic_only"
    assert fitted.temporal_noise_isolated is False
    assert fitted.a == pytest.approx(0.004, abs=5e-4)
    assert fitted.b == pytest.approx(2e-5, abs=2e-4)

    # Covariance propagation through 3x3 matrix
    mat = np.array([[2.0, 0.2, -0.1], [0.5, 1.1, -0.3], [0.0, -0.2, 1.3]])
    cov_in = np.diag([1e-4, 2e-4, 3e-4])
    cov_out = propagate_linear_transform_covariance(cov_in, mat)
    np.testing.assert_allclose(cov_out, mat @ cov_in @ mat.T, atol=1e-15)
    cov_diag = propagate_diagonal_rgb_variance(np.array([1e-4, 2e-4, 3e-4]), mat)
    np.testing.assert_allclose(cov_diag, cov_out, atol=1e-15)


def test_h09_denoising_disabled_by_default_and_works_when_authorized() -> None:
    pattern = BAYER_PATTERNS["GBRG"]
    rng = np.random.default_rng(5)
    clean = np.full((24, 24), 0.4, dtype=np.float64)
    noisy = clean + rng.normal(0.0, 0.02, size=clean.shape)
    buf = _cfa_buffer(noisy)
    model = PoissonGaussianModel(a=0.0, b=0.02**2)

    unc = compute_uncertainty_map(buf, model)
    np.testing.assert_allclose(unc, 0.02, atol=1e-12)

    op = CfaNoiseAwareDenoiseOperator()
    with pytest.raises(ScientificRawError) as exc_strict:
        op.execute(
            buf,
            {"visible_pattern": pattern, "noise_model": model},
            ProcessingContext(mode="strict"),
        )
    assert exc_strict.value.code == ErrorCode.CORRECTION_NOT_AUTHORIZED

    res = op.execute(
        buf,
        {
            "visible_pattern": pattern,
            "noise_model": model,
            "radius": 2,
            "strength": 1.5,
            "authorized": True,
        },
        ProcessingContext(mode="strict"),
    )
    std_before = float(np.std(noisy))
    std_after = float(np.std(res.buffer.data))
    assert std_after < std_before * 0.6
    # Original buffer remains completely untouched
    assert float(np.std(buf.data)) == pytest.approx(std_before)
