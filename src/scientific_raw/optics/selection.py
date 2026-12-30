"""What each optical correction would use with the current settings. No Qt, never connects.

The panel and MCP ask the same question here, so they cannot disagree on whether there is
something to apply.
"""

from __future__ import annotations

from copy import copy
from typing import Any

from scientific_raw.optics.cal_lens import CAL_LENS_ID
from scientific_raw.optics.lens_manual import MANUAL_PARAMS

# Demosaicing methods whose invalid-mask support is verified for the CFA correction.
LCA_DEMOSAICING = ("bilinear", "malvar2004")

_WANTED = {"catalog": ("profile",), "cal": ("cal",), "auto": ("cal", "profile")}
_VIGNETTING = ("lens_vig_1", "lens_vig_2")


# The choices of the two source selectors of the panel.
ABERRATION_SOURCES = ("off", "auto", "profile", "cal", "manual")
DISTORTION_SOURCES = ("off", "profile", "cal", "manual")


def aberration_source_parameters(source: str) -> dict[str, Any]:
    """Parameters that choosing this aberration source sets."""
    values: dict[str, Any] = {
        "lca_enabled": source in ("auto", "manual"),
        "lens_tca": source in ("profile", "cal"),
    }
    if values["lca_enabled"]:
        values["lca_method"] = source
    elif values["lens_tca"]:
        values["tca_source"] = "catalog" if source == "profile" else "cal"
    return values


def set_distortion_source(params: Any, source: str) -> None:
    """Change the geometry source without moving the aberration with it."""
    if params.tca_source == "lens_source":
        params.tca_source = params.lens_source if params.lens_source != "manual" else "auto"
    params.lens_source = source


def distortion_source_parameters(params: Any, source: str) -> dict[str, Any]:
    """Parameters that choosing this distortion and vignetting source sets."""
    values: dict[str, Any] = {
        "lens_distortion": source != "off",
        "lens_vignetting": source != "off",
    }
    if source != "off":
        moved = copy(params)
        set_distortion_source(moved, "catalog" if source == "profile" else source)
        values.update(lens_source=moved.lens_source, tca_source=moved.tca_source)
    return values


def set_optics_apply(params: Any, tab: str, value: bool) -> None:
    """Turn one tab (``aberration`` or ``distortion``) on or off; the other keeps its state."""
    setattr(params, f"{tab}_apply", bool(value))
    params.lens_enabled = bool(params.aberration_apply or params.distortion_apply)


def applied_lens_components(
    *,
    distortion: bool,
    chromatic: bool,
    vignetting: bool,
    aberration_apply: bool,
    distortion_apply: bool,
) -> list[str]:
    """Lens-data components to correct: chosen in their tab and applied there."""
    return [
        name
        for name, wanted in (
            ("distortion", distortion and distortion_apply),
            ("chromatic", chromatic and aberration_apply),
            ("vignetting", vignetting and distortion_apply),
        )
        if wanted
    ]


def carries(source: dict[str, Any], name: str) -> bool:
    """True if this source has the component; unknown components count as present."""
    return bool(source["available"]) and (
        source.get("components") is None or name in source["components"]
    )


def lens_offers(status: dict[str, Any], lens_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(profile, cal)``: the database offers nothing until a lens is chosen."""
    chosen = lens_id and lens_id != CAL_LENS_ID
    profile = status["catalog"] if chosen else {"available": False, "components": []}
    return profile, status["cal"]


def aberration_mode(params: Any, profile: dict[str, Any], cal: dict[str, Any]) -> str:
    """``off``, ``auto``, ``manual``, ``profile`` or ``cal``."""
    if params.lca_enabled:
        return str(params.lca_method)
    if not params.lens_tca:
        return "off"
    source = params.lens_source if params.tca_source == "lens_source" else params.tca_source
    offered = {"profile": carries(profile, "chromatic"), "cal": carries(cal, "chromatic")}
    return next((mode for mode in _WANTED.get(source, ()) if offered[mode]), "off")


def distortion_mode(params: Any, profile: dict[str, Any], cal: dict[str, Any]) -> str:
    """``off``, ``manual``, ``profile`` or ``cal`` (distortion and vignetting)."""
    if not (params.lens_distortion or params.lens_vignetting):
        return "off"
    if params.lens_source == "manual":
        return "manual"
    offered = {
        name: carries(source, "distortion") or carries(source, "vignetting")
        for name, source in (("profile", profile), ("cal", cal))
    }
    return next((mode for mode in _WANTED[params.lens_source] if offered[mode]), "off")


def _manual_distortion_is_neutral(params: Any) -> bool:
    for name, (_, _, _, default) in MANUAL_PARAMS.items():
        if name.startswith("lens_center"):  # the centre only acts with another term
            continue
        wanted = params.lens_vignetting if name in _VIGNETTING else params.lens_distortion
        if wanted and getattr(params, name) != default:
            return False
    return True


def optics_selection(params: Any, status: dict[str, Any]) -> dict[str, Any]:
    """Sources in use, whether there is anything to apply and what to watch out for."""
    profile, cal = lens_offers(status, params.lens_id)
    aberration = aberration_mode(params, profile, cal)
    distortion = distortion_mode(params, profile, cal)
    can_apply = aberration != "off" or distortion != "off"
    warnings = []
    if aberration == "manual" and not any(
        getattr(params, f"lca_{name}_{term}") for name in ("red", "blue") for term in (1, 3, 5)
    ):
        warnings.append("MANUAL_ABERRATION_ALL_ZERO")
    if distortion == "manual" and _manual_distortion_is_neutral(params):
        warnings.append("MANUAL_DISTORTION_ALL_ZERO")
    if aberration in ("auto", "manual") and params.demosaicing not in LCA_DEMOSAICING:
        warnings.append("ABERRATION_NEEDS_BILINEAR_OR_MALVAR")
    aberration_applied = bool(params.aberration_apply and aberration != "off")
    distortion_applied = bool(params.distortion_apply and distortion != "off")
    return {
        "aberration": aberration,
        "distortion": distortion,
        "can_apply": can_apply,
        "aberration_applied": aberration_applied,
        "distortion_applied": distortion_applied,
        "applied": aberration_applied or distortion_applied,
        "warnings": warnings,
    }
