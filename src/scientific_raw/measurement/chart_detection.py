"""Automatic ColorChecker Classic detection using ``colour-checker-detection``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

Point2DTuple = tuple[float, float]
Quad2D = tuple[Point2DTuple, Point2DTuple, Point2DTuple, Point2DTuple]


@dataclass(frozen=True, slots=True)
class DetectedChartCandidate:
    """One candidate ColorChecker detection in preview pixel coordinates ``(TL, TR, BR, BL)``."""

    chart_id: str
    corners: Quad2D
    method: str
    diagnostics: dict[str, Any]


def _order_quad_clockwise(pts: NDArray[np.float64]) -> NDArray[np.float64]:
    """Order four 2D points clockwise starting at top-left: ``(TL, TR, BR, BL)``."""
    sums = pts.sum(axis=1)
    diffs = np.diff(pts, axis=1).reshape(-1)
    tl = pts[int(np.argmin(sums))]
    br = pts[int(np.argmax(sums))]
    tr = pts[int(np.argmin(diffs))]
    bl = pts[int(np.argmax(diffs))]
    return np.vstack((tl, tr, br, bl)).astype(np.float64)


def _homography_unit_to_quad(dst: NDArray[np.float64]) -> NDArray[np.float64]:
    """Solve exact float64 3x3 homography from ``[0, 1]^2`` corners to ``dst`` ``(4, 2)``."""
    src = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float64)
    a_rows: list[list[float]] = []
    b_vals: list[float] = []
    for (u, v), (x, y) in zip(src, dst, strict=True):
        a_rows.append([u, v, 1.0, 0.0, 0.0, 0.0, -x * u, -x * v])
        b_vals.append(float(x))
        a_rows.append([0.0, 0.0, 0.0, u, v, 1.0, -y * u, -y * v])
        b_vals.append(float(y))
    a_mat = np.asarray(a_rows, dtype=np.float64)
    b_vec = np.asarray(b_vals, dtype=np.float64)
    try:
        params = np.linalg.solve(a_mat, b_vec)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Cuadrilátero detectado degenerado") from exc
    h_mat = np.array(
        [
            [params[0], params[1], params[2]],
            [params[3], params[4], params[5]],
            [params[6], params[7], 1.0],
        ],
        dtype=np.float64,
    )
    if not np.isfinite(h_mat).all() or abs(float(np.linalg.det(h_mat))) <= 1e-12:
        raise ValueError("Homografía degenerada")
    return h_mat


def _transform_points(
    points: NDArray[np.float64],
    homography: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Apply a 3x3 projective homography to ``(N, 2)`` points."""
    ones = np.ones((points.shape[0], 1), dtype=np.float64)
    hom = np.hstack((points, ones)) @ homography.T
    w = hom[:, 2:3]
    if np.any(np.abs(w) <= 1e-12):
        raise ValueError("Proyección homográfica singular")
    return np.asarray(hom[:, :2] / w, dtype=np.float64)


def detect_colour_checker_classic(
    image: NDArray[Any],
    *,
    chart_id: str = "classic",
    working_width: int = 1440,
) -> list[DetectedChartCandidate]:
    """Detect ColorChecker Classic 24 quadrilaterals in an RGB preview image."""
    try:
        import colour_checker_detection  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "colour-checker-detection no está disponible en el entorno actual."
        ) from exc

    if chart_id != "classic":
        raise ValueError("La detección automática requiere ColorChecker Classic.")

    rgb_float = np.asarray(image, dtype=np.float64)
    if rgb_float.ndim != 3 or rgb_float.shape[2] != 3:
        raise ValueError("La detección automática requiere una imagen RGB de preview.")
    height, width = rgb_float.shape[:2]
    if rgb_float.max(initial=0.0) > 1.0:
        rgb_float = rgb_float / 255.0

    # Colour 0.2.3 reformats portrait images clockwise and resizes the
    # long side to working_width before returning its quadrilaterals.
    results = colour_checker_detection.detect_colour_checkers_segmentation(
        rgb_float, additional_data=True, working_width=working_width
    )
    candidates: list[DetectedChartCandidate] = []
    long_side = max(width, height)
    short_side = min(width, height)
    working_height = int(short_side * working_width / long_side)
    if working_height <= 0:
        return candidates

    for item in results:
        quad = getattr(item, "quadrilateral", None)
        if quad is None or len(quad) != 4:
            continue
        pts = np.asarray(quad, dtype=np.float64).reshape(4, 2)
        pts[:, 0] *= long_side / working_width
        pts[:, 1] *= short_side / working_height
        if width < height:
            x = pts[:, 1].copy()
            pts[:, 1] = height - 1 - pts[:, 0]
            pts[:, 0] = x
        if (
            not np.isfinite(pts).all()
            or np.any(pts < 0)
            or np.any(pts[:, 0] >= width)
            or np.any(pts[:, 1] >= height)
        ):
            continue

        ordered = _order_quad_clockwise(pts)
        # colour-checker-detection's segmenter returns a slightly dilated
        # bounding quad around the 24 swatches. A small inward inset aligns the
        # ROI with the Classic 6x4 grid / corner fiducial marks rather than the
        # outer corners of the corner patches.
        horizontal = (
            float(np.linalg.norm(ordered[0] - ordered[1]))
            + float(np.linalg.norm(ordered[2] - ordered[3]))
        ) / 2.0
        vertical = (
            float(np.linalg.norm(ordered[1] - ordered[2]))
            + float(np.linalg.norm(ordered[3] - ordered[0]))
        ) / 2.0
        inset_x, inset_y = (0.008, 0.012) if horizontal >= vertical else (0.012, 0.008)
        inset_quad = np.array(
            [
                [inset_x, inset_y],
                [1.0 - inset_x, inset_y],
                [1.0 - inset_x, 1.0 - inset_y],
                [inset_x, 1.0 - inset_y],
            ],
            dtype=np.float64,
        )
        try:
            homography = _homography_unit_to_quad(ordered)
            adjusted = _transform_points(inset_quad, homography)
        except ValueError:
            continue

        corners: Quad2D = (
            (float(adjusted[0, 0]), float(adjusted[0, 1])),
            (float(adjusted[1, 0]), float(adjusted[1, 1])),
            (float(adjusted[2, 0]), float(adjusted[2, 1])),
            (float(adjusted[3, 0]), float(adjusted[3, 1])),
        )
        candidates.append(
            DetectedChartCandidate(
                chart_id=chart_id,
                corners=corners,
                method="colour_checker_detection",
                diagnostics={
                    "backend": "colour_checker_detection",
                    "inset_x": inset_x,
                    "inset_y": inset_y,
                },
            )
        )
    return candidates
