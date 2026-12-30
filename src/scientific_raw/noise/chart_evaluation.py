"""Local CFA noise evaluation on ordered neutral chart patches."""

from __future__ import annotations

import json
from dataclasses import replace

import numpy as np
from sensor_noise_core import NlmConfig, PatchROI, RawNoiseInput, compare_noise, denoise_cfa

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.measurement.regions import Region


def evaluate_chart_frame(
    frame, pattern, regions, manifest_path, options, *, cancelled=None, recipe_authorization=None
):
    """Evaluate native chart regions using the same processing for GUI and MCP."""
    from sensor_noise_core import ResolveOptions, resolve_noise_model

    from scientific_raw.gui.preview_service import PreviewService
    from scientific_raw.noise.adapters import adapt_current_chart_regions, adapt_noise_input
    from scientific_raw.workflows.pipeline import require_manifest_capture

    config = (
        NlmConfig(strength=0)
        if options is None
        else NlmConfig(
            strength=options["strength"],
            h=options["h"],
            patch_size_raw=options["patch_size_raw"],
            search_radius_raw=options["search_radius_raw"],
        )
    )
    cropped_frame, local_regions = crop_neutral_frame(frame, regions, config)
    normalized = PreviewService.normalized_cfa(
        cropped_frame, pattern, dtype="float64", require_levels=True
    )
    black, white = frame.sensor.black_level_per_plane, frame.sensor.white_level_per_plane
    denominators = {p: float(white[p]) - float(black[p]) for p in ("R", "G1", "G2", "B")}
    raw = adapt_noise_input(normalized, cropped_frame, pattern, denominators_dn=denominators)
    rois = adapt_current_chart_regions(
        local_regions, raw, detection_capture_sha256=frame.source_sha256
    )
    if manifest_path and manifest_path.suffix.lower() == ".recipe":
        from scientific_raw.workflows.pipeline import resolve_authorized_recipe_inputs

        if recipe_authorization is None or frame.source_sha256 is None:
            raise ValueError("The recipe requires authorization for this capture")
        manifest, _, _, _, _ = resolve_authorized_recipe_inputs(
            manifest_path,
            frame.source_sha256,
            recipe_authorization,
            sensor=frame.sensor,
            mode="standard",
        )
    else:
        manifest = (
            json.loads(manifest_path.read_text(encoding="utf-8-sig")) if manifest_path else None
        )
        require_manifest_capture(manifest, frame.source_sha256)
    selected = (
        resolve_noise_model(raw, manifest=manifest, options=ResolveOptions(source="MANIFEST"))
        if manifest
        else {"status": "bypass", "reason": "No noise manifest", "source": None, "model": None}
    )
    catalog = None
    if options is not None:
        external = None
        source = options["source"]
        if (options.get("catalog") and source == "AUTO") or source == "EXTERNAL":
            from scientific_raw.noise.profile_catalog import catalog_noise_profile
            from scientific_raw.provenance.develop_recipe import recipe_catalog_snapshot

            external, catalog = catalog_noise_profile(
                frame,
                True if source == "EXTERNAL" else options["catalog"],
                snapshot=recipe_catalog_snapshot(manifest_path),
            )
        selected = resolve_noise_model(
            raw,
            manifest=manifest,
            manual_model=options.get("manual_model"),
            external_profile=external,
            options=ResolveOptions(source=source, strength=options["strength"]),
            cancelled=cancelled,
        )
    result = evaluate_neutral_regions(
        raw,
        rois,
        selected,
        config,
        backend=options["backend"] if options else "cpu",
        apply=options is not None,
        cancelled=cancelled,
    )
    if catalog is not None:
        result["catalog"] = catalog
    return result


def crop_neutral_frame(frame, regions, config: NlmConfig):
    """Crop native RAW around the ordered neutral regions, preserving CFA phase."""
    if not regions:
        raise ValueError("The chart contains no neutral patches")
    halo = config.search_radius_raw + config.patch_size_raw // 2 + 2
    halo += halo % 2
    height, width = frame.buffer.data.shape
    x0 = max(0, min(p.raw.x0 for p in regions) - halo) // 2 * 2
    y0 = max(0, min(p.raw.y0 for p in regions) - halo) // 2 * 2
    x1 = min(width, max(p.raw.x1 for p in regions) + halo)
    y1 = min(height, max(p.raw.y1 for p in regions) + halo)
    if (x1 - x0) * (y1 - y0) > config.max_pixels:
        raise ValueError("The chart region exceeds the pixel budget")
    sl = np.s_[y0:y1, x0:x1]
    geometry = frame.buffer.descriptor.geometry
    if geometry is None:
        raise ValueError("The RAW geometry is missing")
    geometry = geometry.model_copy(
        update={
            "visible_size": (x1 - x0, y1 - y0),
            "visible_origin": (geometry.visible_origin[0] + x0, geometry.visible_origin[1] + y0),
        }
    )
    masks = frame.buffer.masks
    cropped_masks = (
        None
        if masks is None
        else MaskSet(
            **{
                name: None if getattr(masks, name) is None else getattr(masks, name)[sl]
                for name in ("saturated", "negative", "invalid", "near_saturated")
            }
        )
    )
    buffer = ImageBuffer(
        frame.buffer.data[sl],
        frame.buffer.descriptor.model_copy(update={"geometry": geometry}),
        masks=cropped_masks,
        applied_operations=frame.buffer.applied_operations,
        warnings=frame.buffer.warnings,
    )
    local_regions = tuple(
        replace(p, raw=Region(p.raw.x0 - x0, p.raw.y0 - y0, p.raw.x1 - x0, p.raw.y1 - y0))
        for p in regions
    )
    return replace(frame, buffer=buffer), local_regions


def evaluate_neutral_regions(
    raw: RawNoiseInput,
    rois: list[PatchROI],
    resolved: dict,
    config: NlmConfig,
    *,
    backend: str = "cpu",
    apply: bool = True,
    cancelled=None,
) -> dict:
    """Measure each native mask; filter its contextual crop only when usable."""
    if backend not in ("cpu", "gpu"):
        raise ValueError("unsupported noise backend")
    halo = config.search_radius_raw + config.patch_size_raw // 2 + 2
    halo += halo % 2
    height, width = raw.mosaic.shape
    patches = []
    outcomes = []
    for roi in rois:
        if cancelled is not None and cancelled():
            raise InterruptedError("noise chart evaluation cancelled")
        if (
            roi.capture_sha256 != raw.capture_sha256
            or roi.raster_mask is None
            or roi.raster_origin is None
        ):
            raise ValueError("capture-bound raster masks are required")
        x, y = roi.raster_origin
        rh, rw = roi.raster_mask.shape
        x0, y0 = max(0, x - halo) // 2 * 2, max(0, y - halo) // 2 * 2
        x1, y1 = min(width, x + rw + halo), min(height, y + rh + halo)
        sl = np.s_[y0:y1, x0:x1]
        cropped = replace(
            raw,
            mosaic=raw.mosaic[sl],
            valid_mask=raw.valid_mask[sl],
            saturation_mask=raw.saturation_mask[sl],
            defect_mask=None if raw.defect_mask is None else raw.defect_mask[sl],
            near_saturation_mask=None
            if raw.near_saturation_mask is None
            else raw.near_saturation_mask[sl],
            black_clipped_mask=None
            if raw.black_clipped_mask is None
            else raw.black_clipped_mask[sl],
        )
        local = replace(
            roi, sampling_polygon=roi.sampling_polygon - [x0, y0], raster_origin=(x - x0, y - y0)
        )
        if apply and resolved.get("status") == "usable":
            if backend == "gpu":
                from scientific_raw.execution.backend import prepare_cupy_environment

                prepare_cupy_environment()
                from sensor_noise_core.gpu import denoise_cfa_gpu

                outcome = denoise_cfa_gpu(cropped, resolved, config, cancelled=cancelled)
            else:
                outcome = denoise_cfa(cropped, resolved, config, cancelled=cancelled)
            after = outcome["image"]
            outcomes.append(outcome)
        else:
            after = cropped.mosaic
        measured = compare_noise(cropped, after, [local], cancelled=cancelled)["patches"]
        for patch in measured:
            patch["filter"] = (
                {
                    "status": outcome.get("status"),
                    "reason": outcome.get("reason"),
                    "filtered_pixels_context": outcome.get("filtered_pixels"),
                    "configuration": outcome.get("configuration"),
                }
                if apply and resolved.get("status") == "usable"
                else None
            )
        patches.extend(measured)
    applied = any(outcome.get("status") == "applied" for outcome in outcomes)
    reason = resolved.get("reason")
    if outcomes and not applied:
        reason = outcomes[0].get("reason")
    return {
        "patches": patches,
        "status": "usable" if applied else "bypass" if apply else "measured",
        "source": resolved.get("source"),
        "reason": reason,
        "model": resolved.get("model"),
    }
