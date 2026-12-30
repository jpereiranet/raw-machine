"""Opt-in lookup of catalogue noise profiles in the camera-profile API.

The workflow layer calls this, never the operator: the selected profile is written into the recipe
parameters, so a run can be replayed without network access. Only the camera make and model are
sent. Access and cache live in ``scientific_raw.catalog``; a loaded recipe brings its own data.

Nothing is interpolated or guessed silently: without one answer for the sensor mode and ISO of the
capture, there is no catalogue profile and the reason is reported. Among several candidates, only
those in the capture's domain and closest to its size are considered; if they still disagree, none
is used.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from scientific_raw.catalog import client
from scientific_raw.catalog.snapshot import noise_section
from scientific_raw.core.buffers import RawFrame

CatalogUnavailable = client.CatalogUnavailable
_MODE_KEY = re.compile(r"^w(\d+)_h(\d+)_cfa\w+?_bps(\d+)_spp1$")
# Active areas reported by LibRaw and by the DNG converter may differ by a few pixels.
_SIZE_TOLERANCE = 0.02
# Catalogue and capture denominators describe the same ADC depth, so they must be close.
_SCALE_LIMITS = (0.8, 1.25)


def fetch_bundle(
    make: str,
    model: str,
    *,
    base_url: str | None = None,
    cache_dir: Path | None = None,
    timeout: float = 15.0,
) -> tuple[dict[str, Any], str]:
    """Return ``(bundle, origin)``; origin is ``cache`` or ``network``."""
    try:
        found = client.fetch(
            client.CAMERA_PATH,
            client.camera_query(make, model),
            client.CONTRACT,
            base_url=base_url,
            cache_dir=cache_dir,
            timeout=timeout,
        )
    except CatalogUnavailable as exc:
        if str(exc) == "CATALOG_NOT_FOUND":
            raise CatalogUnavailable("CATALOG_CAMERA_NOT_FOUND") from exc
        raise
    return found.document, found.origin


def select_noise_profile(
    bundle: dict[str, Any],
    *,
    width: int,
    height: int,
    bit_depth: int,
    iso: float,
    denominator_dn: float,
) -> tuple[dict[str, Any], str]:
    """Return ``(profile, mode_key)`` or raise ``CatalogUnavailable`` with the reason."""
    modes, distance = {}, {}
    for mode in bundle["device"]["sensor_modes"]:
        match = _MODE_KEY.match(mode["mode_key"])
        if not match:
            continue
        mode_width, mode_height, mode_bits = (int(v) for v in match.groups())
        if (
            mode_bits == bit_depth
            and abs(mode_width - width) <= _SIZE_TOLERANCE * width
            and abs(mode_height - height) <= _SIZE_TOLERANCE * height
        ):
            modes[mode["id"]] = mode["mode_key"]
            distance[mode["id"]] = abs(mode_width - width) + abs(mode_height - height)
    if not modes:
        raise CatalogUnavailable("CATALOG_NO_SENSOR_MODE")
    found = [
        p
        for p in bundle["noise"]["profiles"]
        if p["sensor_mode_id"] in modes
        and math.isclose(p["iso"], iso)
        and not p["is_skipped"]
        and p["model_family"] == "affine_variance"
        and p["native_domain"] == "dng_reference_linear"
        and p["sampling_stage"] == "raw_cfa_pre_wb"
        and sorted(c["channel_name"] for c in p["coefficients"]) == ["B", "G", "R"]
        and all(c["is_channel_valid"] for c in p["coefficients"])
    ]
    if not found:
        raise CatalogUnavailable("CATALOG_NO_PROFILE_AT_ISO")
    domains = {d["id"]: d for d in bundle["device"]["raw_domains"]}
    usable, rejected = [], "CATALOG_DOMAIN_UNVERIFIED"
    for candidate in found:
        denominators = set(domains.get(candidate["raw_domain_id"], {}).get("denominator") or ())
        if len(denominators) != 1:
            continue
        value = float(denominators.pop())
        if _SCALE_LIMITS[0] <= value / denominator_dn <= _SCALE_LIMITS[1]:
            usable.append((candidate, value))
        else:
            rejected = "CATALOG_DOMAIN_SCALE_MISMATCH"
    if not usable:
        raise CatalogUnavailable(rejected)
    nearest = min(distance[p["sensor_mode_id"]] for p, _ in usable)
    usable = [(p, value) for p, value in usable if distance[p["sensor_mode_id"]] == nearest]
    # Duplicates that give the same model and scale are one answer; anything else is ambiguous.
    answers = {
        (
            value,
            tuple(
                sorted(
                    (c["channel_name"], float(c["slope"]), float(c["intercept"]))
                    for c in p["coefficients"]
                )
            ),
        )
        for p, value in usable
    }
    if len(answers) != 1:
        raise CatalogUnavailable("CATALOG_AMBIGUOUS_PROFILE")
    profile, denominator = min(usable, key=lambda item: str(item[0]["id"]))
    return (
        {
            "iso": float(profile["iso"]),
            "dng_denominator_dn": denominator,
            "source_id": str(profile["id"]),
            "channels": {
                c["channel_name"]: {"S": float(c["slope"]), "O": float(c["intercept"])}
                for c in profile["coefficients"]
            },
        },
        modes[profile["sensor_mode_id"]],
    )


#: Value of the ``catalog`` noise option that uses only data already at hand.
DOWNLOADED_ONLY = "downloaded"


def frame_of_report(report: Any) -> Any:
    """The part of a capture the database lookup reads, taken from an inspection report."""
    return SimpleNamespace(
        sensor=SimpleNamespace(
            camera_make=report.camera_make,
            camera_model=report.camera_model,
            bit_depth=None,
            white_level_per_plane=report.white_level_per_plane,
            black_level_per_plane=report.black_level_per_plane,
        ),
        capture=report.capture,
        buffer=SimpleNamespace(descriptor=SimpleNamespace(geometry=report.geometry)),
    )


def catalog_noise_profile(
    frame: RawFrame, wanted: bool | str, *, snapshot: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """:func:`lookup_noise_profile`; with ``DOWNLOADED_ONLY`` it never connects.

    Then ``(None, None)`` means that nothing is downloaded and the loaded recipe brings nothing.
    """
    make, model = frame.sensor.camera_make, frame.sensor.camera_model
    if wanted == DOWNLOADED_ONLY and (
        not make
        or not model
        or (
            noise_section(snapshot, make, model) is None
            and not client.camera_status(make, model)["cached"]
        )
    ):
        return None, None
    return lookup_noise_profile(frame, snapshot=snapshot)


def lookup_noise_profile(
    frame: RawFrame, *, snapshot: dict[str, Any] | None = None, **fetch_options: Any
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """``(external_profile, status)`` for one capture. Never raises for a missing profile."""
    make, model, iso = frame.sensor.camera_make, frame.sensor.camera_model, frame.capture.iso
    white, black = frame.sensor.white_level_per_plane, frame.sensor.black_level_per_plane
    if not make or not model or not iso or not white or not black:
        return None, {"status": "unavailable", "reason": "CAPTURE_IDENTITY_OR_LEVELS_UNKNOWN"}
    bit_depth, bit_source = frame.sensor.bit_depth, "capture"
    if bit_depth is None:
        bit_depth, bit_source = int(max(white.values())).bit_length(), "inferred_from_white_level"
    width, height = frame.buffer.descriptor.geometry.visible_size
    denominator = sum(float(white[p]) - float(black[p]) for p in ("R", "G1", "G2", "B")) / 4
    status: dict[str, Any] = {"bit_depth": bit_depth, "bit_depth_source": bit_source}
    kept = noise_section(snapshot, make, model)
    try:
        if kept is None:
            bundle, status["origin"] = fetch_bundle(make, model, **fetch_options)
        else:
            status["origin"] = "recipe"
            if "unavailable" in kept:
                raise CatalogUnavailable(kept["unavailable"])
            bundle = kept["bundle"]
        profile, status["mode_key"] = select_noise_profile(
            bundle,
            width=width,
            height=height,
            bit_depth=bit_depth,
            iso=float(iso),
            denominator_dn=denominator,
        )
    except CatalogUnavailable as exc:
        return None, {**status, "status": "unavailable", "reason": str(exc)}
    except (KeyError, TypeError, ValueError):
        return None, {**status, "status": "unavailable", "reason": "CATALOG_RESPONSE_INVALID"}
    # The service resolves aliases; the core compares against the strings of this capture.
    return (
        {**profile, "camera_make": make, "camera_model": model},
        {**status, "status": "found", "profile_id": profile["source_id"]},
    )
