"""OTLP/JSON encoding of one log record per line (see the evidence specification, section 5)."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from enum import IntEnum
from pathlib import PurePath
from typing import Any

from metron_evidence.redaction import REDACTED, Redactor, is_secret_key

SPEC_VERSION = "0.1"
SCOPE_NAME = "metron.evidence"

_MAX_ITEMS = 100
_MAX_DEPTH = 6
_INT64 = 2**63


class Severity(IntEnum):
    DEBUG = 5
    INFO = 9
    WARN = 13
    ERROR = 17
    FATAL = 21


def any_value(value: Any, redactor: Redactor, depth: int = 0) -> dict[str, Any]:
    """Encode a Python value as a redacted OTLP ``AnyValue``."""
    # NumPy scalars and arrays, without depending on NumPy.
    if type(value).__module__ == "numpy":
        if getattr(value, "size", 1) > _MAX_ITEMS:
            return {"stringValue": f"<array shape={value.shape}>"}
        value = value.tolist()
    if value is None:
        return {}
    if isinstance(value, bool):
        return {"boolValue": value}
    if isinstance(value, int):
        number = int(value)
        if -_INT64 <= number < _INT64:
            return {"intValue": str(number)}
        return {"stringValue": str(number)}
    if isinstance(value, float):
        if math.isfinite(value):
            return {"doubleValue": float(value)}
        return {"stringValue": "NaN" if math.isnan(value) else f"{value:+}".replace("inf", "Inf")}
    if isinstance(value, (str, PurePath)):
        return {"stringValue": redactor.text(str(value))}
    if depth < _MAX_DEPTH:
        if isinstance(value, Mapping):
            return {"kvlistValue": {"values": key_values(value, redactor, depth + 1)}}
        if isinstance(value, (list, tuple, set, frozenset)):
            if len(value) > _MAX_ITEMS:
                return {"stringValue": f"<{len(value)} items>"}
            return {"arrayValue": {"values": [any_value(v, redactor, depth + 1) for v in value]}}
    return {"stringValue": redactor.text(str(value))}


def key_values(
    mapping: Mapping[Any, Any], redactor: Redactor, depth: int = 0
) -> list[dict[str, Any]]:
    encoded = []
    for key, value in mapping.items():
        name = str(key)
        if is_secret_key(name):
            encoded.append({"key": name, "value": {"stringValue": REDACTED}})
        else:
            encoded.append({"key": name, "value": any_value(value, redactor, depth)})
    return encoded


def encode_line(resource: list[dict[str, Any]], record: dict[str, Any]) -> str:
    """One complete ``LogsData`` object holding one record, without the line separator."""
    payload = {
        "resourceLogs": [
            {
                "resource": {"attributes": resource},
                "scopeLogs": [
                    {
                        "scope": {"name": SCOPE_NAME, "version": SPEC_VERSION},
                        "logRecords": [record],
                    }
                ],
            }
        ]
    }
    return json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def python_value(value: Mapping[str, Any]) -> Any:
    """Decode an OTLP ``AnyValue``."""
    if "stringValue" in value:
        return value["stringValue"]
    if "intValue" in value:
        return int(value["intValue"])
    if "boolValue" in value:
        return value["boolValue"]
    if "doubleValue" in value:
        return value["doubleValue"]
    if "arrayValue" in value:
        return [python_value(v) for v in value["arrayValue"].get("values", [])]
    if "kvlistValue" in value:
        return attribute_map(value["kvlistValue"].get("values", []))
    return None


def attribute_map(attributes: list[dict[str, Any]]) -> dict[str, Any]:
    return {item["key"]: python_value(item["value"]) for item in attributes}
