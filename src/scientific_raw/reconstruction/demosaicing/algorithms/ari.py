"""ARI (Adaptive Residual Interpolation) Bayer demosaicing (H08.3)."""

# The array module (NumPy or CuPy) is chosen at run time, so its results are untyped.
# mypy: disable-error-code="no-any-return"

from __future__ import annotations

import numpy as np

from scientific_raw.execution.backend import array_modules
from scientific_raw.reconstruction.demosaicing.algorithms._common import (
    box_sum,
    plane_masks,
    reconstruct_rb_via_residual,
    sparse_guided_filter,
    validate_2d_cfa,
)
from scientific_raw.reconstruction.demosaicing.algorithms.mlri import (
    _directional_rb_guide_ha,
    _interpolate_1d_sparse,
)


def _local_residual_energy(
    est_h: np.ndarray, est_v: np.ndarray, cfa: np.ndarray, rb_mask: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Compute directional 2nd-order color-difference smoothness energy for adaptive fusion."""
    xp, _ = array_modules(cfa)
    diff_h = xp.where(rb_mask, cfa - est_h, est_h - cfa)
    diff_v = xp.where(rb_mask, cfa - est_v, est_v - cfa)

    ph = xp.pad(diff_h, 2, mode="reflect")
    pv = xp.pad(diff_v, 2, mode="reflect")
    lap_h = xp.abs(2.0 * ph[2:-2, 2:-2] - ph[2:-2, :-4] - ph[2:-2, 4:])
    lap_v = xp.abs(2.0 * pv[2:-2, 2:-2] - pv[:-4, 2:-2] - pv[4:, 2:-2])
    return box_sum(lap_h * lap_h, 2, 2) + 1e-12, box_sum(lap_v * lap_v, 2, 2) + 1e-12


def demosaic_ari(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    iterations: int = 2,
    regularization: float = 1e-10,
    dtype: str = "float64",
) -> np.ndarray:
    """Adaptive Residual Interpolation (Monno et al. 2017 / Jin et al. 2021).

    Adaptively blends RI and MLRI estimates across multi-scale radii for Green
    before reconstructing R and B via MLRI residual interpolation.
    """
    xp, _ = array_modules(cfa)
    arr = validate_2d_cfa(cfa, "ARI")
    masks = plane_masks(xp, arr.shape, visible_pattern)
    mask_r = masks["R"]
    mask_b = masks["B"]
    mask_g = masks["G1"] | masks["G2"]
    rb_mask = mask_r | mask_b

    rb_guide_h, rb_guide_v = _directional_rb_guide_ha(arr, mask_g)
    g_candidates: list[np.ndarray] = []
    weights_candidates: list[np.ndarray] = []

    n_scales = max(1, int(iterations))
    for scale_idx in range(1, n_scales + 1):
        rad = scale_idx + 1
        for use_lap in (False, True):  # Blend RI (False) and MLRI (True)
            tent_h = sparse_guided_filter(
                rb_guide_h,
                arr,
                mask_g,
                radius_y=0,
                radius_x=rad,
                eps=regularization,
                use_laplacian=use_lap,
            )
            tent_v = sparse_guided_filter(
                rb_guide_v,
                arr,
                mask_g,
                radius_y=rad,
                radius_x=0,
                eps=regularization,
                use_laplacian=use_lap,
            )
            gh = tent_h + _interpolate_1d_sparse(
                xp.where(mask_g, arr - tent_h, 0.0), mask_g, axis=1
            )
            gv = tent_v + _interpolate_1d_sparse(
                xp.where(mask_g, arr - tent_v, 0.0), mask_g, axis=0
            )
            gh[mask_g] = arr[mask_g]
            gv[mask_g] = arr[mask_g]

            eh, ev = _local_residual_energy(gh, gv, arr, rb_mask)
            wh = 1.0 / eh
            wv = 1.0 / ev
            g_fused = (wh * gh + wv * gv) / (wh + wv)
            g_candidates.append(g_fused)
            weights_candidates.append(wh + wv)

    w_sum = xp.sum(xp.stack(weights_candidates), axis=0)
    g_ch = (
        xp.sum(
            xp.stack([w * g for w, g in zip(weights_candidates, g_candidates, strict=True)]),
            axis=0,
        )
        / w_sum
    )
    g_ch[mask_g] = arr[mask_g]

    r_ch, b_ch = reconstruct_rb_via_residual(
        arr,
        g_ch,
        mask_r,
        mask_b,
        radius_y=n_scales + 1,
        radius_x=n_scales + 1,
        eps=regularization,
        use_laplacian=True,
    )

    rgb = xp.stack((r_ch, g_ch, b_ch), axis=-1)
    if dtype == "float32":
        return rgb.astype(xp.float32)
    return rgb
