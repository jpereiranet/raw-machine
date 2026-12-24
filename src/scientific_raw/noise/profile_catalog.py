"""Opt-in lookup of catalogue noise profiles in the camera-profile API.

The workflow layer calls this, never the operator: the selected profile is written into the recipe
parameters, so a run can be replayed without network access. Only the camera make and model are
sent. A response is cached on disk and reused when the service cannot be reached.

Nothing is interpolated or guessed silently: without exactly one profile for the sensor mode and
ISO of the capture, there is no catalogue profile and the reason is reported.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from scientific_raw.core.buffers import RawFrame

DEFAULT_URL = "https://c-profiles.labs.jpereira.net"
URL_VARIABLE = "SCIENTIFIC_RAW_PROFILES_URL"
CACHE_VARIABLE = "SCIENTIFIC_RAW_PROFILES_CACHE"
CONTRACT = "camera-profile-bundle/0.2"
_MAX_BYTES = 32 * 1024 * 1024
_MODE_KEY = re.compile(r"^w(\d+)_h(\d+)_cfa\w+?_bps(\d+)_spp1$")
# Active areas reported by LibRaw and by the DNG converter may differ by a few pixels.
_SIZE_TOLERANCE = 0.02
# Catalogue and capture denominators describe the same ADC depth, so they must be close.
_SCALE_LIMITS = (0.8, 1.25)


class CatalogUnavailable(Exception):
    """The reason code is the exception message."""


def _cache_directory() -> Path:
    configured = os.environ.get(CACHE_VARIABLE)
    return Path(configured) if configured else Path.home() / ".cache" / "scientific_raw" / "camera_profiles"


def _parse(payload: bytes) -> dict[str, Any]:
    bundle = json.loads(payload.decode("utf-8"))
    if not isinstance(bundle, dict) or bundle.get("contract") != CONTRACT:
        raise CatalogUnavailable("CATALOG_CONTRACT_UNSUPPORTED")
    return bundle


def fetch_bundle(make: str, model: str, *, base_url: str | None = None, cache_dir: Path | None = None,
                 timeout: float = 15.0) -> tuple[dict[str, Any], str]:
    """Return ``(bundle, origin)``; origin is ``network`` or ``cache``."""
    base = (base_url or os.environ.get(URL_VARIABLE) or DEFAULT_URL).rstrip("/")
    if urllib.parse.urlsplit(base).scheme not in ("http", "https"):
        raise CatalogUnavailable("CATALOG_URL_INVALID")
    url = f"{base}/v1/characterizations?" + urllib.parse.urlencode({"manufacturer": make, "model": model})
    cache = (cache_dir or _cache_directory()) / f"{hashlib.sha256(url.encode()).hexdigest()}.json"
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json",
                                                       "User-Agent": "scientific-raw"})
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - scheme checked
            payload = response.read(_MAX_BYTES + 1)
        if len(payload) > _MAX_BYTES:
            raise CatalogUnavailable("CATALOG_RESPONSE_TOO_LARGE")
        bundle = _parse(payload)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise CatalogUnavailable("CATALOG_CAMERA_NOT_FOUND") from exc
        return _from_cache(cache)
    except (OSError, ValueError):
        return _from_cache(cache)
    _store(cache, payload)
    return bundle, "network"


def _from_cache(path: Path) -> tuple[dict[str, Any], str]:
    try:
        return _parse(path.read_bytes()), "cache"
    except (OSError, ValueError) as exc:
        raise CatalogUnavailable("CATALOG_UNREACHABLE") from exc


def _store(path: Path, payload: bytes) -> None:
    """Best effort: a read-only cache must not stop the development."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            stream.write(payload)
        os.replace(stream.name, path)
    except OSError:
        pass


def select_noise_profile(bundle: dict[str, Any], *, width: int, height: int, bit_depth: int, iso: float,
                         denominator_dn: float) -> tuple[dict[str, Any], str]:
    """Return ``(profile, mode_key)`` or raise ``CatalogUnavailable`` with the reason."""
    modes = {}
    for mode in bundle["device"]["sensor_modes"]:
        match = _MODE_KEY.match(mode["mode_key"])
        if not match:
            continue
        mode_width, mode_height, mode_bits = (int(v) for v in match.groups())
        if (mode_bits == bit_depth and abs(mode_width - width) <= _SIZE_TOLERANCE * width
                and abs(mode_height - height) <= _SIZE_TOLERANCE * height):
            modes[mode["id"]] = mode["mode_key"]
    if not modes:
        raise CatalogUnavailable("CATALOG_NO_SENSOR_MODE")
    found = [p for p in bundle["noise"]["profiles"]
             if p["sensor_mode_id"] in modes and math.isclose(p["iso"], iso) and not p["is_skipped"]
             and p["model_family"] == "affine_variance"
             and p["native_domain"] == "dng_reference_linear"
             and p["sampling_stage"] == "raw_cfa_pre_wb"
             and sorted(c["channel_name"] for c in p["coefficients"]) == ["B", "G", "R"]
             and all(c["is_channel_valid"] for c in p["coefficients"])]
    if not found:
        raise CatalogUnavailable("CATALOG_NO_PROFILE_AT_ISO")
    if len(found) != 1:
        raise CatalogUnavailable("CATALOG_AMBIGUOUS_PROFILE")
    profile = found[0]
    domains = {d["id"]: d for d in bundle["device"]["raw_domains"]}
    denominators = set(domains.get(profile["raw_domain_id"], {}).get("denominator") or ())
    if len(denominators) != 1:
        raise CatalogUnavailable("CATALOG_DOMAIN_UNVERIFIED")
    denominator = float(denominators.pop())
    if not _SCALE_LIMITS[0] <= denominator / denominator_dn <= _SCALE_LIMITS[1]:
        raise CatalogUnavailable("CATALOG_DOMAIN_SCALE_MISMATCH")
    return ({"iso": float(profile["iso"]), "dng_denominator_dn": denominator,
             "source_id": str(profile["id"]),
             "channels": {c["channel_name"]: {"S": float(c["slope"]), "O": float(c["intercept"])}
                          for c in profile["coefficients"]}},
            modes[profile["sensor_mode_id"]])


def lookup_noise_profile(frame: RawFrame, **fetch_options: Any) -> tuple[dict[str, Any] | None, dict[str, Any]]:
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
    try:
        bundle, status["origin"] = fetch_bundle(make, model, **fetch_options)
        profile, status["mode_key"] = select_noise_profile(
            bundle, width=width, height=height, bit_depth=bit_depth, iso=float(iso),
            denominator_dn=denominator)
    except CatalogUnavailable as exc:
        return None, {**status, "status": "unavailable", "reason": str(exc)}
    except (KeyError, TypeError, ValueError):
        return None, {**status, "status": "unavailable", "reason": "CATALOG_RESPONSE_INVALID"}
    # The service resolves aliases; the core compares against the strings of this capture.
    return ({**profile, "camera_make": make, "camera_model": model},
            {**status, "status": "found", "profile_id": profile["source_id"]})
