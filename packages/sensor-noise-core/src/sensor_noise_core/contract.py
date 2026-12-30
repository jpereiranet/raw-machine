"""Versioned noise block validation. Validation never authorizes filtering."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from sensor_noise_core.domain import PHASES, CfaLayout, NoiseCoefficients, RawDomain


class NoiseContractError(ValueError):
    """Malformed or unsupported noise contract."""


def _object(value: Any, keys: set[str], path: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        raise NoiseContractError(f"{path}: expected exactly {sorted(keys)}")
    return value


def _text(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise NoiseContractError(f"{path}: expected non-empty string")
    return value


def _number(value: Any, path: str, *, positive: bool = False) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or (positive and value <= 0)
    ):
        raise NoiseContractError(f"{path}: invalid finite number")
    return float(value)


def _range(value: Any, path: str) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise NoiseContractError(f"{path}: expected two numbers")
    lo, hi = (_number(v, path) for v in value)
    if lo < 0 or lo >= hi:
        raise NoiseContractError(f"{path}: expected 0 <= lower < upper")
    return lo, hi


def _sha(value: Any, path: str) -> None:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise NoiseContractError(f"{path}: expected lowercase SHA-256")


def canonical_model_hash(block: dict[str, Any]) -> str:
    """SHA-256 of the entire noise block excluding only model_sha256."""
    try:
        payload = {key: value for key, value in block.items() if key != "model_sha256"}
        encoded = json.dumps(
            payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (ValueError, TypeError) as exc:
        raise NoiseContractError("model is not canonicalizable JSON") from exc
    return hashlib.sha256(encoded).hexdigest()


def validate_noise_block(block: Any) -> None:
    """Validate the v1 block; callers independently check applicability and authorization.

    The model is null for unavailable/invalid analysis. No legacy format is accepted.
    """
    root = _object(
        block,
        {
            "schema_version",
            "status",
            "application_policy",
            "issues",
            "temporal_noise_isolated",
            "model",
            "model_sha256",
        },
        "noise_statistics",
    )
    if root["schema_version"] not in ("1.0.0", "1.1.0"):
        raise NoiseContractError("unsupported noise schema version")
    status = root["status"]
    policy = root["application_policy"]
    if status not in ("unavailable", "invalid", "insufficient_data", "estimated", "spatial_usable"):
        raise NoiseContractError("invalid status")
    if not isinstance(root["issues"], list) or any(
        not isinstance(w, str) or not w for w in root["issues"]
    ):
        raise NoiseContractError("issues must be a list of non-empty strings")
    if policy not in ("diagnostic_only", "auto_conservative"):
        raise NoiseContractError("invalid application policy")
    if root["temporal_noise_isolated"] is not False:
        raise NoiseContractError("single-capture temporal isolation must be false")
    if policy == "auto_conservative" and status != "spatial_usable":
        raise NoiseContractError("automatic use requires spatial_usable")
    if status in ("unavailable", "invalid", "insufficient_data"):
        if (
            root["model"] is not None
            or root["model_sha256"] is not None
            or policy != "diagnostic_only"
        ):
            raise NoiseContractError("unavailable/invalid block cannot have an applicable model")
        if not root["issues"]:
            raise NoiseContractError("unavailable/invalid block requires a reason")
        return

    model = _object(
        root["model"],
        {
            "model_type",
            "domain",
            "measurement",
            "acquisition",
            "channels",
            "validation",
            "applicability",
        },
        "model",
    )
    if model["model_type"] != "poisson_gaussian":
        raise NoiseContractError("unsupported model type")
    domain = _object(
        model["domain"],
        {
            "domain_id",
            "unit",
            "pattern",
            "visible_origin",
            "black_levels_dn",
            "denominators_dn",
            "black_corrected",
            "white_balance_applied",
            "demosaicing_applied",
        },
        "domain",
    )
    if (
        domain["unit"] != "normalized_linear"
        or domain["black_corrected"] is not True
        or domain["white_balance_applied"] is not False
        or domain["demosaicing_applied"] is not False
    ):
        raise NoiseContractError("unsupported signal domain")
    try:
        pattern = domain["pattern"]
        if not isinstance(pattern, list) or not all(isinstance(row, list) for row in pattern):
            raise ValueError("pattern must be a list of rows")
        layout = CfaLayout(tuple(tuple(row) for row in pattern))
        origin = domain["visible_origin"]
        if (
            not isinstance(origin, list)
            or len(origin) != 2
            or any(type(v) is not int or v < 0 for v in origin)
        ):
            raise ValueError("visible_origin must contain non-negative x and y integers")
        black_levels = _object(domain["black_levels_dn"], set(PHASES), "black_levels_dn")
        for phase in PHASES:
            _number(black_levels[phase], phase)
        denominators = _object(domain["denominators_dn"], set(PHASES), "denominators_dn")
        RawDomain(
            _text(domain["domain_id"], "domain_id"),
            layout,
            tuple(_number(denominators[p], p, positive=True) for p in PHASES),
            tuple(_number(black_levels[p], p) for p in PHASES),
            tuple(origin),
        )
    except (TypeError, ValueError) as exc:
        raise NoiseContractError(f"invalid domain: {exc}") from exc

    measurement = _object(
        model["measurement"],
        {"method", "algorithm_version", "source_capture_sha256", "config_sha256"},
        "measurement",
    )
    _text(measurement["method"], "method")
    _text(measurement["algorithm_version"], "algorithm_version")
    _sha(measurement["source_capture_sha256"], "source_capture_sha256")
    _sha(measurement["config_sha256"], "config_sha256")
    acquisition = _object(
        model["acquisition"],
        {
            "camera_make",
            "camera_model",
            "unit_id",
            "iso",
            "readout_mode",
            "raw_bit_depth",
            "raw_compression",
            "exposure_time_s",
        },
        "acquisition",
    )
    for key in ("camera_make", "camera_model", "unit_id", "readout_mode", "raw_compression"):
        if acquisition[key] is not None:
            _text(acquisition[key], key)
    for key in ("iso", "exposure_time_s"):
        if acquisition[key] is not None:
            _number(acquisition[key], key, positive=True)
    bits = acquisition["raw_bit_depth"]
    if bits is not None and (type(bits) is not int or bits <= 0):
        raise NoiseContractError("raw_bit_depth must be a positive integer or null")

    channels = _object(model["channels"], set(PHASES), "channels")
    for phase in PHASES:
        channel = _object(channels[phase], {"a", "b", "observed_range", "usable_range"}, phase)
        try:
            NoiseCoefficients(_number(channel["a"], phase), _number(channel["b"], phase))
        except ValueError as exc:
            raise NoiseContractError(f"{phase}: {exc}") from exc
        observed = _range(channel["observed_range"], phase)
        if channel["usable_range"] is not None:
            usable = _range(channel["usable_range"], phase)
            if usable[0] < observed[0] or usable[1] > observed[1]:
                raise NoiseContractError(f"{phase}: usable range exceeds observed range")
        elif status == "spatial_usable":
            raise NoiseContractError(f"{phase}: usable range is required")

    validation = _object(
        model["validation"], {"status", "warnings", "independent_evidence_sha256"}, "validation"
    )
    if validation["status"] not in ("measured", "provisional", "validated") or (
        validation["status"] == "measured" and root["schema_version"] != "1.1.0"
    ):
        raise NoiseContractError("invalid validation status")
    if not isinstance(validation["warnings"], list) or any(
        not isinstance(w, str) or not w for w in validation["warnings"]
    ):
        raise NoiseContractError("warnings must be a list of non-empty strings")
    evidence = validation["independent_evidence_sha256"]
    if evidence is not None:
        _sha(evidence, "independent_evidence_sha256")
    if validation["status"] == "validated" and evidence is None:
        raise NoiseContractError("validated status requires an independent evidence hash")
    applicability = _object(
        model["applicability"],
        {"transfer_scope", "iso_policy", "unknown_condition_policy", "extrapolation_policy"},
        "applicability",
    )
    if (
        applicability["transfer_scope"] not in ("same_capture_only", "same_conditions")
        or applicability["iso_policy"] != "exact_match"
        or applicability["unknown_condition_policy"] != "do_not_auto_apply"
        or applicability["extrapolation_policy"] != "do_not_filter"
    ):
        raise NoiseContractError("invalid applicability")
    if applicability["transfer_scope"] == "same_conditions" and validation["status"] != "validated":
        raise NoiseContractError("transfer requires independent validation")
    _sha(root["model_sha256"], "model_sha256")
    if root["model_sha256"] != canonical_model_hash(root):
        raise NoiseContractError("noise model hash mismatch")
