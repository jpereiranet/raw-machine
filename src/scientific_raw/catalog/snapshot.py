"""The catalogue data a recipe keeps, so it can be developed again without cache or network.

Only the rows the selectors need are kept: every noise profile of the camera and every calibration
of the chosen lens, so the same recipe also serves another ISO, focal length or aperture.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scientific_raw.catalog import client
from scientific_raw.color.catalog_profile import catalog_profile_definition, select_color_profile
from scientific_raw.color.profile import ProfileDefinition
from scientific_raw.core.errors import ErrorCode, ScientificRawError


def same_camera(snapshot: dict[str, Any], make: str | None, model: str | None) -> bool:
    camera = snapshot["camera"]
    return bool(make and model) and (
        camera["manufacturer"].strip().casefold(),
        camera["model"].strip().casefold(),
    ) == (make.strip().casefold(), model.strip().casefold())


def noise_section(
    snapshot: dict[str, Any] | None, make: str | None, model: str | None
) -> dict[str, Any] | None:
    """The kept noise data when it belongs to this camera."""
    if not snapshot or not same_camera(snapshot, make, model):
        return None
    return snapshot.get("noise")


def lens_section(
    snapshot: dict[str, Any] | None, make: str | None, model: str | None, lens_id: str
) -> dict[str, Any] | None:
    """The kept lens data when it belongs to this camera and this lens."""
    if not snapshot or not same_camera(snapshot, make, model):
        return None
    section = snapshot.get("lens")
    return section if section and section["lens_id"] == lens_id else None


def color_section(
    snapshot: dict[str, Any] | None, make: str | None, model: str | None
) -> dict[str, Any] | None:
    """The kept color profile when it belongs to this camera."""
    if not snapshot or not same_camera(snapshot, make, model):
        return None
    return snapshot.get("color")


def _color(make: str, model: str, **options: Any) -> dict[str, Any]:
    found = client.fetch(
        client.CAMERA_PATH, client.camera_query(make, model), client.CONTRACT, **options
    )
    profile = select_color_profile(found.document["development"]["color_profiles"])
    catalog_profile_definition(profile)  # never keep in a recipe what could not be developed
    return {"contract": client.CONTRACT, "downloaded_at": found.downloaded_at, "profile": profile}


def catalog_color_profile(
    make: str,
    model: str,
    *,
    snapshot: dict[str, Any] | None = None,
    cached_only: bool = False,
    base_url: str | None = None,
    cache_dir: Path | None = None,
) -> tuple[ProfileDefinition, dict[str, Any]]:
    """The color profile of a camera: from a loaded recipe, else from the cache or the service."""
    section = color_section(snapshot, make, model)
    origin = "recipe"
    if section is None:
        if (
            cached_only
            and not client.camera_status(make, model, base_url=base_url, cache_dir=cache_dir)[
                "cached"
            ]
        ):
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "CATALOG_COLOR_NOT_DOWNLOADED: download the camera data before using its color",
                details={"reason": "CATALOG_COLOR_NOT_DOWNLOADED"},
            )
        section, origin = _color(make, model, base_url=base_url, cache_dir=cache_dir), "catalog"
    profile, warnings = catalog_profile_definition(
        section["profile"], camera_name=camera_label(make, model)
    )
    return profile, {
        "origin": origin,
        "downloaded_at": section["downloaded_at"],
        "warnings": warnings,
    }


def _baseline(make: str, model: str, **options: Any) -> dict[str, Any]:
    found = client.fetch(
        client.CAMERA_PATH, client.camera_query(make, model), client.CONTRACT, **options
    )
    values = {
        round(float(hint["baseline_exposure"]), 4)
        for hint in found.document.get("development", {}).get("rendering_hints", ())
        if hint.get("baseline_exposure") is not None
    }
    if len(values) != 1:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "CATALOG_BASELINE_EXPOSURE_UNAVAILABLE: the database gives no single BaselineExposure for this camera",
        )
    return {
        "contract": client.CONTRACT,
        "downloaded_at": found.downloaded_at,
        "baseline_exposure": values.pop(),
    }


def catalog_baseline_exposure(
    make: str,
    model: str,
    *,
    snapshot: dict[str, Any] | None = None,
    base_url: str | None = None,
    cache_dir: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """The camera's BaselineExposure from a loaded recipe, else from downloaded data."""
    if snapshot and same_camera(snapshot, make, model) and snapshot.get("exposure"):
        return snapshot["exposure"], "recipe"
    if not client.camera_status(make, model, base_url=base_url, cache_dir=cache_dir)["cached"]:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "CATALOG_BASELINE_EXPOSURE_NOT_DOWNLOADED: download the camera data to use BaselineExposure",
        )
    return _baseline(make, model, base_url=base_url, cache_dir=cache_dir), "catalog"


def _noise(make: str, model: str, **options: Any) -> dict[str, Any]:
    try:
        found = client.fetch(
            client.CAMERA_PATH, client.camera_query(make, model), client.CONTRACT, **options
        )
    except client.CatalogUnavailable as exc:
        # A camera the catalogue does not know stays unknown when the recipe is replayed.
        if str(exc) == "CATALOG_NOT_FOUND":
            return {"unavailable": "CATALOG_CAMERA_NOT_FOUND"}
        raise
    bundle = found.document
    return {
        "contract": client.CONTRACT,
        "downloaded_at": found.downloaded_at,
        "bundle": {
            "contract": client.CONTRACT,
            "device": {key: bundle["device"][key] for key in ("sensor_modes", "raw_domains")},
            "noise": {"profiles": bundle["noise"]["profiles"]},
        },
    }


def _lens(make: str, model: str, lens_id: str, **options: Any) -> dict[str, Any]:
    query = client.camera_query(make, model)
    camera = client.fetch(client.CAMERA_PATH, query, client.CONTRACT, **options)
    lens = client.fetch(
        f"{client.CAMERA_PATH}/lenses/{lens_id}", query, client.LENS_CONTRACT, **options
    )
    return {
        "contract": client.LENS_CONTRACT,
        "downloaded_at": lens.downloaded_at,
        "lens_id": lens_id,
        "lens": {key: lens.document["lens"][key] for key in ("id", "manufacturer", "model")},
        "crop_factor": float(camera.document["device"]["crop_factor"]),
        "optical_profiles": lens.document["optical_profiles"],
    }


def camera_label(make: str, model: str) -> str:
    return model if model.casefold().startswith(make.split()[0].casefold()) else f"{make} {model}"


def catalog_color_status(make: str | None, model: str | None) -> dict[str, Any]:
    """Whether the downloaded data gives a usable color profile; never connects."""
    if not make or not model:
        return {"available": False, "reason": "CATALOG_COLOR_CAMERA_UNKNOWN"}
    try:
        catalog_color_profile(make, model, cached_only=True)
    except ScientificRawError as exc:
        return {"available": False, "reason": exc.details.get("reason") or exc.message}
    except client.CatalogUnavailable as exc:
        return {"available": False, "reason": str(exc)}
    return {"available": True, "reason": None}


def build_snapshot(
    make: str,
    model: str,
    *,
    noise: bool | str,
    lens_id: str | None,
    color: bool = False,
    exposure: bool = False,
    previous: dict[str, Any] | None = None,
    base_url: str | None = None,
    cache_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Data for what the settings use. ``previous`` (from a loaded recipe) wins over the catalogue."""
    if lens_id in ("cal", "manual"):  # both travel in the recipe, not in the catalogue
        lens_id = None
    if not noise and not lens_id and not color and not exposure:
        return None
    options: dict[str, Any] = {"base_url": base_url, "cache_dir": cache_dir}
    snapshot: dict[str, Any] = {"camera": {"manufacturer": make, "model": model}}
    if noise:
        kept = noise_section(previous, make, model)
        if (
            kept is None
            and noise == "downloaded"
            and not client.camera_status(make, model, **options)["cached"]
        ):
            kept = {"unavailable": "CATALOG_NOT_DOWNLOADED"}  # so a replay does not use it either
        snapshot["noise"] = kept or _noise(make, model, **options)
    if lens_id:
        snapshot["lens"] = lens_section(previous, make, model, lens_id) or _lens(
            make, model, lens_id, **options
        )
    if color:
        snapshot["color"] = color_section(previous, make, model) or _color(make, model, **options)
    if exposure:
        snapshot["exposure"] = catalog_baseline_exposure(
            make, model, snapshot=previous, base_url=base_url, cache_dir=cache_dir
        )[0]
    return snapshot


def validate_snapshot(snapshot: Any) -> None:
    """Structural check of the block read from a recipe; raises ``ValueError``."""
    try:
        if not set(snapshot) <= {"camera", "color", "noise", "lens", "exposure"}:
            raise ValueError("unknown section")
        if not all(
            isinstance(snapshot["camera"][key], str) and snapshot["camera"][key]
            for key in ("manufacturer", "model")
        ):
            raise ValueError("camera identity")
        color = snapshot.get("color")
        if color is not None:
            if color["contract"] != client.CONTRACT or not isinstance(color["downloaded_at"], str):
                raise ValueError("color data")
            try:
                catalog_profile_definition(color["profile"])
            except ScientificRawError as exc:
                raise ValueError(exc.message) from exc
        exposure = snapshot.get("exposure")
        if exposure is not None and not -10.0 < float(exposure["baseline_exposure"]) < 10.0:
            raise ValueError("baseline exposure")
        noise = snapshot.get("noise")
        if noise is not None and not isinstance(noise.get("unavailable"), str):
            bundle = noise["bundle"]
            if noise["contract"] != client.CONTRACT or not all(
                isinstance(value, list)
                for value in (
                    bundle["device"]["sensor_modes"],
                    bundle["device"]["raw_domains"],
                    bundle["noise"]["profiles"],
                )
            ):
                raise ValueError("noise data")
        lens = snapshot.get("lens")
        if lens is not None and (
            lens["contract"] != client.LENS_CONTRACT
            or not isinstance(lens["lens_id"], str)
            or not float(lens["crop_factor"]) > 0
            or not isinstance(lens["optical_profiles"], list)
            or not all(key in lens["lens"] for key in ("id", "manufacturer", "model"))
        ):
            raise ValueError("lens data")
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise ValueError(f"Invalid catalog data in the recipe: {exc}") from exc
