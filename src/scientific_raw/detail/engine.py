"""Local spectral detail analysis of one linear, full-resolution channel.

Pure NumPy/SciPy: no GUI, no file access. Energies are variance contributions in
signal units squared: summed over every frequency, white noise of variance s2
gives s2, and a sinusoid of amplitude A gives A2/2.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

import numpy as np
from scipy.fft import fftfreq, rfft2, rfftfreq
from scipy.signal import get_window

from scientific_raw.core.errors import ErrorCode, ScientificRawError

# (name, low, high) radial frequency in cycles per pixel; low inclusive, high exclusive
# except for the top band, which includes Nyquist.
BANDS: tuple[tuple[str, float, float], ...] = (
    ("very_fine", 0.25, 0.5),
    ("fine", 0.125, 0.25),
    ("medium", 0.0625, 0.125),
    ("coarse", 0.015625, 0.0625),
)
BAND_NAMES = tuple(name for name, _, _ in BANDS)
WINDOW_SIZES = (64, 128, 256)
RADIAL_BINS = 32


class DetailState(IntEnum):
    VALID = 0
    LOW_CONFIDENCE = 1
    INSUFFICIENT_STRUCTURE = 2
    BELOW_NOISE_FLOOR = 3
    CLIPPED = 4
    INVALID_DATA = 5


@dataclass(frozen=True)
class DetailConfig:
    """Working conventions; none of these thresholds is a validated optimum."""

    window: int = 128
    stride: int | None = None  # half a window
    max_clipped_fraction: float = 0.001
    max_invalid_fraction: float = 0.001
    structure_floor: float = 1e-10  # total energy, an RMS of 1e-5 of full scale
    noise_sigmas: float = 3.0
    low_confidence_ratio: float = 2.0  # times the noise threshold

    def __post_init__(self) -> None:
        if self.window not in WINDOW_SIZES:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, f"Detail window must be one of {WINDOW_SIZES}"
            )
        stride = self.window // 2 if self.stride is None else self.stride
        if type(stride) is not int or stride <= 0 or stride % 2:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, "Detail stride must be a positive even integer"
            )
        object.__setattr__(self, "stride", stride)


@dataclass(frozen=True)
class NoiseTransfer:
    """Band energy left in the analysed channel per unit CFA variance of each color."""

    per_color: np.ndarray  # (3 colors R, G, B; bands)
    relative_spread: float  # std/mean of the total noise energy between windows
    exact: bool  # True when the reconstruction is linear, so colors superpose


@dataclass
class DetailResult:
    """Window grids; ``nan`` marks a value that was not computed."""

    config: DetailConfig
    image_shape: tuple[int, int]
    band_energy: np.ndarray  # (ny, nx, bands), observed
    fine_band_energy: np.ndarray  # (ny, nx), very fine plus fine
    hfer: np.ndarray  # percent
    centroid: np.ndarray  # cycles per pixel
    state: np.ndarray  # uint8 DetailState
    radial: np.ndarray  # (ny, nx, RADIAL_BINS) mean power density
    radial_frequency: np.ndarray
    noise_energy: np.ndarray | None = None  # (ny, nx, bands)
    provenance: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def grid_shape(self) -> tuple[int, int]:
        return self.state.shape  # type: ignore[return-value]

    def window_origin(self, row: int, column: int) -> tuple[int, int]:
        """``(x, y)`` of the top-left pixel of a window."""
        stride = int(self.config.stride or 0)
        return column * stride, row * stride

    def window_at(self, x: float, y: float) -> tuple[int, int] | None:
        """Grid cell whose window centre is closest to an image pixel."""
        rows, columns = self.grid_shape
        stride, half = int(self.config.stride or 0), self.config.window / 2
        column, row = int(round((x - half) / stride)), int(round((y - half) / stride))
        if not (0 <= row < rows and 0 <= column < columns):
            return None
        return row, column

    def window_info(self, row: int, column: int) -> dict[str, Any]:
        rows, columns = self.grid_shape
        if not (0 <= row < rows and 0 <= column < columns):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, "Window outside the analysis grid"
            )
        x, y = self.window_origin(row, column)
        observed = self.band_energy[row, column]
        noise = None if self.noise_energy is None else self.noise_energy[row, column]
        return {
            "row": row,
            "column": column,
            "x": x,
            "y": y,
            "size": self.config.window,
            "state": DetailState(int(self.state[row, column])).name,
            "fine_band_energy": _number(self.fine_band_energy[row, column]),
            "hfer_percent": _number(self.hfer[row, column]),
            "spectral_centroid_cyc_per_px": _number(self.centroid[row, column]),
            "band_energy": {n: _number(observed[i]) for i, n in enumerate(BAND_NAMES)},
            "band_noise_energy": None
            if noise is None
            else {n: _number(noise[i]) for i, n in enumerate(BAND_NAMES)},
            "radial_frequency_cyc_per_px": [float(v) for v in self.radial_frequency],
            "radial_power": [_number(v) for v in self.radial[row, column]],
        }

    def summary(self) -> dict[str, Any]:
        """Median and interquartile range over ``VALID`` windows only."""
        valid = self.state == DetailState.VALID
        total = int(self.state.size)

        def stats(values: np.ndarray) -> dict[str, float | None]:
            picked = values[valid & np.isfinite(values)]
            if not picked.size:
                return {"median": None, "p25": None, "p75": None}
            q = np.percentile(picked, (25, 50, 75))
            return {"median": float(q[1]), "p25": float(q[0]), "p75": float(q[2])}

        return {
            "windows": total,
            "valid_windows": int(valid.sum()),
            "valid_coverage_percent": 100.0 * float(valid.sum()) / total if total else None,
            "states": {s.name: int(np.count_nonzero(self.state == s)) for s in DetailState},
            "fine_band_energy": stats(self.fine_band_energy),
            "hfer_percent": stats(self.hfer),
            "spectral_centroid_cyc_per_px": stats(self.centroid),
            "bands": {name: stats(self.band_energy[..., i]) for i, name in enumerate(BAND_NAMES)},
        }


def _number(value: Any) -> float | None:
    number = float(value)
    return number if np.isfinite(number) else None


class _Spectrum:
    """Window weights and frequency bins shared by every tile of one analysis."""

    def __init__(self, size: int) -> None:
        self.size = size
        hann = get_window("hann", size).astype(np.float64)
        self.hann = np.outer(hann, hann)
        radius = np.hypot(fftfreq(size)[:, None], rfftfreq(size)[None, :]).ravel()
        # A real transform stores half of the plane; the other half repeats it.
        columns = np.full(size // 2 + 1, 2.0)
        columns[0] = columns[-1] = 1.0
        conjugate = np.tile(columns, size)
        masks = []
        for index, (_, low, high) in enumerate(BANDS):
            upper = radius <= high if index == 0 else radius < high
            masks.append((radius >= low) & upper)
        self.bands = np.stack(masks, axis=1) * conjugate[:, None]
        inside = self.bands.sum(axis=1)
        self.first_moment = inside * radius
        edges = np.linspace(0.0, 0.5, RADIAL_BINS + 1)
        bins = np.clip(np.digitize(radius, edges) - 1, 0, RADIAL_BINS - 1)
        counted = (radius > 0) & (radius <= 0.5)
        radial = np.zeros((radius.size, RADIAL_BINS))
        radial[counted, bins[counted]] = conjugate[counted]
        weight = radial.sum(axis=0)
        self.radial = radial / np.where(weight > 0, weight, 1.0)
        self.radial_frequency = 0.5 * (edges[:-1] + edges[1:])

    def power(self, tiles: np.ndarray, weights: np.ndarray) -> np.ndarray:
        """Normalized power of ``(n, size, size)`` tiles, flattened to ``(n, coefficients)``."""
        total = weights.sum(axis=(1, 2), keepdims=True)
        total[total == 0] = 1.0
        mean = (tiles * weights).sum(axis=(1, 2), keepdims=True) / total
        squared = (weights * weights).sum(axis=(1, 2))
        squared[squared == 0] = 1.0
        transform = rfft2((tiles - mean) * weights, workers=-1)
        power = (transform.real**2 + transform.imag**2).reshape(len(tiles), -1)
        return power / (self.size**2 * squared[:, None])


def _positions(length: int, window: int, stride: int) -> np.ndarray:
    return np.arange(0, length - window + 1, stride)


def _row_tiles(array: np.ndarray, y: int, xs: np.ndarray, size: int) -> np.ndarray:
    band = array[y : y + size]
    return np.stack([band[:, x : x + size] for x in xs])


def grid_shape(shape: tuple[int, int], config: DetailConfig) -> tuple[int, int]:
    stride = int(config.stride or 0)
    rows = len(_positions(shape[0], config.window, stride))
    columns = len(_positions(shape[1], config.window, stride))
    if not rows or not columns:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, "Image is smaller than the analysis window"
        )
    return rows, columns


def analyze_channel(
    image: np.ndarray,
    config: DetailConfig | None = None,
    *,
    clipped: np.ndarray | None = None,
    invalid: np.ndarray | None = None,
    noise_variance: np.ndarray | None = None,
    noise_transfer: NoiseTransfer | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> DetailResult:
    """Band energy of overlapping windows of a 2D linear channel.

    ``noise_variance`` is the CFA variance ``(ny, nx, 3)`` of R, G and B at the
    signal level of each window; with ``noise_transfer`` it gives the noise floor.
    """
    config = config or DetailConfig()
    data = np.asarray(image)
    if data.ndim != 2:
        raise ScientificRawError(ErrorCode.UNSUPPORTED_INPUT, "Detail analysis needs a 2D channel")
    for name, mask in (("clipped", clipped), ("invalid", invalid)):
        if mask is not None and mask.shape != data.shape:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, f"The {name} mask does not match the image"
            )
    rows, columns = grid_shape(data.shape, config)
    size, stride = config.window, int(config.stride or 0)
    if (noise_variance is None) != (noise_transfer is None):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, "Noise variance and noise transfer go together"
        )
    if noise_variance is not None and noise_variance.shape != (rows, columns, 3):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, "Noise variance does not match the analysis grid"
        )

    spectrum = _Spectrum(size)
    band_energy = np.full((rows, columns, len(BANDS)), np.nan, dtype=np.float32)
    radial = np.full((rows, columns, RADIAL_BINS), np.nan, dtype=np.float32)
    centroid = np.full((rows, columns), np.nan, dtype=np.float32)
    state = np.zeros((rows, columns), dtype=np.uint8)
    noise_energy = None
    if noise_variance is not None and noise_transfer is not None:
        noise_energy = (noise_variance @ noise_transfer.per_color).astype(np.float32)

    xs = _positions(data.shape[1], size, stride)
    area = size * size
    for row, y in enumerate(_positions(data.shape[0], size, stride)):
        if cancelled is not None and cancelled():
            raise InterruptedError("detail analysis cancelled")
        tiles = _row_tiles(data, y, xs, size).astype(np.float64)
        usable = np.isfinite(tiles)
        if invalid is not None:
            usable &= ~_row_tiles(invalid, y, xs, size)
        bad = 1.0 - usable.sum(axis=(1, 2)) / area
        saturated = np.zeros(columns)
        if clipped is not None:
            mask = _row_tiles(clipped, y, xs, size)
            saturated = mask.sum(axis=(1, 2)) / area
            usable &= ~mask
        tiles[~usable] = 0.0
        power = spectrum.power(tiles, spectrum.hann * usable)

        energies = power @ spectrum.bands
        total = energies.sum(axis=1)
        moment = power @ spectrum.first_moment
        row_state = np.full(columns, DetailState.VALID, dtype=np.uint8)
        if noise_energy is not None and noise_transfer is not None:
            threshold = noise_energy[row].sum(axis=1) * (
                1.0 + config.noise_sigmas * noise_transfer.relative_spread
            )
            row_state[total <= threshold * config.low_confidence_ratio] = DetailState.LOW_CONFIDENCE
            row_state[total <= threshold] = DetailState.BELOW_NOISE_FLOOR
        row_state[total <= config.structure_floor] = DetailState.INSUFFICIENT_STRUCTURE
        row_state[saturated > config.max_clipped_fraction] = DetailState.CLIPPED
        row_state[bad > config.max_invalid_fraction] = DetailState.INVALID_DATA
        state[row] = row_state

        measured = (row_state != DetailState.CLIPPED) & (row_state != DetailState.INVALID_DATA)
        band_energy[row, measured] = energies[measured]
        radial[row, measured] = (power @ spectrum.radial)[measured]
        ratio = measured & (
            (row_state == DetailState.VALID) | (row_state == DetailState.LOW_CONFIDENCE)
        )
        centroid[row, ratio] = moment[ratio] / total[ratio]

    fine = band_energy[..., 0] + band_energy[..., 1]
    total = band_energy.sum(axis=2)
    # HFER and the centroid are ratios: without a usable denominator they are not defined.
    with np.errstate(invalid="ignore", divide="ignore"):
        hfer = np.where(np.isfinite(centroid), 100.0 * fine / total, np.nan).astype(np.float32)

    warnings = []
    if noise_energy is None:
        warnings.append("NOISE_UNKNOWN: noise can appear as fine detail")
    elif noise_transfer is not None and not noise_transfer.exact:
        warnings.append("NOISE_APPROXIMATE: the demosaicing is not linear")
    return DetailResult(
        config=config,
        image_shape=(int(data.shape[0]), int(data.shape[1])),
        band_energy=band_energy,
        fine_band_energy=fine,
        hfer=hfer,
        centroid=centroid,
        state=state,
        radial=radial,
        radial_frequency=spectrum.radial_frequency,
        noise_energy=noise_energy,
        warnings=warnings,
    )


def measure_noise_transfer(
    green_of_cfa: Callable[[np.ndarray], np.ndarray],
    pattern: tuple[tuple[str, str], tuple[str, str]],
    config: DetailConfig,
    *,
    linear: bool,
    sigma: float = 1e-3,
    seed: int = 0,
) -> NoiseTransfer:
    """Run white noise of one CFA color at a time through the reconstruction.

    ``green_of_cfa`` is the same demosaicing used for the analysed image.
    """
    if not np.isfinite(sigma) or sigma <= 0:
        sigma = 1e-3
    size = max(512, 4 * config.window)
    rng = np.random.default_rng(seed)
    names = np.tile(np.array(pattern), (size // 2, size // 2))
    per_color = np.zeros((3, len(BANDS)))
    totals = []
    quiet = DetailConfig(window=config.window, stride=config.stride)
    for index, color in enumerate(("R", "G", "B")):
        cfa = np.full((size, size), 0.5, dtype=np.float64)
        where = np.char.startswith(names, color)
        cfa[where] += rng.normal(0.0, sigma, int(where.sum()))
        energies = analyze_channel(green_of_cfa(cfa.astype(np.float32)), quiet).band_energy
        energies = np.nan_to_num(energies.astype(np.float64))
        per_color[index] = energies.mean(axis=(0, 1)) / sigma**2
        totals.append(energies.sum(axis=2).ravel())
    total = np.sum(totals, axis=0)
    mean = float(total.mean())
    spread = float(total.std() / mean) if mean > 0 else 0.0
    return NoiseTransfer(per_color=per_color, relative_spread=spread, exact=linear)


def cfa_noise_variance(
    cfa: np.ndarray,
    pattern: tuple[tuple[str, str], tuple[str, str]],
    channels: dict[str, dict[str, Any]],
    config: DetailConfig,
) -> np.ndarray:
    """``(ny, nx, 3)`` R, G, B variance from a per-phase ``a*s + b`` or constant model."""
    rows, columns = grid_shape(cfa.shape, config)
    half, step = config.window // 2, int(config.stride or 0) // 2
    out = np.zeros((rows, columns, 3))
    greens = 0
    for py in range(2):
        for px in range(2):
            name = pattern[py][px]  # R, G1, G2 or B
            channel = channels[name]
            plane = cfa[py::2, px::2].astype(np.float64)
            integral = np.zeros((plane.shape[0] + 1, plane.shape[1] + 1))
            integral[1:, 1:] = np.nan_to_num(plane).cumsum(axis=0).cumsum(axis=1)
            y0, x0 = np.arange(rows) * step, np.arange(columns) * step
            mean = (
                integral[np.ix_(y0 + half, x0 + half)]
                - integral[np.ix_(y0, x0 + half)]
                - integral[np.ix_(y0 + half, x0)]
                + integral[np.ix_(y0, x0)]
            ) / half**2
            variance = float(channel.get("a", 0.0)) * np.maximum(mean, 0.0) + float(
                channel.get("b", channel.get("variance", 0.0))
            )
            index = "RGB".index(name[0])
            out[..., index] += variance
            greens += index == 1
    if greens:
        out[..., 1] /= greens
    return out
