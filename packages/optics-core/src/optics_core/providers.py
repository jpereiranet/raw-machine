"""Translate lens-profile entries (as served by the profile API) to the common model.

A *profile* is the mapping with ``source`` and ``sensor_crop_factor``; an *entry*
is one row of its ``distortion``, ``chromatic`` or ``vignetting`` list. Picking or
interpolating rows for a focal length, aperture and focus distance is left to the
caller.

``reference`` is the distortion row at the same focal length (and focus distance)
as the TCA or vignetting row: those rows carry no focal length in pixels.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass

from .model import FisheyeMap, Frame, RadialMap, Vignetting

FULL_FRAME_DIAGONAL_MM = math.hypot(36.0, 24.0)


class UnsupportedProfileError(ValueError):
    """The profile cannot be applied faithfully to this image."""


@dataclass(frozen=True)
class Image:
    width: int
    height: int
    crop_factor: float


def _convention(profile: Mapping) -> str:
    """Which provider's equations a profile follows.

    ``user`` profiles (measured by camera-calibrations) use the Adobe convention.
    """
    source = profile["source"]
    return "adobe_lcp" if source == "user" else source


def _terms(entry: Mapping) -> dict:
    terms = entry["native_terms_json"]
    return json.loads(terms) if isinstance(terms, str) else dict(terms)


def _hugin_scale(profile: Mapping, reference: Mapping, aspect: float) -> float:
    """Lensfun's factor from Hugin units to real-focal units, on the calibration sensor."""
    half_mm = (
        FULL_FRAME_DIAGONAL_MM / float(profile["sensor_crop_factor"]) / math.hypot(aspect, 1) / 2
    )
    return float(reference["real_focal_mm"]) / half_mm


def _frame(profile: Mapping, image: Image, reference: Mapping) -> Frame:
    source = _convention(profile)
    if source == "manual":
        half = math.hypot(image.width, image.height) / 2
        return Frame(
            half,
            half,
            image.width / 2 + float(reference["cx"]) * half,
            image.height / 2 + float(reference["cy"]) * half,
        )
    if source == "lensfun":
        # Lensfun units are the real focal length, measured on the sensor.
        diagonal_mm = FULL_FRAME_DIAGONAL_MM / image.crop_factor
        f = float(reference["real_focal_mm"]) * math.hypot(image.width, image.height) / diagonal_mm
        return Frame(f, f, image.width / 2, image.height / 2)
    if source == "adobe_lcp":
        # fx, fy are fractions of the longest side; the centre is a fraction of
        # width and height respectively (the data rules out the longest side).
        ratio = image.crop_factor / float(profile["sensor_crop_factor"])
        if ratio < 0.98:
            raise UnsupportedProfileError(
                "profile was calibrated on a smaller sensor than the image's"
            )
        if abs(ratio - 1.0) <= 0.02:
            ratio = 1.0
        longest = max(image.width, image.height)
        return Frame(
            float(reference["fx_norm"]) * ratio * longest,
            float(reference["fy_norm"]) * ratio * longest,
            (0.5 + (float(reference["cx_norm"]) - 0.5) * ratio) * image.width,
            (0.5 + (float(reference["cy_norm"]) - 0.5) * ratio) * image.height,
        )
    raise UnsupportedProfileError(f"unsupported profile source: {profile['source']!r}")


def distortion(profile: Mapping, image: Image, entry: Mapping) -> RadialMap | FisheyeMap:
    frame = _frame(profile, image, entry)
    model, t = entry["native_model"], _terms(entry)
    key = (_convention(profile), model)
    if key == ("manual", "manual"):
        return RadialMap(
            frame, e=1.0 / t["scale"], k2=t["k1"], k4=t["k2"], k6=t["k3"], p1=t["p1"], p2=t["p2"]
        )
    if key == ("adobe_lcp", "acm"):
        return RadialMap(
            frame,
            k2=t["k1"],
            k4=t.get("k2", 0.0),
            k6=t.get("k3", 0.0),
            p1=t.get("p1", 0.0),
            p2=t.get("p2", 0.0),
        )
    if key == ("adobe_lcp", "acm_fisheye"):
        return FisheyeMap(frame, t["k1"], t.get("k2", 0.0))
    # Lensfun: the ``*_focal`` terms are already rescaled to real-focal units.
    if key == ("lensfun", "ptlens"):
        return RadialMap(frame, k1=t["c_focal"], k2=t["b_focal"], k3=t["a_focal"])
    if key == ("lensfun", "poly3"):
        return RadialMap(frame, k2=t["k1_focal"])
    if key == ("lensfun", "poly5"):
        return RadialMap(frame, k2=t["k1_focal"], k4=t["k2_focal"])
    raise UnsupportedProfileError(f"unsupported distortion model: {key}")


def chromatic(
    profile: Mapping, image: Image, entry: Mapping, reference: Mapping
) -> tuple[RadialMap, RadialMap]:
    """Return the ``(red, blue)`` maps relative to green."""
    frame = _frame(profile, image, reference)
    model, t = entry["native_model"], _terms(entry)
    key = (_convention(profile), model)
    if key == ("adobe_lcp", "acm"):
        return tuple(
            RadialMap(
                frame,
                e=t[f"{c}0"],
                k2=t.get(f"{c}1", 0.0),
                k4=t.get(f"{c}2", 0.0),
                k6=t.get(f"{c}3", 0.0),
            )
            for c in ("alpha", "beta")
        )
    if key == ("lensfun", "linear"):
        return RadialMap(frame, e=t["kr"]), RadialMap(frame, e=t["kb"])
    if key == ("lensfun", "poly3"):
        # Rescaled here from the native terms: the stored ``*_focal`` values used the
        # nominal focal length where Lensfun has no distortion row.
        scale = _hugin_scale(profile, reference, float(profile["aspect_ratio"]))
        return tuple(
            RadialMap(
                frame,
                e=t[f"v{c}"],
                k1=t.get(f"c{c}", 0.0) * scale / t[f"v{c}"],
                k2=t.get(f"b{c}", 0.0) * scale**2 / t[f"v{c}"],
            )
            for c in ("r", "b")
        )
    raise UnsupportedProfileError(f"unsupported TCA model: {key}")


def vignetting(profile: Mapping, image: Image, entry: Mapping, reference: Mapping) -> Vignetting:
    key = (_convention(profile), entry["native_model"])
    if key == ("manual", "manual"):
        a = [float(entry["alpha1"]), float(entry["alpha2"]), 0.0]
    elif key == ("adobe_lcp", "acm"):
        a = [float(entry[f"alpha{i}"]) for i in (1, 2, 3)]
    elif key == ("lensfun", "pa"):
        # Lensfun's ``pa`` rescaling has no aspect-ratio term (aspect 0 -> hypot = 1).
        scale = _hugin_scale(profile, reference, aspect=0.0)
        t = _terms(entry)
        a = [t[f"k{i}"] * scale ** (2 * i) for i in (1, 2, 3)]
    else:
        raise UnsupportedProfileError(f"unsupported vignetting model: {entry['native_model']!r}")
    return Vignetting(_frame(profile, image, reference), *a)
