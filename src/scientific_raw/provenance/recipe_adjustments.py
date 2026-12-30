"""Validate stored chart corrections before they can be transferred."""

from __future__ import annotations

import math
from typing import Any


def _positive_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def validate_recipe_adjustments(
    adjustments: dict[str, Any], *, source_sha256: str, manifest_sha256: str | None
) -> None:
    """Reject missing, stale or contradictory evidence without modifying session state."""
    allowed = {"neutral", "tone_nodes", "exposure_gain", "wb_evidence", "tone_evidence"}
    if set(adjustments) != allowed:
        raise ValueError("The recipe does not contain the complete set of chart adjustments")
    neutral = adjustments["neutral"]
    nodes = adjustments["tone_nodes"]
    gain = adjustments["exposure_gain"]
    if neutral is not None and (
        not isinstance(neutral, (list, tuple))
        or len(neutral) != 3
        or not all(_positive_number(x) for x in neutral)
    ):
        raise ValueError("Invalid chart neutral")
    if nodes is not None:
        if (
            not isinstance(nodes, (list, tuple))
            or len(nodes) != 2
            or not all(isinstance(part, (list, tuple)) for part in nodes)
            or len(nodes[0]) != len(nodes[1])
            or len(nodes[0]) < 2
        ):
            raise ValueError("Invalid tone nodes")
        if not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for part in nodes
            for v in part
        ):
            raise ValueError("Non-finite tone nodes")
        if any(a >= b for a, b in zip(nodes[0], nodes[0][1:], strict=False)):
            raise ValueError("The input nodes must be increasing")
    if gain is not None and not _positive_number(gain):
        raise ValueError("Invalid tone gain")
    if nodes is not None and gain is not None:
        raise ValueError("The tone curve and gain cannot be active at the same time")
    for kind, active, evidence in (
        ("wb", neutral is not None, adjustments["wb_evidence"]),
        ("tone", nodes is not None or gain is not None, adjustments["tone_evidence"]),
    ):
        if not active:
            if evidence is not None:
                raise ValueError(f"{kind} evidence without an active adjustment")
            continue
        if (
            not isinstance(evidence, dict)
            or evidence.get("capture_sha256") != source_sha256
            or evidence.get("manifest_sha256") != manifest_sha256
        ):
            raise ValueError(f"{kind} evidence is incompatible with the CAL or original capture")
        if kind == "wb" and evidence.get("neutral") != list(neutral):
            raise ValueError("The neutral does not match its evidence")
        if kind == "tone":
            if gain is not None:
                if evidence.get("model") != "scalar_gain" or evidence.get("gain") != gain:
                    raise ValueError("The gain does not match its evidence")
            elif evidence.get("nodes") != [list(nodes[0]), list(nodes[1])]:
                raise ValueError("The curve does not match its evidence")
