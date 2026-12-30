"""Transport of an external, camera-generic DNG NoiseProfile (Adobe-style) into the CFA domain.

The profile is NOT part of the manifest contract (it lives in the profile database, not in the .cal), so it
never gets a capture hash and never claims to be measured on the current capture. It only enters the resolver
as a candidate with explicit provenance and preconditions.

DNG: N(x)^2 = S*x + O on a signal normalised with (white - black) of the DNG.  Domain here: v = a*x + b on a
signal normalised with RawDomain.denominators.  With g = D_dng / D_ours:  a = S*g,  b = O*g^2.
D_ours comes from declared metadata, never from LibRaw's guessed white level.
"""

from __future__ import annotations

import math
from typing import Any

from sensor_noise_core.domain import PHASES, NoiseCoefficients
from sensor_noise_core.types import RawNoiseInput

DEFAULT_USABLE_RANGE = (0.0, 0.9)
_REQUIRED = {"camera_make", "camera_model", "iso", "dng_denominator_dn", "channels"}
_OPTIONAL = {
    "noise_reduction_applied",
    "mosaic_equivalent_to_dng",
    "source_id",
    "readout_mode",
    "usable_range",
}


def _positive(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and value > 0
    )


def _nonneg(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and value >= 0
    )


def _norm(text: Any) -> str | None:
    return " ".join(text.split()).casefold() if isinstance(text, str) and text.strip() else None


def _channels_by_phase(channels: Any) -> dict[str, tuple[float, float]] | None:
    """Accept R/G/B (G is shared by G1 and G2, as DNG defines it) or R/G1/G2/B."""
    if not isinstance(channels, dict):
        return None
    keys = set(channels)
    if keys == {"R", "G", "B"}:
        mapping = {"R": "R", "G1": "G", "G2": "G", "B": "B"}
    elif keys == set(PHASES):
        mapping = {p: p for p in PHASES}
    else:
        return None
    out = {}
    for phase, key in mapping.items():
        item = channels[key]
        if (
            not isinstance(item, dict)
            or set(item) != {"S", "O"}
            or not _nonneg(item["S"])
            or not _nonneg(item["O"])
        ):
            return None
        out[phase] = (float(item["S"]), float(item["O"]))
    return out


def transport_external_profile(profile: Any, raw: RawNoiseInput) -> tuple[dict | None, dict]:
    """Return (model, info).  model is None when a precondition fails; info always lists reasons.

    model has the manual-model shape {"model_type", "channels": {phase: {a, b, usable_range}}} so it can be
    validated and applied by the same code as a user-supplied model.  Preconditions (all must hold):
    same camera make/model, same ISO (exact), declared denominators, known absence of in-camera noise
    reduction, and a CFA mosaic that is not known to differ from the DNG's.  Unknown optional facts become
    warnings, never silent acceptance.
    """
    reasons: list[str] = []
    warnings: list[str] = []
    info: dict = {"reasons": reasons, "warnings": warnings, "provenance": None}
    if (
        not isinstance(profile, dict)
        or not _REQUIRED <= set(profile)
        or set(profile) - _REQUIRED - _OPTIONAL
    ):
        reasons.append("EXTERNAL_PROFILE_MALFORMED")
        return None, info
    if not _positive(profile["dng_denominator_dn"]) or not _positive(profile["iso"]):
        reasons.append("EXTERNAL_PROFILE_MALFORMED")
        return None, info
    by_phase = _channels_by_phase(profile["channels"])
    if by_phase is None:
        reasons.append("EXTERNAL_PROFILE_MALFORMED")
        return None, info

    acq = raw.acquisition
    for field, mine, theirs in (
        ("MAKE", acq.camera_make, profile["camera_make"]),
        ("MODEL", acq.camera_model, profile["camera_model"]),
    ):
        if _norm(mine) is None:
            reasons.append(f"CAMERA_{field}_UNKNOWN")
        elif _norm(mine) != _norm(theirs):
            reasons.append(f"CAMERA_{field}_MISMATCH")
    if acq.iso is None:
        reasons.append("ISO_UNKNOWN")
    elif float(acq.iso) != float(profile["iso"]):
        reasons.append("ISO_MISMATCH")  # exact_match policy: no ISO interpolation or extrapolation
    mode = profile.get("readout_mode")
    if mode is not None and acq.readout_mode is not None and _norm(mode) != _norm(acq.readout_mode):
        reasons.append("READOUT_MODE_MISMATCH")
    nr = profile.get("noise_reduction_applied")
    if nr is None:
        warnings.append("EXTERNAL_NR_STATE_UNKNOWN")
    elif not _nonneg(nr):
        reasons.append("EXTERNAL_PROFILE_MALFORMED")
    elif nr > 0:
        reasons.append("EXTERNAL_NR_APPLIED")
    equivalent = profile.get("mosaic_equivalent_to_dng")
    if equivalent is None:
        warnings.append("EXTERNAL_MOSAIC_EQUIVALENCE_UNVERIFIED")
    elif equivalent is not True:
        reasons.append("EXTERNAL_MOSAIC_NOT_EQUIVALENT")
    usable = profile.get("usable_range", DEFAULT_USABLE_RANGE)
    if (
        not isinstance(usable, (list, tuple))
        or len(usable) != 2
        or any(not _nonneg(v) for v in usable)
        or usable[0] >= usable[1]
    ):
        reasons.append("EXTERNAL_PROFILE_MALFORMED")
    if reasons:
        return None, info

    channels = {}
    gains = {}
    for index, phase in enumerate(PHASES):
        gain = float(profile["dng_denominator_dn"]) / float(raw.domain.denominators[index])
        gains[phase] = gain
        s, o = by_phase[phase]
        coeff = NoiseCoefficients(s, o).rescaled(gain)  # a*g, b*g^2
        if not (math.isfinite(coeff.a) and math.isfinite(coeff.b)):
            reasons.append("EXTERNAL_TRANSPORT_OVERFLOW")
            return None, info
        channels[phase] = {
            "a": coeff.a,
            "b": coeff.b,
            "usable_range": [float(usable[0]), float(usable[1])],
        }
    if all(c["a"] == 0 and c["b"] == 0 for c in channels.values()):
        reasons.append("ZERO_VARIANCE")
        return None, info
    info["provenance"] = {
        "kind": "external_dng_noise_profile",
        "source_id": profile.get("source_id"),
        "camera_make": profile["camera_make"],
        "camera_model": profile["camera_model"],
        "iso": float(profile["iso"]),
        "dng_denominator_dn": float(profile["dng_denominator_dn"]),
        "transport_gain": gains,
        "measured_on_this_capture": False,
    }
    return {"model_type": "poisson_gaussian", "channels": channels}, info
