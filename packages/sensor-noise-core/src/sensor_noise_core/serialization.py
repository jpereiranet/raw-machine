"""Strict UTF-8 JSON transport for the noise block."""

from __future__ import annotations

import json
from typing import Any

from sensor_noise_core.contract import NoiseContractError, validate_noise_block


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise NoiseContractError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise NoiseContractError(f"non-finite JSON value: {value}")


def loads_noise_block(data: str | bytes) -> dict[str, Any]:
    try:
        result = json.loads(data, object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)
    except (ValueError, TypeError, UnicodeDecodeError) as exc:
        raise NoiseContractError(f"invalid noise JSON: {exc}") from exc
    validate_noise_block(result)
    return result


def dumps_noise_block(block: dict[str, Any]) -> str:
    validate_noise_block(block)
    return json.dumps(
        block, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
