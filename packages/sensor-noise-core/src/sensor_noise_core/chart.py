"""Single-capture spatial CFA noise analysis, diagnostic-only pending validation."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass

import numpy as np
from scipy.optimize import least_squares, nnls
from scipy.stats import chi2

from sensor_noise_core.domain import PHASES
from sensor_noise_core.types import PatchROI, RawNoiseInput


@dataclass(frozen=True)
class ChartConfig:
    block_size_plane: int = 12
    min_valid_samples_block: int = 96
    min_block_coverage: float = 0.8
    min_valid_samples_patch_plane: int = 256
    min_blocks_patch_plane: int = 3
    max_saturated_fraction: float = 0.001
    max_near_saturation_fraction: float = 0.01
    max_black_clipped_fraction: float = 0.0
    max_robust_scale_disagreement: float = 0.35
    max_abs_lag1_correlation: float | None = None
    min_distinct_signal_levels: int = 5
    min_signal_span: float = 0.10
    min_level_separation: float = 0.01
    bootstrap_replicates: int = 200
    seed: int = 0
    max_roi_pixels: int = 4_000_000
    max_total_blocks: int = 100_000
    max_rois: int = 512
    # Texture-robust estimator (0.3.0). "haar_median": median over blocks of the diagonal Haar variance,
    # corrected by the chi-square median; "residual_mean": legacy plane-fit residual, dof-weighted mean.
    variance_statistic: str = "haar_median"
    # Patch is rejected when median(residual variance) / median(Haar variance) exceeds this (low-frequency
    # structure). Initial value, not independently validated. None disables the screen.
    max_structure_ratio: float | None = 1.5
    # Adds p*x^2 (multiplicative, PRNU-like and non-uniformity) as a nuisance term of the spatial fit.
    prnu_term: bool = True
    max_prnu_relative: float = 0.02
    min_levels_for_prnu: int = 8
    min_span_for_prnu: float = 0.2
    # b identification: 95 % bootstrap upper/lower ratio and minimum share of a*x_min (initial values).
    b_max_interval_ratio: float = 4.0
    b_min_fraction_of_signal_variance: float = 0.02

    def __post_init__(self) -> None:
        for name in (
            "block_size_plane",
            "min_valid_samples_block",
            "min_valid_samples_patch_plane",
            "min_blocks_patch_plane",
            "min_distinct_signal_levels",
            "bootstrap_replicates",
            "max_roi_pixels",
            "max_total_blocks",
            "max_rois",
        ):
            v = getattr(self, name)
            if type(v) is not int or v < (0 if name == "bootstrap_replicates" else 1):
                raise ValueError(f"invalid {name}")
        if (
            self.block_size_plane < 2
            or self.min_distinct_signal_levels < 3
            or type(self.seed) is not int
            or self.seed < 0
        ):
            raise ValueError("invalid block size, minimum levels or seed")
        for name in (
            "min_block_coverage",
            "max_saturated_fraction",
            "max_near_saturation_fraction",
            "max_black_clipped_fraction",
            "max_robust_scale_disagreement",
        ):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or not 0 <= value <= 1
            ):
                raise ValueError(f"invalid {name}")
        for name in ("min_signal_span", "min_level_separation"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError(f"invalid {name}")
        value = self.max_abs_lag1_correlation
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not 0 < value < 1
        ):
            raise ValueError("invalid max_abs_lag1_correlation")
        if self.variance_statistic not in ("haar_median", "residual_mean"):
            raise ValueError("invalid variance_statistic")
        value = self.max_structure_ratio
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value <= 1
        ):
            raise ValueError("invalid max_structure_ratio")
        if (
            type(self.prnu_term) is not bool
            or type(self.min_levels_for_prnu) is not int
            or self.min_levels_for_prnu < 3
        ):
            raise ValueError("invalid prnu configuration")
        for name in (
            "max_prnu_relative",
            "min_span_for_prnu",
            "b_max_interval_ratio",
            "b_min_fraction_of_signal_variance",
        ):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError(f"invalid {name}")


def polygon_mask(shape: tuple[int, int], polygon: np.ndarray) -> np.ndarray:
    """Even-odd rasterization at RAW pixel centers; no interpolation of CFA."""
    height, width = shape
    y, x = np.indices(shape, dtype=np.float64)
    x += 0.5
    y += 0.5
    inside = np.zeros(shape, dtype=bool)
    p = np.asarray(polygon, dtype=np.float64)
    previous = p[-1]
    for current in p:
        x0, y0 = previous
        x1, y1 = current
        if y1 != y0:
            crossing = ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
            inside ^= crossing
        previous = current
    return inside


def _roi_bounds(roi: PatchROI) -> tuple[int, int, int, int]:
    if roi.raster_mask is not None and roi.raster_origin is not None:
        x0, y0 = roi.raster_origin
        h, w = roi.raster_mask.shape
        return x0, y0, x0 + w, y0 + h
    x0, y0 = np.floor(np.min(roi.sampling_polygon, axis=0)).astype(int)
    x1, y1 = np.ceil(np.max(roi.sampling_polygon, axis=0)).astype(int)
    return int(x0), int(y0), int(x1), int(y1)


def _roi_raster(roi: PatchROI, bounds: tuple[int, int, int, int]) -> np.ndarray:
    x0, y0, x1, y1 = bounds
    if roi.raster_mask is None or roi.raster_origin is None:
        return polygon_mask((y1 - y0, x1 - x0), roi.sampling_polygon - np.array([x0, y0]))
    ox, oy = roi.raster_origin
    result = np.zeros((y1 - y0, x1 - x0), dtype=bool)
    ix0, iy0 = max(x0, ox), max(y0, oy)
    ix1, iy1 = min(x1, ox + roi.raster_mask.shape[1]), min(y1, oy + roi.raster_mask.shape[0])
    if ix1 > ix0 and iy1 > iy0:
        result[iy0 - y0 : iy1 - y0, ix0 - x0 : ix1 - x0] = roi.raster_mask[
            iy0 - oy : iy1 - oy, ix0 - ox : ix1 - ox
        ]
    return result


def _block(
    values: np.ndarray, mask: np.ndarray, config: ChartConfig
) -> tuple[dict | None, str | None]:
    n = int(mask.sum())
    if n < max(config.min_valid_samples_block, math.ceil(mask.size * config.min_block_coverage)):
        return None, "INSUFFICIENT_SUPPORT"
    yy, xx = np.indices(values.shape)
    design = np.column_stack((np.ones(n), xx[mask], yy[mask]))
    sample = values[mask].astype(np.float64, copy=False)
    coeff, _, rank, _ = np.linalg.lstsq(design, sample, rcond=None)
    if rank != 3 or n <= rank:
        return None, "INSUFFICIENT_SUPPORT"
    residual = sample - design @ coeff
    var = float(np.dot(residual, residual) / (n - rank))
    sigma = math.sqrt(var)
    mad = float(np.median(np.abs(residual - np.median(residual))) / 0.67448975)
    disagreement = abs(sigma - mad) / max(sigma, mad) if max(sigma, mad) > 0 else 0.0
    if disagreement > config.max_robust_scale_disagreement:
        return None, "ESTIMATOR_DISAGREEMENT"
    # Haar coefficients only use non-overlapping complete 2x2 supports.
    h, w = values.shape
    h -= h % 2
    w -= w % 2
    v = values[:h, :w]
    m = mask[:h, :w]
    complete = m[::2, ::2] & m[1::2, ::2] & m[::2, 1::2] & m[1::2, 1::2]
    haar = (v[::2, ::2] - v[::2, 1::2] - v[1::2, ::2] + v[1::2, 1::2]) / 2
    hn = int(np.count_nonzero(complete))
    hv = float(np.var(haar[complete], ddof=1)) if hn > 1 else None
    residual_grid = np.full(values.shape, np.nan)
    residual_grid[mask] = residual
    correlations: dict[str, float | None] = {}
    for label, left, right in (
        ("horizontal", residual_grid[:, :-1], residual_grid[:, 1:]),
        ("vertical", residual_grid[:-1, :], residual_grid[1:, :]),
    ):
        usable = np.isfinite(left) & np.isfinite(right)
        u, v2 = left[usable], right[usable]
        if len(u) > 2 and np.std(u) > 0 and np.std(v2) > 0:
            correlations[label] = float(np.corrcoef(u, v2)[0, 1])
        else:
            correlations[label] = None
    if config.max_abs_lag1_correlation is not None and any(
        value is not None and abs(value) > config.max_abs_lag1_correlation
        for value in correlations.values()
    ):
        return None, "STRUCTURE"
    return {
        "mean": float(np.mean(sample)),
        "variance": var,
        "sigma_mad": mad,
        "haar_variance": hv,
        "haar_count": hn if hv is not None else 0,
        "count": n,
        "dof": n - int(rank),
        "gradient": [float(coeff[1]), float(coeff[2])],
        "lag1_correlation": correlations,
    }, None


def _fit(mu: np.ndarray, var: np.ndarray, dof: np.ndarray) -> tuple[float, float]:
    design = np.column_stack((mu, np.ones_like(mu)))
    initial, _ = nnls(design, var)
    # Stabilized scale from initial prediction, not inverse observed variance.
    prediction = design @ initial
    floor = max(float(np.median(var)) * 0.1, np.finfo(np.float64).tiny)
    effective_dof = np.minimum(dof, np.median(dof))
    scale = np.maximum(prediction, floor) * np.sqrt(2.0 / np.maximum(effective_dof, 1.0))
    result = least_squares(
        lambda p: (design @ p - var) / scale,
        initial,
        bounds=(0, np.inf),
        loss="soft_l1",
        x_scale="jac",
    )
    if not result.success or not np.isfinite(result.x).all():
        raise ValueError("noise fit did not converge")
    return float(result.x[0]), float(result.x[1])


def _fit3(
    mu: np.ndarray, var: np.ndarray, dof: np.ndarray, p_max: float
) -> tuple[float, float, float]:
    """v = a*x + b + p*x^2 with 0<=a,b and 0<=p<=p_max; p is a nuisance term, never an operating coefficient."""
    design = np.column_stack((mu, np.ones_like(mu), mu * mu))
    upper = np.array([np.inf, np.inf, p_max])
    initial, _ = nnls(design, var)
    initial = np.minimum(initial, upper)
    prediction = design @ initial
    floor = max(float(np.median(var)) * 0.1, np.finfo(np.float64).tiny)
    effective_dof = np.minimum(dof, np.median(dof))
    scale = np.maximum(prediction, floor) * np.sqrt(2.0 / np.maximum(effective_dof, 1.0))
    result = least_squares(
        lambda p: (design @ p - var) / scale,
        initial,
        bounds=(0, upper),
        loss="soft_l1",
        x_scale="jac",
    )
    if not result.success or not np.isfinite(result.x).all():
        raise ValueError("noise fit did not converge")
    return float(result.x[0]), float(result.x[1]), float(result.x[2])


def characterize_chart(
    raw: RawNoiseInput,
    rois: list[PatchROI],
    config: ChartConfig = ChartConfig(),
    *,
    cancelled: Callable[[], bool] | None = None,
) -> dict:
    """Estimate spatial NLF using native CFA blocks. Never authorizes restoration.

    ROI polygons are defined in the same RAW_VISIBLE coordinates as the input.
    The caller must establish the capture/geometry association before calling.
    """
    if not isinstance(raw, RawNoiseInput) or not isinstance(config, ChartConfig):
        raise ValueError("validated raw input and configuration required")
    if any(not isinstance(roi, PatchROI) for roi in rois):
        raise ValueError("all ROIs must be PatchROI")
    if len(rois) > config.max_rois:
        raise ValueError("analysis exceeds configured max_rois")
    if len({r.patch_id for r in rois}) != len(rois):
        raise ValueError("patch IDs must be unique")
    result: dict = {
        "status": "insufficient_data",
        "application_policy": "diagnostic_only",
        "method": "CC_NLF_01",
        "algorithm_version": "0.3.0.dev0",
        "capture_sha256": raw.capture_sha256,
        "configuration": asdict(config),
        "warnings": [
            "TEMPORAL_NOISE_NOT_ISOLATED",
            "METHOD_NOT_INDEPENDENTLY_VALIDATED",
            "STRUCTURE_SCREENING_INCOMPLETE",
            "LOPO_ENDPOINTS_NOT_VALIDATED",
        ],
        "patches": [],
        "channels": {},
    }
    if raw.near_saturation_mask is None:
        result["warnings"].append("NEAR_SATURATION_MASK_UNAVAILABLE")
    if raw.black_clipped_mask is None:
        result["warnings"].append("BLACK_CLIPPING_UNVERIFIED")
    if any(roi.capture_sha256 is None for roi in rois):
        result["warnings"].append("ROI_CAPTURE_BINDING_NOT_VERIFIED")
    if any(roi.capture_sha256 not in (None, raw.capture_sha256) for roi in rois):
        raise ValueError("ROI capture does not match CFA capture")
    overlaps: set[str] = set()
    for i, first in enumerate(rois):
        if cancelled is not None and cancelled():
            raise InterruptedError("noise characterization cancelled")
        p = _roi_bounds(first)
        for second in rois[i + 1 :]:
            q = _roi_bounds(second)
            x0, y0 = max(0, p[0], q[0]), max(0, p[1], q[1])
            x1, y1 = min(raw.mosaic.shape[1], p[2], q[2]), min(raw.mosaic.shape[0], p[3], q[3])
            if x1 <= x0 or y1 <= y0:
                continue
            if (x1 - x0) * (y1 - y0) > config.max_roi_pixels:
                raise ValueError("overlap check exceeds configured max_roi_pixels")
            bounds = (x0, y0, x1, y1)
            if np.any(_roi_raster(first, bounds) & _roi_raster(second, bounds)):
                overlaps.update((first.patch_id, second.patch_id))
    phase_points: dict[str, list[dict]] = {p: [] for p in PHASES}
    total_blocks = 0
    for roi in rois:
        if cancelled is not None and cancelled():
            raise InterruptedError("noise characterization cancelled")
        patch: dict = {
            "patch_id": roi.patch_id,
            "is_neutral": roi.is_neutral,
            "quality_status": roi.quality_status,
            "channels": {},
        }
        if roi.patch_id in overlaps:
            patch["rejection"] = "OVERLAPPING_ROI"
            result["patches"].append(patch)
            continue
        polygon = roi.sampling_polygon
        height, width = raw.mosaic.shape
        if (
            np.any(polygon[:, 0] < 0)
            or np.any(polygon[:, 0] > width)
            or np.any(polygon[:, 1] < 0)
            or np.any(polygon[:, 1] > height)
        ):
            patch["rejection"] = "ROI_OUT_OF_BOUNDS"
            result["patches"].append(patch)
            continue
        x0, y0, x1, y1 = _roi_bounds(roi)
        if x0 < 0 or y0 < 0 or x1 > width or y1 > height:
            patch["rejection"] = "ROI_OUT_OF_BOUNDS"
            result["patches"].append(patch)
            continue
        if x1 <= x0 or y1 <= y0:
            patch["rejection"] = "INSUFFICIENT_SUPPORT"
            result["patches"].append(patch)
            continue
        if (x1 - x0) * (y1 - y0) > config.max_roi_pixels:
            raise ValueError("ROI exceeds configured max_roi_pixels")
        roi_mask = _roi_raster(roi, (x0, y0, x1, y1))
        roi_slice = np.s_[y0:y1, x0:x1]
        for row in range(2):
            for col in range(2):
                phase = raw.domain.layout.pattern[(row + y0) % 2][(col + x0) % 2]
                selection = roi_mask[row::2, col::2]
                data = raw.mosaic[roi_slice][row::2, col::2]
                sat = raw.saturation_mask[roi_slice][row::2, col::2]
                valid = raw.valid_mask[roi_slice][row::2, col::2] & ~sat
                if raw.defect_mask is not None:
                    valid &= ~raw.defect_mask[roi_slice][row::2, col::2]
                near = (
                    raw.near_saturation_mask[roi_slice][row::2, col::2]
                    if raw.near_saturation_mask is not None
                    else np.zeros_like(sat)
                )
                black_clipped = (
                    raw.black_clipped_mask[roi_slice][row::2, col::2]
                    if raw.black_clipped_mask is not None
                    else np.zeros_like(sat)
                )
                count = int(selection.sum())
                saturated = int((selection & sat).sum())
                near_count = int((selection & near).sum())
                black_count = int((selection & black_clipped).sum())
                info: dict = {
                    "total": count,
                    "saturated": saturated,
                    "near_saturated": near_count,
                    "black_clipped": black_count,
                    "blocks": [],
                    "rejections": [],
                }
                patch["channels"][phase] = info
                if (
                    not count
                    or saturated / count > config.max_saturated_fraction
                    or near_count / count > config.max_near_saturation_fraction
                    or black_count / count > config.max_black_clipped_fraction
                ):
                    info["rejections"].append("CLIPPING" if count else "INSUFFICIENT_SUPPORT")
                    continue
                selected_valid = selection & valid & ~near & ~black_clipped
                if int(selected_valid.sum()) < config.min_valid_samples_patch_plane:
                    info["rejections"].append("INSUFFICIENT_SUPPORT")
                    continue
                size = config.block_size_plane
                for y in range(0, data.shape[0] - size + 1, size):
                    if cancelled is not None and cancelled():
                        raise InterruptedError("noise characterization cancelled")
                    for x in range(0, data.shape[1] - size + 1, size):
                        block_mask = selected_valid[y : y + size, x : x + size]
                        if not block_mask.any():
                            continue
                        total_blocks += 1
                        if total_blocks > config.max_total_blocks:
                            raise ValueError("analysis exceeds configured max_total_blocks")
                        stats, reason = _block(data[y : y + size, x : x + size], block_mask, config)
                        if stats is not None:
                            stats["origin_raw_yx"] = [y0 + row + 2 * y, x0 + col + 2 * x]
                            info["blocks"].append(stats)
                        else:
                            info["rejections"].append(reason)
                blocks = info["blocks"]
                if len(blocks) < config.min_blocks_patch_plane:
                    info["rejections"].append("INSUFFICIENT_BLOCKS")
                    continue
                weights = np.array([b["dof"] for b in blocks], dtype=np.float64)
                scales = np.sqrt([b["variance"] for b in blocks])
                info["between_block_sigma_cv"] = (
                    float(np.std(scales) / np.mean(scales)) if np.mean(scales) > 0 else None
                )
                mean_level = float(np.average([b["mean"] for b in blocks], weights=weights))
                if config.variance_statistic == "haar_median":
                    haar_blocks = [
                        b for b in blocks if b["haar_variance"] is not None and b["haar_count"] > 3
                    ]
                    if len(haar_blocks) < config.min_blocks_patch_plane:
                        info["rejections"].append("INSUFFICIENT_BLOCKS")
                        continue
                    haar_var = np.array([b["haar_variance"] for b in haar_blocks])
                    haar_n = np.array([b["haar_count"] for b in haar_blocks])
                    dof_median = int(np.median(haar_n)) - 1
                    # Median of a sample variance with dof_median dof is biased low; undo with the chi-square median.
                    correction = float(chi2.ppf(0.5, dof_median) / dof_median)
                    residual_median = float(np.median([b["variance"] for b in haar_blocks]))
                    structure_ratio = (
                        residual_median / float(np.median(haar_var))
                        if np.median(haar_var) > 0
                        else None
                    )
                    info["structure_ratio"] = structure_ratio
                    if (
                        config.max_structure_ratio is not None
                        and structure_ratio is not None
                        and structure_ratio > config.max_structure_ratio
                    ):
                        info["rejections"].append("STRUCTURE")
                        continue
                    point = {
                        "patch_id": roi.patch_id,
                        "mean": mean_level,
                        "variance": float(np.median(haar_var) / correction),
                        "dof": float(np.sum(haar_n - 1)),
                        "blocks": len(haar_blocks),
                        "structure_ratio": structure_ratio,
                    }
                else:
                    point = {
                        "patch_id": roi.patch_id,
                        "mean": mean_level,
                        "variance": float(
                            np.average([b["variance"] for b in blocks], weights=weights)
                        ),
                        "dof": float(weights.sum()),
                        "blocks": len(blocks),
                    }
                if point["mean"] <= 0:
                    info["rejections"].append("NON_POSITIVE_SIGNAL")
                    continue
                info["observation"] = point
                phase_points[phase].append(point)
        result["patches"].append(patch)
    rng = np.random.default_rng(config.seed)
    for phase in PHASES:
        points = sorted(phase_points[phase], key=lambda v: v["mean"])
        distinct: list[float] = []
        for p in points:
            if not distinct or p["mean"] - distinct[-1] >= config.min_level_separation:
                distinct.append(p["mean"])
        entry: dict = {"status": "insufficient_data", "points": points, "levels": len(distinct)}
        result["channels"][phase] = entry
        if (
            len(distinct) < config.min_distinct_signal_levels
            or distinct[-1] - distinct[0] < config.min_signal_span
        ):
            entry["reason"] = "INSUFFICIENT_LEVELS_OR_SPAN"
            continue
        mu = np.array([p["mean"] for p in points])
        var = np.array([p["variance"] for p in points])
        dof = np.array([p["dof"] for p in points])
        use_prnu = (
            config.prnu_term
            and len(distinct) >= config.min_levels_for_prnu
            and distinct[-1] - distinct[0] >= config.min_span_for_prnu
        )
        p_max = config.max_prnu_relative**2

        def fit(m: np.ndarray, v: np.ndarray, d: np.ndarray) -> tuple[float, float, float]:
            if use_prnu:  # noqa: B023 - called only within this iteration
                return _fit3(m, v, d, p_max)  # noqa: B023
            a_, b_ = _fit(m, v, d)
            return a_, b_, 0.0

        try:
            a, b, prnu = fit(mu, var, dof)
        except (ValueError, RuntimeError):
            entry["reason"] = "FIT_FAILED"
            continue
        pred = a * mu + b + prnu * mu * mu
        denom = float(np.sum((var - np.mean(var)) ** 2))
        relative = np.abs(pred - var) / np.maximum(var, np.finfo(float).tiny)
        lopo = []
        for i in range(len(mu)):
            keep = np.arange(len(mu)) != i
            if mu[i] < np.min(mu[keep]) or mu[i] > np.max(mu[keep]):
                continue
            try:
                la, lb, lp = fit(mu[keep], var[keep], dof[keep])
                lopo.append(
                    {
                        "patch_id": points[i]["patch_id"],
                        "relative_error": float(
                            abs(la * mu[i] + lb + lp * mu[i] ** 2 - var[i])
                            / max(var[i], np.finfo(float).tiny)
                        ),
                    }
                )
            except (ValueError, RuntimeError):
                continue
        boot = []
        for _ in range(config.bootstrap_replicates):
            if cancelled is not None and cancelled():
                raise InterruptedError("noise characterization cancelled")
            idx = rng.integers(0, len(mu), size=len(mu))
            if np.ptp(mu[idx]) < config.min_signal_span:
                continue
            try:
                boot.append(fit(mu[idx], var[idx], dof[idx]))
            except (ValueError, RuntimeError):
                continue
        interval = (
            np.percentile(np.array(boot)[:, :2], [2.5, 97.5], axis=0).tolist()
            if len(boot) >= 20
            else None
        )
        # b is identified only when the bootstrap interval excludes zero by a real margin AND is narrow
        # (upper/lower <= config.b_max_interval_ratio). A lower bound that is merely >0 (e.g. 1e-30) is not
        # identification. None when no usable bootstrap exists.
        if interval is not None:
            lo, hi = float(interval[0][1]), float(interval[1][1])
            b_identified = bool(
                lo > 0.0
                and hi / lo <= config.b_max_interval_ratio
                and lo >= config.b_min_fraction_of_signal_variance * a * float(mu.min())
            )
        else:
            b_identified = None
        entry.update(
            {
                "status": "estimated",
                "a": a,
                "b": b,
                "b_identified": b_identified,
                "prnu_like_p": prnu if use_prnu else None,
                "prnu_like_relative": math.sqrt(prnu) if use_prnu else None,
                "variance_statistic": config.variance_statistic,
                "observed_range": [float(mu.min()), float(mu.max())],
                "rmse_variance": float(np.sqrt(np.mean((pred - var) ** 2))),
                "r2": float(1 - np.sum((pred - var) ** 2) / denom) if denom > 0 else None,
                "relative_error_median": float(np.median(relative)),
                "relative_error_p90": float(np.percentile(relative, 90)),
                "leave_one_patch_out_interpolated": lopo,
                "bootstrap_valid": len(boot),
                "bootstrap_interval_95": interval,
                "bootstrap_requested": config.bootstrap_replicates,
                "bootstrap_valid_fraction": len(boot) / config.bootstrap_replicates
                if config.bootstrap_replicates
                else None,
                "bootstrap_scope": "conditional_spatial_patch_resampling",
            }
        )
    for phase in PHASES:
        channel = result["channels"][phase]
        if channel["status"] == "estimated" and channel.get("b_identified") is not True:
            result["warnings"].append(f"NOISE_B_NOT_IDENTIFIED:{phase}")
    if all(result["channels"][phase]["status"] == "estimated" for phase in PHASES):
        result["status"] = "estimated"
    return result
