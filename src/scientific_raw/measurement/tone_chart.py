"""Experimental tonal curve candidate from float64 CFA patches and reference Y."""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.color import (
    apply_profile_hue_sat_map,
    compute_camera_to_xyz_d50_matrix,
    evaluate_camera_rgb_to_xyz_d50,
)
from scientific_raw.measurement.plot_data import reference_lab_to_xyz
from scientific_raw.measurement.radiometric_samples import normalized_patch
from scientific_raw.measurement.tonal import ExposureDiagnostic, fit_perceptual_exposure
from scientific_raw.measurement.tone_curve import ToneCurve, build_tone_candidate


def estimate_chart_tone(
    cfa: np.ndarray,
    pattern: tuple[tuple[str, str], tuple[str, str]],
    patches: tuple[Any, ...],
    neutral_sequence: tuple[str, ...],
    reference: Any,
    profile: Any,
    neutral: tuple[float, float, float] | np.ndarray,
    black: dict[str, float],
    white: dict[str, float],
    *,
    already_linear: bool,
    invalid_mask: np.ndarray | None = None,
    saturated_mask: np.ndarray | None = None,
    min_curve_levels: int = 6,
) -> tuple[
    ExposureDiagnostic,
    ToneCurve | None,
    list[dict[str, Any]],
    tuple[str, ...],
    dict[str, str],
    str | None,
]:
    """Compute float64 CFA-to-XYZ_D50 exposure fit and monotone curve candidate.

    Saturated or invalid patches are rejected individually rather than failing
    the whole sequence when enough clean levels remain.
    """
    by_id = {p.patch_id: p for p in patches}
    rgbs: list[np.ndarray] = []
    ref_ys: list[float] = []
    used: list[str] = []
    rejected: dict[str, str] = {}

    white_xyz = np.asarray(reference.white_xyz, dtype=np.float64)
    if white_xyz.shape != (3,) or not np.isfinite(white_xyz).all() or white_xyz[1] <= 0:
        raise ValueError("Invalid reference white")

    sat_mask = None
    if saturated_mask is not None:
        sat_mask = np.asarray(saturated_mask, dtype=bool)
        if sat_mask.shape != np.asarray(cfa).shape:
            raise ValueError("Incompatible saturation mask")

    for ident in neutral_sequence:
        patch = by_id.get(ident)
        ref_lab = reference.labs.get(ident) if reference is not None else None
        if patch is None or ref_lab is None:
            rejected[ident] = "Missing ROI or reference"
            continue
        if sat_mask is not None:
            selected = sat_mask[patch.raw.y0 : patch.raw.y1, patch.raw.x0 : patch.raw.x1]
            if np.any(selected & patch.raw_selection):
                rejected[ident] = "Saturation mask present"
                continue
        try:
            sample = normalized_patch(
                cfa,
                pattern,
                patch.raw,
                patch.raw_selection,
                black,
                white,
                already_linear=already_linear,
                invalid_mask=invalid_mask,
            )
        except ValueError as exc:
            rejected[ident] = str(exc)
            continue
        ref_y = float(reference_lab_to_xyz(ref_lab, white_xyz)[1] / white_xyz[1])
        if not np.isfinite(ref_y) or ref_y < 0.0:
            rejected[ident] = "Invalid reference luminance"
            continue
        rgbs.append(sample["camera_rgb"])
        ref_ys.append(ref_y)
        used.append(ident)

    if len(used) < 2:
        raise ValueError("Fewer than two valid neutral patches; check saturation and references")

    matrix = compute_camera_to_xyz_d50_matrix(profile, camera_neutral=neutral, mode="colorimetric")
    xyz = evaluate_camera_rgb_to_xyz_d50(
        np.asarray(rgbs, dtype=np.float64), matrix, dtype="float64"
    )
    xyz = apply_profile_hue_sat_map(xyz, profile, camera_neutral=neutral)
    measured_ys = xyz[:, 1] / float(white_xyz[1])

    points = [
        {"id": ident, "reference_y": ref_y, "measured_y": float(meas_y)}
        for ident, ref_y, meas_y in zip(used, ref_ys, measured_ys, strict=True)
    ]
    points.sort(key=lambda point: point["reference_y"])

    meas_arr = np.array([p["measured_y"] for p in points], dtype=np.float64)
    ref_arr = np.array([p["reference_y"] for p in points], dtype=np.float64)
    fit = fit_perceptual_exposure(meas_arr, ref_arr)

    curve: ToneCurve | None = None
    curve_error: str | None = None
    if len(points) < min_curve_levels:
        curve_error = f"at least {min_curve_levels} valid levels are needed"
    else:
        try:
            curve = build_tone_candidate(meas_arr, ref_arr)
        except ValueError as exc:
            curve_error = str(exc)

    return fit, curve, points, tuple(used), rejected, curve_error
