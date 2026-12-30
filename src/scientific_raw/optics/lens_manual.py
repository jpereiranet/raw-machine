"""Session parameters of the manual lens correction."""

from __future__ import annotations

from typing import Any

MANUAL_LENS_ID = "manual"

#: parameter -> (optics_core term, minimum, maximum, default)
MANUAL_PARAMS = {
    "lens_k1": ("k1", -0.5, 0.5, 0.0),
    "lens_k2": ("k2", -0.5, 0.5, 0.0),
    "lens_k3": ("k3", -0.5, 0.5, 0.0),
    "lens_p1": ("p1", -0.1, 0.1, 0.0),
    "lens_p2": ("p2", -0.1, 0.1, 0.0),
    "lens_center_x": ("cx", -0.2, 0.2, 0.0),
    "lens_center_y": ("cy", -0.2, 0.2, 0.0),
    "lens_scale": ("scale", 0.7, 1.3, 1.0),
    "lens_vig_1": ("v1", -0.45, 0.45, 0.0),
    "lens_vig_2": ("v2", -0.45, 0.45, 0.0),
}


def manual_values(source: Any) -> dict[str, float]:
    """The optics_core terms of session parameters given as an object or a mapping."""
    get = (
        source.get
        if isinstance(source, dict)
        else lambda name, default: getattr(source, name, default)
    )
    return {
        term: float(get(name, default)) for name, (term, _, _, default) in MANUAL_PARAMS.items()
    }


def parameter_values(terms: dict[str, float]) -> dict[str, float]:
    """Session parameters for ``terms``; raises when one is outside what the controls allow."""
    values = {}
    for name, (term, low, high, _) in MANUAL_PARAMS.items():
        value = round(float(terms[term]), 5)
        if not low <= value <= high:
            raise ValueError(f"{name} = {value} is outside [{low}, {high}]")
        values[name] = value
    return values
