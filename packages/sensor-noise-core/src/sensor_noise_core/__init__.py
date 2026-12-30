"""Shared, UI-independent CFA noise domain and manifest contract."""

from sensor_noise_core.blind import BlindConfig, estimate_blind
from sensor_noise_core.chart import ChartConfig, characterize_chart
from sensor_noise_core.contract import (
    NoiseContractError,
    canonical_model_hash,
    validate_noise_block,
)
from sensor_noise_core.diagnostics import compare_noise
from sensor_noise_core.domain import CfaLayout, NoiseCoefficients, RawDomain, phase_masks
from sensor_noise_core.external import transport_external_profile
from sensor_noise_core.resolve import ResolveOptions, manifest_compatibility, resolve_noise_model
from sensor_noise_core.restoration import NlmConfig, denoise_cfa, denoise_cfa_tiled
from sensor_noise_core.serialization import dumps_noise_block, loads_noise_block
from sensor_noise_core.types import AcquisitionMetadata, NoiseStatus, PatchROI, RawNoiseInput

__all__ = [
    "CfaLayout",
    "NoiseCoefficients",
    "RawDomain",
    "NoiseContractError",
    "canonical_model_hash",
    "phase_masks",
    "validate_noise_block",
    "AcquisitionMetadata",
    "NoiseStatus",
    "PatchROI",
    "RawNoiseInput",
    "dumps_noise_block",
    "loads_noise_block",
    "ChartConfig",
    "characterize_chart",
    "BlindConfig",
    "estimate_blind",
    "ResolveOptions",
    "manifest_compatibility",
    "resolve_noise_model",
    "NlmConfig",
    "denoise_cfa",
    "denoise_cfa_tiled",
    "compare_noise",
    "transport_external_profile",
]
