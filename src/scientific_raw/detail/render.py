"""False-color rendering and export of a detail analysis."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from scientific_raw.color.icc import standard_profile
from scientific_raw.core.atomic_io import atomic_write_text
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.detail.engine import BAND_NAMES, BANDS, DetailResult, DetailState

SCHEMA_VERSION = "1.0.0"
ENERGY_MAPS = ("fine_band_energy", *BAND_NAMES)
MAPS = (*ENERGY_MAPS, "hfer", "centroid", "state")
# Fixed scales; energies are shown in dB relative to a signal of 1.0.
FIXED_RANGES = {
    **{name: (-70.0, -20.0) for name in ENERGY_MAPS},
    "hfer": (0.0, 100.0),
    "centroid": (0.0, 0.5),
}
MAP_UNITS = {**{name: "dB" for name in ENERGY_MAPS}, "hfer": "%", "centroid": "cyc/px", "state": ""}
STATE_COLORS = {
    DetailState.VALID: (38, 166, 91),
    DetailState.LOW_CONFIDENCE: (232, 190, 44),
    DetailState.INSUFFICIENT_STRUCTURE: (120, 120, 130),
    DetailState.BELOW_NOISE_FLOOR: (80, 110, 190),
    DetailState.CLIPPED: (214, 69, 65),
    DetailState.INVALID_DATA: (170, 60, 170),
}
_VIRIDIS = np.array(
    [
        [68, 1, 84],
        [72, 40, 120],
        [62, 74, 137],
        [49, 104, 142],
        [38, 130, 142],
        [31, 158, 137],
        [53, 183, 121],
        [110, 206, 88],
        [181, 222, 43],
        [253, 231, 37],
    ],
    dtype=np.float64,
)
_CELL = 8  # overlay pixels per window step, enough to draw the hatching


def viridis(values: np.ndarray) -> np.ndarray:
    """RGB uint8 of values in [0, 1] on a perceptually uniform sequential scale."""
    position = np.clip(np.nan_to_num(values), 0.0, 1.0) * (len(_VIRIDIS) - 1)
    low = np.minimum(position.astype(int), len(_VIRIDIS) - 2)
    fraction = (position - low)[..., None]
    return np.rint(_VIRIDIS[low] * (1 - fraction) + _VIRIDIS[low + 1] * fraction).astype(np.uint8)


def map_values(result: DetailResult, name: str) -> np.ndarray:
    """One map in display units: energies in dB, ``nan`` where not computed."""
    if name not in MAPS:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Unknown detail map {name!r}")
    if name == "state":
        return result.state.astype(np.float64)
    if name == "hfer":
        return result.hfer.astype(np.float64)
    if name == "centroid":
        return result.centroid.astype(np.float64)
    source = (
        result.fine_band_energy
        if name == "fine_band_energy"
        else result.band_energy[..., BAND_NAMES.index(name)]
    )
    values = source.astype(np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        return 10.0 * np.log10(np.where(values > 0, values, np.nan))


@dataclass(frozen=True)
class MapImage:
    rgba: np.ndarray  # _CELL pixels per window step
    low: float | None
    high: float | None
    unit: str
    relative: bool  # scale taken from this image: not comparable between images


def render_map(
    result: DetailResult,
    name: str = "fine_band_energy",
    *,
    limits: tuple[float, float] | None = None,
) -> MapImage:
    """Color one map; windows that are not ``VALID`` are hatched, never interpolated."""
    values = map_values(result, name)
    relative = False
    low: float | None = None
    high: float | None = None
    if name == "state":
        colors = np.zeros((*values.shape, 3), dtype=np.uint8)
        for state, color in STATE_COLORS.items():
            colors[result.state == state] = color
        shown = np.ones(values.shape, dtype=bool)
    else:
        shown = np.isfinite(values) & (
            (result.state == DetailState.VALID) | (result.state == DetailState.LOW_CONFIDENCE)
        )
        if limits is None:
            relative = True
            picked = values[shown]
            limits = (
                (float(np.percentile(picked, 1)), float(np.percentile(picked, 99)))
                if picked.size
                else FIXED_RANGES[name]
            )
        low, high = float(limits[0]), float(limits[1])
        if not high > low:
            high = low + 1.0
        colors = viridis((values - low) / (high - low))

    rgba = np.zeros((*values.shape, 4), dtype=np.uint8)
    rgba[..., :3] = colors
    rgba[..., 3] = np.where(shown, 255, 0)
    rgba = np.repeat(np.repeat(rgba, _CELL, axis=0), _CELL, axis=1)
    y, x = np.mgrid[0 : rgba.shape[0], 0 : rgba.shape[1]]
    stripes = (x + y) % _CELL < 2
    expand = np.ones((_CELL, _CELL), dtype=bool)
    hidden = np.kron(~shown, expand)
    weak = np.kron(shown & (result.state == DetailState.LOW_CONFIDENCE), expand)
    if name != "state":
        rgba[hidden & stripes] = (150, 150, 150, 200)
        rgba[weak & stripes] = (40, 40, 40, 230)
    return MapImage(rgba=rgba, low=low, high=high, unit=MAP_UNITS[name], relative=relative)


def overlay_rect(result: DetailResult) -> tuple[float, float, float, float]:
    """``(x, y, width, height)`` in image pixels: one cell per step, on the window centres."""
    rows, columns = result.grid_shape
    stride = int(result.config.stride or 0)
    offset = (result.config.window - stride) / 2.0
    return offset, offset, float(columns * stride), float(rows * stride)


def composite(
    gray_u8: np.ndarray, scale: int, result: DetailResult, image: MapImage, opacity: float = 0.65
) -> np.ndarray:
    """RGB uint8 of the display image with the map over it; ``scale`` is its reduction factor."""
    base = np.repeat(gray_u8[..., None], 3, axis=2).astype(np.float32)
    x, y, width, height = overlay_rect(result)
    left, top = int(round(x / scale)), int(round(y / scale))
    size = (max(1, int(round(width / scale))), max(1, int(round(height / scale))))
    layer = np.asarray(Image.fromarray(image.rgba, "RGBA").resize(size, Image.Resampling.NEAREST))
    layer = layer[: base.shape[0] - top, : base.shape[1] - left]
    alpha = layer[..., 3:4].astype(np.float32) / 255.0 * float(np.clip(opacity, 0.0, 1.0))
    area = base[top : top + layer.shape[0], left : left + layer.shape[1]]
    area += alpha * (layer[..., :3].astype(np.float32) - area)
    return np.rint(base).astype(np.uint8)


def png_bytes(rgb: np.ndarray) -> bytes:
    stream = io.BytesIO()
    srgb = standard_profile("srgb", "trc").data
    Image.fromarray(rgb, "RGB").save(stream, "PNG", icc_profile=srgb)
    return stream.getvalue()


def report(result: DetailResult) -> dict[str, Any]:
    """Versioned JSON-safe description of one analysis; maps travel in the NPZ."""
    config = result.config
    return {
        "schema_version": SCHEMA_VERSION,
        "document_type": "scientific_raw.detail_analysis",
        "analysis": {
            "window_px": config.window,
            "stride_px": config.stride,
            "window_function": "hann",
            "image_size_px": [result.image_shape[1], result.image_shape[0]],
            "grid_rows_columns": list(result.grid_shape),
            "bands_cyc_per_px": {name: [low, high] for name, low, high in BANDS},
            "energy_unit": "signal_squared_variance_contribution",
            "max_clipped_fraction": config.max_clipped_fraction,
            "max_invalid_fraction": config.max_invalid_fraction,
            "structure_floor": config.structure_floor,
            "noise_sigmas": config.noise_sigmas,
            "low_confidence_ratio": config.low_confidence_ratio,
            "display_interpolated": False,
        },
        "provenance": result.provenance,
        "summary": result.summary(),
        "warnings": list(result.warnings),
    }


def export_paths(target: Path) -> tuple[Path, Path, Path]:
    base = Path(target)
    if base.suffix.lower() not in (".json", ""):
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Detail export needs a .json path")
    return base.with_suffix(".json"), base.with_suffix(".npz"), base.with_suffix(".png")


def export_analysis(
    result: DetailResult,
    target: Path,
    *,
    preview: np.ndarray | None = None,
    preview_scale: int = 1,
    map_name: str = "fine_band_energy",
    limits: tuple[float, float] | None = None,
    opacity: float = 0.65,
    overwrite: bool = False,
) -> dict[str, str]:
    """Write the JSON report, the numeric maps (NPZ) and the picture of one map (PNG)."""
    json_path, npz_path, png_path = export_paths(target)
    paths = [json_path, npz_path] + ([png_path] if preview is not None else [])
    existing = [p.name for p in paths if p.exists()]
    if existing and not overwrite:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, f"Files already exist: {', '.join(existing)}"
        )
    document = report(result)
    arrays: dict[str, np.ndarray] = {
        "band_energy": result.band_energy,
        "fine_band_energy": result.fine_band_energy,
        "hfer_percent": result.hfer,
        "spectral_centroid": result.centroid,
        "state": result.state,
        "radial_power": result.radial,
        "radial_frequency": result.radial_frequency,
    }
    if result.noise_energy is not None:
        arrays["noise_energy"] = result.noise_energy
    np.savez_compressed(npz_path, **arrays)
    written = {"npz": str(npz_path)}
    if preview is not None:
        picture = render_map(result, map_name, limits=limits)
        png_path.write_bytes(png_bytes(composite(preview, preview_scale, result, picture, opacity)))
        written["png"] = str(png_path)
        document["picture"] = {
            "map": map_name,
            "low": picture.low,
            "high": picture.high,
            "unit": picture.unit,
            "relative_scale": picture.relative,
        }
    atomic_write_text(
        json_path, json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    return {"json": str(json_path), **written}
