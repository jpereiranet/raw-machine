"""Experimental WB candidate from CFA patches and reference chromaticities."""

from __future__ import annotations

import numpy as np

from scientific_raw.color import (
    apply_profile_hue_sat_map,
    compute_camera_to_xyz_d50_matrix,
    evaluate_camera_rgb_to_xyz_d50,
)
from scientific_raw.measurement.plot_data import reference_lab_to_xyz
from scientific_raw.measurement.radiometric_samples import normalized_patch
from scientific_raw.measurement.reference_color import delta_e_for_xyz
from scientific_raw.measurement.white_balance import fit_profile_neutral


def estimate_chart_wb(
    cfa,
    pattern,
    patches,
    neutral_sequence,
    reference,
    profile,
    initial_neutral,
    black,
    white,
    *,
    already_linear,
    lower_ratios,
    upper_ratios,
    invalid_mask=None,
    saturated_mask=None,
    shadow_weight_floor: float = 0.1,
    loss: str = "soft_l1",
    f_scale: float = 1.0,
):
    """Estimate chart WB in float64 with luminance-tapered weights and robust soft_l1 loss."""
    by_id = {p.patch_id: p for p in patches}
    rgb, refs, weights, used, rejected = [], [], [], [], {}
    white_xyz = np.asarray(reference.white_xyz, dtype=np.float64)
    for ident in neutral_sequence:
        patch = by_id.get(ident)
        if patch is None or ident not in reference.labs:
            rejected[ident] = "Missing ROI or reference"
            continue
        if saturated_mask is not None:
            mask = np.asarray(saturated_mask, dtype=bool)
            if mask.shape != np.asarray(cfa).shape:
                raise ValueError("Incompatible saturation mask")
            selected = mask[patch.raw.y0 : patch.raw.y1, patch.raw.x0 : patch.raw.x1]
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
        ref_lab = reference.labs[ident]
        ref_y = float(reference_lab_to_xyz(ref_lab, white_xyz)[1] / white_xyz[1])
        weight = float(np.clip(ref_y / 0.18, shadow_weight_floor, 1.0))
        rgb.append(sample["camera_rgb"])
        refs.append(ref_lab[1:])
        weights.append(weight)
        used.append(ident)
    if len(used) < 2:
        raise ValueError("Fewer than two valid neutral patches; check saturation and references")
    result = fit_profile_neutral(
        np.asarray(rgb),
        np.asarray(refs),
        np.asarray(weights, dtype=np.float64),
        initial_neutral,
        profile,
        reference.white_xyz,
        lower_ratios=lower_ratios,
        upper_ratios=upper_ratios,
        loss=loss,
        f_scale=f_scale,
    )
    return result, tuple(used), rejected


def predict_wb_delta_e_impact(
    cfa: np.ndarray,
    pattern: tuple[tuple[str, str], tuple[str, str]],
    patches: tuple,
    reference: object,
    profile: object,
    initial_neutral: tuple[float, float, float] | np.ndarray,
    candidate_neutral: tuple[float, float, float] | np.ndarray,
    black: dict[str, float],
    white: dict[str, float],
    *,
    already_linear: bool,
    invalid_mask: np.ndarray | None = None,
    saturated_mask: np.ndarray | None = None,
) -> dict | None:
    """Predict global CIE ΔE00 change across all valid chart patches for a candidate neutral."""
    if reference is None:
        return None
    sat_mask = np.asarray(saturated_mask, dtype=bool) if saturated_mask is not None else None
    mat_before = compute_camera_to_xyz_d50_matrix(
        profile, camera_neutral=initial_neutral, mode="colorimetric"
    )
    mat_after = compute_camera_to_xyz_d50_matrix(
        profile, camera_neutral=candidate_neutral, mode="colorimetric"
    )
    de_before: list[float] = []
    de_after: list[float] = []
    for patch in patches:
        ident = patch.patch_id
        ref_lab = reference.labs.get(ident)
        if ref_lab is None:
            continue
        if sat_mask is not None and np.any(
            sat_mask[patch.raw.y0 : patch.raw.y1, patch.raw.x0 : patch.raw.x1] & patch.raw_selection
        ):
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
        except ValueError:
            continue
        cam_rgb = sample["camera_rgb"]
        xyz_b = evaluate_camera_rgb_to_xyz_d50(cam_rgb, mat_before, dtype="float64")
        xyz_a = evaluate_camera_rgb_to_xyz_d50(cam_rgb, mat_after, dtype="float64")
        xyz_b = apply_profile_hue_sat_map(xyz_b, profile, camera_neutral=initial_neutral)
        xyz_a = apply_profile_hue_sat_map(xyz_a, profile, camera_neutral=candidate_neutral)
        de_before.append(delta_e_for_xyz(xyz_b, ref_lab, reference.white_xyz))
        de_after.append(delta_e_for_xyz(xyz_a, ref_lab, reference.white_xyz))
    if not de_before:
        return None
    mean_b = float(np.mean(de_before))
    mean_a = float(np.mean(de_after))
    max_b = float(np.max(de_before))
    max_a = float(np.max(de_after))
    worsens_mean = bool(mean_a > mean_b + 1e-4)
    worsens_max = bool(max_a > max_b + 0.02 and (mean_b - mean_a) < 0.05)
    return {
        "count": len(de_before),
        "mean_before": mean_b,
        "max_before": max_b,
        "mean_after": mean_a,
        "max_after": max_a,
        "worsens_mean": worsens_mean,
        "worsens_max": worsens_max,
        "worsens_global": bool(worsens_mean or worsens_max),
    }
