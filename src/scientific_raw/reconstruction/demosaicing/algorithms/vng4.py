"""VNG4 (4-phase G1/G2-aware Variable Number of Gradients) Bayer demosaicing (H08.6)."""

from __future__ import annotations

import numpy as np

from scientific_raw.decoders.cfa import CFA_PLANE_ORDER, bayer_plane_masks
from scientific_raw.reconstruction.demosaicing.algorithms._common import validate_2d_cfa


# 8 compass directions (dy, dx) and their 2x3 directional wedge offsets
def _sector_offsets(dy: int, dx: int) -> tuple[tuple[int, int], ...]:
    if dy == 0 or dx == 0:
        py, px = -dx, dy
        return (
            (dy, dx),
            (2 * dy, 2 * dx),
            (dy + py, dx + px),
            (dy - py, dx - px),
            (2 * dy + py, 2 * dx + px),
            (2 * dy - py, 2 * dx - px),
        )
    return (
        (dy, dx),
        (2 * dy, 2 * dx),
        (dy, 0),
        (0, dx),
        (2 * dy, dx),
        (dy, 2 * dx),
    )


_DIRECTIONS: tuple[tuple[int, int], ...] = (
    (-1, 0),   # N
    (1, 0),    # S
    (0, 1),    # E
    (0, -1),   # W
    (-1, 1),   # NE
    (-1, -1),  # NW
    (1, 1),    # SE
    (1, -1),   # SW
)


def demosaic_vng4(
    cfa: np.ndarray,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    k1: float = 1.5,
    k2: float = 0.5,
    dtype: str = "float64",
) -> np.ndarray:
    """Variable Number of Gradients keeping G1 and G2 separate (Chang et al. 1999 / H08.6).

    Computes 8 directional gradients over 5x5 neighborhoods, selects smooth
    directions with T = k1 * min_g + k2 * (max_g - min_g), estimates color
    differences for R, G1, G2, B separately across each 2x3 directional wedge,
    and outputs G = 0.5 * (G1 + G2) at non-green sites while preserving
    original CFA samples identically.
    """
    arr = validate_2d_cfa(cfa, "VNG4")
    h, w = arr.shape
    masks = bayer_plane_masks((h, w), visible_pattern)
    mask_g = masks["G1"] | masks["G2"]

    p = np.pad(arr, 2, mode="reflect")
    c = p[2:-2, 2:-2]

    def at(oy: int, ox: int) -> np.ndarray:
        return p[2 + oy : 2 + oy + h, 2 + ox : 2 + ox + w]

    grads: list[np.ndarray] = []
    for dy, dx in _DIRECTIONS:
        d1 = np.abs(at(dy, dx) - at(-dy, -dx))
        d2 = np.abs(at(2 * dy, 2 * dx) - c)
        if dy == 0 or dx == 0:
            py, px = -dx, dy
            d3 = 0.5 * (
                np.abs(at(dy + py, dx + px) - at(-dy + py, -dx + px))
                + np.abs(at(dy - py, dx - px) - at(-dy - py, -dx - px))
            )
        else:
            d3 = 0.5 * (
                np.abs(at(dy, 0) - at(0, dx))
                + np.abs(at(2 * dy, dx) - at(dy, 2 * dx))
            )
        grads.append(d1 + d2 + d3)

    grad_stack = np.stack(grads, axis=0)  # (8, H, W)
    g_min = np.min(grad_stack, axis=0)
    g_max = np.max(grad_stack, axis=0)
    threshold = float(k1) * g_min + float(k2) * (g_max - g_min)
    sel = grad_stack <= (threshold[None, ...] + 1e-12)  # (8, H, W)

    # Precompute padded masks for each of the 4 Bayer planes
    padded_masks = {
        plane: np.pad(masks[plane].astype(np.float64), 2, mode="reflect")
        for plane in CFA_PLANE_ORDER
    }

    # For each directional wedge d and each plane p, compute local wedge mean of p
    wedge_means: dict[str, list[np.ndarray]] = {p_name: [] for p_name in CFA_PLANE_ORDER}
    for dy, dx in _DIRECTIONS:
        offsets = _sector_offsets(dy, dx)
        for p_name in CFA_PLANE_ORDER:
            pm = padded_masks[p_name]
            v_sum = np.zeros((h, w), dtype=np.float64)
            w_sum = np.zeros((h, w), dtype=np.float64)
            for oy, ox in offsets:
                m_loc = pm[2 + oy : 2 + oy + h, 2 + ox : 2 + ox + w]
                v_sum += m_loc * at(oy, ox)
                w_sum += m_loc
            mean_p = np.divide(v_sum, w_sum, out=c.copy(), where=w_sum > 0.0)
            wedge_means[p_name].append(mean_p)

    # Compute center-plane mean in each wedge so color difference (target - center) is used
    center_means_per_dir: list[np.ndarray] = []
    for d_idx in range(len(_DIRECTIONS)):
        cm = np.zeros((h, w), dtype=np.float64)
        for p_name in CFA_PLANE_ORDER:
            cm[masks[p_name]] = wedge_means[p_name][d_idx][masks[p_name]]
        center_means_per_dir.append(cm)

    planes_out: dict[str, np.ndarray] = {}
    sel_count = np.maximum(np.sum(sel, axis=0), 1.0)
    for target_plane in CFA_PLANE_ORDER:
        diff_acc = np.zeros((h, w), dtype=np.float64)
        for d_idx in range(len(_DIRECTIONS)):
            diff_d = wedge_means[target_plane][d_idx] - center_means_per_dir[d_idx]
            diff_acc += np.where(sel[d_idx], diff_d, 0.0)
        est = c + diff_acc / sel_count
        est[masks[target_plane]] = arr[masks[target_plane]]
        planes_out[target_plane] = est

    r_ch = planes_out["R"]
    g_ch = 0.5 * (planes_out["G1"] + planes_out["G2"])
    g_ch[mask_g] = arr[mask_g]
    b_ch = planes_out["B"]

    rgb = np.stack((r_ch, g_ch, b_ch), axis=-1)
    if dtype == "float32":
        return rgb.astype(np.float32)
    return rgb
