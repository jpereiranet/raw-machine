"""Analytic CFA edge scenes for regression tests, not an optical camera simulator."""

import numpy as np
from scipy.special import erf

from .core import Frame, Geometry, manual_profile


def edge_scene(
    shape=(768, 1024), cfa="RGGB", red_px=2.0, blue_px=-1.5, noise=0.001, seed=12, tile=112
):
    g = Geometry(*shape, cfa)
    p = manual_profile(g, red_px, blue_px)
    h, w = shape
    a = np.empty(shape, np.float32)
    rng = np.random.default_rng(seed)
    pattern = np.array(list(cfa)).reshape(2, 2)
    for y0 in range(0, h, tile):
        for x0 in range(0, w, tile):
            y1 = min(h, y0 + tile)
            x1 = min(w, x0 + tile)
            y, x = np.mgrid[y0:y1, x0:x1]
            ex = (x0 + x1 - 1) / 2
            ey = (y0 + y1 - 1) / 2
            theta = np.arctan2(ey - p.center[1], ex - p.center[0]) + rng.uniform(-0.24, 0.24)
            cc = pattern[y % 2, x % 2]
            patch = a[y0:y1, x0:x1]
            for c, gain, sigma, shift in [
                ("R", 0.85, 1.5, red_px),
                ("G", 1.0, 1.4, 0.0),
                ("B", 0.65, 1.7, blue_px),
            ]:
                scale = 1 + shift / p.radius
                xx = p.center[0] + (x - p.center[0]) / scale
                yy = p.center[1] + (y - p.center[1]) / scale
                t = (xx - ex) * np.cos(theta) + (yy - ey) * np.sin(theta)
                z = gain * (0.12 + 0.65 * 0.5 * (1 + erf(t / (np.sqrt(2) * sigma))))
                sel = cc == c
                patch[sel] = z[sel]
    a += rng.normal(0, noise, shape).astype(np.float32)
    return Frame(a, cfa, white_level=1.0), p
