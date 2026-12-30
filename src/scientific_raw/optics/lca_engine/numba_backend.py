"""Optional CPU fused parallel resampler. No full-size coordinate maps."""

import math

from numba import njit, prange


@njit(inline="always")
def _weight(t, mode):
    z = abs(t)
    if mode == 0:
        return max(0.0, 1 - z)
    if mode == 1:
        if z < 1:
            return 1.5 * z * z * z - 2.5 * z * z + 1
        if z < 2:
            return -0.5 * z * z * z + 2.5 * z * z - 4 * z + 2
        return 0.0
    if z < 1e-14:
        return 1.0
    if z >= 3:
        return 0.0
    return math.sin(math.pi * z) * math.sin(math.pi * z / 3) / (math.pi * math.pi * z * z / 3)


@njit(parallel=True, cache=True)
def remap_plane(src, sv, dest, dm, ox, oy, cx, cy, radius, coeff, tx, ty, mode):
    h, w = src.shape
    low, high = 0, 2
    if mode == 1:
        low, high = -1, 3
    elif mode == 2:
        low, high = -2, 4
    for j in prange(h):
        y = 2 * j + oy
        qy = y - cy
        for i in range(w):
            x = 2 * i + ox
            qx = x - cx
            r2 = (qx * qx + qy * qy) / (radius * radius)
            s = 0.0
            for k in range(len(coeff) - 1, -1, -1):
                s = s * r2 + coeff[k]
            u = (x + qx * s + tx - ox) / 2
            v = (y + qy * s + ty - oy) / 2
            if abs(u - round(u)) < 1e-12:
                u = round(u)
            if abs(v - round(v)) < 1e-12:
                v = round(v)
            ix = int(math.floor(u))
            iy = int(math.floor(v))
            fx = u - ix
            fy = v - iy
            sx = 1.0
            sy = 1.0
            if mode == 2:
                sx = 0.0
                sy = 0.0
                for k in range(low, high):
                    sx += _weight(fx - k, mode)
                    sy += _weight(fy - k, mode)
            result = 0.0
            ok = True
            for dy in range(low, high):
                yy = iy + dy
                wy = _weight(fy - dy, mode) / sy
                for dx in range(low, high):
                    xx = ix + dx
                    weight = wy * _weight(fx - dx, mode) / sx
                    if abs(weight) <= 1e-14:
                        continue
                    if xx < 0 or xx >= w or yy < 0 or yy >= h or not sv[yy, xx]:
                        ok = False
                    else:
                        result += weight * src[yy, xx]
            if ok:
                dest[j, i] = result
            dm[j, i] = ok
