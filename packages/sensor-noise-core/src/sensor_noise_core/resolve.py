"""Deterministic source selection and conservative model compatibility."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from sensor_noise_core.blind import BlindConfig, estimate_blind
from sensor_noise_core.chart import ChartConfig, characterize_chart
from sensor_noise_core.contract import (
    NoiseContractError,
    canonical_model_hash,
    validate_noise_block,
)
from sensor_noise_core.domain import PHASES
from sensor_noise_core.external import transport_external_profile
from sensor_noise_core.types import PatchROI, RawNoiseInput


@dataclass(frozen=True)
class ResolveOptions:
    enabled: bool = True
    strength: float = 1.0
    source: Literal["AUTO", "MANIFEST", "EXTERNAL", "CHART", "BLIND", "MANUAL"] = "AUTO"

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("enabled must be boolean")
        if (
            isinstance(self.strength, bool)
            or not isinstance(self.strength, (int, float))
            or not math.isfinite(self.strength)
            or self.strength < 0
        ):
            raise ValueError("strength must be finite and non-negative")
        if self.source not in ("AUTO", "MANIFEST", "EXTERNAL", "CHART", "BLIND", "MANUAL"):
            raise ValueError("invalid noise source")


def manifest_compatibility(raw: RawNoiseInput, block: Any) -> tuple[bool, list[str]]:
    """Check structure, capture identity and CFA domain."""
    try:
        validate_noise_block(block)
    except (NoiseContractError, TypeError, OverflowError):
        return False, ["INVALID_NOISE_CONTRACT"]
    if block["model"] is None or block["status"] not in ("estimated", "spatial_usable"):
        return False, ["NO_NOISE_MODEL"]
    model = block["model"]
    domain = model["domain"]
    reasons = []
    if all(
        model["channels"][phase]["a"] == 0 and model["channels"][phase]["b"] == 0
        for phase in PHASES
    ):
        reasons.append("ZERO_VARIANCE")
    if model["measurement"]["source_capture_sha256"] != raw.capture_sha256:
        reasons.append("CAPTURE_SHA256_MISMATCH")
    if domain["domain_id"] != raw.domain.domain_id:
        reasons.append("DOMAIN_ID_MISMATCH")
    if domain["pattern"] != [list(row) for row in raw.domain.layout.pattern]:
        reasons.append("CFA_PHASE_MISMATCH")
    if any((domain["visible_origin"][i] - raw.domain.visible_origin[i]) % 2 for i in range(2)):
        reasons.append("CFA_ORIGIN_MISMATCH")
    for i, phase in enumerate(PHASES):
        if domain["black_levels_dn"][phase] != raw.domain.black_levels_dn[i]:
            reasons.append("BLACK_LEVEL_MISMATCH")
            break
    for i, phase in enumerate(PHASES):
        if domain["denominators_dn"][phase] != raw.domain.denominators[i]:
            reasons.append("NORMALIZATION_MISMATCH")
            break
    return not reasons, list(dict.fromkeys(reasons))


def _validate_manual(model: Any) -> None:
    if not isinstance(model, dict) or set(model) != {"model_type", "channels"}:
        raise ValueError("manual model must specify model_type and channels")
    if model["model_type"] not in ("gaussian_constant", "poisson_gaussian"):
        raise ValueError("unsupported manual model type")
    channels = model["channels"]
    if not isinstance(channels, dict) or set(channels) != set(PHASES):
        raise ValueError("manual model must specify all four phases")
    for phase in PHASES:
        channel = channels[phase]
        names = (
            {"variance", "usable_range"}
            if model["model_type"] == "gaussian_constant"
            else {"a", "b", "usable_range"}
        )
        if not isinstance(channel, dict) or set(channel) != names:
            raise ValueError("invalid manual phase")
        for field in names - {"usable_range"}:
            value = channel[field]
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
            ):
                raise ValueError("manual variance parameters must be finite and non-negative")
        interval = channel["usable_range"]
        if (
            not isinstance(interval, list)
            or len(interval) != 2
            or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                for v in interval
            )
            or interval[0] < 0
            or interval[0] >= interval[1]
        ):
            raise ValueError("manual usable range must be finite, non-negative and increasing")


def resolve_noise_model(
    raw: RawNoiseInput,
    *,
    manifest: dict | None = None,
    current_rois: list[PatchROI] | None = None,
    manual_model: dict | None = None,
    external_profile: dict | None = None,
    options: ResolveOptions = ResolveOptions(),
    chart_config: ChartConfig = ChartConfig(),  # noqa: B008 - frozen dataclass
    blind_config: BlindConfig = BlindConfig(),  # noqa: B008 - frozen dataclass
    cancelled: Callable[[], bool] | None = None,
) -> dict:
    """Select source in priority order, retaining every attempt and bypass reason."""
    if not isinstance(options, ResolveOptions):
        raise ValueError("validated ResolveOptions required")
    if not options.enabled or options.strength == 0:
        return {
            "status": "bypass",
            "reason": "DISABLED",
            "source": None,
            "model": None,
            "source_attempts": [],
        }
    if not isinstance(raw, RawNoiseInput):
        raise ValueError("validated raw input required")
    # AUTO: own measurement first, then the camera-generic external profile. Chart/blind estimators stay
    # explicit (CHART/BLIND) because they are diagnostic-only and blind is expensive on full frames.
    order = ("MANIFEST", "EXTERNAL") if options.source == "AUTO" else (options.source,)
    attempts: list[dict] = []
    for source in order:
        if source == "MANUAL":
            try:
                _validate_manual(manual_model)
            except (ValueError, OverflowError):
                attempts.append(
                    {
                        "source": "user_supplied",
                        "status": "rejected",
                        "reasons": ["INVALID_MANUAL_MODEL"],
                    }
                )
                continue
            if all(
                (
                    channel.get("variance", 0) == 0
                    and channel.get("a", 0) == 0
                    and channel.get("b", 0) == 0
                )
                for channel in manual_model["channels"].values()
            ):
                attempts.append(
                    {"source": "user_supplied", "status": "rejected", "reasons": ["ZERO_VARIANCE"]}
                )
                continue
            attempts.append(
                {
                    "source": "user_supplied",
                    "status": "usable",
                    "reasons": ["USER_SUPPLIED_NOT_VALIDATED"],
                }
            )
            return {
                "status": "usable",
                "reason": None,
                "source": "user_supplied",
                "model": copy.deepcopy(manual_model),
                "model_sha256": canonical_model_hash(manual_model),
                "source_attempts": attempts,
            }
        if source == "MANIFEST":
            block = manifest.get("noise_statistics") if isinstance(manifest, dict) else None
            if block is None:
                attempts.append(
                    {"source": "manifest", "status": "unavailable", "reasons": ["NO_NOISE_BLOCK"]}
                )
                continue
            compatible, reasons = manifest_compatibility(raw, block)
            if compatible:
                reasons = ["OBSERVED_RANGE_USED"] if block["status"] == "estimated" else []
                model = copy.deepcopy(block["model"])
                unidentified = [
                    p
                    for p in PHASES
                    if f"NOISE_B_NOT_IDENTIFIED:{p}" in model["validation"]["warnings"]
                ]
                mixed = None
                if unidentified and external_profile is not None:
                    external, info = transport_external_profile(external_profile, raw)
                    if external is None:
                        attempts.append(
                            {
                                "source": "external_adobe",
                                "status": "rejected",
                                "reasons": ["B_SUBSTITUTION_" + r for r in info["reasons"]],
                            }
                        )
                    else:
                        # Intercept b is not identifiable from chart patches that start well above black;
                        # keep the measured slope a and its observed range, take only b from the external profile.
                        for phase in unidentified:
                            model["channels"][phase]["b"] = external["channels"][phase]["b"]
                        reasons = reasons + ["B_FROM_EXTERNAL_ADOBE", *info["warnings"]]
                        mixed = {"b_phases": unidentified, "provenance": info["provenance"]}
                elif unidentified:
                    reasons = reasons + ["B_NOT_IDENTIFIED_NO_EXTERNAL"]
                attempts.append({"source": "manifest", "status": "usable", "reasons": reasons})
                result = {
                    "status": "usable",
                    "reason": None,
                    "source": "manifest_mixed" if mixed else "manifest",
                    "model": model,
                    "model_sha256": canonical_model_hash(model) if mixed else block["model_sha256"],
                    "source_attempts": attempts,
                }
                if mixed:
                    result["mixed"] = mixed
                return result
            attempts.append({"source": "manifest", "status": "rejected", "reasons": reasons})
        elif source == "EXTERNAL":
            if external_profile is None:
                attempts.append(
                    {
                        "source": "external_adobe",
                        "status": "unavailable",
                        "reasons": ["NO_EXTERNAL_PROFILE"],
                    }
                )
                continue
            model, info = transport_external_profile(external_profile, raw)
            if model is None:
                attempts.append(
                    {"source": "external_adobe", "status": "rejected", "reasons": info["reasons"]}
                )
                continue
            attempts.append(
                {
                    "source": "external_adobe",
                    "status": "usable",
                    "reasons": ["EXTERNAL_NOT_MEASURED_ON_CAPTURE", *info["warnings"]],
                }
            )
            return {
                "status": "usable",
                "reason": None,
                "source": "external_adobe",
                "model": model,
                "model_sha256": canonical_model_hash(model),
                "provenance": info["provenance"],
                "source_attempts": attempts,
            }
        elif source == "CHART":
            if not current_rois:
                attempts.append(
                    {
                        "source": "chart_current",
                        "status": "unavailable",
                        "reasons": ["NO_CURRENT_ROIS"],
                    }
                )
                continue
            if any(roi.capture_sha256 != raw.capture_sha256 for roi in current_rois):
                attempts.append(
                    {
                        "source": "chart_current",
                        "status": "rejected",
                        "reasons": ["ROI_CAPTURE_UNVERIFIED"],
                    }
                )
                continue
            try:
                candidate = characterize_chart(raw, current_rois, chart_config, cancelled=cancelled)
            except InterruptedError:
                raise
            except MemoryError:
                raise
            except Exception as exc:
                attempts.append(
                    {
                        "source": "chart_current",
                        "status": "error",
                        "reasons": ["ESTIMATOR_ERROR_" + type(exc).__name__.upper()],
                    }
                )
                continue
            attempts.append(
                {
                    "source": "chart_current",
                    "status": candidate["status"],
                    "reasons": ["MODEL_DIAGNOSTIC_ONLY"],
                    "diagnostic": candidate,
                }
            )
        else:
            try:
                candidate = estimate_blind(raw, blind_config, cancelled=cancelled)
            except InterruptedError:
                raise
            except MemoryError:
                raise
            except Exception as exc:
                attempts.append(
                    {
                        "source": "blind",
                        "status": "error",
                        "reasons": ["ESTIMATOR_ERROR_" + type(exc).__name__.upper()],
                    }
                )
                continue
            attempts.append(
                {
                    "source": "blind",
                    "status": candidate["status"],
                    "reasons": ["MODEL_DIAGNOSTIC_ONLY"],
                    "diagnostic": candidate,
                }
            )
    return {
        "status": "bypass",
        "reason": "NO_RELIABLE_NOISE_MODEL",
        "source": None,
        "model": None,
        "source_attempts": attempts,
    }
