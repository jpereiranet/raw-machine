"""Validate stored chart corrections before they can be transferred."""

from __future__ import annotations

import math
from typing import Any


def _positive_number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)


def validate_recipe_adjustments(adjustments: dict[str, Any], *, source_sha256: str,
                                manifest_sha256: str | None) -> None:
    """Reject missing, stale or contradictory evidence without modifying session state."""
    allowed = {"neutral", "tone_nodes", "exposure_gain", "wb_evidence", "tone_evidence"}
    if set(adjustments) != allowed:
        raise ValueError("La receta no contiene el conjunto completo de ajustes de carta")
    neutral = adjustments["neutral"]
    nodes = adjustments["tone_nodes"]
    gain = adjustments["exposure_gain"]
    if neutral is not None and (not isinstance(neutral, (list, tuple)) or len(neutral) != 3
                                or not all(_positive_number(x) for x in neutral)):
        raise ValueError("Neutral de carta inválido")
    if nodes is not None:
        if (not isinstance(nodes, (list, tuple)) or len(nodes) != 2
                or not all(isinstance(part, (list, tuple)) for part in nodes)
                or len(nodes[0]) != len(nodes[1]) or len(nodes[0]) < 2):
            raise ValueError("Nodos tonales inválidos")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                   for part in nodes for v in part):
            raise ValueError("Nodos tonales no finitos")
        if any(a >= b for a, b in zip(nodes[0], nodes[0][1:])):
            raise ValueError("Los nodos de entrada deben ser crecientes")
    if gain is not None and not _positive_number(gain):
        raise ValueError("Ganancia tonal inválida")
    if nodes is not None and gain is not None:
        raise ValueError("La curva y la ganancia tonal no pueden estar activas a la vez")
    for kind, active, evidence in (("wb", neutral is not None, adjustments["wb_evidence"]),
                                   ("tone", nodes is not None or gain is not None,
                                    adjustments["tone_evidence"])):
        if not active:
            if evidence is not None:
                raise ValueError(f"Evidencia {kind} sin ajuste activo")
            continue
        if (not isinstance(evidence, dict) or evidence.get("capture_sha256") != source_sha256
                or evidence.get("manifest_sha256") != manifest_sha256):
            raise ValueError(f"Evidencia {kind} incompatible con el CAL o captura original")
        if kind == "wb" and evidence.get("neutral") != list(neutral):
            raise ValueError("El neutral no coincide con su evidencia")
        if kind == "tone":
            if gain is not None:
                if evidence.get("model") != "scalar_gain" or evidence.get("gain") != gain:
                    raise ValueError("La ganancia no coincide con su evidencia")
            elif evidence.get("nodes") != [list(nodes[0]), list(nodes[1])]:
                raise ValueError("La curva no coincide con su evidencia")
