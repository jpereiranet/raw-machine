"""Options of each demosaicing method: what the window offers and what MCP accepts.

Each default is the one the engine uses when the option is absent, so the window, MCP and
the command line develop alike.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError


@dataclass(frozen=True)
class Option:
    kind: str  # "bool", "int", "float" or "array"
    default: Any  # None: the engine works it out
    minimum: float | None = None
    maximum: float | None = None
    nullable: bool = False  # None removes the option, so the engine default applies
    shape: tuple[int, ...] = ()


def _int(default: int, low: int, high: int) -> Option:
    return Option("int", default, low, high)


def _float(default: float, low: float, high: float) -> Option:
    return Option("float", default, low, high)


DEMOSAIC_OPTIONS: dict[str, dict[str, Option]] = {
    "malvar2004": {},
    "bilinear": {},
    "superpixel": {"strict": Option("bool", True)},
    "menon2007": {"refining": Option("bool", True)},
    "mlri": {"radius": _int(2, 1, 8), "regularization": _float(1e-10, 0.0, 1.0)},
    "dlmmse2005": {
        "sigma": _float(2.0, 0.1, 10.0),
        # Absent or None: estimated from the image.
        "noise_variance": Option("float", None, 0.0, 1.0, nullable=True),
    },
    "ari": {"iterations": _int(2, 1, 20), "regularization": _float(1e-10, 0.0, 1.0)},
    "dcb": {"iterations": _int(1, 0, 10)},
    "ahd": {  # not in the window
        "auxiliary_matrix": Option("array", None, nullable=True, shape=(3, 3)),
        "auxiliary_white": Option("array", None, nullable=True, shape=(3,)),
    },
    "vng4": {"k1": _float(1.5, 0.1, 10.0), "k2": _float(0.5, 0.0, 10.0)},
}


def _invalid(name: str, message: str) -> ScientificRawError:
    return ScientificRawError(ErrorCode.INVALID_PARAMETER, message, details={"option": name})


def check_options(algorithm: str, options: dict[str, Any]) -> None:
    """Reject names the method does not take and values it cannot use. Changes nothing."""
    known = DEMOSAIC_OPTIONS.get(algorithm, {})
    for name, value in options.items():
        spec = known.get(name)
        if spec is None:
            accepted = ", ".join(known) or "none"
            raise _invalid(name, f"'{algorithm}' has no option '{name}' (accepted: {accepted}).")
        if value is None:
            if spec.nullable:
                continue
            raise _invalid(name, f"Option '{name}' cannot be null.")
        if spec.kind == "bool":
            valid = isinstance(value, bool)
        elif spec.kind == "int":
            valid = type(value) is int
        elif spec.kind == "float":
            valid = isinstance(value, (int, float)) and not isinstance(value, bool)
        else:
            try:
                array = np.asarray(value, dtype=float)
            except (TypeError, ValueError):
                array = np.empty(0)
            valid = array.shape == spec.shape and bool(np.isfinite(array).all())
        if not valid:
            raise _invalid(name, f"Option '{name}' of '{algorithm}' has the wrong type or shape.")
        if spec.minimum is not None and spec.maximum is not None:
            if not spec.minimum <= value <= spec.maximum:
                raise _invalid(
                    name,
                    f"Option '{name}' must be between {spec.minimum} and {spec.maximum}.",
                )


def effective_options(algorithm: str, options: dict[str, Any]) -> dict[str, Any]:
    """What the engine will use: the chosen values over its own defaults."""
    defaults = {name: spec.default for name, spec in DEMOSAIC_OPTIONS.get(algorithm, {}).items()}
    return {**defaults, **options}


def describe_options() -> dict[str, dict[str, dict[str, Any]]]:
    """JSON description of every method, for discovery."""
    return {
        algorithm: {
            name: {
                "type": spec.kind,
                "default": spec.default,
                "minimum": spec.minimum,
                "maximum": spec.maximum,
                "nullable": spec.nullable,
                **({"shape": list(spec.shape)} if spec.shape else {}),
            }
            for name, spec in options.items()
        }
        for algorithm, options in DEMOSAIC_OPTIONS.items()
    }
