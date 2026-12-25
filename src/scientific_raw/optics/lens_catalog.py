"""Opt-in lens profiles from the camera-profile API.

Like the noise catalogue, the workflow layer calls this and the operator never does: the chosen
calibration rows are written into the recipe, so a run can be replayed offline. Only the camera
make and model and the catalogue lens id are sent. Access and cache live in
``scientific_raw.catalog``; a loaded recipe brings its own data.

The lens is chosen explicitly. EXIF lens strings such as ``105.0 mm f/2.8`` fit several lenses,
so they only order the list, never select from it.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from scientific_raw.catalog import client
from scientific_raw.catalog.client import CONTRACT, LENS_CONTRACT
from scientific_raw.catalog.snapshot import lens_section
from scientific_raw.core.buffers import RawFrame
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.optics import cal_lens

COMPONENTS = ("distortion", "chromatic", "vignetting")
LensCatalogUnavailable = client.CatalogUnavailable


def _fetch(path: str, query: dict[str, str], contract: str, **options: Any) -> dict[str, Any]:
    return client.fetch(path, query, contract, **options).document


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
                      snapshot: dict[str, Any] | None = None, manifest: dict[str, Any] | None = None,
                      **fetch: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(plan, status)`` for one capture. Raises when nothing can be applied.

    ``manifest`` is the loaded CAL. The lens it carries wins over the catalogue one for what it
    holds; ``lens_id="cal"`` uses it alone, without any request.
    """
    from optics_core import Image, select

    def fail(reason: str) -> ScientificRawError:
        return ScientificRawError(ErrorCode.MISSING_CALIBRATION_CONTEXT,
                                  f"Lens profile unavailable: {reason}", details={"reason": reason})

    if not set(components) <= set(COMPONENTS) or not components:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Lens components must be among {COMPONENTS}")
    block = cal_lens.lens_block(manifest)
    rejected = cal_lens.rejection(block, frame) if block is not None else None
    if lens_id == cal_lens.CAL_LENS_ID:
        if block is None:
            raise fail("CAL_HAS_NO_LENS")
        if rejected:
            raise fail(rejected)

    make, model = frame.sensor.camera_make, frame.sensor.camera_model
    capture = frame.capture
    own = None
    if block is not None and not rejected:
        try:
            own = cal_lens.cal_plan(block, frame, tuple(components))
        except (KeyError, TypeError, ValueError) as exc:
            raise fail("CAL_LENS_INVALID") from exc
    if lens_id == cal_lens.CAL_LENS_ID:
        plan = own
        lens = {"id": cal_lens.CAL_LENS_ID, "manufacturer": str(block["lens"].get("make") or ""),
                "model": cal_lens.lens_name(block)}
        return _finish(plan, lens, frame, fail)
    if not make or not model:
        raise fail("CAPTURE_IDENTITY_UNKNOWN")
    if not capture.focal_length_mm:
        raise fail("FOCAL_LENGTH_UNKNOWN")
    try:
        uuid.UUID(str(lens_id))
    except ValueError as exc:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER,
                                 "lens_id must be a catalogue UUID or 'cal'") from exc
    camera = client.camera_query(make, model)
    kept = lens_section(snapshot, make, model, str(lens_id))
    try:
        if kept is None:
            bundle = _fetch(client.CAMERA_PATH, camera, CONTRACT, **fetch)
            document = _fetch(f"{client.CAMERA_PATH}/lenses/{lens_id}", camera, LENS_CONTRACT, **fetch)
            crop = float(bundle["device"]["crop_factor"])
        else:
            document, crop = kept, float(kept["crop_factor"])
        width, height = frame.buffer.descriptor.geometry.visible_size
        plan = select(document["optical_profiles"], Image(width, height, crop),
                      focal_mm=float(capture.focal_length_mm), aperture=capture.aperture_f_number,
                      focus_distance_m=capture.focus_distance_m, components=tuple(components))
        lens = {"id": document["lens"]["id"], "manufacturer": document["lens"]["manufacturer"],
                "model": document["lens"]["model"]}
    except LensCatalogUnavailable as exc:
        if own is None or not own["components"]:
            raise fail(str(exc)) from exc
        # Offline: what the CAL holds is still applied, and the rest is reported as missing.
        plan = own
        plan["unavailable"] = {name: str(exc) for name in plan["unavailable"]}
        lens = {"id": str(lens_id), "manufacturer": "", "model": cal_lens.lens_name(block)}
        return _finish(plan, lens, frame, fail)
    except (KeyError, TypeError, ValueError) as exc:
        raise fail("CATALOG_RESPONSE_INVALID") from exc
    if own is not None:
        plan["components"].update(own["components"])
        plan["unavailable"] = {name: reason for name, reason in plan["unavailable"].items()
                               if name not in own["components"]}
    elif rejected:
        plan["warnings"] = [f"Lens of the CAL not used ({rejected})"]
    return _finish(plan, lens, frame, fail)


def _finish(plan: dict[str, Any], lens: dict[str, str], frame: RawFrame,
            fail: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    if not plan["components"]:
        raise fail(", ".join(f"{k}: {v}" for k, v in plan["unavailable"].items()))
    plan["lens"] = lens
    width, height = frame.buffer.descriptor.geometry.visible_size
    status = {
        "lens": plan["lens"],
        "applied": {name: {"source": part["profile"]["source"], "profile_id": part["profile"]["id"],
                           "notes": part["notes"]} for name, part in plan["components"].items()},
        "unavailable": plan["unavailable"],
        "warnings": plan.get("warnings", []),
        "effect": effect(plan, width, height),
    }
    return plan, status
