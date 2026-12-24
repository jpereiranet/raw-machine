"""Display maths of the fast preview on an array module (CuPy, or NumPy in tests).

Float32 counterpart of the CPU preview path. Matrix products are written out per channel
so that no cuBLAS library is required.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.color.hue_sat_map import HueSatTable, apply_hue_sat_table


def _host(array: Any) -> np.ndarray:
    return array.get() if hasattr(array, "get") else np.asarray(array)


def _matrix(xp: Any, rgb: Any, matrix: np.ndarray) -> Any:
    m = np.asarray(matrix, dtype=np.float32)
    c0, c1, c2 = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    out = xp.empty_like(rgb)
    for row in range(3):
        out[..., row] = c0 * m[row, 0] + c1 * m[row, 1] + c2 * m[row, 2]
    return out


def render_display(
    xp: Any,
    camera_rgb: Any,
    *,
    camera_to_xyz: np.ndarray | None = None,
    xyz_to_rgb: np.ndarray | None = None,
    hue_sat: HueSatTable | None = None,
    xyz_gain: float | None = None,
    wb_gains: np.ndarray | None = None,
    ev_scale: float = 1.0,
) -> dict[str, Any]:
    """Apply matrix or WB gains, exposure and the sRGB curve; return host arrays."""
    xyz = None
    if camera_to_xyz is not None:
        assert xyz_to_rgb is not None
        xyz = _matrix(xp, camera_rgb, camera_to_xyz)
        if hue_sat is not None:
            xyz = apply_hue_sat_table(xyz, hue_sat, xp=xp)
        if xyz_gain is not None:
            xyz = xyz * np.float32(xyz_gain)
        rgb = _matrix(xp, xyz, xyz_to_rgb)
    elif wb_gains is not None:
        rgb = camera_rgb * xp.asarray(wb_gains, dtype=xp.float32)
    else:
        rgb = camera_rgb.copy()
    if ev_scale != 1.0:
        rgb = rgb * np.float32(ev_scale)
        if xyz is not None:
            xyz = xyz * np.float32(ev_scale)

    total = int(rgb.size) or 1
    below = float(int(xp.count_nonzero(rgb < 0.0)) / total)
    above = float(int(xp.count_nonzero(rgb > 1.0)) / total)
    clipped = xp.clip(rgb, 0.0, 1.0)
    encoded = xp.where(
        clipped <= 0.0031308,
        12.92 * clipped,
        1.055 * xp.power(xp.maximum(clipped, 0.0031308), 1.0 / 2.4) - 0.055,
    )
    display = xp.clip(xp.rint(encoded * 255.0), 0.0, 255.0).astype(xp.uint8)
    return {
        "display_rgb_u8": _host(display),
        "linear_rgb": _host(rgb),
        "xyz_d50": None if xyz is None else _host(xyz),
        "below_zero_fraction": below,
        "above_one_fraction": above,
    }
