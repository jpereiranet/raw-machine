"""Camera noise model of a capture and what it becomes after development."""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.domains import Domain
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.core.metadata import Geometry, ProcessingContext
from scientific_raw.detail.sharpen import NoiseEstimate, _bands

LEVELS = (0.002, 0.005, 0.012, 0.025, 0.05, 0.1, 0.2, 0.35, 0.6, 0.9)
_PATCH, _EDGE = 144, 8


def normalized_cfa(frame: RawFrame, pattern: tuple) -> ImageBuffer:
    """Black-subtracted, normalized CFA in float32, as the noise model expects it."""
    from scientific_raw.radiometry import (
        LinearizeTableOperator,
        NormalizePerPlaneOperator,
        SubtractBlackOperator,
    )

    black = frame.sensor.black_level_per_plane
    white = frame.sensor.white_level_per_plane
    context = ProcessingContext(mode="standard", reference_dtype="float32")
    levels = {"visible_pattern": pattern, "white_per_plane": white, "target_dtype": "float32"}
    buffer = (
        LinearizeTableOperator().execute(frame.buffer, {"already_linear": True}, context).buffer
    )
    buffer = (
        SubtractBlackOperator()
        .execute(buffer, {**levels, "black_per_plane": black}, context)
        .buffer
    )
    return (
        NormalizePerPlaneOperator()
        .execute(
            buffer, {**levels, "b_max_per_plane": {k: float(v) for k, v in black.items()}}, context
        )
        .buffer
    )


def resolve_capture_noise(
    frame: RawFrame,
    cfa: ImageBuffer,
    pattern: tuple,
    *,
    manifest: dict[str, Any] | None,
    source: str = "AUTO",
    manual_model: dict[str, Any] | None = None,
    catalog: bool | str = "downloaded",
    snapshot: Any = None,
    external: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Per-phase noise parameters of this capture, and where they came from.

    Nothing connects to the network unless ``catalog`` is ``True`` or ``source`` is
    ``EXTERNAL``.
    """
    unknown = {"status": "unknown", "source": None, "reason": None}
    try:
        from sensor_noise_core import ResolveOptions, resolve_noise_model

        from scientific_raw.noise.adapters import adapt_noise_input
        from scientific_raw.noise.profile_catalog import catalog_noise_profile
    except ModuleNotFoundError as exc:
        return None, {**unknown, "reason": f"MISSING_PACKAGE:{exc.name}"}
    try:
        if external is None and source in ("AUTO", "EXTERNAL"):
            external, _ = catalog_noise_profile(
                frame, True if source == "EXTERNAL" else catalog, snapshot=snapshot
            )
        black, white = frame.sensor.black_level_per_plane, frame.sensor.white_level_per_plane
        raw = adapt_noise_input(
            cfa,
            frame,
            pattern,
            denominators_dn={p: float(white[p]) - float(black[p]) for p in ("R", "G1", "G2", "B")},
        )
        selected = resolve_noise_model(
            raw,
            manifest=manifest,
            manual_model=manual_model,
            external_profile=external,
            options=ResolveOptions(source=source),
        )
    except (ScientificRawError, OSError, ValueError, KeyError, TypeError) as exc:
        return None, {**unknown, "reason": str(exc)}
    if selected.get("status") != "usable":
        return None, {
            **unknown,
            "reason": selected.get("reason"),
            "attempts": selected.get("source_attempts"),
        }
    return selected["model"]["channels"], {
        "status": "modelled",
        "source": selected.get("source"),
        "reason": None,
        "model_sha256": selected.get("model_sha256"),
    }


def developed_noise_floor(
    channels: dict[str, dict[str, Any]],
    pattern: tuple,
    steps: list[Any],
    *,
    descriptor: Any,
    context: ProcessingContext,
    recipe: Any,
    neutral: tuple[float, float, float] | None,
    source: str,
    seed: int = 0,
) -> NoiseEstimate:
    """Develop noisy flat grey patches and measure the noise of the sharpened scales.

    ``steps`` are the reconstruction, colour and tone steps of the development;
    ``descriptor`` that of the normalized CFA. Grey is assumed: the noise after the
    colour matrix of a strongly coloured area differs.
    """
    from scientific_raw.provenance.executor import RecipeExecutor
    from scientific_raw.workflows.pipeline import build_default_registry

    executor = RecipeExecutor(build_default_registry())
    patch_recipe = recipe.model_copy(update={"steps": tuple(steps)})
    patch_context = context.model_copy(
        update={"applied_corrections": (), "metadata": {"backend": "cpu"}}
    )
    geometry = Geometry(
        visible_size=(_PATCH, _PATCH), visible_origin=descriptor.geometry.visible_origin
    )
    patch_descriptor = descriptor.model_copy(
        update={"geometry": geometry, "dtype": "float32", "domain": Domain.NORMALIZED_LINEAR_CFA}
    )
    weights = np.ones(3) if neutral is None else np.asarray(neutral, dtype=np.float64)
    weights = weights / weights.max()
    names = np.tile(np.array(pattern), (_PATCH // 2, _PATCH // 2))
    rng = np.random.default_rng(seed)
    inner = (slice(_EDGE, -_EDGE), slice(_EDGE, -_EDGE))
    measured: list[tuple[float, float, float]] = []
    for level in LEVELS:
        cfa = np.zeros((_PATCH, _PATCH), dtype=np.float64)
        for name, channel in channels.items():
            where = names == name
            signal = level * float(weights["RGB".index(name[0])])
            variance = float(channel.get("a", 0.0)) * signal + float(
                channel.get("b", channel.get("variance", 0.0))
            )
            cfa[where] = signal + rng.normal(0.0, np.sqrt(max(variance, 0.0)), int(where.sum()))
        out, _ = executor.execute(
            patch_recipe, ImageBuffer(cfa.astype(np.float32), patch_descriptor), patch_context
        )
        _, first, second, smooth = _bands(out.data[..., 1])
        measured.append(
            (float(smooth[inner].mean()), float(first[inner].std()), float(second[inner].std()))
        )
    measured.sort()
    kept = [measured[0]]
    for entry in measured[1:]:  # a saturating curve can repeat a level
        if entry[0] > kept[-1][0]:
            kept.append(entry)
    return NoiseEstimate(tuple(m[0] for m in kept), tuple((m[1], m[2]) for m in kept), source)
