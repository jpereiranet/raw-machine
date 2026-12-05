"""Experimental WB candidate from CFA patches and reference chromaticities."""
from __future__ import annotations

import numpy as np

from scientific_raw.measurement.radiometric_samples import normalized_patch
from scientific_raw.measurement.white_balance import fit_profile_neutral


def estimate_chart_wb(cfa, pattern, patches, neutral_sequence, reference, profile, initial_neutral,
                      black, white, *, already_linear, lower_ratios, upper_ratios, invalid_mask=None,
                      saturated_mask=None):
    by_id = {p.patch_id: p for p in patches}
    rgb, refs, used, rejected = [], [], [], {}
    for ident in neutral_sequence:
        patch = by_id.get(ident)
        if patch is None or ident not in reference.labs:
            rejected[ident] = "ROI o referencia ausente"
            continue
        if saturated_mask is not None:
            mask = np.asarray(saturated_mask, dtype=bool)
            if mask.shape != np.asarray(cfa).shape:
                raise ValueError("Máscara de saturación incompatible")
            selected = mask[patch.raw.y0:patch.raw.y1, patch.raw.x0:patch.raw.x1]
            if np.any(selected & patch.raw_selection):
                rejected[ident] = "Máscara de saturación presente"
                continue
        try:
            sample = normalized_patch(cfa, pattern, patch.raw, patch.raw_selection, black, white,
                                      already_linear=already_linear, invalid_mask=invalid_mask)
        except ValueError as exc:
            rejected[ident] = str(exc)
            continue
        rgb.append(sample["camera_rgb"])
        refs.append(reference.labs[ident][1:])
        used.append(ident)
    if len(used) < 2:
        raise ValueError("Menos de dos parches neutrales válidos; revise saturación y referencias")
    result = fit_profile_neutral(np.asarray(rgb), np.asarray(refs), np.ones(len(used)), initial_neutral,
                                 profile, reference.white_xyz, lower_ratios=lower_ratios,
                                 upper_ratios=upper_ratios)
    return result, tuple(used), rejected
