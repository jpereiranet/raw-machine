"""Which tone sources can serve the active color source. Never opens a connection.

A development takes its tone curve from one place: the active color profile
(``apply_tone_curve``) or the chart of the capture (``chart_tone_nodes`` /
``chart_exposure_gain``). This module says which of them can be offered.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from scientific_raw.core.errors import ScientificRawError

TONE_SOURCES = ("off", "profile", "pchip", "scalar_gain")
CHART_TONE_SOURCES = ("pchip", "scalar_gain")


def _stamp(path: Path | None) -> tuple[str, int] | None:
    if path is None:
        return None
    try:
        return str(path), Path(path).stat().st_mtime_ns
    except OSError:
        return str(path), 0


@lru_cache(maxsize=8)
def _profile_reason(
    manifest: tuple[str, int] | None,
    profile: tuple[str, int] | None,
    color_source: str,
    make: str | None,
    model: str | None,
    mode: str,
) -> str | None:
    """``None`` when the active profile delivers a tone curve, else why it does not."""
    from scientific_raw.workflows.pipeline import _resolve_profile_inputs

    sensor = None
    if color_source == "catalog":
        sensor = SimpleNamespace(camera_make=make, camera_model=model)
        manifest = profile = None  # only the color comes from the database
    try:
        definition = _resolve_profile_inputs(
            Path(manifest[0]) if manifest else None,
            Path(profile[0]) if profile else None,
            sensor=sensor,
            mode=mode,
            color_source=color_source,
        )[2]
    except (ScientificRawError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return "PROFILE_NOT_USABLE"
    if definition is None:
        return "NO_PROFILE"
    if not definition.has_non_identity_tone_curve:
        return "NO_TONE_CURVE"
    if definition.tone_curve is None:
        return "CURVE_NOT_DELIVERED"
    return None


def tone_source_status(
    manifest_path: Path | None, profile_path: Path | None, report: Any, color_source: str, mode: str
) -> dict[str, dict[str, Any]]:
    """``{source: {"available", "reason"}}`` for the values of ``TONE_SOURCES``.

    The chart sources need a measurement, which the estimate button reports on its own.
    """
    reason = _profile_reason(
        _stamp(manifest_path),
        _stamp(profile_path),
        color_source,
        getattr(report, "camera_make", None),
        getattr(report, "camera_model", None),
        mode,
    )
    status = {source: {"available": True, "reason": None} for source in TONE_SOURCES}
    status["profile"] = {"available": reason is None, "reason": reason}
    return status


def active_tone_source(
    apply_tone_curve: bool, chart_tone_nodes: Any, chart_exposure_gain: float | None
) -> str:
    """The source the next development will use."""
    if apply_tone_curve:
        return "profile"
    if chart_exposure_gain is not None:
        return "scalar_gain"
    if chart_tone_nodes is not None:
        return "pchip"
    return "off"
