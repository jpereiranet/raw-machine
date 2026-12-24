"""Opt-in lens profiles from the camera-profile API.

Like the noise catalogue, the workflow layer calls this and the operator never does: the chosen
calibration rows are written into the recipe, so a run can be replayed offline. Only the camera
make and model and the catalogue lens id are sent. Responses are cached on disk and reused when
the service cannot be reached.

The lens is chosen explicitly. EXIF lens strings such as ``105.0 mm f/2.8`` fit several lenses,
so they only order the list, never select from it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from scientific_raw.core.buffers import RawFrame
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.noise.profile_catalog import (
    CACHE_VARIABLE,
    CONTRACT,
    DEFAULT_URL,
    URL_VARIABLE,
    _cache_directory,
    _store,
)

LENS_CONTRACT = "camera-lens-calibration/0.2"
COMPONENTS = ("distortion", "chromatic", "vignetting")
_MAX_BYTES = 32 * 1024 * 1024


class LensCatalogUnavailable(Exception):
    """The reason code is the exception message."""


def _fetch(path: str, query: dict[str, str], contract: str, *, base_url: str | None = None,
           cache_dir: Path | None = None, timeout: float = 30.0) -> dict[str, Any]:
    base = (base_url or os.environ.get(URL_VARIABLE) or DEFAULT_URL).rstrip("/")
    if urllib.parse.urlsplit(base).scheme not in ("http", "https"):
        raise LensCatalogUnavailable("CATALOG_URL_INVALID")
    url = f"{base}{path}?{urllib.parse.urlencode(query)}"
    directory = cache_dir or (Path(os.environ[CACHE_VARIABLE]) if os.environ.get(CACHE_VARIABLE)
                              else _cache_directory())
    cache = directory / f"{hashlib.sha256(url.encode()).hexdigest()}.json"

    def parse(payload: bytes) -> dict[str, Any]:
        document = json.loads(payload.decode("utf-8"))
        if not isinstance(document, dict) or document.get("contract") != contract:
            raise LensCatalogUnavailable("CATALOG_CONTRACT_UNSUPPORTED")
        return document

    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json",
                                                       "User-Agent": "scientific-raw"})
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - scheme checked
            payload = response.read(_MAX_BYTES + 1)
        if len(payload) > _MAX_BYTES:
            raise LensCatalogUnavailable("CATALOG_RESPONSE_TOO_LARGE")
        document = parse(payload)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise LensCatalogUnavailable("CATALOG_NOT_FOUND") from exc
        document = None
    except (OSError, ValueError):
        document = None
    if document is None:
        try:
            return parse(cache.read_bytes())
        except (OSError, ValueError) as exc:
            raise LensCatalogUnavailable("CATALOG_UNREACHABLE") from exc
    _store(cache, payload)
    return document


def _words(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?|[a-z]+", text.lower().replace("f/", "f ")))


def _numbers(text: str) -> set[float]:
    return {float(v) for v in re.findall(r"\d+(?:\.\d+)?", text)}


def display_name(manufacturer: str, model: str) -> str:
    """Maker and model without repeating a maker that the model name already carries."""
    carried = re.findall(r"[a-z]+", model.lower())
    if all(word in carried for word in re.findall(r"[a-z]+", manufacturer.lower())):
        return model
    return f"{manufacturer} {model}"


def _covers(name: str, focal_mm: float) -> bool:
    """False only when the focal length written in the name excludes the capture's."""
    found = re.search(r"(\d+(?:\.\d+)?)(?:\s*-\s*(\d+(?:\.\d+)?))?\s*mm", name.lower())
    if not found:
        return True
    low, high = float(found[1]), float(found[2] or found[1])
    return low * 0.98 <= focal_mm <= high * 1.02


def list_lenses(make: str, model: str, *, exif_lens: str | None = None, search: str | None = None,
                focal_mm: float | None = None, **fetch: Any) -> list[dict[str, Any]]:
    """Catalogue lenses with corrections for the camera, best matches with the EXIF name first.

    ``covers_focal`` says whether the focal length in the lens name allows ``focal_mm``.
    """
    bundle = _fetch("/v1/characterizations", {"manufacturer": make, "model": model}, CONTRACT, **fetch)
    lenses, seen = [], set()
    for lens in bundle["lens"]["lenses"]:
        flags = [lens.get(k) for k in ("geometric_available", "chromatic_available", "vignetting_available")]
        if flags == [False, False, False]:
            continue  # the catalogue has nothing to apply on this camera
        name = display_name(lens["manufacturer"], lens["model"])
        if search and not all(part in name.lower() for part in search.lower().split()):
            continue
        matches = bool(exif_lens) and _numbers(exif_lens) <= _numbers(name)
        score = len(_words(exif_lens or "") & _words(name))
        lenses.append({"id": lens["id"], "name": name, "matches_exif": matches,
                       "camera_specific": lens.get("camera_specific", False), "_score": score,
                       "covers_focal": focal_mm is None or _covers(name, focal_mm),
                       "_own": lens["manufacturer"].lower() in make.lower()})
    lenses.sort(key=lambda item: (not item["matches_exif"], not item["_own"], -item["_score"], item["name"]))
    for item in lenses:  # different records under one name stay selectable
        if item["name"] in seen:
            item["name"] = f"{item['name']} [{item['id'][:4]}]"
        seen.add(item["name"])
    return [{k: v for k, v in item.items() if not k.startswith("_")} for item in lenses]


def effect(plan: dict[str, Any], width: int, height: int) -> dict[str, float]:
    """How much the correction changes this frame: largest shift and largest light gain."""
    import numpy as np
    from optics_core import build

    correction = build(plan, width, height)
    x, y = np.meshgrid(np.linspace(0.5, width - 0.5, 61), np.linspace(0.5, height - 0.5, 41))
    result = {"max_shift_px": 0.0, "max_gain_percent": 0.0}
    for channel in "rgb":
        sx, sy = correction.source_coordinates(x, y, channel)
        result["max_shift_px"] = max(result["max_shift_px"], float(np.hypot(sx - x, sy - y).max()))
    if correction.vignetting is not None:
        result["max_gain_percent"] = float((correction.vignetting.gain(x, y).max() - 1) * 100)
    return result


def resolve_lens_plan(frame: RawFrame, *, lens_id: str, components: Any = COMPONENTS,
                      **fetch: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(plan, status)`` for one capture. Raises when nothing can be applied."""
    from optics_core import Image, select

    def fail(reason: str) -> ScientificRawError:
        return ScientificRawError(ErrorCode.MISSING_CALIBRATION_CONTEXT,
                                  f"Lens profile unavailable: {reason}", details={"reason": reason})

    make, model = frame.sensor.camera_make, frame.sensor.camera_model
    capture = frame.capture
    if not make or not model:
        raise fail("CAPTURE_IDENTITY_UNKNOWN")
    if not capture.focal_length_mm:
        raise fail("FOCAL_LENGTH_UNKNOWN")
    try:
        uuid.UUID(str(lens_id))
    except ValueError as exc:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "lens_id must be a catalogue UUID") from exc
    if not set(components) <= set(COMPONENTS) or not components:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Lens components must be among {COMPONENTS}")
    camera = {"manufacturer": make, "model": model}
    try:
        bundle = _fetch("/v1/characterizations", camera, CONTRACT, **fetch)
        document = _fetch(f"/v1/characterizations/lenses/{lens_id}", camera, LENS_CONTRACT, **fetch)
        crop = float(bundle["device"]["crop_factor"])
        width, height = frame.buffer.descriptor.geometry.visible_size
        plan = select(document["optical_profiles"], Image(width, height, crop),
                      focal_mm=float(capture.focal_length_mm), aperture=capture.aperture_f_number,
                      focus_distance_m=capture.focus_distance_m, components=tuple(components))
    except LensCatalogUnavailable as exc:
        raise fail(str(exc)) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise fail("CATALOG_RESPONSE_INVALID") from exc
    if not plan["components"]:
        raise fail(", ".join(f"{k}: {v}" for k, v in plan["unavailable"].items()))
    plan["lens"] = {"id": document["lens"]["id"], "manufacturer": document["lens"]["manufacturer"],
                    "model": document["lens"]["model"]}
    status = {
        "lens": plan["lens"],
        "applied": {name: {"source": part["profile"]["source"], "profile_id": part["profile"]["id"],
                           "notes": part["notes"]} for name, part in plan["components"].items()},
        "unavailable": plan["unavailable"],
        "effect": effect(plan, width, height),
    }
    return plan, status
