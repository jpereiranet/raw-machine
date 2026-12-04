"""AHD (Hirakawa & Parks 2005) Adaptive Homogeneity-Directed demosaicing (H08.5)."""

from __future__ import annotations

import numpy as np
from scipy.ndimage import convolve

from scientific_raw.decoders.cfa import bayer_plane_masks
from scientific_raw.reconstruction.demosaicing.algorithms._common import (
    box_sum,
    directional_green_ha,
    validate_2d_cfa,
)

# Explicit auxiliary matrix for perceptual homogeneity evaluation ONLY (REC-002).
# Standard sRGB->XYZ D65 normalized to D65 white [0.95047, 1.0, 1.08883].
DEFAULT_AUXILIARY_RGB_TO_XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ],
    dtype=np.float64,
)
DEFAULT_AUXILIARY_WHITE_XYZ = np.array([0.95047, 1.0, 1.08883], dtype=np.float64)


def _signed_cbrt(x: np.ndarray) -> np.ndarray:
    """Safe monotonic Lab cube-root preserving finite behavior for negative/HDR values."""
    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0
    return np.where(x > eps, np.cbrt(x), (kappa * x + 16.0) / 116.0)


def _rgb_to_aux_lab(
    rgb: np.ndarray,
    rgb_to_xyz: np.ndarray,
    white_xyz: np.ndarray,
) -> np.ndarray:
    xyz = rgb @ rgb_to_xyz.T
    xyz_n = xyz / white_xyz[None, None, :]
    fx = _signed_cbrt(xyz_n[..., 0])
    fy = _signed_cbrt(xyz_n[..., 1])
    fz = _signed_cbrt(xyz_n[..., 2])
    l_star = 116.0 * fy - 16.0
    a_star = 500.0 * (fx - fy)
    b_star = 200.0 * (fy - fz)
    return np.stack((l_star, a_star, b_star), axis=-1)


def _interpolate_rb_from_green(
    arr: np.ndarray,
    g_ch: np.ndarray,
    mask_r: np.ndarray,
    mask_b: np.ndarray,
    mask_g: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    diff_r = np.where(mask_r, arr - g_ch, 0.0)
    diff_b = np.where(mask_b, arr - g_ch, 0.0)

    k_diag = np.array(
        [[0.25, 0.0, 0.25], [0.0, 0.0, 0.0], [0.25, 0.0, 0.25]],
        dtype=np.float64,
    )
    k_axial = np.array(
        [[0.0, 0.25, 0.0], [0.25, 0.0, 0.25], [0.0, 0.25, 0.0]],
        dtype=np.float64,
    )

    dr_rb = diff_r.copy()
    dr_rb[mask_b] = convolve(diff_r, k_diag, mode="mirror")[mask_b]
    db_rb = diff_b.copy()
    db_rb[mask_r] = convolve(diff_b, k_diag, mode="mirror")[mask_r]

    dr_g = convolve(dr_rb, k_axial, mode="mirror")
    db_g = convolve(db_rb, k_axial, mode="mirror")

    r_ch = g_ch + np.where(mask_g, dr_g, dr_rb)
    b_ch = g_ch + np.where(mask_g, db_g, db_rb)
    r_ch[mask_r] = arr[mask_r]
    b_ch[mask_b] = arr[mask_b]
    return r_ch, b_ch


def _homogeneity_map(lab: np.ndarray) -> np.ndarray:
    """Count neighboring pixels within adaptive luminance and chrominance ball."""
    p = np.pad(lab, ((1, 1), (1, 1), (0, 0)), mode="reflect")
    center = lab

    dl_list = []
    dc_list = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy == 0 and dx == 0:
                continue
            nbr = p[1 + dy : 1 + dy + lab.shape[0], 1 + dx : 1 + dx + lab.shape[1]]
            dl_list.append(np.abs(center[..., 0] - nbr[..., 0]))
            da = center[..., 1] - nbr[..., 1]
            db = center[..., 2] - nbr[..., 2]
            dc_list.append(np.sqrt(da * da + db * db))

    dl_stack = np.stack(dl_list, axis=0)
    dc_stack = np.stack(dc_list, axis=0)
    # Adaptive ball radii from local directional differences (Hirakawa & Parks 2005)
    eps_l = np.maximum(np.min(dl_stack, axis=0), 1e-6) * 2.0 + 0.5
    eps_c = np.maximum(np.min(dc_stack, axis=0), 1e-6) * 2.0 + 0.5

    hom = np.sum((dl_stack <= eps_l[None, ...]) & (dc_stack <= eps_c[None, ...]), axis=0)
    return box_sum(hom.astype(np.float64), 1, 1)


def demosaic_ahd(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    auxiliary_matrix: np.ndarray | None = None,
    auxiliary_white: np.ndarray | None = None,
    dtype: str = "float64",
) -> np.ndarray:
    """Adaptive Homogeneity-Directed demosaicing (Hirakawa & Parks 2005).

    The auxiliary Lab transformation is used strictly for directional homogeneity
    selection and never modifies the output LINEAR_CAMERA_RGB values (REC-002).
    """
    arr = validate_2d_cfa(cfa, "AHD")
    masks = bayer_plane_masks(arr.shape, visible_pattern)
    mask_r = masks["R"]
    mask_b = masks["B"]
    mask_g = masks["G1"] | masks["G2"]

    g_h, g_v = directional_green_ha(arr, mask_r | mask_b)
    r_h, b_h = _interpolate_rb_from_green(arr, g_h, mask_r, mask_b, mask_g)
    r_v, b_v = _interpolate_rb_from_green(arr, g_v, mask_r, mask_b, mask_g)

    rgb_h = np.stack((r_h, g_h, b_h), axis=-1)
    rgb_v = np.stack((r_v, g_v, b_v), axis=-1)

    aux_mat = (
        DEFAULT_AUXILIARY_RGB_TO_XYZ
        if auxiliary_matrix is None
        else np.asarray(auxiliary_matrix, dtype=np.float64)
    )
    aux_w = (
        DEFAULT_AUXILIARY_WHITE_XYZ
        if auxiliary_white is None
        else np.asarray(auxiliary_white, dtype=np.float64)
    )

    lab_h = _rgb_to_aux_lab(rgb_h, aux_mat, aux_w)
    lab_v = _rgb_to_aux_lab(rgb_v, aux_mat, aux_w)

    hom_h = _homogeneity_map(lab_h)
    hom_v = _homogeneity_map(lab_v)

    choose_h = (hom_h > hom_v)[..., None]
    ties = (hom_h == hom_v)[..., None]
    rgb = np.where(ties, 0.5 * (rgb_h + rgb_v), np.where(choose_h, rgb_h, rgb_v))

    # Guarantee exact preservation of original CFA samples
    rgb[..., 0][mask_r] = arr[mask_r]
    rgb[..., 1][mask_g] = arr[mask_g]
    rgb[..., 2][mask_b] = arr[mask_b]

    if dtype == "float32":
        return rgb.astype(np.float32)
    return rgb
