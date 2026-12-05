"""Build chart data from explicitly associated provisional measurements."""
from __future__ import annotations

import numpy as np

from scientific_raw.color import xyz_d50_to_working_rgb
from scientific_raw.measurement.reference_color import LabReference


def reference_lab_to_xyz(lab: np.ndarray, white: np.ndarray) -> np.ndarray:
    lab = np.asarray(lab, dtype=np.float64)
    white = np.asarray(white, dtype=np.float64)
    fy = (lab[0] + 16) / 116
    f = np.array([fy + lab[1] / 500, fy, fy - lab[2] / 200])
    delta = 6 / 29
    return white * np.where(f > delta, f**3, 3 * delta**2 * (f - 4/29))


def graph_data(measurements: list[tuple[str, dict, dict]], reference: LabReference | None,
               neutral_sequence: tuple[str, ...]) -> tuple[list[dict], list[dict]]:
    """Return ΔE00 bars and neutral OECF points, without fabricating missing data."""
    if reference is None:
        return [], []
    bars = []
    by_id = {}
    for ident, _, color in measurements:
        by_id[ident] = color
        lab = reference.labs.get(ident)
        error = color.get("delta_e")
        if lab is None or error is None or not np.isfinite(error):
            continue
        xyz = reference_lab_to_xyz(lab, reference.white_xyz)
        rgb = xyz_d50_to_working_rgb(xyz, color_space="srgb", dtype="float64")
        # Clipping and encoding are for bar appearance only, never for measurement.
        rgb = np.clip(rgb, 0, 1)
        encoded = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb**(1/2.4) - 0.055)
        bars.append({"id": ident, "delta_e": float(error), "color": tuple(np.rint(encoded * 255).astype(int))})
    points = []
    for ident in neutral_sequence:
        lab = reference.labs.get(ident)
        measured = by_id.get(ident, {}).get("xyz_d50")
        if lab is None or measured is None:
            continue
        reference_y = float(reference_lab_to_xyz(lab, reference.white_xyz)[1] / reference.white_xyz[1])
        measured_y = float(np.asarray(measured)[1] / reference.white_xyz[1])
        if np.isfinite(reference_y) and np.isfinite(measured_y) and reference_y >= 0:
            points.append({"id": ident, "reference_y": reference_y, "measured_y": measured_y})
    points.sort(key=lambda point: point["reference_y"])
    return bars, points
