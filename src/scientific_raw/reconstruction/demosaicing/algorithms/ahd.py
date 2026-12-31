"""AHD (Hirakawa & Parks 2005) Adaptive Homogeneity-Directed demosaicing (H08.5)."""

# The array module (NumPy or CuPy) is chosen at run time, so its results are untyped.
# mypy: disable-error-code="no-any-return"

from __future__ import annotations

import numpy as np

from scientific_raw.execution.backend import array_modules
from scientific_raw.reconstruction.demosaicing.algorithms._common import (
    box_sum,
    directional_green_ha,
    plane_masks,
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
    xp, _ = array_modules(x)
    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0
    return xp.where(x > eps, xp.cbrt(x), (kappa * x + 16.0) / 116.0)


def _rgb_to_aux_lab(
    rgb: np.ndarray,
    rgb_to_xyz: np.ndarray,
    white_xyz: np.ndarray,
) -> np.ndarray:
    xp, _ = array_modules(rgb)
    xyz = rgb @ rgb_to_xyz.T
    xyz_n = xyz / white_xyz[None, None, :]
    fx = _signed_cbrt(xyz_n[..., 0])
    fy = _signed_cbrt(xyz_n[..., 1])
    fz = _signed_cbrt(xyz_n[..., 2])
    l_star = 116.0 * fy - 16.0
    a_star = 500.0 * (fx - fy)
    b_star = 200.0 * (fy - fz)
    return xp.stack((l_star, a_star, b_star), axis=-1)


def _interpolate_rb_from_green(
    arr: np.ndarray,
    g_ch: np.ndarray,
    mask_r: np.ndarray,
    mask_b: np.ndarray,
    mask_g: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    xp, ndi = array_modules(arr)
    diff_r = xp.where(mask_r, arr - g_ch, 0.0)
    diff_b = xp.where(mask_b, arr - g_ch, 0.0)

    k_diag = xp.array(
        [[0.25, 0.0, 0.25], [0.0, 0.0, 0.0], [0.25, 0.0, 0.25]],
        dtype=xp.float64,
    )
    k_axial = xp.array(
        [[0.0, 0.25, 0.0], [0.25, 0.0, 0.25], [0.0, 0.25, 0.0]],
        dtype=xp.float64,
    )

    dr_rb = diff_r.copy()
    dr_rb[mask_b] = ndi.convolve(diff_r, k_diag, mode="mirror")[mask_b]
    db_rb = diff_b.copy()
    db_rb[mask_r] = ndi.convolve(diff_b, k_diag, mode="mirror")[mask_r]

    dr_g = ndi.convolve(dr_rb, k_axial, mode="mirror")
    db_g = ndi.convolve(db_rb, k_axial, mode="mirror")

    r_ch = g_ch + xp.where(mask_g, dr_g, dr_rb)
    b_ch = g_ch + xp.where(mask_g, db_g, db_rb)
    r_ch[mask_r] = arr[mask_r]
    b_ch[mask_b] = arr[mask_b]
    return r_ch, b_ch


def _homogeneity_map(lab: np.ndarray) -> np.ndarray:
    """Count neighboring pixels within adaptive luminance and chrominance ball."""
    xp, _ = array_modules(lab)
    p = xp.pad(lab, ((1, 1), (1, 1), (0, 0)), mode="reflect")
    center = lab

    dl_list = []
    dc_list = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy == 0 and dx == 0:
                continue
            nbr = p[1 + dy : 1 + dy + lab.shape[0], 1 + dx : 1 + dx + lab.shape[1]]
            dl_list.append(xp.abs(center[..., 0] - nbr[..., 0]))
            da = center[..., 1] - nbr[..., 1]
            db = center[..., 2] - nbr[..., 2]
            dc_list.append(xp.sqrt(da * da + db * db))

    dl_stack = xp.stack(dl_list, axis=0)
    dc_stack = xp.stack(dc_list, axis=0)
    # Adaptive ball radii from local directional differences (Hirakawa & Parks 2005)
    eps_l = xp.maximum(xp.min(dl_stack, axis=0), 1e-6) * 2.0 + 0.5
    eps_c = xp.maximum(xp.min(dc_stack, axis=0), 1e-6) * 2.0 + 0.5

    hom = xp.sum((dl_stack <= eps_l[None, ...]) & (dc_stack <= eps_c[None, ...]), axis=0)
    # The sum of integer counts is an integer. The running sum of the filter leaves rounding
    # noise that depends on the position, which would break real ties between H and V.
    return xp.rint(box_sum(hom.astype(xp.float64), 1, 1))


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
    xp, _ = array_modules(cfa)
    arr = validate_2d_cfa(cfa, "AHD")
    masks = plane_masks(xp, arr.shape, visible_pattern)
    mask_r = masks["R"]
    mask_b = masks["B"]
    mask_g = masks["G1"] | masks["G2"]

    g_h, g_v = directional_green_ha(arr, mask_r | mask_b)
    r_h, b_h = _interpolate_rb_from_green(arr, g_h, mask_r, mask_b, mask_g)
    r_v, b_v = _interpolate_rb_from_green(arr, g_v, mask_r, mask_b, mask_g)

    rgb_h = xp.stack((r_h, g_h, b_h), axis=-1)
    rgb_v = xp.stack((r_v, g_v, b_v), axis=-1)

    aux_mat = (
        xp.asarray(DEFAULT_AUXILIARY_RGB_TO_XYZ)
        if auxiliary_matrix is None
        else xp.asarray(auxiliary_matrix, dtype=xp.float64)
    )
    aux_w = (
        xp.asarray(DEFAULT_AUXILIARY_WHITE_XYZ)
        if auxiliary_white is None
        else xp.asarray(auxiliary_white, dtype=xp.float64)
    )

    lab_h = _rgb_to_aux_lab(rgb_h, aux_mat, aux_w)
    lab_v = _rgb_to_aux_lab(rgb_v, aux_mat, aux_w)

    hom_h = _homogeneity_map(lab_h)
    hom_v = _homogeneity_map(lab_v)

    choose_h = (hom_h > hom_v)[..., None]
    ties = (hom_h == hom_v)[..., None]
    rgb = xp.where(ties, 0.5 * (rgb_h + rgb_v), xp.where(choose_h, rgb_h, rgb_v))

    # Guarantee exact preservation of original CFA samples
    rgb[..., 0][mask_r] = arr[mask_r]
    rgb[..., 1][mask_g] = arr[mask_g]
    rgb[..., 2][mask_b] = arr[mask_b]

    if dtype == "float32":
        return rgb.astype(xp.float32)
    return rgb
