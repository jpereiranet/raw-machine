"""Deterministic chart patch geometry in superpixel preview coordinates."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from scientific_raw.measurement.regions import Region


@dataclass(frozen=True)
class PatchRegion:
    patch_id: str
    preview: Region
    raw: Region
    polygon: tuple[tuple[float, float], ...] = ()
    raw_selection: np.ndarray | None = None
    sampling_polygon: tuple[tuple[float, float], ...] = ()


CHART_ORIENTATIONS = (0, 90, 180, 270)


def orient_corners(corners: tuple, orientation: int = 0) -> np.ndarray:
    """Remap the (origin, horizontal end, vertical end) of a ROI to a rotated chart.

    ``orientation`` is the clockwise rotation of the physical chart inside the ROI
    footprint. The footprint does not move; only the corner that receives the
    chart's canonical top-left changes, so patch IDs stay physically invariant.
    """
    if orientation not in CHART_ORIENTATIONS:
        raise ValueError("Invalid chart orientation (0, 90, 180 or 270)")
    points = np.asarray(corners, dtype=np.float64)
    if points.shape != (3, 2):
        raise ValueError("Invalid chart corners")
    origin, horizontal, vertical = points
    ring = (origin, horizontal, horizontal + vertical - origin, vertical)
    shift = orientation // 90
    return np.array([ring[shift], ring[(shift + 1) % 4], ring[(shift + 3) % 4]])


def oriented_aspect_ratio(aspect_ratio: float | None, orientation: int = 0) -> float | None:
    """Width/height of the ROI footprint in the image for a rotated chart."""
    if aspect_ratio is None or orientation % 180 == 0:
        return aspect_ratio
    return 1.0 / aspect_ratio


def footprint_needs_transpose(
    width: float, height: float, aspect_ratio: float | None, orientation: int
) -> bool:
    """True when swapping width and height fits the oriented chart better."""
    expected = oriented_aspect_ratio(aspect_ratio, orientation)
    if expected is None or width <= 0 or height <= 0:
        return False
    current = width / height
    return abs(math.log(current * expected)) < abs(math.log(current / expected))


def transpose_corners(corners: tuple) -> np.ndarray:
    """Swap the side lengths of a (origin, horizontal, vertical) ROI about its centre."""
    origin, horizontal, vertical = np.asarray(corners, dtype=np.float64)
    u, v = horizontal - origin, vertical - origin
    width, height = np.linalg.norm(u), np.linalg.norm(v)
    if width <= 0 or height <= 0:
        raise ValueError("Degenerate ROI")
    new_u, new_v = u * (height / width), v * (width / height)
    start = origin + (u + v) / 2 - (new_u + new_v) / 2
    return np.array([start, start + new_u, start + new_v])


def rectangular_grid_regions(
    pattern: dict, bounds: tuple[float, float, float, float], image_shape: tuple[int, int]
) -> tuple[PatchRegion, ...]:
    """Rasterize whole superpixel cells inside each axis-aligned sampling rectangle.

    Cell coordinates have integer boundaries. Rounding inward avoids partial CFA
    cells and ensures exact shared support across preview and RAW. A rotated or
    perspective chart requires a separate validated transform.
    """
    if pattern.get("kind") != "rectangular_grid":
        raise ValueError("This pattern needs a geometry not implemented yet")
    columns, rows, inset = pattern.get("columns"), pattern.get("rows"), pattern.get("inset")
    if (
        type(columns) is not int
        or type(rows) is not int
        or columns < 1
        or rows < 1
        or columns * rows > 10000
    ):
        raise ValueError("Invalid grid dimensions")
    if not isinstance(inset, (float, int)) or not 0 <= inset < 0.5:
        raise ValueError("Invalid patch margin")
    if len(bounds) != 4 or not all(math.isfinite(x) for x in bounds):
        raise ValueError("Invalid ROI")
    x0, y0, x1, y1 = bounds
    height, width = image_shape
    if x0 < 0 or y0 < 0 or x1 > width or y1 > height or x0 >= x1 or y0 >= y1:
        raise ValueError("The ROI must be inside the preview")
    dx, dy = (x1 - x0) / columns, (y1 - y0) / rows
    result = []
    for row in range(rows):
        for col in range(columns):
            left = math.ceil(x0 + (col + inset) * dx)
            right = math.floor(x0 + (col + 1 - inset) * dx)
            top = math.ceil(y0 + (row + inset) * dy)
            bottom = math.floor(y0 + (row + 1 - inset) * dy)
            if left >= right or top >= bottom:
                raise ValueError("The ROI is too small for all the patches")
            region = Region(left, top, right, bottom)
            result.append(
                PatchRegion(f"{row * columns + col + 1:03d}", region, region.raw_support())
            )
    return tuple(result)


def _samples(pattern: dict) -> list[tuple[str, float, float, float, float]]:
    kind = pattern.get("kind")
    if kind == "composite":
        groups = pattern.get("groups")
        if not isinstance(groups, list) or not groups:
            raise ValueError("Invalid chart groups")
        return [sample for group in groups for sample in _samples(group)]
    if kind == "explicit":
        out = []
        for sample in pattern.get("samples", []):
            if sample.get("shape") != "rect":
                raise ValueError("Only rectangular samples are supported")
            out.append(
                (
                    sample["id"],
                    sample["center_x"],
                    sample["center_y"],
                    sample["width"],
                    sample["height"],
                )
            )
        return out
    if kind not in {"rectangular_grid", "affine_grid"}:
        raise ValueError("Chart pattern not implemented")
    cols, rows = pattern.get("columns"), pattern.get("rows")
    if (
        type(cols) is not int
        or type(rows) is not int
        or cols <= 0
        or rows <= 0
        or cols * rows > 10000
    ):
        raise ValueError("Invalid grid")
    if kind == "rectangular_grid":
        inset = pattern.get("inset", 0)
        if not isinstance(inset, (float, int)) or not 0 <= inset < 0.5:
            raise ValueError("Invalid margin")
        xs, ys = [(i + 0.5) / cols for i in range(cols)], [(i + 0.5) / rows for i in range(rows)]
        w, h = (1 - 2 * inset) / cols, (1 - 2 * inset) / rows
    else:
        xs, ys = pattern.get("x_centers"), pattern.get("y_centers")
        w, h = pattern.get("width"), pattern.get("height")
        if (
            not isinstance(xs, list)
            or not isinstance(ys, list)
            or len(xs) != cols
            or len(ys) != rows
        ):
            raise ValueError("Invalid grid centres")
    omitted = {tuple(p) for p in pattern.get("omitted", [])}
    prefix = pattern.get("id_prefix")
    return [
        (
            f"{prefix}-{r * cols + c + 1:03d}" if prefix else f"{r * cols + c + 1:03d}",
            xs[c],
            ys[r],
            w,
            h,
        )
        for r in range(rows)
        for c in range(cols)
        if (r, c) not in omitted
    ]


def rotated_chart_regions(
    pattern: dict,
    corners: tuple,
    image_shape: tuple[int, int],
    *,
    sampling_fraction: float = 0.60,
    orientation: int = 0,
) -> tuple[PatchRegion, ...]:
    """Project rectangular patches into preview and select complete CFA cells.

    Corners describe the origin, horizontal and vertical ends of the ROI.
    Each superpixel cell is selected only when all four corners lie in the
    inner sampling polygon. The returned raw mask repeats each selected cell
    2x2. The sampling fraction scales each side, not the polygon area.
    """
    points = np.asarray(corners, dtype=np.float64)
    if not math.isfinite(sampling_fraction) or not 0 < sampling_fraction <= 1:
        raise ValueError("Invalid sampling fraction")
    if points.shape != (3, 2) or not np.isfinite(points).all():
        raise ValueError("Invalid chart corners")
    points = orient_corners(points, orientation)
    origin = points[0]
    matrix = np.column_stack((points[1] - origin, points[2] - origin))
    if abs(np.linalg.det(matrix)) < 1e-8:
        raise ValueError("Degenerate ROI")
    height, width = image_shape
    chart_corners = np.array([origin, points[1], points[2], points[1] + points[2] - origin])
    if (
        np.any(chart_corners < 0)
        or np.any(chart_corners[:, 0] > width)
        or np.any(chart_corners[:, 1] > height)
    ):
        raise ValueError("The chart must be completely inside the preview")
    samples = _samples(pattern)
    if not samples or len(samples) > 10000 or len({s[0] for s in samples}) != len(samples):
        raise ValueError("Missing samples or duplicate IDs")
    inverse = np.linalg.inv(matrix)
    margin = 0.5 * np.abs(inverse).sum(axis=1)
    patches = []
    total_cells = 0
    for ident, cx, cy, pw, ph in samples:
        v = np.asarray([cx, cy, pw, ph], dtype=np.float64)
        if (
            not isinstance(ident, str)
            or not ident
            or not np.isfinite(v).all()
            or pw <= 0
            or ph <= 0
        ):
            raise ValueError("Invalid sample")
        lo = np.array([cx - pw / 2, cy - ph / 2])
        hi = np.array([cx + pw / 2, cy + ph / 2])
        if (np.asarray([cx, cy]) < 0).any() or (np.asarray([cx, cy]) > 1).any():
            raise ValueError("Sample centre outside the chart")
        lo = np.maximum(lo, 0.0)
        hi = np.minimum(hi, 1.0)
        poly = np.array([lo, [hi[0], lo[1]], hi, [lo[0], hi[1]]]) @ matrix.T + origin
        center = (lo + hi) / 2
        sample_lo = center + (lo - center) * sampling_fraction
        sample_hi = center + (hi - center) * sampling_fraction
        sample_poly = (
            np.array(
                [sample_lo, [sample_hi[0], sample_lo[1]], sample_hi, [sample_lo[0], sample_hi[1]]]
            )
            @ matrix.T
            + origin
        )
        x0, y0 = np.floor(sample_poly.min(axis=0)).astype(int)
        x1, y1 = np.ceil(sample_poly.max(axis=0)).astype(int)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(width, x1), min(height, y1)
        if x1 <= x0 or y1 <= y0:
            raise ValueError("Patch without area")
        total_cells += int((x1 - x0) * (y1 - y0))
        if total_cells > 24_000_000:
            raise ValueError("The ROI exceeds the sampling memory budget")
        yy, xx = np.mgrid[y0:y1, x0:x1]
        uv = np.stack((xx + 0.5 - origin[0], yy + 0.5 - origin[1]), axis=-1) @ inverse.T
        selected = ((uv >= sample_lo + margin - 1e-12) & (uv <= sample_hi - margin + 1e-12)).all(
            axis=-1
        )
        if not selected.any():
            raise ValueError("The ROI is too small for all the patches")
        region = Region(int(x0), int(y0), int(x1), int(y1))
        patches.append(
            PatchRegion(
                ident,
                region,
                region.raw_support(),
                tuple(map(tuple, poly)),
                np.repeat(np.repeat(selected, 2, axis=0), 2, axis=1),
                tuple(map(tuple, sample_poly)),
            )
        )
    return tuple(patches)


def fit_detected_orientation(
    image: np.ndarray,
    quad: np.ndarray,
    pattern: dict[str, object],
    neutral_ids: tuple[str, ...],
    aspect_ratio: float | None,
    current: int,
) -> int:
    """Chart orientation for a detected quad (TL, TR, BR, BL as seen on screen).

    ``current`` is kept when the quad has the shape it expects. A chart lying sideways
    gets the quarter turn whose neutral patches share one chromaticity, which does not
    depend on white balance.
    """
    points = np.asarray(quad, dtype=np.float64)[[0, 1, 3]]
    width, height = (float(np.linalg.norm(points[i] - points[0])) for i in (1, 2))
    if not footprint_needs_transpose(width, height, aspect_ratio, current):
        return current

    def spread(orientation: int) -> float:
        regions = rotated_chart_regions(
            pattern, tuple(points), (image.shape[0], image.shape[1]), orientation=orientation
        )
        means = [
            image[r.preview.y0 : r.preview.y1, r.preview.x0 : r.preview.x1]
            .reshape(-1, 3)
            .mean(axis=0)
            for r in regions
            if r.patch_id in neutral_ids
        ]
        if not means:
            return 0.0
        chroma = np.array(means) / np.maximum(np.sum(means, axis=1, keepdims=True), 1e-9)
        return float(chroma.std(axis=0).sum())

    return min(((current + 90) % 360, (current + 270) % 360), key=spread)
