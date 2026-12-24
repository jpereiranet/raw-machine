"""Choose the calibration rows for one capture and build its correction.

``select`` returns a plain JSON document holding every number it chose, so a
recipe can be replayed without the catalogue. ``build`` turns it into a
:class:`LensCorrection` for an image size.

Rules: Adobe before Lensfun, per correction, camera-specific profiles first.
Focal length is interpolated between calibrated points and never extrapolated.
Vignetting is interpolated in aperture stops and held at the ends of its range.
Without a focus distance the farthest calibration is used.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from .model import BlendedMap, BlendedVignetting, LensCorrection
from .providers import Image, UnsupportedProfileError, chromatic, distortion, vignetting

COMPONENTS = ("distortion", "chromatic", "vignetting")
SOURCE_RANK = {"user": 0, "adobe_lcp": 1, "lensfun": 2}
FOCAL_TOLERANCE = 0.02
_PROFILE_KEYS = (
    "id",
    "source",
    "sensor_crop_factor",
    "aspect_ratio",
    "profile_name",
    "camera_specific",
)


class _Unavailable(Exception):
    pass


def _bracket(value: float, points: Sequence[float], scale=lambda v: v) -> list[tuple[float, float]]:
    """``[(weight, point)]`` around ``value``; held at the ends."""
    points = sorted(set(points))
    if value <= points[0]:
        return [(1.0, points[0])]
    if value >= points[-1]:
        return [(1.0, points[-1])]
    high = next(p for p in points if p >= value)
    low = max(p for p in points if p <= value)
    if high == low:
        return [(1.0, low)]
    t = (scale(value) - scale(low)) / (scale(high) - scale(low))
    return [(1.0 - t, low), (t, high)]


def _nearest_focus(rows: list[Mapping], focus_m: float | None) -> list[Mapping]:
    distances = {r.get("focus_distance_m") for r in rows} - {None}
    if not distances:
        return rows
    if focus_m is None:
        chosen = max(distances)
    else:
        chosen = min(distances, key=lambda d: abs(1.0 / d - 1.0 / focus_m))
    return [r for r in rows if r.get("focus_distance_m") == chosen]


def _interpolate(value: float, pairs: list[tuple[float, float]]) -> float:
    table = dict(pairs)
    return sum(w * table[p] for w, p in _bracket(value, list(table)))


def _reference(profile: Mapping, row: Mapping) -> dict:
    """The distortion row that gives the focal length in pixels for ``row``."""
    rows = profile.get("distortion") or []
    if profile["source"] == "lensfun":
        focal = float(row["focal_mm"])
        real = (
            _interpolate(focal, [(float(r["focal_mm"]), float(r["real_focal_mm"])) for r in rows])
            if rows
            else focal
        )
        return {"real_focal_mm": real}
    same_focal = [r for r in rows if math.isclose(r["focal_mm"], row["focal_mm"], rel_tol=1e-3)]
    if not same_focal:
        raise _Unavailable("NO_REFERENCE_ROW")
    best = _nearest_focus(same_focal, row.get("focus_distance_m"))[0]
    return {k: best[k] for k in ("fx_norm", "fy_norm", "cx_norm", "cy_norm")}


def _rows_at(
    profile: Mapping, component: str, focal: float, aperture: float | None, focus_m: float | None
) -> tuple[list[tuple[float, Mapping]], list[str]]:
    rows = profile.get(component) or []
    if not rows:
        raise _Unavailable("NO_DATA")
    focals = sorted({float(r["focal_mm"]) for r in rows})
    if not focals[0] * (1 - FOCAL_TOLERANCE) <= focal <= focals[-1] * (1 + FOCAL_TOLERANCE):
        raise _Unavailable("FOCAL_OUT_OF_RANGE")
    notes, chosen = [], []
    for focal_weight, point in _bracket(focal, focals):
        here = _nearest_focus([r for r in rows if float(r["focal_mm"]) == point], focus_m)
        apertures = [float(r["aperture_fstop"]) for r in here if r.get("aperture_fstop")]
        if component == "vignetting" and apertures:
            if aperture is None:
                raise _Unavailable("APERTURE_UNKNOWN")
            if not min(apertures) / 1.05 <= aperture <= max(apertures) * 1.05:
                notes.append("APERTURE_HELD_AT_END")
            for weight, stop in _bracket(aperture, apertures, math.log2):
                row = next(r for r in here if float(r["aperture_fstop"] or 0) == stop)
                chosen.append((focal_weight * weight, row))
        else:
            target = aperture or (max(apertures) if apertures else 0)
            row = min(here, key=lambda r: abs(float(r.get("aperture_fstop") or 0) - target))
            chosen.append((focal_weight, row))
    if focus_m is None and any(r.get("focus_distance_m") for _, r in chosen):
        notes.append("FOCUS_DISTANCE_UNKNOWN_FARTHEST_USED")
    if len({float(r["focal_mm"]) for _, r in chosen}) > 1:
        notes.append("FOCAL_INTERPOLATED")
    return chosen, sorted(set(notes))


def _maps(part: Mapping, component: str, image: Image):
    profile = part["profile"]
    built = []
    for item in part["rows"]:
        if component == "distortion":
            built.append((item["weight"], distortion(profile, image, item["entry"])))
        elif component == "chromatic":
            built.append(
                (item["weight"], chromatic(profile, image, item["entry"], item["reference"]))
            )
        else:
            built.append(
                (item["weight"], vignetting(profile, image, item["entry"], item["reference"]))
            )
    return built


def select(
    profiles: Sequence[Mapping],
    image: Image,
    *,
    focal_mm: float,
    aperture: float | None = None,
    focus_distance_m: float | None = None,
    components: Sequence[str] = COMPONENTS,
) -> dict:
    """Pick the rows for one capture. Missing corrections are reported, never guessed."""
    ordered = sorted(
        (p for p in profiles if p.get("image_type", "raw") == "raw"),
        key=lambda p: (SOURCE_RANK.get(p["source"], 3), not p.get("camera_specific")),
    )
    chosen: dict = {}
    unavailable: dict = {}
    for component in components:
        if component not in COMPONENTS:
            raise ValueError(f"unknown component: {component!r}")
        reason = "NO_DATA"
        for profile in ordered:
            try:
                rows, notes = _rows_at(profile, component, focal_mm, aperture, focus_distance_m)
                part = {
                    "profile": {k: profile.get(k) for k in _PROFILE_KEYS},
                    "rows": [
                        {
                            "weight": w,
                            "entry": dict(r),
                            **(
                                {}
                                if component == "distortion"
                                else {"reference": _reference(profile, r)}
                            ),
                        }
                        for w, r in rows
                    ],
                    "notes": notes,
                }
                _maps(part, component, image)  # rejects what cannot be applied
            except (_Unavailable, UnsupportedProfileError) as exc:
                reason = str(exc)
                continue
            chosen[component] = part
            break
        else:
            unavailable[component] = reason
    return {
        "crop_factor": image.crop_factor,
        "focal_mm": focal_mm,
        "aperture": aperture,
        "focus_distance_m": focus_distance_m,
        "components": chosen,
        "unavailable": unavailable,
    }


def build(plan: Mapping, width: int, height: int) -> LensCorrection:
    """The correction described by ``select``'s document, for one image size."""
    image = Image(width, height, float(plan["crop_factor"]))
    parts = plan["components"]
    result: dict = {}
    if "distortion" in parts:
        result["distortion"] = BlendedMap(tuple(_maps(parts["distortion"], "distortion", image)))
    if "chromatic" in parts:
        maps = _maps(parts["chromatic"], "chromatic", image)
        result["tca_red"] = BlendedMap(tuple((w, pair[0]) for w, pair in maps))
        result["tca_blue"] = BlendedMap(tuple((w, pair[1]) for w, pair in maps))
    if "vignetting" in parts:
        result["vignetting"] = BlendedVignetting(
            tuple(_maps(parts["vignetting"], "vignetting", image))
        )
    return LensCorrection(**result)
