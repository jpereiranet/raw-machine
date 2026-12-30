"""Chunked same-colour inverse resampling; NumPy or optional CuPy."""

from dataclasses import dataclass

import numpy as np

from .core import Frame, Profile


@dataclass
class Correction:
    mosaic: np.ndarray
    valid: np.ndarray
    invalid_fraction: float
    backend: str
    interpolation: str


def _cubic(t):
    return (
        -0.5 * t + t * t - 0.5 * t**3,
        1 - 2.5 * t * t + 1.5 * t**3,
        0.5 * t + 2 * t * t - 1.5 * t**3,
        -0.5 * t * t + 0.5 * t**3,
    )


def apply_lca(
    frame: Frame, profile: Profile, *, interpolation="catmull_rom", backend="cpu", chunk_rows=128
):
    if profile.geometry != frame.geometry:
        raise ValueError("Profile geometry/CFA mismatch")
    if interpolation not in ("bilinear", "catmull_rom", "lanczos3"):
        raise ValueError(interpolation)
    if backend not in ("cpu", "numba", "cuda") or chunk_rows < 1:
        raise ValueError("Invalid backend/chunk_rows")
    if backend == "cuda":
        import cupy as xp
    else:
        xp = np
    a = xp.asarray(frame.mosaic)
    valid = xp.isfinite(a)
    if frame.valid is not None:
        valid &= xp.asarray(frame.valid)
    out = a.copy()
    mask = valid.copy()
    for c in ("R", "B"):
        co = profile.red if c == "R" else profile.blue
        tr = profile.translation_red if c == "R" else profile.translation_blue
        if not any((*co, *tr)):
            continue
        ox, oy = frame.geometry.phase(c)
        src = a[oy::2, ox::2]
        sv = valid[oy::2, ox::2]
        dest = out[oy::2, ox::2]
        dm = mask[oy::2, ox::2]
        h, w = src.shape
        if backend == "numba":
            from .numba_backend import remap_plane

            mode = {"bilinear": 0, "catmull_rom": 1, "lanczos3": 2}[interpolation]
            remap_plane(
                src,
                sv,
                dest,
                dm,
                ox,
                oy,
                *profile.center,
                profile.radius,
                np.asarray(co),
                *tr,
                mode,
            )
            continue
        x = xp.arange(w, dtype=xp.float64)[None, :] * 2 + ox
        for y0 in range(0, h, chunk_rows):
            y1 = min(h, y0 + chunk_rows)
            y = xp.arange(y0, y1, dtype=xp.float64)[:, None] * 2 + oy
            xx, yy = profile.map(c, x, y)
            u = (xx - ox) / 2
            v = (yy - oy) / 2
            # Snap numerical noise near exact integer coordinates, not genuine shifts.
            u = xp.where(xp.abs(u - xp.rint(u)) < 1e-12, xp.rint(u), u)
            v = xp.where(xp.abs(v - xp.rint(v)) < 1e-12, xp.rint(v), v)
            ix = xp.floor(u).astype(xp.int64)
            iy = xp.floor(v).astype(xp.int64)
            fx = u - ix
            fy = v - iy
            if interpolation == "bilinear":
                offsets = (0, 1)
                wx = (1 - fx, fx)
                wy = (1 - fy, fy)
            elif interpolation == "catmull_rom":
                offsets = (-1, 0, 1, 2)
                wx = _cubic(fx)
                wy = _cubic(fy)
            else:
                offsets = (-2, -1, 0, 1, 2, 3)
                wx = [xp.sinc(fx - i) * xp.sinc((fx - i) / 3) for i in offsets]
                wy = [xp.sinc(fy - i) * xp.sinc((fy - i) / 3) for i in offsets]
                sx = sum(wx)
                sy = sum(wy)
                wx = [z / sx for z in wx]
                wy = [z / sy for z in wy]
            result = xp.zeros_like(u, dtype=xp.float64)
            ok = xp.ones_like(u, dtype=bool)
            for j, aj in enumerate(offsets):
                cy = iy + aj
                cyi = xp.clip(cy, 0, h - 1)
                for i, ai in enumerate(offsets):
                    cx = ix + ai
                    cxi = xp.clip(cx, 0, w - 1)
                    weight = wy[j] * wx[i]
                    active = xp.abs(weight) > 1e-14
                    good = (cx >= 0) & (cx < w) & (cy >= 0) & (cy < h) & sv[cyi, cxi]
                    ok &= (~active) | good
                    result += xp.where(active & good, src[cyi, cxi], 0) * weight
            dest[y0:y1] = xp.where(ok, result, dest[y0:y1])
            dm[y0:y1] = ok
    if backend == "cuda":
        out = xp.asnumpy(out)
        mask = xp.asnumpy(mask)
    return Correction(out, mask, float(1 - np.mean(mask)), backend, interpolation)
