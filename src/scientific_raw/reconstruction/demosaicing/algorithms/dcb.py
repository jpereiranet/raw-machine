"""DCB (Directional Color Blending) float64 Bayer demosaicing (H08.4)."""

# The array module (NumPy or CuPy) is chosen at run time, so its results are untyped.
# mypy: disable-error-code="no-any-return"

from __future__ import annotations

import numpy as np

from scientific_raw.execution.backend import array_modules
from scientific_raw.reconstruction.demosaicing.algorithms._common import (
    plane_masks,
    validate_2d_cfa,
)


def _safe_inv_weight(grad: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    return 1.0 / (grad * grad + eps)


def demosaic_dcb(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    iterations: int = 1,
    dtype: str = "float64",
) -> np.ndarray:
    """Float64 Directional Color Blending (DCB) without integer arithmetic or clipping.

    Uses 4-direction axial weights for Green, diagonal color-difference blending
    for R/B at opposite corners, and iterative color-difference refinement.
    """
    xp, _ = array_modules(cfa)
    arr = validate_2d_cfa(cfa, "DCB")
    masks = plane_masks(xp, arr.shape, visible_pattern)
    mask_r = masks["R"]
    mask_b = masks["B"]
    mask_g = masks["G1"] | masks["G2"]
    rb_mask = mask_r | mask_b

    p = xp.pad(arr, 2, mode="reflect")
    c = p[2:-2, 2:-2]
    n1 = p[1:-3, 2:-2]
    s1 = p[3:-1, 2:-2]
    w1 = p[2:-2, 1:-3]
    e1 = p[2:-2, 3:-1]
    n2 = p[0:-4, 2:-2]
    s2 = p[4:, 2:-2]
    w2 = p[2:-2, 0:-4]
    e2 = p[2:-2, 4:]

    # Step 1: 4-direction inverse-gradient weighted Green estimation at R/B
    wn = _safe_inv_weight(xp.abs(n1 - s1) + xp.abs(c - n2))
    ws = _safe_inv_weight(xp.abs(n1 - s1) + xp.abs(c - s2))
    ww = _safe_inv_weight(xp.abs(w1 - e1) + xp.abs(c - w2))
    we = _safe_inv_weight(xp.abs(w1 - e1) + xp.abs(c - e2))

    gn = n1 + 0.5 * (c - n2)
    gs = s1 + 0.5 * (c - s2)
    gw = w1 + 0.5 * (c - w2)
    ge = e1 + 0.5 * (c - e2)

    g_ch = xp.where(
        rb_mask,
        (wn * gn + ws * gs + ww * gw + we * ge) / (wn + ws + ww + we),
        arr,
    )
    g_ch[mask_g] = arr[mask_g]

    # Step 2: Diagonal & axial color-difference reconstruction of R and B
    def _reconstruct_rb(g_plane: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        diff_r = xp.where(mask_r, arr - g_plane, 0.0)
        diff_b = xp.where(mask_b, arr - g_plane, 0.0)

        # Diagonal R at B and B at R weighted by diagonal gradients
        pdr = xp.pad(diff_r, 1, mode="reflect")
        pdb = xp.pad(diff_b, 1, mode="reflect")
        pa = xp.pad(arr, 1, mode="reflect")

        wd1 = _safe_inv_weight(xp.abs(pa[:-2, :-2] - pa[2:, 2:]))
        wd2 = _safe_inv_weight(xp.abs(pa[:-2, 2:] - pa[2:, :-2]))
        wd3 = _safe_inv_weight(xp.abs(pa[2:, :-2] - pa[:-2, 2:]))
        wd4 = _safe_inv_weight(xp.abs(pa[2:, 2:] - pa[:-2, :-2]))
        wdiag_sum = wd1 + wd2 + wd3 + wd4

        dr_at_b = (
            wd1 * pdr[:-2, :-2] + wd2 * pdr[:-2, 2:] + wd3 * pdr[2:, :-2] + wd4 * pdr[2:, 2:]
        ) / wdiag_sum
        db_at_r = (
            wd1 * pdb[:-2, :-2] + wd2 * pdb[:-2, 2:] + wd3 * pdb[2:, :-2] + wd4 * pdb[2:, 2:]
        ) / wdiag_sum

        dr_rb = xp.where(mask_b, dr_at_b, diff_r)
        db_rb = xp.where(mask_r, db_at_r, diff_b)

        # Axial R/B at G weighted by full-G + color-difference gradients
        pdr_rb = xp.pad(dr_rb, 1, mode="reflect")
        pdb_rb = xp.pad(db_rb, 1, mode="reflect")
        pg = xp.pad(g_plane, 1, mode="reflect")
        wg_n = _safe_inv_weight(xp.abs(pg[:-2, 1:-1] - pg[2:, 1:-1]))
        wg_s = wg_n
        wg_w = _safe_inv_weight(xp.abs(pg[1:-1, :-2] - pg[1:-1, 2:]))
        wg_e = wg_w
        w_ax = wg_n + wg_s + wg_w + wg_e

        dr_at_g = (
            wg_n * pdr_rb[:-2, 1:-1]
            + wg_s * pdr_rb[2:, 1:-1]
            + wg_w * pdr_rb[1:-1, :-2]
            + wg_e * pdr_rb[1:-1, 2:]
        ) / w_ax
        db_at_g = (
            wg_n * pdb_rb[:-2, 1:-1]
            + wg_s * pdb_rb[2:, 1:-1]
            + wg_w * pdb_rb[1:-1, :-2]
            + wg_e * pdb_rb[1:-1, 2:]
        ) / w_ax

        r_out = g_plane + xp.where(mask_g, dr_at_g, dr_rb)
        b_out = g_plane + xp.where(mask_g, db_at_g, db_rb)
        r_out[mask_r] = arr[mask_r]
        b_out[mask_b] = arr[mask_b]
        return r_out, b_out

    r_ch, b_ch = _reconstruct_rb(g_ch)

    # Step 3: Optional directional color-blending refinement on G and R/B
    for _ in range(max(0, int(iterations))):
        pr = xp.pad(r_ch - g_ch, 1, mode="reflect")
        pb = xp.pad(b_ch - g_ch, 1, mode="reflect")
        pg = xp.pad(g_ch, 1, mode="reflect")

        gn_ref = pg[:-2, 1:-1] - pg[1:-1, 1:-1]
        gs_ref = pg[2:, 1:-1] - pg[1:-1, 1:-1]
        gw_ref = pg[1:-1, :-2] - pg[1:-1, 1:-1]
        ge_ref = pg[1:-1, 2:] - pg[1:-1, 1:-1]

        w_n = _safe_inv_weight(xp.abs(gn_ref) + xp.abs(pr[:-2, 1:-1] - pr[1:-1, 1:-1]))
        w_s = _safe_inv_weight(xp.abs(gs_ref) + xp.abs(pr[2:, 1:-1] - pr[1:-1, 1:-1]))
        w_w = _safe_inv_weight(xp.abs(gw_ref) + xp.abs(pb[1:-1, :-2] - pb[1:-1, 1:-1]))
        w_e = _safe_inv_weight(xp.abs(ge_ref) + xp.abs(pb[1:-1, 2:] - pb[1:-1, 1:-1]))

        corr = (
            w_n * pg[:-2, 1:-1] + w_s * pg[2:, 1:-1] + w_w * pg[1:-1, :-2] + w_e * pg[1:-1, 2:]
        ) / (w_n + w_s + w_w + w_e)
        g_ch = xp.where(rb_mask, 0.5 * (g_ch + corr), arr)
        g_ch[mask_g] = arr[mask_g]
        r_ch, b_ch = _reconstruct_rb(g_ch)

    rgb = xp.stack((r_ch, g_ch, b_ch), axis=-1)
    if dtype == "float32":
        return rgb.astype(xp.float32)
    return rgb
