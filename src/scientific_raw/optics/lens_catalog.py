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
from scientific_raw.optics.lens_manual import MANUAL_LENS_ID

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


def list_lenses(
    make: str,
    model: str,
    *,
    exif_lens: str | None = None,
    search: str | None = None,
    focal_mm: float | None = None,
    **fetch: Any,
) -> list[dict[str, Any]]:
    """Catalogue lenses with corrections for the camera, best matches with the EXIF name first.

    ``covers_focal`` says whether the focal length in the lens name allows ``focal_mm``.
    """
    bundle = _fetch(
        "/v1/characterizations", {"manufacturer": make, "model": model}, CONTRACT, **fetch
    )
    lenses, seen = [], set()
    for lens in bundle["lens"]["lenses"]:
        flags = [
            lens.get(k)
            for k in ("geometric_available", "chromatic_available", "vignetting_available")
        ]
        if flags == [False, False, False]:
            continue  # the catalogue has nothing to apply on this camera
        name = display_name(lens["manufacturer"], lens["model"])
        if search and not all(part in name.lower() for part in search.lower().split()):
            continue
        matches = bool(exif_lens) and _numbers(exif_lens) <= _numbers(name)
        score = len(_words(exif_lens or "") & _words(name))
        lenses.append(
            {
                "id": lens["id"],
                "name": name,
                "matches_exif": matches,
                "camera_specific": lens.get("camera_specific", False),
                "_score": score,
                "components": [
                    name
                    for name, flag in zip(COMPONENTS, (flags[0], flags[1], flags[2]), strict=True)
                    if flag is not False
                ],
                "covers_focal": focal_mm is None or _covers(name, focal_mm),
                "_own": lens["manufacturer"].lower() in make.lower(),
            }
        )
    lenses.sort(
        key=lambda item: (not item["matches_exif"], not item["_own"], -item["_score"], item["name"])
    )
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


def lens_request(
    source: str,
    lens_id: str,
    components: list[str],
    manual: dict[str, float] | None = None,
    tca_source: str = "lens_source",
) -> dict[str, Any] | None:
    """The lens options of the session settings; ``None`` when they ask for nothing.

    ``lens_id=""`` with ``auto`` asks for what the CAL holds, if it applies to the capture.
    """
    if tca_source not in ("lens_source", source) and "chromatic" in components:
        # The aberration comes from somewhere else than the geometry: two requests in one.
        base = lens_request(source, lens_id, [c for c in components if c != "chromatic"], manual)
        tca = lens_request(tca_source, lens_id, ["chromatic"])
        if base is None or tca is None:
            return base or tca
        return {**base, "tca": {k: v for k, v in tca.items() if k in ("lens_id", "use_cal")}}
    if source == MANUAL_LENS_ID:
        from optics_core import manual_components

        components = manual_components(manual or {}, components)
        return (
            {
                "lens_id": MANUAL_LENS_ID,
                "components": components,
                "authorized": True,
                "manual": manual,
            }
            if components
            else None
        )
    if not components:
        return None
    options: dict[str, Any] = {"lens_id": lens_id, "components": components, "authorized": True}
    if source == "cal":
        options["lens_id"] = cal_lens.CAL_LENS_ID
    elif source == "catalog":
        if lens_id in ("", cal_lens.CAL_LENS_ID):
            return None
        options["use_cal"] = False
    return options


def lens_target(
    options: dict[str, Any], manifest: dict[str, Any] | None, frame: RawFrame
) -> tuple[str | None, dict[str, Any] | None]:
    """``(lens_id, manifest)`` to resolve; no lens id when the request has nothing to apply."""
    if options["lens_id"] == MANUAL_LENS_ID:
        return MANUAL_LENS_ID, None
    if not options.get("use_cal", True):
        manifest = None
    lens_id = options["lens_id"]
    if not lens_id:
        block = cal_lens.lens_block(manifest)
        usable = block is not None and cal_lens.rejection(block, frame) is None
        lens_id = cal_lens.CAL_LENS_ID if usable else None
    return lens_id, manifest


def resolve_lens_request(
    frame: RawFrame,
    options: dict[str, Any],
    snapshot: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
    **fetch: Any,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """``(plan, status)`` for the options of :func:`lens_request`; ``None`` if nothing applies."""

    def one(
        part: dict[str, Any], components: list[str]
    ) -> tuple[dict[str, Any], dict[str, Any]] | None:
        lens_id, own = lens_target(part, manifest, frame)
        if lens_id is None:
            return None
        return resolve_lens_plan(
            frame,
            lens_id=lens_id,
            components=components,
            snapshot=snapshot,
            manifest=own,
            manual=options.get("manual"),
            **fetch,
        )

    components = list(options.get("components", COMPONENTS))
    if "tca" not in options:
        return one(options, components)
    base = one(options, [c for c in components if c != "chromatic"])
    tca = one(options["tca"], ["chromatic"])
    if base is None or tca is None:
        return base or tca
    plan, other = base[0], tca[0]
    # A hand-set plan is independent of the sensor; the profile one says which camera crop applies.
    if options["lens_id"] == MANUAL_LENS_ID:
        plan["crop_factor"], plan["lens"] = other["crop_factor"], other["lens"]
    plan["components"].update(other["components"])
    plan["unavailable"].update(other["unavailable"])
    if other.get("warnings"):
        plan["warnings"] = sorted({*plan.get("warnings", []), *other["warnings"]})
    width, height = frame.buffer.descriptor.geometry.visible_size
    status = base[1]
    status["applied"].update(tca[1]["applied"])
    status.update(
        lens=plan["lens"],
        unavailable=plan["unavailable"],
        warnings=plan.get("warnings", []),
        effect=effect(plan, width, height),
    )
    return plan, status


def catalog_lens_id(options: dict[str, Any] | None) -> str | None:
    """The database lens a request needs, if any (the CAL and hand-set lenses need none)."""
    for part in (options or {}, (options or {}).get("tca", {})):
        if part.get("lens_id") not in (None, "", MANUAL_LENS_ID, cal_lens.CAL_LENS_ID):
            return part["lens_id"]
    return None


def resolve_lens_plan(
    frame: RawFrame,
    *,
    lens_id: str,
    components: Any = COMPONENTS,
    snapshot: dict[str, Any] | None = None,
    manifest: dict[str, Any] | None = None,
    manual: dict[str, float] | None = None,
    **fetch: Any,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(plan, status)`` for one capture. Raises when nothing can be applied.

    ``manifest`` is the loaded CAL. The lens it carries wins over the catalogue one for what it
    holds; ``lens_id="cal"`` uses it alone, without any request.
    """
    from optics_core import Image, select

    def fail(reason: str) -> ScientificRawError:
        return ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            f"Lens profile unavailable: {reason}",
            details={"reason": reason},
        )

    if not set(components) <= set(COMPONENTS) or not components:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, f"Lens components must be among {COMPONENTS}"
        )
    if lens_id == MANUAL_LENS_ID:
        return _finish(
            _manual_plan(manual, components, frame, fail),
            {"id": MANUAL_LENS_ID, "manufacturer": "", "model": "Manual"},
            frame,
            fail,
        )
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
        lens = {
            "id": cal_lens.CAL_LENS_ID,
            "manufacturer": str(block["lens"].get("make") or ""),
            "model": cal_lens.lens_name(block),
        }
        return _finish(plan, lens, frame, fail)
    if not make or not model:
        raise fail("CAPTURE_IDENTITY_UNKNOWN")
    if not capture.focal_length_mm:
        raise fail("FOCAL_LENGTH_UNKNOWN")
    try:
        uuid.UUID(str(lens_id))
    except ValueError as exc:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, "lens_id must be a catalogue UUID or 'cal'"
        ) from exc
    camera = client.camera_query(make, model)
    kept = lens_section(snapshot, make, model, str(lens_id))
    try:
        if kept is None:
            bundle = _fetch(client.CAMERA_PATH, camera, CONTRACT, **fetch)
            document = _fetch(
                f"{client.CAMERA_PATH}/lenses/{lens_id}", camera, LENS_CONTRACT, **fetch
            )
            crop = float(bundle["device"]["crop_factor"])
        else:
            document, crop = kept, float(kept["crop_factor"])
        width, height = frame.buffer.descriptor.geometry.visible_size
        plan = select(
            document["optical_profiles"],
            Image(width, height, crop),
            focal_mm=float(capture.focal_length_mm),
            aperture=capture.aperture_f_number,
            focus_distance_m=capture.focus_distance_m,
            components=tuple(components),
        )
        lens = {
            "id": document["lens"]["id"],
            "manufacturer": document["lens"]["manufacturer"],
            "model": document["lens"]["model"],
        }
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
        plan["unavailable"] = {
            name: reason
            for name, reason in plan["unavailable"].items()
            if name not in own["components"]
        }
    elif rejected:
        plan["warnings"] = [f"Lens of the CAL not used ({rejected})"]
    return _finish(plan, lens, frame, fail)


def _manual_plan(
    terms: dict[str, float] | None, components: Any, frame: RawFrame, fail: Any
) -> dict[str, Any]:
    import numpy as np
    from optics_core import build, manual_plan

    try:
        plan = manual_plan(terms or {}, tuple(components))
    except (TypeError, ValueError) as exc:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, f"Invalid manual lens: {exc}"
        ) from exc
    if "vignetting" in plan["components"]:
        width, height = frame.buffer.descriptor.geometry.visible_size
        vignetting = build(plan, width, height).vignetting
        steps = np.linspace(0.0, 1.0, 201)
        if any(
            np.any(
                vignetting.falloff(
                    cx * steps + width / 2 * (1 - steps), cy * steps + height / 2 * (1 - steps)
                )
                <= 0.05
            )
            for cx in (0, width)
            for cy in (0, height)
        ):
            raise fail("MANUAL_VIGNETTING_TOO_STRONG")
    return plan


def _finish(
    plan: dict[str, Any], lens: dict[str, str], frame: RawFrame, fail: Any
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not plan["components"]:
        raise fail(", ".join(f"{k}: {v}" for k, v in plan["unavailable"].items()))
    plan["lens"] = lens
    width, height = frame.buffer.descriptor.geometry.visible_size
    status = {
        "lens": plan["lens"],
        "applied": {
            name: {
                "source": part["profile"]["source"],
                "profile_id": part["profile"]["id"],
                "notes": part["notes"],
            }
            for name, part in plan["components"].items()
        },
        "unavailable": plan["unavailable"],
        "warnings": plan.get("warnings", []),
        "effect": effect(plan, width, height),
    }
    return plan, status
