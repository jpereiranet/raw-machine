"""External adapter boundary. No Lensfun database/API dependency or implicit model conversion."""

from typing import Protocol

import numpy as np

from .core import Geometry, Profile


class ExternalTCA(Protocol):
    def __call__(self, channel: str, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Return source coordinates from target coordinates, active sensor px, TCA only, G identity."""
        ...


def profile_from_external_mapper(
    geometry: Geometry,
    mapper: ExternalTCA,
    *,
    tolerance_px=0.05,
    source="external_tca",
    grid_size=25,
):
    if grid_size < 7 or tolerance_px <= 0:
        raise ValueError("Invalid conversion limits")
    p = Profile(geometry)
    coeff = {}
    errors = {}

    # Independent interleaved validation grid, not used to fit.
    def grid(n):
        x, y = np.meshgrid(
            np.linspace(0, geometry.width - 1, n), np.linspace(0, geometry.height - 1, n)
        )
        return x.ravel(), y.ravel()

    def evaluate(c, x, y):
        u, v = map(np.asarray, mapper(c, x, y))
        if (
            u.shape != x.shape
            or v.shape != y.shape
            or not np.all(np.isfinite(u))
            or not np.all(np.isfinite(v))
        ):
            raise ValueError("Invalid external mapping")
        return u, v

    for c in "GRB":
        x, y = grid(grid_size)
        u, v = evaluate(c, x, y)
        X, Y = grid(grid_size + 1)
        U, V = evaluate(c, X, Y)
        if c == "G":
            if max(np.max(np.hypot(u - x, v - y)), np.max(np.hypot(U - X, V - Y))) > 1e-6:
                raise ValueError("External mapper also changes green geometry")
            continue
        qx = (x - p.center[0]) / p.radius
        qy = (y - p.center[1]) / p.radius
        r2 = qx * qx + qy * qy
        A = np.vstack(
            [qx[:, None] * r2[:, None] ** np.arange(3), qy[:, None] * r2[:, None] ** np.arange(3)]
        )
        k = np.linalg.lstsq(A, np.r_[u - x, v - y], rcond=None)[0] / p.radius
        coeff[c] = tuple(k)
        test = Profile(
            geometry, red=coeff[c] if c == "R" else (0,), blue=coeff[c] if c == "B" else (0,)
        )
        a, b = test.map(c, X, Y)
        err = float(np.max(np.hypot(a - U, b - V)))
        errors[c] = err
        if err > tolerance_px:
            raise ValueError(
                f"External model not representable within tolerance ({c}: {err:.4f}px)"
            )
    return Profile(
        geometry,
        coeff["R"],
        coeff["B"],
        source=source,
        metadata={
            "external_grid_max_error_px": errors,
            "tolerance_px": tolerance_px,
            "validation_grid_size": grid_size + 1,
        },
    )
