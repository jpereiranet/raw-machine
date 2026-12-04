"""Poisson-Gaussian noise model with unit-scaling law (H09.2, CAL contract §3.5)."""

from __future__ import annotations

from typing import Any, Literal

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import StrictModel


class PoissonGaussianModel(StrictModel):
    """Signal-dependent shot + signal-independent read noise model: Var(s) = a*max(s, 0) + b."""

    a: float
    b: float
    signal_domain: str = "linear_cfa_normalized"
    model_id: str = "single_capture_patch_variance_fit"
    temporal_noise_isolated: bool = False
    application_policy: Literal["diagnostic_only", "verified"] = "diagnostic_only"

    def variance(self, signal: np.ndarray | float) -> np.ndarray:
        """Evaluate variance Var(s) = a * max(s, 0) + b in float64 without NaN on negatives."""
        if self.a < 0.0 or self.b < 0.0:
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                f"Poisson-Gaussian parameters must be >= 0 (got a={self.a}, b={self.b})",
            )
        s = np.asarray(signal, dtype=np.float64)
        return self.a * np.maximum(s, 0.0) + self.b

    def std(self, signal: np.ndarray | float) -> np.ndarray:
        """Evaluate standard deviation sqrt(Var(s)) in float64."""
        return np.sqrt(self.variance(signal))

    def rescale(
        self, scale_k: float, *, new_signal_domain: str | None = None
    ) -> PoissonGaussianModel:
        """Rescale parameters under s' = k * s: a' = k * a, b' = k^2 * b (NUM-003)."""
        if not np.isfinite(scale_k) or scale_k <= 0.0:
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                f"Scale factor k must be finite and > 0, got {scale_k}",
            )
        return self.model_copy(
            update={
                "a": float(scale_k * self.a),
                "b": float((scale_k * scale_k) * self.b),
                "signal_domain": new_signal_domain or self.signal_domain,
            }
        )

    @classmethod
    def from_manifest(cls, manifest: dict[str, Any]) -> PoissonGaussianModel | None:
        """Read noise_statistics.model_fit if present; return None if unavailable."""
        ns = manifest.get("noise_statistics")
        if not isinstance(ns, dict):
            return None
        if ns.get("status") in ("not_requested", "unavailable", "not_established"):
            return None
        fit = ns.get("model_fit")
        if not isinstance(fit, dict):
            return None
        if "a" not in fit or "b" not in fit:
            return None
        return cls(
            a=float(fit["a"]),
            b=float(fit["b"]),
            signal_domain=str(fit.get("signal_domain", "linear_cfa_normalized")),
            model_id=str(fit.get("model_id", "single_capture_patch_variance_fit")),
            temporal_noise_isolated=bool(ns.get("temporal_noise_isolated", False)),
            application_policy=(
                "verified" if ns.get("application_policy") == "verified" else "diagnostic_only"
            ),
        )
